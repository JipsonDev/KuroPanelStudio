"""Moves the editor from one box to another, wherever it was asked from.

Mixed into ``MainWindow``: the page, the layers, the script and the chapter all
refer to the same boxes, and these commands keep them on the same one.
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from core.chapter_review import chapter_issues
from core.project_io import page_key
from core.region_merge import merge_regions
from core.seam_balloons import SEAM_CHILD_KEY, SEAM_PARTNER_KEY
from core.typography_manager import TypographyManager

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def set_final_text(region: dict, value: str) -> None:
    """A text written by hand is a translation: it is neither sent nor replaced.

    Retouching the original before translating it is not one, so a text still in
    the script of the original stays pending.
    """
    value = str(value)
    source = str(region.get("text") or "")
    region["translation"] = value
    region["applied_text"] = value
    region["typeset_completed"] = bool(value.strip() and region.get("style"))
    region["translation_completed"] = bool(
        value.strip() and value.strip() != source.strip()
        and not (_CJK.search(source) and _CJK.search(value))
    )


class RegionNavigation:
    _pending_region: tuple[str, str, str] | None = None
    _last_match: tuple[str, str] | None = None

    # ---- going to a box

    def _region_index(self, region_id: str) -> int:
        return next((index for index, region in enumerate(self.regions)
                     if str(region.get("id", "")) == str(region_id)), -1)

    def _go_to_region(self, key: str, region_id: str, edit: str = "") -> None:
        """Open its page if needed, choose the box and bring it into view.

        ``edit`` continues writing there: ``"canvas"`` or ``"script"``.
        """
        if key != self._active_key():
            index = next((i for i, page in enumerate(self.project.pages) if page_key(page) == key), -1)
            if index < 0:
                return
            # The page loads later; its layers finish the trip.
            self._pending_region = (key, str(region_id), edit)
            self.images_panel.select_page(index)
            return
        self._show_region(self._region_index(region_id), edit)

    def _show_region(self, index: int, edit: str = "") -> None:
        if not 0 <= index < len(self.regions):
            return
        self.layers.set_selected_indices([index], index)
        self._layer_selected(index)
        canvas = self.canvas_shell.canvas
        canvas.select_regions([index], index, reveal=True)
        if edit == "canvas":
            canvas.setFocus()
            canvas.begin_inline_text_edit(index)
        elif edit == "script":
            self.script_panel.focus_region(str(self.regions[index].get("id", "")))

    def _finish_pending_region(self, key: str) -> None:
        pending, self._pending_region = self._pending_region, None
        if pending is not None and pending[0] == key:
            self._show_region(self._region_index(pending[1]), pending[2])

    def _script_region_selected(self, region_id: str) -> None:
        self._show_region(self._region_index(region_id))

    def _reveal_layer(self, index: int) -> None:
        if not self._restoring_state and 0 <= index < len(self.regions):
            self.canvas_shell.canvas.select_regions([index], index, reveal=True)

    # ---- the next box, also in the next page

    def _step_from(self, region_id: str, step: int, edit: str) -> None:
        def usable(region: dict) -> bool:
            return bool(region.get("visible", True)) and not (
                region.get("locked") or region.get(SEAM_CHILD_KEY) or region.get("repeated_caption"))

        key = self._active_key()
        ordered = self._ordered_regions_for_key(key)
        position = next((i for i, region in enumerate(ordered) if str(region.get("id", "")) == region_id), -1)
        if position < 0:
            return
        rest = ordered[position + 1:] if step > 0 else ordered[:position][::-1]
        target = next((region for region in rest if usable(region)), None)
        pages = self.project.pages[self.project.active_index + 1:] if step > 0 \
            else self.project.pages[:self.project.active_index][::-1]
        for page in pages:
            if target is not None:
                break
            key = page_key(page)
            ordered = self._ordered_regions_for_key(key)
            target = next((region for region in (ordered if step > 0 else ordered[::-1]) if usable(region)), None)
        if target is not None:
            self._go_to_region(key, str(target.get("id", "")), edit)

    def _inline_step(self, region_id: str, step: int) -> None:
        self._step_from(region_id, step, "canvas")

    def _script_page_step(self, forward: bool) -> None:
        ordered = self._ordered_regions_for_key(self._active_key())
        if ordered:
            edge = ordered[-1 if forward else 0]
            self._step_from(str(edge.get("id", "")), 1 if forward else -1, "script")

    # ---- the same box under the pointer, on the page and in the panels

    def _box_hovered(self, region_id: str) -> None:
        self.layers.set_linked(self._region_index(region_id) if region_id else -1)
        self.script_panel.set_linked(region_id)

    def _script_row_hovered(self, region_id: str, inside: bool) -> None:
        self.canvas_shell.canvas.set_linked(region_id if inside else "")

    def _layer_row_hovered(self, index: int, inside: bool) -> None:
        region = self.regions[index] if 0 <= index < len(self.regions) else {}
        self.canvas_shell.canvas.set_linked(str(region.get("id", "")) if inside else "")

    # ---- search

    def _script_search_next(self, query: str, case_sensitive: bool, whole_word: bool, scope: str) -> None:
        if not query or not self.project.pages:
            return
        pattern = re.compile(rf"\b{re.escape(query)}\b" if whole_word else re.escape(query),
                             0 if case_sensitive else re.IGNORECASE)
        active = self._active_key()
        self._store_active_regions(self.regions)
        current = self.layers.current_index()
        current_id = str(self.regions[current].get("id", "")) if 0 <= current < len(self.regions) else ""
        places, start = [], 0
        for number, page in enumerate(self.project.pages, 1):
            key = page_key(page)
            if scope != "chapter" and key != active:
                continue
            if key == active:
                start = len(places)
            for position, region in enumerate(self._ordered_regions_for_key(key), 1):
                region_id = str(region.get("id", ""))
                texts = (region.get("translation") or region.get("applied_text") or "", region.get("text") or "")
                if any(pattern.search(str(text)) for text in texts):
                    places.append((number, position, key, region_id))
                if key == active and region_id == current_id:
                    # The box where the search starts counts too, the first time.
                    seen = self._last_match == (query, region_id)
                    start = len(places) - (0 if seen or not places or places[-1][3] != region_id else 1)
        if not places:
            self._last_match = None
            self.script_panel.replace_feedback.setText("No se encontró ese texto.")
            return
        found = start % len(places)
        number, position, key, region_id = places[found]
        self._last_match = (query, region_id)
        self.script_panel.replace_feedback.setText(
            f"Página {number} · caja {position:02d} · {found + 1} de {len(places)}")
        self._go_to_region(key, region_id)

    # ---- the original and the boxes themselves

    def _script_source_edited(self, region_id: str, text: str) -> None:
        """The OCR read something wrong: correct it without paying for another reading."""
        index = self._region_index(region_id)
        if index < 0:
            return
        region = self.regions[index]
        previous = str(region.get("text") or "").strip()
        shown = str(region.get("translation") or region.get("applied_text") or "").strip()
        region.update(text=text, ocr_checked=True, ocr_completed=bool(text), ocr_stale=False)
        if shown in {"", previous}:
            # Not translated yet: the box was showing the original.
            region.update(translation=text, applied_text=text, translation_completed=False)
        final = str(region.get("translation") or region.get("applied_text") or "")
        self._store_active_regions(self.regions)
        self._refresh_page_text(self._active_key())
        self.script_panel.update_region_text(region_id, final)
        if self.layers.current_index() == index:
            self.inspector.set_layer_text(index, text, final, int(region.get("number", index + 1)))
        self._schedule_text_render(immediate=True, indices=[index])
        self._record_history()

    def _translate_one(self, region_id: str) -> None:
        self._show_region(self._region_index(region_id))
        self.run_translation("one")

    def _merge_region_ids(self, region_ids: list[str]) -> None:
        self._merge_layers([self._region_index(region_id) for region_id in region_ids])

    def _merge_layers(self, indices: list[int]) -> None:
        chosen = [self.regions[index] for index in sorted(set(indices)) if 0 <= index < len(self.regions)]
        if self._restoring_state or len(chosen) < 2:
            return
        if any(region.get("locked") for region in chosen):
            self._toast("Caja bloqueada", "Desbloquea las cajas antes de unirlas.", kind="info")
            return
        if any(region.get(SEAM_CHILD_KEY) or region.get(SEAM_PARTNER_KEY) for region in chosen):
            self._toast("No se pueden unir", "Una de las cajas es la mitad de un globo cortado entre dos páginas.",
                        kind="info")
            return
        ordered = TypographyManager.ordered(chosen, self._manga_mode_for_key(self._active_key()))
        merged = merge_regions(ordered)
        ids = {str(region.get("id", "")) for region in chosen}
        self.regions = [merged if region is ordered[0] else region for region in self.regions
                        if region is ordered[0] or str(region.get("id", "")) not in ids]
        self._apply_layer_structure(self._region_index(str(merged.get("id", ""))))

    # ---- export

    def _ready_to_export(self) -> bool:
        """Show what is unfinished before writing dozens of images."""
        self._store_active_regions(self.regions)
        issues = chapter_issues([
            (page_key(page), self.page_regions.get(page_key(page), []), self.clean_results.get(page_key(page)))
            for page in self.project.pages
        ])
        if not issues or not self.ASK_BEFORE_DISCARD:
            return True
        from ui.export_review_dialog import ExportReviewDialog
        dialog = ExportReviewDialog(issues, self)
        accepted = dialog.exec() == ExportReviewDialog.Accepted
        if dialog.place is not None:
            self._go_to_region(*dialog.place)
        return accepted

    def _open_folder(self, folder: Path) -> None:
        if not Path(folder).is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self._toast("No se pudo abrir la carpeta", str(folder), kind="error")
