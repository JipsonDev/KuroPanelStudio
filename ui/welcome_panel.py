"""Actionable, drop-enabled empty state for the canvas."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from ui.motion import animate
from ui.theme import color
from ui.widgets.controls import ModernButton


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
        cold, hot = QColor(color("control")), QColor(color("accent"))
        line = QColor.fromRgbF(*(
            low + (high - low) * self._heat for low, high in zip(cold.getRgbF()[:3], hot.getRgbF()[:3])
        ))
        fill = QColor(hot)
        fill.setAlpha(int(20 * self._heat))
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
        outer.addStretch()
        card = DropZone()
        self.card = card
        card.setObjectName("WelcomeCard")
        card.setMaximumWidth(440)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 28, 28, 24)
        layout.setSpacing(12)
        for text, name in (
            ("Abre un capítulo", "WelcomeTitle"),
            ("Arrastra una carpeta de imágenes o abre un proyecto guardado.", "WelcomeDescription"),
        ):
            label = QLabel(text)
            label.setObjectName(name)
            label.setWordWrap(True)
            layout.addWidget(label)
            if name == "WelcomeTitle":
                self.title = label
        open_button = ModernButton("Abrir capítulo", "Primary", icon_name="folder")
        open_button.clicked.connect(lambda: self.action_requested.emit("open_folder"))
        open_button.setToolTip("Abrir una carpeta de imágenes (Ctrl+O)")
        open_button.setMinimumHeight(36)
        layout.addSpacing(4)
        layout.addWidget(open_button)
        others = QBoxLayout(QBoxLayout.LeftToRight)
        others.setSpacing(8)
        self.others = others
        psd_button = ModernButton("Abrir PSD / PSB", icon_name="layers")
        psd_button.clicked.connect(lambda: self.action_requested.emit("open_psd"))
        others.addWidget(psd_button, 1)
        project_button = ModernButton("Abrir proyecto editable", icon_name="folder")
        project_button.clicked.connect(lambda: self.action_requested.emit("open_project"))
        others.addWidget(project_button, 1)
        layout.addLayout(others)
        layout.addSpacing(4)
        steps = QLabel("Detecta las cajas en Procesar, revisa el texto y exporta desde la cabecera.")
        steps.setWordWrap(True)
        steps.setObjectName("WelcomeSteps")
        self.steps = steps
        layout.addWidget(steps)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(card, 1)
        row.addStretch()
        outer.addLayout(row)
        outer.addStretch()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.others.setDirection(QBoxLayout.TopToBottom if self.width() < 440 else QBoxLayout.LeftToRight)
        self.title.setText("Abre un capítulo")
        self.title.setWordWrap(True)
        self.steps.setVisible(self.height() >= 380)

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
