"""Drawings on the board: a small set of strokes that a model can write and a page can draw safely.

A drawing is built up in steps, in the order the tutor talks about them. The canvas is 100 wide and
60 high, with its origin at the top left. Every stroke is one shape with its numbers:

    {"steps": [{"note": "...", "draw": [{"arrow": [[70, 50], [48, 30]], "label": "...", "color": "red"}]}]}
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import Any

COLORS = ("ink", "blue", "red", "green", "orange", "gray")
MOST_STEPS, MOST_STROKES = 6, 40
_LEFT, _RIGHT, _TOP, _BOTTOM = -10.0, 110.0, -8.0, 68.0
_LONGEST_LABEL, _LONGEST_NOTE, _LONGEST_ALT = 24, 80, 160
# How many points a shape of points takes, and how many numbers a shape of numbers takes.
_POINTS = {"line": (2, 12), "arrow": (2, 12), "curve": (3, 24), "shape": (3, 16), "angle": (3, 3)}
_NUMBERS = {"rect": 4, "circle": 3, "ellipse": 4, "dot": 2, "text": 2}


def _number(value: object) -> float | None:
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    return round(float(value), 2)


def _words(value: object, longest: int) -> str:
    # A label is drawn as plain text, so the marks of a formula would only stand in the way.
    text = re.sub(r"\s+", " ", value.replace("$", "")).strip() if isinstance(value, str) else ""
    return text[:longest]


def _point(value: object) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 2:
        return None
    x, y = (_number(entry) for entry in value)
    if x is None or y is None:
        return None
    return [min(max(x, _LEFT), _RIGHT), min(max(y, _TOP), _BOTTOM)]


def _shape(kind: str, value: object) -> list | None:
    if kind in _POINTS:
        fewest, most = _POINTS[kind]
        points = [_point(entry) for entry in value] if isinstance(value, list) else []
        if not fewest <= len(points) <= most or any(point is None for point in points):
            return None
        return points if any(point != points[0] for point in points) else None
    numbers = [_number(entry) for entry in value] if isinstance(value, list) else []
    if len(numbers) != _NUMBERS[kind] or any(number is None for number in numbers):
        return None
    if any(size <= 0 or size > 130 for size in numbers[2:]):
        return None
    place = _point(numbers[:2])
    return [*place, *numbers[2:]] if place else None


def _stroke(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    kinds = [kind for kind in (*_POINTS, *_NUMBERS) if kind in raw]
    if len(kinds) != 1:
        return None
    kind = kinds[0]
    shape = _shape(kind, raw[kind])
    label = _words(raw.get("label"), _LONGEST_LABEL)
    if shape is None or (kind == "text" and not label):
        return None
    color, fill = raw.get("color"), raw.get("fill")
    return {
        kind: shape,
        **({"label": label} if label else {}),
        **({"color": color} if color in COLORS or color == "none" else {}),
        **({"fill": fill} if fill in COLORS else {}),
        **({"dashed": True} if raw.get("dashed") is True else {}),
    }


def read_sketch(content: str) -> dict[str, Any] | None:
    """Keep every stroke that can be drawn. Return None when nothing is left to look at."""
    try:
        data = json.loads(re.sub(r"\A\s*```[a-z]*\s*|\s*```\s*\Z", "", content))
    except (TypeError, ValueError):
        return None
    if not isinstance(data, Mapping):
        return None
    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list):
        raw_steps = [{"note": data.get("note"), "draw": data.get("draw")}]
    steps, left = [], MOST_STROKES
    for raw in raw_steps[:MOST_STEPS]:
        drawn = raw.get("draw") if isinstance(raw, Mapping) else None
        strokes = [stroke for stroke in map(_stroke, drawn if isinstance(drawn, list) else ()) if stroke][:left]
        left -= len(strokes)
        note = _words(raw.get("note"), _LONGEST_NOTE) if isinstance(raw, Mapping) else ""
        if strokes:
            steps.append({**({"note": note} if note else {}), "draw": strokes})
    if not steps:
        return None
    alt = _words(data.get("alt"), _LONGEST_ALT)
    return {**({"alt": alt} if alt else {}), "steps": steps}


def sketch_lines(content: str) -> list[str]:
    """What each step shows, for the tutor who points at step k and the learner who asks about it."""
    sketch = read_sketch(content)
    if sketch is None:
        return []
    return [
        step.get("note") or ", ".join(stroke["label"] for stroke in step["draw"] if stroke.get("label")) or "-"
        for step in sketch["steps"]
    ]
