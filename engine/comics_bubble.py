"""Speech bubble geometry detection: finds the actual interior of a comic
speech bubble from an OCR bounding box.

The core problem: an OCR bounding box hugs the detected glyph clusters
tightly, not the full speech bubble. This means:
1. Text placed at the bbox edge risks overlapping the bubble's border or
   tail — a speech bubble's white area is usually 20–40% larger than the
   region Cloud Vision detected text in.
2. An inpainting mask sized to the bbox rectangle is too large — it erases
   parts of the bubble border, leaving a visible seam after reconstruction.

Both problems are fixed by detecting the actual bubble interior via flood
fill. Starting from the center of an expanded search region (35% beyond
the bbox in each direction, to reach the full bubble), the fill finds all
pixels connected to the center that share its color within a tolerance.
The fill's bounding box is the bubble interior; shape-appropriate margins
give the typesetter a safely-centered text area; the fill's shape guides
the mask builder in comics_inpaint.py.

This module only reads pixels and returns geometry. Mutation lives in
comics_redraw.py and comics_inpaint.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from PIL import Image

BubbleShape = Literal["oval", "rectangular", "thought", "irregular", "unknown"]

# Color tolerance per channel for the flood fill. Within 35/255 ≈ 14% of
# the seed pixel's color. Comic bubble interiors vary (white, cream, light
# gray, shaded bubbles) but are near-uniform. This threshold stops at dark
# outline strokes without leaking into neighboring elements.
_FLOOD_FILL_TOLERANCE = 35

# Fraction of the bbox to expand in each direction for the search region.
# The OCR bbox hugs only the glyph clusters; the full bubble usually
# extends 20–40% further in every direction.
_EXPAND_PCT = 0.35

# If the flood fill covers fewer than this fraction of the expanded crop,
# the center likely landed on a character, panel border, or non-bubble
# element — the fallback geometry is used instead.
_MIN_FILL_FRACTION = 0.18


@dataclass
class BubbleGeometry:
    """The detected shape and usable text rectangle for one speech bubble.

    `usable_rect` is (left, top, right, bottom) in image pixel coordinates
    — the rectangle where text can safely be placed without overlapping the
    bubble border, tail, or the surrounding artwork.

    `confidence` 0–1: how much of the original OCR bbox was covered by the
    flood fill. Low confidence means detection was unreliable; the geometry
    still provides a reasonable margin-based approximation, just one not
    fitted to the actual bubble shape.
    """

    shape: BubbleShape
    usable_rect: tuple[int, int, int, int]
    confidence: float

    @property
    def usable_width(self) -> int:
        return max(0, self.usable_rect[2] - self.usable_rect[0])

    @property
    def usable_height(self) -> int:
        return max(0, self.usable_rect[3] - self.usable_rect[1])

    def center(self) -> tuple[int, int]:
        l, t, r, b = self.usable_rect
        return (l + r) // 2, (t + b) // 2


def _flood_fill(crop: np.ndarray, cy: int, cx: int, tolerance: int) -> np.ndarray:
    """C++-speed flood fill via cv2.floodFill with FLOODFILL_MASK_ONLY.

    Returns a boolean mask (H × W) where True marks pixels reachable from
    (cy, cx) that fall within `tolerance` per channel of the seed pixel.
    8-connectivity and FIXED_RANGE (compare each neighbor against the
    seed, not the previous neighbor) prevents color-gradient leakage across
    subtle shading in the bubble interior.

    Falls back to a pure-NumPy BFS when cv2 is unavailable; that path is
    slower but correct for smaller crops.
    """
    h, w = crop.shape[:2]
    if h == 0 or w == 0:
        return np.zeros((h, w), dtype=bool)

    try:
        import cv2

        # cv2.floodFill expects a contiguous array and mutates the source
        # image even with FLOODFILL_MASK_ONLY, so we work on a copy.
        # The tolerance is symmetric per-channel; channel order (RGB vs
        # BGR) does not affect which pixels are accepted.
        mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
        lo = (tolerance, tolerance, tolerance)
        hi = (tolerance, tolerance, tolerance)
        img_copy = np.ascontiguousarray(crop)
        flags = cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | 8
        cv2.floodFill(img_copy, mask, (cx, cy), 1, lo, hi, flags)
        return mask[1:-1, 1:-1].astype(bool)

    except Exception:  # noqa: BLE001 — cv2 unavailable or error; fall back
        seed_color = crop[cy, cx].astype(float)
        diff = np.abs(crop.astype(float) - seed_color)
        passable = np.all(diff <= tolerance, axis=2)
        visited = np.zeros((h, w), dtype=bool)
        if not passable[cy, cx]:
            return visited
        stack: list[tuple[int, int]] = [(cy, cx)]
        visited[cy, cx] = True
        while stack:
            y, x = stack.pop()
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1),
                           (-1, -1), (-1, 1), (1, -1), (1, 1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and passable[ny, nx]:
                    visited[ny, nx] = True
                    stack.append((ny, nx))
        return visited


def _classify_shape(fill_mask: np.ndarray) -> BubbleShape:
    """Classifies bubble shape from the fill mask's rectangularity ratio.

    Rectangularity = fill pixels / fill bounding box area.
    - ≥ 0.82 → rectangular (the fill nearly covers its own bbox, typical
      for a hard-edged dialogue box or panel border).
    - 0.60–0.82, aspect ~1 → thought (round cloud-like bubble).
    - 0.60–0.82, aspect ≠ 1 → oval (the common speech bubble shape, wider
      than tall for most panels).
    - 0.40–0.60 → irregular (jagged shout bubble, complex outline).
    - < 0.40 → unknown.
    """
    rows = np.any(fill_mask, axis=1)
    cols = np.any(fill_mask, axis=0)
    if not rows.any() or not cols.any():
        return "unknown"

    r_indices = np.where(rows)[0]
    c_indices = np.where(cols)[0]
    r_min, r_max = int(r_indices[0]), int(r_indices[-1])
    c_min, c_max = int(c_indices[0]), int(c_indices[-1])

    fill_h = r_max - r_min + 1
    fill_w = c_max - c_min + 1
    bbox_area = max(1, fill_h * fill_w)
    fill_area = int(fill_mask[r_min : r_max + 1, c_min : c_max + 1].sum())
    rectangularity = fill_area / bbox_area
    aspect = fill_w / max(1, fill_h)

    if rectangularity >= 0.82:
        return "rectangular"
    elif rectangularity >= 0.60:
        return "thought" if 0.75 <= aspect <= 1.35 else "oval"
    elif rectangularity >= 0.40:
        return "irregular"
    else:
        return "unknown"


def _margins_for_shape(shape: BubbleShape, fill_w: int, fill_h: int) -> tuple[int, int]:
    """Returns (margin_x, margin_y) in pixels appropriate for the shape.

    Oval: 15% per side horizontally — an ellipse narrows significantly
    toward its top and bottom thirds, so the inscribed rectangle must be
    narrower than the full bounding box. The vertical margin is smaller
    because the oval is widest at its center height.

    Rectangular: 9% per side — a simple safe inset from straight edges.

    Thought/irregular: slightly more than oval since the cloud-like or
    jagged outline eats more space on each side.
    """
    fractions: dict[BubbleShape, tuple[float, float]] = {
        "oval": (0.15, 0.12),
        "thought": (0.17, 0.15),
        "rectangular": (0.09, 0.09),
        "irregular": (0.14, 0.13),
        "unknown": (0.12, 0.11),
    }
    fx, fy = fractions.get(shape, (0.12, 0.11))
    return max(5, int(fill_w * fx)), max(5, int(fill_h * fy))


def _usable_rect_from_fill(
    fill_mask: np.ndarray,
    shape: BubbleShape,
    offset_x: int,
    offset_y: int,
) -> tuple[int, int, int, int]:
    """Converts a flood-fill result to a usable text rect in image coords."""
    rows = np.any(fill_mask, axis=1)
    cols = np.any(fill_mask, axis=0)
    r_indices = np.where(rows)[0]
    c_indices = np.where(cols)[0]
    r_min, r_max = int(r_indices[0]), int(r_indices[-1])
    c_min, c_max = int(c_indices[0]), int(c_indices[-1])

    fill_w = c_max - c_min + 1
    fill_h = r_max - r_min + 1
    mx, my = _margins_for_shape(shape, fill_w, fill_h)

    left = offset_x + c_min + mx
    top = offset_y + r_min + my
    right = offset_x + c_max + 1 - mx
    bottom = offset_y + r_max + 1 - my

    # Minimum 20px usable area; use a centered fallback if smaller.
    if right - left < 20 or bottom - top < 20:
        cx = offset_x + (c_min + c_max) // 2
        cy = offset_y + (r_min + r_max) // 2
        half = max(10, min(fill_w, fill_h) // 4)
        return cx - half, cy - half, cx + half, cy + half

    return int(left), int(top), int(right), int(bottom)


def _fallback_geometry(bbox: dict) -> BubbleGeometry:
    """Fixed-margin fallback when flood fill finds nothing usable.

    Still better than the raw bbox: text at bbox edges (the previous
    behavior) is the core problem this module exists to fix.
    """
    bx, by = int(bbox["x"]), int(bbox["y"])
    bw, bh = int(bbox["width"]), int(bbox["height"])
    mx = max(5, int(bw * 0.11))
    my = max(5, int(bh * 0.11))
    return BubbleGeometry(
        shape="unknown",
        usable_rect=(bx + mx, by + my, bx + bw - mx, by + bh - my),
        confidence=0.0,
    )


def detect_bubble_geometry(
    image: Image.Image,
    bbox: dict,
    expand_pct: float = _EXPAND_PCT,
    tolerance: int = _FLOOD_FILL_TOLERANCE,
) -> BubbleGeometry:
    """Detects the shape and usable text area for one speech bubble.

    Expands the OCR bbox by `expand_pct` in each direction (the OCR box
    only covers the detected glyph clusters, not the full bubble border),
    flood-fills from the expanded region's center, then classifies the
    fill's shape and derives a usable text rectangle with shape-appropriate
    margins.

    Always returns a valid BubbleGeometry. Never raises.
    """
    img_w, img_h = image.size
    bx, by = int(bbox["x"]), int(bbox["y"])
    bw, bh = int(bbox["width"]), int(bbox["height"])

    ex = int(bw * expand_pct)
    ey = int(bh * expand_pct)
    sx = max(0, bx - ex)
    sy = max(0, by - ey)
    rx = min(img_w, bx + bw + ex)
    ry = min(img_h, by + bh + ey)

    if rx <= sx or ry <= sy:
        return _fallback_geometry(bbox)

    try:
        crop = np.asarray(image.crop((sx, sy, rx, ry)), dtype=np.uint8)
        if crop.ndim == 2:
            crop = np.stack([crop] * 3, axis=2)
        elif crop.shape[2] == 4:
            crop = crop[..., :3]
        if crop.ndim != 3 or crop.shape[2] != 3:
            return _fallback_geometry(bbox)

        h, w = crop.shape[:2]
        cy_local, cx_local = h // 2, w // 2
        fill_mask = _flood_fill(crop, cy_local, cx_local, tolerance)

        fill_fraction = float(fill_mask.sum()) / max(1, h * w)
        if fill_fraction < _MIN_FILL_FRACTION:
            return _fallback_geometry(bbox)

        shape = _classify_shape(fill_mask)
        usable_rect = _usable_rect_from_fill(fill_mask, shape, sx, sy)

        # Confidence: fraction of the OCR bbox pixels the fill covered.
        # High coverage means the fill genuinely found the bubble interior,
        # not just an adjacent uniform region.
        bbox_rows_sl = fill_mask[
            max(0, by - sy) : min(h, by + bh - sy),
            max(0, bx - sx) : min(w, bx + bw - sx),
        ]
        bbox_coverage = float(bbox_rows_sl.sum()) / max(1, bw * bh)
        confidence = min(1.0, bbox_coverage)

    except Exception:  # noqa: BLE001 — geometry detection never crashes a redraw
        return _fallback_geometry(bbox)

    return BubbleGeometry(shape=shape, usable_rect=usable_rect, confidence=confidence)
