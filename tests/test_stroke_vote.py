"""What the cleaning may erase in a balloon and what it must leave alone."""
import cv2
import numpy as np
import pytest

from core.ai_text_mask import build_ai_text_mask, complete_dashes, read_strokes
from core.stroke_vote import apply_known_balloon, local_paper, vote_by_shape, vote_strokes

H, W = 260, 380
CENTRE = (190, 130)


def _lettering(rgb, colour=(15, 15, 15), lines=("NO PUEDE", "SER VERDAD"), left=None, scale=0.9, top=CENTRE[1] - 8):
    """Draw the lines and return the network's ideal probability for them."""
    ink = np.zeros((H, W), np.uint8)
    y = top
    for line in lines:
        (width, _), _ = cv2.getTextSize(line, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        x = CENTRE[0] - width // 2 if left is None else left
        cv2.putText(ink, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, 255, 2)
        y += 34
    rgb[ink > 0] = colour
    probability = cv2.dilate(ink, np.ones((3, 3), np.uint8)).astype(np.float32) / 255.0
    return ink > 0, probability


def _balloon(fill, outline, page=(255, 255, 255), axes=(110, 50), thickness=3):
    rgb = np.full((H, W, 3), page, np.uint8)
    cv2.ellipse(rgb, CENTRE, axes, 0, 0, 360, fill, cv2.FILLED)
    border = np.zeros((H, W), np.uint8)
    cv2.ellipse(border, CENTRE, axes, 0, 0, 360, 255, thickness)
    rgb[border > 0] = outline
    return rgb, border > 0


def _selection():
    selection = np.zeros((H, W), np.uint8)
    selection[70:190, 70:310] = 255
    return selection


@pytest.mark.parametrize(("fill", "outline", "text"), [
    ((250, 214, 120), (12, 12, 12), (120, 20, 30)),
    ((18, 16, 20), (235, 235, 240), (245, 245, 245)),
    ((255, 255, 255), (12, 12, 12), (15, 15, 15)),
])
def test_text_beside_the_outline_is_erased_and_the_outline_is_not(fill, outline, text):
    rgb, border = _balloon(fill, outline)
    ink, probability = _lettering(rgb, text)
    mask, _ = build_ai_text_mask(rgb, probability, _selection())
    border &= ~cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    assert not np.any(mask[border])
    assert np.all(mask[ink] > 0)
    # Nor the page beyond it: the halo stays with the letters.
    assert np.count_nonzero(mask) < 0.6 * np.pi * 110 * 50


def test_a_stretch_of_outline_the_network_marked_is_not_lettering():
    rgb, border = _balloon((255, 255, 255), (12, 12, 12), axes=(130, 80))
    ink, probability = _lettering(rgb)
    stretch = border.copy()
    stretch[75:] = False
    assert np.count_nonzero(stretch) > 100
    probability[stretch] = 1.0
    vote = read_strokes(rgb, probability, _selection())
    assert not np.any(vote.letters & border)
    assert np.all(vote.drawing[border])
    assert np.all(vote.letters[ink])


def test_a_dashed_outline_marked_as_text_is_kept():
    rgb = np.full((H, W, 3), 255, np.uint8)
    border = np.zeros((H, W), np.uint8)
    for angle in range(0, 360, 12):
        cv2.ellipse(border, CENTRE, (125, 62), 0, angle, angle + 7, 255, 3)
    rgb[border > 0] = 12
    ink, probability = _lettering(rgb)
    probability = np.maximum(probability, cv2.dilate(border, np.ones((3, 3), np.uint8)) / 255.0).astype(np.float32)
    mask, letters = build_ai_text_mask(rgb, probability, _selection())
    assert np.count_nonzero(mask[border > 0]) < 0.02 * np.count_nonzero(border)
    assert np.all(letters[ink] > 0)
    assert np.all(mask[ink] > 0)


def test_plain_lettering_is_not_taken_for_a_dashed_outline():
    rgb = np.full((H, W, 3), 255, np.uint8)
    ink, probability = _lettering(rgb, lines=("ill - lil", "- iiillil -", "llili - ii"), scale=0.8)
    vote = read_strokes(rgb, probability, _selection())
    assert np.all(vote.letters[ink])
    assert not np.any(vote.drawing)


@pytest.mark.parametrize("contour_size", [13, 23])
def test_the_contour_of_an_outlined_letter_is_still_erased(contour_size):
    """A wide contour is as clean a ring round the letters as paper is."""
    rgb = np.full((H, W, 3), (150, 170, 200), np.uint8)
    core = np.zeros((H, W), np.uint8)
    cv2.putText(core, "BUM", (70, 170), cv2.FONT_HERSHEY_SIMPLEX, 3.2, 255, 10)
    contour = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (contour_size, contour_size))) > 0
    rgb[contour] = (10, 10, 10)
    rgb[core > 0] = (250, 250, 250)
    selection = np.full((H, W), 255, np.uint8)
    mask, _ = build_ai_text_mask(rgb, (core > 0).astype(np.float32), selection)
    assert np.all(mask[contour] > 0)


def test_the_dash_that_ends_a_line_is_erased():
    rgb, border = _balloon((255, 255, 255), (12, 12, 12), axes=(150, 80))
    ink, probability = _lettering(rgb, lines=("ESPERA",), left=75)
    dash = np.zeros((H, W), bool)
    dash[112:115, 184:262] = True
    rgb[dash] = 15
    selection = _selection()
    vote = read_strokes(rgb, probability, selection)
    assert not np.any(vote.drawing[dash])
    mask, letters = build_ai_text_mask(rgb, probability, selection, vote=vote)
    mask = complete_dashes(rgb, mask, letters, (255, 255, 255), selection, drawing=vote.drawing)
    assert np.all(mask[dash] > 0)
    assert not np.any(mask[border])


def test_a_character_left_out_of_the_box_is_not_called_drawing():
    rgb = np.full((H, W, 3), 255, np.uint8)
    ink, probability = _lettering(rgb)
    other = np.zeros((H, W), np.uint8)
    cv2.putText(other, "X", (20, 250), cv2.FONT_HERSHEY_SIMPLEX, 2.4, 255, 5)
    rgb[other > 0] = 15
    vote = vote_strokes(rgb, ink, _selection(), marks=(probability > 0.3) | (other > 0))
    assert not np.any(vote.drawing[other > 0])


def test_ink_the_network_did_not_look_at_has_no_vote():
    rgb, border = _balloon((255, 255, 255), (12, 12, 12), axes=(130, 80))
    ink, _ = _lettering(rgb)
    marks = ink | (border & (np.arange(H)[:, None] < 75))
    segmented = np.zeros((H, W), bool)
    segmented[60:200] = True
    vote = vote_strokes(rgb, marks, _selection(), segmented)
    assert not np.any(vote.letters & border)
    assert np.all(vote.letters[ink])


def test_over_art_nothing_is_decided():
    rng = np.random.default_rng(3)
    rgb = cv2.resize(rng.integers(0, 255, (26, 38, 3), np.uint8), (W, H), interpolation=cv2.INTER_NEAREST)
    ink, _ = _lettering(rgb)
    vote = vote_strokes(rgb, ink, _selection())
    assert vote.paper is None
    assert not np.any(vote.drawing)
    assert np.array_equal(vote.letters, ink)


def test_paper_is_read_inside_a_small_balloon():
    rgb, _ = _balloon((250, 214, 120), (12, 12, 12), axes=(62, 24), thickness=2)
    ink, _ = _lettering(rgb, lines=("AY NO",), scale=0.6, top=CENTRE[1] + 7)
    paper = local_paper(cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32), ink)
    assert paper is not None
    expected = cv2.cvtColor(np.uint8([[[250, 214, 120]]]), cv2.COLOR_RGB2LAB)[0, 0]
    assert np.linalg.norm(paper[CENTRE[1], CENTRE[0]] - expected) < 6


def test_a_letter_that_only_touches_the_outline_is_still_lettering():
    rgb, border = _balloon((255, 255, 255), (12, 12, 12), axes=(130, 80))
    ink, _ = _lettering(rgb)
    bar = np.zeros((H, W), bool)
    bar[53:92, 188:194] = True  # an «l» hanging from the top of the outline
    rgb[bar] = 15
    vote = vote_strokes(rgb, ink | bar, _selection() | (bar * np.uint8(255)))
    assert np.mean(vote.letters[bar & ~border]) > 0.9
    assert np.mean(vote.drawing[border]) > 0.95


def test_nothing_to_erase_gives_an_empty_vote():
    rgb = np.full((40, 40, 3), 255, np.uint8)
    empty = np.zeros((40, 40), bool)
    vote = vote_strokes(rgb, empty, np.full((40, 40), 255, np.uint8))
    assert not np.any(vote.letters) and not np.any(vote.drawing)


def _page(colour=255):
    """A page that is not paper: vertical stripes, as speed lines."""
    rgb = np.full((H, W, 3), colour, np.uint8)
    rgb[:, ::9] = (150, 90, 60)
    rgb[:, 1::9] = (90, 60, 120)
    return rgb


def _marks(*parts):
    marks = np.zeros((H, W), np.uint8)
    for part in parts:
        marks |= part.astype(np.uint8)
    return cv2.dilate(marks, np.ones((3, 3), np.uint8)).astype(np.float32)


@pytest.mark.parametrize(("arc", "gap"), [(45, 15), (4, 5)])
def test_long_dashes_and_dots_round_the_text_are_an_outline(arc, gap):
    rgb = np.full((H, W, 3), 255, np.uint8)
    border = np.zeros((H, W), np.uint8)
    for angle in range(0, 360, arc + gap):
        cv2.ellipse(border, CENTRE, (125, 62), 0, angle, angle + arc, 255, 3)
    rgb[border > 0] = 12
    ink, _ = _lettering(rgb)
    mask, _ = build_ai_text_mask(rgb, _marks(ink, border > 0), _selection())
    assert not np.any(mask[border > 0])
    assert np.all(mask[ink] > 0)


def test_a_dashed_rectangle_keeps_its_corners():
    rgb = np.full((H, W, 3), 255, np.uint8)
    border = np.zeros((H, W), bool)
    cv2.rectangle(rgb, (85, 80), (295, 180), (12, 12, 12), 3)
    rgb[:, 106:290:20] = 255
    rgb[:, 107:290:20] = 255
    for x in range(108, 290, 20):
        rgb[:, x:x + 5] = 255
    for y in range(100, 170, 20):
        rgb[y:y + 6] = 255
    border = rgb[..., 0] < 100
    ink, _ = _lettering(rgb)
    mask, _ = build_ai_text_mask(rgb, _marks(ink, border), _selection())
    assert not np.any(mask[border])
    assert np.all(mask[ink] > 0)


def test_text_that_fills_a_balloon_over_art():
    """No ring of paper round the letters: the balloon's own shape decides."""
    rgb = _page()
    cv2.ellipse(rgb, CENTRE, (92, 44), 0, 0, 360, (18, 16, 20), cv2.FILLED)
    border = np.zeros((H, W), np.uint8)
    cv2.ellipse(border, CENTRE, (92, 44), 0, 0, 360, 255, 3)
    rgb[border > 0] = (235, 235, 240)
    ink, probability = _lettering(rgb, (245, 245, 245))
    vote = read_strokes(rgb, probability, _selection())
    clear = (border > 0) & (cv2.dilate(ink.astype(np.uint8), np.ones((5, 5), np.uint8)) == 0)
    assert vote.inside is not None
    assert np.mean(vote.drawing[clear]) > 0.98
    assert np.mean(vote.letters[ink & (border == 0)]) > 0.98


def test_a_line_the_network_missed_is_completed_inside_a_known_balloon():
    rgb = _page()
    cv2.ellipse(rgb, CENTRE, (110, 50), 0, 0, 360, (255, 255, 255), cv2.FILLED)
    cv2.ellipse(rgb, CENTRE, (110, 50), 0, 0, 360, (12, 12, 12), 3)
    ink, probability = _lettering(rgb)
    probability[CENTRE[1]:] = 0
    vote = read_strokes(rgb, probability, _selection())
    mask = apply_known_balloon(np.zeros((H, W), np.uint8), vote)
    assert np.all(mask[ink] > 0)
    assert not np.any(mask[vote.drawing])


def test_the_scallops_of_a_cloud_are_not_taken_for_lettering():
    rgb = _page()
    angles = np.linspace(0, 2 * np.pi, 720, endpoint=False)
    reach = 1 + 0.13 * np.abs(np.sin(5.5 * angles))
    cloud = np.column_stack((
        CENTRE[0] + 112 * reach * np.cos(angles), CENTRE[1] + 56 * reach * np.sin(angles),
    )).astype(np.int32)
    cv2.fillPoly(rgb, [cloud], (255, 255, 255))
    border = np.zeros((H, W), np.uint8)
    cv2.polylines(border, [cloud], True, 255, 3)
    rgb[border > 0] = 12
    ink, probability = _lettering(rgb)
    mask, _ = build_ai_text_mask(rgb, probability, _selection())
    assert not np.any(mask[border > 0])
    assert np.all(mask[ink] > 0)


def test_without_the_network_only_a_recognised_balloon_is_decided():
    rgb, border = _balloon((255, 255, 255), (12, 12, 12), page=(120, 90, 160))
    ink, _ = _lettering(rgb)
    rows, columns = np.nonzero(ink)
    selection = np.zeros((H, W), np.uint8)
    selection[rows.min() - 4:rows.max() + 5, columns.min() - 4:columns.max() + 5] = 255
    vote = vote_by_shape(rgb, selection)
    assert np.mean(vote.letters[ink]) > 0.99
    assert np.all(vote.drawing[border])
    loose = np.full((H, W, 3), 255, np.uint8)
    _lettering(loose)
    vote = vote_by_shape(loose, _selection())
    assert vote.inside is None
    assert not np.any(vote.letters) and not np.any(vote.drawing)


def test_text_of_the_box_outside_the_balloon_is_still_erased():
    rgb, border = _balloon((255, 255, 255), (12, 12, 12), page=(170, 200, 230), axes=(110, 50))
    ink, probability = _lettering(rgb)
    out = np.zeros((H, W), np.uint8)
    cv2.putText(out, "ah", (150, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 255, 2)
    rgb[out > 0] = 15
    selection = np.zeros((H, W), np.uint8)
    selection[10:190, 70:310] = 255
    mask, _ = build_ai_text_mask(rgb, np.maximum(probability, _marks(out > 0)), selection)
    assert np.all(mask[(out > 0) | ink] > 0)
    assert not np.any(mask[border])


def test_a_drawing_inside_the_balloon_is_not_text():
    rgb, _ = _balloon((255, 255, 255), (12, 12, 12), page=(120, 90, 160), axes=(150, 100))
    ink, probability = _lettering(rgb)
    face = np.zeros((H, W), np.uint8)
    cv2.circle(face, (190, 192), 14, 255, 2)
    cv2.line(face, (110, 78), (270, 80), 255, 2)
    rgb[face > 0] = 15
    selection = np.zeros((H, W), np.uint8)
    selection[60:215, 70:310] = 255
    vote = read_strokes(rgb, probability, selection)
    assert vote.inside is not None
    assert np.all(vote.letters[ink])
    assert not np.any(vote.letters[face > 0])


def test_rows_of_full_stops_are_not_an_outline():
    rgb = np.full((H, W, 3), 255, np.uint8)
    ink = np.zeros((H, W), np.uint8)
    for y in (100, 130, 160):
        for x in range(130, 250, 12):
            cv2.circle(ink, (x, y), 2, 255, cv2.FILLED)
    rgb[ink > 0] = 12
    vote = read_strokes(rgb, _marks(ink > 0), _selection())
    assert np.all(vote.letters[ink > 0])


def test_the_black_line_round_a_white_halo_is_not_a_balloon():
    rgb = _page((200, 120, 90))
    core = np.zeros((H, W), np.uint8)
    cv2.putText(core, "BOOM", (40, 165), cv2.FONT_HERSHEY_SIMPLEX, 3.0, 255, 14)
    disc = lambda size: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    halo = cv2.dilate(core, disc(17)) > 0
    line = cv2.dilate(core, disc(25)) > 0
    rgb[line], rgb[halo], rgb[core > 0] = (10, 10, 10), (255, 255, 255), (200, 30, 30)
    probability = ((core > 0) | (line & ~halo)).astype(np.float32)
    vote = read_strokes(rgb, probability, np.full((H, W), 255, np.uint8))
    assert vote.inside is None


@pytest.mark.parametrize("axes", [(140, 78), (150, 92)])
def test_a_dashed_cloud_marked_as_text_keeps_its_outline(axes):
    """The dashes in its valleys lie off the hull."""
    rgb = np.full((H, W, 3), 255, np.uint8)
    angles = np.linspace(0, 2 * np.pi, 1440, endpoint=False)
    reach = 0.96 + 0.09 * np.abs(np.sin(5 * angles + 0.4))
    points = np.column_stack((
        CENTRE[0] + axes[0] * reach * np.cos(angles), CENTRE[1] + axes[1] * reach * np.sin(angles),
    ))
    along = np.cumsum(np.linalg.norm(np.diff(points, axis=0, prepend=points[:1]), axis=1))
    border = np.zeros((H, W), np.uint8)
    for start, end, where in zip(points[:-1], points[1:], along):
        if where % 24 < 16:
            cv2.line(border, tuple(start.astype(int).tolist()), tuple(end.astype(int).tolist()), 255, 2)
    rgb[border > 0] = 12
    ink, _ = _lettering(rgb)
    mask, _ = build_ai_text_mask(rgb, _marks(ink, border > 0), _selection())
    assert np.count_nonzero(mask[border > 0]) < 0.03 * np.count_nonzero(border)
    assert np.all(mask[ink] > 0)
