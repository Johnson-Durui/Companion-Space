from __future__ import annotations

import asyncio
import json
import math
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from typing import Any
from uuid import uuid4

from app.analysis.item_verifier import ItemVerifier, numeric_value
from app.analysis.retrieval import RetrievedChunk, retrieve_for_kp
from app.learning.memory import recall_course_memories
from app.llm.errors import LLMOutputError
from app.llm.json_guard import read_tagged_json
from app.llm.parallel import side_by_side
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.llm.tagged_grammar import (
    LLAMA_CPP_NON_REASONING,
    LocalTaggedVariant,
    lesson_check_scope_grammar,
    lesson_checks_grammar,
    lesson_plan_grammar,
)
from app.providers.errors import ProviderError
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.teaching.plan_shape import LessonPlanError, dependencies, shape_plan
from app.teaching.understanding import canonical_item_difficulty, canonical_item_type
from app.teaching.validators import answer_leaks, build_forbidden

_OBJECTIVE_TYPES = {"choice", "multi", "numeric", "short"}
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


_DECIMAL_NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?"
_POWER_OF_TEN = r"\s*[×x*·]\s*10\s*\^\s*[({]?\s*([+-]?\d+)\s*[)}]?|[eE]([+-]?\d+)"
_UNIT_SYMBOL = (
    r"(?:(?:da|[YZEPTGMkhdcmµμunpf])?(?:mol|cd|Hz|Pa|Wb|eV|Wh|rad|bar|cal|[mgsAKNJWVCFΩTHLl])"
    r"|min|hr|h|d|atm|°[CF]?|℃|℉|[a-z]{3,}(?<!sin)(?<!cos)(?<!tan)(?<!log)(?<!exp)(?<!and)(?<!not)|[\u4e00-\u9fff]{1,6})"
)
_UNIT_FACTOR = rf"{_UNIT_SYMBOL}(?:\^?[({{]?-?\d[)}}]?|⁻?[¹²³⁴])?"
_UNIT_PRODUCT = rf"{_UNIT_FACTOR}(?:(?:\s*[·*.]\s*|\s+){_UNIT_FACTOR})*"
_UNIT = rf"{_UNIT_PRODUCT}(?:\s*/\s*(?:{_UNIT_PRODUCT}|\(\s*{_UNIT_PRODUCT}\s*\)))*"
_QUANTITY = re.compile(
    rf"(?:[A-Za-z]\w{{0,7}}\s*=\s*)?(?P<number>(?=[+-]?\.?\d){_DECIMAL_NUMBER})"
    rf"(?:{_POWER_OF_TEN}|\s*/\s*(?P<below>\d+))?(?:(?P<gap>\s*)(?P<unit>{_UNIT}))?"
)
_LATEX_UNIT_SIGNS = {
    r"\cdot": "·", r"\times": "×", r"\circ": "°", r"\degree": "°", r"\Omega": "Ω", r"\mu": "μ", "−": "-", "⋅": "·", "^°": "°",
}
# These words make a range of one value: "about 8", "8 or more", "from 8 to 9".
_NOT_ONE_VALUE = ("左右", "以上", "以下", "多", "余", "或", "到", "至", "和", "约")


def _number_and_unit(raw: object) -> tuple[str | None, str]:
    """A number that can be graded, and its unit: "58 m/s" is 58 and m/s. "3x" is not a number."""
    number = _canonicalize_numeric(raw)
    if number is not None or not isinstance(raw, str):
        return number, ""
    text = re.sub(r"\\(?:text|mathrm|mathsf|rm|operatorname)\s*\{([^{}]*)\}", r"\1", raw.strip().replace("$", ""))
    text = re.sub(r"\\[()\[\]]", "", re.sub(r"\\[,;:! ]|~", " ", text))
    for sign, plain in _LATEX_UNIT_SIGNS.items():
        text = text.replace(sign, plain)
    text = re.sub(r"\^\{([^{}]*)\}", r"^\1", re.sub(r"(?<=10)([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)", lambda power: f"^{unicodedata.normalize('NFKC', power[0])}", text))
    match = _QUANTITY.fullmatch(text.replace("−", "-").strip().rstrip("."))
    if match is None:
        return None, ""
    unit = " ".join((match["unit"] or "").split())
    if any(word in unit for word in _NOT_ONE_VALUE) or (re.match(r"[a-z]{3,}", unit) and not match["gap"]):
        return None, ""
    value = _canonicalize_numeric(match["number"] + (f"/{match['below']}" if match["below"] else ""))
    power = match[2] or match[3]
    if value is not None and power is not None:
        if not -6 <= int(power) <= 9:
            return None, ""  # Too long to be read or typed as a plain number.
        value = _format_fraction(Fraction(value) * Fraction(10) ** int(power))
        if "/" in value:
            return None, ""
    return value, unit


def _name_unit(stem: object, unit: str) -> object:
    """Whoever answers has to know the unit, so the question names it."""
    if not isinstance(stem, str) or not stem.strip():
        return stem
    asked = "|".join(("单位", "多少", "几", r"\bin\s", r"[(（\[]", r"\d"))
    if re.search(rf"(?:{asked})\s*[:：]?\s*{re.escape(unit)}(?![A-Za-z])", stem):
        return stem
    if re.search(r"[\u4e00-\u9fff]", stem):
        return f"{stem.rstrip()}（单位：{unit}）"
    return f"{stem.rstrip()} (in {unit})"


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


def _json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _parse_plan(raw: str) -> dict[str, Any]:
    return read_tagged_json(raw, "lesson_plan")


def _parse_items(raw: str) -> list[dict[str, Any]]:
    value = read_tagged_json(raw, "items", list)
    if not all(isinstance(item, dict) for item in value):
        raise ValueError("Generated items must be a list of objects.")
    return value


def _valid_fallback_hints(raw: object) -> dict[str, str] | None:
    if isinstance(raw, list):
        raw = {str(level): text for level, text in enumerate(raw, 1)}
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
    return read_tagged_json(raw, "check_scope")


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


@dataclass(slots=True)
class _Draft:
    """A lesson that could be held, with what it lacks and what a second try should put right."""

    plan: dict[str, Any]
    generated: list[dict[str, Any]]
    gaps: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        for seg_idx, segment in enumerate(self.plan["segments"]):
            asked = {max(self.plan["items"][ref]["keypoints"]) for ref in segment["checks"]}
            self.gaps += [
                {"seg_idx": seg_idx, "kp_idx": index, "kind": "no_check"}
                for index in range(len(segment["keypoints"])) if index not in asked
            ]
            if not segment["examples"]:
                self.gaps.append({"seg_idx": seg_idx, "kp_idx": None, "kind": "no_example"})
        self.plan["gaps"] = self.gaps

    @property
    def lacks(self) -> tuple[int, int, int]:
        """Parts without any question, parts without a worked example, key points without a question."""
        segments = self.plan["segments"]
        return (
            sum(not segment["checks"] for segment in segments),
            sum(not segment["examples"] for segment in segments),
            len(self.gaps),
        )

    @property
    def usable(self) -> bool:
        return any(segment["checks"] for segment in self.plan["segments"])


@dataclass(frozen=True)
class LessonPlanner:
    repository: SQLiteRepository
    gateway: Any

    async def prepare(self, space_id: str, plan_item_id: str) -> dict[str, Any]:
        inputs = await asyncio.to_thread(self._load_inputs, space_id, plan_item_id)
        learning_history = await asyncio.to_thread(self._learning_history, space_id, tuple(inputs.points))
        preserved_verified: dict[str, dict[str, Any]] = {}
        failure: Exception | None = None
        drafts: list[_Draft] = []
        for ask_again in (True, False):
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
                draft = await self._validate_and_hydrate(
                    candidate, effective_inputs, preserved_verified=preserved_verified, ask_again=ask_again,
                )
            except (KeyError, TypeError, ValueError, LLMOutputError) as error:
                failure = error
                continue
            except ProviderError:
                if any(draft.usable for draft in drafts):
                    break  # The service failed later. The lesson that is there already can be held.
                raise
            drafts.append(draft)
            if not any(draft.lacks[:2]):
                break
            failure = LessonPlanError(" ".join(draft.problems) or "Give every segment verified checks and a worked example.")
        usable = [draft for draft in drafts if draft.usable]
        if not usable:
            raise LessonPlanError(
                f"Lesson preparation failed after one supplement attempt: {failure}",
                "lesson_questions_unverified" if drafts else "lesson_prepare_failed",
            )
        return await self._save(space_id, plan_item_id, min(usable, key=lambda draft: draft.lacks), preserved_verified)

    async def _save(
        self, space_id: str, plan_item_id: str, draft: _Draft, preserved_verified: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        plan = draft.plan
        reused_generated: list[dict[str, Any]] = []
        new_bank_ids = {item["bank_id"] for item in draft.generated}
        for item in plan["items"].values():
            bid = item.get("bank_id")
            if isinstance(bid, str) and bid in preserved_verified and bid not in new_bank_ids:
                reused_generated.append({**preserved_verified[bid], "purpose": item.get("purpose", "check")})
                new_bank_ids.add(bid)
        all_generated = [*draft.generated, *reused_generated]
        generated_entries = [self._generated_entry(item) for item in all_generated]
        for item in draft.generated:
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
                "gaps": len(draft.gaps),
            },
            generated_items=generated_entries,
        )
        if saved is None:
            raise LessonPlanError("The lesson plan item no longer exists.")
        return saved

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
        accepted: list[dict[str, Any]] = []
        for _ in range(2):
            candidates = await self.gateway.complete_tagged(
                "analysis",
                "analysis/more_items",
                {
                    "course_context": _json_block("knowledge_point", point),
                    "page_content": _json_block("sources", [
                        {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content}
                        for chunk in chunks
                    ]),
                    "existing_items": _json_block("verified_items", [*bank, *accepted]),
                    "generation_count": str(n - len(accepted)),
                },
                parse=_parse_items,
                cache=False,
                max_tokens=4096,
            )
            accepted += await self._verify_more_items(kp_id, candidates, bank, n - len(accepted))
            if len(accepted) == n:
                break
        if not accepted:
            raise LessonPlanError("No additional question passed verification.", "lesson_questions_unverified")
        await asyncio.to_thread(self._persist_more_items, space_id, accepted)
        return accepted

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
            raise LessonPlanError("Knowledge point is unavailable.", "lesson_source_missing")
        chunks = retrieve_for_kp(self.repository, space_id=space_id, kp_id=kp_id, k=6)
        if not chunks or not any(chunk.source_ref for chunk in chunks):
            raise LessonPlanError("Knowledge point has no source excerpt.", "lesson_source_missing")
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
        if row is None or row["kind"] != "lesson":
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
                    raise LessonPlanError(f"Knowledge point is unavailable: {kp_id}", "lesson_source_missing")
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
                raise LessonPlanError(f"Knowledge point has no source excerpt: {kp_id}", "lesson_source_missing")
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
        existing_ids = {item["bank_id"] for item in existing}
        questions = []
        for candidate in candidates:
            item = dict(candidate)
            if item.get("kp_id") != kp_id or item.get("variant_of") not in {None, *existing_ids}:
                continue
            if self._written_question(item) is None:
                questions.append(item)
        verdicts = await self._verify_all(ItemVerifier(self.gateway), questions)
        return [
            {**item, "bank_id": str(uuid4()), "origin": {"kind": "generated"}, "purpose": "check", "verify": verdict}
            for item, verdict in zip(questions, verdicts, strict=True) if verdict["status"] == "verified"
        ][:count]

    @classmethod
    def _written_question(cls, item: dict[str, Any]) -> str | None:
        """Bring a question that a model has written into its one shape. Returns what is wrong with it."""
        stem = item.get("stem")
        if not item.get("type") or not isinstance(stem, str) or not stem.strip() or not _has_answer(item.get("answer")) or not item.get("solution"):
            return "incomplete"
        if not cls._canonicalize_objective(item):
            return "cannot be graded deterministically"
        return cls._fit_hints(item, item.get("fallback_hints"))

    @staticmethod
    def _fit_hints(item: dict[str, Any], *offers: object) -> str | None:
        item["forbidden"] = build_forbidden(item)
        problem = "needs two fallback hints"
        for offer in offers:
            hints = _valid_fallback_hints(offer)
            if hints is None:
                continue
            if any(answer_leaks(hints[level], item["forbidden"]) for level in ("1", "2")):
                problem = "answer leaks through fallback hints"
                continue
            item["fallback_hints"] = hints
            return None
        return problem

    async def _verify_all(self, verifier: ItemVerifier, items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Let an independent reader solve all questions, side by side."""

        async def verify(item: dict[str, Any]) -> dict[str, Any]:
            try:
                return await verifier.verify(self._verification_item(item))
            except LLMOutputError:
                return {"status": "unverified", "reason": "The checker gave no readable result."}

        return await side_by_side(verify(item) for item in items)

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
        ask_again: bool = False,
    ) -> _Draft:
        """Keep what is right in a plan. Questions that fail their check are replaced or left out."""
        plan = shape_plan(
            candidate, inputs.points,
            title=str(inputs.row["title"]), minutes=int(inputs.row["est_minutes"] or 25), ask_again=ask_again,
        )
        verifier = ItemVerifier(self.gateway)
        rejected: dict[str, str] = {}
        hydrated: dict[str, dict[str, Any]] = {}
        written: list[tuple[str, dict[str, Any]]] = []
        for local_id, definition in plan["items"].items():
            item, problem = self._planned_question(definition, inputs)
            if problem:
                rejected[local_id] = problem
                continue
            hydrated[local_id] = item
            if not item.get("bank_id"):
                written.append((local_id, item))
        examples = [
            (segment, self._planned_example(example, inputs))
            for segment in plan["segments"] for example in segment["examples"]
        ]
        solved = [example for _, (example, problem) in examples if not problem and not example.get("verify")]
        verdicts = await self._verify_all(verifier, [*(item for _, item in written), *solved])
        new_items: list[dict[str, Any]] = []
        for (local_id, item), verdict in zip(written, verdicts, strict=False):
            if verdict.get("status") != "verified":
                hydrated.pop(local_id)
                rejected[local_id] = f"unverified: {str(verdict.get('reason') or 'no verified solution')[:160]}"
                continue
            item.update(bank_id=str(uuid4()), origin={"kind": "generated"}, _local_id=local_id, verify=verdict)
            new_items.append(item)
        for example, verdict in zip(solved, verdicts[len(written):], strict=True):
            example["verify"] = verdict
        problems = [f"Rejected items: {', '.join(f'{ref} ({why})' for ref, why in sorted(rejected.items()))}."] if rejected else []
        problems += self._place_examples(plan, examples)
        self._link_variants(hydrated, new_items)
        for item in new_items:
            self._preserve_verified_item(preserved_verified, item)
        plan["items"] = hydrated
        for segment in plan["segments"]:
            segment["checks"] = [ref for ref in segment["checks"] if ref in hydrated]

        problems += await self._supplement_missing_checks(
            plan, hydrated, new_items, inputs, verifier, preserved_verified=preserved_verified,
        )

        checks = {ref for segment in plan["segments"] for ref in segment["checks"]}
        plan["practice"] = [ref for ref in plan["practice"] if ref in hydrated and ref not in checks]
        for segment in plan["segments"]:
            segment["backfills"] = [entry for entry in segment["backfills"] if entry["check"] in hydrated]
            segment["sources"] = [
                {"material_id": chunk.material_id, "page_start": chunk.page_no, "page_end": chunk.page_no}
                for chunk in inputs.chunks[segment["kp_id"]]
                if chunk.source_ref
            ]
        backfills = {entry["check"] for segment in plan["segments"] for entry in segment["backfills"]}
        for item in new_items:
            local_id = item.pop("_local_id")
            item["purpose"] = "practice" if local_id in plan["practice"] else "backfill" if local_id in backfills else "check"
        return _Draft(plan, new_items, problems=problems)

    def _planned_question(self, definition: dict[str, Any], inputs: _Inputs) -> tuple[dict[str, Any], str | None]:
        """A question of the plan, from the course's bank or written by the model, or what is wrong with it."""
        source = inputs.bank.get(definition["bank_id"]) if definition["bank_id"] else None
        if source is not None:
            chosen = {key: definition[key] for key in ("keypoints", "stem_spoken", "distractors") if key in definition}
            item = {**source, **chosen}
            return item, self._fit_hints(item, definition.get("fallback_hints"), source.get("fallback_hints"))
        item = {key: value for key, value in definition.items() if key != "bank_id"}
        if item["kp_id"] is None:
            return item, "unknown knowledge point"
        problem = self._written_question(item)
        if problem and definition["bank_id"]:
            problem = f"unavailable item {definition['bank_id']}"
        return item, problem

    def _planned_example(self, example: dict[str, Any], inputs: _Inputs) -> tuple[dict[str, Any], str | None]:
        bank_id = example.get("bank_id")
        source = inputs.bank.get(bank_id) if isinstance(bank_id, str) else None
        if source is not None:
            return dict(source), None if source.get("solution") else "it has no solution"
        for key in ("bank_id", "origin", "verify"):
            example.pop(key, None)
        if not example.get("type") or not example.get("stem") or not _has_answer(example.get("answer")) or not example.get("solution"):
            return example, "it is incomplete"
        if not self._canonicalize_objective(example):
            return example, f"its answer does not fit the type {example.get('type')!r}"
        return example, None

    @staticmethod
    def _place_examples(plan: dict[str, Any], examples: list[tuple[dict[str, Any], tuple[dict[str, Any], str | None]]]) -> list[str]:
        problems = []
        for segment in plan["segments"]:
            segment["examples"] = []
        for segment, (example, problem) in examples:
            verdict = example.get("verify") or {}
            if problem is None and verdict.get("status") != "verified":
                problem = f"it failed independent verification: {str(verdict.get('reason') or 'no verified solution')[:160]}"
            if problem:
                problems.append(f"A worked example of segment {segment['id']} was left out, {problem}. Stem: {str(example.get('stem'))[:160]!r}.")
                continue
            if unit := example.pop("unit", None):
                example["answer"] = f"{example['answer']} {unit}"  # Shown to the student, not graded.
            segment["examples"].append({"origin": {"kind": "generated"}, **example})
        return problems

    @staticmethod
    def _link_variants(hydrated: dict[str, dict[str, Any]], new_items: list[dict[str, Any]]) -> None:
        """A variant names its base in the lesson. Without one it stands for itself."""
        local_by_bank = {item["bank_id"]: local_id for local_id, item in hydrated.items()}
        for item in hydrated.values():
            variant = item.get("variant_of")
            local_id = variant if variant in hydrated and "_local_id" in item else local_by_bank.get(variant)
            base = hydrated.get(local_id) if local_id else None
            item["variant_of"] = local_id if base is not None and base is not item and base["kp_id"] == item["kp_id"] else None
        for item in new_items:
            if item["variant_of"]:
                item["_variant_bank_id"] = hydrated[item["variant_of"]]["bank_id"]

    async def _supplement_missing_checks(
        self,
        plan: dict[str, Any],
        items: dict[str, dict[str, Any]],
        new_items: list[dict[str, Any]],
        inputs: _Inputs,
        verifier: ItemVerifier,
        *,
        preserved_verified: dict[str, dict[str, Any]] | None = None,
    ) -> list[str]:
        """Ask only for the questions that are missing. Returns what could not be filled."""
        segments = {segment["id"]: segment for segment in plan["segments"]}
        slots = [
            {
                "slot": f'{identifier}:{index}',
                "segment_id": identifier,
                "kp_id": segment["kp_id"],
                "target_index": index,
                "target": keypoint,
                "taught": segment["keypoints"][:index + 1],
                "later": segment["keypoints"][index + 1:],
            }
            for identifier, segment in segments.items() for index, keypoint in enumerate(segment["keypoints"])
        ]

        def covered(slot: dict[str, Any]) -> bool:
            return any(self._covers_keypoint(items[ref], slot["target_index"]) for ref in segments[slot["segment_id"]]["checks"])

        planned = [
            (slot, ref) for slot in slots for ref in segments[slot["segment_id"]]["checks"]
            if self._covers_keypoint(items[ref], slot["target_index"])
        ]
        verdicts = await side_by_side(self._scope_accepts(slot, items[ref]) for slot, ref in planned)
        unfit = {ref for (_, ref), fits in zip(planned, verdicts, strict=True) if not fits}
        while True:
            # A variant asks for the same reasoning as its base, so it fails for the same reason.
            variants = {ref for ref, item in items.items() if item.get("variant_of") in unfit}
            if variants <= unfit:
                break
            unfit |= variants
        for ref in unfit:
            dropped = items.pop(ref)
            if dropped in new_items:
                new_items.remove(dropped)
        for segment in segments.values():
            segment["checks"] = [ref for ref in segment["checks"] if ref in items]

        spare = [
            (slot, ref) for slot in slots if not covered(slot) for ref, item in items.items()
            if ref not in segments[slot["segment_id"]]["checks"]
            and item.get("kp_id") == slot["kp_id"] and self._covers_keypoint(item, slot["target_index"])
        ]
        verdicts = await side_by_side(self._scope_accepts(slot, items[ref]) for slot, ref in spare)
        for (slot, ref), fits in zip(spare, verdicts, strict=True):
            if fits and not covered(slot):
                segments[slot["segment_id"]]["checks"].append(ref)

        open_slots = [slot for slot in slots if not covered(slot)]
        for identifier, segment in segments.items():
            if not any(items[ref].get("type") in _OBJECTIVE_TYPES for ref in segment["checks"]) and not any(
                slot["segment_id"] == identifier for slot in open_slots
            ):
                open_slots.append(next(slot for slot in slots if slot["segment_id"] == identifier))
        problems = await self._fill_check_slots(
            items, new_items, inputs, verifier, open_slots, segments, preserved_verified=preserved_verified,
        )

        variant_slots = []
        for identifier, segment in segments.items():
            checks = segment["checks"]
            missing = 2 - sum(items[ref].get("variant_of") in items for ref in checks)
            bases = [
                (ref, slot) for ref in checks for slot in slots
                if slot["segment_id"] == identifier
                and items[ref].get("type") in _OBJECTIVE_TYPES
                and self._covers_keypoint(items[ref], slot["target_index"])
            ]
            if missing <= 0 or not bases:
                continue
            base, slot = min(bases, key=lambda entry: items[entry[0]].get("variant_of") is not None)
            variant_slots.extend({
                **slot, "slot": f"{identifier}:variant:{ordinal + 1}", "variant_of": base,
                "variant_stem": items[base]["stem"],
            } for ordinal in range(missing))
        await self._fill_check_slots(
            items, new_items, inputs, verifier, variant_slots, segments,
            preserved_verified=preserved_verified, max_slot_attempts=2,
        )
        return problems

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
    ) -> list[str]:
        pending = list(slots)
        feedback: list[dict[str, Any]] = []
        for _ in range(max_slot_attempts):
            if not pending:
                break
            variables = {
                "check_slots": _json_block("check_slots", pending),
                "page_content": _json_block("sources", {
                    kp_id: [
                        {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content}
                        for chunk in inputs.chunks[kp_id]
                    ]
                    for kp_id in {slot["kp_id"] for slot in pending}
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
                "lesson_feedback": _json_block("slot_feedback", feedback) if feedback else "",
            }
            try:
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
                        lesson_checks_grammar(pending),
                        _parse_items,
                        max_tokens=4096,
                    ),
                )
                offered = self._offers(pending, candidates)
                outcomes = await side_by_side(
                    self._fill_slot(slot, item, items, verifier) for slot, item in zip(pending, offered, strict=True)
                )
            except LLMOutputError as error:
                # The model or the checker cannot answer in this form. The lesson goes on with what it has.
                return [f"No checks for {[slot['slot'] for slot in pending]}: {error}"]
            failed: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for slot, (item, issue, detail) in zip(pending, outcomes, strict=True):
                if not issue and slot.get("variant_of") and self._repeats(item, items):
                    issue, detail = "duplicate_stem", f'Generated variant for {slot["slot"]} repeats an existing question.'
                if issue:
                    failed.append((slot, {
                        "slot": slot["slot"],
                        "issue": issue,
                        "detail": detail[:280],
                        "target": str(slot["target"])[:160],
                        "rejected_stem": str((item or {}).get("stem") or "")[:160],
                    }))
                    continue
                local_id = f'check-{slot["segment_id"]}-{slot["target_index"]}'
                suffix = 2
                while local_id in items:
                    local_id = f'check-{slot["segment_id"]}-{slot["target_index"]}-{suffix}'
                    suffix += 1
                item.pop("slot", None)
                item.update(bank_id=str(uuid4()), origin={"kind": "generated"}, _local_id=local_id)
                items[local_id] = item
                new_items.append(item)
                segments[slot["segment_id"]]["checks"].append(local_id)
                self._preserve_verified_item(preserved_verified, item)
            pending = [slot for slot, _ in failed]
            feedback = [entry for _, entry in failed]
        return [entry["detail"] for entry in feedback]

    @staticmethod
    def _offers(slots: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> list[dict[str, Any] | None]:
        """The question for each slot. Those without a known slot name are taken in their order."""
        named = {slot["slot"]: None for slot in slots}
        unnamed = []
        for candidate in candidates:
            name = candidate.get("slot")
            if isinstance(name, str) and name in named:
                named[name] = dict(candidate)
            else:
                unnamed.append(dict(candidate))
        return [named[slot["slot"]] or (unnamed.pop(0) if unnamed else None) for slot in slots]

    @staticmethod
    def _repeats(item: dict[str, Any], items: dict[str, dict[str, Any]]) -> bool:
        stem = " ".join(str(item.get("stem")).split()).casefold()
        return any(stem == " ".join(str(existing.get("stem")).split()).casefold() for existing in items.values())

    async def _fill_slot(
        self, slot: dict[str, Any], item: dict[str, Any] | None, items: dict[str, dict[str, Any]], verifier: ItemVerifier,
    ) -> tuple[dict[str, Any] | None, str, str]:
        """Check one question for its place in the lesson. Returns the question, and an issue if it is not good."""
        name = f'Generated check for {slot["slot"]}'
        if item is None:
            return None, "missing", f'Missing generated check for {slot["slot"]}.'
        base_id = slot.get("variant_of")
        if item.get("variant_of") != base_id:
            return item, "variant_ref", f"{name} has the wrong variant reference."
        if item.get("kp_id") is None:
            item["kp_id"] = slot["kp_id"]
        if item.get("keypoints") is None:
            item["keypoints"] = list(range(slot["target_index"] + 1))
        if item.get("kp_id") != slot["kp_id"] or not self._covers_keypoint(item, slot["target_index"]):
            return item, "taught_scope", f"{name} exceeds taught content."
        problem = self._written_question(item)
        if problem is None and item["type"] not in _OBJECTIVE_TYPES:
            problem = "cannot be graded deterministically"
        if problem:
            return item, "not_usable", f"{name}: {problem}."
        if base_id:
            if self._repeats(item, items):
                return item, "duplicate_stem", f'Generated variant for {slot["slot"]} repeats an existing question.'
            item["_variant_bank_id"] = items[base_id]["bank_id"]
        fits, detail = await self._check_scope(slot, item)
        if not fits:
            return item, "scope_rejected", (
                f'{name} failed the dependency check. Target: {str(slot["target"])[:160]!r}. {detail}'
            )
        verdict = await verifier.verify(self._verification_item(item))
        if verdict.get("status") != "verified":
            reason = str(verdict.get("reason") or "No verified solution.")[:160]
            return item, "verification_failed", (
                f"{name} failed independent verification ({reason}). "
                "Quote or state all required source facts, rules, or numbers directly inside the "
                "stem so it is 100% solvable from the stem alone without external text or options, "
                "and for choice questions ensure exactly one option clearly matches the solved answer."
            )
        item["verify"] = verdict
        return item, "", ""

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
        try:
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
        except LLMOutputError:
            # Nobody can say whether the question comes too early, so it is asked after everything is taught.
            item["keypoints"] = dependencies(None, len(slot["taught"]) + len(slot["later"]))
            return True, ""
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
        if candidate.get("unit"):
            candidate["answer"] = f"{candidate['answer']} {candidate['unit']}"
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
            canonical, unit = _number_and_unit(answer)
            if canonical is None:
                return False
            unit = unit or (item["unit"].strip() if isinstance(item.get("unit"), str) else "")
            item.pop("unit", None)
            if unit:
                item["unit"] = unit
                item["stem"] = _name_unit(item.get("stem"), unit)
            if "tolerance" in item:
                if item["tolerance"] is None:
                    item.pop("tolerance", None)
                else:
                    tol_canonical, _ = _number_and_unit(item["tolerance"])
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
