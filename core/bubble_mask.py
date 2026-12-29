"""Colour-connected balloon reconstruction inspired by Bubble_Mask.atn.

Photoshop Grow follows adjacent similar colours, not a fixed dilation. Here
an eroded core validates each connected background before its glyph holes are
filled. No convex hull can bridge neighbouring balloons or concave outlines.
"""
from __future__ import annotations

import cv2
import numpy as np

from core.channel_ops import channels_max


def protect_flat_balloon_border(
    rgb: np.ndarray, mask: np.ndarray, selection: np.ndarray, colour,
) -> np.ndarray:
    """Clip a completed automatic mask to supported background interiors.

    Close gaps in the contrasting *barriers*, rather than growing the light
    background across disconnected impact strokes. Filling the resulting
    interior's holes recovers lettering without a convex hull across its
    crown. This also works when the balloon is cut by the image frame.
    """
    if colour is None or rgb.shape[:2] != mask.shape or mask.shape != selection.shape:
        return mask
    masked = int(np.count_nonzero(mask))
    if not masked or not np.any(selection):
        return mask
    difference = channels_max(np.abs(rgb.astype(np.int16) - np.asarray(colour, np.int16)))
    foreground = np.where(difference > 12, 255, 0).astype(np.uint8)
    scale = min(mask.shape)
    gap_size = max(5, min(41, int(round(scale * .045)) | 1))
    barriers = cv2.morphologyEx(
        foreground, cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (gap_size, gap_size)),
    )
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.bitwise_not(barriers), 8)
    safe = np.zeros_like(mask)
    minimum_area = max(128, int(np.count_nonzero(selection) * .10))
    inset = max(2, min(6, int(round(scale * .008))))
    inset_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (inset * 2 + 1, inset * 2 + 1))
    nearby_strokes = cv2.dilate(foreground, inset_kernel)
    for label in range(1, count):
        x, y, width, height, area = (int(value) for value in stats[label])
        if area < minimum_area:
            continue
        component = np.where(labels[y:y + height, x:x + width] == label, 255, 0).astype(np.uint8)
        contours, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        filled = np.zeros_like(mask)
        cv2.drawContours(filled[y:y + height, x:x + width], contours, -1, 255, cv2.FILLED)
        # Reject thin islands and candidates unrelated to the approved text.
        if area < np.count_nonzero(filled) * .45:
            continue
        if np.count_nonzero((filled > 0) & (mask > 0)) < max(8, masked * .04):
            continue
        ring = cv2.subtract(cv2.dilate(filled, np.ones((3, 3), np.uint8)), filled) > 0
        # A plain crop frame is not a balloon outline. Require visible source
        # strokes near the boundary, including across narrow gaps between rays;
        # the artificially closed gaps alone are not proof.
        if np.count_nonzero(ring) < 16 or np.mean(nearby_strokes[ring] > 0) < .55:
            continue
        interior = cv2.erode(filled, inset_kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
        np.maximum(safe, interior, out=safe)
    # If contour evidence cannot explain most of the text, retain the existing
    # path for gradients, open annotations and tightly cut glyph selections.
    if np.count_nonzero((safe > 0) & (mask > 0)) < masked * .65:
        return mask
    return cv2.bitwise_and(mask, safe)


def _touching_glyph_pockets(
    rgb: np.ndarray, silhouette: np.ndarray, difference: np.ndarray,
    selected: np.ndarray, interior_area: int,
) -> np.ndarray:
    """Return text-sized concavities cut into a balloon by glyphs on its outline.

    A pocket must lie inside the text box, be no larger than the lettering
    already enclosed by the balloon and share its ink colour. Tails, concave
    outlines and artwork beside the balloon differ in size or colour and
    stay protected.
    """
    pockets = np.zeros_like(silhouette)
    contours, _ = cv2.findContours(silhouette, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours or not np.any(selected):
        return pockets
    hull = np.zeros_like(silhouette)
    cv2.drawContours(hull, [cv2.convexHull(np.concatenate(contours, axis=0))], -1, 255, cv2.FILLED)
    concave = cv2.bitwise_and(hull, cv2.bitwise_not(silhouette))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(concave, 8)
    candidates = []
    for label in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[label])
        if area < 12 or min(w, h) < 4 or area > interior_area * .12:
            continue
        pocket = labels[y:y+h, x:x+w] == label
        if np.count_nonzero(pocket & selected[y:y+h, x:x+w]) < area * .9:
            continue
        strong = pocket & (difference[y:y+h, x:x+w] > 20)
        if np.count_nonzero(strong) < area * .45:
            continue
        candidates.append((x, y, w, h, area, pocket, strong))
    if not candidates:
        return pockets
    # Reference lettering: islands fully enclosed by the background.
    distance = cv2.distanceTransform(cv2.copyMakeBorder(silhouette, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1]
    enclosed = np.where((silhouette > 0) & (difference > 20), 255, 0).astype(np.uint8)
    n, ink_labels, ink_stats, _ = cv2.connectedComponentsWithStats(enclosed, 8)
    near = np.unique(ink_labels[(enclosed > 0) & (distance < 2.5)])
    reference = [
        item for item in range(1, n)
        if item not in near and 4 <= ink_stats[item, cv2.CC_STAT_AREA] <= interior_area * .2
    ]
    if not reference:
        return pockets
    ink_colour = np.median(rgb[np.isin(ink_labels, reference)].astype(np.int16), axis=0)
    glyph_side = max(int(max(ink_stats[item, cv2.CC_STAT_WIDTH], ink_stats[item, cv2.CC_STAT_HEIGHT]))
                     for item in reference)
    accepted = 0
    for x, y, w, h, area, pocket, strong in candidates:
        if max(w, h) > max(12, glyph_side * 1.6):
            continue
        colour = np.median(rgb[y:y+h, x:x+w][strong].astype(np.int16), axis=0)
        if np.max(np.abs(colour - ink_colour)) > 24:
            continue
        pockets[y:y+h, x:x+w][pocket] = 255
        accepted += area
    # Many accepted pockets mean a concave outline, not lettering.
    if accepted > interior_area * .2:
        pockets[:] = 0
    return pockets


def colour_connected_balloon_mask(rgb: np.ndarray, selection: np.ndarray):
    """Return (glyph mask, flat fill) or None when contour evidence is absent.

    Only complete, closed, flat balloons qualify. Open/gradient/textured areas
    continue through the existing neural-mask pipeline. A tight text selection
    admits connected glyphs just beyond its edge, never a whole nearby balloon.
    """
    if rgb.shape[:2] != selection.shape or not np.any(selection):
        return None
    height, width = selection.shape
    selected = selection > 0
    sx, sy, sw, sh = cv2.boundingRect(selection)
    samples = rgb[selected]
    if samples.shape[0] < 64:
        return None
    # Test dominant colours separately, including grey/tinted/dark balloons.
    quantized = (samples.astype(np.int32) // 8)
    codes = quantized[:, 0] * 1024 + quantized[:, 1] * 32 + quantized[:, 2]
    histogram = np.bincount(codes, minlength=32768)
    merged = np.zeros_like(selection)
    chosen_colour = None
    for code in np.argsort(histogram)[-3:][::-1]:
        if histogram[code] < max(32, samples.shape[0] * .1):
            continue
        colour = np.median(samples[codes == code], axis=0)
        difference = channels_max(np.abs(rgb.astype(np.int16) - colour))
        # ATN Grow tolerance = 3. Keep tiny antialiasing holes for reconstruction.
        background = np.where(difference <= 3, 255, 0).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(background, 8)
        for label in np.unique(labels[selected]):
            if label == 0 or label >= count:
                continue
            x, y, w, h, area = (int(v) for v in stats[label])
            if (x <= 1 or y <= 1 or x + w >= width - 1 or y + h >= height - 1
                    or area < 128):
                continue
            component = np.where(labels[y:y+h, x:x+w] == label, 255, 0).astype(np.uint8)
            contours, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            silhouette = np.zeros_like(component)
            cv2.drawContours(silhouette, contours, -1, 255, cv2.FILLED)
            interior_area = np.count_nonzero(silhouette)
            if (area < interior_area * .58
                    or interior_area < max(200, np.count_nonzero(selected) * .18)
                    or min(w, h) < min(sw, sh) * .55):
                continue
            local_selection = selected[y:y+h, x:x+w]
            overlap = np.count_nonzero((silhouette > 0) & local_selection)
            if overlap < min(np.count_nonzero(selected) * .5, interior_area * .6):
                continue
            distance = cv2.distanceTransform(cv2.copyMakeBorder(component, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1]
            # Two 25px contractions in the ATN discard thin islands. Scale
            # the core test for small editor crops instead of deleting them.
            contract = max(3, min(50, min(w, h) * .08))
            if float(distance.max()) < contract:
                continue
            # A quantized slice of a gradient is not a closed balloon. Require
            # a contrasting enclosing border along most of the silhouette.
            full = np.zeros_like(selection)
            full[y:y+h, x:x+w] = silhouette
            ring = cv2.subtract(cv2.dilate(full, np.ones((5, 5), np.uint8)), full) > 0
            if np.mean(difference[ring] > 20) < .65:
                continue
            # A bold glyph is also a closed flat shape, with its counters as
            # "text". It is an island in a flat field of another colour that
            # fills the text box; a balloon is bordered by outline or artwork.
            beyond = cv2.subtract(cv2.dilate(full, np.ones((13, 13), np.uint8)),
                                  cv2.dilate(full, np.ones((7, 7), np.uint8))) > 0
            ring_colour = np.median(rgb[beyond if np.any(beyond) else ring].astype(np.int16), axis=0)
            if np.mean(channels_max(np.abs(samples.astype(np.int16) - ring_colour)) <= 8) >= .35:
                continue
            local_diff = difference[y:y+h, x:x+w]
            # A glyph touching the outline is a concavity of the background,
            # not a hole. Left alone it is skipped, and every neighbouring
            # glyph within the contour guard of it is skipped in turn.
            pockets = _touching_glyph_pockets(
                rgb[y:y+h, x:x+w], silhouette, local_diff, local_selection, interior_area)
            shape = cv2.bitwise_or(silhouette, pockets)
            inner_distance = cv2.distanceTransform(cv2.copyMakeBorder(shape, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1]
            holes = np.where((shape > 0) & (local_diff > 3), 255, 0).astype(np.uint8)
            n, hole_labels, hole_stats, _ = cv2.connectedComponentsWithStats(holes, 8)
            text = np.zeros_like(holes)
            # A whole-balloon selection is allowed to recover all inner dots;
            # a line selection follows only components near that line.
            reach = max(6, min(24, int(min(sw, sh) * .3)))
            allowed = np.zeros_like(selection)
            allowed[max(0, sy-reach):min(height, sy+sh+reach), max(0, sx-reach):min(width, sx+sw+reach)] = 255
            allowed = allowed[y:y+h, x:x+w] > 0
            for item in range(1, n):
                hx, hy, hw, hh, pixels = (int(v) for v in hole_stats[item])
                if pixels < 2 or pixels > interior_area * .2:
                    continue
                area_of_hole = np.s_[hy:hy+hh, hx:hx+hw]
                component_pixels = hole_labels[area_of_hole] == item
                in_pocket = np.count_nonzero(component_pixels & (pockets[area_of_hole] > 0)) >= pixels * .5
                if not in_pocket:
                    near_contour = np.count_nonzero(component_pixels & (inner_distance[area_of_hole] < 2.5))
                    # An enclosed island is separated from the outline by real
                    # background. Skip specks and slivers hugging the contour,
                    # but keep a glyph that merely sits close to it.
                    if near_contour and (min(hw, hh) < 6 or near_contour > pixels * .15):
                        continue
                if np.count_nonzero(component_pixels & allowed[area_of_hole]) < pixels * .95:
                    continue
                # Reject line-art spanning much of the balloon.
                if (hw > w * .7 and hh < 6) or (hh > h * .7 and hw < 6):
                    continue
                text[area_of_hole][component_pixels] = 255
            if not np.any(text) or np.count_nonzero(text) > interior_area * .35:
                continue
            # A feather on bare ink leaves grey fringes. First cover the full
            # glyph and its antialiasing, then keep a two-pixel contour inset.
            text = cv2.dilate(text, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
            text[inner_distance < 2.0] = 0
            if chosen_colour is not None and np.max(np.abs(chosen_colour - colour)) > 3:
                # One returned fill must never repaint differently coloured
                # neighbours; let the existing per-region fallback handle it.
                return None
            chosen_colour = colour
            np.maximum(merged[y:y+h, x:x+w], text, out=merged[y:y+h, x:x+w])
    if chosen_colour is None or not np.any(merged):
        return None
    return merged, tuple(int(v) for v in chosen_colour)
