"""Bring a lesson plan that a model has written into the one shape that a lesson needs.

What is only written in another way is put right, and what the lesson does not need is left out.
A plan is refused if it leaves out a knowledge point of the lesson, because the student's progress
would then show something that was never taught. With `ask_again` it is also refused for a mistake
that the model can put right itself at the price of one more reply.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import Any

APPROACH_KINDS = {"intuition", "example", "visual", "formal", "analogy", "contrast"}
_ENOUGH_APPROACHES = 2
_MOST_KEY_POINTS = 6
_LONGEST_LESSON = 600


class LessonPlanError(ValueError):
    """No lesson can be prepared. The code tells the student why, and what to do."""

    def __init__(self, message: str, code: str = "lesson_prepare_failed") -> None:
        super().__init__(message)
        self.code = code


def _line(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _lines(value: object) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [text for entry in entries if (text := _line(entry.get("text") if isinstance(entry, dict) else entry))]


def _minutes(value: object, otherwise: int) -> int:
    if isinstance(value, str):
        number = re.search(r"\d+(?:\.\d+)?", value)
        value = float(number[0]) if number else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return otherwise
    return round(value) if 1 <= value <= _LONGEST_LESSON else otherwise


def _reference(value: object) -> str:
    return str(value) if isinstance(value, int) and not isinstance(value, bool) else _line(value)


def _references(value: object, field: str, ask_again: bool) -> list[str]:
    found = []
    for entry in value if isinstance(value, list) else [] if value is None else [value]:
        if isinstance(entry, dict) and not ask_again:
            entry = entry.get("id")
        reference = _reference(entry)
        if not reference and ask_again:
            raise LessonPlanError(f"The {field} field must be a list of lesson item ID strings.")
        if reference:
            found.append(reference)
    return list(dict.fromkeys(found))


def _backfills(value: object, points: Mapping[str, Any], ask_again: bool) -> list[dict[str, str]]:
    found = []
    for entry in value if isinstance(value, list) else []:
        kp_id, check = (entry.get("kp_id"), entry.get("check")) if isinstance(entry, dict) else (None, None)
        if isinstance(kp_id, str) and isinstance(check, str):
            found.append({"kp_id": _find_point(kp_id, points) or kp_id, "check": check})
        elif ask_again:
            raise LessonPlanError("Each backfills entry must have string kp_id and check fields.")
    return found


def _find_point(value: object, points: Mapping[str, Mapping[str, Any]]) -> str | None:
    """A knowledge point by its identifier or, if the model wrote that instead, by its name."""
    if not isinstance(value, str):
        return None
    if value in points:
        return value
    named = [kp_id for kp_id, point in points.items() if _line(point.get("name")).casefold() == value.strip().casefold()]
    return named[0] if len(named) == 1 else None


def _approaches(value: object, count: int) -> list[dict[str, Any]]:
    found = []
    for entry in value if isinstance(value, list) else []:
        if not isinstance(entry, dict):
            continue
        kind, outline = _line(entry.get("kind")).casefold(), _line(entry.get("outline"))
        if kind not in APPROACH_KINDS or not outline:
            continue
        place = entry.get("keypoint", "all")
        for point in place if isinstance(place, list) else [place]:
            index = int(point) if isinstance(point, str) and point.strip().isdecimal() else point
            whole = isinstance(index, bool) or not isinstance(index, int) or index < 0
            found.append({"kind": kind, "keypoint": "all" if whole else min(index, count - 1), "outline": outline})
    return found


def dependencies(value: object, count: int) -> list[int]:
    """The key points that a question needs. One that does not say is asked after all of them."""
    needed = set()
    for entry in value if isinstance(value, list) else [value]:
        index = int(entry) if isinstance(entry, str) and entry.strip().isdecimal() else entry
        if isinstance(index, int) and not isinstance(index, bool) and index >= 0:
            needed.add(min(index, count - 1))
    return sorted(needed) or list(range(count))


def _segments(plan: Mapping[str, Any], points: Mapping[str, Mapping[str, Any]], ask_again: bool) -> list[dict[str, Any]]:
    raw = plan.get("segments")
    if not isinstance(raw, list) or (ask_again and not all(isinstance(entry, dict) for entry in raw)):
        raise LessonPlanError("The lesson plan needs a list of segments, each an object.")
    segments = [dict(entry) for entry in raw if isinstance(entry, dict)]
    if ask_again and any(entry.get("kp_id") is not None and not isinstance(entry["kp_id"], str) for entry in segments):
        raise LessonPlanError("The kp_id of a segment must be a string.")
    found = [_find_point(entry.get("kp_id"), points) for entry in segments]
    if len(points) == 1 and not any(found):
        found = [next(iter(points))] * len(segments)  # There is nothing else the lesson could be about.
    segments = [{**entry, "kp_id": kp_id} for entry, kp_id in zip(segments, found, strict=True) if kp_id]
    missing = [_line(point.get("name")) or kp_id for kp_id, point in points.items() if kp_id not in found]
    if missing:
        raise LessonPlanError(f"No segment teaches {', '.join(missing)}. Use the supplied kp_id of each knowledge point.")
    return segments


def _segment(
    segment: dict[str, Any], number: int, taken: set[str], points: Mapping[str, Mapping[str, Any]], ask_again: bool,
) -> dict[str, Any]:
    point = points[segment["kp_id"]]
    goal = _line(segment.get("goal"))
    key_points = _lines(segment.get("keypoints")) or [goal or _line(point.get("summary")) or _line(point.get("name"))]
    if len(key_points) > _MOST_KEY_POINTS:
        key_points = [*key_points[:_MOST_KEY_POINTS - 1], "; ".join(key_points[_MOST_KEY_POINTS - 1:])]
    identifier = _reference(segment.get("id"))
    if not identifier or identifier in taken:
        identifier = next(name for step in range(len(taken) + 1) if (name := f"s{number + step}") not in taken)
    taken.add(identifier)
    approaches = _approaches(segment.get("approaches"), len(key_points))
    if ask_again and any(
        len({entry["kind"] for entry in approaches if entry["keypoint"] in ("all", index)}) < _ENOUGH_APPROACHES
        for index in range(len(key_points))
    ):
        raise LessonPlanError("Each key point needs at least two different teaching approaches with an outline.")
    examples = segment.get("examples")
    return {
        **segment,
        "id": identifier,
        "kind": _line(segment.get("kind")) or "concept",
        "goal": goal or key_points[0],
        "keypoints": key_points,
        "approaches": approaches,
        "examples": [dict(entry) for entry in examples if isinstance(entry, dict)] if isinstance(examples, list) else [],
        "misconceptions": _lines(segment.get("misconceptions")),
        "checks": _references(segment.get("checks"), "checks", ask_again),
        "backfills": _backfills(segment.get("backfills"), points, ask_again),
    }


def _objectives(plan: Mapping[str, Any], points: Mapping[str, Any], segments: list[dict[str, Any]], ask_again: bool) -> list[dict[str, str]]:
    raw = plan.get("objectives")
    entries = [entry for entry in raw if isinstance(entry, dict)] if isinstance(raw, list) else []
    if ask_again and any(entry.get("kp_id") is not None and not isinstance(entry["kp_id"], str) for entry in entries):
        raise LessonPlanError("The lesson objectives must be objects with string kp_id fields.")
    texts = {segment["kp_id"]: segment["goal"] for segment in reversed(segments)}
    for entry in reversed(entries):
        kp_id = _find_point(entry.get("kp_id"), points)
        if kp_id and _line(entry.get("text")):
            texts[kp_id] = _line(entry["text"])
    return [{"kp_id": kp_id, "text": texts[kp_id]} for kp_id in points]


def _items(plan: Mapping[str, Any], points: Mapping[str, Any], segments: list[dict[str, Any]], ask_again: bool) -> dict[str, Any]:
    raw = plan.get("items")
    if isinstance(raw, list):
        raw = {
            _reference(entry.get("id")) or f"c{number}": entry
            for number, entry in enumerate(raw, 1) if isinstance(entry, dict)
        }
    if not isinstance(raw, dict):
        if ask_again:
            raise LessonPlanError("The lesson plan needs an object of items, one for each question.")
        raw = {}
    users = {ref: segment for segment in reversed(segments) for ref in segment["checks"]}
    items = {}
    for local_id, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        variant = item.get("variant_of")
        if ask_again and variant is not None and not _reference(variant):
            raise LessonPlanError(f"Item {local_id} variant_of must be a lesson item ID string or null.")
        item["variant_of"] = _reference(variant) or None
        item["bank_id"] = _line(item.get("bank_id")) or None
        segment = users.get(local_id)
        kp_id = _find_point(item.get("kp_id"), points) or (segment["kp_id"] if segment else None)
        if kp_id is None and len(points) == 1:
            kp_id = next(iter(points))
        item["kp_id"] = kp_id
        segment = segment or next((entry for entry in segments if entry["kp_id"] == kp_id), segments[0])
        item["keypoints"] = dependencies(item.get("keypoints"), len(segment["keypoints"]))
        items[str(local_id)] = item
    return items


def shape_plan(
    candidate: Mapping[str, Any], points: Mapping[str, Mapping[str, Any]], *, title: str, minutes: int, ask_again: bool,
) -> dict[str, Any]:
    plan = json.loads(json.dumps(candidate))
    taken: set[str] = set()
    segments = [
        _segment(segment, number, taken, points, ask_again)
        for number, segment in enumerate(_segments(plan, points, ask_again), 1)
    ]
    total = _minutes(plan.get("est_minutes"), minutes)
    for segment in segments:
        segment["est_minutes"] = _minutes(segment.get("est_minutes"), max(1, total // len(segments)))
    wrap = plan.get("wrap")
    cards = wrap.get("cards") if isinstance(wrap, dict) else None
    return {
        **plan,
        "title": _line(plan.get("title")) or title,
        "est_minutes": total,
        "objectives": _objectives(plan, points, segments, ask_again),
        "segments": segments,
        "practice": _references(plan.get("practice"), "practice", ask_again),
        "wrap": {
            "summary_points": _lines(wrap.get("summary_points") if isinstance(wrap, dict) else wrap),
            "cards": [card for card in cards if isinstance(card, dict)] if isinstance(cards, list) else [],
        },
        "items": _items(plan, points, segments, ask_again),
    }
