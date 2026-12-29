"""The ONNX cleaning engine in its own process; see core/engine_process.py."""
from __future__ import annotations

from pathlib import Path

from core.engine_process import EngineProcess, serve


def _cleaning_process_main(connection, cancel_event, models_root: str) -> None:
    """Own the heavy ONNX sessions for the lifetime of the application."""
    from core.cleaning_manager import CleaningManager

    engine = CleaningManager(Path(models_root))

    def run(request: dict, progress):
        command = str(request["command"])
        args = tuple(request.get("args", ()))
        engine.set_inpaint_model(str(request.get("inpaint_model", "migan")))
        engine.set_aggressiveness(int(request.get("aggressiveness", 90)))
        engine.set_ai_text_mask(bool(request.get("ai_text_mask", True)))
        engine.set_user_mask_folder(request.get("user_mask_folder"))
        engine.set_device_mode(str(request.get("device_mode", "auto")))
        engine.set_resource_profile(str(request.get("resource_profile", "balanced")))
        if command == "warm_up":
            result = engine.warm_up(progress, cancel_event.is_set)
        elif command == "prepare_masks":
            result = engine.prepare_masks(
                args[0], args[1], progress, cancel_event.is_set,
                args[2] if len(args) > 2 else None,
            )
        elif command == "clean_prepared":
            result = engine.clean_prepared(
                args[0], args[1], progress, cancel_event.is_set,
                args[2] if len(args) > 2 else None,
            )
        elif command == "clean":
            result = engine.clean(
                args[0], args[1], progress, cancel_event.is_set,
                args[2] if len(args) > 2 else None,
            )
        elif command == "clean_mask":
            result = engine.clean_mask(*args)
            progress(100)
        elif command == "train_mask":
            result = engine.train_text_mask(args[0], progress, cancel_event.is_set)
        elif command == "unload":
            result = engine.unload_models()
            progress(100)
        else:
            raise ValueError(f"Comando de limpieza desconocido: {command}")
        return result

    serve(connection, run, lambda: {
        "provider_name": engine.provider_name, "runtime_label": engine.runtime_label,
    })


class CleaningProcessManager(EngineProcess):
    """Drop-in public API that executes CleaningManager in one warm process."""

    WORKER = staticmethod(_cleaning_process_main)
    PROCESS_NAME = "KuroPanel-Cleaning-Worker"
    ENGINE = "de limpieza"

    def __init__(self, models_root: Path) -> None:
        super().__init__(models_root)
        self.aggressiveness = 90
        self.ai_text_mask = True
        self.user_mask_folder: str | None = None
        self.inpaint_model = "migan"
        self.provider_name = "Modelo no cargado"

    def _settings(self) -> dict:
        return {
            **super()._settings(),
            "aggressiveness": self.aggressiveness,
            "ai_text_mask": self.ai_text_mask,
            "user_mask_folder": self.user_mask_folder,
            "inpaint_model": self.inpaint_model,
        }

    def _apply_metadata(self, metadata: dict) -> None:
        super()._apply_metadata(metadata)
        self.provider_name = str(metadata.get("provider_name", self.provider_name))

    def set_inpaint_model(self, model: str) -> None:
        from core.model_paths import inpaint_model_name
        name = inpaint_model_name(model)
        if name not in {"migan", "lama", "auto"}:
            raise ValueError(f"Modelo de limpieza desconocido: {model}")
        self.inpaint_model = name

    def set_aggressiveness(self, value: int) -> None:
        self.aggressiveness = max(1, min(100, int(value)))

    def set_ai_text_mask(self, enabled: bool) -> None:
        self.ai_text_mask = bool(enabled)

    def set_user_mask_folder(self, folder) -> None:
        self.user_mask_folder = str(folder) if folder else None

    def train_text_mask(self, samples, progress, cancelled) -> dict:
        return self._call("train_mask", (str(samples),), progress, cancelled)

    def prepare_masks(self, image_path, regions, progress, cancelled, source_states=None) -> dict:
        return self._call("prepare_masks", (image_path, regions, source_states), progress, cancelled)

    def clean_prepared(self, image_path, plan, progress, cancelled, source_states=None) -> dict:
        return self._call("clean_prepared", (image_path, plan, source_states), progress, cancelled)

    def clean(self, image_path, regions, progress, cancelled, source_states=None) -> dict:
        return self._call("clean", (image_path, regions, source_states), progress, cancelled)

    def clean_mask(self, rgb, mask) -> object:
        return self._call("clean_mask", (rgb, mask), lambda _value: None, lambda: False)
