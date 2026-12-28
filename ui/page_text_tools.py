"""What acts on the text of a whole page: it goes under the dialogues of the script."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTextEdit, QVBoxLayout, QWidget

from ui.widgets.controls import CollapsibleSection, ModernButton


class PageTextTools(QWidget):
    action_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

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
        whole.addLayout(self._row(("Copiar página", "copy_current"), ("Copiar capítulo", "copy_all")))
        paste = ModernButton("Pegar traducciones", icon_name="clipboard")
        paste.clicked.connect(lambda: self.action_requested.emit("paste_translation"))
        paste.setToolTip("Reparte el texto copiado entre las cajas, en su orden. No toca el OCR.")
        whole.addWidget(paste)

        self.boxes_section = CollapsibleSection("Eliminar varias cajas", False)
        layout.addWidget(self.boxes_section)
        self.boxes_section.body_layout.addLayout(
            self._row(("Eliminar última", "delete_last"), ("Eliminar todas", "delete_all")))

    def _row(self, *commands: tuple[str, str]) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        for label, command in commands:
            button = ModernButton(label)
            button.clicked.connect(lambda _checked=False, value=command: self.action_requested.emit(value))
            row.addWidget(button, 1)
        return row

    def set_page_ocr(self, text: str, pending: int = 0) -> None:
        self.page_ocr.setPlainText(str(text or ""))
        self.pending_text_label.setText(f"{pending} pendiente(s)" if pending else "")
        self.pending_text_label.setVisible(bool(pending))

    def clear_page_ocr(self) -> None:
        self.set_page_ocr("")
