"""Actionable, drop-enabled empty state for the canvas."""
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from ui.motion import animate
from ui.theme import color
from ui.widgets.controls import ModernButton
from ui.widgets.icons import icon


class DropZone(QFrame):
    """Dashed outline that turns blue while a folder is held over it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._heat = 0.0

    def set_hot(self, hot: bool) -> None:
        animate(self, "heat", self._heat, 1.0 if hot else 0.0, 100, self._draw_heat)

    def _draw_heat(self, value: float) -> None:
        self._heat = value
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cold, hot = QColor(color("page_edge")), QColor(color("accent"))
        line = QColor.fromRgbF(*(
            low + (high - low) * self._heat for low, high in zip(cold.getRgbF()[:3], hot.getRgbF()[:3])
        ))
        cold_fill, hot_fill = QColor(color("bg2")), QColor(color("selected"))
        fill = QColor.fromRgbF(*(
            low + (high - low) * self._heat
            for low, high in zip(cold_fill.getRgbF()[:3], hot_fill.getRgbF()[:3])
        ))
        pen = QPen(line, 1.2 + 0.8 * self._heat, Qt.CustomDashLine)
        pen.setDashPattern([5, 4])
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)


class WelcomePanel(QWidget):
    action_requested = Signal(str)
    path_dropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.addStretch(2)
        column = QWidget()
        column.setMaximumWidth(480)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        self.title = QLabel("Abre un capítulo")
        self.title.setObjectName("WelcomeTitle")
        layout.addWidget(self.title, 0, Qt.AlignHCenter)
        self.card = DropZone()
        self.card.setObjectName("WelcomeCard")
        inner = QVBoxLayout(self.card)
        inner.setContentsMargins(24, 32, 24, 32)
        inner.setSpacing(16)
        glyph = QLabel()
        glyph.setPixmap(icon("images", color("text3"), 32).pixmap(QSize(32, 32)))
        inner.addWidget(glyph, 0, Qt.AlignHCenter)
        hint = QLabel("Arrastra aquí la carpeta con las páginas")
        hint.setObjectName("WelcomeDescription")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        inner.addWidget(hint)
        open_button = ModernButton("Abrir carpeta…", "Primary")
        open_button.clicked.connect(lambda: self.action_requested.emit("open_folder"))
        open_button.setToolTip("Abrir una carpeta de imágenes (Ctrl+O)")
        open_button.setFixedSize(180, 34)
        inner.addWidget(open_button, 0, Qt.AlignHCenter)
        layout.addWidget(self.card)
        others = QHBoxLayout()
        others.setSpacing(8)
        others.addStretch()
        for text, action in (("Abrir proyecto guardado", "open_project"), ("Abrir PSD o PSB", "open_psd")):
            button = ModernButton(text, "Ghost")
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            others.addWidget(button)
        others.addStretch()
        layout.addLayout(others)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(column, 100)
        row.addStretch()
        outer.addLayout(row)
        outer.addStretch(3)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            self.card.set_hot(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.card.set_hot(False)
        super().dragLeaveEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.card.set_hot(False)
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.path_dropped.emit(url.toLocalFile())
                event.acceptProposedAction()
                return
        event.ignore()
