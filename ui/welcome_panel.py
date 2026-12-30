"""Actionable, drop-enabled empty state for the canvas."""
from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget
from core.recent_chapters import when
from ui.motion import animate, spring
from ui.theme import color
from ui.widgets.controls import ModernButton, local_paths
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
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)


class RecentCard(QAbstractButton):
    """A chapter opened before: its first page, its name and when it was open."""

    removed = Signal(dict)
    WIDTH, PICTURE = 112, 132

    def __init__(self, entry: dict, picture: QPixmap | None, parent=None):
        super().__init__(parent)
        self.entry = entry
        self._picture = picture if picture is not None and not picture.isNull() else None
        self._heat = 0.0
        self._arrival = 1.0
        self.setObjectName("RecentCard")
        self.setFixedSize(self.WIDTH, self.PICTURE + 46)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        pages = int(entry.get("pages", 0))
        self.detail = f"{pages} página" + ("" if pages == 1 else "s")
        self.moment = when(float(entry.get("opened", 0.0)))
        self.setAccessibleName(f"Abrir {entry.get('title', '')}")
        self.setToolTip(f"{entry.get('path', '')}\n{self._word(self.detail)}")
        self.setProperty("kuro_i18n_ignore", True)
        self.remove = QToolButton(self)
        self.remove.setObjectName("RecentRemove")
        self.remove.setIcon(icon("x", color("text"), 12))
        self.remove.setIconSize(QSize(12, 12))
        self.remove.setFixedSize(22, 22)
        self.remove.move(self.WIDTH - 27, 5)
        self.remove.setCursor(Qt.ArrowCursor)
        self.remove.setToolTip("Quitar de recientes")
        self.remove.setAccessibleName("Quitar de recientes")
        self.remove.clicked.connect(lambda: self.removed.emit(self.entry))
        self.remove.hide()

    def arrive(self, delay: int) -> None:
        """Cards come in one after another the first time they are shown."""
        self._arrival = 0.0
        animate(self, "arrive", -delay / 260.0, 1.0, 260 + delay, self._set_arrival, curve=spring(1.2))

    def _set_arrival(self, value: float) -> None:
        self._arrival = max(0.0, value)  # past 1 the card is a touch above its place
        self.update()

    def _set_heat(self, value: float) -> None:
        self._heat = value
        self.update()

    def _sync_remove(self) -> None:
        self.remove.setVisible(self.underMouse() or self.hasFocus() or self.remove.hasFocus())

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        animate(self, "heat", self._heat, 1.0, 110, self._set_heat)
        self._sync_remove()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        animate(self, "heat", self._heat, 1.0 if self.hasFocus() else 0.0, 110, self._set_heat)
        self._sync_remove()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        animate(self, "heat", self._heat, 1.0, 110, self._set_heat)
        self._sync_remove()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        animate(self, "heat", self._heat, 1.0 if self.underMouse() else 0.0, 110, self._set_heat)
        self._sync_remove()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.removed.emit(self.entry)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(min(1.0, self._arrival))
        lift = (1.0 - self._arrival) * 10 - 2 * self._heat * (0 if self.isDown() else 1)
        frame = QRectF(1, 3 + lift, self.WIDTH - 2, self.PICTURE)
        shape = QPainterPath()
        shape.addRoundedRect(frame, 10, 10)
        painter.fillPath(shape, QColor(color("bg3")))
        painter.save()
        painter.setClipPath(shape)
        if self._picture is not None:
            scale = max(frame.width() / self._picture.width(), frame.height() / self._picture.height())
            width, height = frame.width() / scale, frame.height() / scale
            # The top of the page is what one remembers it by.
            source = QRectF((self._picture.width() - width) / 2, 0, width, height)
            painter.drawPixmap(frame, self._picture, source)
        else:
            glyph = icon("images", color("text3"), 28).pixmap(QSize(28, 28))
            painter.drawPixmap(int(frame.center().x() - 14), int(frame.center().y() - 14), glyph)
        if self.entry.get("kind") == "project":
            badge = QRectF(frame.left() + 6, frame.bottom() - 24, 62, 18)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 170))
            painter.drawRoundedRect(badge, 4, 4)
            font = painter.font()
            font.setPixelSize(10)
            font.setWeight(font.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(color("text")))
            painter.drawText(badge, Qt.AlignCenter, self._word("Proyecto"))
        painter.restore()
        cold, hot = QColor(color("page_edge")), QColor(color("accent"))
        line = QColor.fromRgbF(*(
            low + (high - low) * self._heat for low, high in zip(cold.getRgbF()[:3], hot.getRgbF()[:3])
        ))
        painter.setPen(QPen(line, 1 + self._heat * 0.6))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(frame, 10, 10)
        font = painter.font()
        font.setPixelSize(12)
        font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(color("text")))
        title = QFontMetrics(font).elidedText(str(self.entry.get("title", "")), Qt.ElideMiddle, self.WIDTH - 4)
        painter.drawText(QRectF(2, self.PICTURE + 9, self.WIDTH - 4, 16), Qt.AlignLeft | Qt.AlignVCenter, title)
        font.setPixelSize(11)
        font.setWeight(font.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(color("text3")))
        detail = QFontMetrics(font).elidedText(self._word(self.moment), Qt.ElideRight, self.WIDTH - 4)
        painter.drawText(QRectF(2, self.PICTURE + 26, self.WIDTH - 4, 16), Qt.AlignLeft | Qt.AlignVCenter, detail)

    def _word(self, text: str) -> str:
        from ui.i18n import translate_text
        translator = getattr(self.window(), "ui_translator", None)
        return translate_text(text, getattr(translator, "language", "es") or "es")


class WelcomePanel(QWidget):
    action_requested = Signal(str)
    paths_dropped = Signal(list)
    recent_requested = Signal(dict)
    recent_removed = Signal(dict)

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
        self.cards: list[RecentCard] = []
        self._shown: list[tuple] = []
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
        for text, action, glyph_name in (
            ("Abrir proyecto guardado", "open_project", "folder"), ("Abrir PSD o PSB", "open_psd", "layers"),
        ):
            button = ModernButton(text, "Ghost", icon_name=glyph_name)
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            others.addWidget(button)
        others.addStretch()
        layout.addLayout(others)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(column, 100)
        row.addStretch()
        outer.addLayout(row)
        self.recent = QWidget()
        self.recent.setObjectName("RecentChapters")
        recent = QVBoxLayout(self.recent)
        recent.setContentsMargins(0, 20, 0, 0)
        recent.setSpacing(10)
        heading = QLabel("Recientes")
        heading.setObjectName("SectionTitle")
        recent.addWidget(heading, 0, Qt.AlignHCenter)
        self._recent_row = QHBoxLayout()
        self._recent_row.setSpacing(12)
        self._recent_row.addStretch()
        self._recent_row.addStretch()
        recent.addLayout(self._recent_row)
        self.recent.hide()
        outer.addWidget(self.recent)
        outer.addStretch(3)

    def set_recent(self, entries: list[dict], pictures: dict[str, QPixmap] | None = None) -> None:
        """Show the chapters opened last; without any the section is not there."""
        pictures = pictures or {}
        shown = [(entry.get("kind"), entry.get("path"), entry.get("opened"),
                  entry.get("path", "") in pictures) for entry in entries]
        if shown == self._shown:
            return
        fresh = not self._shown and bool(shown) and self.isVisible()
        self._shown = shown
        for card in self.cards:
            self._recent_row.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        for index, entry in enumerate(entries):
            card = RecentCard(entry, pictures.get(entry.get("path", "")))
            card.clicked.connect(lambda _=False, value=entry: self.recent_requested.emit(value))
            card.removed.connect(self.recent_removed)
            self._recent_row.insertWidget(1 + index, card)
            self.cards.append(card)
            if fresh:
                card.arrive(index * 40)
        self.recent.setVisible(bool(entries))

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
        paths = local_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        self.paths_dropped.emit(paths)
        event.acceptProposedAction()
