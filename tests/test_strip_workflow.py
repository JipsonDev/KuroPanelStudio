"""The chapter overview, manual marks and export share project coordinates."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from PySide6.QtWidgets import QApplication

from core.project_manager import Page
from core.watermark_manager import normalized_watermark
from ui.main_window import MainWindow
from test_strip_view import app_wait


def test_watermark_summary_explains_saved_positions_that_override_automatic_layout():
    from ui.watermark_dialog import WatermarkDialog
    app = QApplication.instance() or QApplication([])
    dialog = WatermarkDialog(dict(page_positions={"a.png": [[1, 2], [3, 4]], "b.png": [[5, 6]]}))
    dialog.set_preview_info((800, 1000), dict(page_positions={"a.png": [[1, 2], [3, 4]], "b.png": [[5, 6]]}), 4)
    assert "3" in dialog.plan_summary.text()
    assert "manual" in dialog.plan_summary.text()
    assert "Redistribuir" in dialog.plan_summary.text()
    dialog.close()


def test_main_window_strip_edits_pages_in_place_and_exports(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    pages = []
    for i in range(3):
        path = tmp_path / f"{i}.png"
        Image.new("RGB", (800, 1000), "white").save(path)
        pages.append(Page(path.name, path, 800, 1000))
    stream = BytesIO()
    Image.new("RGBA", (100, 50), "red").save(stream, "PNG")
    with (patch.object(MainWindow, "_offer_recovery"),
          patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models"),
          patch.object(MainWindow, "_check_for_updates")):
        window = MainWindow()
        window.resize(1280, 800)
        window.show()
        window.project.pages = pages
        window.images_panel.refresh_pages(pages)
        window._set_page(0)
        app_wait(app, lambda: window._displayed_page_path == pages[0].path)
        window.watermark_settings = normalized_watermark(dict(
            png_bytes=stream.getvalue(), repeat=True, repeat_count=2, auto_count=False,
            minimum_gap=100, size_mode="pixels", width_px=100, opacity=100,
            enabled_pages=[page.name for page in pages]))
        canvas = window.canvas_shell.canvas
        window.canvas_shell.strip_button.click()
        # The strip is the normal editor: same canvas, every panel enabled.
        assert canvas.strip_enabled
        assert window.canvas_shell.stage_layout.currentWidget() is canvas
        assert not canvas._pixmap_item.pixmap().isNull()
        assert window.tool_panel.isEnabled() and window.layers.isEnabled()
        assert "Tira" in window.canvas_shell.page_label.text()
        # The next page is composed in the background and shown below.
        next_key = str(pages[1].path)
        app_wait(app, lambda: next_key in canvas._strip_previews and next_key not in canvas._strip_stale)
        # Page actions no longer leave the strip.
        window._handle_action("toggle_focus")
        window._toggle_brush_mode("mask")
        window._toggle_brush_mode("mask")
        assert window.canvas_shell.strip_button.isChecked() and canvas.strip_enabled
        # Edit page 0 in place.
        from PySide6.QtCore import QRectF
        item = canvas._new_region(QRectF(100, 100, 200, 120))
        item._commit_geometry()
        app.processEvents()
        assert len(window.page_regions[str(pages[0].path)]) == 1
        # Scrolling down onto the next page makes it the editable page.
        canvas.centerOn(400, 1000 + 300)
        app_wait(app, lambda: window.project.active_index == 1)
        app_wait(app, lambda: window._displayed_page_path == pages[1].path)
        assert canvas.strip_enabled and canvas.strip_active == 1
        center = canvas.mapToScene(canvas.viewport().rect().center())
        assert 250 <= center.y() <= 350
        # The page we left keeps its edits visible as a neighbour above.
        assert 0 in canvas._strip_rects
        output = tmp_path / "combined.png"
        monkeypatch.setattr("ui.main_window.QFileDialog.getSaveFileName", lambda *_: (str(output), "PNG"))
        # Replace scheduling only: use the actual snapshot, compositor and PNG writer.
        window._start_task = lambda work, *_args, **_kw: work(lambda _: None, lambda: False)
        window.save_strip()
        with Image.open(output) as image:
            assert image.size == (800, 3000)
        window.canvas_shell.strip_button.click()
        assert not canvas.strip_enabled
        assert window.project.active_index == 1
        assert canvas.scene.sceneRect() == canvas._image_scene_rect()
        window.watermark_settings["page_positions"] = {"0.png": [[20, 20]], "1.png": [[20, 40]]}
        window.open_watermark_editor()
        window.watermark_dialog.recommended_button.click()
        assert window.watermark_settings["page_positions"] == {}
        assert window.watermark_settings["auto_count_limit"] == 24
        assert window.watermark_settings["enabled_pages"] == ["0.png", "1.png", "2.png"]
        window.watermark_dialog.close()
        window.close()
        from core.settings_manager import SettingsManager
        saved = SettingsManager(window.settings.path).data["watermark"]
        assert saved["auto_count_limit"] == 24 and saved["interval_px"] == 7000
        assert not window._memory_pressure_timer.isActive()
        assert not window._model_idle_timer.isActive()
