from __future__ import annotations

import io

from PIL import Image

from engine.comics_qa import inspect_redraw_request, inspect_rendered_output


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


def test_rendered_qa_detects_a_noop_output():
    source = _png_bytes()
    report = inspect_rendered_output(
        source,
        source,
        [{"bbox": {"x": 20, "y": 20, "width": 80, "height": 40}, "adapted_text": "Hello."}],
    )

    assert report["status"] == "needs_review"
    assert any(issue["code"] == "render_no_change" for issue in report["issues"])


def test_rendered_qa_accepts_a_localized_render_change():
    source = Image.new("RGB", (240, 140), "white")
    rendered = source.copy()
    rendered.paste((0, 0, 0), (30, 30, 90, 60))
    source_bytes = _png_bytes()
    rendered_buffer = io.BytesIO()
    rendered.save(rendered_buffer, format="PNG")

    report = inspect_rendered_output(
        source_bytes,
        rendered_buffer.getvalue(),
        [{"bbox": {"x": 20, "y": 20, "width": 100, "height": 60}, "adapted_text": "Hello."}],
    )

    assert not any(issue["code"] == "render_no_change" for issue in report["issues"])


def test_rendered_qa_flattens_transparent_pngs_before_comparing():
    source = Image.new("RGBA", (240, 140), (255, 255, 255, 0))
    rendered = source.copy()
    rendered.paste((0, 0, 0, 255), (30, 30, 90, 60))
    source_buffer = io.BytesIO()
    rendered_buffer = io.BytesIO()
    source.save(source_buffer, format="PNG")
    rendered.save(rendered_buffer, format="PNG")

    report = inspect_rendered_output(
        source_buffer.getvalue(),
        rendered_buffer.getvalue(),
        [{"bbox": {"x": 20, "y": 20, "width": 100, "height": 60}, "adapted_text": "Hello."}],
    )

    assert not any(issue["code"] == "output_dimensions_changed" for issue in report["issues"])
    assert not any(issue["code"] == "render_no_change" for issue in report["issues"])
