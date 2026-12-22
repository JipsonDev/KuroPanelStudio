"""Rebuild Models/comictextdetector_seg.onnx from the published model.

The source is comic-text-detector (https://github.com/dmMaze/comic-text-detector,
GPL-3.0), exported to ONNX by manga-image-translator. Only its text
segmentation branch is kept and the input size is made dynamic, so crops are
not padded to a fixed 1024x1024 canvas. The ``seg`` output is unchanged.

With ``--calibration <carpeta>`` it also writes an INT8 copy
(``comictextdetector_seg_int8.onnx``) calibrated on crops of those pages. The
app uses it on CPU, where it is several times faster; GPUs keep the FP32 one.
Use pages like the ones you clean (any chapter works; they are only read).

Run with ``python -m scripts.export_text_segmenter [--calibration carpeta]``
(needs ``pip install onnx``).
"""
from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

from core.ai_text_mask import (
    INT8_MODEL_FILENAME, MODEL_FILENAME, SEGMENT_SCALE, SOURCE_MODEL_SHA256, SOURCE_MODEL_URL,
)

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _calibration_batches(folder: Path, limit: int = 48, size: int = 512):
    """Crops of real pages at the scale the app segments them."""
    import cv2
    import numpy as np
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    paths = sorted(
        path for path in folder.rglob("*")
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    if not paths:
        raise SystemExit(f"No hay imágenes en {folder}")
    rng = np.random.default_rng(0)
    batches = []
    per_page = max(1, limit // len(paths) + 1)
    for path in paths:
        page = np.asarray(Image.open(path).convert("RGB"))
        page = cv2.resize(
            page, (max(64, round(page.shape[1] * SEGMENT_SCALE)), max(64, round(page.shape[0] * SEGMENT_SCALE))),
            interpolation=cv2.INTER_AREA,
        )
        height, width = page.shape[:2]
        for _ in range(per_page):
            ch, cw = min(size, height // 64 * 64 or 64), min(size, width // 64 * 64 or 64)
            y = int(rng.integers(0, max(1, height - ch + 1)))
            x = int(rng.integers(0, max(1, width - cw + 1)))
            crop = np.zeros((ch, cw, 3), np.uint8)
            piece = page[y:y + ch, x:x + cw]
            crop[:piece.shape[0], :piece.shape[1]] = piece
            batches.append({"images": crop.transpose(2, 0, 1)[None].astype(np.float32) / 255.0})
            if len(batches) >= limit:
                return batches
    return batches


def quantize_int8(fp32_path: Path, output: Path, calibration: Path) -> None:
    import tempfile

    from onnxruntime.quantization import (
        CalibrationDataReader, QuantFormat, QuantType, quantize_static,
    )
    from onnxruntime.quantization.shape_inference import quant_pre_process

    batches = _calibration_batches(calibration)

    class Reader(CalibrationDataReader):
        def __init__(self) -> None:
            self._items = iter(batches)

        def get_next(self):
            return next(self._items, None)

    with tempfile.TemporaryDirectory() as folder:
        prepared = Path(folder) / "prepared.onnx"
        quant_pre_process(str(fp32_path), str(prepared), skip_symbolic_shape=True)
        # Per-tensor: the source graph's opset has no per-channel QDQ axis.
        quantize_static(
            str(prepared), str(output), Reader(), quant_format=QuantFormat.QDQ,
            per_channel=False, activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8,
        )
    print(f"{output} · {_sha256(output)} · {len(batches)} recortes de calibración")


def main() -> None:
    import onnx
    from onnx.utils import Extractor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "graphify-out" / "comictextdetector.pt.onnx")
    parser.add_argument("--output", type=Path, default=ROOT / "Models" / MODEL_FILENAME)
    parser.add_argument("--calibration", type=Path, help="Carpeta con páginas para crear la copia INT8")
    args = parser.parse_args()
    if not args.source.exists():
        args.source.parent.mkdir(parents=True, exist_ok=True)
        print(f"Descargando {SOURCE_MODEL_URL}")
        urllib.request.urlretrieve(SOURCE_MODEL_URL, args.source)
    if _sha256(args.source) != SOURCE_MODEL_SHA256:
        raise SystemExit("La huella SHA-256 del modelo descargado no coincide.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    model = onnx.load(str(args.source))
    segmenter = Extractor(model).extract_model(["images"], ["seg"])
    for value in (*segmenter.graph.input, *segmenter.graph.output):
        dims = value.type.tensor_type.shape.dim
        dims[2].dim_param = "height"
        dims[3].dim_param = "width"
    del segmenter.graph.value_info[:]
    onnx.checker.check_model(segmenter)
    onnx.save(segmenter, str(args.output))
    print(f"{args.output} · {_sha256(args.output)}")
    if args.calibration:
        quantize_int8(args.output, args.output.with_name(INT8_MODEL_FILENAME), args.calibration)


if __name__ == "__main__":
    main()
