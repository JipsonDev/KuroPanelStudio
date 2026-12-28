"""The tools of the editor, in one bar at the top of the window."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ui.widgets.controls import NavButton, SegmentedTrack


class ToolNav(SegmentedTrack):
    tool_changed = Signal(str)

    track, thumb = "bg2", "accent"
    radius, inset = 13, 4

    # Pages are always in view below the canvas and settings live in the header,
    # so only what changes the right panel is a destination.
    TOOLS = (
        ("layers", "Capas"), ("edit", "Editar"), ("scan", "Procesar"), ("script", "Guión"),
        ("text", "Texto"), ("effects", "Efectos"), ("sparkles", "SFX"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(44)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)
        self.buttons: list[NavButton] = []
        for icon_name, name in self.TOOLS:
            button = NavButton(icon_name, name)
            button.selected.connect(self._select)
            layout.addWidget(button)
            self.buttons.append(button)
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

    def set_icon_only(self, icon_only: bool) -> None:
        for button in self.buttons:
            button.set_icon_only(icon_only)
