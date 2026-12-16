"""Rebuild Models/comictextdetector_seg.onnx from the published model.

The source is comic-text-detector (https://github.com/dmMaze/comic-text-detector,
GPL-3.0), exported to ONNX by manga-image-translator. Only its text
segmentation branch is kept and the input size is made dynamic, so crops are
not padded to a fixed 1024x1024 canvas. The ``seg`` output is unchanged.

Run with ``python -m scripts.export_text_segmenter`` (needs ``pip install onnx``).
"""
from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

from core.ai_text_mask import MODEL_FILENAME, SOURCE_MODEL_SHA256, SOURCE_MODEL_URL

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    import onnx
    from onnx.utils import Extractor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "graphify-out" / "comictextdetector.pt.onnx")
    parser.add_argument("--output", type=Path, default=ROOT / "Models" / MODEL_FILENAME)
    args = parser.parse_args()
    if not args.source.exists():
        args.source.parent.mkdir(parents=True, exist_ok=True)
        print(f"Descargando {SOURCE_MODEL_URL}")
        urllib.request.urlretrieve(SOURCE_MODEL_URL, args.source)
    if _sha256(args.source) != SOURCE_MODEL_SHA256:
        raise SystemExit("La huella SHA-256 del modelo descargado no coincide.")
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


if __name__ == "__main__":
    main()
