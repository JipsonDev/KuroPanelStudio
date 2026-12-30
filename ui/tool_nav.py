"""The tools of the editor, in one column at the left of the window."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ui.widgets.controls import NavButton, SegmentedTrack


class ToolNav(SegmentedTrack):
    tool_changed = Signal(str)

    track, thumb = "bg2", "selected"
    radius, inset = 0, -10
    lifted = False

    # Pages are always in view beside this column and settings live in the
    # header, so only what changes the right panel is a destination.
    TOOLS = (
        ("scan", "Procesar"), ("script", "Guión"), ("text", "Texto"), ("burst", "SFX"),
        # Last: it comes and goes with the height, and the others must not move.
        ("layers", "Capas"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolColumn")
        self.setFixedWidth(68)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(2)
        self.buttons: list[NavButton] = []
        for icon_name, name in self.TOOLS:
            button = NavButton(icon_name, name)
            button.selected.connect(self._select)
            layout.addWidget(button)
            self.buttons.append(button)
        layout.addStretch()
        self.set_tool("Procesar")

    def _select(self, name: str) -> None:
        self.set_tool(name, emit=True)

    def set_tool(self, name: str, *, emit: bool = False) -> None:
        for button in self.buttons:
            button.set_active(button.tool_name == name)
            if button.tool_name == name:
                self.set_current(button)
        if emit:
            self.tool_changed.emit(name)

    def set_layers_in_sight(self, in_sight: bool) -> None:
        self.buttons[-1].setVisible(not in_sight)

    def set_icon_only(self, icon_only: bool) -> None:
        self.setFixedWidth(48 if icon_only else 68)
        for button in self.buttons:
            button.set_icon_only(icon_only)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # A low window keeps every tool in reach by dropping the names.
        icon_only = self.height() < 420
        if icon_only != (self.buttons[0].toolButtonStyle() == Qt.ToolButtonIconOnly):
            self.set_icon_only(icon_only)
