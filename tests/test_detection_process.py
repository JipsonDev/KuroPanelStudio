"""YOLO works in another process: loading it never stops the window."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from core.chapter_detection import detect_chapter
from core.detection_process_manager import DetectionProcessManager
from core.engine_process import EngineProcess, serve
from core.project_manager import Page
from core.project_io import page_key


def fake_detector(connection, cancel_event, models_root):
    def run(request, progress):
        command, args = request["command"], request["args"]
        if command == "detect":
            progress(50)
            if args[0].name == "falla.png":
                raise ValueError("imagen ilegible")
            if args[0].name == "cierre.png":
                import os
                os._exit(3)
            result = [{"x": 1, "states": args[1], "threads": request["onnx_threads"],
                       "device": request["device_mode"]}]
        else:
            result = "GPU"
        return result
    serve(connection, run, lambda: {"runtime_label": "GPU", "device": "cuda", "loaded": True})


@pytest.fixture
def detector(tmp_path, monkeypatch):
    monkeypatch.setattr(DetectionProcessManager, "WORKER", staticmethod(fake_detector))
    manager = DetectionProcessManager(tmp_path)
    manager.set_resource_policy(SimpleNamespace(name="high", onnx_threads=5))
    manager.set_device_mode("gpu")
    yield manager
    manager.close()
    assert not manager.is_running


def never():
    return False


def test_detection_goes_through_the_process_with_its_settings(detector):
    assert not detector.is_loaded and not detector.unload()
    seen = []
    assert detector.detect(Path("1.png"), seen.append, never, {"capa": {"visible": True}}) == [
        {"x": 1, "states": {"capa": {"visible": True}}, "threads": 5, "device": "gpu"}]
    assert seen == [50]
    assert detector.is_loaded and detector.device == "cuda" and detector.runtime_label == "GPU"
    assert detector.unload() and not detector.is_loaded and not detector.is_running
    assert detector.detect(Path("1.png"), seen.append, never)


def test_a_chapter_uses_it_as_any_detector(detector):
    pages = [Page(name, Path(name)) for name in ("1.png", "2.png")]
    found = detect_chapter(detector, pages, {}, lambda *_: None, never)
    assert set(found) == {page_key(page) for page in pages}


def test_an_error_keeps_the_process_and_a_crash_starts_another(detector):
    with pytest.raises(RuntimeError, match="imagen ilegible"):
        detector.detect(Path("falla.png"), lambda _: None, never)
    assert detector.is_loaded  # it loads before reading the image
    first = detector._process.pid
    assert detector.detect(Path("1.png"), lambda _: None, never) and detector._process.pid == first
    with pytest.raises(RuntimeError, match="detección"):
        detector.detect(Path("cierre.png"), lambda _: None, never)
    assert not detector.is_loaded
    assert detector.detect(Path("1.png"), lambda _: None, never)


def test_the_real_process_reports_what_it_could_not_do(tmp_path):
    manager = DetectionProcessManager(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="ya no existe"):
            manager.detect(tmp_path / "nada.png", lambda _: None, never)
        assert isinstance(manager, EngineProcess) and manager.is_running
    finally:
        manager.close()


@pytest.mark.skipif(not Path("Models/yolo").exists() and not Path("models/yolo").exists(), reason="sin modelos")
def test_the_same_boxes_as_in_the_window_process(tmp_path):
    from core.detection_manager import DetectionManager
    root = Path("Models") if Path("Models").exists() else Path("models")
    page = tmp_path / "1.png"
    Image.new("RGB", (800, 1200), "white").save(page)
    manager = DetectionProcessManager(root)
    manager.set_device_mode("cpu")
    local = DetectionManager(root)
    local.set_device_mode("cpu")
    try:
        assert manager.detect(page, lambda _: None, never) == local.detect(page, lambda _: None, never)
    finally:
        manager.close()
