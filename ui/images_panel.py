from __future__ import annotations

from collections import deque

from PySide6.QtCore import QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                               QMenu, QSizePolicy, QVBoxLayout, QWidget)

from core.image_manager import ImageManager
from core.project_manager import Page
from ui.theme import color
from ui.widgets.controls import ModernButton, StatusBadge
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
        super().setCurrentRow(self.source_to_row.get(source_index, source_index))

    def wheelEvent(self, event) -> None:
        # In the strip the wheel moves along the chapter.
        bar = self.horizontalScrollBar()
        delta = event.angleDelta()
        if not self.isWrapping() and bar.maximum() and not delta.x():
            bar.setValue(bar.value() - delta.y())
            event.accept()
            return
        super().wheelEvent(event)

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
            image = self.manager.thumbnail_image(self.path, 128)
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


class ImageListItem(QWidget):
    STATUS_FIELDS = (
        ("detected", "D", "Cajas detectadas"),
        ("ocr", "O", "OCR completado"),
        ("cleaned", "L", "Imagen limpiada"),
        ("translated", "T", "Traducción completada"),
        ("typeset", "R", "Página rotulada"),
        ("error", "!", "Error de proceso en esta página"),
    )

    CARD = QSize(116, 126)
    SHORT_CARD = QSize(92, 88)

    def __init__(self, page: Page) -> None:
        super().__init__()
        self.setObjectName("PageCard")
        layout = QVBoxLayout(self); layout.setContentsMargins(6, 6, 6, 4); layout.setSpacing(4)
        self.thumbnail = QLabel()
        self.thumbnail.setObjectName("PageThumbnail")
        self.thumbnail.setAlignment(Qt.AlignCenter)
        self.thumbnail.setPixmap(icon("images", color("disabled"), 28).pixmap(QSize(28, 28)))
        self._thumbnail_pixmap = None
        layout.addWidget(self.thumbnail)
        heading = QHBoxLayout(); heading.setContentsMargins(0, 0, 0, 0); heading.setSpacing(2)
        self.name = ElidedLabel(page.name); self.name.setObjectName("PageName")
        self.name.setProperty("kuro_i18n_ignore", True)
        self.name.setProperty("kuro_file_name", True)
        heading.addWidget(self.name, 1)
        self.more = ModernButton("", "LayerEye", icon_name="more"); self.more.setFixedSize(18, 18)
        self.more.setAccessibleName(f"Opciones de {page.name}")
        self.more.setToolTip("Opciones de imagen")
        heading.addWidget(self.more)
        layout.addLayout(heading)
        # Folder scanning already collected this metadata in a worker. Avoid
        # one extra disk access per card while the chapter list is built in Qt.
        size = f" · {page.size_label}" if page.path and page.size_label != "—" else ""
        dimensions = f"{page.width} × {page.height} px" if page.width else "Dimensiones pendientes"
        self.name.setToolTip(f"{page.path or page.name}\n{dimensions}{size}")
        self.badges = QWidget()
        state_row = QHBoxLayout(self.badges); state_row.setContentsMargins(0, 0, 0, 0); state_row.setSpacing(1)
        self.status_badges: dict[str, QLabel] = {}
        for key, short, tooltip in self.STATUS_FIELDS:
            badge = StatusBadge(short)
            badge.setObjectName("PageStatusBadge")
            badge.setProperty("done", False)
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedSize(16, 16)
            badge.setToolTip(tooltip)
            state_row.addWidget(badge)
            badge.setVisible(key != "error")
            self.status_badges[key] = badge
        state_row.addStretch()
        layout.addWidget(self.badges)
        self.set_short(False)

    def set_short(self, short: bool) -> None:
        """A low window shows the picture and the name; the letters wait."""
        size = self.SHORT_CARD if short else self.CARD
        self.setFixedSize(size)
        self.thumbnail.setFixedSize(size.width() - 12, 54 if short else 72)
        self.badges.setVisible(not short)
        if self._thumbnail_pixmap is not None:
            self.set_thumbnail(self._thumbnail_pixmap)

    def set_thumbnail(self, image) -> None:
        pixmap = QPixmap.fromImage(image) if hasattr(image, "format") else image
        if pixmap is None or pixmap.isNull():
            return
        self._thumbnail_pixmap = pixmap
        # Filled from the top: a long page would be a sliver if shown whole.
        size = self.thumbnail.size()
        filled = pixmap.scaled(size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        picture = QPixmap(size)
        picture.fill(Qt.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(picture.rect()), 6, 6)
        painter.setClipPath(shape)
        painter.drawPixmap((size.width() - filled.width()) // 2, 0, filled)
        painter.end()
        self.thumbnail.setPixmap(picture)

    def set_status(self, status: dict[str, bool | str]) -> None:
        state = tuple(bool(status.get(key, False)) for key in self.status_badges)
        error_message = str(status.get("error_message") or "Error de proceso en esta página")
        if getattr(self, "_status_state", None) == (state, error_message):
            return
        known = hasattr(self, "_status_state")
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
        outer = QHBoxLayout(self); outer.setContentsMargins(0, 4, 0, 4); outer.setSpacing(12)
        controls = QWidget()
        controls.setFixedWidth(208)
        outer.addWidget(controls)
        layout = QVBoxLayout(controls); layout.setContentsMargins(4, 2, 0, 2); layout.setSpacing(6)
        self.title = QLabel(f"Páginas ({len(pages)})")
        self.title.setObjectName("PagesHeading")
        heading = QHBoxLayout(); heading.setSpacing(6)
        heading.addWidget(self.title)
        self.legend = QLabel()
        self.legend.setPixmap(icon("info", color("text3"), 16).pixmap(16, 16))
        self.legend.setToolTip("D Detectada · O OCR · L Limpia · T Traducida · R Rotulada")
        self.legend.setAccessibleName("D Detectada · O OCR · L Limpia · T Traducida · R Rotulada")
        heading.addWidget(self.legend)
        heading.addStretch()
        layout.addLayout(heading)
        self.folder = ElidedLabel("Sin capítulo cargado")
        self.folder.setObjectName("Muted")
        self.folder.setMinimumWidth(0)
        self.folder.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.folder)
        filters = QHBoxLayout(); filters.setContentsMargins(0, 0, 0, 0); filters.setSpacing(4)
        self.grid_button = ModernButton("", "IconButton", icon_name="grid")
        self.grid_button.setToolTip("Ver las páginas en varias filas")
        self.grid_button.setAccessibleName("Ver las páginas en varias filas")
        self.list_button = ModernButton("", "IconButton", icon_name="strip")
        self.list_button.setToolTip("Ver las páginas en una fila")
        self.list_button.setAccessibleName("Ver las páginas en una fila")
        for button in (self.grid_button, self.list_button):
            button.setFixedSize(30, 30); filters.addWidget(button)
        self.list_button.setCheckable(True); self.list_button.setChecked(True)
        self.grid_button.setCheckable(True)
        self.grid_button.clicked.connect(lambda: self._set_view(True))
        self.list_button.clicked.connect(lambda: self._set_view(False))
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
        self.sort_button = ModernButton("", "IconButton", icon_name="arrow-down")
        self.sort_button.setToolTip("Invertir orden de visualización")
        self.sort_button.setAccessibleName("Invertir orden de visualización")
        self.sort_button.setFixedSize(30, 30)
        self.sort_button.clicked.connect(self._toggle_sort)
        filters.addWidget(self.sort_button)
        self._filter_row = QWidget(); self._filter_row.setLayout(filters)
        layout.addWidget(self._filter_row)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar página…")
        self.search.setAccessibleName("Buscar página")
        self.search.textChanged.connect(self._filter_edited)
        search_row.addWidget(self.search, 1)
        self.next_pending = ModernButton("", "IconButton", icon_name="chevron-right")
        self.next_pending.setFixedSize(30, 30)
        self.next_pending.setAccessibleName("Ir a la siguiente página pendiente")
        self.next_pending.setToolTip("Ir a la siguiente página pendiente del filtro (Ctrl+Alt+N)")
        self.next_pending.clicked.connect(self.select_next_pending)
        search_row.addWidget(self.next_pending)
        layout.addLayout(search_row)
        layout.addStretch()
        self.list = ProjectImageList()
        self.list.setObjectName("PageCards")
        self.list.setFlow(QListView.LeftToRight)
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
        self.list.folder_dropped.connect(self.folder_dropped)
        for bar in (self.list.verticalScrollBar(), self.list.horizontalScrollBar()):
            bar.valueChanged.connect(lambda _: self._queue_thumbnails())
        self.list.viewport_resized.connect(self._queue_thumbnails)
        outer.addWidget(self.list, 1)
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
        self._arrange()
        self.refresh_pages(pages)

    def refresh_pages(self, pages: list[Page]) -> None:
        self.pages = pages
        self.title.setText(f"Páginas ({len(pages)})")
        if pages and pages[0].path:
            folder_path = pages[0].path.parent
            self.folder.setText(f"Carpeta: {folder_path.name}")
            self.folder.setToolTip(str(folder_path))
        else:
            self.folder.setText("Sin capítulo cargado")
            self.folder.setToolTip("")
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
        for index in self._display_to_source:
            page = pages[index]
            item = QListWidgetItem()
            widget = ImageListItem(page)
            widget.set_short(self._short)
            widget.more.clicked.connect(lambda _, row=index: self._show_row_menu(row))
            item.setSizeHint(self._cell())
            self.list.addItem(item)
            self.list.setItemWidget(item, widget)
        if pages:
            self.list.setCurrentRow(0)
            self.list.scrollToItem(self.list.item(self.list.currentRow()))
        self.list.blockSignals(False)
        self._apply_filter()
        self._queue_thumbnails()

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
        completed = 0
        for index in range(len(self.pages)):
            widget = self.list.itemWidget(self.list.item(self.list.source_to_row[index]))
            status = statuses[index] if index < len(statuses) else {}
            if isinstance(widget, ImageListItem):
                widget.set_status(status)
            if status.get("typeset", False):
                completed += 1
        if self.pages:
            self.folder.setText(f"Carpeta: {self.pages[0].path.parent.name if self.pages[0].path else '—'} · {completed} rotuladas")
        self._apply_filter()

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
        """A card and the room for its selection outline."""
        card = ImageListItem.SHORT_CARD if self._short else ImageListItem.CARD
        return card + QSize(4, 4)

    def _set_view(self, grid: bool) -> None:
        self.grid_button.setChecked(grid)
        self.list_button.setChecked(not grid)
        self._arrange()

    def set_short(self, short: bool) -> None:
        if short != self._short:
            self._short = short
            self._arrange()

    def _show_filters(self) -> None:
        # A filter that hides pages is never hidden itself.
        self._filter_row.setVisible(
            not self._short or self.grid_button.isChecked() or self.filter.currentIndex() > 0)

    def _arrange(self) -> None:
        """One row that scrolls sideways, or two rows and a half that scroll down."""
        grid = self.grid_button.isChecked()
        cell = self._cell()
        self.list.setWrapping(grid)
        self.list.setSpacing(3)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if grid else Qt.ScrollBarAlwaysOff)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff if grid else Qt.ScrollBarAsNeeded)
        rows = int(cell.height() * 1.5) if grid else 0
        self.setFixedHeight(cell.height() + rows + 26)
        self.folder.setVisible(not self._short)
        self._show_filters()
        for row in range(self.list.count()):
            item = self.list.item(row)
            widget = self.list.itemWidget(item)
            if isinstance(widget, ImageListItem):
                widget.set_short(self._short)
                item.setSizeHint(cell)
        if self.list.currentItem() is not None:
            QTimer.singleShot(0, self, lambda: self.list.scrollToItem(self.list.currentItem())
                              if self.list.currentItem() is not None else None)
        self._queue_thumbnails()

    def _toggle_sort(self) -> None:
        self._reverse = not self._reverse
        self.sort_button.setIcon(icon("arrow-up" if self._reverse else "arrow-down"))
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
