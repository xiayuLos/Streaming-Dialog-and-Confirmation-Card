"""SVG placeholder image generator.

Given a text prompt and a color it returns an SVG that renders the prompt over
a solid background. No external image libraries are required, so the demo has
no dependency on Pillow or system fonts.
"""

from __future__ import annotations

import re
from html import escape

_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_DEFAULT_COLOR = "#4f46e5"


def _safe_color(color: str | None) -> str:
    """Only accept hex colors so the SVG cannot be used for injection."""
    if color:
        candidate = color.strip()
        if _COLOR_RE.match(candidate):
            return candidate
    return _DEFAULT_COLOR


def _wrap(text: str, width: int, max_lines: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
        while len(current) > width:
            lines.append(current[:width])
            current = current[width:]
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max(1, width - 1)].rstrip() + "…"
    return lines or [""]


def render_placeholder_svg(
    text: str,
    color: str | None = None,
    width: int = 640,
    height: int = 360,
) -> str:
    fill = _safe_color(color)
    prompt = (text or "占位图").strip() or "占位图"
    lines = _wrap(prompt, 34, 8)

    line_height = 34
    start_y = 96
    tspans = "\n".join(
        f'      <tspan x="32" dy="{0 if index == 0 else line_height}">{escape(line)}</tspan>'
        for index, line in enumerate(lines)
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="占位图">\n'
        f'  <rect width="{width}" height="{height}" fill="{fill}"/>\n'
        f'  <g fill="#ffffff" font-family="Verdana, Helvetica, Arial, sans-serif" '
        f'font-size="24" font-weight="600">\n'
        f'    <text x="32" y="{start_y}">\n'
        f"{tspans}\n"
        f"    </text>\n"
        f"  </g>\n"
        f'  <text x="32" y="{height - 24}" fill="#ffffff" fill-opacity="0.75" '
        f'font-family="Verdana, Helvetica, Arial, sans-serif" font-size="14">'
        f"占位图 · 由提示词生成</text>\n"
        f"</svg>\n"
    )
