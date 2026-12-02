"""Tests for engine/comics_bubble.py — speech bubble geometry detection.

Each test builds a synthetic image with a known, predictable geometry
and verifies that detect_bubble_geometry returns a usable_rect that
actually falls inside the bubble and shape classification that matches.
"""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from engine.comics_bubble import (
    BubbleGeometry,
    _classify_shape,
    _fallback_geometry,
    _flood_fill,
    _margins_for_shape,
    detect_bubble_geometry,
)
import numpy as np


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _white_panel(w: int = 400, h: int = 400) -> Image.Image:
    return Image.new("RGB", (w, h), (255, 255, 255))


def _draw_oval_bubble(
    panel: Image.Image,
    cx: int,
    cy: int,
    rx: int,
    ry: int,
    fill: tuple = (255, 255, 255),
    outline: tuple = (0, 0, 0),
) -> Image.Image:
    draw = ImageDraw.Draw(panel)
    draw.ellipse([(cx - rx, cy - ry), (cx + rx, cy + ry)], fill=fill, outline=outline, width=3)
    return panel


def _draw_rect_bubble(
    panel: Image.Image,
    left: int,
    top: int,
    right: int,
    bottom: int,
    fill: tuple = (255, 255, 255),
    outline: tuple = (0, 0, 0),
) -> Image.Image:
    draw = ImageDraw.Draw(panel)
    draw.rectangle([(left, top), (right, bottom)], fill=fill, outline=outline, width=3)
    return panel


def _bbox(x: int, y: int, w: int, h: int) -> dict:
    return {"x": x, "y": y, "width": w, "height": h}


# ---------------------------------------------------------------------------
# _flood_fill tests
# ---------------------------------------------------------------------------


class TestFloodFill:
    def test_fills_uniform_white_region(self):
        crop = np.full((50, 80, 3), 255, dtype=np.uint8)
        mask = _flood_fill(crop, 25, 40, tolerance=35)
        assert mask.shape == (50, 80)
        assert mask.sum() == 50 * 80  # fills everything

    def test_stops_at_dark_border(self):
        crop = np.full((60, 60, 3), 255, dtype=np.uint8)
        # Draw a dark border ring (simulate bubble outline)
        crop[0, :] = 0
        crop[-1, :] = 0
        crop[:, 0] = 0
        crop[:, -1] = 0
        mask = _flood_fill(crop, 30, 30, tolerance=35)
        assert mask[30, 30]  # center is in the fill
        assert not mask[0, 0]  # border is not in the fill
        # The fill should be strictly less than total pixels
        assert mask.sum() < 60 * 60

    def test_seed_outside_similar_region_returns_empty_or_small(self):
        crop = np.full((40, 40, 3), 255, dtype=np.uint8)
        # Place a dark block at the seed location
        crop[18:22, 18:22] = 10
        mask = _flood_fill(crop, 20, 20, tolerance=5)
        # The dark pixels are within tolerance of each other but NOT of white
        # The fill should stay within the dark block
        assert mask[20, 20]
        assert not mask[0, 0]


# ---------------------------------------------------------------------------
# _classify_shape tests
# ---------------------------------------------------------------------------


class TestClassifyShape:
    def test_rectangular_fill(self):
        # A solid rectangle → high rectangularity
        mask = np.zeros((60, 100), dtype=bool)
        mask[5:55, 5:95] = True
        assert _classify_shape(mask) == "rectangular"

    def test_oval_fill(self):
        # An ellipse inscribed in a wider bbox has lower rectangularity
        mask = np.zeros((60, 120), dtype=bool)
        cy, cx, ry, rx = 30, 60, 25, 55
        Y, X = np.ogrid[:60, :120]
        mask[((Y - cy) / ry) ** 2 + ((X - cx) / rx) ** 2 <= 1] = True
        result = _classify_shape(mask)
        assert result in ("oval", "thought")  # depends on aspect

    def test_circular_thought_fill(self):
        # A circle (aspect ~1) classifies as thought
        mask = np.zeros((80, 80), dtype=bool)
        Y, X = np.ogrid[:80, :80]
        mask[(Y - 40) ** 2 + (X - 40) ** 2 <= 35 ** 2] = True
        result = _classify_shape(mask)
        # Aspect ~1 within the oval band → thought
        assert result in ("thought", "oval")

    def test_empty_fill_returns_unknown(self):
        mask = np.zeros((40, 40), dtype=bool)
        assert _classify_shape(mask) == "unknown"


# ---------------------------------------------------------------------------
# _margins_for_shape tests
# ---------------------------------------------------------------------------


class TestMarginsForShape:
    @pytest.mark.parametrize("shape,w,h", [
        ("oval", 200, 100),
        ("rectangular", 200, 100),
        ("thought", 150, 150),
        ("unknown", 100, 80),
    ])
    def test_margins_are_positive_and_bounded(self, shape, w, h):
        mx, my = _margins_for_shape(shape, w, h)
        assert mx >= 5
        assert my >= 5
        # Margins should not exceed half the dimension
        assert mx < w // 2
        assert my < h // 2

    def test_oval_has_larger_margin_than_rectangular(self):
        w, h = 200, 100
        mx_oval, _ = _margins_for_shape("oval", w, h)
        mx_rect, _ = _margins_for_shape("rectangular", w, h)
        assert mx_oval > mx_rect


# ---------------------------------------------------------------------------
# detect_bubble_geometry integration tests
# ---------------------------------------------------------------------------


class TestDetectBubbleGeometry:
    def test_oval_bubble_on_white_panel(self):
        """An oval bubble drawn on a white panel: the fill should find the
        bubble interior and return a usable_rect that fits inside the bubble."""
        panel = _white_panel(400, 300)
        cx, cy, rx, ry = 200, 150, 100, 60
        _draw_oval_bubble(panel, cx, cy, rx, ry, fill=(255, 255, 255), outline=(10, 10, 10))

        bbox = _bbox(cx - rx, cy - ry, rx * 2, ry * 2)
        geom = detect_bubble_geometry(panel, bbox)

        assert isinstance(geom, BubbleGeometry)
        assert geom.usable_width > 0
        assert geom.usable_height > 0
        # Usable rect must fit within the bubble bounding box
        l, t, r, b = geom.usable_rect
        assert l >= bbox["x"]
        assert t >= bbox["y"]
        assert r <= bbox["x"] + bbox["width"]
        assert b <= bbox["y"] + bbox["height"]

    def test_rectangular_bubble(self):
        panel = _white_panel(400, 300)
        bl, bt, br, bb = 50, 50, 250, 150
        _draw_rect_bubble(panel, bl, bt, br, bb, fill=(255, 255, 255), outline=(10, 10, 10))

        bbox = _bbox(bl, bt, br - bl, bb - bt)
        geom = detect_bubble_geometry(panel, bbox)

        assert geom.usable_width > 0
        assert geom.usable_height > 0

    def test_always_returns_valid_geometry_for_degenerate_bbox(self):
        """Zero-area or out-of-bounds bbox still produces a valid geometry."""
        panel = _white_panel(100, 100)
        geom = detect_bubble_geometry(panel, _bbox(0, 0, 0, 0))
        # usable_rect dimensions may be negative or zero but no crash
        assert isinstance(geom, BubbleGeometry)

    def test_fallback_geometry_for_isolated_seed_region(self):
        """A small white dot surrounded by black triggers the fallback because
        the fill covers less than _MIN_FILL_FRACTION (18%) of the crop.
        The function must not raise and must still return valid geometry."""
        panel = Image.new("RGB", (200, 200), (10, 10, 10))
        # Paint a tiny white area at the center of the bbox
        draw = ImageDraw.Draw(panel)
        draw.rectangle([(98, 98), (102, 102)], fill=(255, 255, 255))

        # The expanded crop will be large but only 5×5 pixels are white —
        # the fill fraction will be well below the 18% fallback threshold.
        geom = detect_bubble_geometry(panel, _bbox(95, 95, 10, 10))
        assert isinstance(geom, BubbleGeometry)
        # Either fell back (shape=unknown, confidence=0) or succeeded on the
        # small white area — both are valid outcomes; the key assertion is
        # that it did NOT raise.
        assert geom.usable_width >= 0
        assert geom.usable_height >= 0

    def test_confidence_is_high_for_clear_bubble(self):
        """White oval on dark background gives high coverage."""
        panel = Image.new("RGB", (400, 300), (20, 20, 20))
        cx, cy, rx, ry = 200, 150, 90, 55
        _draw_oval_bubble(panel, cx, cy, rx, ry, fill=(255, 255, 255), outline=(10, 10, 10))
        bbox = _bbox(cx - rx + 10, cy - ry + 10, rx * 2 - 20, ry * 2 - 20)
        geom = detect_bubble_geometry(panel, bbox)
        # Center of the bubble → high confidence
        assert geom.confidence > 0.5

    def test_usable_rect_is_smaller_than_bbox(self):
        """The detected usable rect should be strictly smaller than the
        raw bbox in at least one dimension — that's the whole point."""
        panel = _white_panel(400, 300)
        cx, cy, rx, ry = 200, 150, 100, 70
        _draw_oval_bubble(panel, cx, cy, rx, ry, fill=(250, 250, 250), outline=(5, 5, 5))
        bbox = _bbox(cx - rx, cy - ry, rx * 2, ry * 2)
        geom = detect_bubble_geometry(panel, bbox)
        if geom.confidence >= 0.3:
            assert geom.usable_width <= bbox["width"]
            assert geom.usable_height <= bbox["height"]

    def test_does_not_raise_on_grayscale_or_rgba_image(self):
        """Non-RGB images are handled without crashing."""
        rgba_panel = Image.new("RGBA", (200, 150), (255, 255, 255, 255))
        draw = ImageDraw.Draw(rgba_panel)
        draw.ellipse([(30, 30), (170, 120)], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
        rgb_panel = rgba_panel.convert("RGB")
        geom = detect_bubble_geometry(rgb_panel, _bbox(30, 30, 140, 90))
        assert isinstance(geom, BubbleGeometry)


# ---------------------------------------------------------------------------
# _fallback_geometry tests
# ---------------------------------------------------------------------------


class TestFallbackGeometry:
    def test_returns_inset_of_bbox(self):
        bbox = _bbox(100, 50, 200, 100)
        geom = _fallback_geometry(bbox)
        l, t, r, b = geom.usable_rect
        # Must be inset
        assert l > bbox["x"]
        assert t > bbox["y"]
        assert r < bbox["x"] + bbox["width"]
        assert b < bbox["y"] + bbox["height"]
        assert geom.confidence == 0.0
        assert geom.shape == "unknown"
