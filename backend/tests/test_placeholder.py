"""Tests for the SVG placeholder generator."""

from __future__ import annotations

from app.placeholder import render_placeholder_svg


def test_svg_escapes_text() -> None:
    svg = render_placeholder_svg("a <b> & c", "#112233")
    assert svg.startswith("<svg")
    assert "#112233" in svg
    assert "&lt;b&gt;" in svg
    assert "&amp;" in svg
    assert "<b>" not in svg


def test_invalid_color_falls_back() -> None:
    svg = render_placeholder_svg("hello", "javascript:alert(1)")
    assert "javascript" not in svg
    assert "#4f46e5" in svg


def test_long_text_is_wrapped_and_truncated() -> None:
    svg = render_placeholder_svg("word " * 200)
    assert svg.count("<tspan") <= 8
