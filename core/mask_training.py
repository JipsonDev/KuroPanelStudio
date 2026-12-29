"""Retrain the last layer of the text segmentation network on the user's masks.

Only the final layer (1024 weights) is trained. It turns the 64 features the
network already computes for each pixel into «text» or «not text», so it can be
fitted on a few dozen corrected boxes, on any computer and without PyTorch.
Everything the user did not touch is taught to stay as it was, and the result
is only accepted when it repairs boxes it was not trained on.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from core.ai_text_mask import SEG_THRESHOLD, SEGMENT_SCALE

FEATURES = "1116"
WEIGHT = "text_seg.upconv6.0.weight"
CHANNELS = 64
USER_MODEL = "comictextdetector_seg_usuario.onnx"
USER_MODEL_INT8 = "comictextdetector_seg_usuario_int8.onnx"
REPORT = "reentrenamiento.json"

MIN_SAMPLES = 30
FOLDS = 4
ANCHORS = (1.0, 0.3, 0.1, 0.03)
MAX_PIXELS = 12000  # per phase of the output grid
MIN_REPAIRED = 0.10  # of the wrong pixels in boxes left out of the training
MAX_DAMAGE = 0.01  # of the text and non-text the network already had right


class TrainingError(RuntimeError):
    """The samples or the model do not allow a retraining; says why."""


# ONNX files are protobuf messages. Reading one tensor, replacing its bytes and
# exposing one more output does not justify shipping the onnx package.

def _varint(data, position: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, position
        shift += 7


def _encode_varint(value: int) -> bytes:
    output = bytearray()
    while value > 0x7F:
        output.append(value & 0x7F | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _fields(data, start: int, end: int):
    """(field number, content start, content end, field start) of one message."""
    position = start
    while position < end:
        field_start = position
        key, position = _varint(data, position)
        kind = key & 7
        if kind == 2:
            length, position = _varint(data, position)
        elif kind == 0:
            _value, after = _varint(data, position)
            length = after - position
        elif kind in (1, 5):
            length = 8 if kind == 1 else 4
        else:
            raise TrainingError("El archivo del modelo no se pudo leer.")
        yield key >> 3, position, position + length, field_start
        position += length


def _graph(data) -> tuple[int, int, int]:
    for number, start, end, field_start in _fields(data, 0, len(data)):
        if number == 7:
            return start, end, field_start
    raise TrainingError("El archivo del modelo no se pudo leer.")


def _tensor_span(data, name: str) -> tuple[int, int] | None:
    """Where the raw values of an initializer are."""
    start, end, _field = _graph(data)
    for number, first, last, _start in _fields(data, start, end):
        if number != 5:
            continue
        span = found = None
        for inner, inner_start, inner_end, _begin in _fields(data, first, last):
            if inner == 8:
                found = bytes(data[inner_start:inner_end]) == name.encode()
            elif inner in (4, 9):  # packed floats or raw bytes: both little-endian
                span = inner_start, inner_end
        if found and span:
            return span
    return None


def with_output(data: bytes, name: str) -> bytes:
    """The same model, also returning the inner value ``name``."""
    start, end, field_start = _graph(data)
    text = name.encode()
    value = b"\x0a" + _encode_varint(len(text)) + text  # ValueInfoProto.name
    output = b"\x62" + _encode_varint(len(value)) + value  # GraphProto.output
    return b"".join((
        data[:field_start], b"\x3a", _encode_varint(end - start + len(output)), data[start:end], output, data[end:],
    ))


def read_weight(data: bytes) -> np.ndarray:
    span = _tensor_span(data, WEIGHT)
    if span is None or span[1] - span[0] != CHANNELS * 16 * 4:
        raise TrainingError("Este modelo de máscara no admite el reentrenamiento.")
    return np.frombuffer(data[span[0]:span[1]], np.float32).reshape(CHANNELS, 4, 4).copy()


def with_weight(data: bytes, weight: np.ndarray) -> bytes:
    raw = np.ascontiguousarray(weight, np.float32).tobytes()
    span = _tensor_span(data, WEIGHT)
    return data[:span[0]] + raw + data[span[1]:]


def with_quantized_weight(data: bytes, weight: np.ndarray) -> bytes | None:
    """The INT8 copy with the new layer, or None when it has another layout."""
    values, scale = _tensor_span(data, WEIGHT + "_quantized"), _tensor_span(data, WEIGHT + "_scale")
    if values is None or scale is None or values[1] - values[0] != weight.size or scale[1] - scale[0] != 4:
        return None
    step = max(float(np.abs(weight).max()) / 127.0, 1e-12)
    raw = np.clip(np.rint(weight / step), -127, 127).astype(np.int8).tobytes()
    replacements = sorted([(values, raw), (scale, np.float32(step).tobytes())])
    pieces, position = [], 0
    for (start, end), content in replacements:
        pieces += [data[position:start], content]
        position = end
    return b"".join((*pieces, data[position:]))


# Samples -----------------------------------------------------------------

def sample_ids(folder: Path) -> list[str]:
    folder = Path(folder)
    return sorted(path.name[:-len("-corregida.png")] for path in folder.glob("*-corregida.png")
                  if (folder / path.name.replace("-corregida", "-pagina")).is_file()
                  and (folder / path.name.replace("-corregida", "-automatica")).is_file())


def load_sample(folder: Path, identity: str) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    def read(name, flag):
        data = np.frombuffer((Path(folder) / f"{identity}-{name}.png").read_bytes(), np.uint8)
        return cv2.imdecode(data, flag)

    try:
        page, automatic, final = (read("pagina", cv2.IMREAD_COLOR), read("automatica", cv2.IMREAD_GRAYSCALE),
                                  read("corregida", cv2.IMREAD_GRAYSCALE))
    except (OSError, cv2.error):
        return None
    if page is None or automatic is None or final is None or not page.shape[:2] == automatic.shape == final.shape:
        return None
    limit = int(1024 / SEGMENT_SCALE)
    page, automatic, final = page[:limit, :limit], automatic[:limit, :limit], final[:limit, :limit]
    return cv2.cvtColor(page, cv2.COLOR_BGR2RGB), automatic > 8, final > 8


def ink_under(rgb: np.ndarray, stroke: np.ndarray, masked: np.ndarray) -> np.ndarray:
    """What the user covered with the brush, without the paper around it.

    A brush is wider than the letter. On paper only the ink counts; over
    artwork ink and drawing look alike, so nothing is taken from there.
    """
    result = np.zeros_like(stroke)
    count, labels = cv2.connectedComponents(stroke.astype(np.uint8), connectivity=8)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    for label in range(1, count):
        piece = labels == label
        ring = (cv2.dilate(piece.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0) & ~piece & ~masked
        if np.count_nonzero(piece) < 6 or np.count_nonzero(ring) < 12:
            continue
        paper = np.median(lab[ring], axis=0)
        if float(np.mean(np.linalg.norm(lab[ring] - paper, axis=1) > 20)) > 0.35:
            continue
        result |= piece & (np.linalg.norm(lab - paper, axis=2) > 28)
    return result


@dataclass
class _Pixels:
    """Training pixels of one box, separated by phase of the output grid."""

    features: list[np.ndarray]
    target: list[np.ndarray]
    changed: list[np.ndarray]


def _phase_features(features: np.ndarray, rows: np.ndarray, columns: np.ndarray) -> np.ndarray:
    """The 4 x 64 inputs that a stride 2, 4 x 4 transposed convolution reads."""
    padded = np.pad(features, ((0, 0), (1, 1), (1, 1)))
    i, j = (rows + 1) // 2, (columns + 1) // 2
    # Order: (a, b), (a, b + 2), (a + 2, b), (a + 2, b + 2).
    return np.concatenate([padded[:, i + di + 1, j + dj + 1].T for di, dj in ((0, 0), (0, -1), (-1, 0), (-1, -1))],
                          axis=1).astype(np.float32)


def _phase_weight(weight: np.ndarray, phase: int) -> np.ndarray:
    a, b = divmod(phase, 2)
    return np.concatenate([weight[:, a, b], weight[:, a, b + 2], weight[:, a + 2, b], weight[:, a + 2, b + 2]])


def _set_phase_weight(weight: np.ndarray, phase: int, values: np.ndarray) -> None:
    a, b = divmod(phase, 2)
    for index, (row, column) in enumerate(((a, b), (a, b + 2), (a + 2, b), (a + 2, b + 2))):
        weight[:, row, column] = values[index * CHANNELS:(index + 1) * CHANNELS]


def _sigmoid(values: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(values, -40, 40)))


def _collect(session, input_name: str, sample, rng, limit: int) -> _Pixels | None:
    rgb, automatic, final = sample
    added, removed = ink_under(rgb, final & ~automatic, automatic | final), automatic & ~final
    height, width = rgb.shape[:2]
    small = (max(1, round(width * SEGMENT_SCALE)), max(1, round(height * SEGMENT_SCALE)))

    def reduce(mask):
        return cv2.resize(mask.astype(np.float32), small, interpolation=cv2.INTER_AREA)

    canvas = np.zeros((-(-small[1] // 64) * 64, -(-small[0] // 64) * 64, 3), np.uint8)
    canvas[:small[1], :small[0]] = cv2.resize(rgb, small, interpolation=cv2.INTER_AREA)
    tensor = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255.0)
    probability, features = session.run(["seg", FEATURES], {input_name: tensor})
    probability, features = probability[0, 0][:small[1], :small[0]], features[0]
    positive, negative = reduce(added) > 0.5, reduce(removed) > 0.5
    touched = reduce(automatic != final) > 0
    # Next to a correction it is not known what the user meant.
    around = cv2.dilate(touched.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if not np.any(positive | negative):
        return None
    rows, columns = np.nonzero(positive | negative | ~around)
    changed = (positive | negative)[rows, columns]
    text = probability[rows, columns] > 0.05
    # Keep every correction and all text; plain background is plentiful.
    chance = np.where(changed | text, 1.0, 0.0)
    plain = np.count_nonzero(chance == 0)
    if plain:
        chance[chance == 0] = min(1.0, 2.0 * max(500, np.count_nonzero(chance)) / plain)
    chance *= min(1.0, limit * 4 / max(1.0, chance.sum()))
    keep = rng.random(len(rows)) < chance
    rows, columns, changed = rows[keep], columns[keep], changed[keep]
    target = np.where(positive[rows, columns], 1.0,
                      np.where(negative[rows, columns], 0.0, probability[rows, columns])).astype(np.float32)
    phases = (rows + 1) % 2 * 2 + (columns + 1) % 2
    result = _Pixels([], [], [])
    for phase in range(4):
        chosen = phases == phase
        result.features.append(_phase_features(features, rows[chosen], columns[chosen]))
        result.target.append(target[chosen])
        result.changed.append(changed[chosen])
    return result


def _fit_phase(features, target, changed, start: np.ndarray, anchor: float, steps: int = 12) -> np.ndarray:
    """Logistic regression that starts from, and is held to, the current layer."""
    importance = np.ones(len(target), np.float32)
    if np.any(changed):
        # Corrections weigh half as much as everything that must not change.
        importance[changed] = 0.5 * max(1, np.count_nonzero(~changed)) / np.count_nonzero(changed)
        importance = np.minimum(importance, 20.0)
    importance /= importance.sum()
    # Features have different ranges: hold each weight by its effect.
    scale = np.sqrt(np.mean(features ** 2, axis=0)) + 1e-3
    inputs = (features / scale).astype(np.float64)
    origin = (start * scale).astype(np.float64)
    weight = origin.copy()

    def loss(value):
        logits = np.clip(inputs @ value, -40, 40)
        return float(np.sum(importance * (np.logaddexp(0, logits) - target * logits))
                     + 0.5 * anchor * np.sum((value - origin) ** 2))

    current = loss(weight)
    for _ in range(steps):
        probability = _sigmoid(inputs @ weight)
        gradient = inputs.T @ (importance * (probability - target)) + anchor * (weight - origin)
        curvature = importance * np.maximum(probability * (1 - probability), 1e-6)
        hessian = (inputs * curvature[:, None]).T @ inputs + anchor * np.eye(len(weight))
        step = np.linalg.solve(hessian, gradient)
        size = 1.0
        while size > 1e-3 and loss(weight - size * step) > current:
            size /= 2
        if size <= 1e-3:
            break
        weight = weight - size * step
        previous, current = current, loss(weight)
        if previous - current < 1e-7:
            break
    return (weight / scale).astype(np.float32)


def _fit(pixels: list[_Pixels], original: np.ndarray, anchor: float) -> np.ndarray:
    weight = original.copy()
    for phase in range(4):
        features = np.concatenate([item.features[phase] for item in pixels])
        if len(features):
            _set_phase_weight(weight, phase, _fit_phase(
                features, np.concatenate([item.target[phase] for item in pixels]),
                np.concatenate([item.changed[phase] for item in pixels]), _phase_weight(original, phase), anchor,
            ))
    return weight


def _score(pixels: list[_Pixels], original: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """(wrong before, repaired, right before, damaged) as pixel counts."""
    totals = np.zeros(4)
    for item in pixels:
        for phase in range(4):
            features, target = item.features[phase], item.target[phase]
            wanted, changed = target > SEG_THRESHOLD, item.changed[phase]
            before = _sigmoid(features @ _phase_weight(original, phase)) > SEG_THRESHOLD
            after = _sigmoid(features @ _phase_weight(weight, phase)) > SEG_THRESHOLD
            wrong = changed & (before != wanted)
            # On the edge of a letter half a pixel more or less is no damage.
            sure = ~changed & ((target < 0.05) | (target > 0.6))
            totals += (np.count_nonzero(wrong), np.count_nonzero(wrong & (after == wanted)),
                       # Against the text there was: background is most of a page.
                       np.count_nonzero(sure & wanted), np.count_nonzero(sure & (after != wanted)))
    return totals


def retrain(model_path: Path, samples: Path, output: Path, *, int8_path: Path | None = None, session_factory=None,
            progress=lambda *_: None, cancelled=lambda: False, minimum: int = MIN_SAMPLES) -> dict:
    """Train, check on boxes left out, and write the user's model to ``output``.

    Returns the report. ``accepted`` is False when it does not help, and then
    no model is written.
    """
    if session_factory is None:
        import onnxruntime

        def session_factory(content):
            return onnxruntime.InferenceSession(content, providers=["CPUExecutionProvider"])

    identities = sample_ids(samples)
    if len(identities) < minimum:
        raise TrainingError(f"Hacen falta {minimum} máscaras corregidas y hay {len(identities)}.")
    data = Path(model_path).read_bytes()
    original = read_weight(data)
    progress(2)
    session = session_factory(with_output(data, FEATURES))
    input_name = session.get_inputs()[0].name
    rng = np.random.default_rng(0)
    limit = max(200, MAX_PIXELS // len(identities))
    pixels = []
    for number, identity in enumerate(identities):
        if cancelled():
            raise TrainingError("Operación cancelada")
        sample = load_sample(samples, identity)
        collected = _collect(session, input_name, sample, rng, limit) if sample is not None else None
        if collected is not None:
            pixels.append(collected)
        progress(2 + int(48 * (number + 1) / len(identities)))
    del session
    if len(pixels) < max(FOLDS, minimum // 2):
        raise TrainingError(
            "Tus correcciones están sobre dibujo o son demasiado pequeñas para enseñar a la IA. "
            "Sigue corrigiendo máscaras en globos y vuelve a intentarlo."
        )
    folds = rng.permutation(len(pixels)) % FOLDS
    best = None
    for number, anchor in enumerate(ANCHORS):
        totals = np.zeros(4)
        for fold in range(FOLDS):
            if cancelled():
                raise TrainingError("Operación cancelada")
            weight = _fit([item for item, own in zip(pixels, folds) if own != fold], original, anchor)
            totals += _score([item for item, own in zip(pixels, folds) if own == fold], original, weight)
            progress(50 + int(42 * (number * FOLDS + fold + 1) / (len(ANCHORS) * FOLDS)))
        repaired, damaged = totals[1] / max(1, totals[0]), totals[3] / max(1, totals[2])
        value = repaired - 15 * damaged
        if best is None or value > best["value"]:
            best = {"value": value, "anchor": anchor, "repaired": repaired, "damaged": damaged, "wrong": int(totals[0])}
    accepted = bool(best["wrong"] >= 50 and best["repaired"] >= MIN_REPAIRED and best["damaged"] <= MAX_DAMAGE)
    report = {
        "accepted": accepted, "samples": len(identities), "used": len(pixels),
        "repaired": round(float(best["repaired"]), 4), "damaged": round(float(best["damaged"]), 4),
        "wrong_pixels": best["wrong"], "base_size": len(data), "date": time.strftime("%Y-%m-%d"),
    }
    if not accepted:
        return report
    weight = _fit(pixels, original, best["anchor"])
    if cancelled():
        raise TrainingError("Operación cancelada")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    contents = {USER_MODEL: with_weight(data, weight)}
    (output / USER_MODEL_INT8).unlink(missing_ok=True)
    if int8_path is not None and Path(int8_path).is_file():
        quantized = with_quantized_weight(Path(int8_path).read_bytes(), weight)
        if quantized is not None:
            contents[USER_MODEL_INT8] = quantized
    for name, content in contents.items():
        temporary = output / (name + ".tmp")
        temporary.write_bytes(content)
        temporary.replace(output / name)
    (output / REPORT).write_text(json.dumps(report), encoding="utf-8")
    progress(100)
    return report


def installed_report(folder: Path, base_model: Path) -> dict | None:
    """The report of the user's model, if there is one made from this base."""
    try:
        report = json.loads((Path(folder) / REPORT).read_text(encoding="utf-8"))
        if (Path(folder) / USER_MODEL).is_file() and report["base_size"] == Path(base_model).stat().st_size:
            return report
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def remove_user_model(folder: Path) -> None:
    for name in (REPORT, USER_MODEL, USER_MODEL_INT8):
        (Path(folder) / name).unlink(missing_ok=True)
