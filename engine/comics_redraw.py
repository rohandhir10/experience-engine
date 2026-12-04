"""Comic panel redraw: erases the original text out of a speech bubble
and draws the adapted line back in its place — the image-editing half of
Scope B from the "premium landing page" design conversation, kept
deliberately separate from engine/comics_ocr.py (extraction) and
engine/comics_adapt.py (adaptation), which only ever touch text, never
pixels.

Honest scope, stated plainly up front, same discipline as every other
module in this project:

- SPEECH BUBBLES ONLY. A bubble interior is usually a plain or
  near-solid color, which is the one case this pipeline's inpainting
  step can plausibly reconstruct. Sound-effect (SFX) text integrated
  into busy, textured artwork is NOT attempted here — inpainting a
  jagged action-line background is a much harder problem, and silently
  attempting it would produce a visibly broken smudge, not a redrawn
  SFX. This module still has no way to tell a bubble from an SFX region
  from a bounding box alone — but when a region carries an explicit
  `"kind"` (the same "dialogue" | "sfx" | "narration" | "background" |
  "unknown" classification engine/comics_vision.py's optional read pass
  already produces, and engine/comics_adapt.py's `_SKIP_KINDS` already
  acts on for adaptation), `"sfx"` and `"background"` are rejected with
  RedrawError before any inpainting runs, same as an unrecognized font
  name already is at the API boundary — not a guess degraded into a
  broken smudge. A region with no `"kind"` (the common case: manually-
  typed regions, or the base OCR-only path, which doesn't classify at
  all) is unchanged — still trusted, because there is genuinely nothing
  to validate against.
- A small, curated set of bundled OFL-licensed fonts (FONTS below,
  engine/assets/fonts/) - Comic Neue by default, with Patrick Hand and
  the original Liberation Sans available as per-region/per-panel
  overrides. NONE of these match any specific original comic's actual
  lettering style, weight, or size — "exact font weight match" was
  flagged as aspirational marketing copy, not a real capability, when
  this was scoped, and it still isn't one here. A font picker choosing
  among a few genuinely comic-appropriate typefaces is a real
  improvement over a single plain document font; it is not the same
  claim as matching this specific comic's lettering.
- The inpainting step (OpenCV's classical Telea algorithm — see
  _inpaint_regions) reconstructs a background by extrapolating from
  surrounding pixels. It has no understanding of what a speech bubble
  "should" look like; on a shaded, gradient, or textured bubble this can
  still look wrong, just less wrong than leaving the original text in
  place.
- Text color is a heuristic (see _estimate_text_color): it picks
  whichever luminance cluster is the region's minority - dark text on a
  light bubble or light text on a dark bubble both resolve correctly,
  but a region with no real minority cluster (a blank/uniform bubble, or
  text occupying close to half the region) can still guess wrong.
- No share link (unlike engine/comics_adapt.py's results, which are
  recorded in user history) - but redraw results ARE cached now
  (server/cache.py::comics_redraw_content_id, server/main.py's cache-
  first /api/comics/redraw), keyed on image bytes + regions + font
  choice, so an identical redraw request is a cache hit, not a re-run.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import comics_bubble, comics_inpaint, config

_FONT_DIR = Path(__file__).parent / "assets" / "fonts"

# A small, deliberately curated set - every entry here was fetched
# straight from Google Fonts' own OFL-licensed source repo and its
# license file checked before being bundled (engine/assets/fonts/*-OFL.txt),
# same discipline the original single Liberation Sans default was picked
# under. Adding a font means adding it here AND verifying its actual
# upstream license first - "reportedly open-source" is not good enough
# (Komika Text, floated as an option in product discussion, was excluded
# for exactly this reason: no confirmed OFL/similar license found for it).
_FONTS_BUNDLED: dict[str, Path] = {
    # Purpose-built for comic lettering (not just "not Comic Sans") -
    # the default for exactly that reason.
    "comic-neue": _FONT_DIR / "ComicNeue-Regular.ttf",
    # A softer, hand-written feel - closer to a typical webtoon's
    # casual register than manga/action lettering.
    "patrick-hand": _FONT_DIR / "PatrickHand-Regular.ttf",
    # The original default, kept available rather than removed - a
    # plain, neutral document font, no comic styling at all.
    "liberation-sans": _FONT_DIR / "LiberationSans-Regular.ttf",
}

# Optional fonts: not bundled by default (font files are large) but used
# automatically when the file is present. To add:
#
#   Bangers (ideal for SFX / action lettering):
#     Source: https://github.com/googlefonts/bangers
#     License: OFL-1.1 (https://github.com/googlefonts/bangers/blob/main/OFL.txt)
#     Install: copy Bangers-Regular.ttf to engine/assets/fonts/
#
# bangers is preferred over comic-neue-bold for SFX rendering when present.
_FONTS_OPTIONAL_REGISTRY: dict[str, Path] = {
    "bangers": _FONT_DIR / "Bangers-Regular.ttf",
}
_FONTS_OPTIONAL: dict[str, Path] = {
    name: path for name, path in _FONTS_OPTIONAL_REGISTRY.items() if path.exists()
}

FONTS: dict[str, Path] = {**_FONTS_BUNDLED, **_FONTS_OPTIONAL}
DEFAULT_FONT = "comic-neue"


def _resolve_font_path(font: str | None) -> Path:
    """Falls back to DEFAULT_FONT for None, empty, or an unrecognized
    name (a typo, a stale value saved before a font was renamed/removed)
    rather than raising - a wrong font choice is a cosmetic problem, not
    a reason to fail the whole redraw the user asked for."""
    if font and font in FONTS:
        return FONTS[font]
    return FONTS[DEFAULT_FONT]


# Bold weight for words the Judge marks with **emphasis** (engine/prompts.py's
# _EMPHASIS_INSTRUCTION, comics-only). Only fonts with a real bundled bold
# file are listed - patrick-hand has none, so an emphasized word in that
# font falls back to the regular weight (see _resolve_bold_font_path)
# rather than fabricating a fake bold by re-stroking the regular glyphs,
# which tends to look smudged rather than bold.
FONTS_BOLD: dict[str, Path] = {
    "comic-neue": _FONT_DIR / "ComicNeue-Bold.ttf",
    "liberation-sans": _FONT_DIR / "LiberationSans-Bold.ttf",
}


def _resolve_bold_font_path(font: str | None) -> Path:
    key = font if font in FONTS else DEFAULT_FONT
    return FONTS_BOLD.get(key, FONTS[key])

# How far past a text region's own bounding box to inpaint, in pixels -
# OCR boxes tend to hug the glyphs tightly, and a zero-padding erase
# leaves a visible ring of the original text's anti-aliased edge pixels
# behind. Not so large that it eats into a neighboring bubble's border.
_INPAINT_PADDING_PX = 4

# OpenCV's inpaint "radius" - how far the algorithm looks from the
# masked edge when extrapolating a fill. Small and fast; comic bubble
# interiors are usually near-uniform, so a large radius buys nothing.
_INPAINT_RADIUS = 3

# A region taller/wider than this (in font-size search) is where the
# search bottoms out rather than looping forever on a region too small
# for even the smallest legible text.
_MIN_FONT_SIZE = 8
_MAX_FONT_SIZE = 72

# SFX are often very large visually — allow up to 200pt so an adapted
# "BOOM" can fill the same visual weight as the original artwork-integrated
# lettering. The dialogue cap (_MAX_FONT_SIZE) is kept lower because
# oversized dialogue in a small bubble looks broken, while SFX that are
# slightly too large is still legible.
_MAX_SFX_FONT_SIZE = 200

# Font preference order for SFX rendering — bangers is an action-lettering
# font ideally suited for SFX (OFL; install per the comment in _FONTS_OPTIONAL_REGISTRY);
# falls back to comic-neue bold when not present.
_SFX_FONT_PREFERENCE = ["bangers", "comic-neue"]

# Splits a region's pixels into a "dark" and a "light" cluster by
# normalized luminance (0=black, 1=white) - see _estimate_text_color's
# docstring for how the two clusters decide which one is the text.
_DARK_LUMINANCE_THRESHOLD = 0.5


class RedrawError(Exception):
    """Raised for a malformed image or region — same "fail loudly, don't
    fabricate a result" convention as engine/comics_ocr.py::OcrError."""


# Public (not underscore-prefixed) so server/main.py's endpoint can
# reject a bad kind at the API boundary, BEFORE spending any per-IP
# panel quota on a request already guaranteed to fail - the same reason
# comics_redraw.FONTS is already public and checked the same way there.
# "sfx" was removed: engine/comics_adapt.py now translates SFX bubbles,
# so they reach the redraw pipeline with real translated text and can be
# typeset back in. Only "background" (decorative text baked into the
# panel art, not inside any speech bubble) stays unsafe to redraw.
UNSAFE_REDRAW_KINDS = frozenset({"background"})


def _validate_redrawable(regions: list[dict]) -> None:
    """Raises RedrawError for any region whose `"kind"` (when present -
    see this module's docstring for why an absent kind is trusted, not
    rejected) names a kind known NOT to be safe to inpaint-and-redraw as
    a bubble. Checked before any inpainting runs, so a caller gets a
    clear rejection instead of the "visibly broken smudge" this module's
    docstring warns an SFX/background region would otherwise produce.
    """
    bad = [
        (i, r["kind"])
        for i, r in enumerate(regions)
        if r.get("kind") in UNSAFE_REDRAW_KINDS
    ]
    if bad:
        described = ", ".join(f"region {i} (kind={kind!r})" for i, kind in bad)
        raise RedrawError(
            f"{described}: background regions are not safe to "
            "redraw as speech bubbles - inpainting decorative text baked "
            "into panel artwork produces a visibly broken result, not a "
            "clean redraw. Only dialogue/narration/sfx/unclassified regions "
            "can be redrawn."
        )


def _load_image(image_bytes: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(image_bytes))
        # Header-only at this point (Image.open is lazy) - checked
        # BEFORE image.load()'s full decode, so a file that fails this
        # never pays that decode cost. See config.MAX_IMAGE_PIXELS for
        # why this exists: Pillow's own decompression-bomb guard only
        # warns below ~179 megapixels and only raises past it, leaving a
        # small, highly-compressible file free to decode to a much
        # larger real pixel buffer than its byte size suggests.
        pixels = image.size[0] * image.size[1]
        if pixels > config.MAX_IMAGE_PIXELS:
            raise RedrawError(
                f"This image is too large to redraw ({image.size[0]}x{image.size[1]} pixels, "
                f"{config.MAX_IMAGE_PIXELS:,} pixel limit)."
            )
        image.load()
    except RedrawError:
        raise
    except Exception as exc:
        raise RedrawError(f"Could not read this image: {exc}") from exc
    # comics_inpaint.flatten_to_rgb, not a bare convert("RGB") - a panel
    # with a real alpha channel (a ZIP-slice PNG, a PDF page rendered to
    # an RGBA canvas by web/lib/pdfToImages.ts) would otherwise have its
    # alpha silently dropped WITHOUT compositing onto anything, exposing
    # whatever raw, uncomposited color sat underneath every translucent
    # or fully-transparent pixel - most visible as a faded/discolored
    # look at antialiased edges, which is exactly what this was fixed to
    # stop doing. See that function's docstring for the full reasoning.
    return comics_inpaint.flatten_to_rgb(image)


def _clamp_bbox(bbox: dict, image_size: tuple[int, int], padding: int = 0) -> tuple[int, int, int, int]:
    """Returns (left, top, right, bottom), padded and clamped to the
    image's own bounds - a region near an edge must not ask PIL/OpenCV
    to read or write outside the actual pixel buffer."""
    width, height = image_size
    left = max(0, int(bbox["x"]) - padding)
    top = max(0, int(bbox["y"]) - padding)
    right = min(width, int(bbox["x"]) + int(bbox["width"]) + padding)
    bottom = min(height, int(bbox["y"]) + int(bbox["height"]) + padding)
    if right <= left or bottom <= top:
        raise RedrawError(f"Region has no area after clamping to the image: {bbox!r}")
    return left, top, right, bottom


def _text_mask(crop: np.ndarray) -> np.ndarray | None:
    """The MINORITY luminance cluster inside a (un-inpainted) region crop
    - shared by _estimate_text_color and _estimate_text_boldness below,
    since both need the same "which pixels are text, not bubble fill"
    guess. A bubble's interior fill dominates the region's pixel count;
    the text is whatever smaller cluster sits on top of it - dark text
    on a light bubble (the common case, minority = dark) or light text
    on a dark bubble (minority = light). Picking "darkest" unconditionally
    guesses backwards on exactly the second case: it would treat the dark
    BUBBLE itself as "the text". None when the crop is empty or a single
    uniform tone (no second cluster at all - a blank region with no text).
    """
    if crop.size == 0:
        return None
    luminance = (0.299 * crop[..., 0] + 0.587 * crop[..., 1] + 0.114 * crop[..., 2]) / 255.0
    dark_mask = luminance < _DARK_LUMINANCE_THRESHOLD
    light_mask = ~dark_mask
    dark_count = int(dark_mask.sum())
    light_count = int(light_mask.sum())
    if dark_count == 0 or light_count == 0:
        return None
    return dark_mask if dark_count <= light_count else light_mask


def _estimate_text_color(image: Image.Image, bbox: dict) -> tuple[int, int, int]:
    """Guesses the original text's color by sampling _text_mask's
    minority luminance cluster. Must be called BEFORE _inpaint_regions
    erases the very pixels this reads. Falls back to plain black when
    _text_mask finds no resolvable text (a blank region), rather than
    raising - color is a cosmetic guess, not something worth failing the
    whole redraw over.
    """
    left, top, right, bottom = _clamp_bbox(bbox, image.size)
    crop = np.asarray(image.crop((left, top, right, bottom)), dtype=np.float64)
    mask = _text_mask(crop)
    if mask is None:
        return (0, 0, 0)
    r, g, b = crop[mask].mean(axis=0)
    return (int(r), int(g), int(b))


# A first attempt at this heuristic compared each region's stroke
# thickness (erosion-survival ratio, then a cv2.distanceTransform mean)
# against ONE fixed absolute threshold. Calibrating that against the
# bundled regular/bold font pairs across a realistic size range (16-64px)
# showed it doesn't generalize AT ALL: real fonts draw small text with
# proportionally thicker strokes for legibility ("optical sizing"), so a
# threshold tuned at one size misreads bold as regular at small sizes and
# regular as bold at large ones - true even when comparing against the
# font's OWN known render size, so this is a genuine property of font
# design, not a measurement bug.
#
# What actually works: render this SAME family's regular and bold weights
# at a matching size and compare the crop's stroke width to each -
# relative comparison sidesteps the optical-sizing problem entirely
# because both references are drawn at the same size as each other. The
# one remaining problem is that the true original point size isn't known
# at redraw time - only the crop's own pixel dimensions are. Using the
# crop's raw measured mask height AS the reference point-size parameter
# doesn't work either (mask height in pixels and PIL's point-size
# argument aren't the same unit, and the gap grows with size); searching
# for a reference size whose OWN measured mask height matches the crop's
# does. Calibrated the same way (bundled font pairs, 16-64px, both
# families) - see tests/test_comics_redraw.py for the exact figures. That
# calibration also found a real floor: below ~28px of measured mask
# height, the signal is unreliable regardless of method (small-text bold
# strokes are only 1-2px wider than regular, inside typical antialiasing
# noise), so this floor is enforced below rather than pretending the
# signal holds at any size.
_MIN_BOLDNESS_MASK_HEIGHT = 28

_BOLDNESS_REFERENCE_TEXT = "Reference text"


def _stroke_width(mask: np.ndarray) -> float:
    """Mean distance-to-nearest-background-pixel over all text pixels -
    a real proxy for stroke half-width (a thick stroke's interior pixels
    sit farther from any edge than a thin stroke's). Requires cv2
    (already a hard dependency, engine/comics_inpaint.py)."""
    import cv2

    foreground = mask.astype(np.uint8) * 255
    distance = cv2.distanceTransform(foreground, cv2.DIST_L2, 3)
    values = distance[mask]
    return float(values.mean()) if len(values) else 0.0


def _mask_height(mask: np.ndarray) -> int:
    rows = np.any(mask, axis=1)
    indices = np.where(rows)[0]
    return int(indices[-1] - indices[0] + 1) if len(indices) else 0


def _render_text_mask(text: str, font_path: Path, size: int) -> np.ndarray | None:
    font = ImageFont.truetype(str(font_path), size)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10), "white"))
    left, top, right, bottom = probe.textbbox((0, 0), text, font=font)
    pad = 10
    width, height = right - left + pad * 2, bottom - top + pad * 2
    canvas = Image.new("RGB", (max(width, 1), max(height, 1)), "white")
    ImageDraw.Draw(canvas).text((pad - left, pad - top), text, font=font, fill="black")
    return _text_mask(np.asarray(canvas, dtype=np.float64))


def _find_reference_size(font_path: Path, target_mask_height: int) -> int:
    """Binary-searches for a point size whose OWN rendered mask height
    (of _BOLDNESS_REFERENCE_TEXT, not the original crop's text - only the
    height needs to line up, the glyphs don't) matches target_mask_height
    - so the two references below are compared to the crop like-for-like
    (measured pixel height to measured pixel height), rather than feeding
    a pixel-height number into a point-size argument as if they were the
    same unit, which is what made the first version of this unreliable
    (see the module comment above)."""
    lo, hi, best = _MIN_FONT_SIZE, _MAX_FONT_SIZE, _MIN_FONT_SIZE
    while lo <= hi:
        mid = (lo + hi) // 2
        mask = _render_text_mask(_BOLDNESS_REFERENCE_TEXT, font_path, mid)
        height = _mask_height(mask) if mask is not None else 0
        best = mid
        if height < target_mask_height:
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _estimate_text_boldness(image: Image.Image, bbox: dict, font: str | None = None) -> bool:
    """True if this region's original lettering looks bold (thick-
    stroked) relative to a same-family, same-size regular/bold reference
    pair rendered from `font` (falls back to DEFAULT_FONT, same as
    _resolve_font_path) - a real, calibrated proxy for STROKE THICKNESS
    ONLY, not font identification, and not a claim about which specific
    font the original used (see this module's docstring for why that
    remains genuinely out of scope). Requires a bundled bold variant to
    compare against (FONTS_BOLD) - a family with none (patrick-hand) has
    no reference to be bold RELATIVE TO, so this returns False for it,
    same as _resolve_bold_font_path's own fallback.

    Must be called BEFORE _inpaint_regions erases the pixels this reads,
    same requirement as _estimate_text_color. Returns False (regular) for
    a region with no resolvable text mask, no bundled bold reference, or
    a measured mask height below _MIN_BOLDNESS_MASK_HEIGHT - calibration
    (tests/test_comics_redraw.py) found the signal genuinely unreliable
    below that floor, and a heuristic with no real signal should default
    to the less visually loud choice, not guess bold.
    """
    key = font if font in FONTS_BOLD else DEFAULT_FONT
    if key not in FONTS_BOLD:
        return False
    left, top, right, bottom = _clamp_bbox(bbox, image.size)
    crop = np.asarray(image.crop((left, top, right, bottom)), dtype=np.float64)
    mask = _text_mask(crop)
    if mask is None:
        return False
    height = _mask_height(mask)
    if height < _MIN_BOLDNESS_MASK_HEIGHT:
        return False
    original_stroke = _stroke_width(mask)

    reference_size = _find_reference_size(FONTS[key], height)
    regular_mask = _render_text_mask(_BOLDNESS_REFERENCE_TEXT, FONTS[key], reference_size)
    bold_mask = _render_text_mask(_BOLDNESS_REFERENCE_TEXT, FONTS_BOLD[key], reference_size)
    if regular_mask is None or bold_mask is None:
        return False
    regular_stroke = _stroke_width(regular_mask)
    bold_stroke = _stroke_width(bold_mask)

    return abs(original_stroke - bold_stroke) < abs(original_stroke - regular_stroke)


def build_region_mask(
    image_size: tuple[int, int],
    bboxes: list[dict],
    geometries: list[comics_bubble.BubbleGeometry] | None = None,
) -> Image.Image:
    """The mask handed to whichever inpainter is configured: white over
    every text region, black everywhere the artwork must survive.

    One combined mask rather than one per region, deliberately. Two
    nearby bubbles whose padded boxes overlap have to be filled in a
    single pass; filling them one after another means the second pass
    reconstructs partly from the first pass's own synthetic pixels
    instead of from real artwork.

    `geometries` is accepted for forward compatibility but NOT used to
    shape the mask — always rectangular. Elliptical masks were tried to
    preserve oval bubble borders at corners, but they caused Telea to
    propagate inward from the dark outline pixels, producing a dark lens
    artifact rather than the expected background reconstruction. Geometry
    detection still runs for typesetting (usable_rect) but not for the
    inpaint mask shape.
    """
    clamped = [
        _clamp_bbox(bbox, image_size, padding=comics_inpaint.MASK_PADDING_PX)
        for bbox in bboxes
    ]
    return comics_inpaint.build_mask(image_size, clamped)


def _build_text_pixel_mask(
    image: Image.Image,
    bboxes: list[dict],
    usable_rects: list[tuple[int, int, int, int] | None] | None = None,
    dilation_px: int = 2,
) -> Image.Image:
    """Mask only the actual text ink pixels within each region.

    CASTIA principle: preserve the original artwork. Only the text ink
    pixels are masked — bubble borders, oval shapes, panel borders,
    screentones and all surrounding artwork are never touched.

    Scan region selection (most conservative first):
      1. If a `usable_rect` is provided for this bbox (the flood-fill
         detected bubble interior, inset from the border), scan only
         that rectangle. This guarantees the scan can never reach the
         bubble outline — the outline is outside usable_rect by
         definition.
      2. Otherwise fall back to the raw bbox, inset by 1 px on every
         side so bbox-edge pixels (which may coincide with the bubble
         border) are never examined.

    Within the scan region, luminance thresholds separate ink from fill:
      - Light interior (white bubble): mask dark pixels (luminance < 160)
      - Dark interior (narration box): mask light pixels (luminance > 96)

    Dilation (default 2 px, applied within the same scan crop) catches
    antialiased glyph edges. Because dilation operates on the crop and
    the result is written back only inside `scan_top:scan_bottom,
    scan_left:scan_right`, it cannot bleed outside those bounds — the
    bubble border is physically unreachable.
    """
    import cv2

    mask = np.zeros((image.height, image.width), dtype=np.uint8)

    for i, bbox in enumerate(bboxes):
        # Determine the scan region — usable_rect when available (safest),
        # otherwise bbox inset by 1 px.
        ur = (usable_rects[i] if usable_rects and i < len(usable_rects) else None)
        if ur is not None:
            scan_left = max(0, ur[0])
            scan_top = max(0, ur[1])
            scan_right = min(image.width, ur[2])
            scan_bottom = min(image.height, ur[3])
        else:
            try:
                bl, bt, br, bb = _clamp_bbox(bbox, image.size, padding=0)
            except RedrawError:
                continue
            # Inset 1 px so bbox edge pixels (possible bubble border) are
            # excluded from the scan.
            scan_left, scan_top = bl + 1, bt + 1
            scan_right, scan_bottom = br - 1, bb - 1

        if scan_right <= scan_left or scan_bottom <= scan_top:
            continue

        # _text_mask returns the MINORITY luminance cluster — dark pixels
        # when the bubble fill is light (white bubble, dark text), light
        # pixels when the fill is dark (narration box, white text). This
        # minority-cluster approach correctly handles both polarity cases
        # and is more robust than a fixed mean-luminance threshold, which
        # misclassifies regions where fill and text are roughly equal in
        # area.
        crop = np.asarray(
            image.crop((scan_left, scan_top, scan_right, scan_bottom)),
            dtype=np.float64,
        )
        if crop.size == 0:
            continue
        tm = _text_mask(crop)
        if tm is None:
            continue
        text_px = tm.astype(np.uint8)

        if dilation_px > 0:
            k = dilation_px * 2 + 1
            kernel = np.ones((k, k), np.uint8)
            # Dilation operates on the crop and is written back only
            # inside scan bounds — it cannot reach the bubble border.
            text_px = cv2.dilate(text_px, kernel, iterations=1)

        mask[scan_top:scan_bottom, scan_left:scan_right] = np.maximum(
            mask[scan_top:scan_bottom, scan_left:scan_right], text_px
        )

    return Image.fromarray(mask * 255, mode="L")


def _inpaint_regions(
    image: Image.Image,
    bboxes: list[dict],
    geometries: list[comics_bubble.BubbleGeometry] | None = None,
) -> tuple[Image.Image, str]:
    """Erases each region's text ink, leaving the bubble shape intact.

    Passes each region's flood-fill detected `usable_rect` to
    _build_text_pixel_mask so the scan is bounded to the actual bubble
    interior — the bubble border and surrounding artwork are physically
    unreachable by the mask or its dilation.

    Returns (image, method) — "remote" / "local" / "none".
    """
    usable_rects: list[tuple[int, int, int, int] | None] | None = None
    if geometries:
        usable_rects = [
            g.usable_rect if g.confidence >= 0.3 else None
            for g in geometries
        ]
    mask = _build_text_pixel_mask(image, bboxes, usable_rects=usable_rects)
    return comics_inpaint.inpaint_with_fallback(image, mask)


def _relative_luminance(color: tuple[int, int, int]) -> float:
    """WCAG 2.1 relative luminance of an sRGB color (0.0–1.0)."""
    def ch(x: int) -> float:
        v = x / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(color[0]) + 0.7152 * ch(color[1]) + 0.0722 * ch(color[2])


def _wcag_contrast(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    """WCAG 2.1 contrast ratio between two sRGB colors (range 1.0–21.0)."""
    l1, l2 = _relative_luminance(c1), _relative_luminance(c2)
    brighter, darker = max(l1, l2), min(l1, l2)
    return (brighter + 0.05) / (darker + 0.05)


def _readable_color(
    detected: tuple[int, int, int],
    background: tuple[int, int, int],
    min_ratio: float = 3.0,
) -> tuple[int, int, int]:
    """Returns `detected` when its WCAG contrast against `background` meets
    `min_ratio`; otherwise substitutes black or white — whichever gives
    higher contrast. min_ratio=3.0 is a practical floor: WCAG AA requires
    4.5:1 for body text, but comic lettering is large and bold so 3.0 is
    a reasonable minimum.

    Primary case guarded: a dark bubble whose white text was correctly
    detected, but inpainting replaced the dark fill with the lighter
    page background — white text on a beige/white area is nearly
    invisible. Rather than blindly reusing the detected color, we check
    whether it is still legible post-inpaint and substitute if not.
    """
    if _wcag_contrast(detected, background) >= min_ratio:
        return detected
    bg_lum = _relative_luminance(background)
    return (0, 0, 0) if bg_lum > 0.179 else (255, 255, 255)


def _inpainted_background_color(
    image: Image.Image, bbox: dict
) -> tuple[int, int, int]:
    """Median pixel color of a region in the already-inpainted image.
    Median is robust to residual antialiasing edge pixels that may remain
    at the mask boundary after reconstruction. Must be called AFTER
    _inpaint_regions has erased the original text.
    """
    try:
        left, top, right, bottom = _clamp_bbox(bbox, image.size)
    except RedrawError:
        return (255, 255, 255)
    crop = np.asarray(image.crop((left, top, right, bottom)))
    if crop.size == 0:
        return (255, 255, 255)
    return (
        int(np.median(crop[:, :, 0])),
        int(np.median(crop[:, :, 1])),
        int(np.median(crop[:, :, 2])),
    )


_EMPHASIS_RE = re.compile(r"\*\*(.+?)\*\*")


def _parse_emphasis(text: str) -> list[tuple[str, bool]]:
    """Splits `text` into (word, emphasized) pairs, stripping the
    **double-asterisk** markers a comics-adaptation Judge ruling may
    contain (engine/prompts.py's _EMPHASIS_INSTRUCTION) - a
    `**multi word phrase**` marks every word inside it emphasized.
    Plain text with no markers at all (every song, and most comics
    lines) returns every word unemphasized, unchanged from before this
    existed.

    The plain-word sequence this returns (ignoring the flag) is exactly
    what `" ".join(word for word, _ in tokens)` reconstructs, which is
    what `_draw_text_in_region` hands to the existing, unmodified
    `_wrap_text`/`_fit_text` for sizing - it then walks the wrapped
    lines' words back against this token list in lockstep to know which
    ones to draw bold, rather than teaching the wrapping/fitting search
    itself about mixed-weight text.
    """
    tokens: list[tuple[str, bool]] = []
    pos = 0
    for match in _EMPHASIS_RE.finditer(text):
        tokens.extend((w, False) for w in text[pos : match.start()].split())
        tokens.extend((w, True) for w in match.group(1).split())
        pos = match.end()
    tokens.extend((w, False) for w in text[pos:].split())
    return tokens


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    # Japanese, Chinese and Korean dialogue usually has no spaces. Treating a
    # whole CJK sentence as one "word" forces _fit_text down to the minimum
    # font size even when the bubble has plenty of usable height. Character
    # wrapping keeps glyphs legible and also makes mixed-script dialogue fit
    # naturally beside Latin words.
    if not any(char.isspace() for char in text) and draw.textlength(text, font=font) > max_width:
        lines: list[str] = []
        current = ""
        for char in text:
            candidate = current + char
            if current and draw.textlength(candidate, font=font) > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        if current:
            lines.append(current)
        return lines or [""]

    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


_LINE_SPACING_FACTOR = 1.3  # inter-line spacing multiplier for dialogue text


def _line_height(font: ImageFont.FreeTypeFont) -> int:
    """Full typographic line height from font metrics.

    font.getmetrics() returns (ascent, descent) where both are positive
    integers; their sum is the full line height including descenders. This
    is more accurate than getbbox("Ag") for consistent inter-line spacing
    across lines with and without descenders.
    """
    ascent, descent = font.getmetrics()
    return ascent + descent


def _fit_text(
    text: str, box_width: int, box_height: int, draw: ImageDraw.ImageDraw, font_path: Path
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Finds the largest font size (within _MIN/_MAX_FONT_SIZE) whose
    word-wrapped lines fit inside the box, searching downward from the
    max. If even the minimum size doesn't fit vertically, returns the
    minimum size anyway with whatever lines it produces - overflowing
    slightly is more honest than raising on a bubble too small for its
    own adapted line, which a longer English rendering of a short
    source line can genuinely produce.
    """
    for size in range(_MAX_FONT_SIZE, _MIN_FONT_SIZE - 1, -2):
        font = ImageFont.truetype(str(font_path), size)
        lines = _wrap_text(text, font, box_width, draw)
        total_height = _line_height(font) * len(lines) * _LINE_SPACING_FACTOR
        widest_line = max(draw.textlength(line, font=font) for line in lines)
        if total_height <= box_height and widest_line <= box_width:
            return font, lines

    font = ImageFont.truetype(str(font_path), _MIN_FONT_SIZE)
    return font, _wrap_text(text, font, box_width, draw)


def _draw_text_in_region(
    image: Image.Image,
    bbox: dict,
    text: str,
    color: tuple[int, int, int],
    font_path: Path = FONTS[DEFAULT_FONT],
    bold_font_path: Path | None = None,
    usable_rect: tuple[int, int, int, int] | None = None,
) -> None:
    """Mutates `image` in place - draws centered, word-wrapped text into
    the (already-inpainted) region.

    `usable_rect` overrides the raw bbox for typesetting when provided —
    it is the bubble's actual interior (detected by comics_bubble.py),
    which is narrower than the OCR bbox for oval bubbles and excludes the
    border region entirely. Text placed at the OCR bbox edge risks
    overlapping the border or the bubble tail; using the detected interior
    prevents this. Falls back to a fixed-margin inset of the bbox when
    None (or when confidence was too low to trust the detected geometry).

    `text` may contain **double-asterisk** emphasis markers (a comics
    Judge ruling's final_line, engine/prompts.py's _EMPHASIS_INSTRUCTION)
    - those words are drawn in `bold_font_path`, every other word in the
    regular font. Sizing/wrapping runs on the plain, marker-stripped text
    — bold glyphs are only marginally wider than regular at the same size,
    so measuring with the regular font is a deliberate approximation.
    """
    if usable_rect is not None:
        left, top, right, bottom = usable_rect
        # Clamp to image bounds and ensure positive area
        iw, ih = image.size
        left, top = max(0, left), max(0, top)
        right, bottom = min(iw, right), min(ih, bottom)
        if right <= left or bottom <= top:
            left, top, right, bottom = _clamp_bbox(bbox, image.size)
    else:
        left, top, right, bottom = _clamp_bbox(bbox, image.size)

    box_width, box_height = right - left, bottom - top
    draw = ImageDraw.Draw(image)

    tokens = _parse_emphasis(text)
    plain_text = " ".join(word for word, _ in tokens)

    font, lines = _fit_text(plain_text, box_width, box_height, draw, font_path)
    bold_font = ImageFont.truetype(str(bold_font_path or font_path), font.size)
    lh = _line_height(font)
    total_height = lh * len(lines) * _LINE_SPACING_FACTOR
    y = top + max(0.0, (box_height - total_height) / 2)

    token_iter = iter(tokens)
    space_width = draw.textlength(" ", font=font)
    for line in lines:
        line_tokens = [next(token_iter) for _ in line.split()]
        fonts = [bold_font if emphasized else font for _, emphasized in line_tokens]
        line_width = sum(
            draw.textlength(word, font=f) for (word, _), f in zip(line_tokens, fonts)
        ) + space_width * max(0, len(line_tokens) - 1)
        x = left + max(0.0, (box_width - line_width) / 2)
        for (word, _), f in zip(line_tokens, fonts):
            draw.text((x, y), word, font=f, fill=color)
            x += draw.textlength(word, font=f) + space_width
        y += lh * _LINE_SPACING_FACTOR


def _resolve_sfx_font_path(bold: bool = True) -> Path:
    """Picks the best available font for SFX rendering.

    Preference: bangers (action-lettering OFL font, install per
    _FONTS_OPTIONAL_REGISTRY comment) → comic-neue bold → comic-neue
    regular. SFX are always rendered in the boldest available option
    since they represent sound/impact, not quiet dialogue.
    """
    for name in _SFX_FONT_PREFERENCE:
        if name in FONTS:
            if bold and name in FONTS_BOLD:
                return FONTS_BOLD[name]
            return FONTS[name]
    return FONTS[DEFAULT_FONT]


def _draw_sfx_region(
    image: Image.Image,
    bbox: dict,
    text: str,
    color: tuple[int, int, int],
    font_path: Path | None = None,
    bold_font_path: Path | None = None,
) -> None:
    """Renders adapted SFX / expressive artwork-integrated text.

    SFX rendering differs from dialogue in three key ways:
    1. Font size scales to the bbox rather than fitting tightly — SFX are
       large because they carry visual weight, not just semantic content.
       Target: 60% of the smaller bbox dimension as the starting size.
    2. Bold by default (SFX represent sound and impact).
    3. An outline is added when the detected text color is light (the
       original was likely white-on-dark), to maintain legibility against
       complex inpainted backgrounds.

    `font_path` and `bold_font_path` override the default SFX font when
    provided; both fall back to _resolve_sfx_font_path.
    """
    left, top, right, bottom = _clamp_bbox(bbox, image.size)
    box_w, box_h = right - left, bottom - top
    if box_w <= 0 or box_h <= 0 or not text:
        return

    effective_font_path = bold_font_path or font_path or _resolve_sfx_font_path(bold=True)
    draw = ImageDraw.Draw(image)

    # Target size: 60% of the smaller dimension, then search downward
    target_size = max(_MIN_FONT_SIZE, int(min(box_w, box_h) * 0.60))
    chosen_font = None
    for size in range(min(target_size, _MAX_SFX_FONT_SIZE), _MIN_FONT_SIZE - 1, -2):
        font = ImageFont.truetype(str(effective_font_path), size)
        text_w = draw.textlength(text, font=font)
        _, top_off, _, bottom_off = draw.textbbox((0, 0), text, font=font)
        text_h = bottom_off - top_off
        if text_w <= box_w and text_h <= box_h:
            chosen_font = font
            break
    if chosen_font is None:
        chosen_font = ImageFont.truetype(str(effective_font_path), _MIN_FONT_SIZE)

    text_w = draw.textlength(text, font=chosen_font)
    _, top_off, _, bottom_off = draw.textbbox((0, 0), text, font=chosen_font)
    text_h = bottom_off - top_off

    x = left + max(0.0, (box_w - text_w) / 2)
    y = top + max(0.0, (box_h - text_h) / 2) - top_off

    # Outline when the text color is light (white-ish) — SFX on a
    # complex inpainted background needs an outline for legibility.
    r, g, b = color
    is_light_text = (r + g + b) > 382  # > 50% average brightness
    if is_light_text:
        outline_color = (0, 0, 0)
        for ox, oy in [(-2, 0), (2, 0), (0, -2), (0, 2),
                       (-1, -1), (-1, 1), (1, -1), (1, 1)]:
            draw.text((x + ox, y + oy), text, font=chosen_font, fill=outline_color)

    draw.text((x, y), text, font=chosen_font, fill=color)


def _rects_overlap(a: dict, b: dict) -> bool:
    ax1, ay1 = a["x"], a["y"]
    ax2, ay2 = ax1 + a["width"], ay1 + a["height"]
    bx1, by1 = b["x"], b["y"]
    bx2, by2 = bx1 + b["width"], by1 + b["height"]
    return ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2


def _union_bbox(a: dict, b: dict) -> dict:
    ax1, ay1 = a["x"], a["y"]
    ax2, ay2 = ax1 + a["width"], ay1 + a["height"]
    bx1, by1 = b["x"], b["y"]
    bx2, by2 = bx1 + b["width"], by1 + b["height"]
    left, top = min(ax1, bx1), min(ay1, by1)
    right, bottom = max(ax2, bx2), max(ay2, by2)
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def _merge_overlapping_regions(regions: list[dict]) -> list[dict]:
    """Real bug this exists for: Cloud Vision's DOCUMENT_TEXT_DETECTION
    groups text into "blocks" by its own general-document layout
    heuristic (engine/comics_ocr.py's module docstring), not by physical
    speech-bubble boundary - one bubble's single sentence can come back
    as two separate, adjacent/overlapping "regions". Nothing upstream of
    here catches that, and drawing each region's adapted text into its
    own independently-sized, independently-positioned box then produces
    exactly the garbled result a real bug report showed: two different
    font sizes' worth of text stacked on top of each other in what a
    reader sees as one bubble.

    A region's bbox alone can't say WHY it overlaps another one (same
    bubble Vision over-split, vs. two genuinely different bubbles that
    happen to sit close together) - but drawing two independently-fit
    text blocks into overlapping pixel space is guaranteed illegible
    either way, so merging on overlap alone is a strict improvement over
    today's always-broken result in the common case, and only a rare,
    still-legible misattribution (two real adjacent bubbles' text
    combined into one) in the uncommon one.

    Merges transitively (A overlaps B overlaps C all become one region)
    and concatenates each merged region's texts in list order - a
    best-effort reading order, not a guaranteed correct one, same
    "human reviews and reorders" caveat comics_ocr.py's own reading
    order already carries. Any other key a region carries (e.g. a
    per-region "font" override) survives the merge from whichever region
    was first in the pair - same "list order wins" convention as the
    text concatenation, not a deeper judgment about which one is right.
    """
    merged = [dict(r) for r in regions]
    changed = True
    while changed:
        changed = False
        for i in range(len(merged)):
            for j in range(i + 1, len(merged)):
                if _rects_overlap(merged[i]["bbox"], merged[j]["bbox"]):
                    # Use .get() so internal callers that omit adapted_text
                    # (tests, CLI tools) produce a clear "" instead of a
                    # bare KeyError with no field name in the message.
                    merged[i] = {
                        **merged[i],
                        "bbox": _union_bbox(merged[i]["bbox"], merged[j]["bbox"]),
                        "adapted_text": (
                            f"{merged[i].get('adapted_text', '')} {merged[j].get('adapted_text', '')}"
                        ).strip(),
                    }
                    del merged[j]
                    changed = True
                    break
            if changed:
                break
    return merged


def redraw_panel(image_bytes: bytes, regions: list[dict], default_font: str | None = None) -> bytes:
    """The full pipeline: estimate each region's text color from the
    original pixels, inpaint every region's text away, draw each
    region's adapted text back in its own estimated color. Returns a
    new PNG's raw bytes.

    `regions` is `[{"bbox": {"x", "y", "width", "height"}, "adapted_text": str, "font": str | None, "kind": str | None}, ...]`
    - the same bbox shape engine/comics_ocr.py already produces per
    detected region, paired with whatever adapted line the caller wants
    drawn there (this module has no opinion on where that text came
    from - it could be engine/comics_adapt.py's output, or anything
    else the caller supplies). `font` is optional per region - a key
    into FONTS, falling back to `default_font` (also a FONTS key, or the
    module default if that's unset/unrecognized too) when the region
    doesn't specify its own. This is what lets one panel mix fonts (a
    softer one for most dialogue, a bolder override for one shout) while
    still having a single sensible choice apply to every region that
    doesn't ask for something different. `kind` is optional too - see
    _validate_redrawable and this module's own docstring for what it
    gates and why an absent kind is trusted rather than rejected.

    Raises RedrawError for an unreadable image, an empty regions list, a
    region with no area after clamping to the image bounds, or a region
    whose kind names a known-unsafe-to-redraw region (SFX/background).
    """
    if not regions:
        raise RedrawError("At least one region is required to redraw a panel.")
    _validate_redrawable(regions)

    regions = _merge_overlapping_regions(regions)
    image = _load_image(image_bytes)
    bboxes = [r["bbox"] for r in regions]

    text_colors = [_estimate_text_color(image, bbox) for bbox in bboxes]
    text_boldness = [
        _estimate_text_boldness(image, r["bbox"], r.get("font") or default_font) for r in regions
    ]

    # Detect bubble geometry for two purposes:
    # 1. Typesetting: text placed at the raw OCR bbox edge overlaps the
    #    bubble border; usable_rect gives the safe interior to type in.
    # 2. Inpainting: usable_rect bounds the text-pixel scan so the mask
    #    can never reach the bubble border or surrounding artwork.
    geometries = [comics_bubble.detect_bubble_geometry(image, bbox) for bbox in bboxes]

    inpainted, _method = _inpaint_regions(image, bboxes, geometries=geometries)

    # After inpainting, verify each text color remains readable against the
    # reconstructed background. A dark bubble's white text becomes nearly
    # invisible when inpainting replaces the dark fill with the light page
    # background — check and substitute if needed.
    safe_colors = [
        _readable_color(color, _inpainted_background_color(inpainted, bbox))
        for color, bbox in zip(text_colors, bboxes)
    ]

    for region, color, is_bold, geom in zip(regions, safe_colors, text_boldness, geometries):
        chosen_font = region.get("font") or default_font
        bold_font_path = _resolve_bold_font_path(chosen_font)
        font_path = bold_font_path if is_bold else _resolve_font_path(chosen_font)
        kind = (region.get("kind") or "").lower()

        if kind == "sfx":
            _draw_sfx_region(inpainted, region["bbox"], region["adapted_text"], color,
                             font_path, bold_font_path)
        else:
            # Only trust the detected geometry when confidence is high enough
            # to be sure the fill found the actual bubble interior.
            usable = geom.usable_rect if geom.confidence >= 0.3 else None
            _draw_text_in_region(
                inpainted, region["bbox"], region["adapted_text"], color,
                font_path, bold_font_path, usable_rect=usable,
            )

    buffer = io.BytesIO()
    inpainted.save(buffer, format="PNG")
    return buffer.getvalue()


def redraw_panel_detailed(
    image_bytes: bytes, regions: list[dict], default_font: str | None = None
) -> tuple[bytes, str]:
    """redraw_panel, plus which inpainter actually produced the result
    ("remote" | "local" | "none").

    Separate from redraw_panel so existing callers keep their simple
    bytes-in/bytes-out contract, while the endpoint can report honestly
    which reconstruction the user is looking at. A LaMa result and an
    OpenCV smear are visually very different on drawn artwork, and a
    silent fallback would make them indistinguishable in the UI.
    """
    if not regions:
        raise RedrawError("At least one region is required to redraw a panel.")
    _validate_redrawable(regions)

    regions = _merge_overlapping_regions(regions)
    image = _load_image(image_bytes)
    bboxes = [r["bbox"] for r in regions]
    text_colors = [_estimate_text_color(image, bbox) for bbox in bboxes]
    text_boldness = [
        _estimate_text_boldness(image, r["bbox"], r.get("font") or default_font) for r in regions
    ]

    geometries = [comics_bubble.detect_bubble_geometry(image, bbox) for bbox in bboxes]
    inpainted, method = _inpaint_regions(image, bboxes, geometries=geometries)

    safe_colors = [
        _readable_color(color, _inpainted_background_color(inpainted, bbox))
        for color, bbox in zip(text_colors, bboxes)
    ]

    for region, color, is_bold, geom in zip(regions, safe_colors, text_boldness, geometries):
        chosen_font = region.get("font") or default_font
        bold_font_path = _resolve_bold_font_path(chosen_font)
        font_path = bold_font_path if is_bold else _resolve_font_path(chosen_font)
        kind = (region.get("kind") or "").lower()

        if kind == "sfx":
            _draw_sfx_region(inpainted, region["bbox"], region["adapted_text"], color,
                             font_path, bold_font_path)
        else:
            usable = geom.usable_rect if geom.confidence >= 0.3 else None
            _draw_text_in_region(
                inpainted, region["bbox"], region["adapted_text"], color,
                font_path, bold_font_path, usable_rect=usable,
            )

    buffer = io.BytesIO()
    inpainted.save(buffer, format="PNG")
    return buffer.getvalue(), method
