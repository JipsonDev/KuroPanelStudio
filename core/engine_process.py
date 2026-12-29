"""A model engine that lives in its own process, driven from a worker thread.

ONNX Runtime holds Python's GIL for much of ``InferenceSession`` creation on
Windows. A QRunnable therefore still freezes Qt while a model is loaded.
Keeping each engine in a spawned process isolates that cost, preserves its
sessions between operations and keeps DirectML sessions of different engines
apart: releasing one can break another of the same process.
"""
from __future__ import annotations

import multiprocessing as mp
import threading
import traceback
from collections.abc import Callable
from pathlib import Path
from time import monotonic


def serve(connection, run: Callable, describe: Callable[[], dict]) -> None:
    """Answer requests until the application closes.

    ``run(request, progress)`` returns the result; ``describe`` tells the proxy
    about the engine, also after an error: the model may be loaded anyway.
    """
    try:
        while True:
            request = connection.recv()
            if request.get("command") == "shutdown":
                break
            request_id = int(request["id"])

            def progress(value: int, request_id: int = request_id) -> None:
                connection.send(("progress", request_id, max(0, min(100, int(value)))))

            try:
                result = run(request, progress)
                connection.send(("result", request_id, result, describe()))
            except BaseException as error:  # keep worker alive after recoverable model errors
                connection.send(("error", request_id, str(error), describe(), traceback.format_exc()))
    except (EOFError, BrokenPipeError):
        pass
    finally:
        connection.close()


class EngineProcess:
    """Owns the process; subclasses offer the public API of their engine."""

    WORKER: Callable  # what the process executes: (connection, cancel_event, models_root)
    PROCESS_NAME = "KuroPanel-Worker"
    ENGINE = "del modelo"  # completes the messages: «El proceso de limpieza…»

    def __init__(self, models_root: Path) -> None:
        self.models_root = Path(models_root).resolve()
        self.runtime_label = "Proceso aislado sin iniciar"
        self.device_mode = "auto"
        self.resource_profile = "balanced"
        self.last_used = monotonic()
        self._context = mp.get_context("spawn")
        self._process = None
        self._connection = None
        self._cancel_event = None
        self._request_id = 0
        self._command_lock = threading.RLock()
        self._state_lock = threading.Lock()

    def set_device_mode(self, mode: str) -> None:
        from core.performance_manager import normalize_device_mode
        self.device_mode = normalize_device_mode(mode)

    def set_resource_policy(self, policy) -> None:
        self.resource_profile = str(getattr(policy, "name", "balanced"))

    def _settings(self) -> dict:
        """Sent with every request: the engine may have been restarted."""
        return {"device_mode": self.device_mode, "resource_profile": self.resource_profile}

    def _apply_metadata(self, metadata: dict) -> None:
        self.runtime_label = str(metadata.get("runtime_label", self.runtime_label))

    @property
    def is_running(self) -> bool:
        process = self._process
        return process is not None and process.is_alive()

    def _ensure_process(self) -> None:
        with self._state_lock:
            if self._process is not None and self._process.is_alive():
                return
            self._dispose_handles()
            parent, child = self._context.Pipe(duplex=True)
            cancel_event = self._context.Event()
            process = self._context.Process(
                target=type(self).WORKER,
                args=(child, cancel_event, str(self.models_root)),
                name=self.PROCESS_NAME,
                daemon=True,
            )
            process.start()
            child.close()
            self._connection = parent
            self._cancel_event = cancel_event
            self._process = process

    def _dispose_handles(self) -> None:
        connection, self._connection = self._connection, None
        if connection is not None:
            try:
                connection.close()
            except (OSError, EOFError):
                pass
        self._process = None
        self._cancel_event = None

    def _call(
        self,
        command: str,
        args: tuple,
        progress: Callable[[int], None],
        cancelled: Callable[[], bool],
    ):
        with self._command_lock:
            self._ensure_process()
            process = self._process
            connection = self._connection
            cancel_event = self._cancel_event
            if process is None or connection is None or cancel_event is None:
                raise RuntimeError(f"No se pudo iniciar el proceso aislado {self.ENGINE}.")
            cancel_event.clear()
            self._request_id += 1
            request_id = self._request_id
            try:
                connection.send({
                    "id": request_id,
                    "command": command,
                    "args": args,
                    **self._settings(),
                })
                cancellation_sent = False
                while True:
                    if cancelled() and not cancellation_sent:
                        cancel_event.set()
                        cancellation_sent = True
                    if connection.poll(0.070 if self.resource_profile == "low" else 0.035):
                        message = connection.recv()
                        if len(message) < 2 or int(message[1]) != request_id:
                            continue
                        kind = message[0]
                        if kind == "progress":
                            progress(int(message[2]))
                            continue
                        if kind == "error":
                            self._apply_metadata(dict(message[3] or {}))
                            self.last_used = monotonic()
                            raise RuntimeError(str(message[2]))
                        if kind == "result":
                            self._apply_metadata(dict(message[3] or {}))
                            self.last_used = monotonic()
                            return message[2]
                    if not process.is_alive():
                        self._dispose_handles()
                        raise RuntimeError(
                            f"El proceso {self.ENGINE} se cerró inesperadamente. La próxima operación lo reiniciará."
                        )
            except (EOFError, BrokenPipeError, OSError) as error:
                self._dispose_handles()
                raise RuntimeError(
                    f"Se perdió la comunicación con el motor {self.ENGINE}. La próxima operación reiniciará el modelo."
                ) from error
            finally:
                try:
                    cancel_event.clear()
                except (OSError, ValueError):
                    pass

    def warm_up(
        self,
        progress: Callable[[int], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> str:
        return str(self._call("warm_up", (), progress or (lambda _value: None), cancelled or (lambda: False)))

    def unload(self) -> bool:
        if not self.is_running:
            return False
        return bool(self._call("unload", (), lambda _value: None, lambda: False))

    def close(self) -> None:
        """Terminate promptly; closing the app must never wait for model loading."""
        with self._state_lock:
            process = self._process
            connection = self._connection
            if process is not None and process.is_alive():
                try:
                    if connection is not None:
                        connection.send({"command": "shutdown"})
                except (BrokenPipeError, EOFError, OSError):
                    pass
                process.join(timeout=0.15)
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=0.5)
            self._dispose_handles()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
