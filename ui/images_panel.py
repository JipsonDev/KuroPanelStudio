from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                               QMenu, QSizePolicy, QVBoxLayout, QWidget)

from core.image_manager import ImageManager
from core.project_manager import Page
from ui.theme import color
from ui.motion import animate, gliding
from ui.widgets.controls import EmptyFilter, ModernButton, StatusBadge, restyle
from ui.widgets.icons import icon


class ProjectImageList(QListWidget):
    folder_dropped = Signal(str)
    viewport_resized = Signal()
    delete_pressed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.source_to_row: dict[int, int] = {}

    def setCurrentRow(self, source_index: int) -> None:
        # MainWindow works in chapter order even when this view is reversed.
        with gliding(self.verticalScrollBar()):
            super().setCurrentRow(self.source_to_row.get(source_index, source_index))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.viewport_resized.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Delete and self.currentRow() >= 0:
            self.delete_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if path:
                    self.folder_dropped.emit(path)
                    event.acceptProposedAction()
                    return
        super().dropEvent(event)


class ThumbnailTask(QRunnable):
    """Decode a visible thumbnail off the UI thread; return a QImage, not a pixmap."""

    def __init__(self, manager, path, index, generation, finished) -> None:
        super().__init__()
        self.manager = manager
        self.path = path
        self.index = index
        self.generation = generation
        self.finished = finished

    def run(self) -> None:
        try:
            image = self.manager.thumbnail_image(self.path, 192)
        except (OSError, ValueError, RuntimeError):
            image = None
        self.finished.emit(self.index, self.generation, image)


class ElidedLabel(QLabel):
    """Keep long page names inside their card."""

    def __init__(self, value: str) -> None:
        super().__init__()
        self.full_text = value
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._fit_text()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_text()

    def setText(self, value: str) -> None:
        self.full_text = value
        self._fit_text()

    def _fit_text(self) -> None:
        available = max(0, self.contentsRect().width() - 2)
        # The number is what tells pages apart: drop the extension first, then
        # cut the middle.
        value = self.full_text
        if self.fontMetrics().horizontalAdvance(value) > available:
            stem = value.rsplit(".", 1)[0] if self.property("kuro_file_name") else value
            value = self.fontMetrics().elidedText(stem, Qt.ElideMiddle, available)
        if self.text() != value:
            super().setText(value)


class PageThumbnail(QLabel):
    """The picture of a page: dimmed, lit under the pointer, outlined if current."""

    _light = 0.0
    _cover = 0.0
    current = False

    def arrive(self) -> None:
        """The picture clears over its empty frame instead of popping in."""
        def draw(value: float) -> None:
            self._cover = value
            self.update()
        animate(self, "cover", 1.0 if self.isVisible() else 0.0, 0.0, 160, draw)

    def set_lit(self, lit: bool) -> None:
        def draw(value: float) -> None:
            self._light = value
            self.update()
        animate(self, "light", self._light, float(lit), 90, draw)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.property("loaded"):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect())
        if self._cover:
            veil = QColor(color("bg3"))
            veil.setAlphaF(self._cover)
            painter.setPen(Qt.NoPen)
            painter.setBrush(veil)
            painter.drawRoundedRect(area, 4, 4)
        if self._light and not self.current:
            # The page comes a little closer, inside its own frame.
            shape = QPainterPath()
            shape.addRoundedRect(area, 4, 4)
            painter.save()
            painter.setClipPath(shape)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            grow = 0.03 * self._light
            wider, taller = area.width() * grow, area.height() * grow
            picture = self.pixmap()
            painter.drawPixmap(area.adjusted(-wider, -taller, wider, taller), picture, QRectF(picture.rect()))
            painter.restore()
        if self.current:
            painter.setPen(QPen(QColor(color("accent")), 2))
            painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), 4, 4)
        else:
            # Dimmed, so the page being edited stands out in the column.
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 70 - int(55 * self._light)))
            painter.drawRoundedRect(area, 4, 4)


class ImageListItem(QWidget):
    STATUS_FIELDS = (
        ("detected", "Cajas detectadas"),
        ("ocr", "OCR completado"),
        ("cleaned", "Imagen limpiada"),
        ("translated", "Traducción completada"),
        ("typeset", "Página rotulada"),
        ("error", "Error de proceso en esta página"),
    )

    CARD = QSize(100, 154)
    SHORT_CARD = QSize(64, 104)

    def __init__(self, page: Page) -> None:
        super().__init__()
        self.setObjectName("PageCard")
        self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self); layout.setContentsMargins(4, 4, 4, 4); layout.setSpacing(4)
        self.thumbnail = PageThumbnail()
        self.thumbnail.setObjectName("PageThumbnail")
        self.thumbnail.setAlignment(Qt.AlignCenter)
        self.thumbnail.setPixmap(icon("images", color("disabled"), 28).pixmap(QSize(28, 28)))
        self._thumbnail_pixmap = None
        layout.addWidget(self.thumbnail)
        self.name = ElidedLabel(page.name); self.name.setObjectName("PageName")
        self.name.setProperty("kuro_i18n_ignore", True)
        self.name.setProperty("kuro_file_name", True)
        self.name.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.name)
        self.more = ModernButton("", "PageMore", self, icon_name="more"); self.more.setFixedSize(20, 20)
        self.more.setAccessibleName(f"Opciones de {page.name}")
        self.more.setToolTip("Opciones de imagen")
        # Over the picture, and only under the pointer; a right click opens it too.
        self.more.hide()
        # Folder scanning already collected this metadata in a worker. Avoid
        # one extra disk access per card while the chapter list is built in Qt.
        size = f" · {page.size_label}" if page.path and page.size_label != "—" else ""
        dimensions = f"{page.width} × {page.height} px" if page.width else "Dimensiones pendientes"
        self.name.setToolTip(f"{page.path or page.name}\n{dimensions}{size}")
        # One segment per step; a step done fills its segment.
        self.badges = QWidget()
        state_row = QHBoxLayout(self.badges); state_row.setContentsMargins(0, 0, 0, 0); state_row.setSpacing(1)
        self.status_badges: dict[str, QLabel] = {}
        for key, tooltip in self.STATUS_FIELDS:
            badge = StatusBadge("")
            badge.setAccessibleName(tooltip)
            badge.setObjectName("PageStatusBadge")
            badge.setProperty("done", False)
            badge.setProperty("error", False)
            if key == "error":
                # Not only a colour: a mark on the corner of the picture.
                badge.setText("!")
                badge.setAlignment(Qt.AlignCenter)
                badge.setParent(self.thumbnail)
                badge.setGeometry(4, 4, 18, 18)
                badge.setToolTip(tooltip)
                badge.hide()
                self.status_badges[key] = badge
                continue
            badge.setFixedHeight(3)
            badge.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            badge.setToolTip(tooltip)
            state_row.addWidget(badge, 1)
            self.status_badges[key] = badge
        layout.addWidget(self.badges)
        self.set_short(False)

    def enterEvent(self, event) -> None:
        self.more.show()
        self.more.raise_()
        self.thumbnail.set_lit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.more.hide()
        self.thumbnail.set_lit(False)
        super().leaveEvent(event)

    def set_short(self, short: bool) -> None:
        """A narrow window shows a smaller picture and the name; the steps wait."""
        size = self.SHORT_CARD if short else self.CARD
        self.setFixedSize(size)
        self.thumbnail.setFixedSize(size.width() - 8, 72 if short else 118)
        self.more.move(size.width() - 28, 8)
        self._short = short
        self._show_steps()
        if self._thumbnail_pixmap is not None:
            self.set_thumbnail(self._thumbnail_pixmap)

    def set_current(self, current: bool) -> None:
        if bool(self.property("current")) == current:
            return
        self.setProperty("current", current)
        restyle(self)
        self.thumbnail.current = current
        self.thumbnail.update()

    def _show_steps(self) -> None:
        # Its room stays, so every name is at the same height.
        keep = self.badges.sizePolicy()
        keep.setRetainSizeWhenHidden(not self._short)
        self.badges.setSizePolicy(keep)
        self.badges.setVisible(not self._short and bool(self.badges.property("started")))

    def set_thumbnail(self, image) -> None:
        pixmap = QPixmap.fromImage(image) if hasattr(image, "format") else image
        if pixmap is None or pixmap.isNull():
            return
        self._thumbnail_pixmap = pixmap
        # Filled from the top: a long page would be a sliver if shown whole.
        size = self.thumbnail.size()
        scale = self.devicePixelRatioF()
        filled = pixmap.scaled(size * scale, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        filled.setDevicePixelRatio(scale)
        picture = QPixmap(size * scale)
        picture.setDevicePixelRatio(scale)
        picture.fill(Qt.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        area = QRectF(0, 0, size.width(), size.height())
        shape.addRoundedRect(area, 4, 4)
        painter.setClipPath(shape)
        painter.drawPixmap(QPointF((size.width() - filled.width() / scale) / 2, 0), filled)
        painter.end()
        first = not self.thumbnail.property("loaded")
        self.thumbnail.setProperty("loaded", True)
        self.thumbnail.setPixmap(picture)
        if first:
            self.thumbnail.arrive()

    def set_status(self, status: dict[str, bool | str]) -> None:
        state = tuple(bool(status.get(key, False)) for key in self.status_badges)
        error_message = str(status.get("error_message") or "Error de proceso en esta página")
        if getattr(self, "_status_state", None) == (state, error_message):
            return
        known = hasattr(self, "_status_state")
        # An untouched page has no bar to show, and a finished one is all green.
        self.badges.setProperty("started", any(state[:-1]))
        self._show_steps()
        self._status_state = (state, error_message)
        for key, badge in self.status_badges.items():
            done = bool(status.get(key, False))
            error = key == "error" and bool(status.get("error", False))
            changed = badge.property("done") != done or badge.property("error") != error
            if key == "error" and badge.toolTip() != error_message:
                badge.setToolTip(error_message)
            if not changed:
                continue
            badge.setProperty("done", done)
            badge.setProperty("error", error)
            if key == "error":
                badge.setVisible(error)
            badge.style().unpolish(badge)
            badge.style().polish(badge)
            if done and known:
                badge.flash()


class ImagesPanel(QFrame):
    page_selected = Signal(int)
    page_remove_requested = Signal(int)
    folder_dropped = Signal(str)
    thumbnail_range_requested = Signal(int, int)
    thumbnail_decoded = Signal(int, int, object)

    def __init__(self, pages: list[Page], image_manager: ImageManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PageStrip")
        self.pages = pages
        self.image_manager = image_manager
        self._short = False
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        controls = QWidget()
        self._controls = controls
        outer.addWidget(controls)
        layout = QVBoxLayout(controls); layout.setContentsMargins(8, 8, 8, 6); layout.setSpacing(6)
        self.title = QLabel(f"Páginas ({len(pages)})")
        self.title.setObjectName("PagesHeading")
        heading = QHBoxLayout(); heading.setSpacing(6)
        heading.addWidget(self.title)
        heading.addStretch()
        self.more_button = ModernButton("", "LayerEye", icon_name="more")
        self.more_button.setFixedSize(28, 28)
        self.more_button.setToolTip("Vista y orden de las páginas")
        self.more_button.setAccessibleName("Vista y orden de las páginas")
        view_menu = QMenu(self.more_button)
        self.grid_action = view_menu.addAction("Ver las páginas en dos columnas")
        self.grid_action.setCheckable(True)
        self.grid_action.toggled.connect(lambda _on: self._arrange())
        self.sort_action = view_menu.addAction("Invertir orden de visualización")
        self.sort_action.setCheckable(True)
        self.sort_action.triggered.connect(self._toggle_sort)
        self.more_button.setMenu(view_menu)
        heading.addWidget(self.more_button)
        layout.addLayout(heading)
        filters = QHBoxLayout(); filters.setContentsMargins(0, 0, 0, 0); filters.setSpacing(4)
        self.filter = QComboBox()
        self.filter.setProperty("kuro_i18n_choices", True)
        for label in [
            "Todas", "Sin detectar", "Pendiente OCR", "Pendiente traducción",
            "Pendiente limpieza", "Con error", "Sin rotular", "Rotuladas",
        ]:
            self.filter.addItem(label, label)
        self.filter.setAccessibleName("Filtrar páginas")
        self.filter.setToolTip(self.filter.currentText())
        self.filter.currentTextChanged.connect(self.filter.setToolTip)
        self.filter.setMinimumWidth(0)
        self.filter.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.filter.currentIndexChanged.connect(self._filter_edited)
        filters.addWidget(self.filter, 1)
        self.next_pending = ModernButton("", "IconButton", icon_name="chevron-right")
        self.next_pending.setFixedSize(30, 30)
        self.next_pending.setAccessibleName("Ir a la siguiente página pendiente")
        self.next_pending.setToolTip("Ir a la siguiente página pendiente del filtro (Ctrl+Alt+N)")
        self.next_pending.clicked.connect(self.select_next_pending)
        filters.addWidget(self.next_pending)
        self._filter_row = QWidget(); self._filter_row.setLayout(filters)
        layout.addWidget(self._filter_row)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar…")
        self.search.setAccessibleName("Buscar página")
        self.search.textChanged.connect(self._filter_edited)
        layout.addWidget(self.search)
        self.no_matches = EmptyFilter("Ninguna página con este filtro")
        self.no_matches.cleared.connect(self._clear_filters)
        self.list = ProjectImageList()
        self.list.setObjectName("PageCards")
        self.list.setFlow(QListView.TopToBottom)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setDragDropMode(QAbstractItemView.NoDragDrop)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        self.list.delete_pressed.connect(
            lambda: (self.page_remove_requested.emit(self._display_to_source[self.list.currentRow()])
                     if 0 <= self.list.currentRow() < len(self._display_to_source) else None)
        )
        self.list.currentRowChanged.connect(
            lambda row: self.page_selected.emit(self._display_to_source[row]
                                              if 0 <= row < len(self._display_to_source) else -1)
        )
        self.list.currentRowChanged.connect(self._mark_current)
        self.list.folder_dropped.connect(self.folder_dropped)
        for bar in (self.list.verticalScrollBar(), self.list.horizontalScrollBar()):
            bar.valueChanged.connect(lambda _: self._queue_thumbnails())
        self.list.viewport_resized.connect(self._queue_thumbnails)
        outer.addWidget(self.list, 1)
        outer.addWidget(self.no_matches, 1)
        self._statuses: list[dict[str, bool | str]] = []
        self._display_to_source: list[int] = []
        self._loaded_thumbnails: set[int] = set()
        self._thumbnail_candidates: deque[int] = deque()
        self._thumbnail_queue_dirty = True
        self._thumbnail_generation = 0
        self._thumbnail_pool = QThreadPool(self)
        self._thumbnail_pool.setMaxThreadCount(2)
        self.thumbnail_decoded.connect(self._thumbnail_ready)
        self._thumbnail_timer = QTimer(self)
        self._thumbnail_timer.setSingleShot(True)
        self._thumbnail_timer.timeout.connect(self.request_visible_thumbnails)
        self._reverse = False
        self._status_paths: list = []
        self._cards_pending: deque[int] = deque()
        self._card_timer = QTimer(self)
        self._card_timer.setSingleShot(True)
        self._card_timer.timeout.connect(lambda: self._build_cards(3))
        self._arrange()
        self.refresh_pages(pages)

    def refresh_pages(self, pages: list[Page]) -> None:
        if [page.path for page in pages] != self._status_paths:
            # The marks of one chapter say nothing about another.
            self._statuses = []
        self._status_paths = [page.path for page in pages]
        self.pages = pages
        self._show_title()
        if pages and pages[0].path:
            self.title.setToolTip(str(pages[0].path.parent))
        else:
            self.title.setToolTip("")
        self.list.blockSignals(True)
        self.list.clear()
        self._loaded_thumbnails.clear()
        self._thumbnail_candidates.clear()
        self._thumbnail_queue_dirty = True
        self._thumbnail_generation += 1
        self._display_to_source = list(range(len(pages)))
        if self._reverse:
            self._display_to_source.reverse()
        self.list.source_to_row = {source: row for row, source in enumerate(self._display_to_source)}
        for _index in self._display_to_source:
            item = QListWidgetItem()
            item.setSizeHint(self._cell())
            self.list.addItem(item)
        # A card takes some milliseconds: the first screens now, the rest
        # between events, so a long chapter opens without freezing.
        self._cards_pending = deque(self._display_to_source)
        self._build_cards(self.FIRST_CARDS)
        if pages:
            self.list.setCurrentRow(0)
            self.list.scrollToItem(self.list.item(self.list.currentRow()))
        self.list.blockSignals(False)
        self._mark_current(self.list.currentRow())
        self._apply_filter()
        self._arrange()

    FIRST_CARDS = 24

    def _build_cards(self, amount: int) -> None:
        for _ in range(min(amount, len(self._cards_pending))):
            self._build_card(self._cards_pending.popleft())
        if self._cards_pending:
            self._card_timer.start(0)

    def _build_card(self, index: int) -> None:
        row = self.list.source_to_row[index]
        widget = ImageListItem(self.pages[index])
        widget.set_short(self._short)
        widget.more.clicked.connect(lambda _, row=index: self._show_row_menu(row))
        if index < len(self._statuses):
            widget.set_status(self._statuses[index])
        self.list.setItemWidget(self.list.item(row), widget)
        widget.set_current(row == self.list.currentRow())

    def _mark_current(self, row: int) -> None:
        for index in range(self.list.count()):
            widget = self.list.itemWidget(self.list.item(index))
            if isinstance(widget, ImageListItem):
                widget.set_current(index == row)

    def request_visible_thumbnails(self) -> None:
        """Decode only visible thumbnails and yield between rows."""
        if not self.isVisible():
            return
        if self._thumbnail_queue_dirty:
            viewport = self.list.viewport().rect()
            self._thumbnail_candidates = deque(
                index for index in self._display_to_source
                if self.pages[index].path is not None
                and index not in self._loaded_thumbnails
                and not self.list.item(self.list.source_to_row[index]).isHidden()
                and self.list.visualItemRect(self.list.item(self.list.source_to_row[index])).intersects(viewport)
            )
            self._thumbnail_queue_dirty = False
        while self._thumbnail_candidates:
            index = self._thumbnail_candidates.popleft()
            if index in self._loaded_thumbnails:
                continue
            if index in self._cards_pending:  # scrolled there before its turn
                self._cards_pending.remove(index)
                self._build_card(index)
            self._loaded_thumbnails.add(index)
            page = self.pages[index]
            if page.path:
                self._thumbnail_pool.start(ThumbnailTask(
                    self.image_manager, page.path, index,
                    self._thumbnail_generation, self.thumbnail_decoded,
                ))
            if self._thumbnail_candidates:
                self._thumbnail_timer.start(20)
            break

    def _thumbnail_ready(self, index: int, generation: int, image) -> None:
        if generation == self._thumbnail_generation and image is not None:
            self.set_thumbnail(index, image)

    def _queue_thumbnails(self):
        self._thumbnail_queue_dirty = True
        self._thumbnail_timer.start(20)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._queue_thumbnails()

    def set_thumbnail(self, index: int, image) -> None:
        if index in self.list.source_to_row:
            widget = self.list.itemWidget(self.list.item(self.list.source_to_row[index]))
            if isinstance(widget, ImageListItem):
                widget.set_thumbnail(image)

    def set_statuses(self, statuses: list[dict[str, bool | str]]) -> None:
        self._statuses = statuses
        for index in range(len(self.pages)):
            widget = self.list.itemWidget(self.list.item(self.list.source_to_row[index]))
            status = statuses[index] if index < len(statuses) else {}
            if isinstance(widget, ImageListItem):
                widget.set_status(status)
        self._apply_filter()

    def _clear_filters(self) -> None:
        self.search.clear()
        self.filter.setCurrentIndex(0)

    def _filter_edited(self, *_args) -> None:
        self._apply_filter()
        item = self.list.currentItem()
        if item is not None and not item.isHidden():
            self.list.scrollToItem(item)

    def _apply_filter(self) -> None:
        query = self.search.text().strip().casefold()
        choice = self.filter.currentData()
        visible_indices = []
        for index, page in enumerate(self.pages):
            status = self._statuses[index] if index < len(self._statuses) else {}
            if choice == "Sin detectar":
                matches = not status.get("detected", False)
            elif choice == "Pendiente OCR":
                matches = status.get("detected", False) and not status.get("ocr", False)
            elif choice == "Pendiente traducción":
                matches = status.get("ocr", False) and not status.get("translated", False)
            elif choice == "Pendiente limpieza":
                matches = status.get("detected", False) and not status.get("cleaned", False)
            elif choice == "Con error":
                matches = status.get("error", False)
            elif choice == "Sin rotular":
                matches = not status.get("typeset", False)
            elif choice == "Rotuladas":
                matches = status.get("typeset", False)
            else:
                matches = True
            visible = (not query or query in page.name.casefold()) and bool(matches)
            item = self.list.item(self.list.source_to_row[index])
            if item.isHidden() == visible:
                item.setHidden(not visible)
            if visible and (choice != "Todas" or not status.get("typeset", False)):
                visible_indices.append(index)
        self._pending_indices = visible_indices
        nothing = bool(self.pages) and all(self.list.item(row).isHidden() for row in range(self.list.count()))
        self.no_matches.setVisible(nothing)
        self.list.setVisible(not nothing)
        self.next_pending.setEnabled(bool(visible_indices))
        self._show_filters()
        self._queue_thumbnails()

    def select_next_pending(self) -> None:
        candidates = getattr(self, "_pending_indices", [])
        if not candidates:
            return
        row = self.list.currentRow()
        current = self._display_to_source[row] if 0 <= row < len(self._display_to_source) else -1
        target = next((index for index in candidates if index > current), candidates[0])
        self.list.setCurrentRow(target)
        self.list.scrollToItem(self.list.item(self.list.source_to_row[target]))

    def _cell(self) -> QSize:
        """A card and a little air."""
        card = ImageListItem.SHORT_CARD if self._short else ImageListItem.CARD
        return card + QSize(4, 6)

    def set_short(self, short: bool) -> None:
        if short != self._short:
            self._short = short
            self._show_title()
            self._arrange()

    # Up to here every page is in sight, and there is nothing to look for.
    FEW_PAGES = 8

    def _show_filters(self) -> None:
        # A filter or a search that hides pages is never hidden itself.
        many = len(self.pages) > self.FEW_PAGES
        self.search.setVisible(many or bool(self.search.text()))
        self._filter_row.setVisible(
            self.filter.currentIndex() > 0
            or many and not self._short)

    def _show_title(self) -> None:
        self.title.setText(str(len(self.pages)) if self._short else f"Páginas ({len(self.pages)})")
        self.title.setAccessibleName(f"Páginas ({len(self.pages)})")

    def _arrange(self) -> None:
        """One column, or two for a long chapter; both scroll down."""
        columns = 2 if self.grid_action.isChecked() else 1
        cell = self._cell()
        self.list.setFlow(QListView.LeftToRight if columns > 1 else QListView.TopToBottom)
        self.list.setWrapping(columns > 1)
        self.list.setSpacing(2)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Without a chapter there is no column: the start screen uses the room.
        self.setFixedWidth(columns * (cell.width() + 4) + 24 if self.pages else 0)
        self._show_filters()
        for row in range(self.list.count()):
            item = self.list.item(row)
            widget = self.list.itemWidget(item)
            item.setSizeHint(cell)  # its card may still be waiting to be built
            if isinstance(widget, ImageListItem):
                widget.set_short(self._short)
        if self.list.currentItem() is not None:
            QTimer.singleShot(0, self, lambda: self.list.scrollToItem(self.list.currentItem())
                              if self.list.currentItem() is not None else None)
        self._queue_thumbnails()

    def _toggle_sort(self) -> None:
        self._reverse = not self._reverse
        selected = self._display_to_source[self.list.currentRow()] if self.list.currentRow() >= 0 else 0
        self.refresh_pages(self.pages)
        self.list.setCurrentRow(selected)
        self.set_statuses(self._statuses)

    def select_page(self, index: int) -> None:
        """Select a page by its position in the chapter, whatever the list order."""
        # The list's setCurrentRow already maps chapter order to its row.
        self.list.setCurrentRow(index)

    def _show_row_menu(self, index: int) -> None:
        if index not in self.list.source_to_row:
            return
        row = self.list.source_to_row[index]
        widget = self.list.itemWidget(self.list.item(row))
        menu = QMenu(self)
        menu.addAction("Abrir página", lambda: self.select_page(index))
        menu.addSeparator()
        menu.addAction(icon("trash", color("error")), "Quitar del capítulo…  (Supr)",
                       lambda: self.page_remove_requested.emit(index))
        if widget is not None:
            menu.exec(widget.mapToGlobal(widget.rect().bottomRight()))

    def _show_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is not None:
            self._show_row_menu(self._display_to_source[self.list.row(item)])
