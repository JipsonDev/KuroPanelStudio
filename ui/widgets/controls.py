from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QAbstractSpinBox, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QSizePolicy, QSlider, QStyle, QStyleOptionComboBox, QStyleOptionSlider, QStylePainter, QToolButton, QVBoxLayout, QWidget,
)
from ui.motion import animate, motion_enabled, reveal, spring
from ui.theme import color
from ui.widgets.icons import icon, spaced

_KEYBOARD_FOCUS = {Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason}
# Coming back from another window or a menu is not a new choice of focus.
_RETURNING_FOCUS = {Qt.ActiveWindowFocusReason, Qt.PopupFocusReason}


def restyle(widget: QWidget) -> None:
    """Apply the stylesheet again after a property changed, labels inside included."""
    for current in (widget, *widget.findChildren(QLabel)):
        current.style().unpolish(current)
        current.style().polish(current)
        current.update()


def local_paths(mime) -> list[str]:
    """Every file or folder being dropped, in the order they come."""
    return [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]


class ButtonFeedback:
    """Hover, press and keyboard focus painted over a styled button.

    The ring appears only when the focus came from the keyboard: after a click
    it made the last button used look selected.
    """

    _hover = 0.0
    _ring = False
    _radius = 8
    _ripple = 0.0
    _touch = QPointF()
    _ripples = True

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self.isEnabled():
            animate(self, "hover", self._hover, 1.0, 90, self._set_hover)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        animate(self, "hover", self._hover, 0.0, 90, self._set_hover)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        animate(self, "hover", 0.0, 0.0, 0, self._set_hover)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange and not self.isEnabled():
            animate(self, "hover", 0.0, 0.0, 0, self._set_hover)

    def mousePressEvent(self, event) -> None:
        if self._ripples and event.button() == Qt.LeftButton and self.isEnabled():
            self._touch = event.position()
            animate(self, "ripple", 1.0, 0.0, 220, self._set_ripple)
        super().mousePressEvent(event)

    def _set_ripple(self, value: float) -> None:
        """The dimming a press leaves, let go of as in iOS; 1 is its start and 0 its end."""
        self._ripple = value
        self.update()

    def pulse(self) -> None:
        """The same wave for a shortcut: the key answers on its button."""
        if self.isVisible():
            self._touch = QPointF(self.rect().center())
            animate(self, "ripple", 1.0, 0.0, 220, self._set_ripple)

    def focusInEvent(self, event) -> None:
        if event.reason() not in _RETURNING_FOCUS:
            self._ring = event.reason() in _KEYBOARD_FOCUS
        super().focusInEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        pressed = self.isDown() and self.isEnabled()
        ring = self._ring and self.hasFocus()
        if not (self._hover or pressed or ring or self._ripple):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect())
        if self._hover or pressed:
            wash = QColor(255, 255, 255, int((40 if self.objectName() == "Primary" else 18) * self._hover))
            if pressed:
                wash = QColor(0, 0, 0, 50 if self.objectName() == "Primary" else 70)
            painter.setPen(Qt.NoPen)
            painter.setBrush(wash)
            painter.drawRoundedRect(area, self._radius, self._radius)
        if self._ripple:
            shape = QPainterPath()
            shape.addRoundedRect(area, self._radius, self._radius)
            painter.save()
            painter.setClipPath(shape)
            painter.setPen(Qt.NoPen)
            # The whole button dims and lets go: no wave travelling from the pointer.
            painter.setBrush(QColor(0, 0, 0, int(46 * self._ripple)))
            painter.drawRect(area)
            painter.restore()
        if ring:
            painter.setBrush(Qt.NoBrush)
            if self.objectName() == "Primary":
                painter.setPen(QPen(QColor(color("on_accent")), 2))
                painter.drawRoundedRect(area.adjusted(3, 3, -3, -3), self._radius - 2, self._radius - 2)
            else:
                painter.setPen(QPen(QColor(color("accent")), 2))
                painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), self._radius, self._radius)
        painter.end()


class SpacedIcon:
    """Keeps the icon a little away from the text while there is any text."""

    _glyph: QIcon | None = None
    _glyph_size = 16

    def setIcon(self, value: QIcon) -> None:
        self._glyph = value
        self._place_icon()

    def setIconSize(self, size: QSize) -> None:
        self._glyph_size = size.height()
        self._place_icon()

    def setText(self, text: str) -> None:
        super().setText(text)
        self._place_icon()

    def _shows_text(self) -> bool:
        return bool(self.text())

    def _place_icon(self) -> None:
        if self._glyph is None:
            return
        size, gap = self._glyph_size, 4 if self._shows_text() else 0
        super().setIconSize(QSize(size + gap, size))
        super().setIcon(spaced(self._glyph, size, gap) if gap and not self._glyph.isNull() else self._glyph)


class ModernButton(SpacedIcon, ButtonFeedback, QPushButton):
    # Icon colour by role: white on blue, blue on the quieter main action.
    _ICON_COLORS = {"Primary": "on_accent", "Coral": "on_accent", "Accent": "accent_text"}
    confirmed = Signal()
    _confirming: QTimer | None = None
    _own_glyph: QIcon | None = None

    def __init__(self, text: str = "", role: str = "", parent: QWidget | None = None, icon_name: str | None = None) -> None:
        super().__init__(text, parent)
        if role:
            self.setObjectName(role)
        self.setCursor(Qt.PointingHandCursor)
        if icon_name:
            self.setIcon(icon(icon_name, color(self._ICON_COLORS.get(role, "text2"))))


    def confirm(self, milliseconds: int = 1200) -> None:
        """Answer on the button itself: a check for a moment, then its own icon."""
        if self._confirming is None:
            self._confirming = QTimer(self)
            self._confirming.setSingleShot(True)
            self._confirming.timeout.connect(self._end_confirm)
        if not self._confirming.isActive():
            self._own_glyph = self._glyph
        self.setIcon(icon("check", color("success")))
        self._confirming.start(milliseconds)

    def is_confirming(self) -> bool:
        return self._confirming is not None and self._confirming.isActive()

    def _end_confirm(self) -> None:
        self.setIcon(self._own_glyph if self._own_glyph is not None else QIcon())
        self.confirmed.emit()


class SaveButton(ModernButton):
    """«Guardar» with a dot while there are changes to save."""

    _dot = 0.0

    def set_dirty(self, dirty: bool) -> None:
        def draw(value: float) -> None:
            self._dot = value
            self.update()
        # It appears softly; saving takes it away at once.
        animate(self, "dot", self._dot, float(dirty), 120 if dirty else 0, draw)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._dot <= 0 or self.is_confirming():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        tint = QColor(color("warning"))
        tint.setAlphaF(min(1.0, self._dot))
        painter.setBrush(tint)
        painter.drawEllipse(QRectF(self.width() - 9, 4, 6, 6))


class WheelGuard(QObject):
    """The wheel over a value scrolls the panel instead of changing the value."""

    def __init__(self, root: QWidget) -> None:
        super().__init__(root)
        for kind in (QAbstractSpinBox, QComboBox, QSlider):
            for field in root.findChildren(kind):
                field.setFocusPolicy(Qt.StrongFocus)  # the wheel used to give it the focus too
                field.installEventFilter(self)

    def eventFilter(self, field, event) -> bool:
        if event.type() == QEvent.Wheel and not (isinstance(field, QAbstractSpinBox) and field.hasFocus()):
            event.ignore()  # so it goes on to the scroll area
            return True
        return False


class PanelVeil(QWidget):
    """Covers a panel that has just changed and clears, so the change is seen."""

    def __init__(self, panel: QWidget) -> None:
        super().__init__(panel)
        self._cover = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def play(self) -> None:
        if not motion_enabled() or not self.parentWidget().isVisible():
            return
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        animate(self, "cover", 1.0, 0.0, 180, self._draw, self.hide)

    def _draw(self, value: float) -> None:
        self._cover = value
        self.update()

    def paintEvent(self, event) -> None:
        tint = QColor(color("bg2"))
        tint.setAlphaF(self._cover)
        QPainter(self).fillRect(self.rect(), tint)


class LinkedRow:
    """A row that lights up while its box is under the pointer on the page."""

    _link = 0.0

    def set_linked(self, linked: bool) -> None:
        def draw(value: float) -> None:
            self._link = value
            self.update()
        animate(self, "link", self._link, float(linked), 90, draw)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._link > 0:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, int(24 * self._link)))
            painter.drawRoundedRect(QRectF(self.rect()), 6, 6)


class ValueSlider(QSlider):
    """Takes the value where it is clicked; a double click returns to neutral."""

    _halo = 0.0

    def __init__(self, neutral: int, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Horizontal, parent)
        self.neutral = neutral
        self.setMinimumHeight(22)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Doble clic: volver al valor inicial")
        self.sliderReleased.connect(lambda: None if self.underMouse() else self._glow(False))

    def _rects(self) -> tuple[QRectF, QRectF]:
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        return tuple(QRectF(self.style().subControlRect(QStyle.CC_Slider, option, part, self))
                     for part in (QStyle.SC_SliderGroove, QStyle.SC_SliderHandle))

    def _glow(self, on: bool) -> None:
        def draw(value: float) -> None:
            self._halo = value
            self.update()
        animate(self, "halo", self._halo, float(on), 90, draw)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self.isEnabled():
            self._glow(True)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if not self.isSliderDown():
            self._glow(False)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            groove, handle = self._rects()
            if not handle.contains(event.position()):
                self.setSliderPosition(QStyle.sliderValueFromPosition(
                    self.minimum(), self.maximum(),
                    int(event.position().x() - groove.x() - handle.width() / 2),
                    int(groove.width() - handle.width())))
        super().mousePressEvent(event)  # the handle is under the pointer now: Qt drags it

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.setSliderDown(False)
            self.setValue(self.neutral)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._halo > 0 and self.isEnabled():
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            tint = QColor(color("accent"))
            tint.setAlphaF(0.55 * self._halo)
            painter.setPen(QPen(tint, 3))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(self._rects()[1].center(), 8.0, 8.0)


class EmptyFilter(QWidget):
    """What a search or a filter without results shows instead of nothing."""

    cleared = Signal()

    def __init__(self, text: str) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 24, 8, 8)
        layout.setSpacing(8)
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        layout.addWidget(label)
        button = ModernButton("Ver todo", "Ghost")
        button.clicked.connect(self.cleared)
        layout.addWidget(button, 0, Qt.AlignHCenter)
        layout.addStretch()
        self.hide()


class SectionTitle(QLabel):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setObjectName("SectionTitle")


class ElidedText(QLabel):
    """Ends a long line in «…» only when drawing it; ``text()`` stays whole."""

    def paintEvent(self, event) -> None:
        area = self.contentsRect()
        shown = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, area.width())
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(area, int(self.alignment() | Qt.TextSingleLine), shown)


class ElidedComboBox(QComboBox):
    """A choice that ends in «…» when it does not fit, never half a letter."""

    def paintEvent(self, _event) -> None:
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        room = self.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, self)
        option.currentText = option.fontMetrics.elidedText(option.currentText, Qt.ElideRight, room.width() - 4)
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.CC_ComboBox, option)
        painter.drawControl(QStyle.CE_ComboBoxLabel, option)


class PanelHeading(QLabel):
    """First line of every panel, at the same height so tools change without a jump."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setObjectName("PanelHeading")
        self.setFixedHeight(28)


def align_form(form: QFormLayout) -> None:
    """Names in the middle of their field and away from it."""
    form.setHorizontalSpacing(16)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    for row in range(form.rowCount()):
        label = form.itemAt(row, QFormLayout.LabelRole)
        if label is not None and label.widget() is not None:
            label.widget().setMinimumHeight(30)
        field = form.itemAt(row, QFormLayout.FieldRole)
        if field is not None and field.layout() is not None:
            field.layout().setSpacing(8)  # would take none from the form


class StatusLine(QLabel):
    """«●  text» whose wrapped lines stay beside the dot instead of under it."""

    _MARK = "\u25cf  "

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setObjectName("StatusLabel")
        self.setWordWrap(True)

    def _copy(self) -> tuple[int, str]:
        text = self.text()
        if not text.startswith(self._MARK):
            return 0, text
        return self.fontMetrics().horizontalAdvance(self._MARK), text[len(self._MARK):]

    def heightForWidth(self, width: int) -> int:
        indent, text = self._copy()
        margins = self.contentsMargins()
        room = max(1, width - indent - margins.left() - margins.right())
        return self.fontMetrics().boundingRect(
            0, 0, room, 10000, int(Qt.TextWordWrap), text,
        ).height() + margins.top() + margins.bottom()

    def paintEvent(self, event) -> None:
        indent, text = self._copy()
        area = self.contentsRect()
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        if indent:
            painter.drawText(area, int(Qt.AlignLeft | Qt.AlignTop), self._MARK)
        painter.drawText(area.adjusted(indent, 0, 0, 0), int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), text)


def field_row(layout: QVBoxLayout, label: str | QLabel, field: QWidget, width: int = 104) -> QLabel:
    """A short value beside its name: half the height of one above the other."""
    caption = label if isinstance(label, QLabel) else QLabel(label)
    caption.setObjectName("FieldLabel")
    caption.setWordWrap(True)
    caption.setBuddy(field)
    field.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    field.setFixedWidth(width)
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    row.addWidget(caption, 1)
    row.addWidget(field)
    layout.addLayout(row)
    return caption


def _rotated(name: str, tint: str, size: int, angle: float) -> QPixmap:
    source = icon(name, tint, size).pixmap(QSize(size, size))
    if not angle:
        return source
    result = QPixmap(source.size())
    result.setDevicePixelRatio(source.devicePixelRatio())
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    middle = size / 2
    painter.setTransform(QTransform().translate(middle, middle).rotate(angle).translate(-middle, -middle), True)
    painter.drawPixmap(0, 0, source)
    painter.end()
    return result


def turn_chevron(owner: QWidget, expanded: bool, apply) -> None:
    """Rotate a disclosure chevron: right when closed, down when open."""
    target = 90.0 if expanded else 0.0
    start = getattr(owner, "_chevron_angle", target)

    def draw(angle: float) -> None:
        owner._chevron_angle = angle
        apply(_rotated("chevron-right", color("text2"), 16, angle))

    if owner.isVisible():
        animate(owner, "chevron", start, target, 140, draw)
    else:
        animate(owner, "chevron", target, target, 0, draw)


class CollapsibleSection(QWidget):
    """Compact disclosure section used by dense editor side panels."""

    def __init__(self, title: str, expanded: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CollapsibleSection")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header = DisclosureHeader()
        self.header.setObjectName("DisclosureHeader")
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.toggled.connect(self.set_expanded)
        layout.addWidget(self.header)
        self.body = QFrame()
        self.body.setObjectName("DisclosureBody")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 2, 0, 14)
        self.body_layout.setSpacing(8)
        self.body.setVisible(expanded)
        layout.addWidget(self.body)
        self._turn(expanded)

    def _turn(self, expanded: bool) -> None:
        turn_chevron(self, expanded, self.header.set_chevron)

    def set_expanded(self, expanded: bool) -> None:
        self.header.blockSignals(True)
        self.header.setChecked(expanded)
        self.header.blockSignals(False)
        self._turn(expanded)
        reveal(self, self.body, expanded)

    def is_expanded(self) -> bool:
        return not self.body.isHidden()

    def set_collapsible(self, collapsible: bool) -> None:
        """Keep the section visible while retaining its compact visual heading."""
        if collapsible:
            self.header.setCheckable(True)
            self.header.setChecked(self.is_expanded())
            self._turn(self.is_expanded())
            self.header.setCursor(Qt.PointingHandCursor)
            return
        self.set_expanded(True)
        self.header.setCheckable(False)
        self.header.set_chevron(None)
        self.header.setCursor(Qt.ArrowCursor)


class DisclosureHeader(ButtonFeedback, QPushButton):
    """Header row of a collapsible section: the name, and a chevron at the right."""

    _chevron: QPixmap | None = None

    _ripples = False
    _nudge = 0.0

    def _set_hover(self, value: float) -> None:
        """No wash: the row has no edges of its own, so its chevron answers."""
        self._nudge = value
        self.update()

    def set_chevron(self, pixmap: QPixmap | None) -> None:
        self._chevron = pixmap
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._chevron is None:
            return
        painter = QPainter(self)
        painter.drawPixmap(QPointF(self.width() - 19 + 3 * self._nudge, (self.height() - 16) / 2), self._chevron)
        painter.end()


class NavButton(SpacedIcon, ButtonFeedback, QToolButton):
    """A destination of the tool column: the icon with its name below, or only the icon."""

    _glyph_size = 20

    selected = Signal(str)

    def __init__(self, icon_name: str, text: str) -> None:
        super().__init__()
        self.tool_name = text
        self.icon_name = icon_name
        self.setObjectName("NavButton")
        self.setText(text)
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setCheckable(True)
        self.setAccessibleName(text)
        self.setFixedSize(60, 54)
        self.setToolTip(text)
        self.setCursor(Qt.PointingHandCursor)
        self.set_active(False)
        self.clicked.connect(lambda: self.selected.emit(self.tool_name))

    def set_active(self, active: bool) -> None:
        chosen = active and not self.isChecked()
        self.setChecked(active)
        self.setIcon(icon(self.icon_name, color("accent_text" if active else "text2"), 20, bold=active))
        if chosen and self.isVisible():
            # The icon grows into place, without going past its size.
            animate(self, "pop", 17.0, 20.0, 200, self._size_icon)

    def _size_icon(self, value: float) -> None:
        self._glyph_size = round(value)
        self._place_icon()

    def _set_hover(self, value: float) -> None:
        super()._set_hover(value)
        if "pop" not in self.__dict__.get("_motions", {}):
            self._size_icon(20 + 2 * value)

    def set_icon_only(self, icon_only: bool) -> None:
        self.setToolButtonStyle(Qt.ToolButtonIconOnly if icon_only else Qt.ToolButtonTextUnderIcon)
        self.setFixedSize(*((40, 40) if icon_only else (60, 54)))
        self._place_icon()

    def _shows_text(self) -> bool:
        return False  # the name is below, so the icon needs no room beside it


class StepButton(QToolButton):
    """A step of the work: a small check when the page already has it done."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._done = False
        self._mark = 0.0

    def done(self) -> bool:
        return self._done

    def set_done(self, done: bool) -> None:
        if bool(done) == self._done:
            return
        self._done = bool(done)
        # It arrives; when the step is undone it simply is not there.
        animate(self, "mark", 0.0 if self._done and self.isVisible() else float(self._done),
                float(self._done), 180, self._set_mark, curve=QEasingCurve.OutBack)

    def _set_mark(self, value: float) -> None:
        self._mark = value
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._mark <= 0.0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        width = self.fontMetrics().horizontalAdvance(self.text())
        centre = QPointF(min(self.width() - 7.0, self.width() / 2 + width / 2 + 9.0), self.height() / 2)
        painter.translate(centre)
        painter.scale(self._mark, self._mark)
        pen = QPen(QColor(color("success")), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        tick = QPainterPath()
        tick.moveTo(-3.6, 0.2)
        tick.lineTo(-1.0, 2.8)
        tick.lineTo(3.8, -2.6)
        painter.drawPath(tick)


class LiveButton(ModernButton):
    """A button for something that stays on: a dot breathes while it is live."""

    STATES = ("idle", "opening", "live")

    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(text, "", parent, icon_name)
        self._state = "idle"
        self._rest_icon: QIcon | None = None
        self._breath = 0.0
        self._beat = QTimer(self)
        self._beat.setInterval(1600)
        self._beat.timeout.connect(self._breathe)

    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if state not in self.STATES or state == self._state:
            return
        self._state = state
        self.setProperty("live", state)
        restyle(self)
        if self._rest_icon is None:
            self._rest_icon = self.icon()
        self.setIcon(self._rest_icon if state == "idle" else self._dot_icon(state))
        if state == "idle" or not motion_enabled():
            self._beat.stop()
            animate(self, "breath", 0.0, 0.0, 0, self._set_breath)
        else:
            self._breathe()
            self._beat.start()
        self.update()

    @staticmethod
    def _dot_icon(state: str) -> QIcon:
        """The dot takes the place of the icon, in line with the word."""
        picture = QPixmap(32, 32)
        picture.fill(Qt.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color("success" if state == "live" else "warning")))
        painter.drawEllipse(QPointF(16, 16), 7, 7)
        painter.end()
        return QIcon(picture)

    def _breathe(self) -> None:
        if self.isVisible():
            animate(self, "breath", 1.0, 0.0, 1300, self._set_breath, curve=QEasingCurve.OutQuad)

    def _set_breath(self, value: float) -> None:
        self._breath = value
        self.update()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        animate(self, "breath", 0.0, 0.0, 0, self._set_breath)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._state == "idle":
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self._breath:
            return
        # A ring opens around the dot each time it breathes.
        ring = QColor(color("success" if self._state == "live" else "warning"))
        ring.setAlphaF(0.5 * self._breath)
        painter.setPen(QPen(ring, 1.4))
        painter.setBrush(Qt.NoBrush)
        reach = 4.0 + 4.0 * (1.0 - self._breath)
        painter.drawEllipse(QPointF(17.0, self.height() / 2.0), reach, reach)


class SegmentedTrack(QWidget):
    """Track of a segmented control: a thumb slides under the chosen button."""

    track, thumb = "bg0", "bg4"
    radius, inset = 9, 2
    lifted = True  # the thumb of a segmented control has a soft shadow under it

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current: QWidget | None = None
        self._thumb = QRectF()
        self._goal = QRectF()

    def set_current(self, button: QWidget) -> None:
        self._current = button
        self._move_thumb(animated=self.isVisible())

    def _move_thumb(self, animated: bool) -> None:
        if self._current is None:
            return
        target = QRectF(self._current.geometry())
        if not animated and target == self._goal:
            return  # A layout pass that moved nothing must not cut the slide.
        self._goal = target
        origin = QRectF(self._thumb) if animated and self._thumb.isValid() else target

        def draw(step: float) -> None:
            self._thumb = QRectF(
                origin.x() + (target.x() - origin.x()) * step,
                origin.y() + (target.y() - origin.y()) * step,
                origin.width() + (target.width() - origin.width()) * step, target.height(),
            )
            self.update()

        animate(self, "thumb", 0.0 if origin != target else 1.0, 1.0, 280, draw, curve=spring())

    def event(self, event) -> bool:
        handled = super().event(event)
        if event.type() in {QEvent.LayoutRequest, QEvent.Resize, QEvent.Show}:
            QTimer.singleShot(0, self, lambda: self._move_thumb(animated=False))
        return handled

    def paintEvent(self, event) -> None:
        if self._current is not None and self._thumb == self._goal:
            # At rest the thumb is wherever the layout has just put its button.
            self._thumb = self._goal = QRectF(self._current.geometry())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color(self.track)))
        painter.drawRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        corner = self.radius - self.inset
        if self.lifted and self._thumb.isValid():
            painter.setBrush(QColor(0, 0, 0, 60))
            painter.drawRoundedRect(self._thumb.translated(0, 1).adjusted(-0.5, 0, 0.5, 0.5), corner, corner)
        painter.setBrush(QColor(color(self.thumb)))
        painter.drawRoundedRect(self._thumb, corner, corner)
        if self.lifted and self._thumb.isValid():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 22), 1))
            painter.drawRoundedRect(self._thumb.adjusted(0.5, 0.5, -0.5, -0.5), corner, corner)


class SegmentedChoice(SegmentedTrack):
    """The options of a combo box side by side; the combo keeps the value."""

    def __init__(self, combo: QComboBox, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.combo = combo
        self.setFixedHeight(32)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.buttons: list[QToolButton] = []
        for index in range(combo.count()):
            button = QToolButton()
            button.setObjectName("AIMode")
            button.setText(combo.itemText(index))
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, row=index: self._choose(row))
            layout.addWidget(button, 1)
            self.buttons.append(button)
        combo.setParent(self)
        combo.hide()
        combo.currentIndexChanged.connect(lambda _index: self.sync())
        self.sync()

    def _choose(self, row: int) -> None:
        self.combo.setCurrentIndex(row)
        self.sync()  # a second click must not leave it unchecked

    def sync(self) -> None:
        for index, button in enumerate(self.buttons):
            button.setChecked(index == self.combo.currentIndex())
        if 0 <= self.combo.currentIndex() < len(self.buttons):
            self.set_current(self.buttons[self.combo.currentIndex()])


class Switch(QCheckBox):
    """A checkbox drawn as a row of the panel: its name, and a switch at the right."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._position = 0.0
        self._ring = False
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def checkStateSet(self) -> None:
        super().checkStateSet()
        self._slide(self.isChecked())

    def nextCheckState(self) -> None:
        super().nextCheckState()
        self._slide(self.isChecked())

    def _slide(self, on: bool) -> None:
        def draw(value: float) -> None:
            self._position = value
            self.update()

        target = 1.0 if on else 0.0
        animate(self, "knob", self._position if self.isVisible() else target, target, 220, draw,
                curve=spring())

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 52, 28)

    def minimumSizeHint(self) -> QSize:
        return QSize(80, 28)

    def hitButton(self, position) -> bool:
        return self.rect().contains(position)

    def focusInEvent(self, event) -> None:
        if event.reason() not in _RETURNING_FOCUS:
            self._ring = event.reason() in _KEYBOARD_FOCUS
        super().focusInEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(color("text" if self.isEnabled() else "disabled")))
        room = self.width() - 48
        painter.drawText(QRectF(0, 0, room, self.height()), int(Qt.AlignVCenter | Qt.AlignLeft),
                         self.fontMetrics().elidedText(self.text(), Qt.ElideRight, room))
        _draw_switch(painter, self.width() - 36, (self.height() - 22) / 2, self._position, self.isEnabled(),
                     self._ring and self.hasFocus(), self.isDown())
        painter.end()


def _draw_switch(
    painter: QPainter, x: float, y: float, step: float, enabled: bool, ring: bool, held: bool = False,
) -> None:
    """The switch of iOS: green when on, a white knob that stretches while held."""
    off, on = QColor(color("bg5")), QColor(color("switch_on"))
    blend = max(0.0, min(1.0, step))  # the spring goes past the ends; the colour does not
    track = QColor.fromRgbF(*(
        low + (high - low) * blend for low, high in zip(off.getRgbF()[:3], on.getRgbF()[:3])
    ))
    knob = QColor("#FFFFFF")
    if not enabled:
        track.setAlpha(100)
        knob.setAlpha(150)
    painter.setPen(Qt.NoPen)
    painter.setBrush(track)
    painter.drawRoundedRect(QRectF(x, y + 1, 36, 20), 10, 10)
    width = 20.0 if held and enabled else 16.0
    left = x + 2 + (32 - width) * max(-0.06, min(1.06, step))
    painter.setBrush(QColor(0, 0, 0, 50))
    painter.drawRoundedRect(QRectF(left, y + 4, width, 16), 8, 8)
    painter.setBrush(knob)
    painter.drawRoundedRect(QRectF(left, y + 3, width, 16), 8, 8)
    if ring:
        painter.setPen(QPen(QColor(color("text")), 1.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(x - 1.5, y - 0.5, 39, 23), 11.5, 11.5)


class SmoothProgressBar(QProgressBar):
    """Thin bar whose fill glides to each value; ``value()`` is always the real one."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._shown = 0.0
        self._sweep = 0.0
        self._tint = "accent"
        self.setTextVisible(False)
        self._loop = QTimer(self)
        self._loop.setInterval(33)
        self._loop.timeout.connect(self._advance)

    def set_tint(self, name: str) -> None:
        self._tint = name
        self.update()

    def _busy(self) -> bool:
        return self.minimum() == self.maximum()

    def _advance(self) -> None:
        self._sweep = (self._sweep + 0.02) % 1.0
        self.update()

    def _sync_loop(self) -> None:
        if self._busy() and self.isVisible() and motion_enabled():
            if not self._loop.isActive():
                self._loop.start()
        else:
            self._loop.stop()

    def _draw(self, value: float) -> None:
        self._shown = value
        self.update()

    def setRange(self, minimum: int, maximum: int) -> None:
        super().setRange(minimum, maximum)
        if self._busy():
            animate(self, "value", 0.0, 0.0, 0, self._draw)
        self._sync_loop()
        self.update()

    def setValue(self, value: int) -> None:
        super().setValue(value)
        if self._busy():
            return
        target = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        # Going back means another task: there is nothing to follow.
        start = self._shown if self.isVisible() and target > self._shown else target
        animate(self, "value", start, target, 200, self._draw, curve=QEasingCurve.OutQuad)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_loop()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._loop.stop()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        area = QRectF(self.rect())
        painter.fillRect(area, QColor(color("divider")))
        tint = QColor(color(self._tint))
        if not self._busy():
            painter.fillRect(QRectF(0, 0, area.width() * self._shown, area.height()), tint)
        elif self._loop.isActive():
            width = area.width() * 0.28
            painter.fillRect(QRectF((area.width() + width) * self._sweep - width, 0, width, area.height()), tint)
        else:
            tint.setAlpha(120)
            painter.fillRect(area, tint)


class StatusBadge(QLabel):
    """One letter of a page's status; it flashes once when that step finishes."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self._flash = 0.0

    def flash(self) -> None:
        def draw(value: float) -> None:
            self._flash = value
            self.update()

        if self.isVisible():
            animate(self, "flash", 1.0, 0.0, 240, draw, curve=QEasingCurve.OutQuad)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._flash:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            tint = QColor(color("success"))
            tint.setAlphaF(self._flash)
            painter.setPen(Qt.NoPen)
            painter.setBrush(tint)
            painter.drawRoundedRect(QRectF(self.rect()), 4, 4)


class ToastNotification(QFrame):
    """Compact, stackable notification with an explicit semantic state."""

    dismissed = Signal()
    action_triggered = Signal()
    expired = Signal()

    _ICONS = {"success": "check", "error": "x", "warning": "alert", "info": "info"}

    def __init__(self, title: str, detail: str, parent: QWidget, kind: str = "success", action: str = "") -> None:
        super().__init__(parent)
        kind = kind if kind in self._ICONS else "info"
        self.setObjectName("Toast")
        self.setProperty("kind", kind)
        self.kind = kind
        self.message_key = (str(title), str(detail), str(kind))
        self._home = (0, 0)
        self._offset = 0
        self._tint = QColor(color(kind))
        self._time = self._left = 0
        self._clock = QTimer(self)
        self._clock.setInterval(50)
        self._clock.timeout.connect(self._tick)
        self.setFixedWidth(max(260, min(340, parent.width() - 36)))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(12)

        # The state is a colour chip: read before the words.
        icon_label = QLabel()
        icon_label.setObjectName("ToastIcon")
        icon_label.setFixedSize(30, 30)
        icon_label.setPixmap(self._chip(icon(self._ICONS[kind], color(kind), 18)))
        icon_box = QVBoxLayout()
        icon_box.setContentsMargins(0, 12, 0, 12)
        icon_box.addWidget(icon_label)
        icon_box.addStretch()
        layout.addLayout(icon_box)

        copy = QVBoxLayout()
        copy.setContentsMargins(0, 11, 0, 14)
        copy.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("ToastTitle")
        title_label.setWordWrap(True)
        copy.addWidget(title_label)
        detail_label = QLabel(detail)
        detail_label.setObjectName("ToastDetail")
        detail_label.setWordWrap(True)
        detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        copy.addWidget(detail_label)
        if action:
            button = ModernButton(action, "ToastAction")
            button.clicked.connect(self.action_triggered)
            copy.addSpacing(4)
            copy.addWidget(button, 0, Qt.AlignLeft)
        copy.addStretch()
        layout.addLayout(copy, 1)

        close_button = QToolButton()
        close_button.setObjectName("ToastClose")
        close_button.setIcon(icon("x", color("text3"), 14))
        close_button.setIconSize(QSize(14, 14))
        close_button.setFixedSize(24, 24)
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.setToolTip("Cerrar aviso")
        close_button.setAccessibleName("Cerrar aviso")
        close_button.clicked.connect(self.dismissed.emit)
        close_box = QVBoxLayout()
        close_box.setContentsMargins(0, 8, 0, 0)
        close_box.addWidget(close_button)
        close_box.addStretch()
        layout.addLayout(close_box)

    def _chip(self, glyph: QIcon) -> QPixmap:
        ratio = self.devicePixelRatioF()
        chip = QPixmap(round(30 * ratio), round(30 * ratio))
        chip.setDevicePixelRatio(ratio)
        chip.fill(Qt.transparent)
        painter = QPainter(chip)
        painter.setRenderHint(QPainter.Antialiasing)
        shade = QColor(self._tint)
        shade.setAlpha(45)
        painter.setPen(Qt.NoPen)
        painter.setBrush(shade)
        painter.drawRoundedRect(QRectF(0, 0, 30, 30), 9, 9)
        glyph.paint(painter, 6, 6, 18, 18)
        painter.end()
        return chip

    def count_down(self, milliseconds: int) -> None:
        """Leave by itself after that time, which waits while it is being read."""
        self._time = self._left = max(1, int(milliseconds))
        self._clock.start()

    def _tick(self) -> None:
        if self.underMouse():
            return
        self._left -= self._clock.interval()
        if self._left <= 0:
            self._clock.stop()
            self.expired.emit()
        self.update(0, self.height() - 5, self.width(), 5)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._time:
            return
        # What is left before it goes, along the bottom.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._tint)
        width = (self.width() - 24) * max(0, self._left) / self._time
        painter.drawRoundedRect(QRectF(12, self.height() - 5, width, 2), 1, 1)

    def fit(self, width: int) -> None:
        """As tall as its text at that width; adjustSize left empty room below."""
        self.setFixedWidth(width)
        self.setFixedHeight(max(44, self.heightForWidth(width)))

    def place(self, x: int, y: int) -> None:
        here, self._home = self.y(), (int(x), int(y))
        if self.isVisible() and here != self._home[1] + self._offset:
            # A neighbour came or went: slide there from where it is now.
            animate(self, "enter", here - self._home[1], 0.0, 160, self._shift)
        else:
            self.move(self._home[0], self._home[1] + self._offset)

    def _shift(self, value: float) -> None:
        self._offset = int(round(value))
        self.move(self._home[0], self._home[1] + self._offset)

    def enter(self) -> None:
        """Rise into place; the layout may move it meanwhile."""
        animate(self, "enter", 16.0, 0.0, 320, self._shift, curve=spring())
