from __future__ import annotations

import copy
import uuid
import math
from collections import OrderedDict
from time import perf_counter

import numpy as np

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (QActionGroup, QBrush, QColor, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QTextBlockFormat,
                           QTextCharFormat, QTextCursor, QTextOption, QTransform)
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene,
                               QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem, QGraphicsPathItem,
                               QGraphicsSimpleTextItem, QGraphicsTextItem, QGraphicsView,
                               QGraphicsBlurEffect, QGraphicsDropShadowEffect,
                               QMenu,
                               QStyle, QStyleOptionGraphicsItem,
                               QHBoxLayout, QLabel, QStackedLayout, QVBoxLayout, QWidget)

from core.shown_text import edited_pieces, written_pieces
from core.stroke_engine import StrokeEngine
from core.retouch_layers import normalized_layer_states, patch_layer
from core.balloon_typesetter import (
    balloon_search_rect, effective_balloon_padding, fit_balanced_text,
    _safe_rectangle, page_edge_sides, text_layout_geometry, usable_mask_bounds,
)
from core.typography_manager import TypographyManager
from core.sfx_layout import automatic_sfx_lines
from core.sfx_transform import (
    MESH_NODES, bezier_baseline, build_warp, mesh_node_position,
    mesh_offset_for_position,
)
from core.text_layout import (
    balloon_layout_signature, fit_rectangular_text, layout_signature, render_layout_signature,
    translate_balloon_snapshot, valid_balloon_snapshot,
)
from core.watermark_manager import prepare_watermark, watermark_positions, watermark_vertical_bounds, normalized_watermark
from ui.widgets.controls import LiveButton, ModernButton, local_paths, restyle
from ui.widgets.icons import icon
from ui.theme import UI_FONT, color as theme_color
from ui.welcome_panel import WelcomePanel
from ui.i18n import translate_text


class EffectsTextItem(QGraphicsTextItem):
    """Text item with the same blend modes used by the final exporter."""

    MODES = {
        "normal": QPainter.CompositionMode_SourceOver,
        "multiply": QPainter.CompositionMode_Multiply,
        "screen": QPainter.CompositionMode_Screen,
        "overlay": QPainter.CompositionMode_Overlay,
    }

    def __init__(self, text: str = "", parent: QGraphicsItem | None = None) -> None:
        super().__init__(text, parent)
        self.blend_mode = "normal"

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setCompositionMode(self.MODES.get(self.blend_mode, QPainter.CompositionMode_SourceOver))
        super().paint(painter, option, widget)
        painter.restore()


class InlineTextEditorItem(QGraphicsTextItem):
    """Plain-text editor hosted directly inside a canvas region."""

    commit_requested = Signal()
    cancel_requested = Signal()
    step_requested = Signal(bool)  # forward
    undo_requested = Signal()
    redo_requested = Signal()

    def __init__(self, text: str = "", parent: QGraphicsItem | None = None) -> None:
        super().__init__(text, parent)
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFlag(QGraphicsItem.ItemIsFocusable, True)
        # Text selection belongs to the document cursor. Selecting the whole
        # graphics item adds Qt's dashed focus rectangle around the editor.
        self.setFlag(QGraphicsItem.ItemIsSelectable, False)
        self.setAcceptedMouseButtons(Qt.AllButtons)
        self.setCursor(Qt.IBeamCursor)
        self.setZValue(1)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        # Qt draws a dashed focus rectangle for QGraphicsTextItem even when
        # ItemIsSelectable is off. Hide that chrome while retaining the real
        # document focus, caret and text selection.
        clean_option = QStyleOptionGraphicsItem(option)
        clean_option.state &= ~QStyle.State_HasFocus
        clean_option.state &= ~QStyle.State_Selected
        super().paint(painter, clean_option, widget)

    def sceneEvent(self, event) -> bool:
        # Qt writes the tab by itself, before keyPressEvent could take it.
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Tab, Qt.Key_Backtab) \
                and not event.modifiers() & Qt.ControlModifier:
            self.step_requested.emit(event.key() == Qt.Key_Tab and not event.modifiers() & Qt.ShiftModifier)
            event.accept()
            return True
        return super().sceneEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier and event.key() in (Qt.Key_Z, Qt.Key_Y):
            if event.key() == Qt.Key_Y or event.modifiers() & Qt.ShiftModifier:
                self.redo_requested.emit()
            else:
                self.undo_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.cancel_requested.emit()
            event.accept()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ControlModifier:
            self.commit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        # Removing a focused graphics item from inside its own focus event is
        # unsafe on some Qt builds. Defer the commit to the next event turn.
        QTimer.singleShot(0, self._emit_deferred_commit)

    def _emit_deferred_commit(self) -> None:
        try:
            self.commit_requested.emit()
        except RuntimeError:
            # The page/editor may have been destroyed before the queued turn.
            return


class WatermarkPixmapItem(QGraphicsPixmapItem):
    """Independent draggable watermark with canvas-local deletion."""

    MODES = EffectsTextItem.MODES

    def __init__(
        self, pixmap: QPixmap, blend_mode: str, bounds: QRectF, keep_inside: bool,
        safe_min_y: float, safe_max_y: float, on_changed, on_deleted,
    ) -> None:
        super().__init__(pixmap)
        self.blend_mode = blend_mode
        self._bounds = bounds
        self._keep_inside = keep_inside
        self._safe_min_y = safe_min_y
        self._safe_max_y = safe_max_y
        self._on_changed = on_changed
        self._on_deleted = on_deleted
        self._drag_start_position = None
        self.setAcceptedMouseButtons(Qt.AllButtons)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.OpenHandCursor)
        self.setZValue(9)
        self.setToolTip("Arrastra para mover · Ctrl + clic o Supr para borrar")

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self._keep_inside:
            maximum_x = max(0.0, self._bounds.width() - self.boundingRect().width())
            maximum_y = max(0.0, self._bounds.height() - self.boundingRect().height())
            return QPointF(
                max(0.0, min(float(value.x()), maximum_x)),
                max(self._safe_min_y, min(float(value.y()), min(maximum_y, self._safe_max_y))),
            )
        return super().itemChange(change, value)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ControlModifier:
            self._on_deleted(self)
            event.accept()
            return
        scene = self.scene()
        if scene is not None:
            for selected in scene.selectedItems():
                if selected is not self:
                    selected.setSelected(False)
        self.setSelected(True)
        self._drag_start_position = self.pos()
        self.setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self.setCursor(Qt.OpenHandCursor)
        # A simple click must not freeze the whole automatic page layout as
        # manual coordinates (especially while its loading preview is visible).
        if self._drag_start_position is not None and self.pos() != self._drag_start_position:
            self._on_changed()
        self._drag_start_position = None

    def set_interactive(self, enabled: bool) -> None:
        self.setAcceptedMouseButtons(Qt.AllButtons if enabled else Qt.NoButton)
        self.setFlag(QGraphicsItem.ItemIsSelectable, enabled)
        self.setFlag(QGraphicsItem.ItemIsMovable, enabled)
        if not enabled:
            self.setSelected(False)
            self.unsetCursor()
        else:
            self.setCursor(Qt.OpenHandCursor)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setCompositionMode(self.MODES.get(self.blend_mode, QPainter.CompositionMode_SourceOver))
        super().paint(painter, option, widget)
        if self.isSelected():
            pen = QPen(QColor(theme_color("accent")), 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.boundingRect())
        painter.restore()


class SFXNodeHandle(QGraphicsEllipseItem):
    """Draggable perspective, Bézier or mesh control point."""

    def __init__(self, corner: str, on_moved, node_type: str = "quad") -> None:
        super().__init__(-6, -6, 12, 12)
        self.corner = corner
        self.node_type = node_type
        self._on_moved = on_moved
        self._dragging = False
        self.setBrush(QColor({"quad": "#0CC5D7", "mesh": "#FFB84D", "bezier": "#CF77FF"}.get(node_type, "#0CC5D7")))
        pen = QPen(QColor("#E9FDFF"), 1.5); pen.setCosmetic(True); self.setPen(pen)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setZValue(19)
        self.setCursor(Qt.CrossCursor)
        self.setToolTip({
            "quad": "Perspectiva: esquina completamente libre",
            "mesh": "Malla: deforma localmente el SFX",
            "bezier": "Curva Bézier: modifica el recorrido del texto",
        }.get(node_type, "Arrastra para transformar el SFX"))

    def mousePressEvent(self, event) -> None:
        self._dragging = True
        scene = self.scene()
        if scene is not None:
            for selected in scene.selectedItems():
                if selected is not self:
                    selected.setSelected(False)
        self.setSelected(True)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        if self._dragging:
            self._on_moved(self, False)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self._dragging = False
        self._on_moved(self, True)

    def set_interactive(self, enabled: bool) -> None:
        self.setAcceptedMouseButtons(Qt.AllButtons if enabled else Qt.NoButton)
        self.setFlag(QGraphicsItem.ItemIsMovable, enabled)
        self.setFlag(QGraphicsItem.ItemIsSelectable, enabled)


class TextRegionItem(QGraphicsRectItem):
    """Transparent, draggable region with resize handles and Ctrl-click deletion."""

    BORDER_COLOR = theme_color("accent")
    HANDLE_SIZE = 14.0
    MINIMUM_SIZE = 12.0
    # What a resize changes in the box besides its geometry.
    LOOK = ("style", "font_size", "typeset_box_manual", "balloon_layout_snapshot", "layout_snapshot",
            "text_render_snapshot", "text_overflow")
    # Below this zoom the tab of a box shrinks with the page.
    TAB_LIMIT = 10.0

    def __init__(self, region: dict, on_changed, on_deleted, on_preview=None,
                 on_moved=None, on_kind_change=None, on_hyphenation_change=None,
                 on_scaled=None) -> None:
        super().__init__(region["x"], region["y"], region["width"], region["height"])
        self.region = region
        self.locked = bool(region.get("locked", False))
        self._on_changed = on_changed
        self._on_deleted = on_deleted
        self._on_preview = on_preview
        self._on_moved = on_moved
        self._on_scaled = on_scaled
        self._on_kind_change = on_kind_change
        self._on_hyphenation_change = on_hyphenation_change
        self._gesture_start_geometry: tuple[int, int, int, int] | None = None
        self._resize_edges: tuple[bool, bool, bool, bool] | None = None
        self._gesture_size: tuple[int, int] | None = None
        self._gesture_scaled = False
        self._gesture_moved = False
        self._scale_font_gesture = False
        self._initial_text_scene_origin: QPointF | None = None
        self._initial_text_scale = 1.0
        self._initial_layout: dict | None = None  # lines at the start of a resize
        self._initial_look: dict | None = None  # to leave the box as it was
        self._selection_gesture = False
        self._hovered = False
        self.overflowing = bool(region.get("text_overflow"))
        self._linked = False  # its row is under the pointer in a panel
        self.setPen(QPen(QColor(self.BORDER_COLOR), 1.25))
        self.setBrush(Qt.NoBrush)
        self.setFlag(QGraphicsRectItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsRectItem.ItemIsMovable, not self.locked)
        self.setFlag(QGraphicsRectItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setVisible(bool(region.get("visible", True)))
        # The label and handles must stay visible above OCR text overlays.
        self.setZValue(3)
        self.setToolTip("Arrastra para mover · Esquinas y lados para redimensionar · Ctrl + arrastrar esquina para escalar texto · Mayús + clic para seleccionar varias · Ctrl + clic o Supr para borrar")

    def _zoom(self) -> float:
        views = self.scene().views() if self.scene() is not None else []
        return max(0.05, views[0].transform().m11()) if views else 1.0

    def shape(self) -> QPainterPath:
        """The box and the outer half of its handles, which are there to be taken."""
        reach = min(22.0, 5.0 / self._zoom())
        path = QPainterPath()
        path.addRect(self.rect().adjusted(-reach, -reach, reach, reach))
        return path

    def _edges_at(self, point) -> tuple[bool, bool, bool, bool]:
        if self.locked:
            return False, False, False, False
        rect = self.rect()
        # As easy to take with the page far away: the handles keep their size too.
        reach = max(self.HANDLE_SIZE, min(8.0 / self._zoom(), rect.width() / 4, rect.height() / 4))
        left = abs(point.x() - rect.left()) <= reach
        right = abs(point.x() - rect.right()) <= reach
        top = abs(point.y() - rect.top()) <= reach
        bottom = abs(point.y() - rect.bottom()) <= reach
        if left and top:
            return True, False, True, False
        if right and top:
            return False, True, True, False
        if left and bottom:
            return True, False, False, True
        if right and bottom:
            return False, True, False, True
        if self.isSelected():
            # One side at a time, by the pill in its middle. Only when chosen:
            # the first press on a box is to take it, wherever it lands.
            along = 12.0 / self._zoom()
            thick = min(7.0 / self._zoom(), rect.width() / 6, rect.height() / 6)
            centre = rect.center()
            if self._has_side_handles(rect.height()) and abs(point.y() - centre.y()) <= along:
                if abs(point.x() - rect.left()) <= thick:
                    return True, False, False, False
                if abs(point.x() - rect.right()) <= thick:
                    return False, True, False, False
            if self._has_side_handles(rect.width()) and abs(point.x() - centre.x()) <= along:
                if abs(point.y() - rect.top()) <= thick:
                    return False, False, True, False
                if abs(point.y() - rect.bottom()) <= thick:
                    return False, False, False, True
        return False, False, False, False

    def _has_side_handles(self, side: float) -> bool:
        """A short side has no room for a handle between those of its corners."""
        return side * self._zoom() >= 56

    def boundingRect(self) -> QRectF:
        margin = 26.0  # half a handle at the smallest zoom, see paint()
        # The tab over the box, which may also be wider than it.
        rect, floor = self.rect(), 0.8 * self.TAB_LIMIT
        above = max(margin, 23 * max(floor, rect.height() / 57))
        beside = max(margin, 57 * floor - rect.width())
        return super().boundingRect().adjusted(-margin, -above, beside, margin)

    def _set_cursor(self, edges: tuple[bool, bool, bool, bool]) -> None:
        left, right, top, bottom = edges
        if (left and top) or (right and bottom):
            self.setCursor(Qt.SizeFDiagCursor)
        elif (right and top) or (left and bottom):
            self.setCursor(Qt.SizeBDiagCursor)
        elif left or right:
            self.setCursor(Qt.SizeHorCursor)
        elif top or bottom:
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.setCursor(Qt.SizeAllCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.RightButton and self.isSelected():
            event.accept()  # the menu acts on everything selected
            return
        if self.locked:
            # It cannot be moved, but choosing it shows its row and its lock.
            if event.button() == Qt.LeftButton:
                if event.modifiers() & Qt.ControlModifier:
                    self._toggle_in_selection()
                else:
                    for other in self.scene().selectedItems():
                        if other is not self:
                            other.setSelected(False)
                    self.setSelected(True)
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self._gesture_start_geometry = tuple(int(self.region.get(name, 0)) for name in (
                "x", "y", "width", "height",
            ))
        edges = self._edges_at(event.pos())
        if event.button() == Qt.LeftButton and any(edges):
            # A corner keeps priority over the Ctrl-click selection shortcut.
            scene = self.scene()
            if scene is not None:
                for selected_item in scene.selectedItems():
                    if selected_item is not self:
                        selected_item.setSelected(False)
            self.setSelected(True)
            self._initial_rect = QRectF(self.rect())
            self._initial_scene_rect = self.mapRectToScene(self._initial_rect)
            style = self.region.setdefault("style", {})
            rendered_size = None
            self._initial_text_scene_origin = None
            self._initial_text_scale = 1.0
            if scene is not None:
                views = scene.views()
                if views and hasattr(views[0], "_regions") and hasattr(views[0], "_text_items"):
                    try:
                        idx = views[0]._regions.index(self)
                        if 0 <= idx < len(views[0]._text_items):
                            text_item = views[0]._text_items[idx]
                            rendered_size = text_item.font().pointSize() if hasattr(text_item, "font") else None
                            self._initial_text_scene_origin = text_item.mapToScene(QPointF(0, 0))
                            self._initial_text_scale = float(text_item.scale())
                    except (ValueError, AttributeError):
                        pass
            self._initial_font_size = float(rendered_size or style.get("font_size") or self.region.get("font_size") or 36)
            self._gesture_size = (
                int(round(self.region.get("width", self.rect().width()))),
                int(round(self.region.get("height", self.rect().height()))),
            )
            self._resize_edges = edges
            self._set_cursor(edges)
            self._scale_font_gesture = bool(event.modifiers() & Qt.ControlModifier) and sum(edges) == 2
            self._gesture_scaled = False
            self._gesture_moved = False
            self._initial_look = copy.deepcopy({
                name: self.region[name] for name in self.LOOK if name in self.region})
            if scene is not None and scene.views() and hasattr(scene.views()[0], "balloon_layout_of"):
                self._initial_layout = scene.views()[0].balloon_layout_of(self)
            event.accept()
            return

        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ControlModifier:
            # Ctrl + click removes the box, as it always did before 0.3.0.
            self._selection_gesture = True
            self._gesture_start_geometry = None
            scene = self.scene()
            view = scene.views()[0] if scene is not None and scene.views() else None
            if view is not None and hasattr(view, "_delete_region_item"):
                # After this event: Qt is still delivering the press to the item.
                QTimer.singleShot(0, view, lambda: view._delete_region_item(self))
            event.accept()
            return

        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ShiftModifier:
            self._toggle_in_selection()
            event.accept()
            return

        if event.button() == Qt.LeftButton and self.isSelected() and self._companions():
            # Several chosen: dragging one takes them all. A plain click leaves
            # only this one, on release.
            for item in self._companions():
                item._gesture_start_geometry = tuple(int(item.region.get(name, 0)) for name in (
                    "x", "y", "width", "height"))
        else:
            self._select_alone()
        self.setSelected(True)
        self._gesture_size = (
            int(round(self.region.get("width", self.rect().width()))),
            int(round(self.region.get("height", self.rect().height()))),
        )
        self._resize_edges = None
        self._gesture_moved = False
        super().mousePressEvent(event)

    def _restore_look(self) -> None:
        """Dragged and brought back: the box is as if nobody had touched it."""
        for name in self.LOOK:
            self.region.pop(name, None)
        self.region.update(self._initial_look or {})
        if self._gesture_start_geometry is not None:
            self.region.update(zip(("x", "y", "width", "height"), self._gesture_start_geometry))
        views = self.scene().views() if self.scene() is not None else []
        if views and hasattr(views[0], "redraw_region_text"):
            views[0].redraw_region_text(self)

    def _companions(self) -> list["TextRegionItem"]:
        """The other boxes that move with this one."""
        scene = self.scene()
        return [item for item in scene.selectedItems()
                if isinstance(item, TextRegionItem) and item is not self and not item.locked] if scene else []

    def _select_alone(self) -> None:
        for item in self.scene().selectedItems() if self.scene() is not None else []:
            if item is not self:
                item.setSelected(False)

    def _toggle_in_selection(self) -> None:
        """Shift + click: add this box to the selection, or take it out."""
        self._selection_gesture = True
        self._gesture_start_geometry = None
        views = self.scene().views() if self.scene() is not None else []
        others = [item for item in self.scene().selectedItems() if item is not self] if views else []
        if self.isSelected() and not others:
            return  # the last box stays selected: the panels need one to edit
        if views and hasattr(views[0], "last_toggled"):
            views[0].last_toggled = None if self.isSelected() else self
        self.setSelected(not self.isSelected())

    def mouseMoveEvent(self, event) -> None:
        if self.locked or self._selection_gesture:
            event.accept()
            return
        if self._resize_edges and any(self._resize_edges):
            left, right, top, bottom = self._resize_edges
            point = event.pos()
            scale_with_ctrl = sum(self._resize_edges) == 2 and bool(
                (event.modifiers() & Qt.ControlModifier) or self._scale_font_gesture or self._gesture_scaled
            )
            if scale_with_ctrl:
                initial = self._initial_rect
                initial_w = max(1.0, initial.width())
                initial_h = max(1.0, initial.height())
                anchor_x = initial.right() if left else initial.left()
                anchor_y = initial.bottom() if top else initial.top()
                scale_w = (anchor_x - point.x()) / initial_w if left else (point.x() - anchor_x) / initial_w
                scale_h = (anchor_y - point.y()) / initial_h if top else (point.y() - anchor_y) / initial_h
                scale = scale_w if abs(scale_w - 1.0) >= abs(scale_h - 1.0) else scale_h
                scale = max(self.MINIMUM_SIZE / min(initial_w, initial_h), scale)
                normalized_rect = QRectF(
                    anchor_x - initial_w * scale if left else anchor_x,
                    anchor_y - initial_h * scale if top else anchor_y,
                    initial_w * scale, initial_h * scale,
                )
                new_size = max(6, min(300, int(round(self._initial_font_size * scale))))
                style = self.region.setdefault("style", {})
                style["font_size"] = new_size
                self.region.pop("font_size", None)
                style["auto_fit"] = False
                self._gesture_scaled = True
            else:
                rect = QRectF(self.rect())
                if left:
                    rect.setLeft(min(point.x(), rect.right() - self.MINIMUM_SIZE))
                if right:
                    rect.setRight(max(point.x(), rect.left() + self.MINIMUM_SIZE))
                if top:
                    rect.setTop(min(point.y(), rect.bottom() - self.MINIMUM_SIZE))
                if bottom:
                    rect.setBottom(max(point.y(), rect.top() + self.MINIMUM_SIZE))
                normalized_rect = rect.normalized()
                self.region.pop("font_size", None)

            self.setRect(normalized_rect)
            self._gesture_moved = self._gesture_moved or normalized_rect != self._initial_rect
            self._commit_geometry(notify=False, change_kind="scale" if scale_with_ctrl else "resize")
            event.accept()
            return
        previous_position = QPointF(self.pos())
        super().mouseMoveEvent(event)
        self._gesture_moved = self._gesture_moved or self.pos() != previous_position
        self._commit_geometry(notify=False, change_kind="move")
        if self.pos() != previous_position:
            for item in self._companions():  # Qt has moved them already
                item._commit_geometry(notify=False, change_kind="move")

    def mouseReleaseEvent(self, event) -> None:
        if self._selection_gesture:
            # Qt would toggle the selection again on release.
            self._selection_gesture = False
            event.accept()
            return
        start = self._gesture_start_geometry
        current_size = (
            int(round(self.region.get("width", self.rect().width()))),
            int(round(self.region.get("height", self.rect().height()))),
        )
        resized = bool(self._gesture_size and current_size != self._gesture_size)
        change_kind = "scale" if resized and self._gesture_scaled else "resize" if resized else "move"
        if resized:
            self.region["typeset_box_manual"] = True
        was_dragged = self._gesture_moved
        self._scale_font_gesture = False
        self._gesture_scaled = False
        self._gesture_moved = False
        if self._resize_edges and any(self._resize_edges):
            self._resize_edges = None
            if resized:
                self._commit_geometry(change_kind=change_kind, notify=False)
            elif was_dragged:
                self._restore_look()
            views = self.scene().views() if self.scene() is not None else []
            if views and getattr(views[0], "_resize_fit_pending", None) is self:
                views[0]._fit_pending_resize()  # what stays is composed for the final size
            # On whole pixels, like what is stored: the next press must not
            # find another size.
            place = self.pos()
            self.setRect(QRectF(self.region["x"] - place.x(), self.region["y"] - place.y(),
                                self.region["width"], self.region["height"]))
            changed = start is not None and tuple(int(self.region.get(name, 0)) for name in (
                "x", "y", "width", "height",
            )) != start
            if changed:
                if change_kind == "scale" and self._on_scaled is not None:
                    self._on_scaled(self)
                self._on_changed(change_kind)
            self._initial_layout = self._initial_look = None
            self._gesture_size = None
            self._gesture_start_geometry = None
            self.setCursor(Qt.SizeAllCursor)
            event.accept()
            return
        companions = self._companions() if change_kind == "move" else []
        super().mouseReleaseEvent(event)
        self._commit_geometry(change_kind=change_kind, notify=False)
        changed = start is not None and tuple(int(self.region.get(name, 0)) for name in (
            "x", "y", "width", "height",
        )) != start
        if changed:
            if change_kind == "move" and self._on_moved is not None:
                self._on_moved(self, start[0], start[1])
                for item in companions:
                    before, item._gesture_start_geometry = item._gesture_start_geometry, None
                    if before is not None:
                        item.setSelected(True)
                        self._on_moved(item, before[0], before[1])
            self._on_changed(change_kind)
        elif companions and event.button() == Qt.LeftButton:
            self._select_alone()
        self._gesture_size = None
        self._gesture_start_geometry = None

    def hoverMoveEvent(self, event) -> None:
        if self.locked:
            self.setCursor(Qt.ArrowCursor)
        else:
            self._set_cursor(self._edges_at(event.pos()))
        super().hoverMoveEvent(event)

    def _announce_hover(self, inside: bool) -> None:
        views = self.scene().views() if self.scene() is not None else []
        if views and hasattr(views[0], "region_hovered"):
            views[0].region_hovered.emit(str(self.region.get("id", "")) if inside else "")

    def hoverEnterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        self._announce_hover(True)
        super().hoverEnterEvent(event)

    def contextMenuEvent(self, event) -> None:
        if self.locked:
            event.accept()
            return
        translator = getattr(QApplication.instance(), "_kuro_ui_translator", None)
        language = getattr(translator, "language", "es")
        menu = QMenu()
        kind_menu = menu.addMenu(translate_text("Tipo de globo", language))
        group = QActionGroup(kind_menu)
        group.setExclusive(True)
        current = str(self.region.get("balloon_kind", "dialogue")) if self.region.get("balloon_kind_manual") else "auto"
        for kind, label in (
            ("auto", "Automático"), ("dialogue", "Diálogo"),
            ("shout", "Grito"), ("thought", "Pensamiento"), ("caption", "Cuadro"), ("sfx", "SFX"),
        ):
            action = kind_menu.addAction(translate_text(label, language))
            action.setCheckable(True)
            action.setChecked(current == kind)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, selected=kind: self._on_kind_change(self, selected)
                                     if self._on_kind_change is not None else None)
        menu.addSeparator()
        hyphenation = menu.addAction(translate_text("Separar palabras largas con guion", language))
        hyphenation.setCheckable(True)
        hyphenation.setChecked(bool(self.region.get("style", {}).get("hyphenation", True)))
        hyphenation.triggered.connect(
            lambda checked: self._on_hyphenation_change(self, bool(checked))
            if self._on_hyphenation_change is not None else None
        )
        menu.addSeparator()
        views = self.scene().views() if self.scene() is not None else []
        chosen = [item for item in self.scene().selectedItems() if isinstance(item, TextRegionItem)] if views else []
        if len(chosen) > 1 and self in chosen:
            merge = menu.addAction(translate_text("Unir cajas", language))
            merge.triggered.connect(lambda: views[0].regions_merge_requested.emit(
                [str(item.region.get("id", "")) for item in chosen]))
        del_action = menu.addAction(translate_text("Eliminar caja (Supr)", language))
        del_action.triggered.connect(lambda: self._on_deleted(self))
        menu.exec(event.screenPos())
        event.accept()

    def hoverLeaveEvent(self, event) -> None:
        self._hovered = False
        self._announce_hover(False)
        self.unsetCursor()
        self.update()
        super().hoverLeaveEvent(event)

    def _commit_geometry(self, notify: bool = True, change_kind: str = "geometry") -> None:
        previous_x = int(self.region.get("x", 0))
        previous_y = int(self.region.get("y", 0))
        previous_width = int(self.region.get("width", self.rect().width()))
        previous_height = int(self.region.get("height", self.rect().height()))
        scene_rect = self.mapRectToScene(self.rect())
        # Edges, not sizes: the corner that is not dragged must not tremble.
        current_x, current_y = round(scene_rect.left()), round(scene_rect.top())
        if change_kind != "move":
            current_width = max(1, round(scene_rect.right()) - current_x)
            current_height = max(1, round(scene_rect.bottom()) - current_y)
        else:
            current_width, current_height = previous_width, previous_height
        self.region.update({
            "x": current_x, "y": current_y,
            "width": current_width, "height": current_height,
        })
        if self._on_preview is not None:
            live_kind = change_kind if change_kind == "scale" else (
                "resize" if (current_width, current_height) != (previous_width, previous_height) else "move"
            )
            self._on_preview(
                self, live_kind, current_x - previous_x, current_y - previous_y,
            )
        if notify:
            self._on_changed(change_kind)

    def paint(self, painter, option, widget=None) -> None:
        selected = self.isSelected() or self._linked
        accent = QColor(self.BORDER_COLOR)
        # Everything keeps its size on the screen at any zoom.
        scale = 1.0 / max(0.05, QStyleOptionGraphicsItem.levelOfDetailFromTransform(painter.worldTransform()))
        rect = self.rect()
        corner = min(5.0 * scale, rect.width() / 6, rect.height() / 6)
        painter.setRenderHint(QPainter.Antialiasing)
        glow = QColor(accent)
        glow.setAlpha(75)
        if self._hovered and not selected:
            wash = QColor(accent)
            wash.setAlpha(26)
            painter.setPen(Qt.NoPen)
            painter.setBrush(wash)
            painter.drawRoundedRect(rect, corner, corner)
        # A light line under the coral one: the box shows on any drawing.
        lines = [(glow, 8), (QColor(255, 255, 255, 220), 4), (accent, 2)] if selected else [
            (QColor(255, 255, 255, 150), 3), (accent, 1.75 if self._hovered else 1.25)]
        painter.setBrush(Qt.NoBrush)
        for tint, width in lines:
            pen = QPen(tint, width)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRoundedRect(rect, corner, corner)
        if (self.isSelected() or self._hovered) and not self.locked:
            handle_pen = QPen(accent, 1.75)
            handle_pen.setCosmetic(True)
            painter.setPen(handle_pen)
            painter.setBrush(QColor("#FFFFFF"))
            side = min(10.0 * scale, 40.0, rect.width() / 2, rect.height() / 2)
            for point in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
                painter.drawEllipse(point, side / 2, side / 2)
            if self.isSelected():
                centre, long, thin = rect.center(), 16.0 * scale, 6.0 * scale
                pills = []
                if self._has_side_handles(rect.width()):
                    pills += [QRectF(centre.x() - long / 2, y - thin / 2, long, thin) for y in (rect.top(), rect.bottom())]
                if self._has_side_handles(rect.height()):
                    pills += [QRectF(x - thin / 2, centre.y() - long / 2, thin, long) for x in (rect.left(), rect.right())]
                for pill in pills:
                    painter.drawRoundedRect(pill, thin / 2, thin / 2)
        number = str(self.region.get("number", ""))
        if number:
            # A tab over the box, never higher than a third of it: inside, it
            # covered the first letters. At the edge of the page it sits on the line.
            # Amber with a mark: the text does not fit.
            overflow = self.overflowing and bool(str(self.region.get("applied_text") or "").strip())
            label = f"{number} !" if overflow else number
            size = min(1.0 * scale, rect.height() / 57, rect.width() / 48)
            if overflow:
                # The warning is read at any zoom and on the smallest box.
                size = max(size, 0.8 * min(scale, self.TAB_LIMIT))
            painter.save()
            painter.translate(rect.topLeft())
            painter.scale(size, size)
            above = self.mapToScene(rect.topLeft()).y() >= 23 * size
            text = QRectF(0 if above else 8, -23 if above else -8, max(17, 10 + 7 * len(label)), 17)
            badge = text.adjusted(0, 0, 11, 0) if self.locked else text
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme_color("warning")) if overflow else accent if selected else QColor(theme_color("bg3")))
            painter.drawRoundedRect(badge, 8.5, 8.5)
            painter.setPen(QColor(theme_color("on_accent" if selected or overflow else "text")))
            font = QFont(UI_FONT)
            font.setPixelSize(11)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.drawText(text, Qt.AlignCenter, label)
            if self.locked:
                # A small padlock: why this box does not move.
                body = QRectF(text.right() - 1, text.top() + 8, 7, 5)
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(painter.pen().color(), 1.2))
                painter.drawArc(body.adjusted(1.2, -4, -1.2, 0), 0, 180 * 16)
                painter.fillRect(body, painter.pen().color())
            painter.restore()


class ComparisonDividerItem(QGraphicsLineItem):
    """Draggable vertical boundary: original on the left, clean result on the right."""

    def __init__(self, moved) -> None:
        super().__init__()
        self._moved = moved
        self._maximum_x = 0.0
        self.setPen(QPen(QColor("#FFB84D"), 2.0))
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.SizeHorCursor)
        self.setZValue(18)
        self.setToolTip("Arrastra para comparar limpieza y original")

    def set_bounds(self, width: float, height: float) -> None:
        self._maximum_x = max(0.0, width)
        self.setLine(0, 0, 0, max(0.0, height))

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            position = QPointF(max(0.0, min(float(value.x()), self._maximum_x)), 0.0)
            self._moved(position.x())
            return position
        return super().itemChange(change, value)


class CanvasView(QGraphicsView):
    page_available = Signal(bool)
    zoom_changed = Signal(int)
    paths_dropped = Signal(list)
    peek_changed = Signal(bool)
    FONT_MEASURES_LIMIT = 60000  # a few MB: a long drag over several fonts
    _peeking = False
    _peek_hidden: tuple = ()

    def peek_original(self, peeking: bool) -> None:
        """While a key is held, the page as it was: no cleaning, no texts."""
        if bool(peeking) == self._peeking:
            return
        self._peeking = bool(peeking)
        if self._peeking:
            self._peek_hidden = tuple(
                item for item in (*self._regions, *self._watermark_items) if item.isVisible()
            )
            for item in self._peek_hidden:
                item.setVisible(False)
            self._clean_clip_item.setVisible(False)
        else:
            for item in self._peek_hidden:
                try:
                    if item.scene() is self.scene:
                        item.setVisible(True)
                except RuntimeError:
                    pass  # the page changed while the key was down
            self._peek_hidden = ()
            self._clean_clip_item.setVisible(self._clean_layer_visible)
        self.peek_changed.emit(self._peeking)

    def focusOutEvent(self, event) -> None:
        self.peek_original(False)
        super().focusOutEvent(event)
    regions_changed = Signal(object)
    retouch_committed = Signal(object)
    # The part of a stroke that went on into the page above (-1) or below (1).
    neighbour_retouch_committed = Signal(int, object)
    mask_stroke_committed = Signal(object)
    mask_preview_erase_committed = Signal(object)
    mask_apply_requested = Signal()
    mask_cancel_requested = Signal()
    color_picked = Signal(QColor)
    brush_size_changed = Signal(int)
    brush_mode_toggle_requested = Signal(str)
    text_layout_status_changed = Signal(object)
    watermark_positions_changed = Signal(object)
    sfx_nodes_changed = Signal(int, object)
    region_edit_requested = Signal(int)
    region_kind_requested = Signal(str, str)
    region_hyphenation_requested = Signal(str, bool)
    inline_text_committed = Signal(int, str)
    inline_step_requested = Signal(str, int)  # region id, forward (1) or back (-1)
    region_hovered = Signal(str)
    regions_merge_requested = Signal(object)
    performance_measured = Signal(str, float)
    # Continuous strip: the active page stays fully editable while its
    # neighbours are shown above and below as composed previews.
    strip_page_requested = Signal(int)
    strip_previews_requested = Signal(object)

    STRIP_PREVIEW_PIXELS = 6_000_000
    STRIP_MAX_NEIGHBOURS = 3

    def __init__(self, parent: QWidget | None = None) -> None:
        self.scene = QGraphicsScene()
        super().__init__(self.scene, parent)
        self._fitted = self._fitting = False
        self._pixmap_item = QGraphicsPixmapItem()
        # Long webtoon pages can exceed 60,000 px.  The default alpha-mask
        # shape makes Qt inspect that complete raster while zooming even though
        # the page is a plain rectangle.
        self._pixmap_item.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
        self._pixmap_item.setTransformationMode(Qt.FastTransformation)
        self.scene.addItem(self._pixmap_item)
        self._regions: list[TextRegionItem] = []
        self._clean_items: list[QGraphicsPixmapItem] = []
        self._clean_render_generation = 0
        self._clean_layer_visible = True
        self._clean_layer_opacity = 1.0
        self._retouch_layer_states = normalized_layer_states(None)
        self._pending_clean_patches: list[dict] = []
        self._clean_source_patches: list[dict] = []
        self._staging_clean_items: list[QGraphicsPixmapItem] = []
        self._replace_clean_pending = False
        self._clean_render_started = 0.0
        self._clean_render_timer = QTimer(self)
        self._clean_render_timer.setSingleShot(True)
        self._clean_render_timer.timeout.connect(self._render_clean_batch)
        self._zoom_settle_timer = QTimer(self)
        self._zoom_settle_timer.setSingleShot(True)
        self._zoom_settle_timer.setInterval(140)
        self._zoom_settle_timer.timeout.connect(self._finish_interactive_zoom)
        self._wheel_zoom_timer = QTimer(self)
        self._wheel_zoom_timer.setSingleShot(True)
        self._wheel_zoom_timer.setInterval(16)
        self._wheel_zoom_timer.timeout.connect(self._apply_pending_wheel_zoom)
        self._pending_wheel_zoom = 100
        self._comparison_enabled = False
        self._comparison_ratio = 0.5
        self._clean_clip_item = QGraphicsRectItem()
        self._clean_clip_item.setPen(Qt.NoPen)
        self._clean_clip_item.setBrush(Qt.NoBrush)
        self._clean_clip_item.setFlag(QGraphicsItem.ItemClipsChildrenToShape, True)
        self._clean_clip_item.setAcceptedMouseButtons(Qt.NoButton)
        self._clean_clip_item.setZValue(1)
        self.scene.addItem(self._clean_clip_item)
        self._comparison_divider = ComparisonDividerItem(self._comparison_divider_moved)
        self._comparison_divider.setVisible(False)
        self.scene.addItem(self._comparison_divider)
        self._text_items: list[QGraphicsTextItem] = []
        self._text_values: list[str] = []
        self._inline_editor: InlineTextEditorItem | None = None
        self._inline_editor_container: QGraphicsRectItem | None = None
        self._inline_editor_index = -1
        self._inline_original_display_text = ""
        self._inline_reflowing = False
        self._inline_overflow_hint: QGraphicsSimpleTextItem | None = None
        # What the editor shows is broken into lines and maybe in capitals;
        # this is the sentence behind it.
        self._inline_written = ""
        self._inline_shown = ""
        self._inline_history: list[tuple[str, int, str]] = []
        self._inline_history_index = -1
        self._inline_reflow_timer = QTimer(self)
        self._inline_reflow_timer.setSingleShot(True)
        self._inline_reflow_timer.setInterval(90)
        self._inline_reflow_timer.timeout.connect(self._reflow_inline_text)
        self._text_render_generation = 0
        self._text_batch_active = False
        self._text_batch_size = 6
        self._resource_profile = "balanced"
        self._text_viewport_margin = 0.35
        self._retain_offscreen_text = True
        self._deferred_text_indices: set[int] = set()
        # Boxes changed together whose text is still to be composed.
        self._queued_text_layers: dict[int, dict] = {}
        self._queued_text_regions: list[dict] = []
        self._queued_text_generation = 0
        self._queued_text_timer = QTimer(self)
        self._queued_text_timer.setSingleShot(True)
        self._queued_text_timer.setInterval(1)
        self._queued_text_timer.timeout.connect(self._compose_queued_text_layers)
        self._visible_text_timer = QTimer(self)
        self._visible_text_timer.setSingleShot(True)
        self._visible_text_timer.setInterval(35)
        self._visible_text_timer.timeout.connect(self._render_visible_deferred_text)
        self._last_region_change_kind = "structural"
        self._watermark_items: list[WatermarkPixmapItem] = []
        self._sfx_node_items: list[SFXNodeHandle] = []
        self._sfx_guide_items: list[QGraphicsLineItem] = []
        self._sfx_node_region_index = -1
        self._sfx_preview_timer = QTimer(self)
        self._sfx_preview_timer.setSingleShot(True)
        self._sfx_preview_timer.setInterval(24)
        self._sfx_preview_timer.timeout.connect(self._render_pending_sfx_preview)
        self._pending_sfx_preview_index = -1
        self._balloon_mask_cache: OrderedDict[tuple, tuple[tuple[int, int, int, int], np.ndarray]] = OrderedDict()
        self._balloon_mask_cache_bytes = 0
        self._balloon_mask_cache_limit = 24 * 1024 * 1024
        self._text_layout_cache: OrderedDict[tuple, dict] = OrderedDict()
        # Widths already measured, by font and size. Resizing a box composes
        # the same words again and again: only the room they get changes.
        self._font_measures: dict[str, dict[int, tuple[QFontMetricsF, dict[str, float]]]] = {}
        self._font_measures_count = 0
        self._text_layout_cache_limit = 128
        self._sfx_glyph_cache: OrderedDict[tuple, tuple[list[tuple[str, float, QPainterPath]], str]] = OrderedDict()
        self._sfx_glyph_cache_limit = 64
        self._mask_preview_items: list[QGraphicsPixmapItem] = []
        self._empty_hint: QGraphicsSimpleTextItem | None = None
        self._image_preview_only = False
        self._zoom = 100
        self._manga_mode = False
        self._drawing_item: TextRegionItem | None = None
        self._draw_origin = None
        self._brush_mode: str | None = None
        self._stroke_mode: str | None = None  # Alt swaps add and remove for one stroke
        self.last_toggled = None
        self._picker_once = False
        self._brush_size = 15
        self._clone_source_point: QPointF | None = None
        self._clone_stroke_start: QPointF | None = None
        self._size_adjust_last_x: float | None = None
        self._size_adjust_remainder = 0.0
        self._brush_color = QColor("#FFFFFF")
        self._stroke_points: list[QPointF | None] = []
        self._stroke_view_points: list[QPointF] = []
        self._stroke_last_view_position: QPointF | None = None
        self._stroke_last_scroll: tuple[int, int] | None = None
        self._stroke_preview: QGraphicsPixmapItem | None = None
        self._brush_cursor = QGraphicsEllipseItem()
        cursor_pen = QPen(QColor("#FFFFFF"), 1.2, Qt.SolidLine)
        cursor_pen.setCosmetic(True)
        self._brush_cursor.setPen(cursor_pen)
        self._brush_cursor.setBrush(QColor(0, 207, 232, 36))
        self._brush_cursor.setZValue(20)
        self._brush_cursor.setAcceptedMouseButtons(Qt.NoButton)
        self._brush_cursor.setVisible(False)
        self.scene.addItem(self._brush_cursor)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor(theme_color("canvas")))
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)
        self.setFrameShape(QFrame.NoFrame)
        self.setAcceptDrops(True)
        self.text_layout_status_changed.connect(self._mark_overflow)
        self.verticalScrollBar().valueChanged.connect(self._schedule_visible_text_render)
        self.horizontalScrollBar().valueChanged.connect(self._schedule_visible_text_render)
        self._strip_enabled = False
        self._strip_pages: list[tuple[str, int, int]] = []
        self._strip_active = -1
        self._strip_pending: int | None = None
        self._strip_requested = -1
        self._strip_applying = False
        # Neighbour layout relative to the active page: index -> scene rect.
        self._strip_rects: dict[int, QRectF] = {}
        self._strip_items: dict[str, QGraphicsRectItem] = {}
        self._strip_previews: dict[str, QPixmap] = {}
        self._strip_stale: set[str] = set()
        self._spill_items: list[QGraphicsPixmapItem] = []
        # A page chosen by hand stays the edited one until the view is scrolled.
        self._strip_hold = False
        self._strip_by_scroll = False
        self._resize_fit_due = 0.0
        self._resize_fit_pending = None
        self._resize_fit_timer = QTimer(self)
        self._resize_fit_timer.setSingleShot(True)
        self._resize_fit_timer.timeout.connect(self._fit_pending_resize)
        self._strip_check_timer = QTimer(self)
        self._strip_check_timer.setSingleShot(True)
        self._strip_check_timer.setInterval(0)
        self._strip_check_timer.timeout.connect(self._check_strip_boundary)
        self.verticalScrollBar().valueChanged.connect(self._schedule_strip_check)

    # ---- Continuous strip -------------------------------------------------
    @property
    def strip_enabled(self) -> bool:
        return self._strip_enabled

    @property
    def strip_active(self) -> int:
        return self._strip_active if self._strip_pending is None else self._strip_pending

    def set_strip_mode(self, enabled: bool, pages: list[tuple[str, int, int]] | None = None,
                       active: int = 0) -> None:
        """Show the chapter as one continuous strip around the editable page.

        ``pages`` holds ``(key, width, height)`` per page in chapter order.
        Only the active page owns boxes, text, cleaning and brushes; the
        others are read-only previews that become editable when reached.
        """
        if not enabled:
            self._strip_enabled = False
            self._strip_pending = None
            self._strip_requested = -1
            self._strip_active = -1
            self._strip_rects.clear()
            for item in self._strip_items.values():
                self.scene.removeItem(item)
            self._strip_items.clear()
            self._strip_previews.clear()
            self._strip_stale.clear()
            if not self._pixmap_item.pixmap().isNull():
                self.scene.setSceneRect(self._image_scene_rect())
            self.viewport().update()
            return
        self._strip_enabled = True
        self._strip_pages = list(pages or [])
        self._strip_active = -1
        self._strip_pending = None
        self._strip_requested = -1
        self._strip_active = max(0, min(int(active), len(self._strip_pages) - 1))
        self._apply_strip_layout()
        self.fit_width()

    def set_strip_pages(self, pages: list[tuple[str, int, int]], active: int) -> None:
        """Announce the page about to be shown (before its pixels arrive)."""
        if not self._strip_enabled:
            return
        old_keys = [entry[0] for entry in self._strip_pages]
        active = max(0, min(int(active), len(pages) - 1)) if pages else -1
        current_key = (
            old_keys[self._strip_active] if 0 <= self._strip_active < len(old_keys) else None
        )
        current_rect = QRectF(self._page_scene_rect())
        snapshot = None
        if (current_key is not None and self._strip_pending is None
                and not (active >= 0 and pages[active][0] == current_key)
                and not self._pixmap_item.pixmap().isNull()):
            # Keep the outgoing page visible as a neighbour: capture what it
            # shows now (text, cleaning, marks) while its layers are present.
            snapshot = self._snapshot_active_page()
        self._strip_pages = list(pages)
        if current_key is not None and active >= 0 and pages[active][0] == current_key:
            # Same page (reordering or a page list change): re-layout in place.
            self._strip_pending = None
            self._strip_active = active
            self._strip_requested = -1
            self._apply_strip_layout()
            return
        if current_key is not None:
            if snapshot is not None:
                self._strip_previews[current_key] = snapshot
            self._strip_stale.add(current_key)
        # Remap the neighbour rects from old indices to the new order.
        remapped = {}
        for index, rect in self._strip_rects.items():
            if 0 <= index < len(old_keys):
                key = old_keys[index]
                new_index = next((i for i, entry in enumerate(pages) if entry[0] == key), None)
                if new_index is not None:
                    remapped[new_index] = rect
        if current_key is not None:
            new_index = next((i for i, entry in enumerate(pages) if entry[0] == current_key), None)
            if new_index is not None and 0 <= self._strip_active < len(old_keys):
                remapped[new_index] = current_rect
        self._strip_rects = remapped
        self._strip_pending = active

    def set_strip_preview(self, key: str, image: QImage) -> None:
        if not self._strip_enabled or image is None or image.isNull():
            return
        self._strip_previews[key] = QPixmap.fromImage(image)
        self._strip_stale.discard(key)
        item = self._strip_items.get(key)
        if item is not None:
            self._install_strip_preview(item, key)

    def invalidate_strip_previews(self, keys=None) -> None:
        """Mark neighbour previews outdated; the stale image stays until replaced."""
        if not self._strip_enabled:
            return
        self._strip_stale.update(self._strip_previews.keys() if keys is None else keys)
        self._request_strip_previews()

    def set_spilled_text(self, pieces: list[tuple[QImage, float, float]]) -> None:
        """Text of a neighbour's box that crosses the join into the page being edited.

        It belongs to the other page, so it is only shown here: a click
        goes through it to this page's own boxes.
        """
        for item in self._spill_items:
            self.scene.removeItem(item)
        self._spill_items = []
        for image, x, y in pieces:
            item = QGraphicsPixmapItem(QPixmap.fromImage(image))
            item.setPos(x, y)
            item.setZValue(2)
            item.setAcceptedMouseButtons(Qt.NoButton)
            self.scene.addItem(item)
            self._spill_items.append(item)

    def strip_neighbour_keys(self) -> list[str]:
        return [self._strip_pages[index][0] for index in sorted(self._strip_rects)
                if 0 <= index < len(self._strip_pages) and index != self._strip_active]

    def _request_strip_previews(self) -> None:
        missing = [key for key in self.strip_neighbour_keys()
                   if key not in self._strip_previews or key in self._strip_stale]
        if missing:
            self.strip_previews_requested.emit(missing)

    def _snapshot_active_page(self) -> QPixmap | None:
        rect = self._page_scene_rect()
        if rect.isEmpty():
            return None
        scale = min(1.0, math.sqrt(self.STRIP_PREVIEW_PIXELS / max(1.0, rect.width() * rect.height())))
        width, height = max(1, round(rect.width() * scale)), max(1, round(rect.height() * scale))
        image = QImage(width, height, QImage.Format_RGB32)
        image.fill(QColor("white"))
        hidden = [item for item in (*self._regions, self._brush_cursor, self._comparison_divider,
                                    *self._sfx_node_items, *self._sfx_guide_items, *self._mask_preview_items)
                  if item.isVisible()]
        if self._inline_editor_container is not None and self._inline_editor_container.isVisible():
            hidden.append(self._inline_editor_container)
        for item in self._strip_items.values():
            if item.isVisible():
                hidden.append(item)
        for item in hidden:
            item.setVisible(False)
        selected = self.scene.selectedItems()
        try:
            painter = QPainter(image)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.setRenderHint(QPainter.Antialiasing, True)
            self.scene.render(painter, QRectF(0, 0, width, height), rect)
            painter.end()
        finally:
            for item in hidden:
                item.setVisible(True)
            for item in selected:
                item.setSelected(True)
        return QPixmap.fromImage(image)

    def _mark_overflow(self, states: list) -> None:
        """The number of a box says when its text does not fit."""
        for item, overflow in zip(self._regions, states):
            if item.overflowing != bool(overflow):
                item.overflowing = bool(overflow)
                item.update()

    def _strip_layout(self, active: int) -> dict[int, QRectF]:
        pages = self._strip_pages
        if not 0 <= active < len(pages):
            return {}
        _key, width, height = pages[active]
        scale = max(0.01, float(self.transform().m11()))
        reach = max(float(height) * 0.25, self.viewport().height() / scale)
        rects: dict[int, QRectF] = {}
        top, covered = 0.0, 0.0
        for index in range(active - 1, max(-1, active - 1 - self.STRIP_MAX_NEIGHBOURS), -1):
            _k, w, h = pages[index]
            top -= h
            rects[index] = QRectF((width - w) / 2, top, w, h)
            covered += h
            if covered >= reach:
                break
        bottom, covered = float(height), 0.0
        for index in range(active + 1, min(len(pages), active + 1 + self.STRIP_MAX_NEIGHBOURS)):
            _k, w, h = pages[index]
            rects[index] = QRectF((width - w) / 2, bottom, w, h)
            bottom += h
            covered += h
            if covered >= reach:
                break
        return rects

    def _apply_strip_layout(self, previous_center: QPointF | None = None) -> None:
        """Place neighbours around the active page; keep the reader's place."""
        if not self._strip_enabled:
            return
        self._strip_applying = True
        try:
            translate = None
            jumped = False
            if self._strip_pending is not None:
                new_active = self._strip_pending
                old_rect = self._strip_rects.get(new_active)
                if previous_center is not None and old_rect is not None:
                    translate = previous_center - old_rect.topLeft()
                else:
                    jumped = previous_center is not None
                self._strip_active = new_active
                self._strip_pending = None
                # Chosen with a click or in the list: near a join the middle
                # of the view is still on the other page, which took it back.
                self._strip_hold = not self._strip_by_scroll
                self._strip_by_scroll = False
            self._strip_requested = -1
            rects = self._strip_layout(self._strip_active)
            self._strip_rects = rects
            wanted = {self._strip_pages[index][0]: rect for index, rect in rects.items()}
            for key in list(self._strip_items):
                if key not in wanted:
                    self.scene.removeItem(self._strip_items.pop(key))
            for key in list(self._strip_previews):
                if key not in wanted:
                    self._strip_previews.pop(key)
                    self._strip_stale.discard(key)
            for key, rect in wanted.items():
                item = self._strip_items.get(key)
                if item is None:
                    item = QGraphicsRectItem()
                    item.setPen(QPen(Qt.NoPen))
                    item.setBrush(QColor("#30353b"))
                    item.setZValue(-5)
                    item.setAcceptedMouseButtons(Qt.NoButton)
                    self.scene.addItem(item)
                    self._strip_items[key] = item
                item.setRect(0, 0, rect.width(), rect.height())
                item.setPos(rect.topLeft())
                self._install_strip_preview(item, key)
            page = self._page_scene_rect()
            if 0 <= self._strip_active < len(self._strip_pages):
                _key, width, height = self._strip_pages[self._strip_active]
                page = QRectF(0, 0, width, height)
            bounds = QRectF(page)
            for rect in rects.values():
                bounds = bounds.united(rect)
            self.scene.setSceneRect(bounds)
            if translate is not None:
                self.centerOn(translate)
            elif jumped:
                # A jump from the page list: start at the top of the page.
                half = self.viewport().height() / max(0.01, self.transform().m11()) / 2
                self.centerOn(page.width() / 2, min(page.height() / 2, half))
        finally:
            self._strip_applying = False
        self.viewport().update()
        self._request_strip_previews()
        self._schedule_strip_check()

    def _install_strip_preview(self, item: QGraphicsRectItem, key: str) -> None:
        pixmap = self._strip_previews.get(key)
        children = item.childItems()
        child = children[0] if children else None
        if pixmap is None:
            if child is not None:
                child.setVisible(False)
            return
        if child is None:
            child = QGraphicsPixmapItem(item)
            child.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
            child.setTransformationMode(Qt.SmoothTransformation)
            child.setAcceptedMouseButtons(Qt.NoButton)
        child.setPixmap(pixmap)
        rect = item.rect()
        child.setTransform(QTransform.fromScale(
            rect.width() / max(1, pixmap.width()), rect.height() / max(1, pixmap.height())))
        child.setVisible(True)

    def _strip_index_at(self, scene_position: QPointF) -> int | None:
        for index, rect in self._strip_rects.items():
            if rect.contains(scene_position):
                return index
        return None

    def _schedule_strip_check(self, *scrolled) -> None:
        if self._strip_enabled and not self._strip_applying:
            if scrolled:
                self._strip_hold = False
            self._strip_check_timer.start()

    def _check_strip_boundary(self) -> None:
        """Hand editing to the neighbour that now fills the middle of the view."""
        if (not self._strip_enabled or self._strip_applying or self._strip_pending is not None
                or self._strip_requested >= 0 or self._pixmap_item.pixmap().isNull() or self._strip_hold):
            return
        # Never switch pages in the middle of a gesture or while typing.
        if (self._inline_editor is not None or self._drawing_item is not None
                or self._stroke_preview is not None or self.scene.mouseGrabberItem() is not None):
            return
        center = self.mapToScene(self.viewport().rect().center())
        page = self._page_scene_rect()
        target = None
        if center.y() < page.top():
            target = self._strip_index_at(QPointF(page.center().x(), center.y()))
            if target is None and self._strip_active > 0 and (self._strip_active - 1) in self._strip_rects:
                target = self._strip_active - 1
        elif center.y() > page.bottom():
            target = self._strip_index_at(QPointF(page.center().x(), center.y()))
            if target is None and (self._strip_active + 1) in self._strip_rects:
                target = self._strip_active + 1
        if target is not None and target != self._strip_active:
            self._strip_requested = target
            self._strip_by_scroll = True
            self.strip_page_requested.emit(target)

    def fit_width(self) -> None:
        page = self._page_scene_rect()
        if self._strip_enabled and 0 <= self._strip_active < len(self._strip_pages):
            page = QRectF(0, 0, self._strip_pages[self._strip_active][1], self._strip_pages[self._strip_active][2])
        if page.width() <= 0:
            return
        self._fitted = False
        center = self.mapToScene(self.viewport().rect().center())
        zoom = max(10, min(400, int((self.viewport().width() - 24) * 100 / page.width())))
        self.resetTransform()
        self.scale(zoom / 100, zoom / 100)
        self._zoom = zoom
        self._pending_wheel_zoom = zoom
        self.zoom_changed.emit(zoom)
        self.centerOn(page.width() / 2, center.y())
        self._schedule_visible_text_render()

    def drawBackground(self, painter, rect) -> None:
        super().drawBackground(painter, rect)
        if self._pixmap_item.pixmap().isNull():
            return
        page = self._page_scene_rect()
        pixel = 1.0 / max(0.01, self.transform().m11())
        painter.save()
        painter.setPen(Qt.NoPen)
        for spread, alpha in ((6, 7), (4, 9), (2, 14)):
            grow = spread * pixel
            painter.setBrush(QColor(23, 24, 28, alpha))
            painter.drawRoundedRect(page.adjusted(-grow, -grow / 2, grow, grow * 1.5), grow, grow)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme_color("page_edge")))
        painter.drawRect(page.adjusted(-pixel, -pixel, pixel, pixel))
        painter.restore()

    def drawForeground(self, painter, rect) -> None:
        super().drawForeground(painter, rect)
        if not self._strip_enabled or not self._strip_rects:
            return
        painter.save()
        # Nothing is drawn across the artwork: a balloon cut by the join has
        # to read as one. The joins are ticks in the margins, and the page
        # being edited carries a line down each side.
        page = self._page_scene_rect()
        pixel = 1.0 / max(0.01, self.transform().m11())
        pen = QPen(QColor(theme_color("accent")), 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        left = min([page.left(), *(r.left() for r in self._strip_rects.values())])
        right = max([page.right(), *(r.right() for r in self._strip_rects.values())])
        tick = 14 * pixel
        for edge in {page.top(), page.bottom(), *(r.top() for r in self._strip_rects.values())}:
            if rect.top() - 1 <= edge <= rect.bottom() + 1:
                painter.drawLine(QPointF(left - tick, edge), QPointF(left - 3 * pixel, edge))
                painter.drawLine(QPointF(right + 3 * pixel, edge), QPointF(right + tick, edge))
        active = QPen(QColor(theme_color("accent")), 2)
        active.setCosmetic(True)
        painter.setPen(active)
        painter.drawLine(QPointF(page.left() - 3 * pixel, page.top()), QPointF(page.left() - 3 * pixel, page.bottom()))
        painter.drawLine(QPointF(page.right() + 3 * pixel, page.top()), QPointF(page.right() + 3 * pixel, page.bottom()))
        painter.restore()

    def set_resource_policy(self, policy) -> None:
        cache_mb = max(4, int(getattr(policy, "balloon_cache_mb", 24)))
        self._balloon_mask_cache_limit = cache_mb * 1024 * 1024
        self._text_layout_cache_limit = 48 if str(getattr(policy, "name", "balanced")) == "low" else 128
        self._sfx_glyph_cache_limit = 24 if str(getattr(policy, "name", "balanced")) == "low" else 64
        profile = str(getattr(policy, "name", "balanced"))
        self._resource_profile = profile
        self._text_viewport_margin = max(0.0, float(getattr(policy, "text_viewport_margin", 0.35)))
        self._retain_offscreen_text = bool(getattr(policy, "retain_offscreen_text", True))
        self._text_batch_size = 2 if profile == "low" else (12 if profile == "high" else 6)
        self._trim_typesetting_caches()
        self._schedule_visible_text_render()

    def _trim_typesetting_caches(self) -> None:
        while self._balloon_mask_cache and self._balloon_mask_cache_bytes > self._balloon_mask_cache_limit:
            _, removed = self._balloon_mask_cache.popitem(last=False)
            self._balloon_mask_cache_bytes -= int(removed[1].nbytes)
        while len(self._text_layout_cache) > self._text_layout_cache_limit:
            self._text_layout_cache.popitem(last=False)
        while len(self._sfx_glyph_cache) > self._sfx_glyph_cache_limit:
            self._sfx_glyph_cache.popitem(last=False)

    def _measures_for(self, font: QFont):
        """Return ``metrics(size)`` and ``advance(size, text)`` for one font."""
        if self._font_measures_count > self.FONT_MEASURES_LIMIT:
            self._font_measures.clear(); self._font_measures_count = 0
        named = QFont(font)
        named.setPointSize(10)
        sizes = self._font_measures.setdefault(named.toString(), {})

        def entry(size: int) -> tuple[QFontMetricsF, dict[str, float]]:
            key = max(6, int(size))
            found = sizes.get(key)
            if found is None:
                named.setPointSize(key)
                found = sizes[key] = (QFontMetricsF(named), {})
            return found

        def advance(size: int, value: str) -> float:
            measured, widths = entry(size)
            width = widths.get(value)
            if width is None:
                width = widths[value] = measured.horizontalAdvance(value)
                self._font_measures_count += 1
            return width

        return (lambda size: entry(size)[0]), advance

    def _clear_typesetting_caches(self) -> None:
        self._balloon_mask_cache.clear(); self._balloon_mask_cache_bytes = 0
        self._text_layout_cache.clear()
        self._sfx_glyph_cache.clear()
        self._font_measures.clear(); self._font_measures_count = 0

    def trim_memory(self) -> None:
        """Release recomputable masks/layouts without touching visible artwork."""
        self._clear_typesetting_caches()
        self._evict_offscreen_text(force=True)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = local_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        self.paths_dropped.emit(paths)
        event.acceptProposedAction()

    def set_pixmap(
        self, pixmap: QPixmap | None, source_size: tuple[int, int] | None = None,
        preview: bool = False,
    ) -> None:
        # Layout/mask caches are keyed by pixmap identity and bounded by the
        # resource policy. Keeping them makes returning to a page cheap and
        # avoids rebuilding every text layer after each navigation.
        self.page_available.emit(True)
        self._trim_typesetting_caches()
        self.clear_watermark()
        self.clear_sfx_nodes()
        if self._empty_hint:
            self.scene.removeItem(self._empty_hint)
            self._empty_hint = None
        strip_center = self.mapToScene(self.viewport().rect().center()) if self._strip_enabled else None
        if pixmap:
            transform = QTransform()
            if preview and source_size and pixmap.width() > 0 and pixmap.height() > 0:
                source_width, source_height = max(1, int(source_size[0])), max(1, int(source_size[1]))
                preview_scale = source_width / pixmap.width()
                transform.scale(preview_scale, preview_scale)
            self._pixmap_item.setTransform(transform)
            self._pixmap_item.setPixmap(pixmap)
            self._pixmap_item.setPos(0, 0)
            if preview and source_size:
                self.scene.setSceneRect(0, 0, max(1, int(source_size[0])), max(1, int(source_size[1])))
            else:
                self.scene.setSceneRect(self._pixmap_item.mapRectToScene(self._pixmap_item.boundingRect()))
            self._image_preview_only = bool(preview)
        else:
            self._image_preview_only = False
            # A single lightweight preview is used until a real page is loaded.
            # Production images remain lazy-loaded through ImageManager.
            placeholder = QPixmap(800, 1200)
            placeholder.fill(QColor(theme_color("bg1")))
            painter = QPainter(placeholder)
            painter.setPen(QColor(theme_color("divider")))
            for position in range(0, placeholder.height(), 160):
                painter.drawLine(0, position, placeholder.width(), position)
            painter.setPen(QColor(theme_color("text2"))); painter.drawText(245, 100, "Vista previa de página larga")
            painter.end()
            self._pixmap_item.setPixmap(placeholder)
            # Preserve the geometry of a vertical webtoon without allocating a
            # 60k-pixel placeholder in memory.
            self.scene.setSceneRect(0, 0, 800, 59702)
        self._update_comparison_geometry()
        if self._strip_enabled and pixmap:
            # Keep zoom and continue from the same spot of the strip.
            self._apply_strip_layout(strip_center)
            return
        self.fit_image()
        self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())

    def set_image(self, image: QImage | None, source_size: tuple[int, int] | None = None) -> None:
        self.peek_original(False)
        pixmap = (
            QPixmap.fromImage(image, Qt.NoFormatConversion)
            if image is not None and not image.isNull() else None
        )
        self.set_pixmap(pixmap, source_size, preview=False)

    def set_loading_preview(self, image: QImage, source_size: tuple[int, int]) -> None:
        """Replace the previous page quickly while original pixels decode."""
        self._text_render_generation += 1
        self._text_batch_active = False
        self.set_regions([])
        for item in self._text_items:
            self.scene.removeItem(item)
        self._text_items.clear()
        self._text_values.clear()
        self._deferred_text_indices.clear()
        self.clear_mask_preview()
        self.clear_cleaning()
        pixmap = QPixmap.fromImage(image, Qt.NoFormatConversion)
        self.set_pixmap(pixmap, source_size, preview=True)


    def clear_page(self) -> None:
        self.set_strip_mode(False)
        self.page_available.emit(False)
        if self._empty_hint is not None:
            self.scene.removeItem(self._empty_hint)
            self._empty_hint = None
        self._text_render_generation += 1
        self._text_batch_active = False
        self._clear_typesetting_caches()
        self._pixmap_item.setPixmap(QPixmap())
        self.set_regions([])
        for item in self._text_items:
            self.scene.removeItem(item)
        self._text_items.clear()
        self._text_values.clear()
        self._deferred_text_indices.clear()
        self.clear_mask_preview()
        self.clear_cleaning()
        self.clear_watermark()
        self.clear_sfx_nodes()
        self.scene.setSceneRect(0, 0, 900, 900)
        self._empty_hint = QGraphicsSimpleTextItem("Abre un capítulo para comenzar")
        self._empty_hint.setBrush(QColor(theme_color("text2")))
        self._empty_hint.setFont(QFont(UI_FONT, 12))
        self._empty_hint.setPos(320, 420)
        self.scene.addItem(self._empty_hint)
        self.centerOn(self._empty_hint)

    def clear_watermark(self) -> None:
        for item in self._watermark_items:
            self.scene.removeItem(item)
        self._watermark_items.clear()

    def clear_sfx_nodes(self) -> None:
        self._sfx_preview_timer.stop()
        self._pending_sfx_preview_index = -1
        for item in [*self._sfx_node_items, *self._sfx_guide_items]:
            self.scene.removeItem(item)
        self._sfx_node_items.clear()
        self._sfx_guide_items.clear()
        self._sfx_node_region_index = -1

    def show_sfx_nodes(self, index: int) -> None:
        self.clear_sfx_nodes()
        if not 0 <= index < len(self._regions):
            return
        region = self._regions[index].region
        from core.typography_manager import TypographyManager
        style = TypographyManager.normalized(region.get("style", {}))
        region["style"] = style
        if not style.get("sfx_enabled", False) or not region.get("visible", True):
            return
        self._sfx_node_region_index = index
        x, y = float(region["x"]), float(region["y"])
        width, height = max(1.0, float(region["width"])), max(1.0, float(region["height"]))
        for corner in ("tl", "tr", "bl", "br"):
            handle = SFXNodeHandle(corner, self._sfx_node_moved)
            handle.setPos(
                x + width * float(style.get(f"sfx_quad_{corner}_x", 0)) / 100.0,
                y + height * float(style.get(f"sfx_quad_{corner}_y", 0)) / 100.0,
            )
            handle.set_interactive(self._brush_mode is None and not self._comparison_enabled)
            self.scene.addItem(handle); self._sfx_node_items.append(handle)
        if style.get("sfx_mesh_enabled", False):
            for row, column in MESH_NODES:
                handle = SFXNodeHandle(f"r{row}c{column}", self._sfx_node_moved, "mesh")
                local_x, local_y = mesh_node_position(style, width, height, row, column)
                handle.setPos(x + local_x, y + local_y)
                handle.set_interactive(self._brush_mode is None and not self._comparison_enabled)
                self.scene.addItem(handle); self._sfx_node_items.append(handle)
        if style.get("sfx_bezier_enabled", False):
            for control, default_x in (("c1", 33), ("c2", 67)):
                handle = SFXNodeHandle(control, self._sfx_node_moved, "bezier")
                handle.setPos(
                    x + width * float(style.get(f"sfx_bezier_{control}_x", default_x)) / 100.0,
                    y + height * (0.5 + float(style.get(f"sfx_bezier_{control}_y", 0)) / 100.0),
                )
                handle.set_interactive(self._brush_mode is None and not self._comparison_enabled)
                self.scene.addItem(handle); self._sfx_node_items.append(handle)
        guide_count = 4
        if style.get("sfx_mesh_enabled", False):
            guide_count += 12
        if style.get("sfx_bezier_enabled", False):
            guide_count += 3
        for _ in range(guide_count):
            guide = QGraphicsLineItem(); pen = QPen(QColor(12, 197, 215, 180), 1.2, Qt.DashLine)
            pen.setCosmetic(True); guide.setPen(pen); guide.setZValue(18); guide.setAcceptedMouseButtons(Qt.NoButton)
            self.scene.addItem(guide); self._sfx_guide_items.append(guide)
        self._update_sfx_guides()

    def _update_sfx_guides(self) -> None:
        if len(self._sfx_node_items) < 4 or len(self._sfx_guide_items) < 4:
            return
        guide_index = 0
        for guide, (start, end) in zip(self._sfx_guide_items[:4], ((0, 1), (1, 3), (3, 2), (2, 0))):
            guide.setLine(self._sfx_node_items[start].pos().x(), self._sfx_node_items[start].pos().y(),
                          self._sfx_node_items[end].pos().x(), self._sfx_node_items[end].pos().y())
            guide_index += 1
        handles = {(item.node_type, item.corner): item for item in self._sfx_node_items}
        if any(item.node_type == "mesh" for item in self._sfx_node_items):
            grid = {
                (0, 0): self._sfx_node_items[0], (0, 2): self._sfx_node_items[1],
                (2, 0): self._sfx_node_items[2], (2, 2): self._sfx_node_items[3],
            }
            for row, column in MESH_NODES:
                grid[(row, column)] = handles[("mesh", f"r{row}c{column}")]
            for row in range(3):
                for column in range(2):
                    first, second = grid[(row, column)], grid[(row, column + 1)]
                    self._sfx_guide_items[guide_index].setLine(first.pos().x(), first.pos().y(), second.pos().x(), second.pos().y())
                    guide_index += 1
            for column in range(3):
                for row in range(2):
                    first, second = grid[(row, column)], grid[(row + 1, column)]
                    self._sfx_guide_items[guide_index].setLine(first.pos().x(), first.pos().y(), second.pos().x(), second.pos().y())
                    guide_index += 1
        if any(item.node_type == "bezier" for item in self._sfx_node_items):
            index = self._sfx_node_region_index
            if 0 <= index < len(self._regions):
                region = self._regions[index].region
                start = QPointF(float(region["x"]), float(region["y"]) + float(region["height"]) / 2.0)
                end = QPointF(float(region["x"]) + float(region["width"]), start.y())
                points = [start, handles[("bezier", "c1")].pos(), handles[("bezier", "c2")].pos(), end]
                for first, second in zip(points, points[1:]):
                    self._sfx_guide_items[guide_index].setLine(first.x(), first.y(), second.x(), second.y())
                    guide_index += 1

    def _sfx_node_moved(self, _handle: SFXNodeHandle, final: bool = True) -> None:
        index = self._sfx_node_region_index
        if not 0 <= index < len(self._regions):
            return
        region = self._regions[index].region
        x, y = float(region["x"]), float(region["y"])
        width, height = max(1.0, float(region["width"])), max(1.0, float(region["height"]))
        values: dict[str, int] = {}
        for handle in self._sfx_node_items:
            if handle.node_type != "quad":
                continue
            values[f"sfx_quad_{handle.corner}_x"] = round((handle.pos().x() - x) / width * 100)
            values[f"sfx_quad_{handle.corner}_y"] = round((handle.pos().y() - y) / height * 100)
        values["sfx_quad_version"] = 1
        prospective = {**dict(region.get("style", {})), **values}
        for handle in self._sfx_node_items:
            if handle.node_type == "mesh":
                row, column = int(handle.corner[1]), int(handle.corner[3])
                dx, dy = mesh_offset_for_position(
                    prospective, width, height, row, column,
                    (handle.pos().x() - x, handle.pos().y() - y),
                )
                values[f"sfx_mesh_r{row}c{column}_dx"] = dx
                values[f"sfx_mesh_r{row}c{column}_dy"] = dy
            elif handle.node_type == "bezier":
                values[f"sfx_bezier_{handle.corner}_x"] = round((handle.pos().x() - x) / width * 100)
                values[f"sfx_bezier_{handle.corner}_y"] = round(((handle.pos().y() - y) / height - 0.5) * 100)
        region.setdefault("style", {}).update(values)
        self._update_sfx_guides()
        if final and 0 <= index < len(self._text_values):
            self._sfx_preview_timer.stop()
            self.update_text_layers(
                [index], list(self._text_values), [entry.region for entry in self._regions],
            )
        elif not final:
            self._pending_sfx_preview_index = index
            if not self._sfx_preview_timer.isActive():
                self._sfx_preview_timer.start()
        if final:
            self.sfx_nodes_changed.emit(index, values)

    def _render_pending_sfx_preview(self) -> None:
        index = self._pending_sfx_preview_index
        self._pending_sfx_preview_index = -1
        if 0 <= index < len(self._text_values):
            self.update_text_layers(
                [index], list(self._text_values), [entry.region for entry in self._regions],
            )

    def set_watermark(self, settings: dict | None, visible: bool = True, page_name: str = "") -> None:
        """Render a non-destructive watermark at original page coordinates."""
        self.clear_watermark()
        if not visible or not settings or self._pixmap_item.pixmap().isNull():
            return
        # During loading the pixmap contains only a reduced top crop. All
        # overlays use original scene coordinates, never thumbnail dimensions.
        bounds = self._page_scene_rect()
        page_size = (round(bounds.width()), round(bounds.height()))
        mark = prepare_watermark(page_size, settings)
        if mark is None:
            return
        rgba = mark.convert("RGBA")
        raw = rgba.tobytes("raw", "RGBA")
        image = QImage(raw, rgba.width, rgba.height, rgba.width * 4, QImage.Format_RGBA8888).copy()
        pixmap = QPixmap.fromImage(image)
        config = dict(settings)
        page_positions = settings.get("page_positions", {})
        if not settings.get("chapter_resolved"):
            config["positions"] = page_positions[page_name] if page_name in page_positions else settings.get("positions")
        positions = watermark_positions(page_size, rgba.size, config)
        safe_min_y = 0.0
        safe_max_y = float(max(0, page_size[1] - rgba.height))
        if settings.get("keep_inside", True):
            safe_min_y, safe_max_y = watermark_vertical_bounds(page_size, rgba.size, normalized_watermark(settings))
        # A repeated preview remains interactive even on very long webtoons.
        for x, y in positions[:600]:
            item = WatermarkPixmapItem(
                pixmap, str(settings.get("blend_mode", "normal")), self._page_scene_rect(),
                bool(settings.get("keep_inside", True)),
                safe_min_y, safe_max_y,
                self._emit_watermark_positions, self._delete_watermark_item,
            )
            item.setPos(x, y)
            self.scene.addItem(item)
            item.set_interactive(self._brush_mode is None and not self._comparison_enabled)
            self._watermark_items.append(item)

    def _emit_watermark_positions(self) -> None:
        self.watermark_positions_changed.emit([
            [int(round(item.pos().x())), int(round(item.pos().y()))]
            for item in self._watermark_items
        ])

    def _delete_watermark_item(self, item: WatermarkPixmapItem) -> None:
        if item not in self._watermark_items:
            return
        self._watermark_items.remove(item)
        self.scene.removeItem(item)
        self._emit_watermark_positions()

    @property
    def brush_mode(self) -> str | None:
        return self._brush_mode

    @property
    def brush_size(self) -> int:
        return self._brush_size

    def original_image(self) -> QImage:
        return self._pixmap_item.pixmap().toImage().copy()

    def set_regions(self, regions: list[dict], *, manga_mode: bool | None = None) -> None:
        if manga_mode is not None:
            self._manga_mode = manga_mode
        used_ids: set[str] = set()
        for index, region in enumerate(regions):
            region_id = str(region.get("id", "")).strip()
            if not region_id or region_id in used_ids:
                region_id = f"region-{uuid.uuid4().hex}"
            region["id"] = region_id
            used_ids.add(region_id)
            region.setdefault("confidence", 1.0)
        self._renumber_regions(regions)
        incoming_ids = [str(region.get("id", "")) for region in regions]
        existing_ids = [str(item.region.get("id", "")) for item in self._regions]
        if self._inline_editor is not None and incoming_ids != existing_ids:
            # A deleted/reordered box can no longer own the current editor.
            # Commit before rebuilding the graphics tree while its index is
            # still valid.
            self.finish_inline_text_edit(commit=True)
        if incoming_ids == existing_ids and len(regions) == len(self._regions):
            # OCR/translation/style refreshes commonly keep the same boxes.
            # Reuse their QGraphicsItems instead of destroying and recreating
            # the complete page layer tree.
            self.scene.blockSignals(True)
            try:
                for item, region in zip(self._regions, regions):
                    selected = item.isSelected()
                    item.region = region
                    item.locked = bool(region.get("locked", False))
                    item.setPos(0, 0)
                    item.setRect(
                        float(region.get("x", 0)), float(region.get("y", 0)),
                        max(1.0, float(region.get("width", 1))),
                        max(1.0, float(region.get("height", 1))),
                    )
                    item.setVisible(bool(region.get("visible", True)))
                    self._set_region_interaction(
                        item, self._brush_mode is None and not self._comparison_enabled,
                    )
                    item.setSelected(selected and item.isVisible())
                    item.update()
            finally:
                self.scene.blockSignals(False)
            return
        # Rebuilding the scene briefly destroys the old selection. Suppress
        # that transient signal: consumers still hold the old layer list at
        # this point and could otherwise select an index that no longer exists.
        self.clear_sfx_nodes()
        self.scene.blockSignals(True)
        try:
            for item in self._regions:
                self.scene.removeItem(item)
            self._regions.clear()
            for index, region in enumerate(regions):
                item = TextRegionItem(region, self._emit_regions, self._delete_region_item,
                                      self._preview_region_geometry, self._finalize_region_move,
                                      self._request_region_kind, self._request_region_hyphenation,
                              self._finalize_region_scale)
                self._set_region_interaction(item, self._brush_mode is None and not self._comparison_enabled)
                self.scene.addItem(item)
                self._regions.append(item)
        finally:
            self.scene.blockSignals(False)

    @staticmethod
    def _set_region_interaction(item: TextRegionItem, enabled: bool) -> None:
        """Comparison owns the pointer; boxes underneath must remain inert."""
        item.setAcceptedMouseButtons(Qt.AllButtons if enabled else Qt.NoButton)
        item.setFlag(QGraphicsItem.ItemIsSelectable, enabled)
        item.setFlag(QGraphicsItem.ItemIsMovable, enabled and not item.locked)

    def set_region_state(
        self,
        index: int,
        *,
        visible: bool | None = None,
        locked: bool | None = None,
        opacity: int | None = None,
    ) -> None:
        if not 0 <= index < len(self._regions):
            return
        self.finish_text_layers()
        region_item = self._regions[index]
        if visible is not None:
            region_item.region["visible"] = bool(visible)
            region_item.setVisible(bool(visible))
            if index < len(self._text_items):
                self._text_items[index].setVisible(bool(visible))
                if bool(visible) and index < len(self._text_values) and self._text_values[index].strip():
                    item = self._text_items[index]
                    empty_placeholder = isinstance(item, QGraphicsTextItem) and not item.toPlainText()
                    if empty_placeholder:
                        self._deferred_text_indices.add(index)
                        self._schedule_visible_text_render()
        if locked is not None:
            region_item.region["locked"] = bool(locked)
            region_item.locked = bool(locked)
            region_item.setFlag(
                QGraphicsRectItem.ItemIsMovable,
                not bool(locked) and not self._comparison_enabled and self._brush_mode is None,
            )
            region_item.update()
        if opacity is not None:
            value = max(0, min(100, int(opacity)))
            region_item.region["opacity"] = value
            if index < len(self._text_items):
                self._text_items[index].setOpacity(value / 100.0)

    def select_region(self, index: int) -> None:
        self.select_regions([index], index)

    def select_regions(
        self, indices: list[int], current: int | None = None, *, reveal: bool = False,
    ) -> None:
        """Select layers without moving the user's canvas viewport.

        ``reveal`` is reserved for explicit navigation commands. Normal layer
        synchronization and box creation must never jump to another balloon.
        """
        selected = set(indices)
        self.scene.blockSignals(True)
        try:
            for position, item in enumerate(self._regions):
                item.setSelected(position in selected and item.isVisible())
        finally:
            self.scene.blockSignals(False)
        target = current if current is not None else (indices[-1] if indices else -1)
        if reveal and 0 <= target < len(self._regions):
            box = self._regions[target]
            rect = box.mapRectToScene(box.rect())
            seen = self.mapToScene(self.viewport().rect()).boundingRect()
            margin = min(seen.width(), seen.height()) * .08
            if seen.adjusted(margin, margin, -margin, -margin).contains(rect):
                return
            if rect.width() <= seen.width() and rect.height() <= seen.height():
                self.centerOn(rect.center())  # in the middle, not at the edge under the bars
            else:
                self.ensureVisible(rect, 24, 24)

    def clear_cleaning(self) -> None:
        self._clean_render_generation += 1
        self._clean_render_timer.stop()
        self._pending_clean_patches.clear()
        self._clean_source_patches.clear()
        for item in [*self._clean_items, *self._staging_clean_items]:
            self.scene.removeItem(item)
        self._clean_items.clear()
        self._staging_clean_items.clear()
        self._replace_clean_pending = False
        self._clean_render_started = 0.0

    def clear_mask_preview(self) -> None:
        for item in self._mask_preview_items:
            self.scene.removeItem(item)
        self._mask_preview_items.clear()

    def show_mask_preview(self, entries: list[dict]) -> None:
        """Render editable masks as a translucent overlay above the page."""
        self.clear_mask_preview()
        for entry in entries:
            mask = np.ascontiguousarray(entry.get("mask"), dtype=np.uint8)
            if mask.ndim != 2 or not np.any(mask):
                continue
            height, width = mask.shape
            rgba = np.zeros((height, width, 4), dtype=np.uint8)
            rgba[:, :, :3] = (255, 64, 104)
            rgba[:, :, 3] = np.clip(mask.astype(np.float32) * 0.58, 0, 150).astype(np.uint8)
            image = QImage(rgba.data, width, height, rgba.strides[0], QImage.Format_RGBA8888).copy()
            item = QGraphicsPixmapItem(QPixmap.fromImage(image))
            item.setPos(int(entry.get("x", 0)), int(entry.get("y", 0)))
            item.setZValue(7)
            item.setAcceptedMouseButtons(Qt.NoButton)
            self.scene.addItem(item)
            self._mask_preview_items.append(item)

    def apply_cleaning(self, patches: list[dict], replace: bool = False) -> None:
        """Show patches incrementally so large chapters never block the UI."""
        if replace:
            self._clean_render_timer.stop()
            self._clean_render_started = 0.0
            self._pending_clean_patches.clear()
            for item in self._staging_clean_items:
                self.scene.removeItem(item)
            self._staging_clean_items.clear()
            self._replace_clean_pending = True
            self._clean_source_patches = list(patches)
        else:
            self._clean_source_patches.extend(patches)
        visible_patches = [
            patch for patch in patches
            if bool(self._retouch_layer_states.get(patch_layer(patch), {}).get("visible", True))
        ]
        self._pending_clean_patches.extend(visible_patches)
        if self._pending_clean_patches and not self._clean_render_timer.isActive():
            self._clean_render_started = perf_counter()
            self._clean_render_timer.start(0)
        elif replace:
            self._finish_clean_replacement()

    def _effective_patch_mask(self, patch: dict, pixels: np.ndarray) -> np.ndarray | None:
        mask = patch.get("mask")
        if mask is not None:
            return np.ascontiguousarray(mask, dtype=np.uint8)
        # Legacy/manual patches could lose their stroke alpha. Recover it by
        # comparing against the immutable original image so their rectangular
        # crop can never cover unrelated artwork.
        base = self._pixmap_item.pixmap().toImage()
        x, y = int(patch.get("x", 0)), int(patch.get("y", 0))
        height, width = pixels.shape[:2]
        if base.isNull() or x < 0 or y < 0 or x + width > base.width() or y + height > base.height():
            return None
        original = self._qimage_rgb_array(base.copy(QRect(x, y, width, height)))
        if original.shape != pixels.shape:
            return None
        return np.where(np.any(original != pixels, axis=2), 255, 0).astype(np.uint8)

    def _render_clean_batch(self) -> None:
        batch = self._pending_clean_patches[:2]
        del self._pending_clean_patches[:len(batch)]
        for patch in batch:
            pixels = np.ascontiguousarray(patch["pixels"], dtype=np.uint8)
            height, width = pixels.shape[:2]
            mask = self._effective_patch_mask(patch, pixels)
            if mask is not None:
                if not np.any(mask):
                    continue
                rgba = np.dstack((pixels, mask)).astype(np.uint8)
                image = QImage(rgba.data, width, height, rgba.strides[0], QImage.Format_RGBA8888).copy()
            else:
                image = QImage(pixels.data, width, height, pixels.strides[0], QImage.Format_RGB888).copy()
            item = QGraphicsPixmapItem(QPixmap.fromImage(image))
            logical_layer = patch_layer(patch)
            layer_state = self._retouch_layer_states.get(logical_layer, {})
            item.setData(20, logical_layer)
            item.setParentItem(self._clean_clip_item)
            item.setPos(patch["x"], patch["y"])
            item.setZValue(0)
            item.setAcceptedMouseButtons(Qt.NoButton)
            item.setOpacity(max(0.0, min(1.0, int(layer_state.get("opacity", 100)) / 100.0)))
            item.setVisible(
                not self._replace_clean_pending and bool(layer_state.get("visible", True))
            )
            (self._staging_clean_items if self._replace_clean_pending else self._clean_items).append(item)
        if self._pending_clean_patches:
            self._clean_render_timer.start(0)
        elif self._replace_clean_pending:
            self._finish_clean_replacement()
        elif self._clean_render_started:
            self.performance_measured.emit(
                "Carga de capas visibles", max(0.0, perf_counter() - self._clean_render_started),
            )
            self._clean_render_started = 0.0

    def _finish_clean_replacement(self) -> None:
        for item in self._clean_items:
            self.scene.removeItem(item)
        self._clean_items = self._staging_clean_items
        self._staging_clean_items = []
        for item in self._clean_items:
            state = self._retouch_layer_states.get(str(item.data(20) or "automatic"), {})
            item.setVisible(bool(state.get("visible", True)))
            item.setOpacity(max(0.0, min(1.0, int(state.get("opacity", 100)) / 100.0)))
        self._replace_clean_pending = False
        if self._clean_render_started:
            self.performance_measured.emit(
                "Carga de capas visibles", max(0.0, perf_counter() - self._clean_render_started),
            )
            self._clean_render_started = 0.0

    def set_image_layer_state(
        self,
        layer: str,
        *,
        visible: bool | None = None,
        opacity: int | None = None,
    ) -> None:
        value = None if opacity is None else max(0.0, min(1.0, int(opacity) / 100.0))
        if layer == "original":
            if visible is not None:
                self._pixmap_item.setVisible(bool(visible))
            if value is not None:
                self._pixmap_item.setOpacity(value)
            return
        if layer == "clean":
            if visible is not None:
                self._clean_layer_visible = bool(visible)
                self._comparison_divider.setVisible(self._comparison_enabled and self._clean_layer_visible)
            if value is not None:
                self._clean_layer_opacity = value
            if visible is not None and not self._peeking:
                self._clean_clip_item.setVisible(bool(visible))
            if value is not None:
                self._clean_clip_item.setOpacity(value)

    def set_retouch_layer_state(
        self, layer: str, *, visible: bool | None = None, opacity: int | None = None,
    ) -> None:
        if layer not in self._retouch_layer_states:
            return
        state = self._retouch_layer_states[layer]
        if visible is not None:
            state["visible"] = bool(visible)
            if not bool(visible):
                self._pending_clean_patches = [
                    patch for patch in self._pending_clean_patches if patch_layer(patch) != layer
                ]
                for item in [*self._clean_items, *self._staging_clean_items]:
                    if str(item.data(20) or "automatic") == layer:
                        if item in self._clean_items:
                            self._clean_items.remove(item)
                        if item in self._staging_clean_items:
                            self._staging_clean_items.remove(item)
                        self.scene.removeItem(item)
            elif not any(str(item.data(20) or "automatic") == layer for item in self._clean_items):
                pending = [patch for patch in self._clean_source_patches if patch_layer(patch) == layer]
                if pending:
                    self._pending_clean_patches.extend(pending)
                    if not self._clean_render_timer.isActive():
                        self._clean_render_started = perf_counter()
                        self._clean_render_timer.start(0)
        if opacity is not None:
            state["opacity"] = max(0, min(100, int(opacity)))
        for item in [*self._clean_items, *self._staging_clean_items]:
            if str(item.data(20) or "automatic") != layer:
                continue
            item.setVisible(bool(state.get("visible", True)))
            item.setOpacity(max(0.0, min(1.0, int(state.get("opacity", 100)) / 100.0)))

    def set_comparison_mode(self, enabled: bool) -> None:
        self._comparison_enabled = bool(enabled)
        if self._comparison_enabled:
            self.scene.clearSelection()
        for item in self._regions:
            self._set_region_interaction(item, self._brush_mode is None and not self._comparison_enabled)
        for item in self._watermark_items:
            item.set_interactive(self._brush_mode is None and not self._comparison_enabled)
        for item in self._sfx_node_items:
            item.set_interactive(self._brush_mode is None and not self._comparison_enabled)
        self._comparison_divider.setVisible(self._comparison_enabled and self._clean_layer_visible)
        self._update_comparison_geometry()

    def _comparison_divider_moved(self, x: float) -> None:
        bounds = self._image_scene_rect()
        if bounds.width() > 0:
            self._comparison_ratio = max(0.0, min(1.0, x / bounds.width()))
        if self._comparison_enabled:
            self._clean_clip_item.setRect(x, 0, max(0.0, bounds.width() - x), bounds.height())

    def _update_comparison_geometry(self) -> None:
        bounds = self._image_scene_rect()
        width, height = bounds.width(), bounds.height()
        self._comparison_divider.set_bounds(width, height)
        x = width * self._comparison_ratio
        self._comparison_divider.setPos(x, 0)
        if self._comparison_enabled:
            self._clean_clip_item.setRect(x, 0, max(0.0, width - x), height)
        else:
            self._clean_clip_item.setRect(0, 0, width, height)

    def set_retouch_mode(self, enabled: bool, brush_size: int | None = None) -> None:
        self.set_brush_mode("paint" if enabled else None, brush_size)

    def set_mask_brush_mode(self, enabled: bool, brush_size: int | None = None) -> None:
        self.set_brush_mode("mask" if enabled else None, brush_size)

    def set_brush_mode(self, mode: str | None, brush_size: int | None = None) -> None:
        if mode not in {None, "paint", "clone", "heal", "restore", "mask", "mask_erase"}:
            raise ValueError(f"Modo de pincel desconocido: {mode}")
        if mode != self._brush_mode:
            # Cambiar de herramienta (incluso entre dos modos no-None) debe
            # descartar cualquier trazo a medio dibujar. Dejarlo vivo es lo que
            # generaba la "tira" larga: el próximo _begin_retouch() heredaba
            # puntos y un QGraphicsPathItem de la herramienta anterior.
            if self._stroke_preview is not None:
                self.scene.removeItem(self._stroke_preview)
            self._stroke_preview = None
            self._stroke_points = []
            self._stroke_view_points = []
            self._stroke_last_view_position = None
            self._stroke_last_scroll = None
        self._brush_mode = mode
        interaction_enabled = mode is None and not self._comparison_enabled
        for item in self._regions:
            self._set_region_interaction(item, interaction_enabled)
        for item in self._watermark_items:
            item.set_interactive(interaction_enabled)
        for item in self._sfx_node_items:
            item.set_interactive(interaction_enabled)
        if brush_size is not None:
            self._brush_size = StrokeEngine.clamp_size(brush_size)
        self._picker_once = False
        self._size_adjust_last_x = None
        self._size_adjust_remainder = 0.0
        if mode is None:
            self._brush_cursor.setVisible(False)
        self.setMouseTracking(mode is not None)
        self.viewport().setMouseTracking(mode is not None)
        self.viewport().setCursor(Qt.BlankCursor if mode is not None else Qt.ArrowCursor)
        self._stroke_mode = None
        self._paint_brush_cursor(mode)
        self._update_brush_cursor_geometry()

    @staticmethod
    def _swapped_mask_mode(mode: str | None, modifiers) -> str | None:
        """Add or remove mask; Alt does the opposite of the chosen tool."""
        if modifiers & Qt.AltModifier:
            return {"mask": "mask_erase", "mask_erase": "mask"}.get(mode, mode)
        return mode

    def _paint_brush_cursor(self, mode: str | None) -> None:
        self._brush_cursor.setBrush(
            QColor(255, 184, 77, 58) if mode == "mask_erase"
            else QColor(255, 89, 116, 52) if mode == "mask"
            else QColor(67, 211, 146, 52) if mode == "restore"
            else QColor(138, 180, 248, 48) if mode == "clone"
            else QColor(186, 104, 200, 48) if mode == "heal"
            else QColor(0, 207, 232, 36)
        )

    def set_brush_size(self, size: int) -> None:
        self._brush_size = StrokeEngine.clamp_size(size)
        self._update_brush_cursor_geometry()

    def adjust_brush_size(self, amount: int) -> None:
        size = StrokeEngine.clamp_size(self._brush_size + int(amount))
        if size != self._brush_size:
            self._brush_size = size
            self._update_brush_cursor_geometry()
            self.brush_size_changed.emit(size)

    def request_color_pick(self) -> None:
        self._brush_mode = "paint"
        self._picker_once = True
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self._brush_cursor.setVisible(False)
        self.viewport().setCursor(Qt.CrossCursor)

    def set_brush_color(self, color: QColor) -> None:
        if color.isValid():
            self._brush_color = QColor(color)

    def _image_scene_rect(self) -> QRectF:
        return self._pixmap_item.mapRectToScene(self._pixmap_item.boundingRect())

    def page_scene_rect(self) -> QRectF:
        return self._page_scene_rect()

    def _page_scene_rect(self) -> QRectF:
        """Original page bounds, also while a reduced loading preview is shown."""
        if self._strip_enabled and 0 <= self._strip_active < len(self._strip_pages):
            _key, width, height = self._strip_pages[self._strip_active]
            return QRectF(0, 0, width, height)
        return QRectF(self.scene.sceneRect())

    def _update_brush_cursor_geometry(self, scene_position: QPointF | None = None) -> None:
        diameter = float(self._brush_size)
        self._brush_cursor.setRect(-diameter / 2.0, -diameter / 2.0, diameter, diameter)
        if scene_position is not None:
            self._brush_cursor.setPos(scene_position)
            self._brush_cursor.setVisible(
                self._brush_mode is not None
                and not self._picker_once
                and not self._image_preview_only
                and self._image_scene_rect().contains(scene_position)
            )

    @staticmethod
    def _pixel_from_item(item: QGraphicsPixmapItem, scene_position: QPointF) -> QColor | None:
        local = item.mapFromScene(scene_position)
        x, y = int(local.x()), int(local.y())
        image = item.pixmap().toImage()
        if 0 <= x < image.width() and 0 <= y < image.height():
            return image.pixelColor(x, y)
        return None

    def _visible_color_at(self, scene_position: QPointF) -> QColor | None:
        for item in reversed(self._clean_items):
            color = self._pixel_from_item(item, scene_position)
            if color is not None:
                return color
        return self._pixel_from_item(self._pixmap_item, scene_position)

    def _composed_image(self, rectangle: QRect) -> QImage:
        base = self._pixmap_item.pixmap().toImage().convertToFormat(QImage.Format_RGB888)
        result = base.copy(rectangle)
        painter = QPainter(result)
        for item in self._clean_items:
            item_rect = QRect(int(item.x()), int(item.y()), item.pixmap().width(), item.pixmap().height())
            intersection = rectangle.intersected(item_rect)
            if intersection.isEmpty():
                continue
            source = QRect(
                intersection.x() - item_rect.x(), intersection.y() - item_rect.y(),
                intersection.width(), intersection.height(),
            )
            target = QRect(
                intersection.x() - rectangle.x(), intersection.y() - rectangle.y(),
                intersection.width(), intersection.height(),
            )
            painter.drawPixmap(target, item.pixmap(), source)
        painter.end()
        return result

    @staticmethod
    def _qimage_rgb_array(image: QImage) -> np.ndarray:
        rgb = image.convertToFormat(QImage.Format_RGB888)
        raw = np.frombuffer(rgb.bits(), dtype=np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
        # Always own the returned memory. When bytesPerLine has no padding,
        # ascontiguousarray may return a view backed by the temporary QImage;
        # after this function returns OpenCV would then read released Qt data.
        return raw[:, :rgb.width() * 3].reshape(rgb.height(), rgb.width(), 3).copy()

    def _begin_retouch(self, scene_position: QPointF, view_position: QPointF | None = None) -> None:
        # Raster data must stay in image-local coordinates. Scene coordinates
        # only happen to match while the pixmap is at (0, 0); mixing both can
        # turn a normal stroke into a connector to the page edge after a
        # viewport or layout change.
        local_position = self._pixmap_item.mapFromScene(scene_position)
        bounds = self._pixmap_item.boundingRect()
        local_position.setX(min(max(local_position.x(), bounds.left()), bounds.right()))
        local_position.setY(min(max(local_position.y(), bounds.top()), bounds.bottom()))
        self._stroke_points = [local_position]
        self._stroke_view_points = [QPointF(view_position)] if view_position is not None else []
        self._stroke_last_view_position = QPointF(view_position) if view_position is not None else None
        self._stroke_last_scroll = (
            self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        )
        if self._brush_mode == "clone":
            self._clone_stroke_start = QPointF(local_position)
            if self._clone_source_point is None:
                self._clone_source_point = QPointF(max(0, local_position.x() - 40), local_position.y())
        self._stroke_mode = self._swapped_mask_mode(self._brush_mode, QApplication.keyboardModifiers())
        preview = QGraphicsPixmapItem()
        preview.setParentItem(self._pixmap_item)
        preview.setZValue(10)
        preview.setAcceptedMouseButtons(Qt.NoButton)
        self._stroke_preview = preview
        self._update_raster_stroke_preview()

    def _stroke_preview_color(self) -> QColor:
        return (
            QColor(255, 184, 77, 190) if self._stroke_mode == "mask_erase"
            else QColor(255, 77, 109, 150) if self._stroke_mode == "mask"
            else QColor(67, 211, 146, 190) if self._brush_mode == "restore"
            else QColor(138, 180, 248, 175) if self._brush_mode == "clone"
            else QColor(186, 104, 200, 175) if self._brush_mode == "heal"
            else QColor(self._brush_color)
        )

    STROKE_REACH = 4000

    def _stroke_reach(self) -> tuple[int, int]:
        """Rows above and below the page that the stroke in progress may enter.

        In the strip a colour or restoring stroke goes on into the next
        page; the mask, clone and heal brushes need that page's pixels and
        stop at the join.
        """
        if (not self._strip_enabled or self._stroke_mode in {"mask", "mask_erase"}
                or self._brush_mode in {"clone", "heal"}):
            return 0, 0
        reach = []
        for index in (self._strip_active - 1, self._strip_active + 1):
            rect = self._strip_rects.get(index)
            reach.append(min(self.STROKE_REACH, int(rect.height())) if rect is not None else 0)
        return reach[0], reach[1]

    def _rasterize_stroke(self, padding: int):
        """The stroke and the rows it may use above the page (its ``y`` counts from there)."""
        pixmap = self._pixmap_item.pixmap()
        above, below = self._stroke_reach()
        stroke = StrokeEngine.rasterize(
            [(point.x(), point.y() + above) if point is not None else None for point in self._stroke_points],
            self._brush_size, pixmap.width(), above + pixmap.height() + below, padding=padding,
            trusted_continuous=True,
        )
        return stroke, above

    def _update_raster_stroke_preview(self) -> None:
        """Display the exact compact dab mask; never build a vector connector."""
        if self._stroke_preview is None or not self._stroke_points:
            return
        stroke, above = self._rasterize_stroke(2)
        if stroke is None:
            self._stroke_preview.setPixmap(QPixmap())
            return
        color = self._stroke_preview_color()
        rgba = np.empty((stroke.height, stroke.width, 4), dtype=np.uint8)
        rgba[:, :, 0] = color.red()
        rgba[:, :, 1] = color.green()
        rgba[:, :, 2] = color.blue()
        rgba[:, :, 3] = (
            stroke.mask.astype(np.uint16) * int(color.alpha()) // 255
        ).astype(np.uint8)
        image = QImage(
            rgba.data, stroke.width, stroke.height, int(rgba.strides[0]), QImage.Format_RGBA8888,
        ).copy()
        self._stroke_preview.setPixmap(QPixmap.fromImage(image, Qt.NoFormatConversion))
        self._stroke_preview.setPos(stroke.x, stroke.y - above)

    def _finish_retouch(self) -> None:
        if not self._stroke_points:
            return
        try:
            pixmap = self._pixmap_item.pixmap()
            local_points = [point for point in self._stroke_points if point is not None]
            coordinate_jump = False
            if local_points and self._stroke_view_points:
                local_x = [point.x() for point in local_points]
                local_y = [point.y() for point in local_points]
                view_x = [point.x() for point in self._stroke_view_points]
                view_y = [point.y() for point in self._stroke_view_points]
                local_extent = max(max(local_x) - min(local_x), max(local_y) - min(local_y), 1.0)
                view_extent = max(max(view_x) - min(view_x), max(view_y) - min(view_y), 1.0)
                scale = max(abs(float(self.transform().m11())), 0.01)
                expected_extent = view_extent / scale + float(self._brush_size * 2 + 12)
                coordinate_jump = local_extent > expected_extent * 1.65 + 24.0
            stroke, above = (None, 0) if coordinate_jump else self._rasterize_stroke(
                8 if self._brush_mode in {"mask", "mask_erase"} else 2)
            if stroke is not None and self._stroke_view_points:
                xs = [point.x() for point in self._stroke_view_points]
                ys = [point.y() for point in self._stroke_view_points]
                view_extent = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
                scale = max(abs(float(self.transform().m11())), 0.01)
                expected_extent = view_extent / scale + float(self._brush_size * 2 + 12)
                if max(stroke.width, stroke.height) > expected_extent * 1.65 + 24.0:
                    # The raster moved much farther than the physical cursor.
                    # Discard it instead of persisting a page-edge connector.
                    stroke = None
            beyond = []
            if stroke is not None and above + pixmap.height() < stroke.y + stroke.height or (
                    stroke is not None and stroke.y < above):
                # The stroke went on into a neighbour: each page takes its rows.
                whole, page_height = stroke, pixmap.height()
                first, last = max(0, above - whole.y), min(whole.height, above + page_height - whole.y)
                if first > 0 and whole.mask[:first].any():
                    beyond.append((-1, whole.y, whole.mask[:first]))
                if last < whole.height and whole.mask[max(last, 0):].any():
                    beyond.append((1, whole.y + max(last, 0) - above - page_height, whole.mask[max(last, 0):]))
                stroke = None
                if last > first and whole.mask[first:last].any():
                    stroke = type(whole)(whole.x, whole.y + first - above, np.ascontiguousarray(whole.mask[first:last]))
                for delta, row, mask in beyond:
                    # One stroke, one undo: this page's part records the step.
                    part = {"x": whole.x, "y": int(row), "mask": np.ascontiguousarray(mask),
                            "alone": stroke is None}
                    if delta < 0:
                        part["from_bottom"] = above - whole.y   # rows of this part above the join
                    if self._brush_mode == "restore":
                        part["kind"] = "restore"
                    else:
                        part["color"] = (self._brush_color.red(), self._brush_color.green(), self._brush_color.blue())
                    self.neighbour_retouch_committed.emit(delta, part)
            elif stroke is not None and above:
                stroke = type(stroke)(stroke.x, stroke.y - above, stroke.mask)
            if stroke is not None:
                if self._stroke_mode == "mask":
                    # A mask stroke is a non-destructive draft. Show the exact
                    # mask first so false positives can be erased.
                    self.mask_stroke_committed.emit({
                        "x": stroke.x, "y": stroke.y,
                        "mask": np.ascontiguousarray(stroke.mask),
                    })
                elif self._stroke_mode == "mask_erase":
                    self.mask_preview_erase_committed.emit({
                        "x": stroke.x, "y": stroke.y,
                        "mask": np.ascontiguousarray(stroke.mask),
                    })
                elif self._brush_mode == "restore":
                    # A restoration patch is simply the immutable original
                    # pixels plus the exact antialiased brush alpha. Appending
                    # it after cleanup/manual patches restores only the area
                    # touched by the user and remains fully undoable.
                    original = self._pixmap_item.pixmap().toImage().copy(
                        QRect(stroke.x, stroke.y, stroke.width, stroke.height)
                    )
                    pixels = self._qimage_rgb_array(original)
                    self.retouch_committed.emit({
                        "x": stroke.x, "y": stroke.y, "pixels": pixels,
                        "mask": np.ascontiguousarray(stroke.mask),
                        "kind": "restore",
                    })
                elif self._brush_mode == "clone":
                    # Calculate offset from clone source to stroke start
                    src_pt = self._clone_source_point or QPointF(max(0, stroke.x - 40), stroke.y)
                    start_pt = self._clone_stroke_start or QPointF(stroke.x, stroke.y)
                    offset_x = int(src_pt.x() - start_pt.x())
                    offset_y = int(src_pt.y() - start_pt.y())
                    composed = self._composed_image(QRect(0, 0, pixmap.width(), pixmap.height()))
                    src_x = max(0, min(pixmap.width() - stroke.width, stroke.x + offset_x))
                    src_y = max(0, min(pixmap.height() - stroke.height, stroke.y + offset_y))
                    source_crop = composed.copy(QRect(src_x, src_y, stroke.width, stroke.height))
                    pixels = self._qimage_rgb_array(source_crop)
                    self.retouch_committed.emit({
                        "x": stroke.x, "y": stroke.y, "pixels": pixels,
                        "mask": np.ascontiguousarray(stroke.mask),
                        "kind": "clone",
                    })
                elif self._brush_mode == "heal":
                    pad = 12
                    x0 = max(0, stroke.x - pad)
                    y0 = max(0, stroke.y - pad)
                    x1 = min(pixmap.width(), stroke.x + stroke.width + pad)
                    y1 = min(pixmap.height(), stroke.y + stroke.height + pad)
                    composed = self._composed_image(QRect(x0, y0, x1 - x0, y1 - y0))
                    crop_arr = self._qimage_rgb_array(composed)
                    inpaint_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
                    mask_y0 = stroke.y - y0
                    mask_x0 = stroke.x - x0
                    inpaint_mask[mask_y0:mask_y0 + stroke.height, mask_x0:mask_x0 + stroke.width] = (stroke.mask > 20).astype(np.uint8) * 255
                    import cv2
                    healed = cv2.inpaint(crop_arr, inpaint_mask, 3, cv2.INPAINT_TELEA)
                    healed_patch = healed[mask_y0:mask_y0 + stroke.height, mask_x0:mask_x0 + stroke.width]
                    self.retouch_committed.emit({
                        "x": stroke.x, "y": stroke.y, "pixels": healed_patch,
                        "mask": np.ascontiguousarray(stroke.mask),
                        "kind": "heal",
                    })
                else:
                    # Store the chosen colour plus the antialiased stroke alpha.
                    # Pre-blending the colour here and applying the same alpha
                    # again in the scene caused pale/doubled brush edges.
                    pixels = np.empty((stroke.height, stroke.width, 3), dtype=np.uint8)
                    pixels[:, :] = (
                        self._brush_color.red(), self._brush_color.green(), self._brush_color.blue(),
                    )
                    self.retouch_committed.emit({
                        "x": stroke.x, "y": stroke.y, "pixels": pixels,
                        "mask": np.ascontiguousarray(stroke.mask),
                    })
        finally:
            # A slot failure must never leave a live path attached to later
            # hover events; that produced the persistent white strip.
            if self._stroke_preview is not None:
                self.scene.removeItem(self._stroke_preview)
            self._stroke_preview = None
            self._stroke_points = []
            self._stroke_view_points = []
            self._stroke_last_view_position = None
            self._stroke_last_scroll = None

    def delete_selected_regions(self) -> None:
        indices = [
            index for index, item in enumerate(self._regions)
            if item.isSelected() and not item.locked
        ]
        if not indices:
            return
        self.scene.blockSignals(True)
        try:
            for index in reversed(indices):
                item = self._regions.pop(index)
                self.scene.removeItem(item)
        finally:
            self.scene.blockSignals(False)
        self._emit_regions()

    def delete_last_region(self) -> None:
        for item in reversed(self._regions):
            if not item.locked:
                self._delete_region_item(item)
                break

    def delete_all_regions(self) -> None:
        if not self._regions:
            return
        retained = []
        for item in self._regions:
            if item.locked:
                retained.append(item)
            else:
                self.scene.removeItem(item)
        self._regions = retained
        self._emit_regions()

    def _new_region(self, rectangle: QRectF) -> TextRegionItem:
        region = {
            "id": f"manual-{uuid.uuid4().hex}",
            "x": int(rectangle.x()), "y": int(rectangle.y()),
            "width": int(rectangle.width()), "height": int(rectangle.height()),
            "confidence": 1.0, "label": "manual", "number": len(self._regions) + 1,
        }
        item = TextRegionItem(region, self._emit_regions, self._delete_region_item,
                              self._preview_region_geometry, self._finalize_region_move,
                              self._request_region_kind, self._request_region_hyphenation,
                              self._finalize_region_scale)
        self.scene.addItem(item)
        self._regions.append(item)
        return item

    def _delete_region_item(self, item: TextRegionItem) -> None:
        if item in self._regions and not item.locked:
            self.scene.blockSignals(True)
            try:
                self._regions.remove(item)
                self.scene.removeItem(item)
            finally:
                self.scene.blockSignals(False)
            self._emit_regions()

    def _emit_regions(self, change_kind: str = "structural") -> None:
        self._last_region_change_kind = str(change_kind or "structural")
        regions = [item.region for item in self._regions]
        self._renumber_regions(regions)
        for item in self._regions:
            item.update()
        self.regions_changed.emit([dict(item.region) for item in self._regions])

    def _request_region_kind(self, item: TextRegionItem, kind: str) -> None:
        if item in self._regions:
            self.region_kind_requested.emit(str(item.region.get("id", "")), kind)

    def _request_region_hyphenation(self, item: TextRegionItem, enabled: bool) -> None:
        if item in self._regions:
            self.region_hyphenation_requested.emit(str(item.region.get("id", "")), enabled)

    def set_manga_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._manga_mode:
            return
        self._manga_mode = enabled
        self._renumber_regions([item.region for item in self._regions])
        for item in self._regions:
            item.update()

    def _renumber_regions(self, regions: list[dict]) -> None:
        if not regions:
            return
        from core.typography_manager import TypographyManager
        ordered = TypographyManager.ordered(regions, self._manga_mode)
        numbers = {str(region.get("id", "")): number for number, region in enumerate(ordered, start=1)}
        for fallback, region in enumerate(regions, start=1):
            region["number"] = numbers.get(str(region.get("id", "")), fallback)

    def _region_at(self, scene_position) -> TextRegionItem | None:
        for item in reversed(self._regions):
            if item.isVisible() and item.contains(item.mapFromScene(scene_position)):
                return item
        return None

    def _preview_region_geometry(
        self,
        region_item: TextRegionItem,
        change_kind: str = "geometry",
        delta_x: int = 0,
        delta_y: int = 0,
    ) -> None:
        """Keep the text attached to its box without recomposing it while moving."""
        try:
            index = self._regions.index(region_item)
        except ValueError:
            return
        region = region_item.region
        if not 0 <= index < len(self._text_items):
            return
        old_item = self._text_items[index]
        if change_kind == "move":
            if delta_x or delta_y:
                old_item.moveBy(float(delta_x), float(delta_y))
            return
        if change_kind == "scale" and region_item._initial_text_scene_origin is not None:
            initial_rect = region_item._initial_scene_rect
            factor = float(region["width"]) / max(1.0, initial_rect.width())
            desired_origin = QPointF(
                float(region["x"]) + (region_item._initial_text_scene_origin.x() - initial_rect.left()) * factor,
                float(region["y"]) + (region_item._initial_text_scene_origin.y() - initial_rect.top()) * factor,
            )
            old_item.setScale(region_item._initial_text_scale * factor)
            current_origin = old_item.mapToScene(QPointF(0, 0))
            old_item.moveBy(desired_origin.x() - current_origin.x(), desired_origin.y() - current_origin.y())
            old_item.setData(0, (int(region["width"]), int(region["height"])))
            old_item.setData(6, True)
            return
        if change_kind == "resize":
            style = region.setdefault("style", {})
            adaptive_balloon = bool(style.get("balloon_fit", False) and style.get("auto_fit", False))
            if not adaptive_balloon and isinstance(old_item, QGraphicsTextItem) and not region.get("font_size"):
                visible_size = int(old_item.font().pointSize())
                if visible_size > 0:
                    style["font_size"] = visible_size
            if not adaptive_balloon:
                style["auto_fit"] = False
        if change_kind == "resize" or old_item.data(0) != (int(region["width"]), int(region["height"])):
            if change_kind == "resize":
                region["typeset_box_manual"] = True
            # The same composition that stays on release, effects included:
            # whatever is seen while dragging is the result. A long text takes
            # longer to compose than the mouse to move again: while the corner
            # is held the box follows every step and the text the latest one.
            now = perf_counter()
            dragging = bool(region_item._resize_edges and any(region_item._resize_edges))
            if dragging and now < self._resize_fit_due:
                self._resize_fit_pending = region_item
                self._resize_fit_timer.start(max(1, int((self._resize_fit_due - now) * 1000)))
                return
            self._resize_fit_pending = None
            self._resize_fit_timer.stop()
            text = self._text_values[index] if index < len(self._text_values) else region.get("applied_text", "")
            self.scene.removeItem(old_item)
            self._text_items[index] = self._make_text_item(str(text), region)
            region_item.overflowing = bool(region.get("text_overflow"))
            # Only a slow composition is spaced out, the more the slower it is:
            # the box never waits for it. A quick one follows every step.
            spent = perf_counter() - now
            self._resize_fit_due = perf_counter() + min(.25, spent * 1.5 - .06) if spent > .04 else 0.0
            return
        self._position_text_item(old_item, region)

    def _fit_pending_resize(self) -> None:
        item, self._resize_fit_pending = self._resize_fit_pending, None
        if item is not None and item in self._regions:
            self._resize_fit_due = 0.0
            self._preview_region_geometry(item, "resize")

    def redraw_region_text(self, region_item: TextRegionItem) -> None:
        if region_item not in self._regions:
            return
        index = self._regions.index(region_item)
        if index >= len(self._text_items) or index >= len(self._text_values):
            return
        old_item = self._text_items[index]
        self.scene.removeItem(old_item)
        self._text_items[index] = self._make_text_item(str(self._text_values[index]), region_item.region)
        self._text_items[index].setVisible(old_item.isVisible())
        region_item.overflowing = bool(region_item.region.get("text_overflow"))

    def _cased_text(self, index: int, style: dict) -> str:
        text = str(self._text_values[index])
        if style.get("text_case") == "upper":
            return text.upper()
        return text.lower() if style.get("text_case") == "lower" else text

    def balloon_layout_of(self, region_item: TextRegionItem) -> dict | None:
        """The lines a box shows now, to scale them with it."""
        index = self._regions.index(region_item) if region_item in self._regions else -1
        if not 0 <= index < len(self._text_values):
            return None
        style = TypographyManager.normalized(region_item.region.get("style", {}))
        return valid_balloon_snapshot(region_item.region, self._cased_text(index, style), style)

    def _finalize_region_scale(self, region_item: TextRegionItem) -> None:
        """Ctrl + corner enlarges the text as it is: same lines, bigger letters."""
        layout = region_item._initial_layout
        if layout is None or region_item not in self._regions:
            return
        region = region_item.region
        style = region["style"] = TypographyManager.normalized(region.get("style", {}))
        before = region_item._initial_scene_rect
        # The size is a whole number: the lines follow it, not the exact box.
        factor = float(style["font_size"]) / max(1.0, float(layout["font_size"]))
        stretch = (float(region["width"]) / max(1.0, before.width()), float(region["height"]) / max(1.0, before.height()))
        rect = layout.get("layout_rect", (before.x(), before.y(), before.width(), before.height()))
        width = float(rect[2]) * factor
        center = float(region["x"]) + (float(rect[0]) + float(rect[2]) / 2 - before.x()) * stretch[0]
        region["balloon_layout_snapshot"] = {
            **layout,
            "font_size": int(style["font_size"]),
            "line_height": float(layout["line_height"]) * factor,
            "center_y": float(layout["center_y"]) * stretch[1],
            "intervals": [(float(left) * factor, float(right) * factor) for left, right in layout["intervals"]],
            "layout_rect": [
                center - width / 2, float(region["y"]) + (float(rect[1]) - before.y()) * stretch[1],
                width, float(rect[3]) * factor,
            ],
            "signature": balloon_layout_signature(region, self._cased_text(
                self._regions.index(region_item), style), style),
        }

    def _finalize_region_move(self, region_item: TextRegionItem, old_x: int, old_y: int) -> None:
        try:
            index = self._regions.index(region_item)
        except ValueError:
            return
        region = region_item.region
        style = TypographyManager.normalized(region.get("style", {}))
        if not style.get("balloon_fit") or index >= len(self._text_values):
            return
        translate_balloon_snapshot(region, self._cased_text(index, style), style, old_x, old_y)

    def add_text(self, lines: list[str], regions: list[dict]) -> None:
        self._text_render_generation += 1
        self._text_batch_active = False
        previous = list(self._text_items)
        updated: list[QGraphicsTextItem] = []
        self._text_values = []
        for index, region in enumerate(regions):
            text = str(lines[index] if index < len(lines) else region.get("applied_text", ""))
            self._text_values.append(text)
            if index < len(self._regions):
                self._regions[index].region.update(region)
            signature = self._text_item_signature(text, region)
            reusable = previous[index] if index < len(previous) else None
            if (
                reusable is not None and reusable.data(3) == signature
                and reusable.data(0) == (int(region["width"]), int(region["height"]))
                and not bool(reusable.data(6))
            ):
                self._position_text_item(reusable, region)
                reusable.setVisible(bool(region.get("visible", True)))
                reusable.setOpacity(max(0.0, min(1.0, int(region.get("opacity", 100)) / 100.0)))
                updated.append(reusable)
            else:
                if reusable is not None:
                    self.scene.removeItem(reusable)
                updated.append(self._make_text_item(text, region))
        for item in previous[len(regions):]:
            self.scene.removeItem(item)
        self._text_items = updated
        self._deferred_text_indices.clear()
        self.text_layout_status_changed.emit([
            bool(region.get("text_overflow", False)) for region in regions
        ])

    def _text_render_rect(self, margin_factor: float | None = None) -> QRectF:
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        factor = self._text_viewport_margin if margin_factor is None else max(0.0, margin_factor)
        return visible.adjusted(
            -visible.width() * factor, -visible.height() * factor,
            visible.width() * factor, visible.height() * factor,
        )

    @staticmethod
    def _region_rect(region: dict) -> QRectF:
        return QRectF(
            float(region.get("x", 0)), float(region.get("y", 0)),
            max(1.0, float(region.get("width", 1))),
            max(1.0, float(region.get("height", 1))),
        )

    def _schedule_visible_text_render(self, _value=None) -> None:
        if self._deferred_text_indices:
            self._visible_text_timer.start()

    def _evict_offscreen_text(self, force: bool = False) -> None:
        """Release expensive glyph/effect trees outside the working viewport."""
        if self._retain_offscreen_text and not force:
            return
        keep_rect = self._text_render_rect(0.6 if force else max(0.25, self._text_viewport_margin))
        for index, item in enumerate(list(self._text_items)):
            if not 0 <= index < len(self._regions) or index >= len(self._text_values):
                continue
            if index == self._inline_editor_index or not self._text_values[index].strip():
                continue
            region = self._regions[index].region
            if self._region_rect(region).intersects(keep_rect):
                continue
            if isinstance(item, QGraphicsTextItem) and not item.toPlainText():
                continue
            self.scene.removeItem(item)
            self._text_items[index] = self._make_text_item("", region)
            if bool(region.get("visible", True)):
                self._deferred_text_indices.add(index)

    def _render_visible_deferred_text(self) -> None:
        if self._text_batch_active or not self._deferred_text_indices:
            if self._text_batch_active:
                self._visible_text_timer.start(20)
            return
        self._evict_offscreen_text()
        render_rect = self._text_render_rect()
        candidates = [
            index for index in sorted(self._deferred_text_indices)
            if 0 <= index < len(self._regions)
            and bool(self._regions[index].region.get("visible", True))
            and self._region_rect(self._regions[index].region).intersects(render_rect)
        ]
        if not candidates:
            return
        generation = self._text_render_generation
        self._text_batch_active = True

        def render_next() -> None:
            if generation != self._text_render_generation:
                self._text_batch_active = False
                return
            # Laying out one text costs from one to twenty milliseconds: stop
            # by the clock, so scrolling keeps its frames.
            deadline = perf_counter() + self.TEXT_FRAME_SECONDS
            for _ in range(self._text_batch_size):
                if not candidates or perf_counter() >= deadline:
                    break
                index = candidates.pop(0)
                if not 0 <= index < len(self._text_items) or index >= len(self._regions):
                    continue
                self.scene.removeItem(self._text_items[index])
                self._text_items[index] = self._make_text_item(
                    self._text_values[index], self._regions[index].region,
                )
                self._deferred_text_indices.discard(index)
            self.viewport().update()
            if candidates:
                QTimer.singleShot(1, render_next)
            else:
                self._text_batch_active = False
                self.text_layout_status_changed.emit([
                    bool(entry.region.get("text_overflow", False)) for entry in self._regions
                ])

        render_next()

    TEXT_FRAME_SECONDS = 0.012

    def add_text_batched(self, lines: list[str], regions: list[dict]) -> None:
        """Render a heavy page progressively while keeping Qt responsive."""
        self._text_render_generation += 1
        generation = self._text_render_generation
        previous = list(self._text_items)
        updated: list[QGraphicsItem] = []
        pending: list[int] = []
        deferred: set[int] = set()
        self._text_values = []
        render_rect = self._text_render_rect()
        for index, region in enumerate(regions):
            text = str(lines[index] if index < len(lines) else region.get("applied_text", ""))
            self._text_values.append(text)
            if index < len(self._regions):
                self._regions[index].region.update(region)
            signature = self._text_item_signature(text, region)
            reusable = previous[index] if index < len(previous) else None
            if (
                reusable is not None and reusable.data(3) == signature
                and reusable.data(0) == (int(region["width"]), int(region["height"]))
                and not bool(reusable.data(6))
            ):
                self._position_text_item(reusable, region)
                reusable.setVisible(bool(region.get("visible", True)))
                reusable.setOpacity(max(0.0, min(1.0, int(region.get("opacity", 100)) / 100.0)))
                updated.append(reusable)
            else:
                if reusable is not None:
                    self.scene.removeItem(reusable)
                updated.append(self._make_text_item("", region))
                if text.strip() and bool(region.get("visible", True)) and self._region_rect(region).intersects(render_rect):
                    pending.append(index)
                elif text.strip() and bool(region.get("visible", True)):
                    deferred.add(index)
        for item in previous[len(regions):]:
            self.scene.removeItem(item)
        self._text_items = updated
        self._deferred_text_indices = deferred
        self._text_batch_active = bool(pending)
        # Prioritize the current viewport on long webtoons. Otherwise a box
        # near the end of the page can remain an empty placeholder until every
        # off-screen box above it has been composed.
        visible_scene = render_rect
        centre = visible_scene.center()
        pending.sort(key=lambda index: (
            0 if QRectF(
                float(regions[index].get("x", 0)), float(regions[index].get("y", 0)),
                float(regions[index].get("width", 1)), float(regions[index].get("height", 1)),
            ).intersects(visible_scene) else 1,
            abs(float(regions[index].get("y", 0)) - centre.y()),
        ))
        first_batch = True
        heavy_layout = any(
            bool(dict(regions[index].get("style", {})).get("sfx_enabled", False))
            or bool(dict(regions[index].get("style", {})).get("glow_enabled", False))
            or bool(dict(regions[index].get("style", {})).get("shadow_enabled", False))
            for index in pending
        )

        def render_next() -> None:
            nonlocal first_batch
            try:
                self.viewport()
            except RuntimeError:
                # A queued batch may outlive a canvas closed by a test, page
                # replacement or application shutdown.
                return
            if generation != self._text_render_generation:
                return
            # Compose one visible layer immediately, then use short batches.
            # Balloon segmentation and effects for six boxes in one event used
            # to freeze the window on long pages.
            batch_limit = 1 if first_batch else (2 if heavy_layout else self._text_batch_size)
            deadline = perf_counter() + self.TEXT_FRAME_SECONDS
            for _ in range(batch_limit):
                if not pending or perf_counter() >= deadline:
                    break
                index = pending.pop(0)
                if not 0 <= index < len(self._text_items) or index >= len(regions):
                    continue
                self.scene.removeItem(self._text_items[index])
                self._text_items[index] = self._make_text_item(self._text_values[index], regions[index])
            if pending:
                self.viewport().update()
                first_batch = False
                # Yield to mouse/scroll/paint events between expensive text
                # layers instead of monopolizing the GUI thread.
                QTimer.singleShot(1, render_next)
                return
            self._text_batch_active = False
            self.text_layout_status_changed.emit([
                bool(region.get("text_overflow", False)) for region in regions
            ])
            first_batch = False
            self.viewport().update()
            self._schedule_visible_text_render()

        if pending:
            render_next()
        else:
            self.text_layout_status_changed.emit([
                bool(region.get("text_overflow", False)) for region in regions
            ])

    def update_text_layers(
        self, indices: list[int], lines: list[str], regions: list[dict], first: int = -1,
    ) -> None:
        """Rebuild only changed layers instead of walking the complete chapter.

        With several boxes, ``first`` (the active one) is composed now and the
        rest one after another, keeping their previous text meanwhile: thirteen
        boxes in one turn held the window for more than half a second.
        """
        queued = self._queued_text_layers if self.text_layers_waiting else {}
        self._queued_text_layers = {}
        if len(self._text_items) != len(regions) or len(self._text_values) != len(regions):
            self.add_text(lines, regions)
            return
        if self._text_batch_active:
            # Invalidate a queued progressive batch, but do not fall back to a
            # full-page rebuild just because the user edited one visible box.
            self._text_render_generation += 1
            self._text_batch_active = False
        for index in sorted(set(indices)):
            if not 0 <= index < len(regions):
                continue
            queued.pop(index, None)
            region = regions[index]
            text = str(lines[index] if index < len(lines) else region.get("applied_text", ""))
            self._text_values[index] = text
            if index < len(self._regions):
                self._regions[index].region.update(region)
            item = self._text_items[index]
            signature = self._text_item_signature(text, region)
            if (
                item.data(3) == signature
                and item.data(0) == (int(region["width"]), int(region["height"]))
                and not bool(item.data(6))
            ):
                self._position_text_item(item, region)
                item.setVisible(bool(region.get("visible", True)))
                item.setOpacity(max(0.0, min(1.0, int(region.get("opacity", 100)) / 100.0)))
                continue
            queued[index] = region
        centre = self._text_render_rect(0).center().y() if len(queued) > 1 else 0
        order = sorted(queued, key=lambda index: (
            index != first, abs(self._region_rect(queued[index]).center().y() - centre), index))
        self._queued_text_layers = {index: queued[index] for index in order}
        self._queued_text_regions = regions
        self._queued_text_generation = self._text_render_generation
        self._compose_queued_text_layers()

    @property
    def text_layers_waiting(self) -> bool:
        # A page or a complete rebuild asked for later replaces what was queued.
        return bool(self._queued_text_layers) and self._queued_text_generation == self._text_render_generation

    def _compose_queued_text_layers(self, everything: bool = False) -> None:
        if self._queued_text_generation != self._text_render_generation:
            self._queued_text_layers = {}
            return
        deadline = perf_counter() + self.TEXT_FRAME_SECONDS
        while self._queued_text_layers:
            index = next(iter(self._queued_text_layers))
            region = self._queued_text_layers.pop(index)
            if index < len(self._text_items) and index < len(self._text_values):
                self.scene.removeItem(self._text_items[index])
                self._text_items[index] = self._make_text_item(self._text_values[index], region)
                self._deferred_text_indices.discard(index)
            if not everything and self._queued_text_layers and perf_counter() >= deadline:
                self._queued_text_timer.start()
                return
        self._queued_text_timer.stop()
        self.text_layout_status_changed.emit([
            bool(region.get("text_overflow", False)) for region in self._queued_text_regions
        ])
        self._queued_text_regions = []

    def finish_text_layers(self) -> None:
        """Compose now what is queued, before its result is read or changed."""
        if self.text_layers_waiting:
            self._compose_queued_text_layers(everything=True)

    def preview_text_value(self, index: int, text: str, region: dict) -> None:
        """Update the existing item while typing, without replacement or auto-resizing."""
        self.finish_text_layers()
        if not 0 <= index < len(self._text_items):
            return
        # ``MainWindow`` and the canvas deliberately keep separate region
        # dictionaries.  Live typing used to update only the visible glyphs;
        # the next box move emitted the canvas' stale dictionary and replaced
        # the new text with the old/empty value.  Keep the canvas copy current
        # before any move or resize can publish it again.
        if index < len(self._regions):
            self._regions[index].region.update(region)
        item = self._text_items[index]
        if not isinstance(item, QGraphicsTextItem) or bool(region.get("style", {}).get("sfx_enabled", False)):
            values = list(self._text_values)
            if index < len(values):
                values[index] = str(text)
            self.update_text_layers([index], values, [entry.region for entry in self._regions])
            return
        style = dict(region.get("style", {}))
        display = str(text)
        if style.get("text_case") == "upper":
            display = display.upper()
        elif style.get("text_case") == "lower":
            display = display.lower()
        if style.get("vertical_text"):
            display = "\n".join(display.replace("\n", ""))
        item.setPlainText(display)
        margin = int(style.get("text_margin", style.get("margin", 8)))
        item.setTextWidth(max(1, int(region["width"]) - margin * 2))
        self._position_text_item(item, region)
        for child in getattr(item, "_effect_children", []):
            child.setVisible(False)
        if index < len(self._text_values):
            self._text_values[index] = str(text)
        item.setData(0, (int(region["width"]), int(region["height"])))
        self.viewport().update()

    def begin_inline_text_edit(self, index: int, scene_position: QPointF | None = None) -> bool:
        """Edit a layer's final text without leaving the canvas."""
        self.finish_text_layers()
        if not 0 <= index < len(self._regions) or not 0 <= index < len(self._text_items):
            return False
        if self._inline_editor is not None:
            if self._inline_editor_index == index:
                self._inline_editor.setFocus(Qt.MouseFocusReason)
                return True
            self.finish_inline_text_edit(commit=True)
        region = self._regions[index].region
        if not bool(region.get("visible", True)) or bool(region.get("locked", False)):
            return False

        style = TypographyManager.normalized(region.get("style", {}))
        text = str(
            self._text_values[index]
            if index < len(self._text_values)
            else region.get("applied_text") or region.get("translation") or region.get("text", "")
        )
        width = max(12.0, float(region.get("width", 1)))
        height = max(12.0, float(region.get("height", 1)))
        margin = max(2, min(int(style.get("text_margin", 8)), int(min(width, height) // 4)))

        container = QGraphicsRectItem(0, 0, width, height)
        # The container only clips the editor and handles hit testing. Editing
        # happens directly over the page, without a tinted panel or a second
        # outline competing with the text caret.
        container.setPen(Qt.NoPen)
        container.setBrush(Qt.NoBrush)
        container.setPos(float(region.get("x", 0)), float(region.get("y", 0)))
        container.setAcceptedMouseButtons(Qt.NoButton)
        container.setZValue(24)

        source_item = self._text_items[index]
        if isinstance(source_item, QGraphicsTextItem) and text.strip() and not source_item.toPlainText():
            # A progressive page load may still hold an empty placeholder.
            # Materialize the final layout before opening its visual twin.
            self.scene.removeItem(source_item)
            source_item = self._make_text_item(text, region)
            self._text_items[index] = source_item
            self._deferred_text_indices.discard(index)
        editor = InlineTextEditorItem("", container)
        if isinstance(source_item, QGraphicsTextItem):
            # Copy the composed document itself: its hard/soft line layout,
            # per-line height and balloon margins must match the visible text.
            editor.setDocument(source_item.document().clone(editor))
            editor.setFont(source_item.font())
            editor.setDefaultTextColor(source_item.defaultTextColor())
            editor.setTextWidth(source_item.textWidth())
            editor.setTransform(source_item.transform())
            editor.setTransformOriginPoint(source_item.transformOriginPoint())
            editor.setRotation(source_item.rotation())
            editor.setOpacity(source_item.opacity())
            editor.setPos(container.mapFromScene(source_item.scenePos()))
        else:
            font = QFont(str(style.get("font_family", "Segoe UI")), int(style.get("font_size", 36)))
            font.setWeight(QFont.Weight(int(style.get("font_weight", 400))))
            font.setItalic(bool(style.get("italic", False)))
            font.setUnderline(bool(style.get("underline", False)))
            font.setStrikeOut(bool(style.get("strikeout", False)))
            editor.setPlainText(text)
            editor.setFont(font)
            editor.setDefaultTextColor(QColor(str(style.get("text_color", "#111111"))))
            editor.document().setDocumentMargin(0)
            option = editor.document().defaultTextOption()
            option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            option.setAlignment({
                "left": Qt.AlignLeft, "right": Qt.AlignRight,
            }.get(str(style.get("alignment", "center")), Qt.AlignCenter))
            editor.document().setDefaultTextOption(option)
            editor.setTextWidth(max(1.0, width - margin * 2))
            editor.setPos(float(margin), float(margin))
        editor.setToolTip("Editando en el lienzo · Tab pasa a la siguiente caja · Ctrl+Enter guarda · Esc cancela")
        editor.commit_requested.connect(lambda: self.finish_inline_text_edit(commit=True))
        editor.cancel_requested.connect(lambda: self.finish_inline_text_edit(commit=False))
        editor.step_requested.connect(self.focusNextPrevChild)
        editor.undo_requested.connect(lambda: self._restore_inline_history(-1))
        editor.redo_requested.connect(lambda: self._restore_inline_history(1))
        editor.document().contentsChanged.connect(self._schedule_inline_reflow)

        translator = getattr(QApplication.instance(), "_kuro_ui_translator", None)
        language = getattr(translator, "language", "es")
        overflow_hint = QGraphicsSimpleTextItem(
            translate_text("⚠ El texto no cabe en el globo", language), container,
        )
        overflow_hint.setBrush(QBrush(QColor("#FFBD54")))
        overflow_hint.setPos(0, height + 4)
        overflow_hint.setZValue(2)
        overflow_hint.setVisible(False)

        self._inline_editor = editor
        self._inline_editor_container = container
        self._inline_editor_index = index
        self._inline_original_display_text = editor.toPlainText()
        self._inline_written = text
        self._inline_shown = editor.toPlainText()
        self._inline_overflow_hint = overflow_hint
        source_item.setVisible(False)
        self.scene.addItem(container)
        editor.setFocus(Qt.MouseFocusReason)
        cursor = editor.textCursor()
        if scene_position is None:
            cursor.movePosition(QTextCursor.End)
        else:
            local = editor.mapFromScene(scene_position)
            hit = editor.document().documentLayout().hitTest(local, Qt.FuzzyHit)
            cursor.setPosition(max(0, hit if hit >= 0 else len(text)))
        editor.setTextCursor(cursor)
        self._inline_history = [(editor.toPlainText(), cursor.position(), text)]
        self._inline_history_index = 0
        self.viewport().update()
        return True

    @Slot()
    def _schedule_inline_reflow(self) -> None:
        if not self._inline_reflowing and self._inline_editor is not None:
            self._inline_reflow_timer.start()

    def _reflow_inline_text(self, record_history: bool = True) -> None:
        """Recompose the active editor without committing its draft to the page."""
        editor = self._inline_editor
        index = self._inline_editor_index
        container = self._inline_editor_container
        if editor is None or container is None or not 0 <= index < len(self._regions):
            return
        value = editor.toPlainText()
        pieces = edited_pieces(self._inline_written, self._inline_shown, value)
        written = "".join(pieces)
        before_cursor = len("".join(pieces[:editor.textCursor().position()]))
        self._inline_written, self._inline_shown = written, value
        if record_history and self._inline_history and value != self._inline_history[self._inline_history_index][0]:
            del self._inline_history[self._inline_history_index + 1:]
            self._inline_history.append((value, editor.textCursor().position(), written))
            self._inline_history_index += 1
        if not value.strip():
            if self._inline_overflow_hint is not None:
                self._inline_overflow_hint.setVisible(False)
            statuses = [bool(entry.region.get("text_overflow", False)) for entry in self._regions]
            statuses[index] = False
            self.text_layout_status_changed.emit(statuses)
            self.viewport().update()
            return
        preview_region = dict(self._regions[index].region)
        preview_region["style"] = dict(preview_region.get("style", {}))
        preview_region["applied_text"] = written
        self._inline_reflowing = True
        try:
            preview = self._make_text_item(written, preview_region)
            try:
                overflow = bool(preview_region.get("text_overflow", False))
                if isinstance(preview, QGraphicsTextItem):
                    cursor_position = editor.textCursor().position()
                    editor.document().contentsChanged.disconnect(self._schedule_inline_reflow)
                    editor.setDocument(preview.document().clone(editor))
                    editor.document().contentsChanged.connect(self._schedule_inline_reflow)
                    editor.setFont(preview.font())
                    editor.setDefaultTextColor(preview.defaultTextColor())
                    editor.setTextWidth(preview.textWidth())
                    editor.setTransform(preview.transform())
                    editor.setTransformOriginPoint(preview.transformOriginPoint())
                    editor.setRotation(preview.rotation())
                    editor.setPos(container.mapFromScene(preview.scenePos()))
                    # The caret stays after the same letter, wherever its line went.
                    self._inline_shown = editor.toPlainText()
                    drawn = written_pieces(written, self._inline_shown)
                    if drawn is not None:
                        cursor_position = reached = 0
                        while cursor_position < len(drawn) and reached < before_cursor:
                            reached += len(drawn[cursor_position])
                            cursor_position += 1
                    cursor = editor.textCursor()
                    cursor.setPosition(min(cursor_position, len(self._inline_shown)))
                    editor.setTextCursor(cursor)
                if self._inline_overflow_hint is not None:
                    self._inline_overflow_hint.setVisible(overflow)
                statuses = [
                    bool(entry.region.get("text_overflow", False)) for entry in self._regions
                ]
                statuses[index] = overflow
                self.text_layout_status_changed.emit(statuses)
            finally:
                if preview.scene() is self.scene:
                    self.scene.removeItem(preview)
        finally:
            self._inline_reflowing = False
        if self._inline_history and self._inline_history_index >= 0:
            self._inline_history[self._inline_history_index] = (
                editor.toPlainText(), editor.textCursor().position(), written,
            )
        self.viewport().update()

    def _restore_inline_history(self, direction: int) -> None:
        if self._inline_editor is None:
            return
        self._inline_reflow_timer.stop()
        self._reflow_inline_text()
        target = self._inline_history_index + int(direction)
        if not 0 <= target < len(self._inline_history):
            return
        self._inline_history_index = target
        value, position, written = self._inline_history[target]
        self._inline_written, self._inline_shown = written, value
        self._inline_reflowing = True
        try:
            self._inline_editor.setPlainText(value)
            cursor = self._inline_editor.textCursor()
            cursor.setPosition(min(position, len(value)))
            self._inline_editor.setTextCursor(cursor)
        finally:
            self._inline_reflowing = False
        self._reflow_inline_text(record_history=False)

    def finish_inline_text_edit(self, commit: bool = True) -> None:
        """Close the canvas editor, optionally applying its text once."""
        editor = self._inline_editor
        container = self._inline_editor_container
        index = self._inline_editor_index
        if editor is None:
            return
        self._inline_reflow_timer.stop()
        shown = editor.toPlainText()
        value = "".join(edited_pieces(self._inline_written, self._inline_shown, shown))
        original_display = self._inline_original_display_text
        # Clear state first: removing the focused item emits focusOut and can
        # otherwise schedule a second commit.
        self._inline_editor = None
        self._inline_editor_container = None
        self._inline_editor_index = -1
        self._inline_original_display_text = ""
        self._inline_overflow_hint = None
        self._inline_history = []
        self._inline_history_index = -1
        editor.document().contentsChanged.disconnect(self._schedule_inline_reflow)
        editor.clearFocus()
        if container is not None and container.scene() is self.scene:
            self.scene.removeItem(container)
        if 0 <= index < len(self._text_items):
            visible = index < len(self._regions) and bool(self._regions[index].region.get("visible", True))
            self._text_items[index].setVisible(visible)
        if commit and shown != original_display and 0 <= index < len(self._regions):
            region = self._regions[index].region
            region["translation"] = value
            region["applied_text"] = value
            region["typeset_completed"] = bool(value.strip() and region.get("style"))
            values = list(self._text_values)
            if index < len(values):
                values[index] = value
            self.update_text_layers([index], values, [entry.region for entry in self._regions])
            self.inline_text_committed.emit(index, value)
        else:
            self.text_layout_status_changed.emit([
                bool(entry.region.get("text_overflow", False)) for entry in self._regions
            ])
        self.viewport().update()

    def _text_item_signature(self, text: str, region: dict) -> str:
        style = dict(region.get("style", {}))
        style_signature = repr(sorted((str(key), repr(value)) for key, value in style.items()))
        geometry = (
            (round(float(region.get("x", 0)), 3), round(float(region.get("y", 0)), 3))
            if style.get("balloon_fit", False) else None
        )
        return (
            f"{self._pixmap_item.pixmap().cacheKey()}|{region.get('id', '')}|{text}|"
            f"{style_signature}|{geometry}|{bool(region.get('typeset_box_manual', False))}"
        )

    def _make_text_item(self, text: str, region: dict) -> QGraphicsItem:
        style = TypographyManager.normalized(region.get("style", {}))
        region["style"] = style
        display_text = str(text)
        if style.get("text_case") == "upper":
            display_text = display_text.upper()
        elif style.get("text_case") == "lower":
            display_text = display_text.lower()
        if style.get("vertical_text"):
            display_text = "\n".join(display_text.replace("\n", ""))
        if not display_text.strip():
            item = EffectsTextItem("")
            item.setData(0, (int(region["width"]), int(region["height"])))
            item.setData(3, self._text_item_signature(text, region))
            item.setData(4, 1.0)
            item.setAcceptedMouseButtons(Qt.NoButton)
            item.setVisible(bool(region.get("visible", True)))
            item.setZValue(2)
            self.scene.addItem(item)
            return item
        if style.get("sfx_enabled", False):
            return self._make_sfx_item(display_text, text, region, style)
        item = EffectsTextItem(display_text)
        item.setDefaultTextColor(QColor(style.get("text_color", "#111111")))
        primary_family = str(style.get("font_family", "Segoe UI"))
        font = QFont(primary_family, int(style.get("font_size", max(8, min(30, region["height"] // 2)))))
        font.setStretch(max(50, min(200, int(style.get("scale_x", 100)))))
        font.setWeight(QFont.Weight(int(style.get("font_weight", 400))))
        font.setItalic(bool(style.get("italic", False)))
        font.setUnderline(bool(style.get("underline", False)))
        font.setStrikeOut(bool(style.get("strikeout", False)))
        item.setFont(font)
        margin = int(style.get("text_margin", style.get("margin", 8)))
        item.setTextWidth(max(1, region["width"] - margin * 2))
        option = item.document().defaultTextOption()
        option.setAlignment({"left": Qt.AlignLeft, "right": Qt.AlignRight}.get(style.get("alignment"), Qt.AlignCenter))
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        item.document().setDefaultTextOption(option)
        item.document().setDefaultStyleSheet(f"p {{ line-height: {max(50, 100 + int(style.get('line_spacing', 0)))}%; }}")
        available_height = max(1, region["height"] - margin * 2)
        layout = None
        balloon_overflow = False
        if not style.get("vertical_text", False):
            if style.get("balloon_fit", False):
                layout = self._fit_text_to_balloon(item, display_text, region, font, style)
                balloon_overflow = bool(layout is not None and layout.get("overflow") and layout.get("in_balloon"))
            if layout is None or layout["overflow"]:
                region.pop("balloon_layout_snapshot", None)
                item.setData(2, None)
                item.setData(8, None)
                layout = self._fit_text_to_rectangle(item, display_text, region, font, style)
                if balloon_overflow:
                    region["text_overflow"] = True
        layout_scale_y = float(layout.get("scale_y", 1.0)) if layout else 1.0
        effective_scale_y = (
            max(0.5, min(2.0, int(style.get("scale_y", 100)) / 100.0)) * layout_scale_y
        )
        item.setTransform(QTransform.fromScale(1.0, effective_scale_y))
        item.setData(4, effective_scale_y)
        if layout is None:
            region["text_overflow"] = bool(
                item.boundingRect().height() * effective_scale_y > available_height + 1
                or item.boundingRect().width() > max(1, region["width"] - margin * 2) + 1
            )
        region.pop("fallback_font_used", None)
        self._apply_text_effects(item, style)
        item.setData(0, (int(region["width"]), int(region["height"])))
        item.setData(3, self._text_item_signature(text, region))
        self._position_text_item(item, region)
        self._capture_text_render_snapshot(item, region, display_text, style)
        item.setTransformOriginPoint(item.boundingRect().center())
        item.setRotation(float(style.get("rotation", 0)))
        item.setAcceptedMouseButtons(Qt.NoButton)
        item.setVisible(bool(region.get("visible", True)))
        item.setOpacity(max(0.0, min(1.0, int(region.get("opacity", 100)) / 100.0)))
        item.setZValue(2)
        self.scene.addItem(item)
        return item

    @staticmethod
    def _capture_text_render_snapshot(item: QGraphicsTextItem, region: dict, text: str, style: dict) -> None:
        """Persist the actual document baselines, not another rasterizer's guess."""
        lines, positions = [], []
        block = item.document().begin()
        while block.isValid():
            layout = block.layout()
            for index in range(layout.lineCount()):
                line = layout.lineAt(index)
                lines.append(block.text()[line.textStart():line.textStart() + line.textLength()])
                positions.append([
                    float(layout.position().x() + line.cursorToX(line.textStart())[0]),
                    float(layout.position().y() + line.y() + line.ascent()),
                ])
            block = block.next()
        metrics = QFontMetricsF(item.font())
        region["text_render_snapshot"] = {
            "signature": render_layout_signature(region, text, style),
            "lines": lines, "positions": positions,
            "document_html": item.document().toHtml(), "font": item.font().toString(),
            "font_dpi": float(metrics.fontDpi()),
            "alignment": int(item.document().defaultTextOption().alignment()),
            "wrap_mode": item.document().defaultTextOption().wrapMode().value,
            "font_pixels": max(1, int(math.floor(item.font().pointSizeF() * metrics.fontDpi() / 72.0 + .5))),
            "stretch": item.font().stretch() / 100.0,
            "scale_y": float(item.data(4) or 1.0),
            "width": float(item.boundingRect().width()), "height": float(item.boundingRect().height()),
            "origin": [float(item.pos().x() - region["x"]), float(item.pos().y() - region["y"])],
        }

    @staticmethod
    def _fit_text_to_rectangle(
        item: QGraphicsTextItem, text: str, region: dict, font: QFont, style: dict,
    ) -> dict:
        """Apply the renderer-independent layout snapshot to a Qt text item."""
        margin = max(0, int(style.get("text_margin", style.get("margin", 8))))
        width = max(1.0, float(region["width"]) - margin * 2)
        height = max(1.0, float(region["height"]) - margin * 2)
        manual_scale_y = max(0.5, min(2.0, int(style.get("scale_y", 100)) / 100.0))
        requested = max(6, int(font.pointSize()))
        item.document().setDocumentMargin(0)
        item.setTextWidth(width)
        spacing = int(style.get("line_spacing", 0))
        metrics_cache: dict[int, QFontMetricsF] = {}

        def metrics(size: int) -> QFontMetricsF:
            key = max(6, int(size))
            if key not in metrics_cache:
                measured_font = QFont(font)
                measured_font.setPointSize(key)
                metrics_cache[key] = QFontMetricsF(measured_font)
            return metrics_cache[key]

        signature = layout_signature(text, region["width"], region["height"], style)
        layout = fit_rectangular_text(
            text, width, height / manual_scale_y, requested, 6,
            bool(style.get("auto_fit", False) or style.get("fit_once", False)),
            lambda size: max(1.0, metrics(size).height() + spacing),
            lambda size, value: metrics(size).horizontalAdvance(value)
            * max(0.5, min(2.0, int(style.get("scale_x", 100)) / 100.0)),
            language=str(style.get("language", "auto")),
            hyphenate=bool(style.get("hyphenation", True)),
            orphan_control=bool(style.get("orphan_control", True)),
            hanging_punctuation=bool(style.get("hanging_punctuation", True)),
            signature=signature,
        )
        selected = int(layout["font_size"])
        font.setPointSize(selected)
        item.setFont(font)
        item.setPlainText(str(layout["text"]))
        block = item.document().begin()
        while block.isValid():
            cursor = QTextCursor(block)
            block_format = cursor.blockFormat()
            block_format.setLineHeight(
                float(layout["line_height"]), QTextBlockFormat.LineHeightTypes.FixedHeight.value,
            )
            cursor.setBlockFormat(block_format)
            block = block.next()
        if style.get("fit_once", False):
            style["font_size"] = selected
            style["auto_fit"] = False
            style.pop("fit_once", None)
            region["style"] = style
            layout["signature"] = layout_signature(text, region["width"], region["height"], style)
        region["layout_snapshot"] = dict(layout)
        region["text_overflow"] = bool(layout["overflow"])
        return layout

    def _make_sfx_item(self, display_text: str, source_text: str, region: dict, style: dict) -> QGraphicsPathItem:
        """Build editable vector glyph paths along the configured SFX trajectory."""
        primary = str(style.get("font_family", "Segoe UI"))
        font = QFont(primary, max(6, int(style.get("font_size", 64))))
        font.setWeight(QFont.Weight(int(style.get("font_weight", 900))))
        font.setItalic(bool(style.get("italic", False)))
        font.setStretch(max(50, min(200, int(style.get("scale_x", 100)))))
        metrics = QFontMetricsF(font)
        margin = max(0, int(style.get("text_margin", 8)))
        available_width = max(1.0, float(region["width"]) - margin * 2)
        available_height = max(1.0, float(region["height"]) - margin * 2)
        text_lines = (
            automatic_sfx_lines(
                display_text, available_width, available_height,
                metrics.horizontalAdvance, metrics.height() * 1.08,
                str(style.get("language", "auto")),
            )
            if style.get("sfx_auto_layout", True)
            else display_text.split("\n")
        )
        region["sfx_layout_lines"] = list(text_lines)
        region["sfx_layout_source"] = str(display_text)
        glyph_key = (
            tuple(text_lines), primary, int(font.pointSize()), int(font.weight()),
            bool(font.italic()), int(font.stretch()),
        )
        cached_glyphs = self._sfx_glyph_cache.get(glyph_key)
        if cached_glyphs is None:
            line_glyphs: list[list[tuple[str, float, QPainterPath]]] = []
            for line in text_lines:
                glyphs: list[tuple[str, float, QPainterPath]] = []
                for char in line:
                    advance = max(1.0, metrics.horizontalAdvance(char or " "))
                    glyph = QPainterPath(); glyph.addText(QPointF(0, 0), font, char)
                    glyphs.append((char, advance, glyph))
                line_glyphs.append(glyphs)
            cached_glyphs = (line_glyphs, "")
            self._sfx_glyph_cache[glyph_key] = cached_glyphs
            self._trim_typesetting_caches()
        else:
            self._sfx_glyph_cache.move_to_end(glyph_key)
        line_glyphs, _legacy_fallback = cached_glyphs
        region.pop("fallback_font_used", None)
        height = max(1.0, float(region["height"]))
        wave = float(style.get("sfx_wave", 0)) / 100.0 * height * 0.22
        cycles = max(1, int(style.get("sfx_wave_cycles", 2)))
        expansion = float(style.get("sfx_expansion", 0)) / 100.0
        impact = float(style.get("sfx_impact", 0)) / 100.0
        path = QPainterPath()
        line_gap = max(1.0, metrics.height() * 1.08)
        line_count = max(1, len(line_glyphs))
        widest_line = max(
            (sum(advance for _char, advance, _glyph in glyphs) for glyphs in line_glyphs),
            default=1.0,
        )
        for line_index, glyphs in enumerate(line_glyphs):
            total = max(1.0, sum(advance for _char, advance, _glyph in glyphs))
            line_cursor = 0.0
            cursor_x = (widest_line - total) / 2.0
            line_y = (line_index - (line_count - 1) / 2.0) * line_gap
            for _char, advance, glyph in glyphs:
                t = (line_cursor + advance / 2.0) / total
                curve_x, arc_y, tangent_angle = bezier_baseline(style, t, float(region["width"]), height)
                wave_y = wave * math.sin(t * cycles * math.tau)
                char_scale = max(0.35, 1.0 + expansion * (t - 0.5))
                transform = QTransform()
                transform.translate(
                    cursor_x + (curve_x - t) * total,
                    line_y + arc_y + wave_y,
                )
                transform.rotate(tangent_angle + (t - 0.5) * impact * 34.0)
                transform.scale(char_scale, 1.0)
                path.addPath(transform.map(glyph))
                cursor_x += advance
                line_cursor += advance
        skew = math.tan(math.radians(float(style.get("sfx_skew", 0))))
        if abs(skew) > 0.001:
            path = QTransform(1.0, 0.0, skew, 1.0, 0.0, 0.0).map(path)
        source_bounds = path.boundingRect()
        if not source_bounds.isEmpty():
            fit = min(
                1.0,
                available_width / max(1.0, source_bounds.width()),
                available_height / max(1.0, source_bounds.height()),
            )
            path = QTransform.fromScale(fit, fit).map(path)
            fitted = path.boundingRect()
            alignment = str(style.get("alignment", "center")).casefold()
            vertical_alignment = str(style.get("vertical_alignment", "center")).casefold()
            if alignment == "left":
                target_x = float(margin)
            elif alignment == "right":
                target_x = float(margin) + available_width - fitted.width()
            else:
                target_x = float(margin) + (available_width - fitted.width()) / 2.0
            if vertical_alignment == "top":
                target_y = float(margin)
            elif vertical_alignment == "bottom":
                target_y = float(margin) + available_height - fitted.height()
            else:
                target_y = float(margin) + (available_height - fitted.height()) / 2.0
            path = QTransform.fromTranslate(target_x - fitted.x(), target_y - fitted.y()).map(path)

            quad_values = {
                corner: (
                    float(style.get(f"sfx_quad_{corner}_x", default_x)),
                    float(style.get(f"sfx_quad_{corner}_y", default_y)),
                )
                for corner, (default_x, default_y) in {
                    "tl": (0, 0), "tr": (100, 0), "bl": (0, 100), "br": (100, 100),
                }.items()
            }
            custom_quad = any(
                abs(quad_values[corner][axis] - default) > 0.01
                for corner, defaults in {
                    "tl": (0, 0), "tr": (100, 0), "bl": (0, 100), "br": (100, 100),
                }.items()
                for axis, default in enumerate(defaults)
            )
            source_path = QPainterPath(path)
            if custom_quad or style.get("sfx_mesh_enabled", False):
                path = self._warp_sfx_path(path, float(region["width"]), height, style)
        item = QGraphicsPathItem(path)
        bounds = path.boundingRect()
        if style.get("gradient_enabled", False):
            gradient = QLinearGradient(bounds.topLeft(), bounds.bottomRight())
            gradient.setColorAt(0.0, QColor(style.get("gradient_start", "#FFFFFF")))
            gradient.setColorAt(1.0, QColor(style.get("gradient_end", "#00CFE8")))
            item.setBrush(QBrush(gradient))
        else:
            item.setBrush(QBrush(QColor(style.get("text_color", "#111111"))))
        stroke = max(0, int(style.get("stroke_width", 0)))
        if stroke:
            pen = QPen(QColor(style.get("stroke_color", "#FFFFFF")), stroke * 2)
            pen.setJoinStyle(Qt.RoundJoin); item.setPen(pen)
        else:
            item.setPen(Qt.NoPen)
        if style.get("stroke2_enabled", False):
            outer = QGraphicsPathItem(path, item)
            outer.setBrush(Qt.NoBrush)
            pen = QPen(
                QColor(style.get("stroke2_color", "#111111")),
                (stroke + max(1, int(style.get("stroke2_width", 6)))) * 2,
            )
            pen.setJoinStyle(Qt.RoundJoin); outer.setPen(pen); outer.setZValue(-2)
        item.setData(0, (int(region["width"]), int(region["height"])))
        item.setData(3, self._text_item_signature(source_text, region))
        item.setData(5, "sfx")
        item.setData(6, tuple(
            int(style.get(f"sfx_quad_{corner}_{axis}", fallback))
            for corner, fallbacks in (("tl", (0, 0)), ("tr", (100, 0)), ("bl", (0, 100)), ("br", (100, 100)))
            for axis, fallback in zip(("x", "y"), fallbacks)
        ))
        item.setData(7, "free_quad")
        item._sfx_source_path = source_path if 'source_path' in locals() else QPainterPath(path)
        item.setTransformOriginPoint(bounds.center())
        item.setRotation(float(style.get("rotation", 0)))
        item.setAcceptedMouseButtons(Qt.NoButton)
        item.setVisible(bool(region.get("visible", True)))
        item.setOpacity(max(0.0, min(1.0, int(region.get("opacity", 100)) / 100.0)))
        item.setZValue(2); self._position_text_item(item, region); self.scene.addItem(item)
        region["text_overflow"] = bounds.width() > region["width"] + 1 or bounds.height() > region["height"] + 1
        return item

    @staticmethod
    def _warp_sfx_path(path: QPainterPath, width: float, height: float, style: dict) -> QPainterPath:
        """Warp every path vertex through the shared homography/3×3 mesh."""
        warp = build_warp(style, max(1.0, width), max(1.0, height))

        def mapped(element) -> QPointF:
            x, y = warp(float(element.x) / max(1.0, width), float(element.y) / max(1.0, height))
            return QPointF(x, y)

        result = QPainterPath()
        index = 0
        while index < path.elementCount():
            element = path.elementAt(index)
            if element.type == QPainterPath.ElementType.MoveToElement:
                result.moveTo(mapped(element)); index += 1
            elif element.type == QPainterPath.ElementType.LineToElement:
                result.lineTo(mapped(element)); index += 1
            elif element.type == QPainterPath.ElementType.CurveToElement and index + 2 < path.elementCount():
                result.cubicTo(
                    mapped(element), mapped(path.elementAt(index + 1)), mapped(path.elementAt(index + 2)),
                )
                index += 3
            else:
                index += 1
        return result

    def _fit_text_to_balloon(
        self, item: QGraphicsTextItem, text: str, region: dict, font: QFont, style: dict,
    ) -> dict | None:
        saved_layout = valid_balloon_snapshot(region, text, style)
        if saved_layout is not None:
            self._apply_saved_balloon_layout(item, region, font, style, saved_layout)
            return saved_layout
        base = self._pixmap_item.pixmap()
        if base.isNull():
            return None
        x = max(0, int(region["x"])); y = max(0, int(region["y"]))
        width = min(base.width() - x, max(1, int(region["width"])))
        height = min(base.height() - y, max(1, int(region["height"])))
        # A box that crosses the join with the next or previous page of the
        # strip is laid out whole: half of its balloon is on the other page.
        crosses = int(region["y"]) < 0 or int(region["y"]) + int(region["height"]) > base.height()
        if crosses:
            x, y = int(region["x"]), int(region["y"])
            width, height = max(1, int(region["width"])), max(1, int(region["height"]))
        if width < 12 or height < 12:
            return None
        use_balloon = bool(style.get("balloon_fit", False))
        shape_type = str(style.get("balloon_shape", "auto")).lower()
        requested_padding = int(
            style.get("balloon_padding", 10) if use_balloon
            else style.get("text_margin", style.get("margin", 8))
        )
        outline = int(style.get("stroke_width", 0)) + (
            int(style.get("stroke2_width", 0)) if style.get("stroke2_enabled", False) else 0
        )
        padding = effective_balloon_padding(width, height, requested_padding, outline)
        manual_box = bool(region.get("typeset_box_manual", False)) or crosses
        mask_key = (
            int(self._pixmap_item.pixmap().cacheKey()), x, y, width, height,
            padding, use_balloon, shape_type, manual_box,
        )
        cached_geometry = self._balloon_mask_cache.get(mask_key)
        if manual_box:
            # The box rules, so the page is not read: this runs on every move.
            layout_rect = (x, y, width, height)
            mask = _safe_rectangle(height, width, padding)
        elif cached_geometry is None:
            search_x, search_y, search_width, search_height = balloon_search_rect(
                base.width(), base.height(), (x, y, width, height),
            )
            search = self._qimage_rgb_array(base.toImage().copy(QRect(
                search_x, search_y, search_width, search_height,
            )))
            local_rect, mask = text_layout_geometry(
                search, (x - search_x, y - search_y, width, height),
                padding, manual_box,
                page_edge_sides(base.width(), base.height(),
                                (search_x, search_y, search_width, search_height)),
            )
            layout_rect = (
                search_x + local_rect[0], search_y + local_rect[1],
                local_rect[2], local_rect[3],
            )
            self._balloon_mask_cache[mask_key] = (layout_rect, mask)
            self._balloon_mask_cache_bytes += int(mask.nbytes)
            self._balloon_mask_cache.move_to_end(mask_key)
            self._trim_typesetting_caches()
        else:
            self._balloon_mask_cache.move_to_end(mask_key)
            layout_rect, mask = cached_geometry
        width, height = layout_rect[2], layout_rect[3]
        spacing = int(style.get("line_spacing", 4))

        metrics, advance = self._measures_for(font)

        layout_key = (
            mask_key, text, font.family(), int(font.pointSize()), int(font.weight()),
            bool(font.italic()), spacing,
            bool(style.get("auto_fit", False) or style.get("fit_once", False)),
            style.get("alignment", "center"),
            style.get("language", "auto"), bool(style.get("hyphenation", True)),
            bool(style.get("orphan_control", True)), bool(style.get("hanging_punctuation", True)),
            int(style.get("max_horizontal_compression", 12)), bool(style.get("auto_scale", True)),
            shape_type, padding,
        )
        layout = self._text_layout_cache.get(layout_key)
        if layout is None:
            layout = fit_balanced_text(
                text, mask, int(font.pointSize()), 6,
                bool(style.get("auto_fit", False) or style.get("fit_once", False)),
                lambda size: metrics(size).height() + spacing,
                advance,
                language=str(style.get("language", "auto")),
                hyphenate=bool(style.get("hyphenation", True)),
                orphan_control=bool(style.get("orphan_control", True)),
                hanging_punctuation=bool(style.get("hanging_punctuation", True)),
                max_horizontal_compression=int(style.get("max_horizontal_compression", 12)),
                auto_scale=bool(style.get("auto_scale", True)),
                shape_type=shape_type,
                padding=padding,
            )
            self._text_layout_cache[layout_key] = dict(layout)
            self._text_layout_cache.move_to_end(layout_key)
            self._trim_typesetting_caches()
        else:
            self._text_layout_cache.move_to_end(layout_key)
        layout = dict(layout)
        region["text_overflow"] = bool(layout["overflow"])
        if layout["overflow"]:
            region.pop("balloon_layout_snapshot", None)
            # Without a balloon behind it the box rules, and it may still fit.
            layout["in_balloon"] = not np.array_equal(mask, _safe_rectangle(height, width, padding))
            return layout

        layout["layout_rect"] = layout_rect
        layout["center_y"] = float(layout["center_y"]) + layout_rect[1] - int(region["y"])
        font.setPointSize(int(layout["font_size"]))
        font.setStretch(max(50, min(200, round(int(style.get("scale_x", 100)) * float(layout.get("scale_x", 1.0))))))
        item.setFont(font)
        item.setPlainText(str(layout["text"]))
        item.setTextWidth(width)
        item.document().setDocumentMargin(0)
        block = item.document().begin()
        for left, right in layout["intervals"]:
            if not block.isValid():
                break
            cursor = QTextCursor(block)
            block_format = cursor.blockFormat()
            block_format.setLeftMargin(max(0.0, float(left)))
            block_format.setRightMargin(max(0.0, float(width - right)))
            block_format.setAlignment({
                "left": Qt.AlignLeft, "right": Qt.AlignRight,
            }.get(style.get("alignment"), Qt.AlignCenter))
            block_format.setLineHeight(
                float(layout["line_height"]), QTextBlockFormat.LineHeightTypes.FixedHeight.value,
            )
            cursor.setBlockFormat(block_format)
            block = block.next()
        item.setData(2, layout["intervals"])
        item.setData(8, float(layout["center_y"]))
        item.setData(9, layout_rect)
        item.setData(10, (int(region["x"]), int(region["y"])))
        effective_y = max(0.5, min(2.0, int(style.get("scale_y", 100)) / 100.0)) * float(layout.get("scale_y", 1.0))
        # QTextDocument may reserve slightly more glyph leading than
        # QFontMetrics predicts. Close that last gap deterministically instead
        # of allowing the final line to cross the balloon edge.
        _left, top, _right, bottom = usable_mask_bounds(mask)
        usable_height = bottom - top
        for _ in range(3):
            actual_height = float(item.boundingRect().height()) * effective_y
            if actual_height <= usable_height + 1:
                break
            current_size = max(4, int(font.pointSize()))
            next_size = max(4, min(current_size - 1, int(current_size * height / max(1.0, actual_height) * 0.97)))
            if next_size >= current_size:
                break
            font.setPointSize(next_size)
            item.setFont(font)
            adjusted_line_height = max(1.0, metrics(next_size).height() + spacing) * float(layout.get("scale_y", 1.0))
            block = item.document().begin()
            while block.isValid():
                cursor = QTextCursor(block)
                block_format = cursor.blockFormat()
                block_format.setLineHeight(
                    adjusted_line_height, QTextBlockFormat.LineHeightTypes.FixedHeight.value,
                )
                cursor.setBlockFormat(block_format)
                block = block.next()
            layout["font_size"] = next_size
            layout["line_height"] = adjusted_line_height
        region["text_overflow"] = bool(item.boundingRect().height() * effective_y > usable_height + 1)
        if style.get("fit_once", False) and not region["text_overflow"]:
            style["font_size"] = int(font.pointSize())
            style["auto_fit"] = False
            style.pop("fit_once", None)
            region["style"] = style
        if not region["text_overflow"]:
            region["balloon_layout_snapshot"] = {
                **layout,
                "signature": balloon_layout_signature(region, text, style),
            }
        else:
            region.pop("balloon_layout_snapshot", None)
        return layout

    @staticmethod
    def _apply_saved_balloon_layout(
        item: QGraphicsTextItem, region: dict, font: QFont, style: dict, layout: dict,
    ) -> None:
        """Render the same lines and position after a manually placed box moves."""
        layout_rect = layout["layout_rect"]
        width = float(layout_rect[2])
        font.setPointSize(int(layout["font_size"]))
        font.setStretch(max(50, min(200, round(
            int(style.get("scale_x", 100)) * float(layout.get("scale_x", 1.0))
        ))))
        item.setFont(font)
        item.setPlainText(str(layout["text"]))
        item.setTextWidth(width)
        item.document().setDocumentMargin(0)
        block = item.document().begin()
        for left, right in layout["intervals"]:
            if not block.isValid():
                break
            cursor = QTextCursor(block)
            block_format = cursor.blockFormat()
            block_format.setLeftMargin(max(0.0, float(left)))
            block_format.setRightMargin(max(0.0, float(width - right)))
            block_format.setAlignment({
                "left": Qt.AlignLeft, "right": Qt.AlignRight,
            }.get(style.get("alignment"), Qt.AlignCenter))
            block_format.setLineHeight(
                float(layout["line_height"]), QTextBlockFormat.LineHeightTypes.FixedHeight.value,
            )
            cursor.setBlockFormat(block_format)
            block = block.next()
        item.setData(2, layout["intervals"])
        item.setData(8, float(layout["center_y"]))
        item.setData(9, layout_rect)
        item.setData(10, (int(region["x"]), int(region["y"])))
        region["text_overflow"] = False

    @staticmethod
    def _effect_clone(
        item: EffectsTextItem, color: QColor, outline: QPen | None, z_value: float,
        opacity: float = 1.0, blur_radius: float = 0.0, offset: QPointF | None = None,
    ) -> EffectsTextItem:
        clone = EffectsTextItem("")
        clone.setParentItem(item)
        clone.setDocument(item.document().clone(clone))
        clone.setTextWidth(item.textWidth())
        clone.setFont(item.font())
        clone.setAcceptedMouseButtons(Qt.NoButton)
        clone.setFlag(QGraphicsItem.ItemIsSelectable, False)
        clone.setZValue(z_value)
        clone.setOpacity(max(0.0, min(1.0, opacity)))
        clone.blend_mode = item.blend_mode
        if offset is not None:
            clone.setPos(offset)
        text_format = QTextCharFormat()
        text_format.setForeground(color)
        if outline is not None:
            text_format.setTextOutline(outline)
        cursor = QTextCursor(clone.document())
        cursor.select(QTextCursor.Document)
        cursor.mergeCharFormat(text_format)
        if blur_radius > 0:
            blur = QGraphicsBlurEffect()
            blur.setBlurRadius(float(blur_radius))
            clone.setGraphicsEffect(blur)
        children = getattr(item, "_effect_children", [])
        children.append(clone)
        item._effect_children = children
        return clone

    @staticmethod
    def _apply_text_effects(item: EffectsTextItem, style: dict) -> None:
        """Use Qt's native glyph outline/brush so preview remains vector-sharp."""
        item.blend_mode = str(style.get("blend_mode", "normal"))
        bounds = item.boundingRect()
        text_format = QTextCharFormat()
        if style.get("gradient_enabled", False):
            angle = math.radians(float(style.get("gradient_angle", 90)))
            direction_x, direction_y = math.cos(angle), math.sin(angle)
            center_x, center_y = bounds.width() / 2, bounds.height() / 2
            extent = abs(direction_x) * bounds.width() / 2 + abs(direction_y) * bounds.height() / 2
            gradient = QLinearGradient(
                center_x - direction_x * extent, center_y - direction_y * extent,
                center_x + direction_x * extent, center_y + direction_y * extent,
            )
            gradient.setColorAt(0.0, QColor(style.get("gradient_start", "#FFFFFF")))
            gradient.setColorAt(1.0, QColor(style.get("gradient_end", "#00CFE8")))
            text_format.setForeground(QBrush(gradient))
        else:
            text_format.setForeground(QColor(style.get("text_color", "#111111")))
        stroke_width = max(0, int(style.get("stroke_width", 0)))
        cursor = QTextCursor(item.document())
        cursor.select(QTextCursor.Document)
        cursor.mergeCharFormat(text_format)

        # Draw outlines as independent children behind the fill. QText's
        # native outline is centred on the glyph path and, when kept on the
        # same item, visually consumes part of the letter. The opaque fill on
        # the parent now covers the inner half, leaving a genuinely external
        # ring without reducing the glyph body.
        if stroke_width:
            primary = QPen(QColor(style.get("stroke_color", "#FFFFFF")), stroke_width)
            primary.setJoinStyle(Qt.RoundJoin); primary.setCapStyle(Qt.RoundCap)
            CanvasView._effect_clone(item, QColor(0, 0, 0, 0), primary, -1.0)

        if style.get("stroke2_enabled", False):
            # The second value represents additional width outside the first
            # ring, rather than replacing its total diameter.
            outer_width = stroke_width + max(1, int(style.get("stroke2_width", 6)))
            secondary = QPen(
                QColor(style.get("stroke2_color", "#111111")),
                outer_width,
            )
            secondary.setJoinStyle(Qt.RoundJoin); secondary.setCapStyle(Qt.RoundCap)
            CanvasView._effect_clone(item, QColor(0, 0, 0, 0), secondary, -2.0)

        glow_active = style.get("glow_enabled", False) and int(style.get("glow_opacity", 65)) > 0
        if glow_active and not style.get("shadow_enabled", False) and not style.get("stroke2_enabled", False):
            glow = QGraphicsDropShadowEffect()
            glow.setOffset(0, 0)
            glow.setBlurRadius(max(1, int(style.get("glow_radius", 10))) * 2)
            color = QColor(style.get("glow_color", "#00CFE8"))
            color.setAlpha(round(255 * int(style.get("glow_opacity", 65)) / 100))
            glow.setColor(color)
            item.setGraphicsEffect(glow)
        elif glow_active:
            glow_width = stroke_width + (
                int(style.get("stroke2_width", 0)) if style.get("stroke2_enabled", False) else 0
            )
            glow_outline = QPen(QColor(style.get("glow_color", "#00CFE8")), glow_width) if glow_width else None
            CanvasView._effect_clone(
                item, QColor(style.get("glow_color", "#00CFE8")), glow_outline, -3.0,
                int(style.get("glow_opacity", 65)) / 100.0,
                max(1, int(style.get("glow_radius", 10))) * 1.5,
            )

        if style.get("shadow_enabled", False) and int(style.get("shadow_opacity", 65)) > 0:
            shadow_width = stroke_width + (
                int(style.get("stroke2_width", 0)) if style.get("stroke2_enabled", False) else 0
            )
            shadow_outline = QPen(QColor(style.get("shadow_color", "#000000")), shadow_width) if shadow_width else None
            CanvasView._effect_clone(
                item, QColor(style.get("shadow_color", "#000000")), shadow_outline, -4.0,
                int(style.get("shadow_opacity", 65)) / 100.0,
                max(0, int(style.get("shadow_blur", 8))),
                QPointF(float(style.get("shadow_offset_x", 4)), float(style.get("shadow_offset_y", 6))),
            )

    @staticmethod
    def _position_text_item(item: QGraphicsItem, region: dict) -> None:
        style = dict(region.get("style", {}))
        if item.data(5) == "sfx":
            if item.data(7) == "free_quad":
                item.setPos(float(region["x"]), float(region["y"]))
                return
            bounds = item.boundingRect()
            item.setPos(
                float(region["x"]) + (float(region["width"]) - bounds.width()) / 2.0 - bounds.x(),
                float(region["y"]) + (float(region["height"]) - bounds.height()) / 2.0 - bounds.y(),
            )
            return
        margin = int(item.data(11)) if item.data(11) is not None else int(
            style.get("text_margin", style.get("margin", 8))
        )
        text_height = item.boundingRect().height() * float(item.data(4) or 1.0)
        vertical_alignment = style.get("vertical_alignment", "center")
        if vertical_alignment == "top":
            text_y = region["y"] + margin
        elif vertical_alignment == "bottom":
            text_y = region["y"] + region["height"] - margin - text_height
        else:
            text_y = region["y"] + (region["height"] - text_height) / 2
        # Balloon intervals are measured in full box coordinates, so their
        # document starts at the box edge. Rectangular text keeps its margin.
        layout_rect = item.data(9) if item.data(2) else None
        original_box = item.data(10)
        text_x = (
            float(layout_rect[0]) + float(region["x"]) - float(original_box[0])
            if layout_rect and original_box else region["x"]
        ) if item.data(2) else region["x"] + margin
        if item.data(2) and item.data(8) is not None:
            text_y = region["y"] + float(item.data(8)) - text_height / 2.0
        if style.get("optical_center", False) and isinstance(item, QGraphicsTextItem):
            optical_x, optical_y = TypographyManager.optical_offset(item.font(), item.toPlainText())
            if style.get("alignment", "center") == "center":
                text_x += optical_x
            if vertical_alignment == "center":
                text_y += optical_y
        item.setPos(text_x, text_y)

    def mouseDoubleClickEvent(self, event) -> None:
        """Open an editor inside the box under the pointer."""
        if self._inline_editor is not None:
            clicked_item = self.itemAt(event.position().toPoint())
            if clicked_item is self._inline_editor:
                super().mouseDoubleClickEvent(event)
                return
        if self._brush_mode is None and not self._comparison_enabled:
            scene_position = self.mapToScene(event.position().toPoint())
            region_item = self._region_at(scene_position)
            if region_item is not None:
                try:
                    index = self._regions.index(region_item)
                except ValueError:
                    index = -1
                if index >= 0:
                    self.select_regions([index], index)
                    self.region_edit_requested.emit(index)
                    if self.begin_inline_text_edit(index, scene_position):
                        event.accept()
                        return
        super().mouseDoubleClickEvent(event)

    def zoom_in(self) -> None: self.set_zoom(self._zoom + 10)
    def zoom_out(self) -> None: self.set_zoom(self._zoom - 10)

    def set_zoom(self, value: int) -> None:
        started = perf_counter()
        value = max(10, min(400, value))
        if value == self._zoom:
            return
        self._fitted = False
        self.setRenderHint(QPainter.SmoothPixmapTransform, False)
        self._pixmap_item.setTransformationMode(Qt.FastTransformation)
        current_scale = max(0.001, float(self.transform().m11()))
        target_scale = value / 100.0
        self.viewport().setUpdatesEnabled(False)
        try:
            self.scale(target_scale / current_scale, target_scale / current_scale)
        finally:
            self.viewport().setUpdatesEnabled(True)
        self._zoom = value
        self._pending_wheel_zoom = value
        self.zoom_changed.emit(value)
        self._zoom_settle_timer.start()
        self.viewport().update()
        self._schedule_visible_text_render()
        self.performance_measured.emit("Zoom", max(0.0, perf_counter() - started))

    def _finish_interactive_zoom(self) -> None:
        try:
            self.setRenderHint(QPainter.SmoothPixmapTransform, True)
            self._pixmap_item.setTransformationMode(Qt.SmoothTransformation)
            self.viewport().update()
        except RuntimeError:
            # The coalescing timer can fire while Qt is destroying the view.
            return

    def _apply_pending_wheel_zoom(self) -> None:
        self.set_zoom(self._pending_wheel_zoom)

    def view_state(self) -> dict:
        """Capture navigation state independently from editable document data."""
        center = self.mapToScene(self.viewport().rect().center())
        return {"scale": float(self.transform().m11()), "center_x": center.x(), "center_y": center.y(),
                "fitted": self._fitted}

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # A page adjusted to the window follows it; one with a chosen zoom does not.
        if self._fitted and not self._fitting:
            self.fit_image()

    def restore_view_state(self, state: dict) -> None:
        if state.get("fitted") and not self._strip_enabled:
            self.fit_image()
            return
        self._fitted = False
        scale = max(0.01, float(state.get("scale", 1.0)))
        self.resetTransform()
        self.scale(scale, scale)
        self._zoom = max(1, int(round(scale * 100)))
        self.zoom_changed.emit(self._zoom)
        self.centerOn(float(state.get("center_x", 0.0)), float(state.get("center_y", 0.0)))
        self._schedule_visible_text_render()

    def fit_image(self) -> None:
        if self._strip_enabled:
            self.fit_width()
            return
        if not self._pixmap_item.pixmap().isNull():
            self._zoom_settle_timer.stop()
            self.setRenderHint(QPainter.SmoothPixmapTransform, True)
            self._fitted = True
            page = self._image_scene_rect()
            # A little table around the page: glued to the bars it had no edge.
            room = self.viewport().size()
            scale = min(max(1, room.width() - 32) / page.width(), max(1, room.height() - 32) / page.height())
            border = 14 / max(scale, 0.01)
            self._fitting = True  # the scroll bars that go also resize the view
            try:
                self.fitInView(page.adjusted(-border, -border, border, border), Qt.KeepAspectRatio)
            finally:
                self._fitting = False
            self._zoom = int(self.transform().m11() * 100)
            self.zoom_changed.emit(self._zoom)
            self._schedule_visible_text_render()

    def wheelEvent(self, event) -> None:
        if self._brush_mode is not None and event.modifiers() & Qt.AltModifier:
            self.adjust_brush_size(2 if event.angleDelta().y() > 0 else -2)
            event.accept()
        elif event.modifiers() & Qt.ControlModifier:
            delta = 10 if event.angleDelta().y() > 0 else -10
            self._pending_wheel_zoom = max(10, min(400, self._pending_wheel_zoom + delta))
            self._wheel_zoom_timer.start()
            event.accept()
        else:
            super().wheelEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab while writing in a box goes on to the next one."""
        if self._inline_editor is None:
            return super().focusNextPrevChild(forward)
        index = self._inline_editor_index
        region_id = str(self._regions[index].region.get("id", "")) if 0 <= index < len(self._regions) else ""
        self.finish_inline_text_edit(commit=True)
        self.inline_step_requested.emit(region_id, 1 if forward else -1)
        return True

    def set_linked(self, region_id: str) -> None:
        """Mark the box whose row is under the pointer; the view does not move."""
        for item in self._regions:
            linked = bool(region_id) and str(item.region.get("id", "")) == region_id
            if item._linked != linked:
                item._linked = linked
                item.update()

    def keyPressEvent(self, event) -> None:
        """Canvas-local shortcuts avoid stealing keys while editing text."""
        if self._inline_editor is not None:
            super().keyPressEvent(event)
            return
        self.finish_text_layers()
        if event.key() == Qt.Key_O and event.modifiers() == Qt.NoModifier:
            if not event.isAutoRepeat() and not self._comparison_enabled:
                self.peek_original(True)
            event.accept()
            return
        if self._mask_preview_items or self._brush_mode in {"mask", "mask_erase"}:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self._mask_preview_items:
                self.mask_apply_requested.emit()
                event.accept()
                return
            if event.key() == Qt.Key_Escape:
                self.mask_cancel_requested.emit()
                event.accept()
                return
        if event.key() == Qt.Key_Alt and self._brush_mode in {"mask", "mask_erase"}:
            self._paint_brush_cursor(self._swapped_mask_mode(self._brush_mode, Qt.AltModifier))
            event.accept()  # otherwise Windows moves the focus to the menu
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            selected_marks = [item for item in self._watermark_items if item.isSelected()]
            if selected_marks:
                for item in selected_marks:
                    if item in self._watermark_items:
                        self._watermark_items.remove(item)
                        self.scene.removeItem(item)
                self._emit_watermark_positions()
                event.accept()
                return
            selected_regions = [item for item in self._regions if item.isSelected() and not item.locked]
            if selected_regions:
                self.delete_selected_regions()
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key_O and not event.isAutoRepeat() and self._peeking:
            self.peek_original(False)
            event.accept()
            return
        if event.key() == Qt.Key_Alt and self._brush_mode in {"mask", "mask_erase"}:
            self._paint_brush_cursor(self._brush_mode)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:
        self.finish_text_layers()  # what is about to be touched is what will stay
        scene_position = self.mapToScene(event.position().toPoint())
        clicked_item = self.itemAt(event.position().toPoint())
        if self._inline_editor is not None and event.button() == Qt.LeftButton:
            editing_index = self._inline_editor_index
            if 0 <= editing_index < len(self._regions):
                region_item = self._regions[editing_index]
                corner = region_item._edges_at(region_item.mapFromScene(scene_position))
                if any(corner) and not region_item.locked:
                    # The editor is painted above the handles. Finish typing,
                    # then let this same press start the corner gesture.
                    self.finish_inline_text_edit(commit=True)
                    super().mousePressEvent(event)
                    return
            container = self._inline_editor_container
            inside_editor = bool(
                container is not None
                and container.contains(container.mapFromScene(scene_position))
            )
            if clicked_item is self._inline_editor:
                super().mousePressEvent(event)
                return
            if inside_editor:
                self._inline_editor.setFocus(Qt.MouseFocusReason)
                cursor = self._inline_editor.textCursor()
                local = self._inline_editor.mapFromScene(scene_position)
                hit = self._inline_editor.document().documentLayout().hitTest(local, Qt.FuzzyHit)
                cursor.setPosition(max(0, hit if hit >= 0 else len(self._inline_editor.toPlainText())))
                self._inline_editor.setTextCursor(cursor)
                event.accept()
                return
            # The first outside click finalizes editing but is not reused as a
            # drawing/move gesture. This prevents accidental boxes or jumps.
            self.finish_inline_text_edit(commit=True)
            event.accept()
            return
        over_own_box = False
        if self._strip_enabled and not self._page_scene_rect().contains(scene_position):
            # A box of this page that crosses the join is still this page's.
            parent = clicked_item
            while parent is not None and not isinstance(parent, TextRegionItem):
                parent = parent.parentItem()
            over_own_box = parent is not None or self._region_at(scene_position) is not None
        if self._strip_enabled and not over_own_box and not self._page_scene_rect().contains(scene_position):
            # Neighbour pages are previews: a click makes that page editable.
            if event.button() == Qt.LeftButton:
                index = self._strip_index_at(scene_position)
                if index is not None and index != self._strip_active and self._strip_pending is None:
                    self._strip_requested = index
                    self.strip_page_requested.emit(index)
            event.accept()
            return
        if clicked_item is self._comparison_divider or (
            self._brush_mode is None and isinstance(clicked_item, (WatermarkPixmapItem, SFXNodeHandle))
        ):
            super().mousePressEvent(event)
            return
        if self._comparison_enabled:
            # Do not create, select or drag OCR boxes while the before/after
            # tool owns the canvas. Only its divider is interactive.
            event.accept()
            return
        if self._brush_mode is not None and event.button() == Qt.LeftButton:
            if self._image_preview_only:
                event.accept()
                return
            if not self._image_scene_rect().contains(scene_position):
                event.accept()
                return
            if event.modifiers() & Qt.ShiftModifier:
                self._size_adjust_last_x = float(event.position().x())
                self._size_adjust_remainder = 0.0
            elif self._brush_mode == "clone" and (event.modifiers() & Qt.AltModifier):
                local_pos = self._pixmap_item.mapFromScene(scene_position)
                self._clone_source_point = QPointF(local_pos)
                self._update_brush_cursor_geometry(scene_position)
            elif self._picker_once or (event.modifiers() & Qt.AltModifier and self._brush_mode == "paint"):
                color = self._visible_color_at(scene_position)
                if color is not None:
                    self._brush_color = color
                    self.color_picked.emit(color)
                self._picker_once = False
                self.viewport().setCursor(Qt.BlankCursor)
                self._update_brush_cursor_geometry(scene_position)
            else:
                self._begin_retouch(scene_position, QPointF(event.position()))
            event.accept()
            return
        if event.button() == Qt.LeftButton and not (event.modifiers() & Qt.ControlModifier) and not self._region_at(scene_position):
            # A new box is independent from the previously active layer. Keep
            # Qt from carrying that selection into the creation gesture.
            self.scene.clearSelection()
            self._draw_origin = self.mapToScene(event.position().toPoint())
            self._drawing_item = self._new_region(QRectF(self._draw_origin, self._draw_origin))
            self.viewport().setCursor(Qt.CrossCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        scene_position = self.mapToScene(event.position().toPoint())
        if self._brush_mode is not None:
            self._update_brush_cursor_geometry(scene_position)
        if self._brush_mode is not None and event.modifiers() & Qt.ShiftModifier and self._stroke_preview is None:
            current_x = float(event.position().x())
            if self._size_adjust_last_x is None:
                self._size_adjust_last_x = current_x
            else:
                # Three screen pixels equal one diameter pixel; this stays
                # predictable regardless of the canvas zoom level.
                movement = current_x - self._size_adjust_last_x + self._size_adjust_remainder
                self._size_adjust_last_x = current_x
                steps = int(movement / 3.0)
                if steps:
                    self.adjust_brush_size(steps)
                    self._size_adjust_remainder = movement - steps * 3.0
                else:
                    self._size_adjust_remainder = movement
            event.accept()
            return
        if not (event.modifiers() & Qt.ShiftModifier):
            self._size_adjust_last_x = None
            self._size_adjust_remainder = 0.0
        if self._brush_mode is not None and self._stroke_preview is not None and self._stroke_points:
            # Do not extend a stroke from hover events. If the release happened
            # outside the viewport, commit only the valid points collected
            # while the left button was physically pressed.
            if not (event.buttons() & Qt.LeftButton):
                self._finish_retouch()
                event.accept()
                return
            current_scene = self.mapToScene(event.position().toPoint())
            image_scene = self._image_scene_rect()
            # Never clamp a dragged cursor to the page boundary. On a long
            # webtoon this transformed a small move outside the image into a
            # connector from the brush point to y=0. Finish at the last valid
            # point and discard the out-of-image event instead.
            above, below = self._stroke_reach()
            if not image_scene.adjusted(0, -above, 0, below).contains(current_scene):
                self._finish_retouch()
                event.accept()
                return
            current = self._pixmap_item.mapFromScene(current_scene)
            previous = next((point for point in reversed(self._stroke_points) if point is not None), None)
            view_position = QPointF(event.position())
            scroll_position = (
                self.horizontalScrollBar().value(), self.verticalScrollBar().value()
            )
            scroll_changed = (
                self._stroke_last_scroll is not None
                and scroll_position != self._stroke_last_scroll
            )
            if previous is not None and self._stroke_last_view_position is not None:
                screen_delta = math.hypot(
                    view_position.x() - self._stroke_last_view_position.x(),
                    view_position.y() - self._stroke_last_view_position.y(),
                )
                scene_delta = math.hypot(
                    current.x() - previous.x(), current.y() - previous.y(),
                )
                # A scroll/viewport jump can move the mapped scene position by
                # hundreds of pixels while the mouse barely moved. Commit the
                # valid portion immediately and discard the teleported point;
                # even a disconnected endpoint would leave an unwanted dot at
                # the top/bottom of a long webtoon page.
                view_scale = max(abs(float(self.transform().m11())), 0.05)
                expected_scene_delta = screen_delta / view_scale
                jump_limit = max(float(self._brush_size * 2.5), expected_scene_delta * 1.45 + 10.0)
                if scroll_changed or scene_delta > jump_limit:
                    self._finish_retouch()
                    event.accept()
                    return
                # Resample trusted motion into short dabs. Rasterization never
                # receives a long raw connector, even after event coalescing.
                spacing = max(1.0, float(self._brush_size) * 0.18)
                steps = max(1, int(math.ceil(scene_delta / spacing)))
                # At 10-25% zoom a short physical mouse movement legitimately
                # spans hundreds of image pixels. The old limit terminated the
                # active stroke, leaving separated erased dabs while the button
                # remained held. View/scene validation above already rejects
                # teleports, so these interpolation samples are trusted.
                if steps > 2048:
                    self._finish_retouch()
                    event.accept()
                    return
                for step in range(1, steps + 1):
                    ratio = step / steps
                    self._stroke_points.append(QPointF(
                        previous.x() + (current.x() - previous.x()) * ratio,
                        previous.y() + (current.y() - previous.y()) * ratio,
                    ))
            else:
                self._stroke_points.append(current)
            self._stroke_view_points.append(view_position)
            self._update_raster_stroke_preview()
            self._stroke_last_view_position = view_position
            self._stroke_last_scroll = scroll_position
            event.accept()
            return
        if self._drawing_item and self._draw_origin:
            current = self.mapToScene(event.position().toPoint())
            rectangle = QRectF(self._draw_origin, current).normalized()
            if self._strip_enabled:
                # A box may cross the join above or below: its text is drawn
                # on both pages. Sideways it stays on the page.
                page = self._page_scene_rect()
                rectangle = rectangle.intersected(QRectF(
                    page.left(), page.top() - page.height(), page.width(), page.height() * 3))
            self._drawing_item.setRect(rectangle)
            self._drawing_item._commit_geometry(notify=False)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._brush_mode is not None and event.modifiers() & Qt.ShiftModifier and self._stroke_preview is None:
            self._size_adjust_last_x = None
            self._size_adjust_remainder = 0.0
            event.accept()
            return
        if self._brush_mode is not None and self._stroke_preview is not None and event.button() == Qt.LeftButton:
            self._finish_retouch()
            event.accept()
            return
        if self._drawing_item and event.button() == Qt.LeftButton:
            if self._drawing_item.rect().width() < TextRegionItem.MINIMUM_SIZE or self._drawing_item.rect().height() < TextRegionItem.MINIMUM_SIZE:
                self._delete_region_item(self._drawing_item)
            else:
                # Select before emitting regions so the layers panel can keep
                # this exact new id instead of restoring the old active row.
                self.scene.blockSignals(True)
                try:
                    self.scene.clearSelection()
                    self._drawing_item.setSelected(True)
                finally:
                    self.scene.blockSignals(False)
                self._drawing_item._commit_geometry()
            self._drawing_item = None
            self._draw_origin = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        # A release outside the viewport is not guaranteed to return to Qt.
        # Commit only the valid in-image portion now so re-entering the view
        # cannot continue the old path toward the top of the page.
        if self._stroke_preview is not None:
            self._finish_retouch()
        self._brush_cursor.setVisible(False)
        super().leaveEvent(event)


class CanvasShell(QFrame):
    panel_toggle_requested = Signal()
    strip_mode_requested = Signal(bool)
    strip_mode_changed = Signal(bool)
    export_strip_requested = Signal()
    photoshop_requested = Signal()
    photoshop_stop_requested = Signal()

    PHOTOSHOP_TEXT = {"idle": "Photoshop", "opening": "Abriendo…", "live": "En vivo"}
    PHOTOSHOP_TIP = {
        "idle": "Abrir esta página en Photoshop y ver aquí cada cambio al momento, sin guardar",
        "opening": "Abriendo la página en Photoshop…",
        "live": "Cada cambio de Photoshop se ve aquí al momento · clic para dejar de seguirla",
    }

    def set_photoshop_state(self, state: str) -> None:
        self.photoshop_button.set_state(state)
        self.photoshop_button.setText(self.PHOTOSHOP_TEXT[state])
        self.photoshop_button.setToolTip(self.PHOTOSHOP_TIP[state])
        self.photoshop_button.setEnabled(state != "opening")

    def _show_peek(self, peeking: bool) -> None:
        self.peek_label.adjustSize()
        self.peek_label.move(max(8, (self.canvas.width() - self.peek_label.width()) // 2), 12)
        self.peek_label.setVisible(peeking)
        self.peek_label.raise_()

    def _photoshop_clicked(self) -> None:
        if self.photoshop_button.state() == "live":
            self.photoshop_stop_requested.emit()
        else:
            self.photoshop_requested.emit()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CanvasShell")
        self._narrow = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        tools = QFrame()
        tools.setObjectName("CanvasToolbar")
        toolbar = QHBoxLayout(tools)
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(2)
        self.canvas = CanvasView()
        for label, icon_name, tip, action in (("", "minus", "Alejar", lambda: self.active_view().zoom_out()), ("", "plus", "Acercar", lambda: self.active_view().zoom_in()), ("Ajustar", "maximize", "Ajustar la página a la ventana", lambda: self.active_view().fit_image())):
            button = ModernButton(label, icon_name=icon_name)
            button.setObjectName("CanvasTool")
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFixedHeight(28)
            if label: self.fit_button = button
            if action: button.clicked.connect(action)
            toolbar.addWidget(button)
        self.zoom_label = ModernButton("100%")
        self.zoom_label.setObjectName("CanvasZoom")
        self.zoom_label.setToolTip("Restablecer zoom al 100%")
        self.zoom_label.clicked.connect(lambda: self.active_view().set_zoom(100))
        self.zoom_label.setFixedSize(52, 28)
        toolbar.insertWidget(1, self.zoom_label)
        self.compare_button = ModernButton("Comparar", icon_name="eye")
        self.compare_button.setObjectName("CanvasCompare")
        self.compare_button.setFixedHeight(28)
        self.compare_button.setCheckable(True)
        self.compare_button.setToolTip("Original a la izquierda · limpieza a la derecha · arrastra el divisor")
        self.compare_button.setAccessibleName("Comparar original y limpieza")
        self.compare_button.toggled.connect(self.canvas.set_comparison_mode)
        toolbar.addWidget(self.compare_button)
        self.set_comparison_available(False)
        self.strip_button = ModernButton("Tira", icon_name="strip")
        self.strip_button.setObjectName("CanvasTool")
        self.strip_button.setFixedHeight(28)
        self.strip_button.setCheckable(True)
        self.strip_button.setToolTip("Ver y editar el capítulo como una tira continua · la página del centro se edita igual que una página normal")
        self.strip_button.toggled.connect(self.strip_mode_requested.emit)
        toolbar.addWidget(self.strip_button)
        self.photoshop_button = LiveButton("Photoshop", "send-out")
        self.photoshop_button.setObjectName("CanvasTool")
        self.photoshop_button.setFixedHeight(28)
        self.photoshop_button.setAccessibleName("Editar en Photoshop en tiempo real")
        self.photoshop_button.clicked.connect(self._photoshop_clicked)
        self.photoshop_button.hide()  # only where Photoshop can be reached
        self.peek_label = QLabel("Viendo el original · suelta O para volver", self.canvas)
        self.peek_label.setObjectName("CanvasPeek")
        self.peek_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.peek_label.hide()
        self.canvas.peek_changed.connect(self._show_peek)
        toolbar.addWidget(self.photoshop_button)
        self.set_photoshop_state("idle")
        self.export_strip_button = ModernButton("Exportar tira", parent=self)
        self.export_strip_button.setObjectName("CanvasTool")
        self.export_strip_button.setToolTip("Guardar todo el capítulo en un solo PNG a resolución original")
        self.export_strip_button.clicked.connect(self.export_strip_requested.emit)
        # Export scopes are grouped together in the document header.
        self.export_strip_button.hide()
        self.panel_button = ModernButton("", icon_name="panel")
        self.panel_button.setObjectName("CanvasTool")
        self.panel_button.setFixedSize(34, 28)
        self.panel_button.setAccessibleName("Ocultar o mostrar panel de herramientas")
        self.panel_button.setToolTip("Ocultar panel para ampliar el lienzo")
        self.panel_button.clicked.connect(self.panel_toggle_requested)
        self.panel_button.hide()
        pager = QFrame()
        pager.setObjectName("PagerGroup")
        navigation = QHBoxLayout(pager)
        navigation.setContentsMargins(0, 0, 0, 0)
        navigation.setSpacing(2)
        self.previous_button = ModernButton("")
        self.next_button = ModernButton("")
        self.previous_button.setObjectName("CanvasPager")
        self.next_button.setObjectName("CanvasPager")
        for button in (self.previous_button, self.next_button):
            button.setFixedSize(28, 28)
        self.set_pager_enabled(True, True)
        self.previous_button.setToolTip("Página anterior")
        self.next_button.setToolTip("Página siguiente")
        self.previous_button.setAccessibleName("Página anterior")
        self.next_button.setAccessibleName("Página siguiente")
        navigation.addWidget(self.previous_button)
        self.page_label = QLabel("—  /  —")
        self.page_label.setObjectName("CanvasPageLabel")
        self.page_label.setAlignment(Qt.AlignCenter)
        navigation.addWidget(self.page_label)
        navigation.addWidget(self.next_button)
        # A pill of its own under the page: it never covers the picture.
        self.header = QFrame()
        self.header.setObjectName("CanvasHeader")
        self.header.setFixedHeight(56)
        header = QHBoxLayout(self.header)
        header.setContentsMargins(8, 4, 8, 12)
        pill = QFrame()
        pill.setObjectName("CanvasPill")
        # It floats over the table, as the bars of macOS do; small enough to cost nothing.
        shade = QGraphicsDropShadowEffect(pill)
        shade.setBlurRadius(24)
        shade.setOffset(0, 6)
        shade.setColor(QColor(0, 0, 0, 120))
        pill.setGraphicsEffect(shade)
        controls = QHBoxLayout(pill)
        controls.setContentsMargins(6, 0, 6, 0)
        controls.setSpacing(6)
        line = QFrame()
        line.setObjectName("PillLine")
        line.setFixedSize(1, 18)
        self._pager, self._pill_line = pager, line
        controls.addWidget(pager)
        controls.addWidget(line)
        controls.addWidget(tools)
        controls.addWidget(self.panel_button)
        header.addStretch()
        header.addWidget(pill)
        header.addStretch()
        # Without a page there is nothing to zoom or turn.
        self.header.hide()
        self.setProperty("start", True)
        self.welcome = WelcomePanel()
        self.welcome.paths_dropped.connect(self.canvas.paths_dropped)
        stage = QWidget()
        self.stage_layout = QStackedLayout(stage)
        self.stage_layout.setContentsMargins(0, 0, 0, 0)
        self.stage_layout.addWidget(self.welcome)
        self.stage_layout.addWidget(self.canvas)
        self.canvas.page_available.connect(self._page_available)
        layout.addWidget(stage, 1)
        layout.addWidget(self.header)
        self.canvas.zoom_changed.connect(lambda value: self.zoom_label.setText(f"{value}%"))

    def set_pager_enabled(self, previous: bool, following: bool) -> None:
        for button, glyph, enabled in ((self.previous_button, "chevron-left", previous),
                                       (self.next_button, "chevron-right", following)):
            button.setEnabled(enabled)
            button.setIcon(icon(glyph, theme_color("text" if enabled else "disabled")))

    def _page_available(self, ready: bool) -> None:
        self.stage_layout.setCurrentWidget(self.canvas if ready else self.welcome)
        self.header.setVisible(ready)
        if bool(self.property("start")) == ready:
            self.setProperty("start", not ready)
            restyle(self)

    def set_comparison_available(self, available: bool) -> None:
        """Comparing needs a cleaned page; until then the button only distracts."""
        if not available and self.compare_button.isChecked():
            self.compare_button.setChecked(False)
        self.compare_button.setEnabled(available)
        self.compare_button.setVisible(available)

    def active_view(self):
        return self.canvas

    def set_strip_mode(self, enabled: bool) -> None:
        self.strip_button.blockSignals(True)
        self.strip_button.setChecked(enabled)
        self.strip_button.blockSignals(False)
        self.zoom_label.setText(f"{round(self.canvas.transform().m11() * 100)}%")
        self.strip_mode_changed.emit(enabled)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # A narrow canvas keeps the icons and drops the two long names.
        narrow = self.width() < 540
        if narrow != self._narrow:
            self._narrow = narrow
            for button, text in ((self.fit_button, "Ajustar"), (self.strip_button, "Tira")):
                button.setText("" if narrow else text)
                button.setAccessibleName(text)
        # The column of pages is always there to turn them.
        self._pager.setVisible(self.width() >= 380)
        self._pill_line.setVisible(self.width() >= 380)

    def set_compact_controls(self, compact: bool) -> None:
        self.compare_button.setText("" if compact else "Comparar")
        self.panel_button.setVisible(compact)

    def set_panel_collapsed(self, collapsed: bool) -> None:
        self.panel_button.setToolTip(
            "Mostrar panel de herramientas" if collapsed else "Ocultar panel para ampliar el lienzo"
        )
