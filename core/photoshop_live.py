"""A page open in Photoshop, followed while it is edited there.

KuroPanel sends the page to Photoshop and then asks, a few times a second,
whether its history moved. When it did and the hand has stopped, Photoshop
saves a flat copy next to the page and only what differs from the page that
was sent comes back, as retouch patches.

Nothing here needs Windows: ``Photoshop`` talks through any function that
runs a script inside Photoshop, and ``LiveLink`` through any object with the
same three methods, so the whole round trip is tested without it.
"""
from __future__ import annotations

import base64
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

PATCH_KIND = "photoshop"
# Rows without changes that separate two patches: an edit at the top and
# another at the bottom of a long strip must not carry everything between.
BAND_GAP = 48


class PhotoshopError(RuntimeError):
    """Photoshop answered with an error, or could not be reached."""


class PhotoshopBusy(PhotoshopError):
    """Photoshop is in the middle of something; asking again later is enough."""


class PhotoshopGone(PhotoshopError):
    """Photoshop was closed. Asking again would start it, so nobody asks."""


# --- What changed -------------------------------------------------------------

def changed_patches(base: np.ndarray, current: np.ndarray, session: str) -> list[dict]:
    """The pixels of ``current`` that are not those of ``base``, as patches.

    One patch per group of rows, each with its own mask, so that what was not
    touched in Photoshop is never painted over.
    """
    if base.shape != current.shape:
        raise ValueError("El tamaño de la página cambió en Photoshop.")
    different = (base != current).any(axis=2)
    rows = np.flatnonzero(different.any(axis=1))
    if rows.size == 0:
        return []
    breaks = np.flatnonzero(np.diff(rows) > BAND_GAP)
    starts = np.concatenate(([rows[0]], rows[breaks + 1]))
    ends = np.concatenate((rows[breaks], [rows[-1]]))
    patches = []
    for top, bottom in zip(starts.tolist(), ends.tolist()):
        band = different[top:bottom + 1]
        columns = np.flatnonzero(band.any(axis=0))
        left, right = int(columns[0]), int(columns[-1])
        patches.append({
            "x": left, "y": int(top),
            "pixels": np.ascontiguousarray(current[top:bottom + 1, left:right + 1]),
            "mask": np.where(band[:, left:right + 1], 255, 0).astype(np.uint8),
            "kind": PATCH_KIND, "session": session,
            "id": f"{session}-{top}",
        })
    return patches


def without_session(patches: list[dict], session: str) -> list[dict]:
    return [patch for patch in patches if patch.get("session") != session]


def read_flat(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def clear_old_files(folder: Path, older_than: float = 86400.0) -> None:
    """Pages sent on other days; Photoshop no longer needs them."""
    limit = time.time() - older_than
    try:
        for path in folder.iterdir():
            if path.suffix.lower() in {".png", ".tif"} and path.stat().st_mtime < limit:
                path.unlink(missing_ok=True)
    except OSError:
        pass


# --- Photoshop through its scripting ------------------------------------------

_HISTORY = (
    "function kpRev(){try{var r=new ActionReference();"
    "r.putEnumerated(charIDToTypeID('HstS'),charIDToTypeID('Ordn'),charIDToTypeID('Trgt'));"
    "var h=executeActionGet(r);return String(h.getInteger(stringIDToTypeID('ID')));}"
    "catch(e){var d=app.activeDocument;return d.historyStates.length+':'+d.activeHistoryState.name;}}"
)
_FLAT = (
    "function kpFlat(d,p){var o=new TiffSaveOptions();o.layers=false;o.alphaChannels=false;"
    "o.embedColorProfile=false;o.transparency=false;o.imageCompression=TIFFEncoding.NONE;"
    "d.saveAs(new File(p),o,true,Extension.LOWERCASE);}"
)


def _js(text: Path | str) -> str:
    """A path or a text as a JavaScript literal, whatever letters it has."""
    return json.dumps(str(text).replace("\\", "/") if isinstance(text, Path) else str(text))


class Photoshop:
    """The three things the link needs from Photoshop."""

    def __init__(self, run: Callable[[str], str], cheap_state: Callable[[], str] | None = None) -> None:
        self._run = run
        self._cheap = cheap_state

    def open(self, image: Path, flat: Path) -> tuple[str, str]:
        """Open the page and save how Photoshop sees it; returns (document, revision)."""
        answer = self._run(
            "(function(){" + _HISTORY + _FLAT +
            "var k=app.displayDialogs;app.displayDialogs=DialogModes.NO;"
            f"try{{var d=app.open(new File({_js(image)}));kpFlat(d,{_js(flat)});"
            "return d.id+'|'+kpRev();}finally{app.displayDialogs=k;}})()"
        )
        document, _, revision = answer.partition("|")
        if not document or not revision:
            raise PhotoshopError(f"Photoshop no abrió la página: {answer}")
        return document, revision

    def glance(self) -> str | None:
        """Something that costs almost nothing and moves with most edits, if there is a way."""
        return self._cheap() if self._cheap is not None else None

    def state(self) -> tuple[str, str, set[str]]:
        """(document in front, its revision, every open document)."""
        answer = self._run(
            "(function(){" + _HISTORY +
            "if(!app.documents.length)return '||';var ids=[];"
            "for(var i=0;i<app.documents.length;i++)ids.push(app.documents[i].id);"
            "return app.activeDocument.id+'|'+kpRev()+'|'+ids.join(',');})()"
        )
        front, revision, documents = (answer.split("|") + ["", ""])[:3]
        return front, revision, {name for name in documents.split(",") if name}

    def flat_copy(self, document: str, flat: Path) -> bool:
        """Save a flat copy of the document in front; False if another one is in front."""
        answer = self._run(
            "(function(){" + _FLAT +
            f"if(!app.documents.length||String(app.activeDocument.id)!={_js(document)})return 'other';"
            "var k=app.displayDialogs;app.displayDialogs=DialogModes.NO;"
            f"try{{kpFlat(app.activeDocument,{_js(flat)});return 'ok';}}finally{{app.displayDialogs=k;}}}})()"
        )
        return answer == "ok"


# The only part that is Windows: a hidden PowerShell that keeps one connection
# to Photoshop and runs what it is sent. Lines go and come in base64 so that
# no letter of a path or of an error is lost on the way.
HOST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Text.Encoding]::ASCII
[Console]::OutputEncoding = [Text.Encoding]::ASCII
$script:app = $null
$script:refused = $null
# Everything is asked through IDispatch by name. Where the type library of
# Photoshop is missing from the registry, $object.Property fails for every
# member (TYPE_E_REGISTRYACCESS), and so does $object.GetType().
$script:com = [Type]::GetType('System.__ComObject')
function Call-Com($target, [string]$name, $arguments) {
    return $script:com.InvokeMember($name, [Reflection.BindingFlags]::InvokeMethod, $null, $target, $arguments)
}
function Read-Com($target, [string]$name) {
    # The comma keeps a collection whole: the pipeline would unroll it.
    return ,$script:com.InvokeMember($name, [Reflection.BindingFlags]::GetProperty, $null, $target, $null)
}
function Connect-Photoshop {
    $names = @('Photoshop.Application')
    try {
        # A wildcard over the registry provider walks all of HKCR: minutes.
        $names += [Microsoft.Win32.Registry]::ClassesRoot.GetSubKeyNames() |
            Where-Object { $_ -match '^Photoshop\.Application\.\d+$' } |
            Sort-Object { [int]($_ -replace '^.*\.', '') } -Descending
    } catch {}
    foreach ($name in $names) {
        try { $found = New-Object -ComObject $name } catch { continue }
        try { [void](Call-Com $found 'DoJavaScript' @('1')); return $found } catch { $script:refused = $_ }
    }
    # Installed but still starting answers «busy»: that is not «there is none».
    if ($null -ne $script:refused) { throw $script:refused }
    throw 'KP_NO_PHOTOSHOP'
}
function Send-Line([string]$kind, [string]$text) {
    [Console]::Out.WriteLine($kind + ' ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($text)))
    [Console]::Out.Flush()
}
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    try {
        if ($null -eq $script:app) { $script:refused = $null; $script:app = Connect-Photoshop }
        if ($line -eq 'glance') {
            # Without a document, or in the middle of a stroke, there is nothing to tell.
            $seen = ''
            try {
                $doc = Read-Com $script:app 'ActiveDocument'
                $states = Read-Com $doc 'HistoryStates'
                $state = Read-Com $doc 'ActiveHistoryState'
                $seen = [string](Read-Com $doc 'ID') + '|' + [string](Read-Com $states 'Count') + '|' + [string](Read-Com $state 'Name')
            } catch {}
            Send-Line 'ok' $seen
            continue
        }
        $code = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line))
        Send-Line 'ok' ([string](Call-Com $script:app 'DoJavaScript' @($code)))
    } catch {
        $problem = $_.Exception
        while ($null -ne $problem.InnerException) { $problem = $problem.InnerException }
        $code = '{0:X8}' -f $problem.HResult
        # Unless it is only busy, the connection is not trusted again: the next
        # page that is sent connects anew. Nobody asks in between.
        if ($code -notin @('80010001', '8001010A', '80010005')) { $script:app = $null }
        Send-Line 'err' ($code + '|' + $problem.Message)
    }
}
"""
# RPC_E_CALL_REJECTED, RPC_E_SERVERCALL_RETRYLATER, «application is busy».
_BUSY = {"80010001", "8001010A", "80010005"}
_GONE = {"800706BA", "800706BE", "80010108", "80010007"}


class PowerShellHost:
    """One hidden helper per session of work; Photoshop is never closed by it."""

    def __init__(self, folder: Path, command: list[str] | None = None) -> None:
        self._folder = folder
        self._command = command
        self._process: subprocess.Popen | None = None

    def _start(self) -> subprocess.Popen:
        command = self._command
        if command is None:
            self._folder.mkdir(parents=True, exist_ok=True)
            script = self._folder / "photoshop_link.ps1"
            script.write_text(HOST_SCRIPT, encoding="utf-8-sig")
            command = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
                       "-ExecutionPolicy", "Bypass", "-File", str(script)]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            return subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="ascii", errors="replace", creationflags=flags,
            )
        except OSError as error:
            raise PhotoshopError(f"No se pudo iniciar el enlace con Photoshop: {error}") from error

    def _ask(self, line: str) -> str:
        if self._process is None or self._process.poll() is not None:
            self._process = self._start()
        try:
            self._process.stdin.write(line + "\n")
            self._process.stdin.flush()
            answer = self._process.stdout.readline()
        except (OSError, ValueError) as error:
            self.close()
            raise PhotoshopError(f"Se perdió el enlace con Photoshop: {error}") from error
        kind, _, payload = answer.strip().partition(" ")
        if kind not in {"ok", "err"}:
            self.close()
            raise PhotoshopError("Se perdió el enlace con Photoshop.")
        try:
            text = base64.b64decode(payload).decode("utf-8", "replace")
        except ValueError:
            text = ""
        if kind == "ok":
            return text
        code, _, message = text.partition("|")
        if code in _BUSY:
            raise PhotoshopBusy(message)
        if code in _GONE:
            raise PhotoshopGone(message)
        if "KP_NO_PHOTOSHOP" in message:
            raise PhotoshopError("No encontré Photoshop instalado en este equipo.")
        raise PhotoshopError(message.strip() or f"Photoshop devolvió el error {code}.")

    def run(self, code: str) -> str:
        return self._ask(base64.b64encode(code.encode("utf-8")).decode("ascii"))

    def glance(self) -> str:
        return self._ask("glance")

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        try:
            process.stdin.close()
            process.wait(timeout=2)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            process.kill()


def windows_photoshop(folder: Path) -> tuple[Photoshop, Callable[[], None]]:
    host = PowerShellHost(folder)
    return Photoshop(host.run, host.glance), host.close


# --- The link ------------------------------------------------------------------

class _Page:
    def __init__(self, key: str, session: str, flat: Path) -> None:
        self.key, self.session, self.flat = key, session, flat
        self.document = ""
        self.revision = ""
        self.base: np.ndarray | None = None
        self.moved_at: float | None = None


class LiveLink:
    """Follows the pages sent to Photoshop from its own thread.

    ``on_event(kind, key, payload)`` is called from that thread with
    «opened», «changed» (payload: the patches, all of them each time),
    «ended» (payload: why) or «failed» (payload: the message). The payload is
    always ``(session, value)``, so an answer that arrives late is told apart.
    """

    STARTING = 60.0  # how long Photoshop may take to start before giving up

    GLANCE = 0.2     # how often the cheap question is asked
    CERTAIN = 0.6    # how often the one that never misses an edit is asked
    QUIET = 0.3      # how long the hand must have stopped before a copy is saved

    def __init__(
        self, photoshop: Photoshop, folder: Path, on_event: Callable[[str, str, object], None],
        close: Callable[[], None] | None = None,
    ) -> None:
        self._photoshop = photoshop
        self._folder = folder
        self._emit = on_event
        self._close = close
        self._orders: queue.Queue = queue.Queue()
        self._pages: dict[str, _Page] = {}
        self._glance = ""
        self._certain_at = 0.0
        self._thread = threading.Thread(target=self._work, name="photoshop-live", daemon=True)
        self._thread.start()

    def follow(self, key: str, session: str, image: Path) -> None:
        self._orders.put(("follow", key, session, image))

    def leave(self, key: str) -> None:
        self._orders.put(("leave", key))

    def shutdown(self) -> None:
        self._orders.put(("quit",))
        self._emit = lambda *_event: None  # nobody is listening any more
        self._thread.join(timeout=1.5)

    # Everything below runs in the thread of the link.

    def _work(self) -> None:
        while True:
            try:
                order = self._orders.get(timeout=self.GLANCE if self._pages else None)
            except queue.Empty:
                order = None
            if order is not None:
                if order[0] == "quit":
                    break
                if order[0] == "follow":
                    self._follow(*order[1:])
                elif order[0] == "leave":
                    self._forget(order[1], "")
                continue
            try:
                self._look()
            except PhotoshopBusy:
                continue  # in the middle of a stroke or of a filter: it will answer later
            except PhotoshopGone:
                for key in list(self._pages):
                    self._forget(key, "closed")
            except PhotoshopError:
                # The question that meets Photoshop closing gets any error at all.
                # Asking again would start it, so the pages are simply let go of.
                for key in list(self._pages):
                    self._forget(key, "closed")
            except Exception as error:  # noqa: BLE001 - a thread must not die silently
                for key in list(self._pages):
                    self._forget(key, str(error))
        if self._close is not None:
            self._close()

    def _follow(self, key: str, session: str, image: Path) -> None:
        if key in self._pages:
            self._forget(key, "")
        page = _Page(key, session, self._folder / f"{session}.tif")
        deadline = time.monotonic() + self.STARTING
        again = True
        while True:
            try:
                page.document, page.revision = self._photoshop.open(image, page.flat)
                page.base = read_flat(page.flat)
                break
            except PhotoshopBusy as error:
                # Still starting, or in the middle of something.
                if time.monotonic() > deadline:
                    self._emit("failed", key, (session, str(error)))
                    return
                time.sleep(0.5)
            except PhotoshopGone as error:
                # It was closed since the last page: connecting again starts it.
                if not again:
                    self._emit("failed", key, (session, str(error)))
                    return
                again = False
            except (PhotoshopError, OSError, ValueError) as error:
                self._emit("failed", key, (session, str(error)))
                return
        self._pages[key] = page
        self._emit("opened", key, (session, ""))

    def _forget(self, key: str, reason: str) -> None:
        page = self._pages.pop(key, None)
        if page is None:
            return
        try:
            page.flat.unlink(missing_ok=True)
        except OSError:
            pass
        self._emit("ended", key, (page.session, reason))

    def _look(self) -> None:
        now = time.monotonic()
        glance = self._photoshop.glance()
        waiting = any(page.moved_at is not None for page in self._pages.values())
        if glance is not None and glance == self._glance and not waiting and now - self._certain_at < self.CERTAIN:
            return
        self._glance = glance or ""
        self._certain_at = now
        front, revision, documents = self._photoshop.state()
        for key, page in list(self._pages.items()):
            if page.document not in documents:
                self._forget(key, "closed")
                continue
            if page.document != front:
                continue
            if revision != page.revision:
                page.revision = revision
                page.moved_at = now
            elif page.moved_at is not None and now - page.moved_at >= self.QUIET:
                if not self._photoshop.flat_copy(page.document, page.flat):
                    continue
                page.moved_at = None
                try:
                    patches = changed_patches(page.base, read_flat(page.flat), page.session)
                except ValueError as error:
                    self._forget(key, str(error))
                    continue
                self._emit("changed", key, (page.session, patches))
