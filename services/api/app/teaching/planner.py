from __future__ import annotations

import asyncio
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any
from uuid import uuid4

from app.analysis.item_verifier import ItemVerifier, numeric_value
from app.analysis.retrieval import RetrievedChunk, retrieve_for_kp
from app.learning.memory import recall_course_memories
from app.llm.errors import LLMOutputError
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.llm.tagged_grammar import (
    LLAMA_CPP_NON_REASONING,
    LocalTaggedVariant,
    lesson_check_scope_grammar,
    lesson_checks_grammar,
    lesson_plan_grammar,
)
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.teaching.understanding import canonical_item_difficulty, canonical_item_type
from app.teaching.validators import answer_leaks, build_forbidden

_OBJECTIVE_TYPES = {"choice", "multi", "numeric", "short"}
_APPROACH_KINDS = {"intuition", "example", "visual", "formal", "analogy", "contrast"}
_TYPE_ALIASES = {
    "single_choice": "choice",
    "single-choice": "choice",
    "mcq": "choice",
    "multiple_choice": "choice",
    "multiple-choice": "choice",
    "multi_choice": "multi",
    "multi-choice": "multi",
    "multi_select": "multi",
    "multi-select": "multi",
    "multiple_select": "multi",
    "multiple-select": "multi",
    "number": "numeric",
    "numerical": "numeric",
    "calculation": "numeric",
    "calc": "numeric",
    "fill_blank": "short",
    "fill-blank": "short",
    "fill_in_blank": "short",
    "fill-in-the-blank": "short",
    "short-answer": "short",
}
_TRUE_FALSE_TYPES = {"true_false", "true-false", "boolean", "judge", "tf"}
_TRUE_VALUES = {"true", "t", "yes", "y", "1", "对", "正确", "是"}
_FALSE_VALUES = {"false", "f", "no", "n", "0", "错", "错误", "否"}
_NUMBER_GLYPHS = str.maketrans("０１２３４５６７８９＋－．／−⁄％", "0123456789+-./-/%")
_LATEX_FRAC = re.compile(
    r"^([+-]?)\s*\\(?:d|t)?frac\s*\{\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*\}\s*\{\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*\}$"
)
_THOUSANDS_NUM = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?$")
_STR_OPTION = re.compile(r"^\s*[\(（]?([A-Za-z])[\)）\.\)、:：]\s*(.+?)\s*$")


def _has_answer(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(value)
    return False


def _format_fraction(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    denom = value.denominator
    twos = 0
    while denom % 2 == 0:
        denom //= 2
        twos += 1
    fives = 0
    while denom % 5 == 0:
        denom //= 5
        fives += 1
    if denom == 1 and max(twos, fives) <= 6:
        power = max(twos, fives)
        scaled = value.numerator * (5 ** (power - fives)) * (2 ** (power - twos))
        sign = "-" if scaled < 0 else ""
        digits = str(abs(scaled)).zfill(power + 1)
        whole, frac_part = digits[:-power], digits[-power:].rstrip("0")
        return f"{sign}{whole}.{frac_part}" if frac_part else f"{sign}{whole}"
    return f"{value.numerator}/{value.denominator}"


def _canonicalize_numeric(raw: object) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return str(raw)
    if isinstance(raw, float):
        if not math.isfinite(raw):
            return None
        text = format(Decimal(str(raw)), "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".") or "0"
        return text if numeric_value(text) is not None else None
    if not isinstance(raw, str):
        return None
    text = raw.translate(_NUMBER_GLYPHS).strip()
    if not text:
        return None
    while True:
        if len(text) >= 4 and text.startswith("$$") and text.endswith("$$"):
            text = text[2:-2].strip()
        elif len(text) >= 2 and text.startswith("$") and text.endswith("$") and text.count("$") == 2:
            text = text[1:-1].strip()
        elif len(text) >= 4 and text.startswith(r"\(") and text.endswith(r"\)"):
            text = text[2:-2].strip()
        elif len(text) >= 4 and text.startswith(r"\[") and text.endswith(r"\]"):
            text = text[2:-2].strip()
        else:
            break
    text = text.replace(r"\left", "").replace(r"\right", "").replace(r"\displaystyle", "").strip()
    text = text.replace(r"\%", "%")
    if _THOUSANDS_NUM.fullmatch(text):
        text = text.replace(",", "")
    is_percent = text.endswith("%")
    if is_percent:
        text = text[:-1].strip()
    if not text:
        return None
    frac_match = _LATEX_FRAC.fullmatch(text)
    if frac_match:
        sign, num_s, den_s = frac_match.groups()
        num, den = numeric_value(num_s), numeric_value(den_s)
        if num is None or den is None or den == 0:
            return None
        value = num / den
        if sign == "-":
            value = -value
        if is_percent:
            return _format_fraction(value / 100)
        return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"
    compact = re.sub(r"\s*/\s*", "/", text)
    if any(ch.isspace() for ch in compact):
        return None
    value = numeric_value(compact)
    if value is None:
        return None
    if is_percent:
        return _format_fraction(value / 100)
    return compact


def _normalize_options(raw: object) -> list[dict[str, str]] | None:
    if isinstance(raw, dict):
        result: list[dict[str, str]] = []
        for key, value in raw.items():
            k = str(key).strip()
            if not k or value is None or isinstance(value, (dict, list)):
                return None
            t = str(value).strip()
            if not t:
                return None
            result.append({"key": k, "text": t})
        return result if len(result) >= 2 else None
    if isinstance(raw, list):
        if len(raw) < 2:
            return None
        if all(isinstance(entry, dict) for entry in raw):
            result = []
            for entry in raw:
                k = str(entry.get("key", "")).strip()
                raw_text = entry.get("text")
                if not k or raw_text is None or isinstance(raw_text, (dict, list)):
                    return None
                t = str(raw_text).strip()
                if not t:
                    return None
                result.append({"key": k, "text": t})
            return result
        if all(isinstance(entry, str) for entry in raw):
            result = []
            for entry in raw:
                match = _STR_OPTION.match(entry)
                if not match:
                    return None
                result.append({"key": match.group(1).upper(), "text": match.group(2).strip()})
            return result
    return None


def _match_single_option(raw: object, options: list[dict[str, str]], by_key: dict[str, str]) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, list):
        if len(raw) != 1:
            return None
        raw = raw[0]
        if raw is None or isinstance(raw, (bool, list, dict)):
            return None
    if isinstance(raw, dict):
        return None
    text = unicodedata.normalize("NFKC", str(raw)).strip()
    if not text:
        return None
    folded = text.casefold()
    if folded in by_key:
        return by_key[folded]
    stripped = re.sub(r"^[\(（\s]+|[\)）\.\)、:：\s]+$", "", text).casefold()
    if stripped in by_key:
        return by_key[stripped]
    matches = [opt["key"] for opt in options if opt["text"].strip().casefold() == folded]
    if len(matches) == 1:
        return matches[0]
    ans_canonical = _canonicalize_numeric(text)
    if ans_canonical is not None:
        ans_num = numeric_value(ans_canonical)
        if ans_num is not None:
            num_matches = [
                opt["key"]
                for opt in options
                if (opt_c := _canonicalize_numeric(opt["text"])) is not None
                and numeric_value(opt_c) == ans_num
            ]
            if len(num_matches) == 1:
                return num_matches[0]
    prefix = _STR_OPTION.match(text)
    if prefix:
        cand_key = by_key.get(prefix.group(1).casefold())
        if cand_key is not None:
            opt_text = next((opt["text"] for opt in options if opt["key"] == cand_key), "")
            if opt_text.strip().casefold() == prefix.group(2).strip().casefold():
                return cand_key
    return None


def _format_rejected(rejected_ids: set[str], reasons: dict[str, str]) -> str:
    parts = [
        f"{local_id} ({reasons[local_id]})" if local_id in reasons else local_id
        for local_id in sorted(rejected_ids)
    ]
    return f"Rejected items: {', '.join(parts)}."


class LessonPlanError(ValueError):
    """A safe, source-grounded lesson plan could not be prepared."""


def _json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _parse_plan(raw: str) -> dict[str, Any]:
    roots = [node for node in parse_blocks(raw) if node.tag == "lesson_plan"]
    if len(roots) != 1 or roots[0].children:
        raise ValueError("Expected one plain lesson_plan JSON block.")
    value = json.loads(roots[0].text)
    if not isinstance(value, dict):
        raise ValueError("Lesson plan must be an object.")
    return value


def _parse_items(raw: str) -> list[dict[str, Any]]:
    roots = [node for node in parse_blocks(raw) if node.tag == "items"]
    if len(roots) != 1 or roots[0].children:
        raise ValueError("Expected one plain items JSON block.")
    value = json.loads(roots[0].text)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError("Generated items must be a list of objects.")
    return value


def _valid_fallback_hints(raw: object) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    cleaned: dict[str, str] = {}
    for level in ("1", "2"):
        text = raw.get(level)
        if not isinstance(text, str) or not text.strip():
            return None
        cleaned[level] = text
    return cleaned


def _parse_check_scope(raw: str) -> dict[str, Any]:
    roots = [node for node in parse_blocks(raw) if node.tag == "check_scope"]
    if len(roots) != 1 or roots[0].children:
        raise ValueError("Expected one plain check_scope JSON block.")
    text = roots[0].text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Check scope must be an object.")
    return value


def _parse_check_scope_local(raw: str, *, has_variant: bool) -> dict[str, Any]:
    roots = [node for node in parse_blocks(raw) if node.tag == "scope"]
    if len(roots) != 1:
        raise ValueError("Expected one <scope> block.")
    node = roots[0]

    def field(tag: str) -> str:
        values = node.many(tag)
        if len(values) != 1:
            raise ValueError(f"Expected one <{tag}> in <scope>.")
        return values[0].text.strip()

    def flag(tag: str) -> bool:
        token = field(tag).casefold()
        if token not in {"true", "false"}:
            raise ValueError(f"Expected boolean in <{tag}>.")
        return token == "true"

    req_target = flag("requires_target")
    uses_later = flag("uses_later")
    same_pattern = flag("same_pattern") if has_variant else True
    result: dict[str, Any] = {
        "requires_target": req_target and same_pattern,
        "uses_later": uses_later,
    }
    compare_notes = [
        note for tag in ("target_compare", "later_compare", *(["variant_compare"] if has_variant else []))
        if (note := field(tag))
    ]
    if compare_notes:
        result["reason"] = " | ".join(compare_notes)[:320]
    return result


@dataclass(frozen=True, slots=True)
class _Inputs:
    row: dict[str, Any]
    points: dict[str, dict[str, Any]]
    chunks: dict[str, tuple[RetrievedChunk, ...]]
    bank: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class LessonPlanner:
    repository: SQLiteRepository
    gateway: Any

    async def prepare(self, space_id: str, plan_item_id: str) -> dict[str, Any]:
        inputs = await asyncio.to_thread(self._load_inputs, space_id, plan_item_id)
        learning_history = await asyncio.to_thread(self._learning_history, space_id, tuple(inputs.points))
        preserved_verified: dict[str, dict[str, Any]] = {}
        failure: Exception | None = None
        for _ in range(2):
            effective_inputs = (
                _Inputs(
                    row=inputs.row,
                    points=inputs.points,
                    chunks=inputs.chunks,
                    bank={**inputs.bank, **preserved_verified},
                )
                if preserved_verified
                else inputs
            )
            try:
                variables = {
                    "course_context": _json_block("course", {
                        "title": effective_inputs.row["title"],
                        "minutes": effective_inputs.row["est_minutes"],
                        "knowledge_points": list(effective_inputs.points.values()),
                        "learning_history": learning_history,
                    }),
                    "page_content": _json_block("sources", {
                        kp_id: [
                            {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content}
                            for chunk in effective_inputs.chunks[kp_id]
                        ]
                        for kp_id in effective_inputs.points
                    }),
                    "existing_items": _json_block("verified_items", list(effective_inputs.bank.values())),
                    "lesson_feedback": _json_block("validation", str(failure)) if failure else "",
                }
                max_tokens = min(16384, max(8192, 2600 * len(effective_inputs.points)))
                candidate = await self.gateway.complete_tagged(
                    "analysis", "analysis/lesson_plan", variables,
                    parse=_parse_plan,
                    cache=False,
                    max_tokens=max_tokens,
                    local_variant=LocalTaggedVariant(
                        "analysis/lesson_plan",
                        variables,
                        lesson_plan_grammar(
                            effective_inputs.points.keys(),
                            effective_inputs.bank.keys(),
                            [bid for bid, item in effective_inputs.bank.items() if item.get("solution")],
                        ),
                        _parse_plan,
                        max_tokens=max_tokens,
                    ),
                )
                plan, new_items = await self._validate_and_hydrate(
                    candidate, effective_inputs, preserved_verified=preserved_verified,
                )
                reused_generated: list[dict[str, Any]] = []
                new_bank_ids = {item["bank_id"] for item in new_items}
                for item in plan["items"].values():
                    bid = item.get("bank_id")
                    if isinstance(bid, str) and bid in preserved_verified and bid not in new_bank_ids:
                        reused_generated.append({**preserved_verified[bid], "purpose": item.get("purpose", "check")})
                        new_bank_ids.add(bid)
                all_generated = [*new_items, *reused_generated]
                generated_entries = [self._generated_entry(item) for item in all_generated]
                for item in new_items:
                    item.pop("_variant_bank_id", None)
                saved = await asyncio.to_thread(
                    self.repository.save_lesson_plan,
                    space_id,
                    plan_item_id,
                    plan=plan,
                    verify_stats={
                        "bank_items": len(plan["items"]) - len(all_generated),
                        "generated_items": len(all_generated),
                        "verified_examples": sum(len(segment["examples"]) for segment in plan["segments"]),
                    },
                    generated_items=generated_entries,
                )
                if saved is None:
                    raise LessonPlanError("The lesson plan item no longer exists.")
                return saved
            except (KeyError, TypeError, ValueError, LLMOutputError) as error:
                failure = error
        raise LessonPlanError(f"Lesson preparation failed after one supplement attempt: {failure}")

    def _learning_history(self, space_id: str, point_ids: tuple[str, ...]) -> dict[str, Any]:
        with self.repository.connection() as conn:
            recaps = conn.execute(
                """SELECT recap_json FROM lessons WHERE space_id = ? AND status = 'done' AND recap_json IS NOT NULL
                   ORDER BY ended_at DESC, id DESC LIMIT 3""",
                (space_id,),
            ).fetchall()
            placeholders = ",".join("?" for _ in point_ids)
            gaps = conn.execute(
                f"""SELECT kp_id, text, count FROM misconceptions WHERE space_id = ?
                    AND kp_id IN ({placeholders}) AND resolved_at IS NULL
                    ORDER BY count DESC, last_seen_at DESC LIMIT 12""",
                (space_id, *point_ids),
            ).fetchall()
            approaches = conn.execute("SELECT kind, n, success FROM approach_stats ORDER BY kind").fetchall()
        active_memories = recall_course_memories(
            self.repository,
            space_id=space_id,
            kp_id=point_ids[0] if point_ids else None,
            limit=4,
        )
        history = {
            "recent_recaps": [json.loads(row["recap_json"]).get("summary", "")[:360] for row in recaps],
            "unresolved_misconceptions": [dict(row) for row in gaps],
            "approach_success": [{"kind": row["kind"], "checks": row["n"], "correct": row["success"]} for row in approaches],
        }
        if active_memories:
            history["audited_memories"] = [
                {"kind": item["kind"], "kp_id": item["kp_id"], "statement": item["statement"]}
                for item in active_memories
            ]
        return history

    async def more_items(self, space_id: str, kp_id: str, n: int) -> list[dict[str, Any]]:
        if n < 1:
            return []
        point, chunks, bank = await asyncio.to_thread(self._load_kp_inputs, space_id, kp_id)
        failure: Exception | None = None
        for attempt in range(2):
            candidates = await self.gateway.complete_tagged(
                "analysis",
                "analysis/more_items",
                {
                    "course_context": _json_block("knowledge_point", point),
                    "page_content": _json_block("sources", [
                        {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content}
                        for chunk in chunks
                    ]),
                    "existing_items": _json_block("verified_items", bank),
                    "generation_count": str(n),
                },
                parse=_parse_items,
                cache=False,
                max_tokens=4096,
            )
            try:
                generated = await self._verify_more_items(kp_id, candidates, bank, n)
                await asyncio.to_thread(self._persist_more_items, space_id, generated)
                return generated
            except (KeyError, TypeError, ValueError) as error:
                failure = error
        raise LessonPlanError(f"Additional item generation failed after one supplement attempt: {failure}")

    def _load_kp_inputs(
        self, space_id: str, kp_id: str,
    ) -> tuple[dict[str, Any], tuple[RetrievedChunk, ...], list[dict[str, Any]]]:
        with self.repository.connection() as conn:
            point = conn.execute(
                """SELECT id, name, summary, pitfalls_json, question_types_json
                   FROM knowledge_points WHERE space_id = ? AND id = ? AND status = 'active'""",
                (space_id, kp_id),
            ).fetchone()
        if point is None:
            raise LessonPlanError("Knowledge point is unavailable.")
        chunks = retrieve_for_kp(self.repository, space_id=space_id, kp_id=kp_id, k=6)
        if not chunks or not any(chunk.source_ref for chunk in chunks):
            raise LessonPlanError("Knowledge point has no source excerpt.")
        return (
            {
                "id": point["id"],
                "name": point["name"],
                "summary": point["summary"],
                "pitfalls": json.loads(point["pitfalls_json"] or "[]"),
                "question_types": json.loads(point["question_types_json"] or "[]"),
            },
            chunks,
            self._load_bank_for_kp(space_id, kp_id, 100),
        )

    def _load_inputs(self, space_id: str, plan_item_id: str) -> _Inputs:
        row = self.repository.get_plan_item(space_id, plan_item_id)
        if row is None or row["kind"] not in {"lesson", "review"}:
            raise LessonPlanError("Lesson plan item not found.")
        kp_ids = row.get("kp_ids") or []
        if not kp_ids:
            raise LessonPlanError("Lesson plan item has no knowledge points.")
        points: dict[str, dict[str, Any]] = {}
        chunks: dict[str, tuple[RetrievedChunk, ...]] = {}
        with self.repository.connection() as conn:
            for kp_id in kp_ids:
                point = conn.execute(
                    """SELECT id, name, summary, pitfalls_json, question_types_json
                       FROM knowledge_points
                       WHERE space_id = ? AND id = ? AND status = 'active'""",
                    (space_id, kp_id),
                ).fetchone()
                if point is None:
                    raise LessonPlanError(f"Knowledge point is unavailable: {kp_id}")
                points[kp_id] = {
                    "id": point["id"],
                    "name": point["name"],
                    "summary": point["summary"],
                    "pitfalls": json.loads(point["pitfalls_json"] or "[]"),
                    "question_types": json.loads(point["question_types_json"] or "[]"),
                }
            placeholders = ",".join("?" for _ in kp_ids)
            rows = conn.execute(
                f"""SELECT id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                           variant_of, item_json
                    FROM item_bank
                    WHERE space_id = ? AND kp_id IN ({placeholders})
                      AND verify_status = 'verified' AND reserved = 0
                    ORDER BY created_at, id""",
                (space_id, *kp_ids),
            ).fetchall()
        for kp_id in kp_ids:
            chunks[kp_id] = retrieve_for_kp(
                self.repository, space_id=space_id, kp_id=kp_id, k=6,
            )
            if not chunks[kp_id] or not any(chunk.source_ref for chunk in chunks[kp_id]):
                raise LessonPlanError(f"Knowledge point has no source excerpt: {kp_id}")
        bank = {entry["bank_id"]: entry for row in rows if (entry := self._bank_item(row))}
        return _Inputs(row=row, points=points, chunks=chunks, bank=bank)

    def _load_bank_for_kp(self, space_id: str, kp_id: str, n: int) -> list[dict[str, Any]]:
        with self.repository.connection() as conn:
            rows = conn.execute(
                """SELECT id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                          variant_of, item_json
                   FROM item_bank
                   WHERE space_id = ? AND kp_id = ? AND verify_status = 'verified' AND reserved = 0
                   ORDER BY created_at, id LIMIT ?""",
                (space_id, kp_id, n),
            ).fetchall()
        return [entry for row in rows if (entry := self._bank_item(row))]

    async def _verify_more_items(
        self, kp_id: str, candidates: list[dict[str, Any]],
        existing: list[dict[str, Any]], count: int,
    ) -> list[dict[str, Any]]:
        verifier = ItemVerifier(self.gateway)
        existing_ids = {item["bank_id"] for item in existing}
        accepted: list[dict[str, Any]] = []
        for candidate in candidates:
            item = dict(candidate)
            if (
                item.get("kp_id") != kp_id
                or not item.get("type")
                or not item.get("stem")
                or not _has_answer(item.get("answer"))
                or not item.get("solution")
                or item.get("variant_of") not in {None, *existing_ids}
            ):
                continue
            if not self._canonicalize_objective(item):
                continue
            hints = _valid_fallback_hints(item.get("fallback_hints"))
            if hints is None:
                continue
            result = await verifier.verify(self._verification_item(item))
            if result.get("status") != "verified":
                continue
            item["bank_id"] = str(uuid4())
            item["origin"] = {"kind": "generated"}
            item["purpose"] = "check"
            item["verify"] = result
            item["forbidden"] = build_forbidden(item)
            if any(answer_leaks(hints[level], item["forbidden"]) for level in ("1", "2")):
                continue
            accepted.append(item)
            if len(accepted) == count:
                return accepted
        raise LessonPlanError(f"Only {len(accepted)} of {count} additional items passed verification.")

    @staticmethod
    def _bank_item(row) -> dict[str, Any] | None:
        item = json.loads(row["item_json"])
        if not isinstance(item, dict):
            return None
        item["type"] = row["type"]
        item["difficulty"] = row["difficulty"]
        options = item.get("options")
        if isinstance(options, dict):
            item["options"] = [{"key": key, "text": value} for key, value in options.items()]
        if not LessonPlanner._canonicalize_objective(item):
            return None
        return {
            **item,
            "bank_id": row["id"],
            "kp_id": row["kp_id"],
            "origin": {"kind": row["origin"], "exam_item_id": row["exam_item_id"]},
            "purpose": row["purpose"],
            "type": row["type"],
            "variant_of": row["variant_of"],
            "verify": {"status": "verified"},
        }

    @staticmethod
    def _preserve_verified_item(
        preserved_verified: dict[str, dict[str, Any]] | None, item: dict[str, Any],
    ) -> None:
        if preserved_verified is None:
            return
        bank_id = item.get("bank_id")
        if not isinstance(bank_id, str) or not bank_id:
            return
        snapshot = {
            key: value
            for key, value in item.items()
            if key not in {"_local_id", "_variant_bank_id", "forbidden"}
        }
        if "_variant_bank_id" in item:
            snapshot["variant_of"] = item["_variant_bank_id"]
        elif isinstance(snapshot.get("variant_of"), str) and snapshot["variant_of"] not in preserved_verified:
            snapshot["variant_of"] = None
        preserved_verified[bank_id] = snapshot

    async def _validate_and_hydrate(
        self,
        candidate: dict[str, Any],
        inputs: _Inputs,
        *,
        preserved_verified: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        plan = json.loads(json.dumps(candidate))
        if not isinstance(plan.get("segments"), list) or not isinstance(plan.get("items"), dict):
            raise LessonPlanError("The generated lesson plan is missing segments or items.")
        if not isinstance(plan.get("title"), str) or not plan["title"].strip() or type(plan.get("est_minutes")) is not int:
            raise LessonPlanError("The generated lesson plan has invalid metadata.")
        requested = set(inputs.points)
        objectives = plan.get("objectives", [])
        if not isinstance(objectives, list) or any(
            not isinstance(objective, dict) or not isinstance(objective.get("kp_id"), str)
            for objective in objectives
        ):
            raise LessonPlanError("The lesson objectives must be objects with string kp_id fields.")
        if {objective["kp_id"] for objective in objectives} != requested:
            raise LessonPlanError("The lesson objectives do not cover exactly the requested knowledge points.")
        if any(
            not isinstance(segment, dict)
            or not isinstance(segment.get("id"), str)
            or not segment["id"].strip()
            or not isinstance(segment.get("kp_id"), str)
            for segment in plan["segments"]
        ):
            raise LessonPlanError("Every lesson segment must be an object with string id and kp_id fields.")
        if {segment["kp_id"] for segment in plan["segments"]} != requested:
            raise LessonPlanError("Lesson segments do not cover exactly the requested knowledge points.")
        practice = plan.get("practice", [])
        if not isinstance(practice, list) or any(not isinstance(ref, str) for ref in practice):
            raise LessonPlanError("The practice field must be a list of lesson item ID strings.")
        for segment in plan["segments"]:
            checks = segment.get("checks")
            if not isinstance(checks, list) or any(not isinstance(ref, str) for ref in checks):
                raise LessonPlanError("The checks field must be a list of lesson item ID strings.")
            backfills = segment.get("backfills", [])
            if not isinstance(backfills, list) or any(
                not isinstance(entry, dict)
                or not isinstance(entry.get("kp_id"), str)
                or not isinstance(entry.get("check"), str)
                for entry in backfills
            ):
                raise LessonPlanError("Each backfills entry must have string kp_id and check fields.")
            self._validate_approaches(segment)

        verifier = ItemVerifier(self.gateway)
        new_items: list[dict[str, Any]] = []
        hydrated: dict[str, dict[str, Any]] = {}
        rejected_ids: set[str] = set()
        rejected_reasons: dict[str, str] = {}
        for local_id, definition in plan["items"].items():
            if not isinstance(local_id, str) or not isinstance(definition, dict):
                raise LessonPlanError("Every lesson item must have an identifier and object definition.")
            variant = definition.get("variant_of")
            if variant is not None and not isinstance(variant, str):
                raise LessonPlanError(f"Item {local_id} variant_of must be a lesson item ID string or null.")
            bank_id = definition.get("bank_id")
            if bank_id is not None and not isinstance(bank_id, str):
                raise LessonPlanError(f"Item {local_id} bank_id must be a string or null.")
            if bank_id:
                source = inputs.bank.get(bank_id)
                if source is None:
                    raise LessonPlanError(f"Lesson references an unavailable item: {bank_id}")
                item = {
                    **source,
                    **{
                        key: definition[key]
                        for key in ("keypoints", "stem_spoken", "fallback_hints", "distractors")
                        if key in definition
                    },
                }
                item["forbidden"] = build_forbidden(item)
                hints = _valid_fallback_hints(item.get("fallback_hints"))
                if hints is None:
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "needs two fallback hints"
                    continue
                if any(answer_leaks(hints[level], item["forbidden"]) for level in ("1", "2")):
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "answer leaks through fallback hints"
                    continue
            else:
                item = dict(definition)
                kp_id = item.get("kp_id")
                if not isinstance(kp_id, str) or kp_id not in requested:
                    raise LessonPlanError(f"Generated item {local_id} has an invalid knowledge point.")
                if not item.get("type") or not item.get("stem") or not _has_answer(item.get("answer")) or not item.get("solution"):
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "incomplete"
                    continue
                if not self._canonicalize_objective(item):
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "cannot be graded deterministically"
                    continue
                item["forbidden"] = build_forbidden(item)
                hints = _valid_fallback_hints(item.get("fallback_hints"))
                if hints is None:
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "needs two fallback hints"
                    continue
                if any(answer_leaks(hints[level], item["forbidden"]) for level in ("1", "2")):
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "answer leaks through fallback hints"
                    continue
                try:
                    result = await verifier.verify(self._verification_item(item))
                except LLMOutputError:
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "checker output invalid"
                    continue
                if result.get("status") != "verified":
                    rejected_ids.add(local_id)
                    rejected_reasons[local_id] = "unverified"
                    continue
                item["bank_id"] = str(uuid4())
                item["origin"] = {"kind": "generated"}
                item["_local_id"] = local_id
                item["verify"] = result
                new_items.append(item)
            hydrated[local_id] = item
        if rejected_ids:
            while True:
                dependent_ids = {local_id for local_id, item in hydrated.items() if item.get("variant_of") in rejected_ids}
                if dependent_ids <= rejected_ids:
                    break
                rejected_ids.update(dependent_ids)
            for local_id in rejected_ids:
                discarded = hydrated.pop(local_id, None)
                if discarded in new_items:
                    new_items.remove(discarded)
            for segment in plan["segments"]:
                if isinstance(segment.get("checks"), list):
                    segment["checks"] = [ref for ref in segment["checks"] if ref not in rejected_ids]
                if isinstance(segment.get("backfills"), list):
                    segment["backfills"] = [entry for entry in segment["backfills"] if not isinstance(entry, dict) or entry.get("check") not in rejected_ids]
            if isinstance(plan.get("practice"), list):
                plan["practice"] = [ref for ref in plan["practice"] if ref not in rejected_ids]
        local_by_bank = {item["bank_id"]: local_id for local_id, item in hydrated.items()}
        for item in hydrated.values():
            if "_local_id" not in item:
                item["variant_of"] = local_by_bank.get(item.get("variant_of"))
        for item in new_items:
            variant = item.get("variant_of")
            if not variant:
                item["variant_of"] = None
                self._preserve_verified_item(preserved_verified, item)
                continue
            local_id = variant if variant in hydrated else local_by_bank.get(variant)
            base = hydrated.get(local_id)
            if base is None or base is item or base["kp_id"] != item["kp_id"]:
                raise LessonPlanError("A generated variant must reference another lesson item for the same knowledge point.")
            item["variant_of"] = local_id
            item["_variant_bank_id"] = base["bank_id"]
            self._preserve_verified_item(preserved_verified, item)
        plan["items"] = hydrated

        try:
            await self._supplement_missing_checks(
                plan, hydrated, new_items, inputs, verifier, preserved_verified=preserved_verified,
            )
        except LessonPlanError as error:
            if rejected_ids:
                raise LessonPlanError(f"{error} {_format_rejected(rejected_ids, rejected_reasons)}") from error
            raise

        check_refs: set[str] = set()
        for segment in plan["segments"]:
            try:
                self._validate_segment(segment, hydrated, inputs)
            except LessonPlanError as error:
                if rejected_ids:
                    raise LessonPlanError(f"{error} {_format_rejected(rejected_ids, rejected_reasons)}") from error
                raise
            check_refs.update(segment["checks"])
            verified_examples = []
            example_failure: str | None = None
            for example in segment["examples"]:
                if not isinstance(example, dict):
                    raise LessonPlanError("Every example must be a structured, solved item.")
                bank_id = example.get("bank_id")
                if bank_id is not None and not isinstance(bank_id, str):
                    raise LessonPlanError("Example bank_id must be a string or null.")
                if bank_id:
                    source = inputs.bank.get(bank_id)
                    if source is None:
                        raise LessonPlanError(f"Example references an unavailable item: {bank_id}")
                    example = source
                else:
                    if not example.get("type") or not example.get("stem") or not _has_answer(example.get("answer")) or not example.get("solution"):
                        example_failure = "A generated worked example is incomplete."
                        continue
                    if not self._canonicalize_objective(example):
                        example_failure = (
                            f'A generated worked example has invalid {example.get("type")!r} answer format.'
                        )
                        continue
                    result = await verifier.verify(self._verification_item(example))
                    if result.get("status") != "verified":
                        reason = str(result.get("reason") or "No verified solution.")[:160]
                        stem = str(example["stem"])[:160]
                        example_failure = (
                            f'A generated worked example failed independent verification ({reason}). '
                            f'Rejected stem: {stem!r}.'
                        )
                        continue
                    example = {**example, "verify": result, "origin": {"kind": "generated"}}
                if not example.get("solution"):
                    example_failure = "Every worked example needs a verified solution."
                    continue
                verified_examples.append(example)
            if len(verified_examples) < 2:
                raise LessonPlanError(example_failure or "Each segment needs at least two worked examples.")
            segment["examples"] = verified_examples
            segment["sources"] = [
                {"material_id": chunk.material_id, "page_start": chunk.page_no, "page_end": chunk.page_no}
                for chunk in inputs.chunks[segment["kp_id"]]
                if chunk.source_ref
            ]
        practice = plan.get("practice", [])
        if any(ref not in hydrated for ref in practice):
            raise LessonPlanError("Practice references an unavailable item.")
        if check_refs.intersection(practice):
            raise LessonPlanError("Checks and practice must not reuse the same item.")
        backfill_refs = {
            backfill["check"]
            for segment in plan["segments"]
            for backfill in segment.get("backfills", [])
        }
        if not backfill_refs.issubset(hydrated):
            raise LessonPlanError("Backfills reference an unavailable item.")
        for item in new_items:
            local_id = item.pop("_local_id")
            item["purpose"] = (
                "practice" if local_id in practice
                else "backfill" if local_id in backfill_refs
                else "check"
            )
        plan.setdefault("wrap", {"summary_points": [], "cards": []})
        return plan, new_items

    async def _supplement_missing_checks(
        self,
        plan: dict[str, Any],
        items: dict[str, dict[str, Any]],
        new_items: list[dict[str, Any]],
        inputs: _Inputs,
        verifier: ItemVerifier,
        *,
        preserved_verified: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        slots: list[dict[str, Any]] = []
        segments: dict[str, dict[str, Any]] = {}
        rejected_items: set[str] = set()
        scopes: dict[str, list[dict[str, Any]]] = {}
        for segment in plan["segments"]:
            checks = segment.get("checks")
            unavailable = list(dict.fromkeys(ref for ref in checks if ref not in items))
            if unavailable or len(checks) != len(set(checks)):
                raise LessonPlanError(
                    f'Segment {segment["id"]} must reference distinct, available check items. '
                    f'Received {checks!r}; unavailable IDs: {unavailable!r}.'
                )
            segments[segment["id"]] = segment
            scopes[segment["id"]] = []
            for index, keypoint in enumerate(segment["keypoints"]):
                slot = {
                    "slot": f'{segment["id"]}:{index}',
                    "segment_id": segment["id"],
                    "kp_id": segment["kp_id"],
                    "target_index": index,
                    "target": keypoint,
                    "taught": segment["keypoints"][:index + 1],
                    "later": segment["keypoints"][index + 1:],
                }
                scopes[segment["id"]].append(slot)
                covered = False
                rejected: set[str] = set()
                for local_id in checks:
                    item = items[local_id]
                    if not self._covers_keypoint(item, index):
                        continue
                    if await self._scope_accepts(slot, item):
                        covered = True
                    else:
                        rejected.add(local_id)
                if rejected:
                    rejected_items.update(rejected)
                    checks[:] = [local_id for local_id in checks if local_id not in rejected]
                if covered:
                    continue
                reusable = None
                for local_id, item in items.items():
                    if (
                        local_id not in checks
                        and local_id not in rejected_items
                        and item.get("kp_id") == segment["kp_id"]
                        and self._covers_keypoint(item, index)
                        and await self._scope_accepts(slot, item)
                    ):
                        reusable = local_id
                        break
                if reusable is not None:
                    checks.append(reusable)
                    continue
                slots.append(slot)
        if rejected_items:
            while True:
                dependents = {
                    local_id for local_id, item in items.items()
                    if item.get("variant_of") in rejected_items
                }
                if dependents <= rejected_items:
                    break
                rejected_items.update(dependents)
            for segment in plan["segments"]:
                segment["checks"] = [ref for ref in segment["checks"] if ref not in rejected_items]
            plan["practice"] = [ref for ref in plan.get("practice", []) if ref not in rejected_items]
            for segment in plan["segments"]:
                segment["backfills"] = [
                    entry for entry in segment.get("backfills", [])
                    if not isinstance(entry, dict) or entry.get("check") not in rejected_items
                ]
            for local_id in rejected_items:
                rejected = items.pop(local_id, None)
                if rejected in new_items:
                    new_items.remove(rejected)
        pending_slots = {slot["slot"] for slot in slots}
        for identifier, segment in segments.items():
            selectable = [items[ref] for ref in segment["checks"]]
            for scope in scopes[identifier]:
                if scope["slot"] not in pending_slots and not self._has_progressive_check(selectable, scope["target_index"]):
                    slots.append(scope)
            if not any(item.get("type") in _OBJECTIVE_TYPES for item in selectable) and not any(
                slot["segment_id"] == identifier for slot in slots
            ):
                slots.append(scopes[identifier][0])
        if slots:
            await self._fill_check_slots(
                items, new_items, inputs, verifier, slots, segments, preserved_verified=preserved_verified,
            )

        variant_slots = []
        for identifier, segment in segments.items():
            checks = segment["checks"]
            missing = 2 - sum(items[ref].get("variant_of") in items for ref in checks)
            if missing <= 0:
                continue
            bases = [
                (ref, scope) for ref in checks for scope in scopes[identifier]
                if items[ref].get("type") in _OBJECTIVE_TYPES
                and self._covers_keypoint(items[ref], scope["target_index"])
            ]
            if not bases:
                continue
            base, scope = min(bases, key=lambda entry: items[entry[0]].get("variant_of") is not None)
            variant_slots.extend({
                **scope, "slot": f"{identifier}:variant:{ordinal + 1}", "variant_of": base,
                "variant_stem": items[base]["stem"],
            } for ordinal in range(missing))
        if variant_slots:
            await self._fill_check_slots(
                items, new_items, inputs, verifier, variant_slots, segments, preserved_verified=preserved_verified,
            )

    async def _fill_check_slots(
        self,
        items: dict[str, dict[str, Any]],
        new_items: list[dict[str, Any]],
        inputs: _Inputs,
        verifier: ItemVerifier,
        slots: list[dict[str, Any]],
        segments: dict[str, dict[str, Any]],
        *,
        preserved_verified: dict[str, dict[str, Any]] | None = None,
        max_slot_attempts: int = 3,
    ) -> None:
        pending_slots = list(slots)
        slot_feedback: list[dict[str, Any]] = []
        last_error: str | None = None

        for _ in range(max_slot_attempts):
            variables = {
                "check_slots": _json_block("check_slots", pending_slots),
                "page_content": _json_block("sources", {
                    kp_id: [
                        {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content}
                        for chunk in inputs.chunks[kp_id]
                    ]
                    for kp_id in {slot["kp_id"] for slot in pending_slots}
                }),
                "existing_items": _json_block("lesson_items", [
                    {
                        "local_id": local_id,
                        "kp_id": item.get("kp_id"),
                        "type": item.get("type"),
                        "stem": item.get("stem"),
                        "keypoints": item.get("keypoints"),
                    }
                    for local_id, item in items.items()
                ]),
                "lesson_feedback": _json_block("slot_feedback", slot_feedback) if slot_feedback else "",
            }
            candidates = await self.gateway.complete_tagged(
                "analysis",
                "analysis/lesson_checks",
                variables,
                parse=_parse_items,
                cache=False,
                max_tokens=4096,
                local_variant=LocalTaggedVariant(
                    "analysis/lesson_checks",
                    variables,
                    lesson_checks_grammar(pending_slots),
                    _parse_items,
                    max_tokens=4096,
                ),
            )
            by_slot = {
                candidate.get("slot"): candidate
                for candidate in candidates
                if isinstance(candidate.get("slot"), str)
            }
            next_pending: list[dict[str, Any]] = []
            next_feedback: list[dict[str, Any]] = []

            def record_failure(slot_obj: dict[str, Any], issue: str, detail: str, rejected_stem: str = "") -> None:
                nonlocal last_error
                last_error = detail
                next_pending.append(slot_obj)
                next_feedback.append({
                    "slot": slot_obj["slot"],
                    "issue": issue,
                    "detail": detail[:280],
                    "target": str(slot_obj["target"])[:160],
                    "rejected_stem": rejected_stem[:160],
                })

            for slot in pending_slots:
                candidate = by_slot.get(slot["slot"])
                if candidate is None:
                    record_failure(slot, "missing", f'Missing generated check for {slot["slot"]}.')
                    continue
                item = dict(candidate)
                base_id = slot.get("variant_of")
                if item.get("variant_of") != base_id:
                    record_failure(
                        slot, "variant_ref",
                        f'Generated check for {slot["slot"]} has the wrong variant reference.',
                        str(item.get("stem") or ""),
                    )
                    continue
                index = slot["target_index"]
                if item.get("kp_id") != slot["kp_id"] or not self._covers_keypoint(item, index):
                    record_failure(
                        slot, "taught_scope",
                        f'Generated check for {slot["slot"]} exceeds taught content.',
                        str(item.get("stem") or ""),
                    )
                    continue
                stem = item.get("stem")
                if not item.get("type") or not isinstance(stem, str) or not stem.strip() or not _has_answer(item.get("answer")) or not item.get("solution"):
                    record_failure(
                        slot, "incomplete",
                        f'Generated check for {slot["slot"]} is incomplete.',
                        str(stem or ""),
                    )
                    continue
                if not self._canonicalize_objective(item) or item.get("type") not in _OBJECTIVE_TYPES:
                    record_failure(
                        slot, "ungradeable",
                        f'Generated check for {slot["slot"]} cannot be graded deterministically.',
                        stem,
                    )
                    continue
                if base_id:
                    normalized_stem = " ".join(stem.split()).casefold()
                    if any(normalized_stem == " ".join(str(existing.get("stem")).split()).casefold() for existing in items.values()):
                        record_failure(
                            slot, "duplicate_stem",
                            f'Generated variant for {slot["slot"]} repeats an existing question.',
                            stem,
                        )
                        continue
                    item["_variant_bank_id"] = items[base_id]["bank_id"]
                hints = _valid_fallback_hints(item.get("fallback_hints"))
                if hints is None:
                    record_failure(
                        slot, "missing_hints",
                        f'Generated check for {slot["slot"]} needs two fallback hints.',
                        stem,
                    )
                    continue
                scope_ok, scope_detail = await self._check_scope(slot, item)
                if not scope_ok:
                    target = str(slot["target"])[:160]
                    short_stem = str(item["stem"])[:160]
                    msg = (
                        f'Generated check for {slot["slot"]} failed the dependency check. '
                        f'Target: {target!r}. Rejected stem: {short_stem!r}.'
                    )
                    if scope_detail:
                        msg = f"{msg} {scope_detail}"
                    record_failure(slot, "scope_rejected", msg, short_stem)
                    continue
                result = await verifier.verify(self._verification_item(item))
                if result.get("status") != "verified":
                    reason = str(result.get("reason") or "No verified solution.")[:160]
                    record_failure(
                        slot, "verification_failed",
                        (
                            f'Generated check for {slot["slot"]} failed independent verification ({reason}). '
                            'Quote or state all required source facts, rules, or numbers directly inside the '
                            'stem so it is 100% solvable from the stem alone without external text or options, '
                            'and for choice questions ensure exactly one option clearly matches the solved answer.'
                        ),
                        stem,
                    )
                    continue
                item["bank_id"] = str(uuid4())
                item["origin"] = {"kind": "generated"}
                item["verify"] = result
                item["forbidden"] = build_forbidden(item)
                if any(answer_leaks(hints[level], item["forbidden"]) for level in ("1", "2")):
                    record_failure(
                        slot, "hint_leak",
                        f'An answer leaks through fallback hints for {slot["slot"]}.',
                        stem,
                    )
                    continue
                local_id = f'check-{slot["segment_id"]}-{index}'
                suffix = 2
                while local_id in items:
                    local_id = f'check-{slot["segment_id"]}-{index}-{suffix}'
                    suffix += 1
                item["_local_id"] = local_id
                item.pop("slot", None)
                items[local_id] = item
                new_items.append(item)
                segments[slot["segment_id"]]["checks"].append(local_id)
                self._preserve_verified_item(preserved_verified, item)

            if not next_pending:
                return
            pending_slots = next_pending
            slot_feedback = next_feedback

        raise LessonPlanError(last_error or f'Failed to generate verified checks for {[s["slot"] for s in pending_slots]}.')

    async def _check_scope(self, slot: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str]:
        has_variant = bool(slot.get("variant_stem"))
        variables = {
            "check_slot": _json_block("check_slot", slot),
            "item_context": _json_block("question", {
                key: item.get(key)
                for key in ("type", "stem", "options", "rubric")
                if item.get(key) is not None
            }),
        }
        scope = await self.gateway.complete_tagged(
            "checker",
            "analysis/lesson_check_scope",
            variables,
            parse=_parse_check_scope,
            cache=False,
            max_tokens=512,
            local_variant=LocalTaggedVariant(
                prompt_name="analysis/lesson_check_scope_local",
                variables=variables,
                grammar=lesson_check_scope_grammar(has_variant=has_variant),
                parse=lambda raw: _parse_check_scope_local(raw, has_variant=has_variant),
                protocol=LLAMA_CPP_NON_REASONING,
                max_tokens=640,
            ),
        )
        req = scope.get("requires_target") is True
        later = scope.get("uses_later") is False
        if req and later:
            return True, ""
        extra = str(scope.get("reason") or "").strip()
        if not later:
            guidance = "Uses an untaught concept from `later`; rewrite using only `taught` points."
        elif has_variant:
            guidance = (
                "Variant must apply the same reasoning pattern as `variant_stem` to a genuinely fresh case/input "
                "without repeating the original scenario or stating the conclusion in the stem."
            )
        else:
            guidance = "Question must genuinely require `target` to solve rather than restating the answer or using general knowledge alone."
        return False, f"{guidance} ({extra})" if extra else guidance

    async def _scope_accepts(self, slot: dict[str, Any], item: dict[str, Any]) -> bool:
        accepted, _ = await self._check_scope(slot, item)
        return accepted

    @classmethod
    def _has_progressive_check(cls, items: list[dict[str, Any]], index: int) -> bool:
        return any(cls._covers_keypoint(item, index) for item in items)

    @staticmethod
    def _covers_keypoint(item: dict[str, Any], index: int) -> bool:
        dependencies = item.get("keypoints")
        return (
            isinstance(dependencies, list)
            and bool(dependencies)
            and all(isinstance(value, int) and not isinstance(value, bool) for value in dependencies)
            and index in dependencies
            and min(dependencies) >= 0
            and max(dependencies) <= index
        )

    @staticmethod
    def _validate_approaches(segment: dict[str, Any]) -> None:
        keypoints = segment.get("keypoints")
        if not isinstance(keypoints, list) or not 2 <= len(keypoints) <= 3 or not all(
            isinstance(point, str) and point.strip() for point in keypoints
        ):
            raise LessonPlanError("Each segment needs two or three non-empty keypoints.")
        approaches = segment.get("approaches")
        if not isinstance(approaches, list):
            raise LessonPlanError("Each segment needs teaching approaches.")
        for index in range(len(keypoints)):
            kinds = {
                approach["kind"]
                for approach in approaches
                if isinstance(approach, dict)
                and isinstance(approach.get("kind"), str)
                and approach.get("keypoint") in ("all", index)
                and isinstance(approach.get("outline"), str) and approach["outline"].strip()
            }
            if len(kinds.intersection(_APPROACH_KINDS)) < 4:
                raise LessonPlanError("Each keypoint needs at least four distinct teaching approaches.")

    @staticmethod
    def _validate_segment(
        segment: dict[str, Any], items: dict[str, dict[str, Any]], inputs: _Inputs,
    ) -> None:
        keypoints = segment["keypoints"]
        checks = segment.get("checks")
        required = len(keypoints) + 1
        if len(checks) < required:
            raise LessonPlanError(
                f'Segment {segment["id"]} has {len(checks)} surviving checks. '
                f'It needs at least {required} distinct verified checks.'
            )
        selected = [items[ref] for ref in checks]
        for index in range(len(keypoints)):
            if not LessonPlanner._has_progressive_check(selected, index):
                raise LessonPlanError("Every keypoint needs a check that depends on content taught so far.")
        if sum(item.get("variant_of") in items for item in selected) < 2:
            raise LessonPlanError("Each segment needs at least two isomorphic variants.")
        if not any(item.get("type") in _OBJECTIVE_TYPES for item in selected):
            raise LessonPlanError("Each segment needs at least one objective check.")
        question_types = inputs.points[segment["kp_id"]]["question_types"]
        if any(kind in {"short", "explain", "steps", "essay"} for kind in question_types):
            if not any(item.get("type") in {"explain", "steps"} and item.get("rubric") for item in selected):
                raise LessonPlanError("This knowledge point needs at least one rubric-scored check.")
        if not isinstance(segment.get("examples"), list) or len(segment["examples"]) < 2:
            raise LessonPlanError("Each segment needs at least two worked examples.")

    @staticmethod
    def _generated_entry(item: dict[str, Any]) -> dict[str, Any]:
        stored = {
            key: value
            for key, value in item.items()
            if key not in {
                "bank_id", "kp_id", "origin", "purpose", "forbidden", "_local_id", "_variant_bank_id",
            }
        }
        return {
            "id": item["bank_id"],
            "kp_id": item["kp_id"],
            "purpose": item["purpose"],
            "type": item["type"],
            "difficulty": item.get("difficulty"),
            "variant_of": item.get("_variant_bank_id", item.get("variant_of")),
            "item": stored,
        }

    def _persist_more_items(self, space_id: str, items: list[dict[str, Any]]) -> None:
        now = utcnow().isoformat()
        with self.repository.connection() as conn:
            conn.executemany(
                """INSERT INTO item_bank(
                       id, space_id, kp_id, origin, purpose, type, difficulty, variant_of,
                       item_json, verify_status, reserved, created_at
                   ) VALUES (?, ?, ?, 'generated', 'check', ?, ?, ?, ?, 'verified', 0, ?)""",
                [
                    (
                        item["bank_id"],
                        space_id,
                        item["kp_id"],
                        item["type"],
                        item.get("difficulty"),
                        item.get("variant_of"),
                        json.dumps(
                            self._generated_entry(item)["item"],
                            ensure_ascii=False,
                            allow_nan=False,
                        ),
                        now,
                    )
                    for item in items
                ],
            )

    @staticmethod
    def _verification_item(item: dict[str, Any]) -> dict[str, Any]:
        candidate = dict(item)
        if isinstance(candidate.get("options"), list):
            candidate["options"] = {
                option["key"]: option["text"]
                for option in candidate["options"]
                if isinstance(option, dict) and "key" in option and "text" in option
            }
        rubric = candidate.get("rubric")
        if isinstance(rubric, dict):
            candidate["rubric"] = [
                {
                    "id": point.get("id") or point.get("key"),
                    "text": point.get("text", ""),
                    "required": point.get("required", True),
                }
                for point in rubric.get("points", [])
                if isinstance(point, dict) and (point.get("id") or point.get("key"))
            ]
        return candidate

    @staticmethod
    def _canonicalize_objective(item: dict[str, Any]) -> bool:
        item["difficulty"] = canonical_item_difficulty(item.get("difficulty"))
        raw_kind = str(item.get("type", "")).strip().casefold()
        if raw_kind in _TRUE_FALSE_TYPES:
            options = _normalize_options(item.get("options"))
            if options is not None:
                item["type"] = "choice"
                item["options"] = options
                kind = "choice"
            else:
                answer = item.get("answer")
                if isinstance(answer, bool):
                    bool_val: bool | None = answer
                elif isinstance(answer, (int, float)) and answer in (0, 1):
                    bool_val = bool(answer)
                elif isinstance(answer, str):
                    token = unicodedata.normalize("NFKC", answer).strip().casefold()
                    bool_val = True if token in _TRUE_VALUES else False if token in _FALSE_VALUES else None
                else:
                    bool_val = None
                if bool_val is None:
                    return False
                item["type"] = "choice"
                item["options"] = [{"key": "T", "text": "True"}, {"key": "F", "text": "False"}]
                item["answer"] = "T" if bool_val else "F"
                return True
        else:
            kind = canonical_item_type(_TYPE_ALIASES.get(raw_kind, raw_kind))
            item["type"] = kind
        if kind not in _OBJECTIVE_TYPES:
            return kind in {"explain", "steps"}
        answer = item.get("answer")
        if kind == "numeric":
            canonical = _canonicalize_numeric(answer)
            if canonical is None:
                return False
            if "tolerance" in item:
                if item["tolerance"] is None:
                    item.pop("tolerance", None)
                else:
                    tol_canonical = _canonicalize_numeric(item["tolerance"])
                    if tol_canonical is None:
                        return False
                    tol_num = numeric_value(tol_canonical)
                    if tol_num is None or tol_num < 0:
                        return False
                    item["tolerance"] = tol_canonical
            item["answer"] = canonical
            return True
        if kind == "short":
            if "accepted" in item and item["accepted"] is not None:
                raw_accepted = item["accepted"]
                if not isinstance(raw_accepted, list) or not raw_accepted:
                    return False
                cleaned_accepted: list[str] = []
                for entry in raw_accepted:
                    if isinstance(entry, bool) or not isinstance(entry, (str, int, float)):
                        return False
                    text = str(entry).strip()
                    if not text:
                        return False
                    cleaned_accepted.append(text)
                item["accepted"] = cleaned_accepted
                if isinstance(answer, bool) or not isinstance(answer, (str, int, float)) or not str(answer).strip():
                    item["answer"] = cleaned_accepted[0]
                else:
                    item["answer"] = str(answer).strip()
                return True
            if isinstance(answer, bool) or not isinstance(answer, (str, int, float)):
                return False
            text = str(answer).strip()
            if not text:
                return False
            item["answer"] = text
            return True
        options = _normalize_options(item.get("options"))
        if options is None:
            return False
        by_key = {option["key"].casefold(): option["key"] for option in options}
        if len(by_key) != len(options) or "" in by_key:
            return False
        item["options"] = options
        if kind == "choice":
            matched = _match_single_option(answer, options, by_key)
            if matched is None:
                return False
            item["answer"] = matched
            return True
        if isinstance(answer, list):
            raw_values: list[object] = answer
        elif isinstance(answer, str):
            normalized = unicodedata.normalize("NFKC", answer).strip()
            parts = [part.strip() for part in re.split(r"[,，、;\s]+", normalized) if part.strip()]
            if (
                len(parts) == 1
                and parts[0].casefold() not in by_key
                and all(len(key) == 1 for key in by_key)
                and len(parts[0]) >= 2
                and all(ch.casefold() in by_key for ch in parts[0])
            ):
                raw_values = list(parts[0])
            else:
                raw_values = parts
        else:
            return False
        selected = [_match_single_option(value, options, by_key) for value in raw_values]
        if not selected or any(value is None for value in selected) or len(set(selected)) != len(selected):
            return False
        item["answer"] = ",".join(sorted(value for value in selected if value is not None))
        return True
