from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.widgets.controls import CollapsibleSection, ModernButton


class LayerTextEdit(QTextEdit):
    """Text editor that commits once when the user leaves the field."""

    editing_finished = Signal()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.editing_finished.emit()


class InspectorPanel(QFrame):
    """Context inspector: page editing and document output stay separated."""

    action_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InspectorPanel")
        self.setMinimumWidth(270)
        self.setMaximumWidth(330)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 16)
        root.setSpacing(4)

        # Document navigation lives on the canvas; output belongs to the header.
        root.addWidget(self._build_layer_tab(), 1)
        self.format_choice = QComboBox(self)
        self.format_choice.addItems(["PNG", "JPG", "WEBP", "PSD"])
        self.format_choice.hide()
        self._stage = "Listo"
        self._progress = 0

    def _build_layer_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("InspectorTabPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.empty_hint = QLabel("Selecciona una caja en la página para editar su texto.")
        self.empty_hint.setObjectName("Muted")
        self.empty_hint.setWordWrap(True)
        layout.addWidget(self.empty_hint)
        # Everything about one box; without a box there is nothing to show.
        self.box_editor = QWidget()
        outer = layout
        outer.addWidget(self.box_editor)
        layout = QVBoxLayout(self.box_editor)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(8)
        self.box_editor.hide()
        self.text_section = QLabel("Texto de la capa")
        self.text_section.setObjectName("WorkflowHeading")
        self.text_section.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout.addWidget(self.text_section)
        self.ocr_source = QLabel("Selecciona una caja para ver su OCR original.")
        self.ocr_source.setObjectName("OCRSource")
        self.ocr_source.setWordWrap(True)
        self.ocr_source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ocr_source.setMaximumHeight(48)
        layout.addWidget(self.ocr_source)

        self.text_editor = LayerTextEdit()
        self.text_editor.setObjectName("LayerTextEditor")
        self.text_editor.setPlaceholderText("Traducción o texto final de esta capa…")
        self.text_editor.setMinimumHeight(105)
        self.text_editor.setMaximumHeight(150)
        layout.addWidget(self.text_editor)

        text_actions = QHBoxLayout()
        text_actions.setSpacing(8)
        clear = ModernButton("Vaciar")
        clear.clicked.connect(lambda: self.action_requested.emit("clear_text"))
        delete_selected = ModernButton("Eliminar caja", icon_name="trash")
        delete_selected.setObjectName("DangerButton")
        delete_selected.setToolTip("Eliminar las cajas seleccionadas")
        delete_selected.clicked.connect(lambda: self.action_requested.emit("delete_selected"))
        text_actions.addWidget(clear, 1)
        text_actions.addWidget(delete_selected, 1)
        layout.addLayout(text_actions)
        layout = outer

        self.page_section = CollapsibleSection("Texto de toda la página", False)
        layout.addWidget(self.page_section)
        whole = self.page_section.body_layout
        self.pending_text_label = QLabel("")
        self.pending_text_label.setObjectName("Muted")
        self.pending_text_label.hide()
        whole.addWidget(self.pending_text_label)
        self.page_ocr = QTextEdit()
        self.page_ocr.setObjectName("PageOCRSummary")
        self.page_ocr.setReadOnly(True)
        self.page_ocr.setPlaceholderText("El OCR completo aparecerá numerado aquí.")
        self.page_ocr.setMinimumHeight(72)
        self.page_ocr.setMaximumHeight(140)
        whole.addWidget(self.page_ocr)
        transfer_actions = QHBoxLayout()
        transfer_actions.setSpacing(8)
        for label, command in (("Copiar página", "copy_current"), ("Copiar capítulo", "copy_all")):
            button = ModernButton(label)
            button.clicked.connect(lambda _, value=command: self.action_requested.emit(value))
            transfer_actions.addWidget(button, 1)
        whole.addLayout(transfer_actions)
        paste_text = ModernButton("Pegar traducciones", icon_name="clipboard")
        paste_text.clicked.connect(lambda: self.action_requested.emit("paste_translation"))
        paste_text.setToolTip("Reparte el texto copiado entre las cajas, en su orden. No toca el OCR.")
        whole.addWidget(paste_text)

        self.boxes_section = CollapsibleSection("Eliminar varias cajas", False)
        layout.addWidget(self.boxes_section)
        remove_actions = QHBoxLayout()
        remove_actions.setSpacing(8)
        for label, command in (("Eliminar última", "delete_last"), ("Eliminar todas", "delete_all")):
            button = ModernButton(label)
            button.clicked.connect(lambda _, value=command: self.action_requested.emit(value))
            remove_actions.addWidget(button)
        self.boxes_section.body_layout.addLayout(remove_actions)
        layout.addStretch()
        return page

    def set_progress(self, value: int, active: bool = True) -> None:
        self._progress = max(0, min(100, int(value)))

    def set_stage(self, text: str, value: int = 0) -> None:
        self._stage = str(text)
        self.set_progress(value)

    def export_format(self) -> str:
        return self.format_choice.currentText()

    def set_layer_text(self, index: int, source: str, translated: str, number: int | None = None) -> None:
        box_number = int(number if number is not None else index + 1)
        self.empty_hint.hide()
        self.box_editor.show()
        self.text_section.setText(f"Caja {box_number:02}")
        self.ocr_source.setProperty("kuro_i18n_ignore", bool(source))
        self.ocr_source.setText(
            source if source
            else "Sin OCR. Puedes escribir directamente el texto final."
        )
        self.ocr_source.setToolTip(source)
        self.text_editor.blockSignals(True)
        self.text_editor.setPlainText(translated)
        self.text_editor.blockSignals(False)

    def clear_layer_text(self) -> None:
        self.box_editor.hide()
        self.empty_hint.show()
        self.text_section.setText("Texto de la capa")
        self.ocr_source.setProperty("kuro_i18n_ignore", False)
        self.ocr_source.setText("Selecciona una caja para ver su OCR original.")
        self.text_editor.blockSignals(True)
        self.text_editor.clear()
        self.text_editor.blockSignals(False)

    def set_page_ocr(self, text: str, pending: int = 0) -> None:
        self.page_ocr.setPlainText(str(text or ""))
        self.pending_text_label.setText(f"{pending} pendiente(s)" if pending else "")
        self.pending_text_label.setVisible(bool(pending))

    def clear_page_ocr(self) -> None:
        self.page_ocr.clear()
        self.pending_text_label.clear()
        self.pending_text_label.hide()
