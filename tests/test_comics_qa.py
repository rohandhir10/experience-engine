from __future__ import annotations

import io

from PIL import Image

from engine.comics_qa import inspect_redraw_request


def _png_bytes(size=(240, 140)):
    image = Image.new("RGB", size, "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_clean_redraw_request_passes_without_issues():
    report = inspect_redraw_request(
        _png_bytes(),
        [{"bbox": {"x": 20, "y": 20, "width": 180, "height": 80}, "adapted_text": "Stay here."}],
    )

    assert report["status"] == "pass"
    assert report["score"] == 100
    assert report["issues"] == []


def test_qa_surfaces_missing_text_overlap_and_clipping():
    report = inspect_redraw_request(
        _png_bytes(),
        [
            {"bbox": {"x": -5, "y": 20, "width": 100, "height": 50}, "adapted_text": ""},
            {"bbox": {"x": 40, "y": 30, "width": 100, "height": 50}, "adapted_text": "Hello."},
        ],
    )

    codes = {issue["code"] for issue in report["issues"]}
    assert report["status"] == "needs_review"
    assert {"missing_text", "bbox_clipped", "overlapping_regions"} <= codes
    assert report["score"] < 100


def test_qa_marks_background_regions_as_errors():
    report = inspect_redraw_request(
        _png_bytes(),
        [
            {
                "bbox": {"x": 20, "y": 20, "width": 80, "height": 40},
                "adapted_text": "CRASH",
                "kind": "background",
            }
        ],
    )

    issue = next(item for item in report["issues"] if item["code"] == "unsafe_region")
    assert issue["severity"] == "error"
