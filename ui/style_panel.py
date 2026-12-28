"""Typography and effects of a box in one column, with a single scroll bar."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from ui.widgets.controls import WheelGuard


class StylePanel(QScrollArea):
    """«Texto» and «Efectos» are the two halves of the same panel.

    Each half keeps its own class and signals; only its content moves here, so
    there is one scroll bar instead of one inside another.
    """

    def __init__(self, text_panel: QScrollArea, effects_panel: QScrollArea, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.parts = {}
        for name, panel in (("Texto", text_panel), ("Efectos", effects_panel)):
            if self.parts:
                line = QFrame()
                line.setObjectName("PanelLine")
                line.setFixedHeight(1)
                layout.addWidget(line)
            content = panel.takeWidget()
            # The emptied panel still receives calls and sends signals.
            panel.setParent(page)
            panel.hide()
            layout.addWidget(content)
            self.parts[name] = content
        layout.addStretch()
        self.setWidget(page)
        self._wheel_guard = WheelGuard(page)

    def show_part(self, name: str) -> None:
        content = self.parts[name]
        QTimer.singleShot(0, content, lambda: self.verticalScrollBar().setValue(content.y()))
