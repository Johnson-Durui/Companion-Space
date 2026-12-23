"""Questions a model has written: brought into one shape, searched for leaks, solved again by an independent reader."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.analysis.item_verifier import ItemVerifier
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.providers.errors import ProviderError
from app.teaching.planner import LessonPlanner, _valid_fallback_hints
from app.teaching.understanding import canonical_item_difficulty, canonical_item_type
from app.teaching.validators import answer_leaks, build_forbidden

_STORED = (
    "type", "difficulty", "stem", "options", "answer", "accepted", "solution", "fallback_hints", "distractors",
    "unit",
)


def _beliefs(raw: object, item: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """What a learner who picks a wrong option believes. The right option never carries one."""
    if item["type"] != "choice" or not isinstance(raw, Mapping):
        return {}
    wrong = {option["key"] for option in item["options"]} - {item["answer"]}
    beliefs = {}
    for key, value in raw.items():
        text = value.get("text") if isinstance(value, Mapping) else value
        if str(key).strip() in wrong and isinstance(text, str) and text.strip():
            beliefs[str(key).strip()] = {"text": text.strip()[:200]}
    return beliefs


def prepare_question(raw: object, kp_id: str) -> dict[str, Any] | None:
    """Return a question in the shape of the question bank, or None if it cannot be asked fairly."""
    if not isinstance(raw, Mapping):
        return None
    item = dict(raw)
    if isinstance(item.get("options"), dict):
        item["options"] = [
            {"key": str(key).strip(), "text": str(value).strip()}
            for key, value in item["options"].items()
            if str(key).strip()
        ]
    item["kp_id"] = kp_id
    item["type"] = canonical_item_type(str(item.get("type") or "choice"))
    item["difficulty"] = canonical_item_difficulty(item.get("difficulty"))
    if not item.get("stem") or item.get("answer") is None or not item.get("solution"):
        return None
    if not LessonPlanner._canonicalize_objective(item):
        return None
    hints = _valid_fallback_hints(item.get("fallback_hints"))
    if hints is None:
        return None
    item["fallback_hints"] = hints
    item["forbidden"] = build_forbidden(item)
    if any(answer_leaks(hint, item["forbidden"]) for hint in hints.values()):
        return None
    beliefs = _beliefs(item.pop("distractors", None), item)
    if beliefs:
        item["distractors"] = beliefs
    return item


async def solve_again(gateway: LLMGateway, item: Mapping[str, Any]) -> dict[str, Any] | None:
    """Let a second reader solve the question from its stem alone. Only an agreed answer comes back."""
    payload = {key: item[key] for key in ("type", "stem", "options", "answer", "accepted", "unit") if key in item}
    try:
        verdict = await ItemVerifier(gateway).verify(payload)
    except (LLMOutputError, ProviderError, ValueError):
        return None
    if verdict.get("status") != "verified":
        return None
    return {**{key: item[key] for key in _STORED if key in item}, "verify": verdict}
