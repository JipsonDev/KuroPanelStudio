"""Two balloons drawn touching keep one box each."""
from PIL import Image, ImageDraw

from core.detection_manager import DetectionManager, TextRegion


def _page(*ellipses):
    image = Image.new("RGB", (700, 700), (120, 130, 140))
    draw = ImageDraw.Draw(image)
    for box in ellipses:
        draw.ellipse(box, fill="black")
    for x1, y1, x2, y2 in ellipses:
        draw.ellipse((x1 + 4, y1 + 4, x2 - 4, y2 - 4), fill="white")
    return image


def _boxes(regions):
    return sorted((r.x, r.y, r.width, r.height) for r in regions)


UPPER, LOWER = TextRegion(210, 170, 180, 60, .8), TextRegion(270, 350, 180, 60, .8)
TOUCHING = ((150, 100, 450, 300), (210, 280, 510, 480))


def test_the_box_over_two_touching_balloons_gives_way_to_their_own():
    both = TextRegion(205, 165, 250, 250, .7)
    merged = DetectionManager._merge_same_balloon_lines([both, UPPER, LOWER], _page(*TOUCHING))
    assert _boxes(merged) == _boxes([UPPER, LOWER])


def test_touching_balloons_are_not_joined_and_lines_of_one_are():
    assert DetectionManager._shared_balloon(_page(*TOUCHING), UPPER, LOWER) is False
    assert DetectionManager._shared_balloon(_page((135, 95, 525, 485)), UPPER, LOWER) is True


def test_a_large_box_with_two_lines_of_one_balloon_still_joins_them():
    both = TextRegion(205, 165, 250, 250, .7)
    merged = DetectionManager._merge_same_balloon_lines([both, UPPER, LOWER], _page((130, 80, 530, 500)))
    assert _boxes(merged) == [(205, 165, 250, 250)]
