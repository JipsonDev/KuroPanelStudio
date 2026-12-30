"""Reference layout keeps navigation, list controls and progress operational."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from unittest.mock import patch
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

from core.image_manager import ImageManager
from core.project_manager import Page
from ui.images_panel import ImagesPanel, ImageListItem
from ui.layers_panel import LayersPanel
from ui.main_window import MainWindow
from ui.effects_panel import TextEffectsPanel
from ui.status_bar import StatusBar
from ui.task_progress import TaskProgress
from ui.tool_nav import ToolNav
from ui.topbar import TopBar
from ui.workspace import EditorWorkspace


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_page_search_filter_reverse_and_selection_use_chapter_indices(app, tmp_path):
    pages = []
    for i in range(12):
        path = tmp_path / f"canvas_{i:02}.png"
        Image.new("RGB", (80, 160), (i * 18, 40, 90)).save(path)
        pages.append(Page(path.name, path, 80, 160))
    panel = ImagesPanel(pages, ImageManager())
    panel.resize(315, 560)
    panel.show()
    app.processEvents()
    received = []
    panel.page_selected.connect(received.append)
    panel.set_statuses([{"typeset": i % 2 == 0} for i in range(12)])
    panel.filter.setCurrentText("Rotuladas")
    assert sum(not panel.list.item(i).isHidden() for i in range(12)) == 6
    panel.filter.setCurrentText("Todas")
    panel.search.setText("canvas_03")
    assert sum(not panel.list.item(i).isHidden() for i in range(12)) == 1
    panel.search.clear()
    panel.sort_action.trigger()
    assert panel.list.itemWidget(panel.list.item(0)).name.full_text == "canvas_11.png"
    panel.list.setCurrentRow(3)  # Public API stays in project order.
    assert received[-1] == 3
    assert panel.list.currentRow() == 8
    panel.grid_action.trigger()
    assert panel.list.isWrapping()
    panel.grid_action.trigger()
    assert not panel.list.isWrapping()
    panel.request_visible_thumbnails()
    assert len(panel._loaded_thumbnails) < len(pages)
    visible_row = panel.list.itemWidget(panel.list.item(panel.list.currentRow()))
    for _ in range(20):
        if visible_row.thumbnail.pixmap().height() > 28:
            break
        QTest.qWait(100)
    assert visible_row.thumbnail.pixmap().height() > 28
    row = panel.list.itemWidget(panel.list.item(panel.list.source_to_row[3]))
    assert isinstance(row, ImageListItem)
    assert row.thumbnail.pixmap() is not None
    panel.close()


def test_thumbnail_queue_loads_newly_visible_pages_after_scrolling(app, tmp_path):
    pages = []
    for index in range(30):
        path = tmp_path / f"page_{index:02}.png"
        Image.new("RGB", (60, 90), (index * 6, 50, 80)).save(path)
        pages.append(Page(path.name, path, 60, 90, "0.1 MB"))
    panel = ImagesPanel(pages, ImageManager())
    panel.resize(315, 420)
    panel.show()
    app.processEvents()
    bar = panel.list.verticalScrollBar()
    bar.setValue(bar.maximum())
    for _ in range(30):
        if 29 in panel._loaded_thumbnails:
            break
        QTest.qWait(30)
    assert 29 in panel._loaded_thumbnails
    assert len(panel._loaded_thumbnails) < len(pages)
    panel.close()


def test_pending_page_filters_and_next_navigation(app, tmp_path):
    pages = []
    for index in range(3):
        path = tmp_path / f"page_{index}.png"
        Image.new("RGB", (40, 70)).save(path)
        pages.append(Page(path.name, path, 40, 70))
    panel = ImagesPanel(pages, ImageManager())
    panel.show()
    panel.set_statuses([
        {"detected": False},
        {"detected": True, "ocr": False, "error": True, "error_message": "OCR: 404"},
        {"detected": True, "ocr": True, "translated": False, "cleaned": False},
    ])
    panel.filter.setCurrentText("Pendiente OCR")
    assert [not panel.list.item(i).isHidden() for i in range(3)] == [False, True, False]
    panel.next_pending.click()
    assert panel.list.currentRow() == 1
    panel.filter.setCurrentText("Con error")
    assert panel.list.item(1).isHidden() is False
    row = panel.list.itemWidget(panel.list.item(1))
    assert "404" in row.status_badges["error"].toolTip()
    panel.filter.setCurrentText("Pendiente traducción")
    panel.next_pending.click()
    assert panel.list.currentRow() == 2
    panel.sort_action.trigger()
    panel.next_pending.click()
    assert panel.list.currentRow() == panel.list.source_to_row[2]
    panel.filter.setCurrentText("Con error")
    panel.next_pending.click()
    assert panel.list.currentRow() == panel.list.source_to_row[1]
    panel.close()


def test_tool_bar_has_five_real_destinations_and_shrinks_to_icons(app):
    nav = ToolNav()
    assert [button.tool_name for button in nav.buttons] == [
        "Procesar", "Guión", "Texto", "SFX", "Capas"]
    selected = []
    nav.tool_changed.connect(selected.append)
    nav.buttons[-1].click()
    assert selected == ["Capas"]
    assert [button.tool_name for button in nav.buttons if button.isChecked()] == ["Capas"]
    wide = nav.sizeHint().width()
    nav.set_icon_only(True)
    assert nav.sizeHint().width() < wide
    assert all(button.accessibleName() and button.toolTip() for button in nav.buttons)
    nav.close()


def test_page_card_shortens_the_name_but_keeps_its_number(app, tmp_path):
    name = "Guerrero del fuego y de las llamas eternas 017.png"
    card = ImageListItem(Page(name, tmp_path / "page.png", 1099, 2465))
    card.show()
    app.processEvents()
    assert "…" in card.name.text() and card.name.text().endswith("017")
    assert "1099 × 2465 px" in card.name.toolTip()
    # The menu is over the picture, so the name has the whole width.
    assert card.thumbnail.geometry().contains(card.more.geometry())
    assert not card.badges.isVisible()  # nothing done yet, nothing to show
    card.set_status({"detected": True, "ocr": True})
    app.processEvents()
    assert card.badges.isVisible()
    for badge in card.status_badges.values():
        assert badge.isHidden() or badge.geometry().right() <= card.badges.width()
    card.close()


def test_pages_are_one_column_or_two_and_a_narrow_window_shrinks_them(app):
    pages = [Page(f"p{index:02}.png", None, 800, 1200) for index in range(24)]
    panel = ImagesPanel(pages, ImageManager())
    panel.resize(panel.width(), 700)
    panel.show()
    app.processEvents()
    lefts = lambda: {panel.list.visualItemRect(panel.list.item(i)).left() for i in range(24)}
    column = panel.width()
    assert len(lefts()) == 1
    assert panel.list.verticalScrollBar().maximum() > 0
    panel.grid_action.trigger()
    app.processEvents()
    assert len(lefts()) == 2
    assert panel.width() > column
    panel.grid_action.trigger()
    panel.set_short(True)
    app.processEvents()
    assert panel.width() < column
    assert len(lefts()) == 1
    panel.close()


def test_layers_scroll_in_compact_workspace_without_row_overlap(app):
    layers = LayersPanel()
    # The real page strip: its height is what leaves the layers short of room.
    workspace = EditorWorkspace(
        ImagesPanel([Page("p.png", None, 800, 1200)], ImageManager()), layers, QWidget(), QLabel("Herramientas"))
    workspace.resize(720, 440)
    workspace.adapt_to_width(720)
    workspace.show()
    workspace.show_panel(workspace.layers_scroll)
    layers.set_image_layers(True, True, {})
    layers.set_regions([{"id": str(i), "x": 2, "y": 3, "width": 80, "height": 40} for i in range(12)])
    app.processEvents()
    scrolls = (workspace.layers_scroll, layers.layers)
    assert any(area.verticalScrollBar().maximum() > 0 for area in scrolls)
    rects = [layers.layers.visualItemRect(layers.layers.item(i)) for i in range(12)]
    assert all(a.bottom() < b.top() for a, b in zip(rects, rects[1:]))
    row = layers.layers.itemWidget(layers.layers.item(0))
    assert row.height() <= rects[0].height()
    assert layers.layers.geometry().bottom() < layers.clean_layer.geometry().top() < layers.original_layer.geometry().top()
    assert layers.original_layer.opacity.isVisibleTo(layers)
    workspace.close()


def test_layers_fit_a_narrow_document_panel(app):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    layers = LayersPanel()
    scroll.setWidget(layers)
    scroll.resize(240, 500)
    scroll.show()
    app.processEvents()
    assert layers.width() <= scroll.viewport().width()
    assert layers.original_layer.eye.geometry().right() <= layers.original_layer.width()
    assert layers.more_button.geometry().right() <= layers.width()
    assert layers.more_actions["rename"].text() == "Renombrar capa…"
    scroll.close()


def test_empty_layers_offer_detection_and_menu_actions_keep_working(app):
    layers = LayersPanel()
    layers.set_image_layers(True, False, {})
    layers.show()
    app.processEvents()
    detected = []
    layers.detect_requested.connect(lambda: detected.append(True))
    assert layers.empty_action.isVisible()
    assert layers.empty_action.isEnabled()
    layers.empty_action.click()
    assert detected == [True]
    duplicated = []
    layers.duplicate_requested.connect(duplicated.append)
    layers.set_regions([{"id": "box", "x": 2, "y": 3, "width": 80, "height": 40}])
    assert layers.empty_state.isHidden()
    assert layers.more_actions["duplicate"].isEnabled()
    layers.more_actions["duplicate"].trigger()
    assert duplicated == [0]
    layers.close()


def test_tool_bar_tracks_the_open_document_tools(app, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with (patch.object(MainWindow, "_offer_recovery"),
          patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models")):
        window = MainWindow()
        window.resize(720, 540)
        window.show()
        app.processEvents()
        active = lambda: next(button.tool_name for button in window.tool_nav.buttons if button.isChecked())
        assert active() == "Procesar"
        assert window.canvas_shell.panel_button.accessibleName()
        window.canvas_shell.panel_button.click()
        assert window.workspace.side.isHidden()
        window.tool_nav._select("Texto")
        assert not window.workspace.side.isHidden()
        assert window.tool_panel.currentWidget() is window.style_panel
        assert active() == "Texto"
        window.tool_nav._select("Capas")
        assert window.workspace.current_panel() is window.workspace.layers_scroll
        assert active() == "Capas"
        window.workspace.show_tools()
        window._sync_tool_from_dock(0)
        assert active() == "Texto"
        window.close()


def test_only_what_is_useful_now_is_on_screen(app):
    pages = [Page(f"p{index:02}.png", None, 800, 1200) for index in range(12)]
    strip = ImagesPanel(pages[:3], ImageManager())
    assert strip.search.isHidden() and strip._filter_row.isHidden()
    strip.filter.setCurrentIndex(1)
    assert not strip._filter_row.isHidden()  # an active filter is always in sight
    strip.filter.setCurrentIndex(0)
    strip.refresh_pages([])
    assert strip.width() == 0  # no chapter, no empty strip
    strip.refresh_pages(pages)
    assert strip.width() > 0
    assert not strip.search.isHidden() and not strip._filter_row.isHidden()
    strip.close()
    layers = LayersPanel()
    layers.set_image_layers(True, False, {})
    assert layers.clean_layer.isHidden() and layers.retouch_section.isHidden()
    layers.set_image_layers(True, True, {}, {}, {"paint": {"locked": True}})
    assert not layers.clean_layer.isHidden()
    assert not layers.retouch_section.isHidden()  # it can still be unlocked
    layers.close()
    effects = TextEffectsPanel()
    effects.set_layer(0, {"stroke_width": 3, "glow_enabled": False})
    effects.more_section.set_expanded(True)
    assert effects.sliders[0].slider.value() == 3
    assert not effects.glow_opacity.isVisibleTo(effects)
    effects.sliders[2].slider.setValue(10)
    assert effects.glow_opacity.isVisibleTo(effects)
    effects.close()


def test_status_details_keep_diagnostics_available_without_crowding_the_strip(app):
    bar = StatusBar()
    bar.resize(720, 38)
    bar.show()
    bar.set_page("canvas_01.png", 1024, 1536, "3 MB")
    bar.set_operation_time("OCR", 1.25)
    app.processEvents()
    assert bar.details.isVisible()
    assert bar.resources.isHidden()
    assert bar.operation.isHidden()
    bar._populate_details_menu()
    labels = [action.text() for action in bar.details_menu.actions()]
    assert any("canvas_01.png · 1024 × 1536 px · 3 MB" in label for label in labels)
    assert any("RAM" in label for label in labels)
    assert any("Última: OCR · 1.25 s" in label for label in labels)
    bar.close()


def test_header_actions_and_progress_banner_stay_functional(app):
    bar = TopBar()
    actions = []
    bar.action_requested.connect(actions.append)
    bar.open_button.menu().actions()[0].trigger()
    bar.save_button.click()
    bar.export_actions["save_current"].trigger()
    bar.focus_button.click()
    assert actions == ["open_folder", "save_project", "save_current", "toggle_focus"]
    progress = TaskProgress()
    progress.start("Cargar capítulo")
    progress.update_progress(48)
    assert progress.bar.value() == 48
    assert not progress.complete_icon.isVisible()
    progress.finish()
    assert progress.complete_icon.isHidden() is False
    assert progress.dismiss.isVisible()
    progress.dismiss.click()
    assert progress.isHidden()
    bar.close()


def test_the_mark_of_the_active_tool_stays_on_its_button_when_the_bar_shrinks(app):
    nav = ToolNav()
    nav.set_tool("Texto")
    nav.show()
    app.processEvents()
    button = next(button for button in nav.buttons if button.tool_name == "Texto")
    for icon_only in (True, False):
        nav.set_icon_only(icon_only)
        nav.adjustSize()
        nav.grab()
        assert nav._thumb.toRect() == button.geometry()
    nav.close()


def test_detecting_has_one_place_at_a_time(app):
    layers = LayersPanel()
    layers.set_image_layers(True, False, {})
    layers.show()
    app.processEvents()
    layers.set_detect_offered(False)
    assert layers.empty_action.isHidden() and layers.empty_label.isVisible()
    layers.set_detect_offered(True)
    assert layers.empty_action.isVisible()
    layers.close()
