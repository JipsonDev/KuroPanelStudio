from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from ui.motion import animate, stop
from ui.widgets.controls import SidebarButton


class Sidebar(QFrame):
    tool_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(72)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("SidebarScroll")
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.verticalScrollBar().setSingleStep(72)
        content = QWidget()
        content.setObjectName("SidebarContent")
        layout = QVBoxLayout(content)
        self.button_layout = layout
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(4)
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll)
        self.buttons: list[SidebarButton] = []
        # Only workspace tools live here. Settings stays in the header, so the
        # rail does not expose duplicate destinations or placeholder actions.
        for icon_name, name in (("edit", "Editar"), ("images", "Páginas"),
                                ("layers", "Capas"), ("scan", "Procesar"),
                                ("script", "Guión"), ("text", "Texto"),
                                ("effects", "Efectos"), ("sparkles", "SFX")):
            button = SidebarButton(icon_name, name)
            button.selected.connect(self._select)
            layout.addWidget(button)
            self.buttons.append(button)
        layout.addStretch()
        # The bar slides from the old destination to the new one, so the eye
        # follows where it went.
        self.indicator = QFrame(content)
        self.indicator.setObjectName("RailIndicator")
        self.indicator.resize(3, 28)
        self.indicator.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._active: SidebarButton | None = None
        content.installEventFilter(self)
        self._select("Páginas")

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.LayoutRequest or event.type() == QEvent.Resize:
            self._place_indicator(animated=False)
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._place_indicator(animated=False)

    def _place_indicator(self, animated: bool) -> None:
        if self._active is None:
            return
        self.button_layout.activate()
        target = self._active.y() + (self._active.height() - self.indicator.height()) // 2
        if animated:
            animate(self, "indicator", self.indicator.y(), target, 160,
                    lambda value: self.indicator.move(0, int(round(value))))
        else:
            stop(self, "indicator")
            self.indicator.move(0, target)
        self.indicator.raise_()

    def _select(self, name: str) -> None:
        self.set_current(name, emit=True)

    def set_current(self, name: str, *, emit: bool = False) -> None:
        for button in self.buttons:
            button.set_active(button.tool_name == name)
            if button.tool_name == name:
                self.scroll.ensureWidgetVisible(button, 0, 12)
                moved = self._active is not button
                self._active = button
                if moved:
                    self._place_indicator(animated=self.isVisible())
        if emit:
            self.tool_changed.emit(name)
