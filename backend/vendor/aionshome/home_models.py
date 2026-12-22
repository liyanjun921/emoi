"""Selected AionsHome data models, used by the Émoi workspace adapter."""


# Copyright (c) 2026 death34018-hue. MIT license, see adjacent LICENSE.


import math
import random
import re
from typing import Any


BOARD_WIDTH = 900


BOARD_HEIGHT = 1200


VALID_BRUSHES = ("marker", "pencil", "crayon", "highlighter", "wobbly", "eraser")


_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _safe_float(value: Any, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def _safe_hex_color(value: Any, default: str = "#3d312a") -> str:
    text = str(value or "").strip()
    if _HEX_COLOR_RE.fullmatch(text):
        if len(text) == 4:
            return "#" + "".join(ch * 2 for ch in text[1:]).lower()
        return text.lower()
    return default


def normalize_stroke_payload(
    raw: dict[str, Any] | None,
    *,
    default_brush: str = "marker",
    default_wobble: float = 0.0,
) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    raw_points = data.get("points")
    if not isinstance(raw_points, list):
        raise ValueError("笔画缺少坐标点")

    points: list[list[float]] = []
    for pt in raw_points:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            x = _clamp(_safe_float(pt[0], -1), 0.0, float(BOARD_WIDTH))
            y = _clamp(_safe_float(pt[1], -1), 0.0, float(BOARD_HEIGHT))
            if x >= 0 and y >= 0:
                points.append([round(x, 1), round(y, 1)])
        elif isinstance(pt, dict) and "x" in pt and "y" in pt:
            x = _clamp(_safe_float(pt.get("x"), -1), 0.0, float(BOARD_WIDTH))
            y = _clamp(_safe_float(pt.get("y"), -1), 0.0, float(BOARD_HEIGHT))
            if x >= 0 and y >= 0:
                points.append([round(x, 1), round(y, 1)])
        if len(points) >= 600:
            break

    if len(points) < 2:
        raise ValueError("笔画至少需要两个坐标点")

    brush = str(data.get("brush") or default_brush).strip().lower()
    if brush not in VALID_BRUSHES:
        brush = default_brush if default_brush in VALID_BRUSHES else "marker"

    wobble_default = default_wobble
    if brush == "wobbly" and wobble_default <= 0:
        wobble_default = 1.2
    wobble = 0.0 if brush == "eraser" else round(_clamp(_safe_float(data.get("wobble"), wobble_default), 0.0, 2.5), 2)

    max_width = 48.0 if brush == "eraser" else 28.0
    width = _clamp(_safe_float(data.get("width"), 22.0 if brush == "eraser" else 6.0), 2.0, max_width)
    color = _safe_hex_color(data.get("color"), "#3d312a")
    closed = False if brush == "eraser" else bool(data.get("closed", False))
    fill_raw = "" if brush == "eraser" else str(data.get("fill") or "").strip()
    fill = _safe_hex_color(fill_raw, "") if _HEX_COLOR_RE.fullmatch(fill_raw) else ""
    seed = _safe_int(data.get("seed"), random.randint(1, 999999))
    if seed <= 0:
        seed = abs(seed) + 1

    return {
        "points": points,
        "color": color,
        "width": round(width, 1),
        "brush": brush,
        "wobble": wobble,
        "seed": seed,
        "closed": closed,
        "fill": fill,
    }


VALID_STATUSES = {"active", "fulfilled", "released"}


def normalize_status(status: str) -> str:
    value = (status or "active").strip().lower()
    if value not in VALID_STATUSES:
        raise ValueError("invalid status")
    return value
