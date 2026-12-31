"""Tiled, lazy YOLO inference for very long manhua pages."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from collections.abc import Callable
import os
import threading
from time import monotonic

import numpy as np
from PIL import Image

from core.channel_ops import channels_max
from core.model_paths import ModelPaths
from core.performance_manager import (
    RecentValue, adaptive_gpu_batch, cuda_memory_mb, normalize_device_mode, one_run_at_a_time,
    preload_onnx_cuda, register_cuda_dll_directories,
)
from core.psd_manager import load_source_image, state_signature


class _OnnxTextDetector:
    """Batched YOLO12 runtime using the same weights as the reference editor.

    The source model is ``yolo12s_animetext.pt``.  Its ONNX export keeps the
    executable small and, unlike the old wrapper, accepts several page strips
    in one GPU call.  Input arrays here originate in PIL and are already RGB;
    reversing them produced BGR tensors and missed coloured text.
    """

    def __init__(self, path: Path, device_mode: str, threads: int) -> None:
        import cv2
        import onnxruntime as ort

        capi = Path(ort.__file__).resolve().parent / "capi"
        register_cuda_dll_directories(capi)
        # Registering a directory is not enough on Windows: ORT may create the
        # session before delayed cuBLAS/cuDNN dependencies are resolved and
        # silently fall back to CPU. Preload them before choosing providers.
        preload_onnx_cuda(ort, capi)
        available = set(ort.get_available_providers())
        use_cuda = device_mode != "cpu" and "CUDAExecutionProvider" in available
        use_dml = device_mode != "cpu" and "DmlExecutionProvider" in available
        if device_mode == "gpu" and not (use_cuda or use_dml):
            raise RuntimeError("El modo GPU está activo, pero ni CUDA ni DirectML están disponibles para YOLO ONNX.")
        cuda_opt = (
            "CUDAExecutionProvider",
            {
                "device_id": 0,
                "arena_extend_strategy": "kSameAsRequested",
                "cudnn_conv_algo_search": "HEURISTIC",
                "do_copy_in_default_stream": True,
            },
        )
        dml_opt = ("DmlExecutionProvider", {"device_id": 0, "enable_dynamic_graph_fusion": "1"})
        providers = (
            [cuda_opt, "CPUExecutionProvider"]
            if use_cuda
            else [dml_opt, "CPUExecutionProvider"]
            if use_dml
            else ["CPUExecutionProvider"]
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, int(threads))
        options.inter_op_num_threads = 1
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if use_dml and not use_cuda:
            options.enable_mem_pattern = False
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.session = one_run_at_a_time(ort.InferenceSession(
            str(path), sess_options=options, providers=providers))
        model_input = self.session.get_inputs()[0]
        self.input_name = model_input.name
        shape = getattr(model_input, "shape", [None, 3, 640, 640])
        self.batch_size = shape[0] if isinstance(shape[0], int) and shape[0] > 0 else None
        # Ultralytics' default inference size used by the reference editor.
        self.size = 640
        self.input_height = shape[2] if isinstance(shape[2], int) and shape[2] > 0 else self.size
        self.input_width = shape[3] if isinstance(shape[3], int) and shape[3] > 0 else self.size
        self.cv2 = cv2
        self.provider = self.session.get_providers()[0]
        self.uses_cuda = self.provider in {"CUDAExecutionProvider", "DmlExecutionProvider"}
        if device_mode == "gpu" and not self.uses_cuda:
            raise RuntimeError("YOLO no pudo inicializar la GPU; selecciona CPU o Automático.")

    def predict_boxes(self, images: list[np.ndarray], confidence: float, iou: float) -> list[list[tuple[np.ndarray, float]]]:
        if not images:
            return []
        batch_size = getattr(self, "batch_size", None)
        if batch_size and len(images) > batch_size:
            return [boxes for start in range(0, len(images), batch_size)
                    for boxes in self.predict_boxes(images[start:start + batch_size], confidence, iou)]
        input_h = getattr(self, "input_height", self.size)
        input_w = getattr(self, "input_width", self.size)
        tensor = np.full((batch_size or len(images), 3, input_h, input_w), 114.0, dtype=np.float32)
        transforms: list[tuple[int, int, float, int, int]] = []
        for index, image in enumerate(images):
            height, width = image.shape[:2]
            scale = min(input_w / max(1, width), input_h / max(1, height))
            resized_w, resized_h = max(1, round(width * scale)), max(1, round(height * scale))
            resized = self.cv2.resize(image, (resized_w, resized_h), interpolation=self.cv2.INTER_LINEAR)
            left = (input_w - resized_w) // 2
            top = (input_h - resized_h) // 2
            tensor[index, :, top:top + resized_h, left:left + resized_w] = resized.transpose(2, 0, 1)
            transforms.append((height, width, scale, left, top))

        tensor *= 1.0 / 255.0
        raw_batch = np.asarray(self.session.run(None, {self.input_name: tensor})[0])
        outputs: list[list[tuple[np.ndarray, float]]] = []
        for prediction, (height, width, scale, left, top) in zip(raw_batch, transforms):
            if prediction.shape[0] <= 8:
                prediction = prediction.T
            scores = prediction[:, 4]
            keep = (scores >= float(confidence)) & np.isfinite(prediction).all(axis=1)
            keep &= (prediction[:, 2] > 0) & (prediction[:, 3] > 0)
            prediction, scores = prediction[keep], scores[keep]
            if not len(prediction):
                outputs.append([])
                continue
            xywh = prediction[:, :4]
            boxes = np.column_stack((
                xywh[:, 0] - xywh[:, 2] / 2,
                xywh[:, 1] - xywh[:, 3] / 2,
                xywh[:, 0] + xywh[:, 2] / 2,
                xywh[:, 1] + xywh[:, 3] / 2,
            ))
            selected = self._nms(boxes, scores, iou)
            detected = []
            for index in selected:
                box = boxes[index].copy()
                box[[0, 2]] = (box[[0, 2]] - left) / scale
                box[[1, 3]] = (box[[1, 3]] - top) / scale
                box[[0, 2]] = np.clip(box[[0, 2]], 0, width)
                box[[1, 3]] = np.clip(box[[1, 3]], 0, height)
                if box[2] > box[0] and box[3] > box[1]:
                    detected.append((box, float(scores[index])))
            outputs.append(detected)
        return outputs

    @staticmethod
    def _nms(boxes: np.ndarray, scores: np.ndarray, threshold: float) -> list[int]:
        order = scores.argsort()[::-1]
        selected: list[int] = []
        areas = np.maximum(0, boxes[:, 2] - boxes[:, 0]) * np.maximum(0, boxes[:, 3] - boxes[:, 1])
        while order.size:
            current = int(order[0]); selected.append(current)
            if order.size == 1:
                break
            remaining = order[1:]
            xx1 = np.maximum(boxes[current, 0], boxes[remaining, 0])
            yy1 = np.maximum(boxes[current, 1], boxes[remaining, 1])
            xx2 = np.minimum(boxes[current, 2], boxes[remaining, 2])
            yy2 = np.minimum(boxes[current, 3], boxes[remaining, 3])
            intersection = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
            union = areas[current] + areas[remaining] - intersection
            order = remaining[np.where(intersection / np.maximum(union, 1e-6) <= threshold)[0]]
        return selected


@dataclass
class TextRegion:
    x: int
    y: int
    width: int
    height: int
    confidence: float
    label: str = "text"

    def to_dict(self) -> dict:
        return asdict(self)


class DetectionManager:
    """Loads YOLO only when it is first used and processes pages in strips."""

    def __init__(self, models_root: Path, confidence: float = 0.25, tile_height: int = 2000, tile_overlap: int = 300) -> None:
        self.paths = ModelPaths(models_root)
        self._gpu_memory: RecentValue = RecentValue()
        self.confidence = confidence
        self.tile_height = tile_height
        self.tile_overlap = tile_overlap
        self._model = None
        self._model_lock = threading.RLock()
        self._device = "cpu"
        self.runtime_label = "CPU"
        self._warmed = False
        self.device_mode = "auto"
        self._loaded_mode = ""
        self.last_used = monotonic()
        self.resource_profile = "balanced"
        self.cpu_threads = max(1, min(3, (os.cpu_count() or 2) // 2))
        self._result_cache: dict[tuple, tuple[dict, ...]] = {}
        self._cache_limit = 32

    def set_resource_policy(self, policy) -> None:
        self.resource_profile = str(getattr(policy, "name", "balanced"))
        self.cpu_threads = max(1, int(getattr(policy, "onnx_threads", self.cpu_threads)))
        # Keep the geometry used by the trained model stable on every machine.
        # Resource profiles vary batch size/threads, not detector semantics.
        self.tile_height, self.tile_overlap = 2000, 300

    def set_device_mode(self, mode: str) -> None:
        normalized = normalize_device_mode(mode)
        if normalized != self.device_mode:
            self.device_mode = normalized
            self._warmed = False

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def unload(self) -> bool:
        """Release YOLO weights and CUDA allocations while retaining results."""
        with self._model_lock:
            had_model = self._model is not None
            self._model = None
            self._warmed = False
            self._loaded_mode = ""
        if had_model:
            # No gc.collect(): this runs in a worker, and see ui/collector.py.
            try:
                import torch
                if hasattr(torch, "cuda") and torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except (ImportError, RuntimeError, AttributeError):
                pass
        self.runtime_label = "Modelo descargado"
        return had_model

    def clear_cache(self) -> None:
        """Forget detections while retaining the already loaded network."""
        self._result_cache.clear()

    def _load_model(self):
        if self._model is not None and self._loaded_mode != self.device_mode:
            self.unload()
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    if self.paths.yolo_onnx.is_file():
                        self._model = _OnnxTextDetector(
                            self.paths.yolo_onnx, self.device_mode, self.cpu_threads,
                        )
                        self._device = "cuda" if self._model.uses_cuda else "cpu"
                        backend = "DirectML" if self._model.provider == "DmlExecutionProvider" else "CUDA"
                        self.runtime_label = f"GPU · ONNX {backend}" if self._model.uses_cuda else f"CPU · ONNX · {self.cpu_threads} núcleos"
                        self._loaded_mode = self.device_mode
                        self.last_used = monotonic()
                        return self._model
                    import torch
                    from ultralytics import YOLO
                    cuda_available = bool(torch.cuda.is_available())
                    if self.device_mode == "gpu" and not cuda_available:
                        raise RuntimeError("El modo GPU está activo, pero CUDA no está disponible para YOLO.")
                    if self.device_mode != "cpu" and cuda_available:
                        self._device = "0"
                        self.runtime_label = f"GPU · {torch.cuda.get_device_name(0)}"
                    else:
                        physical_cores = max(1, (os.cpu_count() or 2) // 2)
                        try:
                            import psutil
                            physical_cores = psutil.cpu_count(logical=False) or physical_cores
                        except ImportError:
                            pass
                        physical_cores = max(1, min(physical_cores, self.cpu_threads))
                        torch.set_num_threads(physical_cores)
                        self._device = "cpu"
                        self.runtime_label = f"CPU · {physical_cores} núcleos"
                    self._model = YOLO(str(self.paths.validate("yolo")))
                    self._loaded_mode = self.device_mode
                    self.last_used = monotonic()
        return self._model

    def warm_up(
        self,
        progress: Callable[[int], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> str:
        progress = progress or (lambda _value: None)
        cancelled = cancelled or (lambda: False)
        if self._warmed:
            progress(100)
            return self.runtime_label
        progress(10)
        model = self._load_model()
        progress(55)
        if cancelled():
            return self.runtime_label
        # Ultralytics/PyTorch initialize CUDA kernels on the first prediction,
        # not while reading weights. Pay that cost during background warm-up.
        if isinstance(model, _OnnxTextDetector):
            model.predict_boxes([np.zeros((640, 640, 3), dtype=np.uint8)], self.confidence, 0.70)
        else:
            model.predict(
                np.zeros((640, 640, 3), dtype=np.uint8),
                conf=self.confidence,
                verbose=False,
                device=self._device,
                half=self._device != "cpu",
            )
        self._warmed = True
        self.last_used = monotonic()
        progress(100)
        return self.runtime_label

    def detect(
        self, image_path: Path, progress: Callable[[int], None], cancelled: Callable[[], bool],
        source_states: dict[str, dict] | None = None,
    ) -> list[dict]:
        if cancelled():
            return []
        if not image_path.exists():
            raise FileNotFoundError("La imagen activa ya no existe.")
        stat = image_path.stat()
        cache_key = (
            str(image_path.resolve()).casefold(), int(stat.st_mtime_ns), int(stat.st_size),
            state_signature(source_states), round(float(self.confidence), 4),
            int(self.tile_height), int(self.tile_overlap), self.ALGORITHM,
        )
        cached = self._result_cache.get(cache_key)
        if cached is not None:
            self.last_used = monotonic()
            progress(100)
            return [dict(region) for region in cached]
        model = self._load_model()
        regions: list[TextRegion] = []
        cut_by_seam: set[int] = set()
        recovery_windows: dict[tuple[int, ...], tuple[int, ...]] = {}
        from concurrent.futures import ThreadPoolExecutor
        from core.balloon_geometry import closed_balloon_text_candidates
        with load_source_image(image_path, source_states) as image, \
                ThreadPoolExecutor(max_workers=1) as geometry_pool:
            width, height = image.size
            starts = self._tile_starts(height, self.tile_height, self.tile_overlap)
            memory = self._gpu_memory.get(cuda_memory_mb) if self._device != "cpu" else None
            if isinstance(model, _OnnxTextDetector):
                if memory:
                    batch_limit = adaptive_gpu_batch(memory[0])[0]
                else:
                    batch_limit = {"low": 1, "balanced": 2, "high": 4}.get(self.resource_profile, 2)
            else:
                batch_limit = adaptive_gpu_batch(memory[0] if memory else None)[0] if memory else 1
            if isinstance(model, _OnnxTextDetector) and getattr(model, "batch_size", None):
                batch_limit = model.batch_size
            for offset in range(0, len(starts), batch_limit):
                if cancelled():
                    return []
                batch_starts = starts[offset:offset + batch_limit]
                strips = [
                    np.asarray(image.crop((0, top, width, min(height, top + self.tile_height))))
                    for top in batch_starts
                ]
                # Balloon geometry is pure OpenCV work that releases the GIL;
                # compute it while the network runs instead of afterwards.
                geometry = [geometry_pool.submit(closed_balloon_text_candidates, strip) for strip in strips]
                if isinstance(model, _OnnxTextDetector):
                    # Ultralytics first performs per-tile NMS at its default
                    # IoU 0.70.  Cross-tile suppression is applied below.
                    predictions = model.predict_boxes(strips, min(self.confidence, self.WEAK_CONFIDENCE), 0.70)
                    for top, strip, boxes in zip(batch_starts, strips, predictions):
                        for box, score in boxes:
                            x1, y1, x2, y2 = (int(value) for value in box)
                            candidate = TextRegion(x1, y1 + top, x2 - x1, y2 - y1, float(score))
                            if score < self.confidence and not self._weak_text_evidence(image, candidate):
                                continue
                            regions.append(candidate)
                            if ((top > 0 and y1 <= 2)
                                    or (top + strip.shape[0] < height and y2 >= strip.shape[0] - 2)):
                                cut_by_seam.add(id(regions[-1]))
                else:
                    predictions = model.predict(
                        # Ultralytics accepts OpenCV-style BGR numpy arrays.
                        [np.ascontiguousarray(strip[:, :, ::-1]) for strip in strips],
                        conf=min(self.confidence, self.WEAK_CONFIDENCE),
                        iou=0.35,
                        verbose=False,
                        device=self._device,
                        half=self._device != "cpu",
                    )
                    for top, result in zip(batch_starts, predictions):
                        if result.boxes is not None:
                            for box, score in zip(result.boxes.xyxy.cpu().numpy(), result.boxes.conf.cpu().numpy()):
                                x1, y1, x2, y2 = (int(value) for value in box)
                                candidate = TextRegion(x1, y1 + top, x2 - x1, y2 - y1, float(score))
                                if score < self.confidence and not self._weak_text_evidence(image, candidate):
                                    continue
                                regions.append(candidate)
                for top, candidates in zip(batch_starts, geometry):
                    for bx, by, bw, bh, tx, ty, tw, th in candidates.result():
                        ty += top
                        # A partially found line must not hide the rest of its
                        # balloon. Require coverage of the full ink rectangle.
                        covered = any(
                            max(0, min(r.x + r.width, tx + tw) - max(r.x, tx))
                            * max(0, min(r.y + r.height, ty + th) - max(r.y, ty))
                            >= tw * th * .7 for r in regions
                        )
                        if covered:
                            continue
                        bounds = (max(0, bx - 16), max(0, top + by - 16),
                                  min(width, bx + bw + 16), min(height, top + by + bh + 16))
                        # Overlapping strips can propose the same balloon.
                        identity = (round((tx + tw / 2) / 16), round((ty + th / 2) / 16))
                        recovery_windows[identity] = (*bounds, tx, ty, tw, th)
                progress(int(min(len(starts), offset + len(batch_starts)) * 90 / len(starts)))
            regions.extend(self._recover_balloon_text(
                model, image, list(recovery_windows.values()), batch_limit, progress, cancelled,
            ))
            self.last_used = monotonic()
            if cancelled():
                return []
            # A cropped single balloon may legitimately cover >15% of the
            # image. Keep such detections only with supporting balloon geometry.
            page_area = max(1, width * height)
            regions = [item for item in regions if item.width > 0 and item.height > 0]
            kept, doubted = [], []
            for item in regions:
                (kept if ((item.width * item.height) / page_area <= 0.15
                          or self._shared_balloon(image, item, item) is True
                          or self._supported_text_block(image, item, regions)
                          or self._lettering_evidence(image, item)) else doubted).append(item)
            regions = self._settle_large_blocks(model, image, kept, doubted, batch_limit, cancelled)
            regions = self._add_small_lettering(model, image, regions, batch_limit, cancelled)
            if cancelled():
                return []
            regions = self._drop_seam_fragments(regions, cut_by_seam)
            regions = self._deduplicate(regions)
            regions = self._merge_same_balloon_lines(regions, image, cancelled)
        if cancelled():
            return []
        result = tuple(region.to_dict() for region in regions)
        self._result_cache[cache_key] = result
        while len(self._result_cache) > self._cache_limit:
            self._result_cache.pop(next(iter(self._result_cache)))
        return [dict(region) for region in result]

    @staticmethod
    def _supported_text_block(image, candidate, regions):
        """Keep a large block confirmed by aligned lines on a flat background.

        A balloon cut by a page/crop edge has no closed contour. Rejecting its
        whole block used to leave only some individual lines, omitting the last
        line. Require three independent line predictions as supporting evidence.
        """
        area = candidate.width * candidate.height
        if candidate.confidence < .65 or area > image.width * image.height * .45:
            return False
        lines = []
        for region in regions:
            if region is candidate or region.width * region.height > area * .3:
                continue
            intersection = max(0, min(candidate.x + candidate.width, region.x + region.width) - max(candidate.x, region.x)) * max(0, min(candidate.y + candidate.height, region.y + region.height) - max(candidate.y, region.y))
            if (intersection >= region.width * region.height * .9
                    and abs(region.x + region.width / 2 - candidate.x - candidate.width / 2) <= candidate.width * .15):
                lines.append(region)
        lines = sorted(DetectionManager._deduplicate(lines), key=lambda r: r.y)
        if len(lines) < 3:
            return False
        if (sum(line.width * line.height for line in lines) < area * .12
                or max(line.width for line in lines) < candidate.width * .25
                or lines[-1].y + lines[-1].height - lines[0].y < candidate.height * .2):
            return False
        if any(b.y - a.y - a.height > max(a.height, b.height) * 1.5 for a, b in zip(lines, lines[1:])):
            return False
        crop = np.asarray(image.crop((candidate.x, candidate.y, candidate.x + candidate.width,
                                      candidate.y + candidate.height)).convert("RGB"))
        background = np.median(crop.reshape(-1, 3), axis=0)
        return bool(np.mean(channels_max(np.abs(crop.astype(np.float32) - background)) <= 10) >= .65)

    @staticmethod
    def _drop_seam_fragments(regions: list[TextRegion], cut_by_seam: set[int]) -> list[TextRegion]:
        """Prefer the complete box when a strip edge cut the same text in another strip.

        The cut half often scores higher than the complete block seen by the
        overlapping strip, and confidence-ordered suppression then kept the
        half: the first or last lines of a paragraph were left outside the box.
        """
        if not cut_by_seam:
            return regions
        whole = [region for region in regions if id(region) not in cut_by_seam]
        kept = list(whole)
        for region in regions:
            if id(region) not in cut_by_seam:
                continue
            area = region.width * region.height
            covered = any(
                max(0, min(region.x + region.width, other.x + other.width) - max(region.x, other.x))
                * max(0, min(region.y + region.height, other.y + other.height) - max(region.y, other.y))
                >= area * .75
                and other.width * other.height <= area * 4
                for other in whole
            )
            if not covered:
                kept.append(region)
        return kept

    # Below the normal threshold YOLO still finds narration boxes, spiky
    # balloons and sound effects, mixed with artwork and watermarks. Those
    # weaker boxes are kept only with evidence of their own (chapter 185:
    # two text blocks and one SFX recovered, both watermarks still ignored).
    WEAK_CONFIDENCE = 0.15

    @classmethod
    def _weak_text_evidence(cls, image, candidate) -> bool:
        if cls._lettering_evidence(image, candidate):
            return True
        return min(candidate.width, candidate.height) >= 64 and cls._outlined_lettering(image, candidate)

    @staticmethod
    def _outlined_lettering(image, candidate) -> bool:
        """A sound effect: one saturated fill colour bordered by a white outline."""
        from core.balloon_classifier import is_sound_effect
        return is_sound_effect(np.asarray(image.crop((
            candidate.x, candidate.y, candidate.x + candidate.width, candidate.y + candidate.height,
        )).convert("RGB")))

    @staticmethod
    def _lettering_evidence(image, candidate) -> bool:
        """Keep a large block whose own pixels are lettering on a flat ground.

        A single cropped balloon, a narration page or a balloon cut by the
        image edge has neither a closed contour nor three separate line
        predictions, so the block used to be discarded and the page was left
        without boxes. Artwork fails here: its ground is not flat, or its ink
        is long line art instead of many glyph-sized pieces.
        """
        import cv2
        page_area = max(1, image.width * image.height)
        if candidate.width * candidate.height > page_area * .6:
            return False
        crop = np.asarray(image.crop((
            candidate.x, candidate.y, candidate.x + candidate.width, candidate.y + candidate.height,
        )).convert("RGB"))
        height, width = crop.shape[:2]
        if min(height, width) < 24:
            return False
        scale = 480 / max(height, width)
        if scale < 1:
            crop = cv2.resize(crop, (max(1, round(width * scale)), max(1, round(height * scale))),
                              interpolation=cv2.INTER_AREA)
            height, width = crop.shape[:2]
        background = np.median(crop.reshape(-1, 3), axis=0)
        difference = channels_max(np.abs(crop.astype(np.int16) - background))
        if np.mean(difference <= 12) < .55:
            return False
        ink = (difference > 60).astype(np.uint8)
        ink_pixels = int(np.count_nonzero(ink))
        if not .02 <= ink_pixels / (height * width) <= .40:
            return False
        count, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        limit = max(8, min(height, width) * .35)
        glyphs = [
            (int(y), int(h), int(area)) for _, y, w, h, area in stats[1:]
            if area >= 4 and max(w, h) <= limit
        ]
        return len(glyphs) >= 6 and sum(area for _, _, area in glyphs) >= ink_pixels * .75

    # Part of the cache key: results of an older way of detecting are not reused.
    ALGORITHM = 3
    # A strip this tall keeps 14 px lettering readable once reduced to 640 px.
    FINE_TILE, FINE_OVERLAP = 1280, 300

    def _predict(self, model, crops, confidence):
        """Boxes and scores for each RGB crop, whichever runtime is loaded."""
        if isinstance(model, _OnnxTextDetector):
            return model.predict_boxes(crops, confidence, .70)
        results = model.predict(
            [np.ascontiguousarray(crop[:, :, ::-1]) for crop in crops],
            conf=confidence, iou=.35, verbose=False, device=self._device,
            half=self._device != "cpu",
        )
        return [
            list(zip(result.boxes.xyxy.cpu().numpy(), result.boxes.conf.cpu().numpy()))
            if result.boxes is not None else [] for result in results
        ]

    @staticmethod
    def _overlap(a: TextRegion, b: TextRegion) -> int:
        return (max(0, min(a.x + a.width, b.x + b.width) - max(a.x, b.x))
                * max(0, min(a.y + a.height, b.y + b.height) - max(a.y, b.y)))

    def _settle_large_blocks(self, model, image, kept, doubted, batch_limit, cancelled):
        """Look again, at its own scale, at a confident block too large to trust.

        A title, a logo or a balloon cut by the page edge covers more than 15 %
        of the strip and has no closed contour, so the block was dropped and
        only a stray line of it survived. Its own crop either shows the lines,
        which are kept, or confirms a single block, which is kept whole.
        """
        page_area = image.width * image.height
        doubted = [block for block in doubted
                   if block.confidence >= .5 and block.width * block.height <= page_area * .6]
        regions = list(kept)
        for offset in range(0, len(doubted), batch_limit):
            if cancelled():
                return regions
            batch = doubted[offset:offset + batch_limit]
            bounds = [(max(0, b.x - 24), max(0, b.y - 24), min(image.width, b.x + b.width + 24),
                       min(image.height, b.y + b.height + 24)) for b in batch]
            answers = self._predict(model, [np.asarray(image.crop(box)) for box in bounds], self.confidence)
            for block, (left, top, _, _), answer in zip(batch, bounds, answers):
                area = block.width * block.height
                seen_whole = False
                for box, score in answer:
                    x1, y1, x2, y2 = (int(value) for value in box)
                    found = TextRegion(x1 + left, y1 + top, x2 - x1, y2 - y1, float(score))
                    size = found.width * found.height
                    if size <= 0 or size >= area * .6:
                        seen_whole |= size >= area * .6
                        continue
                    covered = sum(self._overlap(found, other) for other in regions)
                    if covered > size * .5 or any(
                            self._overlap(found, other) > other.width * other.height * .75 for other in regions):
                        continue
                    regions.append(found)
                inside = [r for r in regions if self._overlap(r, block) >= r.width * r.height * .6]
                if seen_whole and len(inside) < 2 and sum(r.width * r.height for r in inside) < area * .35:
                    regions = [r for r in regions if not any(r is part for part in inside)]
                    regions.append(block)
        return regions

    def _add_small_lettering(self, model, image, regions, batch_limit, cancelled):
        """A second look in shorter strips, for lettering the first one shrank away.

        Only small boxes that add something are taken: at this scale the
        stepped black borders of a panel also score, and they are wide.
        """
        width, height = image.size
        if height <= self.FINE_TILE or self.tile_height <= self.FINE_TILE:
            return regions
        starts = self._tile_starts(height, self.FINE_TILE, self.FINE_OVERLAP)
        regions = list(regions)
        for offset in range(0, len(starts), batch_limit):
            if cancelled():
                return regions
            batch = starts[offset:offset + batch_limit]
            strips = [np.asarray(image.crop((0, top, width, min(height, top + self.FINE_TILE)))) for top in batch]
            for top, strip, answer in zip(batch, strips, self._predict(model, strips, self.confidence)):
                for box, score in answer:
                    x1, y1, x2, y2 = (int(value) for value in box)
                    if (top > 0 and y1 <= 2) or (top + strip.shape[0] < height and y2 >= strip.shape[0] - 2):
                        continue  # cut by the strip: the neighbouring strip has it whole
                    found = TextRegion(x1, y1 + top, x2 - x1, y2 - y1, float(score))
                    size = found.width * found.height
                    if size <= 0 or found.width >= width * .5:
                        continue
                    if sum(self._overlap(found, other) for other in regions) >= size * .5:
                        continue
                    if sum(self._overlap(found, other) >= other.width * other.height * .75
                           for other in regions) >= 2:
                        continue  # a block around lines that are already there
                    regions.append(found)
        return regions

    def _recover_balloon_text(self, model, image, windows, batch_limit, progress, cancelled):
        """Ask YOLO locally about missed closed balloons at their own scale."""
        recovered = []
        for offset in range(0, len(windows), batch_limit):
            if cancelled():
                return []
            batch = windows[offset:offset + batch_limit]
            crops = [np.asarray(image.crop(bounds[:4])) for bounds in batch]
            predictions = self._predict(model, crops, min(self.confidence, .18))
            for bounds, predictions_for_crop in zip(batch, predictions):
                left, top, right, bottom, tx, ty, tw, th = bounds
                for box, score in predictions_for_crop:
                    x1, y1, x2, y2 = (int(value) for value in box)
                    x1, x2 = max(left, x1 + left), min(right, x2 + left)
                    y1, y2 = max(top, y1 + top), min(bottom, y2 + top)
                    area = max(0, x2 - x1) * max(0, y2 - y1)
                    intersection = max(0, min(x2, tx + tw) - max(x1, tx)) * max(0, min(y2, ty + th) - max(y1, ty))
                    if area and intersection >= area * .45 and area <= (right-left) * (bottom-top) * .65:
                        recovered.append(TextRegion(x1, y1, x2-x1, y2-y1, float(score)))
            progress(90 + int(min(len(windows), offset + len(batch)) * 10 / len(windows)))
        progress(100)
        return recovered

    @staticmethod
    def _tile_starts(height: int, tile_height: int, overlap: int) -> list[int]:
        """Cover the page without a redundant tail or a tiny rescaled final strip."""
        if tile_height <= 0 or not 0 <= overlap < tile_height:
            raise ValueError("La franja debe ser positiva y el solapamiento menor que su altura.")
        last = max(0, height - tile_height)
        starts = list(range(0, last + 1, tile_height - overlap))
        if starts[-1] != last:
            starts.append(last)
        return starts

    @staticmethod
    def _deduplicate(regions: list[TextRegion]) -> list[TextRegion]:
        """Reference NMS: IoU 0.35 or 75% containment of the weaker box."""
        ordered = sorted(regions, key=lambda item: item.confidence, reverse=True)
        if not ordered:
            return []
        boxes = np.array([(r.x, r.y, r.x + r.width, r.y + r.height) for r in ordered], dtype=np.float64)
        areas = np.maximum(0, boxes[:, 2] - boxes[:, 0]) * np.maximum(0, boxes[:, 3] - boxes[:, 1])
        pending = np.arange(len(ordered))
        accepted: list[TextRegion] = []
        while pending.size:
            current = pending[0]
            accepted.append(ordered[current])
            remaining = pending[1:]
            overlap = np.maximum(0, np.minimum(boxes[current, 2:], boxes[remaining, 2:])
                                 - np.maximum(boxes[current, :2], boxes[remaining, :2]))
            intersection = overlap[:, 0] * overlap[:, 1]
            union = areas[current] + areas[remaining] - intersection
            duplicate = (intersection / np.maximum(1, union) > 0.35)
            duplicate |= intersection / np.maximum(1, areas[remaining]) > 0.75
            pending = remaining[~duplicate]
        return sorted(accepted, key=lambda item: (item.y, item.x))

    @staticmethod
    def _merge_same_balloon_lines(
        regions: list[TextRegion], image: Image.Image | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> list[TextRegion]:
        """Join adjacent detected lines only when they clearly form one balloon.

        YOLO sometimes returns one box per line inside a bubble. The limits are
        deliberately conservative so nearby but independent bubbles stay apart.
        """
        regions = list(regions)
        if image is not None:
            regions = DetectionManager._drop_boxes_over_joined_balloons(regions, image)
        evidence_cache: dict[tuple, bool | None] = {}
        changed = True
        while changed:
            if cancelled and cancelled():
                return []
            changed = False
            regions.sort(key=lambda item: (item.y, item.x))
            for first_index, first in enumerate(regions):
                for second_index in range(first_index + 1, len(regions)):
                    second = regions[second_index]
                    if second.y > first.y + first.height + 40:
                        break
                    adjacent = DetectionManager._are_adjacent_lines(first, second)
                    if image is not None:
                        overlap = min(first.x + first.width, second.x + second.width) - max(first.x, second.x)
                        if overlap < min(first.width, second.width) * .25:
                            continue
                        key = (first.x, first.y, first.width, first.height,
                               second.x, second.y, second.width, second.height)
                        if key not in evidence_cache:
                            evidence_cache[key] = DetectionManager._shared_balloon(image, first, second)
                        evidence = evidence_cache[key]
                        if evidence is False or (evidence is None and not adjacent):
                            continue
                        # Without a balloon outline around both, a block taller
                        # than the page is wide is several paragraphs of
                        # narration: joined, they became one 2450 px box that
                        # the OCR received at a third of its size.
                        tall = (max(first.y + first.height, second.y + second.height)
                                - min(first.y, second.y)) > image.width * 1.2
                        if evidence is not True and tall:
                            continue
                    elif not adjacent:
                        continue
                    x1 = min(first.x, second.x)
                    y1 = min(first.y, second.y)
                    x2 = max(first.x + first.width, second.x + second.width)
                    y2 = max(first.y + first.height, second.y + second.height)
                    merged = TextRegion(x1, y1, x2 - x1, y2 - y1, max(first.confidence, second.confidence), "text")
                    regions.pop(second_index)
                    regions.pop(first_index)
                    regions.append(merged)
                    changed = True
                    break
                if changed:
                    break
        return sorted(regions, key=lambda item: (item.y, item.x))

    @staticmethod
    def _shared_balloon(image: Image.Image, first: TextRegion, second: TextRegion) -> bool | None:
        """Positive contour evidence can join lines with wider spacing.

        Separate closed contours veto a merge; missing/open contours leave
        the existing conservative five-pixel adjacency rule in place.
        """
        from core.balloon_geometry import enclosed_balloon_mask
        left = max(0, min(first.x, second.x) - 80)
        top = max(0, min(first.y, second.y) - 80)
        right = min(image.width, max(first.x + first.width, second.x + second.width) + 80)
        bottom = min(image.height, max(first.y + first.height, second.y + second.height) + 80)
        if right <= left or bottom <= top or (right - left) * (bottom - top) > 1_000_000:
            return None
        rgb = np.asarray(image.crop((left, top, right, bottom)))
        selections = []
        for region in (first, second):
            selection = np.zeros(rgb.shape[:2], np.uint8)
            selection[max(0, region.y - top):min(bottom, region.y + region.height) - top,
                      max(0, region.x - left):min(right, region.x + region.width) - left] = 255
            selections.append(selection)
        first_mask = enclosed_balloon_mask(rgb, selections[0])
        second_mask = first_mask if first is second else enclosed_balloon_mask(rgb, selections[1])
        if first_mask is None or second_mask is None:
            return None
        if not np.any((first_mask > 0) & (second_mask > 0)):
            return False
        # Two balloons drawn touching share one background. A box lying over
        # the other is the same text found twice, not a second balloon.
        across = min(first.x + first.width, second.x + second.width) - max(first.x, second.x)
        down = min(first.y + first.height, second.y + second.height) - max(first.y, second.y)
        smaller = min(first.width * first.height, second.width * second.height)
        if max(0, across) * max(0, down) > smaller * .1:
            return True
        return not DetectionManager._narrows_between(
            DetectionManager._edge_distance(first_mask), first, second, left, top)

    # Lines of one balloon stay connected at the full depth of the shallower
    # one (1.00 measured); two touching balloons part at .70 to .85 of it.
    BALLOON_NECK = .92

    @staticmethod
    def _edge_distance(mask: np.ndarray) -> np.ndarray:
        import cv2
        inside = np.pad((mask > 0).astype(np.uint8), 1)
        return cv2.distanceTransform(inside, cv2.DIST_L2, 5)[1:-1, 1:-1]

    @staticmethod
    def _narrows_between(distance: np.ndarray, first: TextRegion, second: TextRegion,
                         left: int, top: int) -> bool:
        """Tell whether the background pinches between two texts.

        ``distance`` is how far each pixel is from the outline. False also
        when one of the texts is outside that background: nothing is known.
        """
        import cv2
        depths, places = [], []
        for region in (first, second):
            y, x = max(0, region.y - top), max(0, region.x - left)
            part = distance[y:max(0, region.y + region.height - top), x:max(0, region.x + region.width - left)]
            if not part.size:
                return False
            row, column = np.unravel_index(int(part.argmax()), part.shape)
            depths.append(float(part[row, column]))
            places.append((y + int(row), x + int(column)))
        if min(depths) <= 0:
            return False
        wide = (distance >= min(depths) * DetectionManager.BALLOON_NECK).astype(np.uint8)
        labels = cv2.connectedComponents(wide)[1]
        return bool(labels[places[0]] != labels[places[1]])

    @staticmethod
    def _drop_boxes_over_joined_balloons(regions: list[TextRegion], image: Image.Image) -> list[TextRegion]:
        """Drop a box laid over two touching balloons that also have their own.

        The model gives the pair and each balloon. The merge below would let
        the large box swallow the good ones, and both texts be read as one.
        """
        from core.balloon_geometry import enclosed_balloon_mask
        dropped: set[int] = set()
        for big in regions:
            inner = []
            for item in regions:
                if item is big or item.width * item.height > big.width * big.height * .7:
                    continue
                across = min(big.x + big.width, item.x + item.width) - max(big.x, item.x)
                down = min(big.y + big.height, item.y + item.height) - max(big.y, item.y)
                if across > 0 and down > 0 and across * down >= item.width * item.height * .9:
                    inner.append(item)
            if len(inner) < 2:
                continue
            # The small boxes must account for the whole text of the large one.
            if (max(i.x + i.width for i in inner) - min(i.x for i in inner) < big.width * .8
                    or max(i.y + i.height for i in inner) - min(i.y for i in inner) < big.height * .8):
                continue
            inner.sort(key=lambda item: (item.y, item.x))
            for margin in (80, 200):
                left, top = max(0, big.x - margin), max(0, big.y - margin)
                right = min(image.width, big.x + big.width + margin)
                bottom = min(image.height, big.y + big.height + margin)
                if right <= left or bottom <= top or (right - left) * (bottom - top) > 1_000_000:
                    break
                rgb = np.asarray(image.crop((left, top, right, bottom)))
                selection = np.zeros(rgb.shape[:2], np.uint8)
                own = inner[0]
                selection[max(0, own.y - top):own.y + own.height - top,
                          max(0, own.x - left):own.x + own.width - left] = 255
                mask = enclosed_balloon_mask(rgb, selection)
                if mask is None:
                    continue
                distance = DetectionManager._edge_distance(mask)
                if any(DetectionManager._narrows_between(distance, a, b, left, top)
                       for a, b in zip(inner, inner[1:])):
                    dropped.add(id(big))
                break
        return [item for item in regions if id(item) not in dropped]

    @staticmethod
    def _are_adjacent_lines(first: TextRegion, second: TextRegion) -> bool:
        horizontal_overlap = max(0, min(first.x + first.width, second.x + second.width) - max(first.x, second.x))
        overlap_ratio = horizontal_overlap / max(1, min(first.width, second.width))
        vertical_gap = max(0, max(first.y, second.y) - min(first.y + first.height, second.y + second.height))
        return overlap_ratio >= 0.25 and vertical_gap <= 5
