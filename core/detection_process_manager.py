"""YOLO in its own process; see core/engine_process.py."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from core.engine_process import EngineProcess, serve


def _detection_process_main(connection, cancel_event, models_root: str) -> None:
    from core.detection_manager import DetectionManager
    from core.performance_manager import configure_native_threads

    engine = DetectionManager(Path(models_root))

    def run(request: dict, progress):
        command = str(request["command"])
        args = tuple(request.get("args", ()))
        if request.get("physical_cores"):
            configure_native_threads(SimpleNamespace(physical_cores=request["physical_cores"]))
        engine.set_resource_policy(SimpleNamespace(
            name=str(request.get("resource_profile", "balanced")),
            onnx_threads=int(request.get("onnx_threads") or engine.cpu_threads),
        ))
        engine.set_device_mode(str(request.get("device_mode", "auto")))
        if command == "warm_up":
            result = engine.warm_up(progress, cancel_event.is_set)
        elif command == "detect":
            result = engine.detect(args[0], progress, cancel_event.is_set, args[1])
        else:
            raise ValueError(f"Comando de detección desconocido: {command}")
        return result

    serve(connection, run, lambda: {
        "runtime_label": engine.runtime_label, "device": engine._device, "loaded": engine.is_loaded,
    })


class DetectionProcessManager(EngineProcess):
    """The part of DetectionManager that the window uses."""

    WORKER = staticmethod(_detection_process_main)
    PROCESS_NAME = "KuroPanel-Detection-Worker"
    ENGINE = "de detección"

    def __init__(self, models_root: Path) -> None:
        super().__init__(models_root)
        self.device = "cpu"
        self._loaded = False
        self._onnx_threads = self._physical_cores = 0

    def set_resource_policy(self, policy) -> None:
        super().set_resource_policy(policy)
        self._onnx_threads = int(getattr(policy, "onnx_threads", 0))
        self._physical_cores = int(getattr(policy, "physical_cores", 0))

    def _settings(self) -> dict:
        return {**super()._settings(), "onnx_threads": self._onnx_threads,
                "physical_cores": self._physical_cores}

    def _apply_metadata(self, metadata: dict) -> None:
        super()._apply_metadata(metadata)
        self.device = str(metadata.get("device", self.device))
        self._loaded = bool(metadata.get("loaded", self._loaded))

    @property
    def is_loaded(self) -> bool:
        return self._loaded and self.is_running

    def unload(self) -> bool:
        """End the process: DirectML does not survive replacing its session."""
        was_loaded = self.is_loaded
        if was_loaded:
            with self._command_lock:
                self.close()
            self._loaded = False
            self.runtime_label = "Modelo descargado"
        return was_loaded

    def detect(self, image_path, progress, cancelled, source_states=None) -> list[dict]:
        if cancelled():
            return []
        return self._call("detect", (Path(image_path), source_states), progress, cancelled)
