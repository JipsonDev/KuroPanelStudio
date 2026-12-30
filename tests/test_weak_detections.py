import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core.detection_manager import DetectionManager, TextRegion, _OnnxTextDetector


def test_outlined_sound_effect_is_kept_and_artwork_is_not():
    image = Image.new("RGB", (400, 400), (60, 60, 70))
    draw = ImageDraw.Draw(image)
    for offset in range(0, 400, 9):  # speed lines behind the effect
        draw.line((offset, 0, offset, 400), fill=(150, 150, 160), width=2)
    draw.polygon([(80, 80), (320, 110), (290, 320), (100, 300)], fill="white")
    draw.polygon([(100, 100), (300, 125), (275, 300), (115, 285)], fill=(128, 30, 140))
    box = TextRegion(60, 60, 280, 280, 0.2)
    assert DetectionManager._weak_text_evidence(image, box)

    rng = np.random.default_rng(3)
    art = Image.fromarray(rng.integers(0, 255, (300, 300, 3), dtype=np.uint8))
    assert not DetectionManager._weak_text_evidence(art, TextRegion(0, 0, 300, 300, 0.2))
    # A thin outlined watermark line is not a sound effect.
    thin = image.crop((0, 0, 400, 400))
    assert not DetectionManager._weak_text_evidence(thin, TextRegion(60, 150, 280, 40, 0.2))


def test_narration_text_on_flat_ground_is_kept():
    image = Image.new("RGB", (600, 900), (238, 226, 200))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=30)
    for line in range(6):
        draw.text((30, 24 + line * 38), "LAS ARPÍAS SON UNA RAZA CELOSA", fill="black", font=font)
    assert DetectionManager._weak_text_evidence(image, TextRegion(20, 20, 560, 240, 0.2))


def _page_with_model(tmp_path, monkeypatch, size, answer):
    source = tmp_path / "page.png"
    Image.new("RGB", size, "white").save(source)
    model = _OnnxTextDetector.__new__(_OnnxTextDetector)
    model.predict_boxes = answer
    manager = DetectionManager(tmp_path)
    monkeypatch.setattr(manager, "_load_model", lambda: model)
    return manager.detect(source, lambda _: None, lambda: False)


def test_small_lettering_is_found_in_the_second_shorter_look(tmp_path, monkeypatch):
    """A 2000 px strip shrinks 14 px letters to 4: the 1280 px strips still see them."""
    short = []

    def answer(images, *_):
        out = []
        for image in images:
            first = image.shape[0] == 1280 and not short
            short.extend([1] * (image.shape[0] == 1280))
            out.append([(np.array([300, 400, 340, 440]), .8)] if first else [])
        return out

    result = _page_with_model(tmp_path, monkeypatch, (800, 2000), answer)
    assert [(r["x"], r["y"], r["width"], r["height"]) for r in result] == [(300, 400, 40, 40)]


def test_second_look_ignores_wide_panel_borders_and_known_text(tmp_path, monkeypatch):
    short = []

    def answer(images, *_):
        out = []
        for image in images:
            if image.shape[0] == 2000:
                out.append([(np.array([100, 100, 300, 160]), .9)])
            elif image.shape[0] == 1280 and not short:
                short.append(1)
                out.append([(np.array([20, 600, 700, 640]), .7), (np.array([104, 102, 296, 158]), .6)])
            else:
                out.append([])
        return out

    result = _page_with_model(tmp_path, monkeypatch, (800, 2000), answer)
    assert [(r["x"], r["y"]) for r in result] == [(100, 100)]


def test_confident_large_block_is_split_into_the_lines_its_crop_shows(tmp_path, monkeypatch):
    """A title over 15 % of the page used to vanish; its own crop shows two lines."""
    block = np.array([100, 100, 700, 500])

    def answer(images, *_):
        out = []
        for image in images:
            if image.shape[:2] == (1000, 800):
                out.append([(block, .88)])
            elif image.shape[:2] == (448, 648):  # the block and its 24 px margin
                out.append([(np.array([40, 40, 600, 180]), .8), (np.array([40, 240, 600, 400]), .8)])
            else:
                out.append([])
        return out

    result = _page_with_model(tmp_path, monkeypatch, (800, 1000), answer)
    assert [(r["x"], r["y"], r["width"], r["height"]) for r in result] == [
        (116, 116, 560, 140), (116, 316, 560, 160)]


def test_confident_large_block_seen_again_whole_is_kept(tmp_path, monkeypatch):
    block = np.array([100, 100, 700, 500])

    def answer(images, *_):
        return [[(block, .88)] if image.shape[:2] == (1000, 800)
                else [(np.array([24, 24, 624, 424]), .8)] if image.shape[:2] == (448, 648) else []
                for image in images]

    result = _page_with_model(tmp_path, monkeypatch, (800, 1000), answer)
    assert [(r["x"], r["y"], r["width"], r["height"]) for r in result] == [(100, 100, 600, 400)]
