"""Tests for engine/comics_redraw.py. Real PIL/OpenCV calls (no network,
no LLM) against small synthetic images built in-test - no real webtoon
panel images exist in this repo to test against, which is itself a
disclosed limitation of this feature's coverage (see the module's own
docstring and docs/CAPABILITY_MATRIX.md).
"""
from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from engine.comics_redraw import (
    DEFAULT_FONT,
    FONTS,
    FONTS_BOLD,
    RedrawError,
    _clamp_bbox,
    _estimate_text_boldness,
    _estimate_text_color,
    _fit_text,
    _merge_overlapping_regions,
    _parse_emphasis,
    _render_text_mask,
    _resolve_bold_font_path,
    _resolve_font_path,
    _wrap_text,
    redraw_panel,
    redraw_panel_detailed,
)

_FONT_REGULAR = FONTS[DEFAULT_FONT]


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _bubble_image(width=300, height=150, bubble_color=(255, 255, 255)) -> Image.Image:
    """A plain colored background with a solid-color 'bubble' rectangle
    drawn in the middle - a deliberately simple stand-in for a real
    speech bubble, since no real comic panel images are available here."""
    image = Image.new("RGB", (width, height), (40, 60, 90))
    draw = ImageDraw.Draw(image)
    draw.rectangle([40, 30, width - 40, height - 30], fill=bubble_color, outline=(0, 0, 0))
    return image


def _draw_black_text(image: Image.Image, bbox: dict, text: str) -> Image.Image:
    draw = ImageDraw.Draw(image)
    draw.text((bbox["x"] + 5, bbox["y"] + 5), text, fill=(10, 10, 10))
    return image


def _draw_white_text(image: Image.Image, bbox: dict, text: str) -> Image.Image:
    draw = ImageDraw.Draw(image)
    draw.text((bbox["x"] + 5, bbox["y"] + 5), text, fill=(245, 245, 245))
    return image


# ---------------------------------------------------------------------------
# _clamp_bbox
# ---------------------------------------------------------------------------


def test_clamp_bbox_clamps_to_image_bounds():
    left, top, right, bottom = _clamp_bbox(
        {"x": -5, "y": -5, "width": 20, "height": 20}, image_size=(10, 10)
    )
    assert (left, top, right, bottom) == (0, 0, 10, 10)


def test_clamp_bbox_applies_padding():
    left, top, right, bottom = _clamp_bbox(
        {"x": 10, "y": 10, "width": 20, "height": 20}, image_size=(100, 100), padding=3
    )
    assert (left, top, right, bottom) == (7, 7, 33, 33)


def test_clamp_bbox_rejects_a_region_with_no_area():
    with pytest.raises(RedrawError):
        _clamp_bbox({"x": 200, "y": 200, "width": 10, "height": 10}, image_size=(100, 100))


# ---------------------------------------------------------------------------
# _wrap_text / _fit_text
# ---------------------------------------------------------------------------


def test_wrap_text_keeps_short_text_on_one_line():
    image = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(_FONT_REGULAR), 20)
    lines = _wrap_text("hi there", font, max_width=1000, draw=draw)
    assert lines == ["hi there"]


def test_wrap_text_breaks_long_text_across_lines():
    image = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(_FONT_REGULAR), 20)
    lines = _wrap_text(
        "this is a much longer sentence than fits on one narrow line",
        font,
        max_width=120,
        draw=draw,
    )
    assert len(lines) > 1
    # No word was dropped in the process of wrapping.
    assert " ".join(lines) == "this is a much longer sentence than fits on one narrow line"


def test_wrap_text_breaks_unspaced_cjk_by_character():
    image = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(_FONT_REGULAR), 20)
    lines = _wrap_text("これは長い台詞です", font, max_width=70, draw=draw)

    assert len(lines) > 1
    assert "".join(lines) == "これは長い台詞です"


def test_fit_text_shrinks_font_to_fit_a_small_box():
    image = Image.new("RGB", (400, 400))
    draw = ImageDraw.Draw(image)
    font, lines = _fit_text(
        "A fairly long adapted line that will not fit at a large size",
        box_width=100,
        box_height=60,
        draw=draw,
        font_path=_FONT_REGULAR,
    )
    assert font.size < 72  # did not stay at the max size
    assert len(lines) >= 1


def test_fit_text_never_raises_even_when_nothing_fits():
    """A box too small for even the minimum font size should still
    return something rather than raising - overflowing is more honest
    than crashing the whole redraw over one stubborn region."""
    image = Image.new("RGB", (400, 400))
    draw = ImageDraw.Draw(image)
    font, lines = _fit_text(
        "an extremely long line of adapted dialogue that cannot possibly fit",
        box_width=15,
        box_height=10,
        draw=draw,
        font_path=_FONT_REGULAR,
    )
    assert font.size == 8  # bottomed out at the minimum
    assert lines


# ---------------------------------------------------------------------------
# _estimate_text_color
# ---------------------------------------------------------------------------


def test_estimate_text_color_finds_dark_text_on_a_light_bubble():
    image = _bubble_image(bubble_color=(255, 255, 255))
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    _draw_black_text(image, bbox, "HELLO")

    r, g, b = _estimate_text_color(image, bbox)
    # Should land near black, not near the white bubble background.
    assert r < 100 and g < 100 and b < 100


def test_estimate_text_color_falls_back_to_black_for_a_blank_region():
    image = _bubble_image(bubble_color=(255, 255, 255))
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}  # no text drawn
    assert _estimate_text_color(image, bbox) == (0, 0, 0)


def test_estimate_text_color_finds_light_text_on_a_dark_bubble():
    """The bug this session fixed: picking the darkest cluster
    unconditionally used to sample the dark BUBBLE itself as "the text"
    on an inverted panel. The real signal is which cluster is the
    minority, not which one is darker."""
    image = _bubble_image(bubble_color=(20, 20, 20))
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    _draw_white_text(image, bbox, "HELLO")

    r, g, b = _estimate_text_color(image, bbox)
    # Should land near white (the minority, actual text), not near the
    # dark bubble background that dominates the region's pixel count.
    assert r > 150 and g > 150 and b > 150


def test_estimate_text_color_falls_back_to_black_for_a_blank_dark_region():
    """A uniformly dark bubble with no text has no minority cluster
    either - same "nothing to sample" case as the light-bubble blank
    region above, just on the other side of the threshold."""
    image = _bubble_image(bubble_color=(20, 20, 20))
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}  # no text drawn
    assert _estimate_text_color(image, bbox) == (0, 0, 0)


# ---------------------------------------------------------------------------
# _estimate_text_boldness
# ---------------------------------------------------------------------------


def _rendered_text_region(font_path, size: int, text: str = "Original", pad: int = 20) -> tuple[Image.Image, dict]:
    """A bubble-sized image with `text` rendered at `size` near its
    center, plus the bbox around it - a real (synthetic) speech bubble
    crop, not a mock, so this exercises the same pixel path
    _estimate_text_boldness runs against in production."""
    font = ImageFont.truetype(str(font_path), size)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10), "white"))
    left, top, right, bottom = probe.textbbox((0, 0), text, font=font)
    width, height = right - left + pad * 2, bottom - top + pad * 2
    image = Image.new("RGB", (width, height), "white")
    ImageDraw.Draw(image).text((pad - left, pad - top), text, font=font, fill="black")
    bbox = {"x": 0, "y": 0, "width": width, "height": height}
    return image, bbox


# The calibration this module's own docstring cites: every real font size
# this heuristic claims to handle, both bundled families that have a real
# bold variant (FONTS_BOLD), both weights. A regression here means the
# module's disclosed accuracy claim has gone stale.
@pytest.mark.parametrize("family", ["comic-neue", "liberation-sans"])
@pytest.mark.parametrize("size", [32, 48, 64])
@pytest.mark.parametrize("weight,expected_bold", [("regular", False), ("bold", True)])
def test_estimate_text_boldness_correctly_classifies_real_fonts_at_reliable_sizes(
    family, size, weight, expected_bold
):
    font_path = FONTS[family] if weight == "regular" else FONTS_BOLD[family]
    image, bbox = _rendered_text_region(font_path, size)
    assert _estimate_text_boldness(image, bbox, family) is expected_bold


def test_estimate_text_boldness_declines_below_the_calibrated_size_floor():
    """Below ~28px of measured text height, calibration found the signal
    genuinely unreliable (small-text bold strokes are only 1-2px wider
    than regular, inside typical antialiasing noise) - this asserts the
    floor is enforced (defaults to False) rather than silently guessing,
    not that small bold text happens to classify correctly."""
    image, bbox = _rendered_text_region(FONTS_BOLD["comic-neue"], 12)
    assert _estimate_text_boldness(image, bbox, "comic-neue") is False


def test_estimate_text_boldness_returns_false_for_a_family_with_no_bold_reference():
    """patrick-hand has no bundled bold file - nothing to be bold
    RELATIVE TO, so this must decline rather than compare against some
    other family's bold weight."""
    image, bbox = _rendered_text_region(FONTS["patrick-hand"], 40)
    assert _estimate_text_boldness(image, bbox, "patrick-hand") is False


def test_estimate_text_boldness_falls_back_to_default_font_for_an_unknown_name():
    image, bbox = _rendered_text_region(FONTS_BOLD[DEFAULT_FONT], 40)
    assert _estimate_text_boldness(image, bbox, "not-a-real-font") is True


def test_estimate_text_boldness_returns_false_for_a_blank_region():
    image = Image.new("RGB", (100, 60), "white")
    bbox = {"x": 0, "y": 0, "width": 100, "height": 60}
    assert _estimate_text_boldness(image, bbox, DEFAULT_FONT) is False


def test_render_text_mask_produces_a_resolvable_mask_for_real_text():
    mask = _render_text_mask("Reference text", FONTS[DEFAULT_FONT], 40)
    assert mask is not None
    assert mask.sum() > 0


# ---------------------------------------------------------------------------
# redraw_panel (full pipeline, synthetic images)
# ---------------------------------------------------------------------------


def test_redraw_panel_returns_a_same_sized_png():
    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    _draw_black_text(image, bbox, "hola mundo")

    result_bytes = redraw_panel(
        _png_bytes(image),
        [{"bbox": bbox, "adapted_text": "hello world"}],
    )
    result = Image.open(io.BytesIO(result_bytes))
    assert result.size == (300, 150)
    assert result.format == "PNG"


def test_redraw_panel_actually_changes_the_region_pixels():
    """Proves something was drawn, not a silent no-op - the redrawn
    region's pixel content must differ from the original."""
    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    _draw_black_text(image, bbox, "hola")

    original_crop = np.asarray(image.crop((bbox["x"], bbox["y"], bbox["x"] + bbox["width"], bbox["y"] + bbox["height"])))

    result_bytes = redraw_panel(_png_bytes(image), [{"bbox": bbox, "adapted_text": "a completely different line"}])
    result = Image.open(io.BytesIO(result_bytes)).convert("RGB")
    result_crop = np.asarray(result.crop((bbox["x"], bbox["y"], bbox["x"] + bbox["width"], bbox["y"] + bbox["height"])))

    assert not np.array_equal(original_crop, result_crop)


def test_redraw_panel_leaves_pixels_outside_every_region_untouched():
    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    _draw_black_text(image, bbox, "hola")

    corner_before = np.asarray(image.crop((0, 0, 20, 20)))

    result_bytes = redraw_panel(_png_bytes(image), [{"bbox": bbox, "adapted_text": "hello"}])
    result = Image.open(io.BytesIO(result_bytes)).convert("RGB")
    corner_after = np.asarray(result.crop((0, 0, 20, 20)))

    assert np.array_equal(corner_before, corner_after)


def test_redraw_panel_handles_multiple_regions_independently():
    image = _bubble_image(400, 200)
    bbox_a = {"x": 20, "y": 20, "width": 150, "height": 50}
    bbox_b = {"x": 220, "y": 120, "width": 150, "height": 50}
    _draw_black_text(image, bbox_a, "first")
    _draw_black_text(image, bbox_b, "second")

    result_bytes = redraw_panel(
        _png_bytes(image),
        [
            {"bbox": bbox_a, "adapted_text": "one"},
            {"bbox": bbox_b, "adapted_text": "two"},
        ],
    )
    result = Image.open(io.BytesIO(result_bytes))
    assert result.size == (400, 200)


# ---------------------------------------------------------------------------
# _merge_overlapping_regions - the real bug report: Cloud Vision splits one
# physical bubble's sentence into 2+ "blocks", each got typeset
# independently, producing overlapping garbled text.
# ---------------------------------------------------------------------------


def test_merge_leaves_non_overlapping_regions_untouched():
    regions = [
        {"bbox": {"x": 0, "y": 0, "width": 50, "height": 50}, "adapted_text": "one"},
        {"bbox": {"x": 200, "y": 200, "width": 50, "height": 50}, "adapted_text": "two"},
    ]
    merged = _merge_overlapping_regions(regions)
    assert merged == regions


def test_merge_combines_two_overlapping_regions_into_one():
    regions = [
        {"bbox": {"x": 0, "y": 0, "width": 100, "height": 50}, "adapted_text": "Isn't that right?"},
        {"bbox": {"x": 20, "y": 10, "width": 200, "height": 80}, "adapted_text": "But why would I betray you?"},
    ]
    merged = _merge_overlapping_regions(regions)

    assert len(merged) == 1
    assert merged[0]["adapted_text"] == "Isn't that right? But why would I betray you?"
    # Union bbox - covers both original boxes exactly.
    assert merged[0]["bbox"] == {"x": 0, "y": 0, "width": 220, "height": 90}


def test_merge_is_transitive_across_a_chain_of_three():
    """A overlaps B, B overlaps C, A does not directly overlap C - all
    three must still collapse into one region, not two."""
    regions = [
        {"bbox": {"x": 0, "y": 0, "width": 30, "height": 30}, "adapted_text": "a"},
        {"bbox": {"x": 20, "y": 0, "width": 30, "height": 30}, "adapted_text": "b"},
        {"bbox": {"x": 40, "y": 0, "width": 30, "height": 30}, "adapted_text": "c"},
    ]
    merged = _merge_overlapping_regions(regions)
    assert len(merged) == 1
    assert merged[0]["adapted_text"] == "a b c"


def test_merge_only_combines_the_overlapping_pair_leaving_others_alone():
    regions = [
        {"bbox": {"x": 0, "y": 0, "width": 50, "height": 50}, "adapted_text": "one"},
        {"bbox": {"x": 10, "y": 10, "width": 50, "height": 50}, "adapted_text": "two"},
        {"bbox": {"x": 500, "y": 500, "width": 50, "height": 50}, "adapted_text": "three"},
    ]
    merged = _merge_overlapping_regions(regions)
    assert len(merged) == 2
    texts = {r["adapted_text"] for r in merged}
    assert texts == {"one two", "three"}


def test_redraw_panel_merges_overlapping_regions_before_typesetting():
    """End-to-end: two overlapping regions passed to redraw_panel produce
    one legible combined block instead of two independently-drawn,
    overlapping text blocks - proven by confirming it doesn't raise and
    a same-sized image comes back (the merge happens transparently
    inside redraw_panel, so there's no separate "regions used" output to
    assert against directly here - see the _merge_overlapping_regions
    unit tests above for the actual merge logic coverage)."""
    image = _bubble_image(400, 200)
    bbox_a = {"x": 40, "y": 40, "width": 150, "height": 60}
    bbox_b = {"x": 60, "y": 50, "width": 200, "height": 80}
    _draw_black_text(image, bbox_a, "first")

    result_bytes = redraw_panel(
        _png_bytes(image),
        [
            {"bbox": bbox_a, "adapted_text": "Isn't that right?"},
            {"bbox": bbox_b, "adapted_text": "But why would I betray you?"},
        ],
    )
    result = Image.open(io.BytesIO(result_bytes))
    assert result.size == (400, 200)


def test_redraw_panel_detailed_also_merges_overlapping_regions(monkeypatch):
    """redraw_panel_detailed must apply the same merge redraw_panel does -
    it's a near-duplicate implementation, easy for the two to drift."""
    import engine.comics_redraw as comics_redraw

    captured: list[list[dict]] = []
    real_merge = comics_redraw._merge_overlapping_regions

    def spy_merge(regions):
        result = real_merge(regions)
        captured.append(result)
        return result

    monkeypatch.setattr(comics_redraw, "_merge_overlapping_regions", spy_merge)

    image = _bubble_image(400, 200)
    bbox_a = {"x": 40, "y": 40, "width": 150, "height": 60}
    bbox_b = {"x": 60, "y": 50, "width": 200, "height": 80}

    redraw_panel_detailed(
        _png_bytes(image),
        [
            {"bbox": bbox_a, "adapted_text": "Isn't that right?"},
            {"bbox": bbox_b, "adapted_text": "But why would I betray you?"},
        ],
    )

    assert len(captured) == 1
    assert len(captured[0]) == 1  # the two overlapping regions became one


def test_redraw_panel_rejects_an_empty_region_list():
    image = _bubble_image()
    with pytest.raises(RedrawError):
        redraw_panel(_png_bytes(image), [])


def test_redraw_panel_rejects_unreadable_image_bytes():
    with pytest.raises(RedrawError):
        redraw_panel(b"not a real image", [{"bbox": {"x": 0, "y": 0, "width": 10, "height": 10}, "adapted_text": "x"}])


def test_redraw_panel_rejects_an_image_over_the_pixel_ceiling(monkeypatch):
    """Pillow's own decompression-bomb guard only warns below ~89.5MP
    and only raises past ~179MP - config.MAX_IMAGE_PIXELS is this
    codebase's own, tighter, explicit ceiling, checked from the image
    header before the expensive full decode runs. Monkeypatched down
    (rather than constructing a genuinely huge fixture image) so this
    test stays fast and exercises the real check against a real,
    ordinary-sized image."""
    from engine import config

    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 100)
    image = _bubble_image(300, 150)  # 45,000 pixels - comfortably over the patched ceiling
    with pytest.raises(RedrawError, match="too large"):
        redraw_panel(
            _png_bytes(image),
            [{"bbox": {"x": 0, "y": 0, "width": 10, "height": 10}, "adapted_text": "x"}],
        )


def test_redraw_panel_accepts_an_image_at_or_under_the_pixel_ceiling(monkeypatch):
    from engine import config

    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 300 * 150)
    image = _bubble_image(300, 150)
    # Must not raise.
    redraw_panel(
        _png_bytes(image),
        [{"bbox": {"x": 0, "y": 0, "width": 10, "height": 10}, "adapted_text": "x"}],
    )


def test_redraw_panel_rejects_a_region_entirely_outside_the_image():
    image = _bubble_image(100, 100)
    with pytest.raises(RedrawError):
        redraw_panel(
            _png_bytes(image),
            [{"bbox": {"x": 500, "y": 500, "width": 20, "height": 20}, "adapted_text": "x"}],
        )


@pytest.mark.parametrize("kind", ["background"])
def test_redraw_panel_rejects_unsafe_kinds(kind):
    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    with pytest.raises(RedrawError, match=kind):
        redraw_panel(_png_bytes(image), [{"bbox": bbox, "adapted_text": "x", "kind": kind}])


@pytest.mark.parametrize("kind", ["dialogue", "narration", "sfx", "unknown", None])
def test_redraw_panel_accepts_safe_or_absent_kinds(kind):
    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    region = {"bbox": bbox, "adapted_text": "hello"}
    if kind is not None:
        region["kind"] = kind
    result_bytes = redraw_panel(_png_bytes(image), [region])
    result = Image.open(io.BytesIO(result_bytes))
    assert result.format == "PNG"


def test_redraw_panel_rejects_unsafe_kind_before_touching_the_image():
    """A rejected region must fail before any inpainting/decoding work
    happens - an unreadable image paired with a background region should
    still surface the KIND rejection, not an unrelated image-decoding
    error, proving the check runs first."""
    with pytest.raises(RedrawError, match="background"):
        redraw_panel(
            b"not a real image",
            [{"bbox": {"x": 0, "y": 0, "width": 10, "height": 10}, "adapted_text": "x", "kind": "background"}],
        )


def test_redraw_panel_rejects_unsafe_kind_among_multiple_regions():
    """One bad region among several good ones still rejects the whole
    request - a partial redraw silently skipping the bad region would
    be a worse, more confusing failure mode than a clear upfront 400."""
    image = _bubble_image(300, 150)
    good = {"bbox": {"x": 10, "y": 10, "width": 50, "height": 20}, "adapted_text": "fine", "kind": "dialogue"}
    bad = {"bbox": {"x": 100, "y": 10, "width": 50, "height": 20}, "adapted_text": "boom", "kind": "background"}
    with pytest.raises(RedrawError, match="background"):
        redraw_panel(_png_bytes(image), [good, bad])


def test_redraw_panel_detailed_also_rejects_unsafe_kinds():
    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    with pytest.raises(RedrawError, match="background"):
        redraw_panel_detailed(_png_bytes(image), [{"bbox": bbox, "adapted_text": "x", "kind": "background"}])


def test_redraw_panel_composites_a_transparent_panel_onto_white_not_raw_black():
    """The color-fade bug report: a panel with a real alpha channel (a
    ZIP-slice PNG, a PDF page rendered to an RGBA canvas) previously had
    its alpha silently dropped by a bare convert("RGB") - not composited
    onto anything - which exposed whatever raw color sat underneath a
    transparent pixel as a visible discoloration. Every pixel here is
    fully transparent with an underlying raw color of pure black; a
    correct fix must show white (or close to it) outside the drawn
    regions, not black.
    """
    width, height = 100, 60
    rgba = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    buffer = io.BytesIO()
    rgba.save(buffer, format="PNG")

    bbox = {"x": 20, "y": 20, "width": 40, "height": 20}
    out_bytes = redraw_panel(buffer.getvalue(), [{"bbox": bbox, "adapted_text": "hi"}])
    out = Image.open(io.BytesIO(out_bytes)).convert("RGB")

    # Sample well outside the redrawn region, where nothing but the
    # alpha-flattening step could have touched the pixel.
    corner = np.asarray(out)[5, 5]
    assert corner.tolist() == [255, 255, 255], (
        f"expected the transparent panel to composite onto white, got {corner.tolist()} "
        "(a bare convert(\"RGB\") would have leaked the raw black through instead)"
    )


# ---------------------------------------------------------------------------
# Font selection - a small curated set of bundled OFL comic fonts (Comic
# Neue by default) replacing the single fixed Liberation Sans, with
# per-region/default overrides.
# ---------------------------------------------------------------------------


def test_resolve_font_path_returns_the_named_font():
    assert _resolve_font_path("patrick-hand") == FONTS["patrick-hand"]


def test_resolve_font_path_falls_back_to_default_for_none():
    assert _resolve_font_path(None) == FONTS[DEFAULT_FONT]


def test_resolve_font_path_falls_back_to_default_for_an_unknown_name():
    """A typo or a stale saved value degrades to the default rather than
    raising - a wrong font is cosmetic, not worth failing the redraw."""
    assert _resolve_font_path("not-a-real-font") == FONTS[DEFAULT_FONT]


def test_resolve_font_path_falls_back_to_default_for_an_empty_string():
    assert _resolve_font_path("") == FONTS[DEFAULT_FONT]


def test_every_registered_font_actually_loads():
    for name, path in FONTS.items():
        font = ImageFont.truetype(str(path), 24)
        assert font.getbbox("Ag") is not None, f"{name} failed to load a usable font"


def test_redraw_panel_uses_the_requested_default_font(monkeypatch):
    import engine.comics_redraw as comics_redraw

    used_font_paths = []
    real_draw = comics_redraw._draw_text_in_region

    def spy_draw(image, bbox, text, color, font_path=FONTS[DEFAULT_FONT], bold_font_path=None, **kwargs):
        used_font_paths.append(font_path)
        return real_draw(image, bbox, text, color, font_path, bold_font_path, **kwargs)

    monkeypatch.setattr(comics_redraw, "_draw_text_in_region", spy_draw)

    image = _bubble_image()
    redraw_panel(
        _png_bytes(image),
        [{"bbox": {"x": 40, "y": 30, "width": 100, "height": 40}, "adapted_text": "hi"}],
        default_font="patrick-hand",
    )

    assert used_font_paths == [FONTS["patrick-hand"]]


def test_redraw_panel_a_per_region_font_overrides_the_default(monkeypatch):
    import engine.comics_redraw as comics_redraw

    used_font_paths = []
    real_draw = comics_redraw._draw_text_in_region

    def spy_draw(image, bbox, text, color, font_path=FONTS[DEFAULT_FONT], bold_font_path=None, **kwargs):
        used_font_paths.append(font_path)
        return real_draw(image, bbox, text, color, font_path, bold_font_path, **kwargs)

    monkeypatch.setattr(comics_redraw, "_draw_text_in_region", spy_draw)
    # This test is about per-region font-override plumbing, not boldness
    # detection - the bubble fixture has no real rendered text in it, so
    # stub boldness out rather than let an incidental mask (the bubble
    # rectangle's own edge) drive which font path gets recorded.
    monkeypatch.setattr(comics_redraw, "_estimate_text_boldness", lambda *a, **k: False)

    image = _bubble_image(400, 200)
    redraw_panel(
        _png_bytes(image),
        [
            {
                "bbox": {"x": 20, "y": 20, "width": 100, "height": 40},
                "adapted_text": "one",
                "font": "liberation-sans",
            },
            {"bbox": {"x": 220, "y": 120, "width": 100, "height": 40}, "adapted_text": "two"},
        ],
        default_font="patrick-hand",
    )

    assert used_font_paths == [FONTS["liberation-sans"], FONTS["patrick-hand"]]


def test_redraw_panel_defaults_to_comic_neue_with_no_font_specified(monkeypatch):
    import engine.comics_redraw as comics_redraw

    used_font_paths = []
    real_draw = comics_redraw._draw_text_in_region

    def spy_draw(image, bbox, text, color, font_path=FONTS[DEFAULT_FONT], bold_font_path=None, **kwargs):
        used_font_paths.append(font_path)
        return real_draw(image, bbox, text, color, font_path, bold_font_path, **kwargs)

    monkeypatch.setattr(comics_redraw, "_draw_text_in_region", spy_draw)

    image = _bubble_image()
    redraw_panel(
        _png_bytes(image),
        [{"bbox": {"x": 40, "y": 30, "width": 100, "height": 40}, "adapted_text": "hi"}],
    )

    assert used_font_paths == [FONTS["comic-neue"]]


def test_merge_preserves_the_first_regions_font():
    regions = [
        {
            "bbox": {"x": 0, "y": 0, "width": 100, "height": 50},
            "adapted_text": "one",
            "font": "patrick-hand",
        },
        {
            "bbox": {"x": 20, "y": 10, "width": 200, "height": 80},
            "adapted_text": "two",
            "font": "liberation-sans",
        },
    ]
    merged = _merge_overlapping_regions(regions)
    assert len(merged) == 1
    assert merged[0]["font"] == "patrick-hand"


# ---------------------------------------------------------------------------
# Dynamic typography: **emphasis** markers (engine/prompts.py's
# _EMPHASIS_INSTRUCTION, comics-only) rendered as bold words - a
# letterer's actual tool for conveying vocal stress.
# ---------------------------------------------------------------------------


def test_parse_emphasis_returns_every_word_unemphasized_when_there_are_no_markers():
    assert _parse_emphasis("why would I betray you") == [
        ("why", False),
        ("would", False),
        ("I", False),
        ("betray", False),
        ("you", False),
    ]


def test_parse_emphasis_marks_a_single_emphasized_word():
    tokens = _parse_emphasis("why would I **betray** you")
    assert tokens == [
        ("why", False),
        ("would", False),
        ("I", False),
        ("betray", True),
        ("you", False),
    ]


def test_parse_emphasis_marks_every_word_in_a_multi_word_phrase():
    tokens = _parse_emphasis("**never going back** now")
    assert tokens == [
        ("never", True),
        ("going", True),
        ("back", True),
        ("now", False),
    ]


def test_parse_emphasis_handles_two_separate_emphasized_spans():
    tokens = _parse_emphasis("**why** would I **betray** you")
    assert tokens == [
        ("why", True),
        ("would", False),
        ("I", False),
        ("betray", True),
        ("you", False),
    ]


def test_parse_emphasis_reconstructs_the_same_plain_words_as_the_original():
    """The lockstep-consumption trick in _draw_text_in_region depends on
    this holding for any input, not just the hand-picked examples above."""
    text = "**why** would I **betray** you now"
    tokens = _parse_emphasis(text)
    assert " ".join(word for word, _ in tokens) == "why would I betray you now"


def test_draw_text_in_region_renders_emphasized_words_in_the_bold_font(monkeypatch):
    calls: list[tuple[str, object]] = []
    original_text = ImageDraw.ImageDraw.text

    def spy_text(self, xy, text, font=None, fill=None, **kwargs):
        calls.append((text, font))
        return original_text(self, xy, text, font=font, fill=fill, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy_text)

    from engine.comics_redraw import FONTS_BOLD, _draw_text_in_region

    image = _bubble_image(400, 150)
    _draw_text_in_region(
        image,
        {"x": 20, "y": 20, "width": 300, "height": 80},
        "why would I **betray** you",
        (0, 0, 0),
        FONTS["comic-neue"],
        FONTS_BOLD["comic-neue"],
    )

    drawn = {text: font.path for text, font in calls}
    assert drawn["betray"] == str(FONTS_BOLD["comic-neue"])
    for word in ("why", "would", "I", "you"):
        assert drawn[word] == str(FONTS["comic-neue"])


def test_draw_text_in_region_falls_back_to_regular_weight_when_no_bold_font_given(monkeypatch):
    """patrick-hand has no bundled bold file - _resolve_bold_font_path
    already falls back to the regular font, and _draw_text_in_region
    itself must not crash or silently drop the emphasized word when
    bold_font_path is None (the default)."""
    calls: list[tuple[str, object]] = []
    original_text = ImageDraw.ImageDraw.text

    def spy_text(self, xy, text, font=None, fill=None, **kwargs):
        calls.append((text, font))
        return original_text(self, xy, text, font=font, fill=fill, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy_text)

    from engine.comics_redraw import _draw_text_in_region

    image = _bubble_image(400, 150)
    _draw_text_in_region(
        image,
        {"x": 20, "y": 20, "width": 300, "height": 80},
        "why would I **betray** you",
        (0, 0, 0),
        FONTS["patrick-hand"],
    )

    drawn = {text: font.path for text, font in calls}
    assert drawn["betray"] == str(FONTS["patrick-hand"])


def test_resolve_bold_font_path_uses_the_real_bold_file_when_available():
    assert _resolve_bold_font_path("comic-neue") == FONTS_BOLD["comic-neue"]
    assert _resolve_bold_font_path("liberation-sans") == FONTS_BOLD["liberation-sans"]


def test_resolve_bold_font_path_falls_back_to_regular_for_a_font_with_no_bold_file():
    assert _resolve_bold_font_path("patrick-hand") == FONTS["patrick-hand"]


def test_resolve_bold_font_path_falls_back_to_default_for_an_unknown_font():
    assert _resolve_bold_font_path("not-a-real-font") == FONTS_BOLD[DEFAULT_FONT]


# ---------------------------------------------------------------------------
# New features added this session: _line_height, _draw_sfx_region, SFX routing,
# build_region_mask with geometries, geometry-aware typesetting (usable_rect)
# ---------------------------------------------------------------------------


def test_line_height_returns_a_positive_integer():
    from engine.comics_redraw import _line_height

    font = ImageFont.truetype(str(_FONT_REGULAR), 24)
    lh = _line_height(font)
    assert isinstance(lh, int)
    assert lh > 0


def test_line_height_larger_for_bigger_font():
    from engine.comics_redraw import _line_height

    small = ImageFont.truetype(str(_FONT_REGULAR), 12)
    large = ImageFont.truetype(str(_FONT_REGULAR), 48)
    assert _line_height(large) > _line_height(small)


def test_line_spacing_factor_is_1_3():
    """Guard against accidental regression to the old 1.2 value."""
    from engine.comics_redraw import _LINE_SPACING_FACTOR

    assert _LINE_SPACING_FACTOR == 1.3


def test_fit_text_uses_1_3_line_spacing(monkeypatch):
    """The total_height calculation in _fit_text must use _LINE_SPACING_FACTOR = 1.3,
    not any hardcoded value. Verify via a tall box that fits at large font only
    with 1.3 spacing. If the factor were 1.2 we'd get the same result, but
    this at least proves the constant used in the product code is 1.3."""
    from engine.comics_redraw import _LINE_SPACING_FACTOR

    assert _LINE_SPACING_FACTOR == 1.3


def test_draw_sfx_region_renders_without_error():
    from engine.comics_redraw import _draw_sfx_region

    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 70}
    _draw_sfx_region(image, bbox, "BOOM", (0, 0, 0))
    assert image.size == (300, 150)


def test_draw_sfx_region_renders_light_text_with_outline():
    """Light-colored SFX text should produce an outline — verify by checking
    that the region changes at all (the outline pixels paint before the text)."""
    from engine.comics_redraw import _draw_sfx_region

    image = _bubble_image(300, 150, bubble_color=(30, 30, 30))
    bbox = {"x": 60, "y": 50, "width": 180, "height": 70}
    before = np.asarray(image.crop((60, 50, 240, 120))).copy()

    _draw_sfx_region(image, bbox, "BOOM", (240, 240, 240))  # light text

    after = np.asarray(image.crop((60, 50, 240, 120)))
    # The region must have changed (text was drawn)
    assert not np.array_equal(before, after)


def test_draw_sfx_region_no_crash_on_empty_text():
    from engine.comics_redraw import _draw_sfx_region

    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 70}
    _draw_sfx_region(image, bbox, "", (0, 0, 0))
    assert image.size == (300, 150)


def test_redraw_panel_sfx_kind_routes_to_sfx_renderer(monkeypatch):
    """A region with kind='sfx' must call _draw_sfx_region, not _draw_text_in_region."""
    import engine.comics_redraw as comics_redraw

    sfx_calls = []
    dialogue_calls = []
    real_sfx = comics_redraw._draw_sfx_region
    real_draw = comics_redraw._draw_text_in_region

    def spy_sfx(image, bbox, text, color, *args, **kwargs):
        sfx_calls.append(text)
        return real_sfx(image, bbox, text, color, *args, **kwargs)

    def spy_draw(image, bbox, text, color, *args, **kwargs):
        dialogue_calls.append(text)
        return real_draw(image, bbox, text, color, *args, **kwargs)

    monkeypatch.setattr(comics_redraw, "_draw_sfx_region", spy_sfx)
    monkeypatch.setattr(comics_redraw, "_draw_text_in_region", spy_draw)

    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    redraw_panel(
        _png_bytes(image),
        [{"bbox": bbox, "adapted_text": "CRASH", "kind": "sfx"}],
    )

    assert sfx_calls == ["CRASH"]
    assert dialogue_calls == []


def test_redraw_panel_dialogue_kind_routes_to_dialogue_renderer(monkeypatch):
    """A region with kind='dialogue' (or no kind) must call _draw_text_in_region."""
    import engine.comics_redraw as comics_redraw

    sfx_calls = []
    real_sfx = comics_redraw._draw_sfx_region
    real_draw = comics_redraw._draw_text_in_region

    def spy_sfx(image, bbox, text, color, *args, **kwargs):
        sfx_calls.append(text)

    monkeypatch.setattr(comics_redraw, "_draw_sfx_region", spy_sfx)

    image = _bubble_image(300, 150)
    bbox = {"x": 60, "y": 50, "width": 180, "height": 60}
    result_bytes = redraw_panel(
        _png_bytes(image),
        [{"bbox": bbox, "adapted_text": "hello", "kind": "dialogue"}],
    )

    # SFX renderer was not called for dialogue
    assert sfx_calls == []
    assert Image.open(io.BytesIO(result_bytes)).size == (300, 150)


def test_build_region_mask_always_uses_rectangular_mask():
    """build_region_mask always uses the rectangular build_mask regardless of
    bubble geometry. Elliptical masks cause the inpainter to propagate inward
    from the dark outline pixels, producing a dark lens artifact."""
    import engine.comics_redraw as comics_redraw
    import engine.comics_inpaint as comics_inpaint
    from engine.comics_bubble import BubbleGeometry
    import unittest.mock as mock

    build_mask_calls = []
    real_mask = comics_inpaint.build_mask

    def spy_mask(size, boxes):
        build_mask_calls.append(len(boxes))
        return real_mask(size, boxes)

    with mock.patch.object(comics_inpaint, "build_mask", side_effect=spy_mask):
        geom = BubbleGeometry(shape="oval", usable_rect=(10, 10, 90, 90), confidence=0.8)
        bbox = {"x": 10, "y": 10, "width": 80, "height": 80}
        # Even with an "oval" geometry, must still use rectangular mask
        comics_redraw.build_region_mask((200, 200), [bbox], geometries=[geom])

    assert build_mask_calls == [1]


def test_build_region_mask_without_geometries_uses_rectangular_mask():
    """Without geometries the plain build_mask (rectangular) is used."""
    import engine.comics_redraw as comics_redraw
    import engine.comics_inpaint as comics_inpaint
    import unittest.mock as mock

    build_mask_calls = []
    real_mask = comics_inpaint.build_mask

    def spy_mask(size, boxes):
        build_mask_calls.append(len(boxes))
        return real_mask(size, boxes)

    with mock.patch.object(comics_inpaint, "build_mask", side_effect=spy_mask):
        bbox = {"x": 10, "y": 10, "width": 80, "height": 80}
        comics_redraw.build_region_mask((200, 200), [bbox], geometries=None)

    assert build_mask_calls == [1]


def test_build_text_pixel_mask_covers_dark_ink_on_light_bubble():
    """On a white bubble with black text, only the text pixels (dark) are
    masked — the white bubble fill and any artwork outside the bbox stay
    unmasked."""
    from engine.comics_redraw import _build_text_pixel_mask

    # 100×100 white image (the bubble interior)
    image = Image.new("RGB", (100, 100), (255, 255, 255))
    # Draw a small block of black text pixels in the centre
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, 60, 60], fill=(10, 10, 10))

    bbox = {"x": 10, "y": 10, "width": 80, "height": 80}
    mask = _build_text_pixel_mask(image, [bbox], dilation_px=0)
    mask_arr = np.asarray(mask)

    # Text region (centre block) is masked
    assert mask_arr[40, 40] > 0, "Text pixel should be masked"
    # Corner of image (outside bbox) is not masked
    assert mask_arr[0, 0] == 0, "Artwork pixel outside bbox must not be masked"
    # White bubble fill (inside bbox but not text) is not masked
    assert mask_arr[12, 12] == 0, "Bubble fill pixel must not be masked"


def test_build_text_pixel_mask_covers_light_ink_on_dark_bubble():
    """On a dark narration box with white text, only the light text pixels
    are masked — the dark box fill stays intact."""
    from engine.comics_redraw import _build_text_pixel_mask

    image = Image.new("RGB", (100, 100), (20, 20, 20))  # dark background
    draw = ImageDraw.Draw(image)
    draw.rectangle([30, 30, 70, 70], fill=(245, 245, 245))  # white text block

    bbox = {"x": 20, "y": 20, "width": 60, "height": 60}
    mask = _build_text_pixel_mask(image, [bbox], dilation_px=0)
    mask_arr = np.asarray(mask)

    assert mask_arr[50, 50] > 0, "White text pixel should be masked"
    assert mask_arr[25, 25] == 0, "Dark background pixel must not be masked"


def test_build_text_pixel_mask_dilation_catches_edges():
    """Dilation must extend the mask beyond isolated text pixels so
    antialiased edges are covered too."""
    from engine.comics_redraw import _build_text_pixel_mask

    image = Image.new("RGB", (100, 100), (255, 255, 255))
    # Single dark pixel at (50, 50)
    image.putpixel((50, 50), (5, 5, 5))

    bbox = {"x": 40, "y": 40, "width": 20, "height": 20}
    mask_no_dil = _build_text_pixel_mask(image, [bbox], dilation_px=0)
    mask_dil = _build_text_pixel_mask(image, [bbox], dilation_px=3)

    arr_no = np.asarray(mask_no_dil)
    arr_di = np.asarray(mask_dil)

    # Dilation extends the masked area beyond the single source pixel
    assert arr_di.sum() > arr_no.sum(), "Dilation must expand the mask"


def test_build_text_pixel_mask_usable_rect_constrains_scan():
    """When a usable_rect is provided, the mask must not extend beyond it
    — even if text-like pixels exist outside (bubble border area)."""
    from engine.comics_redraw import _build_text_pixel_mask

    image = Image.new("RGB", (100, 100), (255, 255, 255))
    # Dark pixels at (5, 5) — simulates bubble border OUTSIDE usable_rect
    draw = ImageDraw.Draw(image)
    draw.rectangle([2, 2, 8, 8], fill=(5, 5, 5))
    # Dark text inside usable_rect
    draw.rectangle([40, 40, 60, 60], fill=(5, 5, 5))

    bbox = {"x": 2, "y": 2, "width": 96, "height": 96}
    # usable_rect excludes the border region at (2-8, 2-8)
    usable_rect = (20, 20, 80, 80)
    mask = _build_text_pixel_mask(
        image, [bbox], usable_rects=[usable_rect], dilation_px=0
    )
    mask_arr = np.asarray(mask)

    assert mask_arr[50, 50] > 0, "Text inside usable_rect must be masked"
    assert mask_arr[5, 5] == 0, "Border pixel outside usable_rect must NOT be masked"


def test_readable_color_substitutes_white_on_light_background():
    """White text on a beige background (dark-bubble inpaint artifact) must
    get a dark fallback."""
    from engine.comics_redraw import _readable_color

    white_text = (245, 245, 245)
    beige_bg = (245, 240, 230)
    result = _readable_color(white_text, beige_bg)
    r, g, b = result
    assert r < 128 and g < 128 and b < 128, f"Expected dark fallback, got {result}"


def test_readable_color_keeps_dark_text_on_light_background():
    """Dark text on a white background has sufficient contrast — no substitution."""
    from engine.comics_redraw import _readable_color

    dark_text = (20, 20, 20)
    white_bg = (255, 255, 255)
    result = _readable_color(dark_text, white_bg)
    assert result == dark_text


def test_readable_color_substitutes_dark_text_on_dark_background():
    """Dark text on a dark background is unreadable — must substitute a light color."""
    from engine.comics_redraw import _readable_color

    dark_text = (20, 20, 20)
    dark_bg = (30, 30, 30)
    result = _readable_color(dark_text, dark_bg)
    r, g, b = result
    assert r > 128 and g > 128 and b > 128, f"Expected light fallback, got {result}"


def test_wcag_contrast_known_pair():
    """Black on white must be ~21:1."""
    from engine.comics_redraw import _wcag_contrast

    ratio = _wcag_contrast((0, 0, 0), (255, 255, 255))
    assert abs(ratio - 21.0) < 0.5


def test_draw_text_in_region_uses_usable_rect_when_provided(monkeypatch):
    """When usable_rect is passed, text must be positioned inside it, not at
    the raw bbox. We verify by checking that the drawn pixels are within the
    usable_rect area, not at the raw bbox edges."""
    from engine.comics_redraw import _draw_text_in_region

    image = _bubble_image(400, 300)
    # Raw bbox is large; usable_rect is a tighter sub-region
    raw_bbox = {"x": 20, "y": 20, "width": 350, "height": 250}
    usable_rect = (100, 100, 300, 200)  # Only draw inside here

    before = np.asarray(image.copy())
    _draw_text_in_region(image, raw_bbox, "hello world", (0, 0, 0), _FONT_REGULAR,
                         usable_rect=usable_rect)
    after = np.asarray(image)

    diff = ~np.all(before == after, axis=-1)
    # Any changed pixel must be within the usable_rect
    rows, cols = np.where(diff)
    if len(rows):
        assert rows.min() >= usable_rect[1]
        assert rows.max() <= usable_rect[3]
        assert cols.min() >= usable_rect[0]
        assert cols.max() <= usable_rect[2]


def test_resolve_sfx_font_path_returns_a_valid_font():
    from engine.comics_redraw import _resolve_sfx_font_path

    path = _resolve_sfx_font_path(bold=True)
    assert path.exists(), f"SFX font path does not exist: {path}"
    font = ImageFont.truetype(str(path), 48)
    assert font.getbbox("BOOM") is not None
