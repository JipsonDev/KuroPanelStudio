"""Workspace composition and responsive panel placement, independent of editing logic."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QTabWidget, QWidget


class EditorWorkspace(QWidget):
    """Tools and pages at the left, the canvas, and the panels at the right.

    The right column is the panel of the tool with the layers always below it;
    the tool «Capas» gives the layers the whole column.
    """

    focus_changed = Signal(bool)
    start_changed = Signal(bool)
    dock_collapsed_changed = Signal(bool)
    layers_in_sight_changed = Signal(bool)

    COMPACT_WIDTH = 1180
    NARROW_WIDTH = 900
    # Below this height the panel of the tool needs the whole column.
    LAYERS_HEIGHT = 620
    LAYERS_SHARE = 280
    DOCK_WIDTH = 330

    def __init__(self, pages, layers, canvas, tools, navigation=None, parent=None):
        super().__init__(parent)
        root = QHBoxLayout(self)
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
        self.dock.setMinimumWidth(276)
        self.dock.setMaximumWidth(370)
        self.dock.addTab(tools, "Herramientas")
        # The tools at the left already name and switch these views.
        self.dock.tabBar().hide()
        self.dock.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.side = QSplitter(Qt.Vertical)
        self.side.setObjectName("SideColumn")
        self.side.setAttribute(Qt.WA_StyledBackground, True)
        self.side.setChildrenCollapsible(False)
        self.side.setHandleWidth(1)
        self.side.addWidget(self.dock)
        self.side.addWidget(self.layers_scroll)
        self.side.setStretchFactor(0, 1)
        self.side.setStretchFactor(1, 0)
        self.side.setMinimumWidth(276)
        self.side.setMaximumWidth(370)
        self.tools = tools
        self.pages = pages
        self.splitter.addWidget(canvas)
        self.splitter.addWidget(self.side)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.navigation = navigation
        if navigation is not None:
            root.addWidget(navigation)
        root.addWidget(pages)
        root.addWidget(self.splitter, 1)
        self.compact = False
        self.focus_mode = False
        self.start = False
        self.dock_collapsed = False
        self._open_sizes = None
        self._initial_split_applied = False
        self.layers_only = False
        self._layers_in_sight = False
        self.panel_only = False
        self._layers_height = self.LAYERS_SHARE
        self._layers_chosen = False  # dragged by hand: that height is kept
        self._sharing = False
        if isinstance(tools, QStackedWidget):
            tools.currentChanged.connect(lambda _index: self._share_side())
            for index in range(tools.count()):
                self._follow_panel(tools.widget(index))
            tools.widgetAdded.connect(lambda index: self._follow_panel(tools.widget(index)))
        self.side.splitterMoved.connect(self._remember_layers_height)
        self.layers_scroll.verticalScrollBar().rangeChanged.connect(
            lambda *_: QTimer.singleShot(0, self._settle_side))

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_split_applied:
            self._initial_split_applied = True
            QTimer.singleShot(0, self._apply_initial_split)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._share_side()

    def _remember_layers_height(self, *_):
        if not self.layers_only and self.layers_scroll.isVisible():
            self._layers_height = self.side.sizes()[1]
            self._layers_chosen = True

    def _follow_panel(self, panel) -> None:
        """A section that opens or closes changes what its panel needs."""
        if isinstance(panel, QScrollArea) and not panel.property("_shared"):
            panel.setProperty("_shared", True)
            panel.verticalScrollBar().rangeChanged.connect(lambda *_: QTimer.singleShot(0, self._settle_side))

    def _settle_side(self) -> None:
        if QApplication.mouseButtons() == Qt.NoButton:  # never under a drag of the divider
            self._share_side()

    def _panel_need(self) -> int:
        """Height the panel of the tool takes without scrolling."""
        panel = self.tools.currentWidget() if isinstance(self.tools, QStackedWidget) else self.tools
        if isinstance(panel, QScrollArea) and panel.widget() is not None:
            margins = panel.viewportMargins()
            return (panel.widget().sizeHint().height() + margins.top() + margins.bottom()
                    + 2 * panel.frameWidth())
        return panel.sizeHint().height() if panel is not None else 0

    def _layers_need(self) -> int:
        panel = self.layers_scroll.widget()
        if panel is None:
            return 0
        return panel.minimumSizeHint().height() + 2 * self.layers_scroll.frameWidth()

    def _share_side(self):
        """The layers keep their place under the tool while there is height for both."""
        both = self.height() >= self.LAYERS_HEIGHT and not self.panel_only
        self.dock.setVisible(not self.layers_only)
        self.layers_scroll.setVisible(self.layers_only or both)
        in_sight = self.height() >= self.LAYERS_HEIGHT and not self.layers_only
        if in_sight != self._layers_in_sight:
            self._layers_in_sight = in_sight
            self.layers_in_sight_changed.emit(in_sight)
        if both and not self.layers_only and not self._sharing:
            layers = min(self._layers_height, int(self.height() * (0.62 if self._layers_chosen else 0.4)))
            if not self._layers_chosen:
                # What the tool leaves empty is room for more layers.
                layers = max(layers, min(self.height() - self._panel_need(), int(self.height() * 0.62)))
            # Never less than what the layers need with the list at its smallest:
            # the rows of the images at the end were left out of sight.
            layers = max(layers, min(self._layers_need(), int(self.height() * 0.7)))
            if self.side.sizes() != [self.height() - layers, layers]:
                self._sharing = True
                try:
                    self.side.setSizes([self.height() - layers, layers])
                finally:
                    self._sharing = False

    def set_panel_only(self, alone: bool) -> None:
        """For a tool that is itself a list of the boxes, like the script."""
        if bool(alone) != self.panel_only:
            self.panel_only = bool(alone)
            self._share_side()

    def _side_visible(self) -> bool:
        return not self.start and not self.focus_mode and not self.dock_collapsed

    def _apply_initial_split(self):
        width = 300 if self.compact else self.DOCK_WIDTH
        self.splitter.setSizes([max(300, self.splitter.width() - width - 1), width])

    def adapt_to_width(self, width):
        if hasattr(self.pages, "set_short"):
            self.pages.set_short(width < self.NARROW_WIDTH)
        compact = width < self.COMPACT_WIDTH
        if compact == self.compact:
            return
        self.compact = compact
        if not compact and self.dock_collapsed:
            self.dock_collapsed = False
            self.side.setVisible(self._side_visible())
            self.dock_collapsed_changed.emit(False)

    def set_start(self, start: bool) -> None:
        """Without a page the start screen has all the room; a tool brings its panel."""
        if bool(start) == self.start:
            return
        self.start = bool(start)
        self.side.setVisible(self._side_visible())
        if self.navigation is not None:
            self.navigation.setVisible(not self.start)
        self.start_changed.emit(self.start)

    def _store_sizes(self):
        if self.side.isVisible():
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
        self.side.setVisible(self._side_visible())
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
        self.side.setVisible(self._side_visible())
        if not collapsed and not self.focus_mode:
            self._restore_sizes()
        self.dock_collapsed_changed.emit(collapsed)

    def show_panel(self, panel):
        self.set_start(False)
        self.set_focus_mode(False)
        self.set_dock_collapsed(False)
        layers_only = panel is self.layers_scroll
        if layers_only != self.layers_only:
            self._remember_layers_height()
            self.layers_only = layers_only
        if not layers_only:
            self.dock.setCurrentWidget(panel)
        self._share_side()

    def current_panel(self):
        return self.layers_scroll if self.layers_only else self.dock.currentWidget()

    def show_tools(self):
        self.show_panel(self.tools)
