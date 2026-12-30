"""Side-by-side script review and global find & replace panel."""
from __future__ import annotations

import re
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QMenu, QPlainTextEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.workflow_status import page_workflow_status
from ui.motion import gliding
from ui.widgets.controls import (
    CollapsibleSection, ElidedText, EmptyFilter, LinkedRow, ModernButton, PanelHeading, Switch, restyle,
)


class AutoResizingTextEdit(QPlainTextEdit):
    """Compact text editor that auto-adjusts height and provides keyboard navigation."""

    editing_finished = Signal()
    tab_jump_requested = Signal(bool)  # forward (True) or backward (False)
    focused = Signal()
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ScriptEditorText")
        self.setPlaceholderText("Escribe la traducción...")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.document().setDocumentMargin(1)
        self.document().documentLayout().documentSizeChanged.connect(self._adjust_height)

    def _adjust_height(self) -> None:
        # A plain text document measures its height in lines, not in pixels.
        lines = max(1, int(self.document().size().height()))
        self.setFixedHeight(min(140, lines * self.fontMetrics().lineSpacing() + 10))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Tab and not (event.modifiers() & Qt.ControlModifier):
            self.tab_jump_requested.emit(not bool(event.modifiers() & Qt.ShiftModifier))
            event.accept()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and (event.modifiers() & Qt.ControlModifier):
            self.tab_jump_requested.emit(True)
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.cancelled.emit()
        super().keyPressEvent(event)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        # Coming back to the window is not choosing this line.
        if event.reason() not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
            self.focused.emit()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.editing_finished.emit()


class DialogueScriptCard(LinkedRow, QFrame):
    """Side-by-side card presenting original OCR text and editable translation."""

    selected = Signal(str)
    text_changed = Signal(str, str)
    tab_next_requested = Signal(str, bool)
    translate_requested = Signal(str)
    source_edited = Signal(str, str)
    hovered = Signal(str, bool)

    def __init__(self, region: dict, index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.region_id = str(region.get("id", f"region-{index}"))
        self._source_key = (str(region.get("text", "")).strip(), str(region.get("font_role") or "Diálogo"))
        self._updating = False
        self.setObjectName("DialogueScriptCard")

        # As tall as its text: the room left in the panel stays below the list.
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 8, 12, 10)
        layout.setSpacing(3)

        # Header row: [#01] + Shape / Confidence + Quick Actions
        header_row = QHBoxLayout()
        header_row.setSpacing(6)

        self.badge = QLabel(f"{index + 1:02d}")
        self.badge.setObjectName("ScriptBadge")
        header_row.addWidget(self.badge)

        role = str(region.get("font_role") or "Diálogo")
        self.role_label = QLabel(role)
        self.role_label.setProperty("kuro_i18n_ignore", True)
        self.role_label.setObjectName("ScriptRole")
        # Almost every box is dialogue: only what is something else says so.
        self.role_label.setVisible(role != "Diálogo")
        header_row.addWidget(self.role_label)

        header_row.addStretch()

        self.btn_source = ModernButton("", "LayerEye", icon_name="edit")
        self.btn_source.setToolTip("Corregir el texto original (OCR)")
        self.btn_source.setAccessibleName("Corregir el texto original (OCR)")
        self.btn_source.setFixedSize(26, 24)
        self.btn_source.clicked.connect(self.edit_source)
        header_row.addWidget(self.btn_source)

        self.btn_translate = ModernButton("", "LayerEye", icon_name="languages")
        self.btn_translate.setToolTip("Traducir solo esta caja")
        self.btn_translate.setAccessibleName("Traducir solo esta caja")
        self.btn_translate.setFixedSize(26, 24)
        self.btn_translate.clicked.connect(lambda: self.translate_requested.emit(self.region_id))
        header_row.addWidget(self.btn_translate)

        self.btn_copy = ModernButton("", "LayerEye", icon_name="copy")
        self.btn_copy.setToolTip("Copiar traducción")
        self.btn_copy.setAccessibleName("Copiar traducción")
        self.btn_copy.confirmed.connect(lambda: self._show_actions(self.underMouse()))
        self.btn_copy.setFixedSize(26, 24)
        self.btn_copy.clicked.connect(self._copy_translation)
        header_row.addWidget(self.btn_copy)

        layout.addLayout(header_row)
        # They wait for the pointer without moving the line.
        # The half of a balloon read in the next page has no text of its own.
        self._actions = [self.btn_translate, self.btn_copy]
        if region.get("seam_child"):
            self.btn_source.hide()
        else:
            self._actions.insert(0, self.btn_source)
        for button in self._actions:
            keep = button.sizePolicy()
            keep.setRetainSizeWhenHidden(True)
            button.setSizePolicy(keep)
            button.hide()

        # Original source text box (OCR reference)
        orig_text = str(region.get("text", "")).strip()
        self.orig_box = QLabel(orig_text)
        self.orig_box.setProperty("kuro_i18n_ignore", True)
        self.orig_box.setWordWrap(True)
        self.orig_box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.orig_box.setObjectName("ScriptOriginal")
        self.orig_box.setVisible(bool(orig_text))
        self.orig_box.installEventFilter(self)
        layout.addWidget(self.orig_box)
        self.source_editor: AutoResizingTextEdit | None = None

        # Editable target translation text
        trans_text = str(
            region.get("translation") or region.get("applied_text") or orig_text
        ).strip()
        self.editor = AutoResizingTextEdit()
        self.editor.setPlainText(trans_text)
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.focused.connect(self._select)
        self.editor.tab_jump_requested.connect(lambda fwd: self.tab_next_requested.emit(self.region_id, fwd))
        # Its text lines up with the original above; its frame shows only in use.
        editor_row = QHBoxLayout()
        editor_row.setContentsMargins(0, 0, 0, 0)
        editor_row.addSpacing(-6)
        editor_row.addWidget(self.editor)
        layout.addLayout(editor_row)

    def _show_actions(self, shown: bool) -> None:
        for button in self._actions:
            button.setVisible(shown or button.is_confirming())
        self.btn_copy.setEnabled(bool(self.editor.toPlainText().strip()))
        self.btn_translate.setEnabled(bool(self.orig_box.text()))

    def enterEvent(self, event) -> None:
        self._show_actions(True)
        self.hovered.emit(self.region_id, True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._show_actions(False)
        self.hovered.emit(self.region_id, False)
        super().leaveEvent(event)

    def _select(self) -> None:
        if not self.property("active"):
            self.selected.emit(self.region_id)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.region_id)
        super().mousePressEvent(event)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.orig_box and event.type() == QEvent.MouseButtonPress:
            self._select()
        elif watched is self.orig_box and event.type() == QEvent.MouseButtonDblClick:
            self.edit_source()
            return True
        return super().eventFilter(watched, event)

    def edit_source(self) -> None:
        """Turn the original into a field until it is accepted or cancelled."""
        if self.source_editor is not None or self.btn_source not in self._actions:
            return
        self._select()
        editor = self.source_editor = AutoResizingTextEdit()
        editor.setObjectName("ScriptSourceEditor")
        editor.setPlaceholderText("Texto original")
        editor.setToolTip("Ctrl+Intro guarda · Esc cancela")
        editor.setPlainText(self.orig_box.text())
        self.layout().insertWidget(self.layout().indexOf(self.orig_box), editor)
        self.orig_box.hide()
        editor.editing_finished.connect(lambda: self._end_source_edit(True))
        editor.tab_jump_requested.connect(lambda _forward: self.editor.setFocus())
        editor.cancelled.connect(lambda: self._end_source_edit(False))
        editor.show()
        editor.setFocus()
        editor.selectAll()

    def _end_source_edit(self, accept: bool) -> None:
        editor, self.source_editor = self.source_editor, None
        if editor is None:
            return
        value = editor.toPlainText().strip()
        previous = self.orig_box.text()
        editor.hide()
        editor.deleteLater()
        if accept and value != previous:
            self.set_source(value)
            self.source_edited.emit(self.region_id, value)
        self.orig_box.setVisible(bool(self.orig_box.text()))

    def set_source(self, text: str) -> None:
        self.orig_box.setText(text)
        self.orig_box.setVisible(bool(text) and self.source_editor is None)
        self._source_key = (text, self._source_key[1])

    def set_pending(self, pending: bool) -> None:
        """Its number says at a glance that the box still has no translation."""
        if bool(self.badge.property("pending")) != bool(pending):
            self.badge.setProperty("pending", bool(pending))
            self.badge.setToolTip("Sin traducir" if pending else "")
            restyle(self.badge)

    def _copy_translation(self) -> None:
        text = self.editor.toPlainText().strip()
        if text:
            QApplication.clipboard().setText(text)
            self.btn_copy.confirm()

    def _on_text_changed(self) -> None:
        if not self._updating:
            self.text_changed.emit(self.region_id, self.editor.toPlainText().strip())

    def set_active(self, active: bool) -> None:
        if self.property("active") == active:
            return
        self.setProperty("active", active)
        restyle(self)

    def set_text(self, text: str) -> None:
        if self.editor.toPlainText().strip() != text.strip():
            self._updating = True
            self.editor.setPlainText(text)
            self._updating = False

    def focus_editor(self) -> None:
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.editor.setTextCursor(cursor)


class ScriptPanel(QScrollArea):
    """Full-featured side-by-side script proofreading and global find/replace panel."""

    region_selected = Signal(str)
    text_edited = Signal(str, str)  # region_id, new_text
    source_edited = Signal(str, str)  # region_id, corrected OCR text
    region_hovered = Signal(str, bool)
    translate_region_requested = Signal(str)
    page_step_requested = Signal(bool)  # past the last (True) or the first dialogue
    copy_requested = Signal(str, str)  # "page" or "chapter", "ocr" or "translation"
    translations_distributed = Signal(str)
    replace_all_requested = Signal(str, str, bool, bool, str)  # find, replace, case, word, scope
    search_next_requested = Signal(str, bool, bool, str)
    translations_queued = Signal(str)
    queue_cleared = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(250)
        self.setMaximumWidth(370)
        self._cards: dict[str, DialogueScriptCard] = {}
        self._pending_translation_texts: tuple[str, ...] | None = None
        self._active_region_id = ""
        self._regions: list[dict] = []

        content = QFrame()
        content.setObjectName("AIPanel")
        content.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setWidget(content)

        root = QVBoxLayout(content)
        root.setContentsMargins(0, 10, 0, 16)
        root.setSpacing(8)

        # Stats and Page Actions
        stats_layout = QHBoxLayout()
        stats_layout.setContentsMargins(16, 0, 16, 0)
        stats_layout.addWidget(PanelHeading("Guión"))
        self.stats_label = ElidedText("0 diálogos")
        self.stats_label.setObjectName("Muted")
        self.stats_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        stats_layout.addWidget(self.stats_label, 1)

        self.btn_copy_all = ModernButton("", "Secondary", icon_name="copy")
        self.btn_copy_all.setToolTip("Copiar textos")
        self.btn_copy_all.setAccessibleName("Copiar textos")
        self.copy_menu = QMenu(self.btn_copy_all)
        self.copy_menu.addAction("Original y traducción de la página").triggered.connect(self._copy_full_script)
        self.copy_menu.addSeparator()
        for label, scope, target in (
            ("Original de la página", "page", "ocr"), ("Traducción de la página", "page", "translation"),
            ("Original del capítulo", "chapter", "ocr"), ("Traducción del capítulo", "chapter", "translation"),
        ):
            self.copy_menu.addAction(label).triggered.connect(
                lambda _checked=False, what=(scope, target): self.copy_requested.emit(*what))
        self.btn_copy_all.setMenu(self.copy_menu)
        stats_layout.addWidget(self.btn_copy_all)

        root.addLayout(stats_layout)

        self.queue_section = CollapsibleSection("Pegar traducciones", False)
        queue_layout = self.queue_section.body_layout
        self.queue_input = QPlainTextEdit()
        self.queue_input.setPlaceholderText("1. Primera traducción\n2. Segunda traducción")
        self.queue_input.setToolTip(
            "Pega una entrada por línea o separa párrafos con una línea vacía. Se omiten los números.")
        self.queue_input.setMinimumHeight(100)
        self.queue_input.setMaximumHeight(180)
        queue_layout.addWidget(self.queue_input)
        queue_buttons = QHBoxLayout()
        queue_buttons.setSpacing(8)
        self.btn_distribute = ModernButton("Repartir en las cajas", "Primary")
        self.btn_distribute.setToolTip(
            "Pone cada texto en su caja, en orden de lectura. Lo que sobre espera a las cajas nuevas. No toca el OCR.")
        self.btn_distribute.clicked.connect(lambda: self._submit(self.translations_distributed))
        queue_layout.addWidget(self.btn_distribute)
        self.btn_queue = ModernButton("Para cajas nuevas", "Secondary")
        self.btn_queue.setToolTip("Guarda los textos: cada caja que dibujes tomará el siguiente.")
        self.btn_queue.clicked.connect(lambda: self._submit(self.translations_queued))
        queue_buttons.addWidget(self.btn_queue, 1)
        self.btn_clear_queue = ModernButton("Vaciar", "Secondary")
        self.btn_clear_queue.clicked.connect(self.queue_cleared.emit)
        queue_buttons.addWidget(self.btn_clear_queue)
        queue_layout.addLayout(queue_buttons)
        self.queue_status = QLabel("0 traducciones pendientes")
        self.queue_status.setObjectName("Muted")
        self.queue_status.setWordWrap(True)
        queue_layout.addWidget(self.queue_status)
        self.queue_list = QListWidget()
        self.queue_list.setMinimumHeight(80)
        self.queue_list.setMaximumHeight(150)
        self.queue_list.setFocusPolicy(Qt.NoFocus)
        self.queue_list.setObjectName("QueueList")
        queue_layout.addWidget(self.queue_list)

        # Collapsible Find & Replace Section
        self.find_section = CollapsibleSection("Buscar y reemplazar", False)
        find_layout = self.find_section.body_layout

        find_layout.addWidget(QLabel("Buscar"))
        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("Texto a buscar...")
        self.find_input.returnPressed.connect(self._on_search_next)
        find_layout.addWidget(self.find_input)

        find_layout.addWidget(QLabel("Reemplazar por"))
        self.replace_input = QLineEdit()
        self.replace_input.setPlaceholderText("Reemplazar con...")
        find_layout.addWidget(self.replace_input)

        # Options
        options_layout = QVBoxLayout()
        options_layout.setSpacing(3)
        self.case_sensitive = Switch("Distinguir mayúsculas")
        self.whole_word = Switch("Palabra completa")
        options_layout.addWidget(self.case_sensitive)
        options_layout.addWidget(self.whole_word)
        find_layout.addLayout(options_layout)

        find_layout.addWidget(QLabel("Ámbito"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Página actual", "page")
        self.scope_combo.addItem("Todo el capítulo", "chapter")
        find_layout.addWidget(self.scope_combo)

        # Action Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)
        self.btn_find_next = ModernButton("Buscar", "Secondary", icon_name="search")
        self.btn_find_next.clicked.connect(self._on_search_next)
        self.btn_replace = ModernButton("Reemplazar", "Secondary")
        self.btn_replace.clicked.connect(self._on_replace_current)
        self.btn_replace_all = ModernButton("Todos", "Secondary")
        self.btn_replace_all.clicked.connect(self._on_replace_all)
        btn_row.addWidget(self.btn_find_next, 1)
        btn_row.addWidget(self.btn_replace, 1)
        btn_row.addWidget(self.btn_replace_all, 1)
        find_layout.addLayout(btn_row)

        self.replace_feedback = QLabel("")
        self.replace_feedback.setObjectName("Muted")
        self.replace_feedback.setWordWrap(True)
        find_layout.addWidget(self.replace_feedback)


        # Dialogue Cards Container
        # Filter bar, only when there are enough dialogues to look for one
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Filtrar diálogos...")
        self.filter_input.textChanged.connect(self._filter_cards)
        self.filter_input.hide()
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(16, 0, 16, 0)
        filter_row.addWidget(self.filter_input)
        root.addLayout(filter_row)

        self.cards_container = QVBoxLayout()
        self.cards_container.setSpacing(0)
        root.addLayout(self.cards_container)
        self.no_matches = EmptyFilter("Ningún diálogo con ese texto")
        self.no_matches.cleared.connect(self.filter_input.clear)
        root.addWidget(self.no_matches)
        # The script goes first; what acts on all of it, after it.
        tools = QVBoxLayout()
        tools.setContentsMargins(16, 8, 16, 0)
        tools.setSpacing(8)
        tools.addWidget(self.find_section)
        tools.addWidget(self.queue_section)
        root.addLayout(tools)

        root.addStretch()

    def _submit(self, signal) -> None:
        raw = self.queue_input.toPlainText().strip()
        if raw:
            signal.emit(raw)
        else:
            self.queue_input.setFocus()

    def set_pending_translations(self, pending: list[dict]) -> None:
        texts = tuple(str(entry.get("text", "")).strip() for entry in pending)
        if texts == self._pending_translation_texts:
            return
        self._pending_translation_texts = texts
        count = len(pending)
        self.queue_status.setText(f"{count} traducciones pendientes")
        self.btn_clear_queue.setVisible(bool(count))
        self.queue_status.setVisible(bool(count))
        if count:
            self.queue_section.set_expanded(True)
        self.queue_list.setUpdatesEnabled(False)
        try:
            self.queue_list.clear()
            previews = []
            for index, value in enumerate(texts, 1):
                preview = value[:240].replace("\n", " ⏎ ")
                if len(value) > 240:
                    preview += "…"
                previews.append(f"{index}. {preview}")
            self.queue_list.addItems(previews)
            for index, value in enumerate(texts):
                self.queue_list.item(index).setToolTip(value)
        finally:
            self.queue_list.setUpdatesEnabled(True)
        self.queue_list.setVisible(bool(count))
        if count:
            next_text = str(pending[0].get("text", "")).replace("\n", " ").strip()
            if len(next_text) > 65:
                next_text = next_text[:62].rstrip() + "…"
            self.queue_status.setToolTip(f"Siguiente: {next_text}")
        else:
            self.queue_status.setToolTip("")

    def set_regions(self, regions: list[dict], page_index: int = 0) -> None:
        """Update changed cards, preserving other editors' focus, cursor and undo."""
        previous = dict(self._cards)
        cards = {}
        self._regions = list(regions)
        updates_enabled = self.widget().updatesEnabled()
        self.widget().setUpdatesEnabled(False)
        try:
            for index, region in enumerate(regions):
                rid = str(region.get("id", f"region-{index}"))
                source_key = (str(region.get("text", "")).strip(), str(region.get("font_role") or "Diálogo"))
                card = previous.pop(rid, None)
                if card is not None and card._source_key != source_key:
                    self.cards_container.removeWidget(card)
                    card.hide()
                    card.deleteLater()
                    card = None
                if card is None:
                    card = DialogueScriptCard(region, index)
                    card.selected.connect(self.region_selected.emit)
                    card.text_changed.connect(self.text_edited.emit)
                    card.tab_next_requested.connect(self._handle_tab_jump)
                    card.translate_requested.connect(self.translate_region_requested)
                    card.source_edited.connect(self.source_edited)
                    card.hovered.connect(self.region_hovered)
                else:
                    card.set_text(str(region.get("translation") or region.get("applied_text") or source_key[0]).strip())
                    card.badge.setText(f"{index + 1:02d}")
                if self.cards_container.indexOf(card) != index:
                    self.cards_container.insertWidget(index, card)
                cards[rid] = card
                card.set_active(rid == self._active_region_id)
            for card in previous.values():
                self.cards_container.removeWidget(card)
                card.hide()
                card.deleteLater()
            self._cards = cards
            self._filter_cards(self.filter_input.text())
        finally:
            self.widget().setUpdatesEnabled(updates_enabled)

        total = len(regions)
        self.filter_input.setVisible(total > 8 or bool(self.filter_input.text()))
        self.refresh_count()

    def refresh_count(self) -> None:
        # The same rule as the pages: text copied from the OCR is not a translation.
        missing = 0
        for index, region in enumerate(self._regions):
            pending = (not page_workflow_status([region])["translated"]
                       and not (region.get("seam_child") or region.get("repeated_caption")))
            missing += pending
            card = self._cards.get(str(region.get("id", f"region-{index}")))
            if card is not None:
                card.set_pending(pending)
        self.stats_label.setText(
            f"{len(self._regions)} · {missing} sin traducir" if missing else f"{len(self._regions)} diálogos")

    def select_region(self, region_id: str) -> None:
        """Highlight and scroll to the active region's card."""
        self._active_region_id = str(region_id)
        for rid, card in self._cards.items():
            is_match = (rid == self._active_region_id)
            card.set_active(is_match)
            if is_match:
                with gliding(self.verticalScrollBar()):
                    self.ensureWidgetVisible(card)

    def update_region_text(self, region_id: str, text: str) -> None:
        card = self._cards.get(str(region_id))
        if card is not None:
            card.set_text(text)
        self.refresh_count()

    def set_linked(self, region_id: str) -> None:
        """Light up the line of the box under the pointer, without scrolling."""
        for rid, card in self._cards.items():
            if rid == region_id or card._link:
                card.set_linked(rid == region_id)

    def _filter_cards(self, query: str) -> None:
        q = query.strip().lower()
        for card in self._cards.values():
            if not q:
                card.setVisible(True)
            else:
                orig = card.orig_box.text().lower()
                trans = card.editor.toPlainText().lower()
                card.setVisible(q in orig or q in trans)
        self.no_matches.setVisible(bool(self._cards) and all(card.isHidden() for card in self._cards.values()))

    def _handle_tab_jump(self, current_id: str, forward: bool) -> None:
        ids = list(self._cards.keys())
        if current_id not in ids:
            return
        idx = ids.index(current_id)
        next_idx = (idx + 1) if forward else (idx - 1)
        if 0 <= next_idx < len(ids):
            next_card = self._cards[ids[next_idx]]
            next_card.focus_editor()
            self.region_selected.emit(next_card.region_id)
        else:
            self.page_step_requested.emit(forward)

    def focus_region(self, region_id: str) -> None:
        card = self._cards.get(str(region_id))
        if card is not None:
            card.focus_editor()

    def _copy_full_script(self) -> None:
        lines: list[str] = []
        for idx, (rid, card) in enumerate(self._cards.items(), 1):
            orig = card.orig_box.text().strip()
            trans = card.editor.toPlainText().strip()
            lines.append(f"[{idx:02d}] {orig}\n-> {trans}\n")
        if lines:
            QApplication.clipboard().setText("\n".join(lines))
            self.btn_copy_all.confirm()

    def _on_search_next(self) -> None:
        query = self.find_input.text().strip()
        if not query:
            return
        self.search_next_requested.emit(
            query,
            self.case_sensitive.isChecked(),
            self.whole_word.isChecked(),
            str(self.scope_combo.currentData() or "page"),
        )

    def _on_replace_current(self) -> None:
        find_str = self.find_input.text()
        replace_str = self.replace_input.text()
        if not find_str or not self._active_region_id:
            return
        card = self._cards.get(self._active_region_id)
        if not card:
            return
        text = card.editor.toPlainText()
        flags = 0 if self.case_sensitive.isChecked() else re.IGNORECASE
        pattern = rf"\b{re.escape(find_str)}\b" if self.whole_word.isChecked() else re.escape(find_str)
        new_text, count = re.subn(pattern, replace_str, text, count=1, flags=flags)
        if count > 0:
            card.set_text(new_text)
            self.text_edited.emit(self._active_region_id, new_text)
            self.replace_feedback.setText(f"Reemplazado en la caja {card.badge.text()}")

    def _on_replace_all(self) -> None:
        find_str = self.find_input.text()
        replace_str = self.replace_input.text()
        if not find_str:
            return
        self.replace_all_requested.emit(
            find_str,
            replace_str,
            self.case_sensitive.isChecked(),
            self.whole_word.isChecked(),
            str(self.scope_combo.currentData() or "page"),
        )
