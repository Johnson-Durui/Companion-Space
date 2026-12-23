from __future__ import annotations

import json
import re
import unicodedata
import warnings
from collections.abc import Mapping, Sequence
from typing import Any

from app.learning.answer_marking import InvalidAnswer, grade_objective, read_answer
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks

_OBJECTIVE = {"choice", "multi", "numeric", "short"}
_RUBRIC = {"explain", "steps", "proof", "essay"}

__all__ = ["InvalidAnswer", "canonical_item_difficulty", "canonical_item_type", "grade_objective", "understand"]


def canonical_item_type(kind: str) -> str:
    return {"short_answer": "short", "blank": "short", "proof": "steps", "essay": "explain"}.get(kind, kind)


def canonical_item_difficulty(value: object) -> int:
    if isinstance(value, str):
        token = unicodedata.normalize("NFKC", value).strip().casefold()
        value = {"1": 1, "2": 2, "3": 3, "easy": 1, "medium": 2, "hard": 3}.get(token)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value in (1, 2, 3):
        return int(value)
    return 1


_INTENTS = {
    "answer", "question", "confusion", "request_example", "request_hint", "request_answer",
    "request_repeat", "request_slower", "request_faster", "request_style", "request_break",
    "skip_claim", "ack", "chitchat", "off_topic", "stop", "unclear",
}
_STYLES = {"guided", "direct", "analogy", "exam", "rigorous"}
_FIELDS = {"intent", "value", "style_id", "verdict", "hits", "reason", "right", "gap", "misconception", "evidence"}


def _require_verified(item: Mapping[str, Any]) -> None:
    verify = item.get("verify")
    if not isinstance(verify, Mapping) or verify.get("status") != "verified":
        raise ValueError("Only a verified item may be graded.")


def _rubric_points(item: Mapping[str, Any]) -> list[dict]:
    rubric = item.get("rubric")
    raw_points = rubric.get("points") if isinstance(rubric, Mapping) else rubric
    if not isinstance(raw_points, list):
        raise ValueError("A verified rubric item must have scoring points.")
    points = []
    for index, point in enumerate(raw_points, start=1):
        if isinstance(point, str):
            point = {"text": point, "required": True}
        if not isinstance(point, Mapping) or not isinstance(point.get("text"), str) or not point["text"].strip():
            raise ValueError("A rubric point must have text.")
        required = point.get("required", True)
        if not isinstance(required, bool):
            raise ValueError("A rubric scoring requirement must be a boolean.")
        points.append({"number": index, "text": point["text"], "required": required})
    if not any(point["required"] for point in points):
        raise ValueError("A verified rubric item requires at least one scoring point.")
    return points


def _unclear(issue: str) -> dict:
    return {"intent": "unclear", "verdict": "na", "reason": "na", "value": None, "issue": issue}


_EVIDENCE_STRIP = re.compile(r"[\s,，.。!！?？;；:：、\"'“”‘’「」『』()（）【】\[\]《》<>·—\-]+")


def _evidence_matches_student(evidence: str, student_text: str) -> bool:
    if not evidence:
        return False
    if evidence in student_text:
        return True
    cleaned_ev = _EVIDENCE_STRIP.sub("", unicodedata.normalize("NFKC", evidence)).casefold()
    if len(cleaned_ev) < 2:
        return False
    cleaned_st = _EVIDENCE_STRIP.sub("", unicodedata.normalize("NFKC", student_text)).casefold()
    return cleaned_ev in cleaned_st


def _parse(
    raw: str, student_text: str, item: Mapping[str, Any] | None, points: list[dict], *, probe: bool,
) -> dict:
    fields: dict[str, str] = {}
    with warnings.catch_warnings(record=True) as malformed:
        nodes = parse_blocks(raw)
    if malformed:
        raise ValueError("Unclosed understanding tag.")
    for node in nodes:
        if node.tag not in _FIELDS or node.tag in fields or node.children or node.attrs:
            raise ValueError("Unexpected understanding field.")
        fields[node.tag] = node.text.strip()
    intent = fields.get("intent")
    if intent not in _INTENTS:
        raise ValueError("Expected a valid student intent.")
    result: dict[str, Any] = {"intent": intent, "verdict": "na", "reason": "na", "value": None}
    if intent == "request_style":
        style_id = fields.get("style_id")
        if style_id not in _STYLES:
            raise ValueError("Expected a supported teaching style.")
        result["style_id"] = style_id
    if intent != "answer":
        return result

    evidence = fields.get("evidence", "")
    if probe:
        reason = fields.get("reason", "none")
        if reason not in {"sound", "unsound", "none"} or (reason != "none" and not _evidence_matches_student(evidence, student_text)):
            raise ValueError("A reason judgment must cite the student.")
        return {**result, "reason": reason, "evidence": evidence, "judged_by": "model"}
    if item is not None and item.get("type") in _OBJECTIVE:
        try:
            return {**result, "value": read_answer(item, fields.get("value"))}
        except InvalidAnswer:
            return _unclear("answer_value_invalid")
    if not points:
        return result

    if not _evidence_matches_student(evidence, student_text):
        raise ValueError("A rubric judgment must cite the student.")
    hits_text = fields.get("hits", "")
    if hits_text and not re.fullmatch(r"[0-9]{1,4}(?:\s*[,，]\s*[0-9]{1,4})*", hits_text):
        raise ValueError("Expected comma-separated rubric point numbers.")
    hits = {int(hit) for hit in re.split(r"[,，]", hits_text) if hit}
    if not hits.issubset({point["number"] for point in points}):
        raise ValueError("Rubric points must come from the verified item.")
    required = {point["number"] for point in points if point["required"]}
    verdict = fields.get("verdict")
    if verdict not in {"correct", "partial", "incorrect", "dont_know"} or (verdict == "dont_know" and hits):
        raise ValueError("Expected a rubric verdict consistent with its hits.")
    if (verdict == "correct" and not required.issubset(hits)) or (verdict == "incorrect" and hits):
        verdict = "partial"
    if verdict == "partial" and (not fields.get("right") or not fields.get("gap")):
        raise ValueError("Partial credit requires feedback on both strengths and gaps.")
    return {
        **result, "verdict": verdict, "hits": sorted(hits), "judged_by": "model",
        **{key: fields.get(key, "") for key in ("right", "gap", "misconception", "evidence")},
    }


async def understand(
    gateway: LLMGateway, student_text: str, *, item: Mapping[str, Any] | None = None,
    active_ask: Mapping[str, Any] | None = None, recent_dialogue: Sequence[Any] = (),
    known_misconceptions: Sequence[str] = (),
) -> dict:
    """Classify input and extract a prefill or grade a verified rubric response."""
    if not student_text.strip():
        return _unclear("student_text_empty")
    probe = (active_ask or {}).get("purpose") == "probe"
    points: list[dict] = []
    grading: dict[str, Any] = {}
    if probe and (item is None or not item.get("solution")):
        raise ValueError("A reason judgment requires a verified solution.")
    if item is not None:
        _require_verified(item)
        if probe:
            grading = {"reason_basis": item.get("solution", "")}
        elif item.get("type") in _RUBRIC:
            points = _rubric_points(item)
            grading = {"points": points}
    context = {
        "active_ask": {key: active_ask.get(key) for key in ("kind", "purpose")} if active_ask else None,
        "recent_dialogue": list(recent_dialogue[-6:]),
        "known_misconceptions": list(known_misconceptions),
    }
    public_item = {key: item.get(key) for key in ("type", "stem", "options")} if item else None
    try:
        return await gateway.complete_tagged(
            "live", "live/understand",
            {
                "item_context": data_block("context", json.dumps(context, ensure_ascii=False)),
                "item_stem": data_block("item", json.dumps(public_item, ensure_ascii=False)),
                "item_rubric": data_block("grading", json.dumps(grading, ensure_ascii=False)),
                "candidate_answer": data_block("student", student_text),
            },
            parse=lambda raw: _parse(raw, student_text, item, points, probe=probe),
            cache=False, max_tokens=768,
        )
    except LLMOutputError as exc:
        return _unclear(exc.public_code)
