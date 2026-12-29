"""What is unfinished, just before exporting the chapter."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

from ui.widgets.controls import ModernButton


class ExportReviewDialog(QDialog):
    ROWS = (
        ("translation", "{0} caja(s) sin traducir"),
        ("cleaning", "{0} página(s) sin limpiar"),
        # The fit of a text is known once its page has been shown.
        ("overflow", "{0} texto(s) que no caben, en las páginas que abriste"),
    )

    def __init__(self, issues: dict[str, list[tuple[str, str]]], parent=None) -> None:
        super().__init__(parent)
        self.place: tuple[str, str] | None = None
        self.setWindowTitle("Antes de exportar")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)
        layout.setSpacing(12)
        heading = QLabel("Queda algo por terminar")
        heading.setObjectName("WorkflowHeading")
        layout.addWidget(heading)
        self.show_buttons: dict[str, ModernButton] = {}
        for kind, text in self.ROWS:
            places = issues.get(kind)
            if not places:
                continue
            row = QHBoxLayout()
            row.addWidget(QLabel(text.format(len(places))), 1)
            button = ModernButton("Ver")
            button.setToolTip("Ir a la primera sin exportar todavía")
            button.clicked.connect(lambda _checked=False, place=places[0]: self._go(place))
            row.addWidget(button)
            self.show_buttons[kind] = button
            layout.addLayout(row)
        layout.addSpacing(4)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.export_button = buttons.addButton("Exportar igual", QDialogButtonBox.AcceptRole)
        self.export_button.setObjectName("Primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _go(self, place: tuple[str, str]) -> None:
        self.place = place
        self.reject()
