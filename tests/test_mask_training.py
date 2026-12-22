"""Retraining changes one layer, only when it helps, and can be undone."""
import struct

import cv2
import numpy as np
import pytest

from core import mask_training as training
from core.cleaning_manager import CleaningManager
from core.correction_memory import save_training_sample


def _message(number, content):
    size, length = bytearray(), len(content)
    while True:
        size.append((length & 127) | (128 if length > 127 else 0))
        length >>= 7
        if not length:
            return bytes([number << 3 | 2]) + bytes(size) + content


def model_bytes(**tensors):
    """A minimal ONNX file with only the initializers the code looks for."""
    graph = b""
    for name, (number, raw) in tensors.items():
        graph += _message(5, _message(8, name.replace("__", ".").encode()) + _message(number, raw))
    return bytes([8, 8]) + _message(7, graph)


WEIGHT = training.WEIGHT.replace(".", "__")


def test_only_the_last_layer_changes():
    original = np.arange(1024, dtype=np.float32).reshape(64, 4, 4)
    data = model_bytes(**{"other": (9, b"abcd"), WEIGHT: (9, original.tobytes()), "last": (9, b"wxyz")})
    np.testing.assert_array_equal(training.read_weight(data), original)
    changed = training.with_weight(data, original + 1)
    np.testing.assert_array_equal(training.read_weight(changed), original + 1)
    assert len(changed) == len(data) and b"abcd" in changed and changed.endswith(b"wxyz")


@pytest.mark.parametrize("scale_field", [4, 9])
def test_the_light_copy_gets_the_same_layer(scale_field):
    data = model_bytes(**{
        f"{WEIGHT}_scale": (scale_field, struct.pack("<f", 9.0)), f"{WEIGHT}_quantized": (9, bytes(1024))})
    weight = np.linspace(-2, 2, 1024, dtype=np.float32).reshape(64, 4, 4)
    changed = training.with_quantized_weight(data, weight)
    spans = [training._tensor_span(changed, training.WEIGHT + suffix) for suffix in ("_quantized", "_scale")]
    values = np.frombuffer(changed[slice(*spans[0])], np.int8).reshape(weight.shape)
    step = struct.unpack("<f", changed[slice(*spans[1])])[0]
    np.testing.assert_allclose(values * step, weight, atol=step)
    assert training.with_quantized_weight(model_bytes(other=(9, b"abcd")), weight) is None


class FakeSession:
    """A network that sees how dark the image is and marks only very dark ink."""

    weight = np.zeros((64, 4, 4), np.float32)
    for phase in range(4):
        values = np.zeros(256, np.float32)
        values[0], values[1] = 20, -15  # darkness, and what it takes to be text
        training._set_phase_weight(weight, phase, values)

    def __init__(self, _content):
        pass

    def get_inputs(self):
        return [type("Input", (), {"name": "images"})()]

    def run(self, _names, feeds):
        dark = 1 - feeds["images"][0, 0]
        height, width = dark.shape
        features = np.zeros((64, height // 2, width // 2), np.float32)
        features[0] = cv2.resize(dark, (width // 2, height // 2), interpolation=cv2.INTER_AREA)
        features[1] = 1
        rows, columns = np.indices(dark.shape)
        seg, phases = np.zeros_like(dark), (rows + 1) % 2 * 2 + (columns + 1) % 2
        for phase in range(4):
            at = phases == phase
            inputs = training._phase_features(features, rows[at], columns[at])
            seg[at] = training._sigmoid(inputs @ training._phase_weight(self.weight, phase))
        return [seg[None, None], features[None]]


def samples(folder, count):
    for number in range(count):
        rgb = np.full((160, 200, 3), 255, np.uint8)
        cv2.putText(rgb, "ABC", (30 + number % 5, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (90, 90, 90), 5)
        final = cv2.dilate((rgb[:, :, 0] < 200).astype(np.uint8) * 255, np.ones((5, 5)))
        save_training_sample(folder, f"s{number}", rgb, np.zeros_like(final), final)


def test_too_few_masks_are_refused(tmp_path):
    samples(tmp_path / "Masks", 3)
    with pytest.raises(training.TrainingError, match="30"):
        training.retrain(tmp_path / "no.onnx", tmp_path / "Masks", tmp_path)


def train(tmp_path, count=8):
    base = tmp_path / "base.onnx"
    base.write_bytes(model_bytes(**{WEIGHT: (9, FakeSession.weight.tobytes())}))
    return base, training.retrain(base, tmp_path / "Masks", tmp_path / "own", session_factory=FakeSession, minimum=count)


def test_faint_letters_the_user_adds_are_learned(tmp_path):
    samples(tmp_path / "Masks", 8)
    base, report = train(tmp_path)
    assert report["accepted"] and report["repaired"] > 0.5 and report["damaged"] <= training.MAX_DAMAGE
    assert training.installed_report(tmp_path / "own", base) == report
    learned = training.read_weight((tmp_path / "own" / training.USER_MODEL).read_bytes())
    assert not np.array_equal(learned, FakeSession.weight)


def test_a_result_that_does_not_help_is_not_installed(tmp_path, monkeypatch):
    samples(tmp_path / "Masks", 8)
    monkeypatch.setattr(training, "MIN_REPAIRED", 1.1)
    base, report = train(tmp_path)
    assert not report["accepted"] and training.installed_report(tmp_path / "own", base) is None


def test_the_cleaner_uses_the_users_model_until_it_is_removed(tmp_path):
    models, own = tmp_path / "Models", tmp_path / "Learning"
    models.mkdir(), own.mkdir()
    base = models / "comictextdetector_seg.onnx"
    base.write_bytes(b"\x08" * 2_000_000)
    cleaner = CleaningManager(models)
    cleaner.set_user_mask_folder(own)
    assert cleaner._text_segmenter_path() == base
    (own / training.USER_MODEL).write_bytes(b"x")
    (own / training.REPORT).write_text('{"base_size": 2000000, "samples": 30}', encoding="utf-8")
    cleaner._text_segmenter = object()
    cleaner.set_user_mask_folder(own)
    assert cleaner._text_segmenter is None and cleaner._text_segmenter_path() == own / training.USER_MODEL
    # An app update with another base network leaves the old adjustment aside.
    base.write_bytes(b"\x08" * 2_000_001)
    assert training.installed_report(own, base) is None
    training.remove_user_model(own)
    cleaner.set_user_mask_folder(own)
    assert cleaner._text_segmenter_path() == base and not list(own.iterdir())


def test_cancelling_at_the_end_installs_nothing(tmp_path):
    samples(tmp_path / "Masks", 8)
    base = tmp_path / "base.onnx"
    base.write_bytes(model_bytes(**{WEIGHT: (9, FakeSession.weight.tobytes())}))
    reached = []
    with pytest.raises(training.TrainingError, match="cancelada"):
        training.retrain(base, tmp_path / "Masks", tmp_path / "own", session_factory=FakeSession, minimum=8,
                         progress=reached.append, cancelled=lambda: bool(reached) and reached[-1] >= 92)
    assert not (tmp_path / "own" / training.USER_MODEL).exists()
