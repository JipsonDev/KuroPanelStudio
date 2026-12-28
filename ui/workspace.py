"""Workspace composition and responsive panel placement, independent of editing logic."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QScrollArea, QSplitter, QTabWidget, QVBoxLayout, QWidget


class EditorWorkspace(QWidget):
    """Canvas and tool panel side by side, with the page strip below both."""

    focus_changed = Signal(bool)
    start_changed = Signal(bool)
    dock_collapsed_changed = Signal(bool)

    COMPACT_WIDTH = 1180
    SHORT_HEIGHT = 600
    DOCK_WIDTH = 340

    def __init__(self, pages, layers, canvas, tools, inspector, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("WorkspaceSplitter")
        self.splitter.setChildrenCollapsible(False)
        # One line to the eye; Qt widens the grab of a handle this thin.
        self.splitter.setHandleWidth(1)
        self.layers_scroll = QScrollArea()
        self.layers_scroll.setObjectName("LayersScroll")
        self.layers_scroll.setWidgetResizable(True)
        self.layers_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.layers_scroll.setWidget(layers)
        self.dock = QTabWidget()
        self.dock.setObjectName("WorkspaceDock")
        self.dock.setAttribute(Qt.WA_StyledBackground, True)
        self.dock.setMinimumWidth(290)
        self.dock.setMaximumWidth(370)
        self.dock.addTab(tools, "Herramientas")
        self.dock.addTab(inspector, "Caja seleccionada")
        self.dock.addTab(self.layers_scroll, "Capas")
        # The tool bar at the top already names and switches these views.
        self.dock.tabBar().hide()
        self.tools = tools
        self.pages = pages
        self.splitter.addWidget(canvas)
        self.splitter.addWidget(self.dock)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        root.addWidget(self.splitter, 1)
        root.addWidget(pages)
        self.compact = False
        self.focus_mode = False
        self.start = False
        self.dock_collapsed = False
        self._open_sizes = None
        self._initial_split_applied = False

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_split_applied:
            self._initial_split_applied = True
            QTimer.singleShot(0, self._apply_initial_split)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # A low window keeps the page readable by giving up the status row.
        if hasattr(self.pages, "set_short"):
            self.pages.set_short(self.height() < self.SHORT_HEIGHT)

    def _apply_initial_split(self):
        width = 300 if self.compact else self.DOCK_WIDTH
        self.splitter.setSizes([max(300, self.splitter.width() - width - 1), width])

    def adapt_to_width(self, width):
        compact = width < self.COMPACT_WIDTH
        if compact == self.compact:
            return
        self.compact = compact
        if not compact and self.dock_collapsed:
            self.dock_collapsed = False
            self.dock.setVisible(not self.focus_mode and not self.start)
            self.dock_collapsed_changed.emit(False)

    def set_start(self, start: bool) -> None:
        """Without a page the start screen has all the room; a tool brings its panel."""
        if bool(start) == self.start:
            return
        self.start = bool(start)
        self.dock.setVisible(not self.start and not self.focus_mode and not self.dock_collapsed)
        self.start_changed.emit(self.start)

    def _store_sizes(self):
        if self.dock.isVisible():
            self._open_sizes = self.splitter.sizes()

    def _restore_sizes(self):
        if self._open_sizes:
            self.splitter.setSizes(self._open_sizes)

    def set_focus_mode(self, enabled):
        enabled = bool(enabled)
        if enabled == self.focus_mode:
            return
        if enabled:
            self._store_sizes()
        self.focus_mode = enabled
        self.dock.setVisible(not enabled and not self.dock_collapsed and not self.start)
        self.pages.setVisible(not enabled)
        if not enabled:
            self._restore_sizes()
        self.focus_changed.emit(enabled)

    def set_dock_collapsed(self, collapsed: bool) -> None:
        collapsed = bool(collapsed)
        if not self.compact or collapsed == self.dock_collapsed:
            return
        if collapsed:
            self._store_sizes()
        self.dock_collapsed = collapsed
        self.dock.setVisible(not collapsed and not self.focus_mode and not self.start)
        if not collapsed and not self.focus_mode:
            self._restore_sizes()
        self.dock_collapsed_changed.emit(collapsed)

    def show_panel(self, panel):
        self.set_start(False)
        self.set_focus_mode(False)
        self.set_dock_collapsed(False)
        self.dock.setCurrentWidget(panel)

    def show_tools(self):
        self.show_panel(self.tools)
