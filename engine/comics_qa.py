"""Deterministic visual QA for a comics redraw request.

This module deliberately does not call an LLM. It checks the failure modes a
publisher needs surfaced before delivery: missing text, unsafe regions,
invalid geometry, overlapping regions, and text that only fits at the minimum
font size. The report is advisory; a human can still approve a panel whose
artwork or lettering is intentionally unusual.
"""
from __future__ import annotations

import io
from typing import Literal

from PIL import Image, ImageDraw

from . import comics_bubble, comics_redraw, comics_inpaint

Severity = Literal["error", "warning"]


def _overlap(a: dict, b: dict) -> bool:
    return (
        a["x"] < b["x"] + b["width"]
        and a["x"] + a["width"] > b["x"]
        and a["y"] < b["y"] + b["height"]
        and a["y"] + a["height"] > b["y"]
    )


def inspect_redraw_request(
    image_bytes: bytes, regions: list[dict], default_font: str | None = None
) -> dict:
    """Return a stable, JSON-ready quality report for a redraw request."""
    image = Image.open(io.BytesIO(image_bytes))
    image.load()
    image = comics_inpaint.flatten_to_rgb(image)
    draw = ImageDraw.Draw(image)
    width, height = image.size
    issues: list[dict] = []

    def add(severity: Severity, code: str, message: str, region: int | None = None):
        item = {"severity": severity, "code": code, "message": message}
        if region is not None:
            item["region"] = region
        issues.append(item)

    for index, region in enumerate(regions):
        bbox = region["bbox"]
        if not region.get("adapted_text", "").strip():
            add("error", "missing_text", "This region has no adapted text.", index)
        if region.get("kind") in comics_redraw.UNSAFE_REDRAW_KINDS:
            add("error", "unsafe_region", "This region is not safe to redraw.", index)
        if bbox["width"] <= 0 or bbox["height"] <= 0:
            add("error", "invalid_bbox", "This region has no drawable area.", index)
            continue
        if (
            bbox["x"] < 0
            or bbox["y"] < 0
            or bbox["x"] + bbox["width"] > width
            or bbox["y"] + bbox["height"] > height
        ):
            add("warning", "bbox_clipped", "The region extends beyond the panel and will be clipped.", index)

        font_name = region.get("font") or default_font
        font_path = comics_redraw._resolve_font_path(font_name)
        geometry = comics_bubble.detect_bubble_geometry(image, bbox)
        usable = geometry.usable_rect if geometry.confidence >= 0.3 else None
        if usable:
            left, top, right, bottom = usable
            box_width, box_height = right - left, bottom - top
        else:
            left, top, right, bottom = comics_redraw._clamp_bbox(bbox, image.size)
            box_width, box_height = right - left, bottom - top
        font, _ = comics_redraw._fit_text(
            region.get("adapted_text", ""), box_width, box_height, draw, font_path
        )
        if font.size <= 8:
            add(
                "warning",
                "minimum_font_size",
                "The adapted text only fits at the minimum readable font size.",
                index,
            )

    for left_index, left_region in enumerate(regions):
        for right_index in range(left_index + 1, len(regions)):
            if _overlap(left_region["bbox"], regions[right_index]["bbox"]):
                add(
                    "warning",
                    "overlapping_regions",
                    "Two text regions overlap and may produce competing lettering.",
                    left_index,
                )
                break

    error_count = sum(issue["severity"] == "error" for issue in issues)
    warning_count = sum(issue["severity"] == "warning" for issue in issues)
    score = max(0, 100 - error_count * 35 - warning_count * 15)
    return {
        "score": score,
        "status": "needs_review" if issues else "pass",
        "issues": issues,
        "region_count": len(regions),
        "image_size": {"width": width, "height": height},
    }
