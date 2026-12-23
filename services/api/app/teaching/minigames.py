from __future__ import annotations

import asyncio
import hashlib
import json
import math
import random
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Literal
from uuid import uuid4

from fsrs import Card, Rating, Scheduler
from pydantic import BaseModel, ConfigDict, Field

from app.analysis.item_verifier import ItemVerifier
from app.analysis.retrieval import retrieve_for_kp
from app.core.config import APP_ROOT
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.learning.mastery import (
    Evidence,
    classify_mastery,
    initial_mastery_probability,
    update_mastery_probability,
)
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.repositories.mixins.common import utcnow
from app.repositories.mixins.minigames import (
    ensure_minigame_table,
    list_minigames_for_lesson,
    load_minigame_session,
    locate_minigame_space,
    persist_minigame_update,
    save_minigame_session,
)
from app.repositories.question_bank import ANSWERABLE
from app.supervision.rewards import award_xp
from app.teaching.game_world_builder import build_playable_world, remix_playable_world
from app.teaching.game_world_kernel import (
    StylePackId,
    WorldArchetype,
    init_world as world_init_state,
    legal_actions as world_legal_actions,
    replay_actions as world_replay_actions,
)
from app.teaching.validators import answer_leaks, build_forbidden

MinigameMechanic = Literal[
    "concept_match",
    "sequence_order",
    "bucket_sort",
    "spot_error",
    "speed_blitz",
    "playable_world",
]
MinigameRequestMechanic = Literal[
    "auto",
    "concept_match",
    "sequence_order",
    "bucket_sort",
    "spot_error",
    "speed_blitz",
    "playable_world",
]
AvatarOneShot = Literal[
    "praise",
    "surprise",
    "celebrate",
    "comfort",
    "encourage",
    "hint",
]

VALID_MECHANICS: frozenset[str] = frozenset({
    "concept_match",
    "sequence_order",
    "bucket_sort",
    "spot_error",
    "speed_blitz",
    "playable_world",
})
MECHANIC_ROTATION: tuple[MinigameMechanic, ...] = (
    "speed_blitz",
    "concept_match",
    "sequence_order",
    "bucket_sort",
    "spot_error",
)
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,48}$")
_FSRS_SCHEDULER = Scheduler(enable_fuzzing=False)


class MinigameLaunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kp_id: str | None = Field(default=None, min_length=1, max_length=128)
    mechanic: MinigameRequestMechanic = "auto"
    deck_id: str | None = Field(default=None, min_length=1, max_length=128)
    slide_no: int | None = Field(default=None, ge=1, le=10000)
    slide_index: int | None = Field(default=None, ge=0, le=10000)
    lesson_id: str | None = Field(default=None, min_length=1, max_length=128)
    inspiration: str | None = Field(default=None, max_length=240)
    archetype: WorldArchetype | None = None
    style_pack: StylePackId | None = None
    difficulty_tier: int | None = Field(default=None, ge=0, le=3)
    emit_to_board: bool = True


class LessonMinigameLaunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mechanic: MinigameRequestMechanic = "auto"
    kp_id: str | None = Field(default=None, min_length=1, max_length=128)
    deck_id: str | None = Field(default=None, min_length=1, max_length=128)
    slide_no: int | None = Field(default=None, ge=1, le=10000)
    slide_index: int | None = Field(default=None, ge=0, le=10000)
    inspiration: str | None = Field(default=None, max_length=240)
    archetype: WorldArchetype | None = None
    style_pack: StylePackId | None = None
    difficulty_tier: int | None = Field(default=None, ge=0, le=3)
    emit_to_board: bool = True


class MinigameSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    submission: dict[str, Any] = Field(default_factory=dict)
    payload: dict[str, Any] | None = None
    round_index: int | None = Field(default=None, ge=0, le=32)
    hint_request: bool = False
    dont_know: bool = False
    gave_up: bool = False
    finalize: bool = False
    duration_ms: int | None = Field(default=None, ge=0)
    hints_used: int | None = Field(default=None, ge=0, le=100)


class MinigameRemixRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str | None = Field(default=None, max_length=400)
    archetype: WorldArchetype | None = None
    style_pack: StylePackId | None = None
    difficulty_delta: int = Field(default=0, ge=-3, le=3)
    focus_violated_rules: bool = False
    emit_to_board: bool = True


class MinigameTelemetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    beat_index: int = Field(default=0, ge=0, le=32)
    step: int = Field(default=0, ge=0, le=500)
    status: str = Field(default="playing", max_length=32)
    progress: float = Field(default=0.0, ge=0.0, le=1.0)
    action_tags: list[str] = Field(default_factory=list)
    last_cause: str | None = Field(default=None, max_length=300)
    cause_rule_id: str | None = Field(default=None, max_length=32)
    violated_rules: dict[str, int] = Field(default_factory=dict)
    followed_rules: dict[str, int] = Field(default_factory=dict)
    observe_text: str = Field(default="", max_length=500)


class MinigameCoachingNudge(BaseModel):
    rule_id: str
    statement: str
    misconception: str
    visible_consequence: str


class MinigameTelemetryResponse(BaseModel):
    ok: bool = True
    coaching_nudge: MinigameCoachingNudge | None = None


class MasteryDeltaView(BaseModel):
    kp_id: str
    p_before: float
    p_after: float
    status: str


class MinigameSessionView(BaseModel):
    id: str
    course_id: str
    lesson_id: str | None = None
    kp_id: str
    kp_name: str = ""
    deck_id: str | None = None
    slide_no: int | None = None
    mechanic: MinigameMechanic
    verify_status: Literal["verified", "unverified"]
    status: Literal["active", "completed", "abandoned"]
    public_spec: dict[str, Any]
    score: int = 0
    max_score: int = 100
    streak: int = 0
    combo_max: int = 0
    attempts: int = 0
    hint_level: int = 0
    current_round: int = 0
    total_rounds: int = 1
    verdict: str | None = None
    revealed_solution: dict[str, Any] | None = None
    explanation: str | None = None
    board_event_seq: int | None = None


class MinigameGradeResult(BaseModel):
    game_id: str
    mechanic: MinigameMechanic
    status: Literal["active", "completed", "abandoned"]
    verdict: Literal["correct", "partial", "incorrect", "dont_know", "hint"]
    hits: int = 0
    total: int = 1
    part_outcomes: dict[str, Literal["correct", "incorrect"]] = Field(default_factory=dict)
    score: int = 0
    max_score: int = 100
    streak: int = 0
    combo_max: int = 0
    attempts: int = 0
    hint_level: int = 0
    hint_target_id: str | None = None
    current_round: int = 0
    total_rounds: int = 1
    avatar_oneshot: AvatarOneShot
    instant_ack_text: str = ""
    revealed_solution: dict[str, Any] | None = None
    explanation: str | None = None
    mastery_delta: MasteryDeltaView | None = None
    xp_awarded: int = 0


@lru_cache(maxsize=1)
def _i18n_map() -> dict[str, str]:
    path = APP_ROOT / "services/api/app/i18n/zh-CN.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _msg(key: str, fallback: str = "") -> str:
    value = _i18n_map().get(key)
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _norm(value: object) -> str:
    return " ".join(unicodedata.normalize("NFKC", "" if value is None else str(value)).split()).strip()


def _clean_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip()
    return token if _ID_PATTERN.fullmatch(token) else None


def _json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _deterministic_shuffle(items: list[dict[str, Any]], seed_material: str) -> list[dict[str, Any]]:
    if len(items) <= 1:
        return list(items)
    seed = int.from_bytes(hashlib.sha256(seed_material.encode("utf-8")).digest()[:8], "big")
    rng = random.Random(seed)
    out = [dict(entry) for entry in items]
    rng.shuffle(out)
    return out


def _ensure_non_identity_order(
    items: list[dict[str, Any]],
    target_ids: list[str],
    seed_material: str,
) -> list[dict[str, Any]]:
    shuffled = _deterministic_shuffle(items, seed_material)
    if len(shuffled) >= 2 and [entry["id"] for entry in shuffled] == target_ids:
        shuffled = [*shuffled[1:], shuffled[0]]
    return shuffled


def validate_minigame_spec(
    raw: dict[str, Any],
    *,
    kp_id: str | None = None,
    kp_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and split a candidate mini-game into (public_spec, private_ref).

    Guarantees zero reference answers or solutions appear in public_spec.
    """
    if not isinstance(raw, dict):
        raise ValueError("Mini-game candidate must be an object.")
    mechanic = raw.get("mechanic")
    if not isinstance(mechanic, str) or mechanic not in VALID_MECHANICS:
        raise ValueError(f"Unsupported mini-game mechanic: {mechanic!r}")

    title = _norm(raw.get("title"))[:80] or _norm(kp_name)[:80] or mechanic.replace("_", " ").title()
    prompt = _norm(raw.get("prompt"))[:240]
    if not prompt:
        raise ValueError("Mini-game prompt is required.")
    explanation = _norm(raw.get("explanation"))[:500]
    ref_raw = raw.get("reference") if isinstance(raw.get("reference"), dict) else {}

    base_public: dict[str, Any] = {
        "mechanic": mechanic,
        "title": title,
        "prompt": prompt,
    }
    if kp_id:
        base_public["kp_id"] = kp_id
    if kp_name:
        base_public["kp_name"] = kp_name

    if mechanic == "concept_match":
        raw_left = raw.get("left_items")
        raw_right = raw.get("right_items")
        if not isinstance(raw_left, list) or not (3 <= len(raw_left) <= 5):
            raise ValueError("concept_match requires 3 to 5 left_items.")
        if not isinstance(raw_right, list) or not (len(raw_left) <= len(raw_right) <= 6):
            raise ValueError("concept_match requires 3 to 6 right_items (>= left_items).")

        left_items: list[dict[str, str]] = []
        left_ids: set[str] = set()
        left_texts: set[str] = set()
        for entry in raw_left:
            if not isinstance(entry, dict):
                raise ValueError("Invalid left_item.")
            lid = _clean_id(entry.get("id"))
            text = _norm(entry.get("text"))[:180]
            if not lid or not text or lid in left_ids or text.casefold() in left_texts:
                raise ValueError("Duplicate or invalid left_items.")
            left_ids.add(lid)
            left_texts.add(text.casefold())
            left_items.append({"id": lid, "text": text})

        right_items: list[dict[str, str]] = []
        right_ids: set[str] = set()
        right_texts: set[str] = set()
        for entry in raw_right:
            if not isinstance(entry, dict):
                raise ValueError("Invalid right_item.")
            rid = _clean_id(entry.get("id"))
            text = _norm(entry.get("text"))[:180]
            if not rid or not text or rid in right_ids or text.casefold() in right_texts:
                raise ValueError("Duplicate or invalid right_items.")
            right_ids.add(rid)
            right_texts.add(text.casefold())
            right_items.append({"id": rid, "text": text})

        raw_pairs = ref_raw.get("pairs")
        if not isinstance(raw_pairs, dict) or set(raw_pairs.keys()) != left_ids:
            raise ValueError("concept_match reference.pairs must map every left_id.")
        pairs: dict[str, str] = {}
        used_targets: set[str] = set()
        for lid in [item["id"] for item in left_items]:
            target = _clean_id(raw_pairs.get(lid))
            if not target or target not in right_ids or target in used_targets:
                raise ValueError("concept_match pairs must be injective into right_items.")
            used_targets.add(target)
            pairs[lid] = target

        aligned_targets = [pairs[item["id"]] for item in left_items]
        shuffled_right = _deterministic_shuffle(right_items, f"match:{title}:{prompt}")
        if [item["id"] for item in shuffled_right[: len(left_items)]] == aligned_targets and len(shuffled_right) >= 2:
            shuffled_right = [*shuffled_right[1:], shuffled_right[0]]

        public_spec = {**base_public, "left_items": left_items, "right_items": shuffled_right}
        private_ref: dict[str, Any] = {"pairs": pairs}
        if explanation:
            private_ref["explanation"] = explanation
        if isinstance(ref_raw.get("bank_refs"), list):
            private_ref["bank_refs"] = [str(x) for x in ref_raw["bank_refs"] if x]
        return public_spec, private_ref

    if mechanic == "sequence_order":
        raw_steps = raw.get("steps")
        if not isinstance(raw_steps, list) or not (3 <= len(raw_steps) <= 6):
            raise ValueError("sequence_order requires 3 to 6 steps.")
        steps_by_id: dict[str, dict[str, str]] = {}
        step_texts: set[str] = set()
        steps: list[dict[str, str]] = []
        for entry in raw_steps:
            if not isinstance(entry, dict):
                raise ValueError("Invalid step entry.")
            sid = _clean_id(entry.get("id"))
            text = _norm(entry.get("text"))[:200]
            if not sid or not text or sid in steps_by_id or text.casefold() in step_texts:
                raise ValueError("Duplicate or invalid sequence_order steps.")
            steps_by_id[sid] = {"id": sid, "text": text}
            step_texts.add(text.casefold())
            steps.append(steps_by_id[sid])

        raw_order = ref_raw.get("ordered_ids")
        if not isinstance(raw_order, list) or len(raw_order) != len(steps):
            raise ValueError("sequence_order reference.ordered_ids must list all steps.")
        ordered_ids: list[str] = []
        for item_id in raw_order:
            cid = _clean_id(item_id)
            if not cid or cid not in steps_by_id or cid in ordered_ids:
                raise ValueError("sequence_order ordered_ids must be a permutation of step IDs.")
            ordered_ids.append(cid)

        shuffled_steps = _ensure_non_identity_order(steps, ordered_ids, f"seq:{title}:{prompt}")
        public_spec = {**base_public, "steps": shuffled_steps}
        private_ref = {"ordered_ids": ordered_ids}
        if explanation:
            private_ref["explanation"] = explanation
        return public_spec, private_ref

    if mechanic == "bucket_sort":
        raw_buckets = raw.get("buckets")
        raw_cards = raw.get("cards")
        if not isinstance(raw_buckets, list) or not (2 <= len(raw_buckets) <= 4):
            raise ValueError("bucket_sort requires 2 to 4 buckets.")
        if not isinstance(raw_cards, list) or not (4 <= len(raw_cards) <= 8):
            raise ValueError("bucket_sort requires 4 to 8 cards.")

        buckets: list[dict[str, str]] = []
        bucket_ids: set[str] = set()
        bucket_labels: set[str] = set()
        for entry in raw_buckets:
            if not isinstance(entry, dict):
                raise ValueError("Invalid bucket entry.")
            bid = _clean_id(entry.get("id"))
            label = _norm(entry.get("label"))[:80]
            if not bid or not label or bid in bucket_ids or label.casefold() in bucket_labels:
                raise ValueError("Duplicate or invalid buckets.")
            bucket_ids.add(bid)
            bucket_labels.add(label.casefold())
            buckets.append({"id": bid, "label": label})

        cards: list[dict[str, str]] = []
        card_ids: set[str] = set()
        card_texts: set[str] = set()
        for entry in raw_cards:
            if not isinstance(entry, dict):
                raise ValueError("Invalid card entry.")
            cid = _clean_id(entry.get("id"))
            text = _norm(entry.get("text"))[:180]
            if not cid or not text or cid in card_ids or text.casefold() in card_texts:
                raise ValueError("Duplicate or invalid cards.")
            card_ids.add(cid)
            card_texts.add(text.casefold())
            cards.append({"id": cid, "text": text})

        raw_assign = ref_raw.get("assignments")
        if not isinstance(raw_assign, dict) or set(raw_assign.keys()) != card_ids:
            raise ValueError("bucket_sort reference.assignments must cover all cards.")
        assignments: dict[str, str] = {}
        for cid in [card["id"] for card in cards]:
            bid = _clean_id(raw_assign.get(cid))
            if not bid or bid not in bucket_ids:
                raise ValueError("Invalid bucket assignment.")
            assignments[cid] = bid

        shuffled_cards = _deterministic_shuffle(cards, f"bucket:{title}:{prompt}")
        public_spec = {**base_public, "buckets": buckets, "cards": shuffled_cards}
        private_ref = {"assignments": assignments}
        if explanation:
            private_ref["explanation"] = explanation
        return public_spec, private_ref

    if mechanic == "spot_error":
        raw_lines = raw.get("lines")
        raw_fixes = raw.get("fixes")
        if not isinstance(raw_lines, list) or not (3 <= len(raw_lines) <= 6):
            raise ValueError("spot_error requires 3 to 6 lines.")
        if not isinstance(raw_fixes, list) or not (2 <= len(raw_fixes) <= 4):
            raise ValueError("spot_error requires 2 to 4 fixes.")

        lines: list[dict[str, Any]] = []
        line_ids: set[str] = set()
        for idx, entry in enumerate(raw_lines, start=1):
            if not isinstance(entry, dict):
                raise ValueError("Invalid spot_error line.")
            lid = _clean_id(entry.get("id")) or f"L{idx}"
            text = _norm(entry.get("text"))[:220]
            if not text or lid in line_ids:
                raise ValueError("Duplicate or empty spot_error line.")
            line_ids.add(lid)
            lines.append({"id": lid, "line_no": idx, "text": text})

        fixes: list[dict[str, str]] = []
        fix_keys: set[str] = set()
        fix_texts: set[str] = set()
        for entry in raw_fixes:
            if not isinstance(entry, dict):
                raise ValueError("Invalid spot_error fix.")
            fkey = _clean_id(entry.get("key"))
            text = _norm(entry.get("text"))[:200]
            if not fkey or not text or fkey in fix_keys or text.casefold() in fix_texts:
                raise ValueError("Duplicate or invalid spot_error fixes.")
            fix_keys.add(fkey)
            fix_texts.add(text.casefold())
            fixes.append({"key": fkey, "text": text})

        err_line = _clean_id(ref_raw.get("error_line_id"))
        fix_key = _clean_id(ref_raw.get("fix_key"))
        if not err_line or err_line not in line_ids or not fix_key or fix_key not in fix_keys:
            raise ValueError("spot_error reference must identify valid error_line_id and fix_key.")

        # Anti-leak check on prompt against the winning fix option
        synthetic_choice = {
            "type": "choice",
            "stem": prompt,
            "options": fixes,
            "answer": fix_key,
        }
        if answer_leaks(prompt, build_forbidden(synthetic_choice), visible_text=prompt):
            raise ValueError("spot_error prompt leaks the repair option.")

        public_spec = {**base_public, "lines": lines, "fixes": fixes}
        private_ref = {"error_line_id": err_line, "fix_key": fix_key}
        if explanation:
            private_ref["explanation"] = explanation
        return public_spec, private_ref

    # speed_blitz
    raw_rounds = raw.get("rounds")
    if not isinstance(raw_rounds, list) or not (3 <= len(raw_rounds) <= 5):
        raise ValueError("speed_blitz requires 3 to 5 rounds.")
    time_limit = raw.get("time_limit_sec", 45)
    time_limit_sec = int(time_limit) if isinstance(time_limit, int) and 15 <= time_limit <= 180 else 45

    public_rounds: list[dict[str, Any]] = []
    answers: dict[str, str] = {}
    solutions: dict[str, str] = {}
    bank_ids: dict[str, str] = {}
    seen_round_ids: set[str] = set()
    seen_stems: set[str] = set()

    ref_answers = ref_raw.get("answers") if isinstance(ref_raw.get("answers"), dict) else {}
    ref_solutions = ref_raw.get("solutions") if isinstance(ref_raw.get("solutions"), dict) else {}
    ref_banks = ref_raw.get("bank_ids") if isinstance(ref_raw.get("bank_ids"), dict) else {}

    for idx, entry in enumerate(raw_rounds, start=1):
        if not isinstance(entry, dict):
            raise ValueError("Invalid speed_blitz round.")
        rid = _clean_id(entry.get("id")) or f"Q{idx}"
        if rid in seen_round_ids:
            raise ValueError("Duplicate speed_blitz round ID.")
        seen_round_ids.add(rid)
        stem = _norm(entry.get("stem"))[:320]
        if not stem or stem.casefold() in seen_stems:
            raise ValueError("Empty or duplicate speed_blitz stem.")
        seen_stems.add(stem.casefold())

        raw_opts = entry.get("options")
        if not isinstance(raw_opts, list) or not (2 <= len(raw_opts) <= 6):
            raise ValueError("Each speed_blitz round requires 2 to 6 options.")
        options: list[dict[str, str]] = []
        opt_keys: dict[str, str] = {}
        for opt in raw_opts:
            if not isinstance(opt, dict):
                raise ValueError("Invalid option object.")
            okey = _clean_id(opt.get("key"))
            otext = _norm(opt.get("text"))[:180]
            if not okey or not otext or okey.casefold() in opt_keys:
                raise ValueError("Invalid or duplicate option key.")
            opt_keys[okey.casefold()] = okey
            options.append({"key": okey, "text": otext})

        raw_ans = entry.get("answer") if "answer" in entry else ref_answers.get(rid)
        ans_key = opt_keys.get(_norm(raw_ans).casefold())
        if not ans_key:
            raise ValueError(f"Round {rid} has invalid answer key.")
        sol = _norm(entry.get("solution") or ref_solutions.get(rid) or "")[:360]
        item_id = _clean_id(entry.get("item_id") or entry.get("bank_id") or ref_banks.get(rid)) or rid

        public_rounds.append({
            "id": rid,
            "item_id": item_id,
            "stem": stem,
            "options": options,
        })
        answers[rid] = ans_key
        if sol:
            solutions[rid] = sol
        if entry.get("bank_id") or ref_banks.get(rid):
            bank_ids[rid] = str(entry.get("bank_id") or ref_banks[rid])

    public_spec = {
        **base_public,
        "time_limit_sec": time_limit_sec,
        "rounds": public_rounds,
    }
    private_ref = {
        "answers": answers,
        "solutions": solutions,
        "bank_ids": bank_ids,
    }
    if explanation:
        private_ref["explanation"] = explanation
    return public_spec, private_ref


def _parse_generated_minigame(raw: str) -> dict[str, Any]:
    nodes = [node for node in parse_blocks(raw) if node.tag == "minigame"]
    if len(nodes) != 1 or nodes[0].children:
        raise ValueError("Expected exactly one plain <minigame> JSON block.")
    text = nodes[0].text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Parsed <minigame> must be a JSON object.")
    return parsed


def _parse_verification(raw: str) -> dict[str, Any]:
    nodes = [node for node in parse_blocks(raw) if node.tag == "verify"]
    if len(nodes) != 1:
        raise ValueError("Expected one <verify> block.")
    node = nodes[0]

    def child_text(tag: str, *, required: bool = True) -> str:
        items = node.many(tag)
        if not items:
            if required:
                raise ValueError(f"Missing <{tag}> in <verify>.")
            return ""
        if len(items) != 1:
            raise ValueError(f"Expected single <{tag}> in <verify>.")
        return items[0].text.strip()

    valid_str = child_text("valid").casefold()
    if valid_str not in {"true", "false"}:
        raise ValueError("Expected boolean in <valid>.")
    confidence = child_text("confidence").casefold()
    if confidence not in {"high", "medium", "low"}:
        raise ValueError("Invalid confidence token.")
    sol_raw = child_text("solution")
    if sol_raw.startswith("```"):
        sol_raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", sol_raw, flags=re.IGNORECASE).strip()
    solution = json.loads(sol_raw) if valid_str == "true" else {}
    if not isinstance(solution, dict):
        raise ValueError("Verification <solution> must be a JSON object.")
    return {
        "valid": valid_str == "true",
        "confidence": confidence,
        "solution": solution,
        "reason": child_text("reason", required=False)[:240],
    }


def _solution_agrees(
    mechanic: str,
    public_spec: dict[str, Any],
    private_ref: dict[str, Any],
    solved: dict[str, Any],
) -> bool:
    if mechanic == "concept_match":
        cand = solved.get("pairs")
        ref = private_ref.get("pairs") or {}
        if not isinstance(cand, dict) or len(cand) != len(ref):
            return False
        return {str(k).strip(): str(v).strip() for k, v in cand.items()} == ref

    if mechanic == "sequence_order":
        cand = solved.get("ordered_ids")
        ref = private_ref.get("ordered_ids") or []
        if not isinstance(cand, list) or len(cand) != len(ref):
            return False
        return [str(x).strip() for x in cand] == ref

    if mechanic == "bucket_sort":
        cand = solved.get("assignments")
        ref = private_ref.get("assignments") or {}
        if not isinstance(cand, dict) or len(cand) != len(ref):
            return False
        return {str(k).strip(): str(v).strip() for k, v in cand.items()} == ref

    if mechanic == "spot_error":
        line_id = str(solved.get("error_line_id") or "").strip()
        fix_key = str(solved.get("fix_key") or "").strip().casefold()
        return (
            line_id == private_ref.get("error_line_id")
            and fix_key == str(private_ref.get("fix_key") or "").casefold()
        )

    return False


class MinigameVerifier:
    """Blind independent verifier for classroom mini-games (solve-before-teach)."""

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

    async def verify(
        self,
        public_spec: dict[str, Any],
        private_ref: dict[str, Any],
    ) -> dict[str, Any]:
        mechanic = str(public_spec.get("mechanic") or "")
        if mechanic == "speed_blitz":
            return await self._verify_speed_blitz(public_spec, private_ref)

        for attempt in (1, 2):
            candidate_payload = {
                "solve_attempt": attempt,
                "public_game": public_spec,
            }
            try:
                solved = await self.gateway.complete_tagged(
                    "checker",
                    "analysis/minigame_verify",
                    {"minigame_candidate": _json_block("candidate", candidate_payload)},
                    parse=_parse_verification,
                    cache=True,
                    max_tokens=1024,
                )
            except (LLMOutputError, ValueError, json.JSONDecodeError) as exc:
                if attempt == 2:
                    return {
                        "status": "unverified",
                        "reason": f"Independent verification output invalid: {type(exc).__name__}",
                    }
                continue

            if (
                solved.get("valid") is True
                and solved.get("confidence") == "high"
                and _solution_agrees(mechanic, public_spec, private_ref, solved.get("solution") or {})
            ):
                return {
                    "status": "verified",
                    "attempt": attempt,
                    "reason": solved.get("reason") or "Independent blind solver matched reference.",
                }

        return {
            "status": "unverified",
            "reason": "Independent blind solver disagreed with reference solution.",
        }

    async def _verify_speed_blitz(
        self,
        public_spec: dict[str, Any],
        private_ref: dict[str, Any],
    ) -> dict[str, Any]:
        item_verifier = ItemVerifier(self.gateway)
        answers = private_ref.get("answers") or {}
        solutions = private_ref.get("solutions") or {}
        bank_ids = private_ref.get("bank_ids") or {}
        rounds = public_spec.get("rounds") or []
        if not rounds:
            return {"status": "unverified", "reason": "No rounds in speed_blitz."}

        for entry in rounds:
            rid = entry["id"]
            if rid in bank_ids and bank_ids[rid]:
                # Already verified in item_bank
                continue
            item_candidate = {
                "type": "choice",
                "stem": entry["stem"],
                "options": entry["options"],
                "answer": answers.get(rid),
                "solution": solutions.get(rid) or "",
            }
            ver = await item_verifier.verify(item_candidate)
            if ver.get("status") != "verified":
                return {
                    "status": "unverified",
                    "reason": f"Round {rid} failed ItemVerifier: {ver.get('reason', 'unverified')}",
                }
        return {"status": "verified", "reason": "All speed_blitz rounds passed verification."}


def _load_slide_context(
    conn: sqlite3.Connection,
    space_id: str,
    deck_id: str | None,
    slide_no: int | None,
) -> dict[str, Any] | None:
    if not deck_id or slide_no is None:
        return None
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'slide_deck_pages'",
    ).fetchone()
    if has_table is None:
        return None
    row = conn.execute(
        """SELECT title, slide_spec_json, speaker_notes, ai_script_json, kp_ids_json, check_item_ids_json
           FROM slide_deck_pages
           WHERE space_id = ? AND deck_id = ? AND slide_no = ?""",
        (space_id, deck_id, int(slide_no)),
    ).fetchone()
    if row is None:
        return None
    return {
        "deck_id": deck_id,
        "slide_no": int(slide_no),
        "title": row["title"] or "",
        "slide_spec": json.loads(row["slide_spec_json"] or "{}"),
        "speaker_notes": (row["speaker_notes"] or "")[:600],
        "ai_script": json.loads(row["ai_script_json"] or "{}"),
        "kp_ids": json.loads(row["kp_ids_json"] or "[]"),
        "check_item_ids": json.loads(row["check_item_ids_json"] or "[]"),
    }


def _load_verified_bank_items(
    conn: sqlite3.Connection,
    space_id: str,
    kp_ids: list[str],
    preferred_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not kp_ids:
        return []
    placeholders = ",".join("?" for _ in kp_ids)
    rows = conn.execute(
        f"""SELECT id, kp_id, type, difficulty, item_json
            FROM item_bank
            WHERE space_id = ? AND kp_id IN ({placeholders})
              AND verify_status = 'verified' AND reserved = 0
            ORDER BY difficulty ASC, created_at ASC, id ASC
            LIMIT 40""",
        (space_id, *kp_ids),
    ).fetchall()
    preferred_set = set(preferred_ids or [])
    items: list[dict[str, Any]] = []
    for row in rows:
        raw = json.loads(row["item_json"] or "{}")
        if not isinstance(raw, dict) or not raw.get("stem"):
            continue
        options = raw.get("options")
        if isinstance(options, dict):
            options = [{"key": str(k), "text": str(v)} for k, v in options.items()]
        entry = {
            **raw,
            "bank_id": str(row["id"]),
            "kp_id": str(row["kp_id"]),
            "type": str(row["type"]),
            "difficulty": row["difficulty"],
            "options": options if isinstance(options, list) else [],
            "_preferred": 0 if str(row["id"]) in preferred_set else 1,
        }
        items.append(entry)
    items.sort(key=lambda item: (item["_preferred"], item.get("difficulty") or 1, item["bank_id"]))
    return items


def _answer_display_text(item: dict[str, Any]) -> str | None:
    kind = item.get("type")
    ans = _norm(item.get("answer"))
    if not ans:
        return None
    if kind == "choice":
        for opt in item.get("options") or []:
            if isinstance(opt, dict) and _norm(opt.get("key")).casefold() == ans.casefold():
                return _norm(opt.get("text"))[:160]
        return None
    if kind in {"short", "numeric"}:
        return ans[:160]
    return None


def assemble_verified_bank_minigame(
    repository: Any,
    *,
    space_id: str,
    kp_id: str,
    kp_name: str,
    mechanic: MinigameMechanic,
    deck_id: str | None = None,
    slide_no: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Instant (<10ms) deterministic assembly from already-verified item_bank rows when eligible."""
    if mechanic not in {"speed_blitz", "concept_match"}:
        return None

    with repository.connection() as conn:
        slide_ctx = _load_slide_context(conn, space_id, deck_id, slide_no)
        kp_ids = [kp_id]
        preferred_ids: list[str] = []
        if slide_ctx:
            for extra_kp in slide_ctx.get("kp_ids") or []:
                if isinstance(extra_kp, str) and extra_kp and extra_kp not in kp_ids:
                    kp_ids.append(extra_kp)
            preferred_ids = [str(x) for x in (slide_ctx.get("check_item_ids") or []) if x]
        bank_items = _load_verified_bank_items(conn, space_id, kp_ids, preferred_ids)

    if mechanic == "speed_blitz":
        choice_items = [
            item for item in bank_items
            if item.get("type") == "choice" and len(item.get("options") or []) >= 2 and _norm(item.get("answer"))
        ]
        seen_stems: set[str] = set()
        picked: list[dict[str, Any]] = []
        for item in choice_items:
            stem_key = _norm(item["stem"]).casefold()
            if stem_key in seen_stems:
                continue
            seen_stems.add(stem_key)
            picked.append(item)
            if len(picked) == 5:
                break
        if len(picked) < 3:
            return None

        rounds = []
        for idx, item in enumerate(picked, start=1):
            rounds.append({
                "id": f"Q{idx}",
                "item_id": item["bank_id"],
                "bank_id": item["bank_id"],
                "stem": item["stem"],
                "options": item["options"],
                "answer": str(item["answer"]),
                "solution": _norm(item.get("solution") or ""),
            })
        title = kp_name or _msg("minigame_blitz_title", "Speed Blitz")
        prompt = _msg("minigame_blitz_prompt", "Select the accurate option for each round.")
        return validate_minigame_spec(
            {
                "mechanic": "speed_blitz",
                "title": title,
                "prompt": prompt,
                "time_limit_sec": 15 * len(rounds),
                "rounds": rounds,
            },
            kp_id=kp_id,
            kp_name=kp_name,
        )

    # concept_match from verified objective items with distinct stems and distinct answers
    pair_candidates: list[tuple[dict[str, Any], str]] = []
    seen_left: set[str] = set()
    seen_right: set[str] = set()
    distractor_pool: list[str] = []

    for item in bank_items:
        ans_text = _answer_display_text(item)
        stem_text = _norm(item.get("stem"))[:160]
        if not ans_text or not stem_text:
            continue
        if stem_text.casefold() in seen_left or ans_text.casefold() in seen_right:
            continue
        seen_left.add(stem_text.casefold())
        seen_right.add(ans_text.casefold())
        pair_candidates.append((item, ans_text))
        for opt in item.get("options") or []:
            if isinstance(opt, dict):
                otek = _norm(opt.get("text"))[:160]
                if otek and otek.casefold() not in seen_right and otek not in distractor_pool:
                    distractor_pool.append(otek)
        if len(pair_candidates) == 4:
            break

    if len(pair_candidates) < 3:
        return None

    left_items = []
    right_items = []
    pairs: dict[str, str] = {}
    bank_refs: list[str] = []
    explanations: list[str] = []
    for idx, (item, ans_text) in enumerate(pair_candidates, start=1):
        lid = f"L{idx}"
        rid = f"R{idx}"
        left_items.append({"id": lid, "text": _norm(item["stem"])[:160]})
        right_items.append({"id": rid, "text": ans_text})
        pairs[lid] = rid
        bank_refs.append(item["bank_id"])
        if item.get("solution"):
            explanations.append(_norm(item["solution"])[:140])

    for dist in distractor_pool:
        if dist.casefold() not in seen_right:
            right_items.append({"id": f"R{len(right_items) + 1}", "text": dist})
            break

    title = kp_name or _msg("minigame_match_title", "Concept Match")
    prompt = _msg("minigame_match_prompt", "Pair each prompt on the left with its matching result on the right.")
    return validate_minigame_spec(
        {
            "mechanic": "concept_match",
            "title": title,
            "prompt": prompt,
            "left_items": left_items,
            "right_items": right_items,
            "reference": {"pairs": pairs, "bank_refs": bank_refs},
            "explanation": " | ".join(explanations)[:450],
        },
        kp_id=kp_id,
        kp_name=kp_name,
    )


def _choose_mechanic(
    requested: MinigameRequestMechanic,
    *,
    recent_mechanics: list[str],
    has_blitz_bank: bool,
    has_match_bank: bool,
) -> MinigameMechanic:
    if requested != "auto":
        return requested
    used = set(recent_mechanics[-4:])
    if has_blitz_bank and "speed_blitz" not in used:
        return "speed_blitz"
    if has_match_bank and "concept_match" not in used:
        return "concept_match"
    for candidate in ("sequence_order", "bucket_sort", "spot_error", "concept_match", "speed_blitz"):
        if candidate not in used:
            return candidate  # type: ignore[return-value]
    return MECHANIC_ROTATION[len(recent_mechanics) % len(MECHANIC_ROTATION)]


def _combinatorial_option_count(mechanic: str, public_spec: dict[str, Any]) -> int:
    if mechanic == "playable_world":
        return 8
    if mechanic == "speed_blitz":
        rounds = public_spec.get("rounds") or []
        if rounds and isinstance(rounds[0], dict):
            return max(2, len(rounds[0].get("options") or []))
        return 4
    if mechanic == "spot_error":
        n_lines = max(2, len(public_spec.get("lines") or []))
        n_fixes = max(2, len(public_spec.get("fixes") or []))
        return min(24, n_lines * n_fixes)
    if mechanic == "sequence_order":
        n_steps = min(4, max(3, len(public_spec.get("steps") or [])))
        return math.factorial(n_steps)
    if mechanic == "bucket_sort":
        n_buckets = max(2, len(public_spec.get("buckets") or []))
        n_cards = min(4, max(2, len(public_spec.get("cards") or [])))
        return min(32, n_buckets ** n_cards)
    return 6


def grade_minigame(
    mechanic: MinigameMechanic,
    public_spec: dict[str, Any],
    private_ref: dict[str, Any],
    submission: dict[str, Any],
    *,
    round_index: int | None = None,
    prior_state: dict[str, Any] | None = None,
    dont_know: bool = False,
) -> dict[str, Any]:
    """Pure deterministic grading of a mini-game submission (zero LLM calls, zero eval)."""
    state = dict(prior_state or {})
    streak = int(state.get("streak", 0) or 0)
    combo_max = int(state.get("combo_max", 0) or 0)

    if mechanic == "playable_world":
        beats = public_spec.get("beats") or []
        total_beats = max(1, len(beats))
        expected_seed = int(public_spec.get("seed", 0))
        if dont_know:
            telemetry_in = submission.get("telemetry") if isinstance(submission.get("telemetry"), dict) else {}
            return {
                "verdict": "dont_know",
                "completed": True,
                "hits": 0,
                "total": total_beats,
                "part_outcomes": {f"beat_{i}": "incorrect" for i in range(total_beats)},
                "score": 0,
                "streak": 0,
                "combo_max": combo_max,
                "current_round": total_beats,
                "total_rounds": total_beats,
                "avatar_oneshot": "comfort",
                "violated_rules": dict(telemetry_in.get("violated_rules") or {}),
                "followed_rules": dict(telemetry_in.get("followed_rules") or {}),
                "last_cause": telemetry_in.get("last_cause"),
            }
        raw_seed = submission.get("seed")
        if raw_seed is not None:
            try:
                submitted_seed = int(raw_seed)
            except (TypeError, ValueError):
                raise CodedValueError("invalid_minigame_submission", "Invalid seed in playable_world submission.") from None
            if submitted_seed != expected_seed:
                raise CodedValueError("invalid_minigame_submission", "Submitted seed does not match session seed.")
        actions = submission.get("actions")
        if not isinstance(actions, list):
            raise CodedValueError("invalid_minigame_submission", "Expected action replay list for playable_world.")
        replayed = world_replay_actions(public_spec, expected_seed, actions)
        beats_done = int(replayed["beats_completed"])
        violated = dict(replayed["violated_rules"])
        followed = dict(replayed["followed_rules"])
        total_violations = sum(int(v) for v in violated.values())

        if replayed["status"] == "won":
            streak = max(streak + 1, beats_done)
            combo_max = max(combo_max, beats_done)
            penalty = min(20, total_violations * 5)
            score = max(75, 100 - penalty)
            verdict_pw: Literal["correct", "partial", "incorrect"] = "correct"
            oneshot_pw: AvatarOneShot = "celebrate" if penalty == 0 else "praise"
            completed_pw = True
        elif beats_done > 0:
            streak = 0
            score = round(100 * beats_done / total_beats)
            verdict_pw = "partial"
            oneshot_pw = "encourage"
            completed_pw = replayed["status"] == "lost"
        else:
            streak = 0
            score = round(25 * float(replayed["progress"]))
            verdict_pw = "incorrect"
            oneshot_pw = "comfort"
            completed_pw = replayed["status"] == "lost"

        return {
            "verdict": verdict_pw,
            "completed": completed_pw,
            "hits": beats_done,
            "total": total_beats,
            "part_outcomes": replayed["beat_outcomes"],
            "score": score,
            "streak": streak,
            "combo_max": combo_max,
            "current_round": beats_done,
            "total_rounds": total_beats,
            "avatar_oneshot": oneshot_pw,
            "violated_rules": violated,
            "followed_rules": followed,
            "last_cause": replayed.get("last_cause"),
            "cause_rule_id": replayed.get("cause_rule_id"),
            "observe_text": replayed.get("observe_text"),
            "final_hash": replayed.get("final_hash"),
            "invalid_actions": int(replayed.get("invalid_actions", 0)),
        }

    if mechanic == "speed_blitz":
        rounds = public_spec.get("rounds") or []
        total_rounds = max(1, len(rounds))
        answers = private_ref.get("answers") or {}
        round_results: dict[str, dict[str, Any]] = dict(state.get("round_results") or {})

        if dont_know:
            for r in rounds:
                rid = r["id"]
                if rid not in round_results:
                    round_results[rid] = {"choice": None, "correct": False}
            hits = sum(1 for v in round_results.values() if v.get("correct"))
            part_outcomes = {
                rid: ("correct" if info.get("correct") else "incorrect")
                for rid, info in round_results.items()
            }
            score = round(100 * hits / total_rounds)
            return {
                "verdict": "dont_know",
                "completed": True,
                "hits": hits,
                "total": total_rounds,
                "part_outcomes": part_outcomes,
                "score": score,
                "streak": 0,
                "combo_max": combo_max,
                "current_round": total_rounds,
                "total_rounds": total_rounds,
                "round_results": round_results,
                "avatar_oneshot": "comfort",
            }

        # Batch answers map OR single sequential round submission
        batch = submission.get("answers")
        if isinstance(batch, dict):
            if round_results:
                raise CodedValueError(
                    "invalid_round_index",
                    "Cannot submit batch answers after per-round progression started.",
                )
            streak = 0
            for r in rounds:
                rid = r["id"]
                picked = _norm(batch.get(rid)).casefold()
                expected = _norm(answers.get(rid)).casefold()
                ok = bool(picked) and picked == expected
                round_results[rid] = {"choice": batch.get(rid), "correct": ok}
                if ok:
                    streak += 1
                    combo_max = max(combo_max, streak)
                else:
                    streak = 0
            hits = sum(1 for v in round_results.values() if v.get("correct"))
            part_outcomes = {
                rid: ("correct" if info.get("correct") else "incorrect")
                for rid, info in round_results.items()
            }
            verdict = (
                "correct" if hits == total_rounds
                else ("partial" if hits * 2 >= total_rounds and hits > 0 else "incorrect")
            )
            base_score = round(100 * hits / total_rounds)
            bonus = min(20, combo_max * 4) if verdict == "correct" else 0
            score = min(100, base_score + bonus)
            oneshot: AvatarOneShot = (
                "celebrate" if verdict == "correct" and combo_max >= 3
                else "praise" if verdict == "correct"
                else "encourage" if verdict == "partial"
                else "comfort"
            )
            return {
                "verdict": verdict,
                "completed": True,
                "hits": hits,
                "total": total_rounds,
                "part_outcomes": part_outcomes,
                "score": score,
                "streak": streak,
                "combo_max": combo_max,
                "current_round": total_rounds,
                "total_rounds": total_rounds,
                "round_results": round_results,
                "avatar_oneshot": oneshot,
            }

        expected_idx = int(state.get("current_round", 0) or 0)
        if not (0 <= expected_idx < total_rounds):
            raise CodedValueError("invalid_round_index", "Speed blitz round index is out of range.")
        if round_index is not None and round_index != expected_idx:
            raise CodedValueError(
                "invalid_round_index",
                "Speed blitz rounds must be answered sequentially.",
            )
        target_round = rounds[expected_idx]
        rid = target_round["id"]
        if rid in round_results:
            raise CodedValueError(
                "invalid_round_index",
                "Speed blitz round has already been answered.",
            )
        choice_raw = submission.get("choice") or submission.get("key") or submission.get("value")
        picked_norm = _norm(choice_raw).casefold()
        valid_keys = {_norm(opt["key"]).casefold(): opt["key"] for opt in target_round.get("options") or []}
        if picked_norm not in valid_keys:
            raise CodedValueError("invalid_minigame_submission", "Select a valid option key.")

        expected_norm = _norm(answers.get(rid)).casefold()
        is_ok = picked_norm == expected_norm
        round_results[rid] = {"choice": valid_keys[picked_norm], "correct": is_ok}
        if is_ok:
            streak += 1
            combo_max = max(combo_max, streak)
        else:
            streak = 0

        next_round = expected_idx + 1
        completed = len(round_results) >= total_rounds
        hits = sum(1 for v in round_results.values() if v.get("correct"))
        part_outcomes = {
            r_id: ("correct" if info.get("correct") else "incorrect")
            for r_id, info in round_results.items()
        }
        score = round(100 * hits / total_rounds)
        if completed:
            verdict = (
                "correct" if hits == total_rounds
                else ("partial" if hits * 2 >= total_rounds and hits > 0 else "incorrect")
            )
            oneshot = (
                "celebrate" if verdict == "correct" and combo_max >= 3
                else "praise" if verdict == "correct"
                else "encourage" if verdict == "partial"
                else "comfort"
            )
        else:
            verdict = "correct" if is_ok else "incorrect"
            oneshot = (
                "surprise" if is_ok and streak >= 3
                else "praise" if is_ok
                else "comfort"
            )

        return {
            "verdict": verdict,
            "completed": completed,
            "hits": hits,
            "total": total_rounds,
            "part_outcomes": part_outcomes,
            "score": score,
            "streak": streak,
            "combo_max": combo_max,
            "current_round": next_round,
            "total_rounds": total_rounds,
            "round_results": round_results,
            "avatar_oneshot": oneshot,
        }

    # Structural mechanics: concept_match, sequence_order, bucket_sort, spot_error
    part_outcomes: dict[str, Literal["correct", "incorrect"]] = {}
    if mechanic == "concept_match":
        expected_pairs: dict[str, str] = private_ref.get("pairs") or {}
        total = max(1, len(expected_pairs))
        if dont_know:
            part_outcomes = {lid: "incorrect" for lid in expected_pairs}
            hits = 0
        else:
            submitted_pairs = submission.get("pairs")
            if not isinstance(submitted_pairs, dict):
                raise CodedValueError("invalid_minigame_submission", "Expected pairs mapping.")
            for lid, target_rid in expected_pairs.items():
                got = _norm(submitted_pairs.get(lid))
                part_outcomes[lid] = "correct" if got == target_rid else "incorrect"
            hits = sum(1 for outcome in part_outcomes.values() if outcome == "correct")

    elif mechanic == "sequence_order":
        expected_order: list[str] = private_ref.get("ordered_ids") or []
        total = max(1, len(expected_order))
        if dont_know:
            part_outcomes = {sid: "incorrect" for sid in expected_order}
            hits = 0
        else:
            submitted_order = submission.get("ordered_ids")
            if not isinstance(submitted_order, list) or len(submitted_order) != len(expected_order):
                raise CodedValueError("invalid_minigame_submission", "Place all steps in order before submitting.")
            for idx, expected_sid in enumerate(expected_order):
                got_sid = _norm(submitted_order[idx])
                part_outcomes[expected_sid] = "correct" if got_sid == expected_sid else "incorrect"
            hits = sum(1 for outcome in part_outcomes.values() if outcome == "correct")

    elif mechanic == "bucket_sort":
        expected_assign: dict[str, str] = private_ref.get("assignments") or {}
        total = max(1, len(expected_assign))
        if dont_know:
            part_outcomes = {cid: "incorrect" for cid in expected_assign}
            hits = 0
        else:
            submitted_assign = submission.get("assignments")
            if not isinstance(submitted_assign, dict):
                raise CodedValueError("invalid_minigame_submission", "Expected card bucket assignments.")
            for cid, target_bid in expected_assign.items():
                got_bid = _norm(submitted_assign.get(cid))
                part_outcomes[cid] = "correct" if got_bid == target_bid else "incorrect"
            hits = sum(1 for outcome in part_outcomes.values() if outcome == "correct")

    else:  # spot_error
        total = 2
        expected_line = str(private_ref.get("error_line_id") or "")
        expected_fix = _norm(private_ref.get("fix_key")).casefold()
        if dont_know:
            part_outcomes = {"line": "incorrect", "fix": "incorrect"}
            hits = 0
        else:
            got_line = _norm(submission.get("error_line_id"))
            got_fix = _norm(submission.get("fix_key")).casefold()
            if not got_line or not got_fix:
                raise CodedValueError("invalid_minigame_submission", "Select both the flawed step and a repair option.")
            part_outcomes["line"] = "correct" if got_line == expected_line else "incorrect"
            part_outcomes["fix"] = "correct" if got_fix == expected_fix else "incorrect"
            hits = sum(1 for outcome in part_outcomes.values() if outcome == "correct")

    if dont_know:
        return {
            "verdict": "dont_know",
            "completed": True,
            "hits": 0,
            "total": total,
            "part_outcomes": part_outcomes,
            "score": 0,
            "streak": 0,
            "combo_max": combo_max,
            "current_round": 1,
            "total_rounds": 1,
            "avatar_oneshot": "comfort",
        }

    if hits == total:
        streak += 1
        combo_max = max(combo_max, max(streak, hits))
        verdict = "correct"
        oneshot = "celebrate" if total >= 3 else "praise"
    elif hits * 2 >= total and hits > 0:
        streak = 0
        verdict = "partial"
        oneshot = "encourage"
    else:
        streak = 0
        verdict = "incorrect"
        oneshot = "comfort"

    score = round(100 * hits / total)
    return {
        "verdict": verdict,
        "completed": verdict == "correct",
        "hits": hits,
        "total": total,
        "part_outcomes": part_outcomes,
        "score": score,
        "streak": streak,
        "combo_max": combo_max,
        "current_round": 1 if verdict == "correct" else 0,
        "total_rounds": 1,
        "avatar_oneshot": oneshot,
    }


def _compute_hint_target(
    mechanic: MinigameMechanic,
    public_spec: dict[str, Any],
    private_ref: dict[str, Any],
    submission: dict[str, Any],
) -> str | None:
    """Return one non-leaking structural hint target (e.g. a misplaced card/slot ID, never the answer)."""
    if mechanic == "concept_match":
        pairs = private_ref.get("pairs") or {}
        sub = submission.get("pairs") if isinstance(submission.get("pairs"), dict) else {}
        for lid, expected_rid in pairs.items():
            if _norm(sub.get(lid)) != expected_rid:
                return str(lid)
    elif mechanic == "sequence_order":
        ordered = private_ref.get("ordered_ids") or []
        sub_list = submission.get("ordered_ids") if isinstance(submission.get("ordered_ids"), list) else []
        for idx, expected_sid in enumerate(ordered):
            if idx >= len(sub_list) or _norm(sub_list[idx]) != expected_sid:
                return f"slot-{idx + 1}"
    elif mechanic == "bucket_sort":
        assign = private_ref.get("assignments") or {}
        sub_assign = submission.get("assignments") if isinstance(submission.get("assignments"), dict) else {}
        for cid, expected_bid in assign.items():
            if _norm(sub_assign.get(cid)) != expected_bid:
                return str(cid)
    elif mechanic == "spot_error":
        lines = public_spec.get("lines") or []
        err_id = str(private_ref.get("error_line_id") or "")
        err_idx = next((i for i, entry in enumerate(lines) if entry.get("id") == err_id), 0)
        half = "top_half" if err_idx < len(lines) / 2 else "bottom_half"
        return half
    elif mechanic == "playable_world":
        onboarding = public_spec.get("onboarding") or {}
        first_act = onboarding.get("first_action_id")
        if isinstance(first_act, str) and first_act:
            return first_act
        try:
            st0 = world_init_state(public_spec, int(public_spec.get("seed", 0)))
            acts = world_legal_actions(public_spec, st0)
            if acts:
                return str(acts[0]["id"])
        except Exception:
            pass
    return None


def _schedule_fsrs_card(conn: sqlite3.Connection, *, space_id: str, kp_id: str, lesson_id: str | None,
                        item_ref: str | None, front: str, back: str, now: datetime) -> None:
    if not front.strip() or not back.strip():
        return
    card_state, _ = _FSRS_SCHEDULER.review_card(Card(due=now), Rating.Again, review_datetime=now)
    fsrs_json = card_state.to_json()
    due_iso = card_state.due.isoformat()
    now_iso = now.isoformat()

    if item_ref:
        existing = conn.execute(
            "SELECT 1 FROM review_cards WHERE space_id = ? AND item_ref = ? AND state != 'archived'",
            (space_id, item_ref),
        ).fetchone()
        if existing is not None:
            return
        bank_exists = conn.execute(
            f"SELECT 1 FROM item_bank WHERE space_id = ? AND id = ? AND {ANSWERABLE}",
            (space_id, item_ref),
        ).fetchone()
        if bank_exists is not None:
            conn.execute(
                """INSERT INTO review_cards (
                       id, space_id, kp_id, kind, front, back, item_ref,
                       fsrs_json, due_at, state, source_lesson_id, created_at, updated_at
                   ) VALUES (?, ?, ?, 'item', ?, ?, ?, ?, ?, 'active', ?, ?, ?)""",
                (
                    str(uuid4()), space_id, kp_id, front[:500], back[:800], item_ref,
                    fsrs_json, due_iso, lesson_id, now_iso, now_iso,
                ),
            )
            return

    conn.execute(
        """INSERT INTO review_cards (
               id, space_id, kp_id, kind, front, back, item_ref,
               fsrs_json, due_at, state, source_lesson_id, created_at, updated_at
           ) VALUES (?, ?, ?, 'flashcard', ?, ?, NULL, ?, ?, 'active', ?, ?, ?)""",
        (
            str(uuid4()), space_id, kp_id, front[:500], back[:800],
            fsrs_json, due_iso, lesson_id, now_iso, now_iso,
        ),
    )


def _record_verified_mastery(
    conn: sqlite3.Connection,
    *,
    space_id: str,
    kp_id: str,
    lesson_id: str | None,
    item_ref: str,
    verdict: Literal["correct", "partial", "incorrect", "dont_know", "revealed"],
    hint_level: int,
    n_options: int,
    retry: bool,
    detail: dict[str, Any],
    now: datetime,
) -> MasteryDeltaView:
    source: Literal["lesson_check", "practice"] = "lesson_check" if lesson_id else "practice"
    current = conn.execute(
        "SELECT * FROM kp_mastery WHERE space_id = ? AND kp_id = ?",
        (space_id, kp_id),
    ).fetchone()
    enrollment = conn.execute(
        "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?",
        (space_id,),
    ).fetchone()
    setup = json.loads(enrollment["enrollment_json"]) if enrollment and enrollment["enrollment_json"] else {}
    self_level = setup.get("self_level", "never")
    if self_level not in {"never", "attended_but_lost", "basic", "strong"}:
        self_level = "never"
    before = float(current["p"]) if current else initial_mastery_probability(self_level)
    safe_hint = min(3, max(0, int(hint_level)))
    ev = Evidence(
        source=source,
        verdict=verdict,
        hint_level=safe_hint,
        item_type="choice",
        judged_by="exact",
        n_options=max(2, int(n_options)),
        retry=retry,
    )
    after = update_mastery_probability(before, ev)
    day = now.date().isoformat()
    clean = verdict == "correct" and safe_hint == 0 and not retry
    prev_clean_same_ref = clean and conn.execute(
        """SELECT 1 FROM evidence
           WHERE space_id = ? AND item_ref = ? AND verdict = 'correct' AND hint_level = 0 AND retry = 0""",
        (space_id, item_ref),
    ).fetchone()
    count = (int(current["evidence_count"]) if current else 0) + 1
    clean_count = (int(current["clean_correct_count"]) if current else 0) + int(clean and not prev_clean_same_ref)
    prev_day = current["last_clean_day"] if current else None
    clean_days = (int(current["clean_days"]) if current else 0) + int(clean and prev_day != day)
    objective_clean = bool(current and current["objective_clean"]) or clean
    taught = bool(lesson_id) or bool(current and current["taught_at"])
    status = classify_mastery(
        after,
        evidence_count=count,
        taught=taught,
        clean_correct_count=clean_count,
        clean_days=clean_days,
        objective_clean=objective_clean,
    ) or "learning"

    conn.execute(
        """INSERT INTO evidence (
               id, space_id, kp_id, lesson_id, item_ref, source, verdict, hint_level,
               item_type, n_options, judged_by, via, retry, p_before, p_after, detail_json, created_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'choice', ?, 'exact', 'control', ?, ?, ?, ?, ?)""",
        (
            str(uuid4()),
            space_id,
            kp_id,
            lesson_id,
            item_ref,
            source,
            verdict,
            safe_hint,
            max(2, int(n_options)),
            int(retry),
            before,
            after,
            json.dumps(detail, ensure_ascii=False),
            now.isoformat(),
        ),
    )
    conn.execute(
        """INSERT INTO kp_mastery (
               space_id, kp_id, p, status, evidence_count, clean_correct_count,
               clean_days, last_clean_day, objective_clean, inferred, taught_at, last_evidence_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
           ON CONFLICT(space_id, kp_id) DO UPDATE SET
               p = excluded.p,
               status = excluded.status,
               evidence_count = excluded.evidence_count,
               clean_correct_count = excluded.clean_correct_count,
               clean_days = excluded.clean_days,
               last_clean_day = excluded.last_clean_day,
               objective_clean = excluded.objective_clean,
               inferred = 0,
               taught_at = COALESCE(kp_mastery.taught_at, excluded.taught_at),
               last_evidence_at = excluded.last_evidence_at""",
        (
            space_id,
            kp_id,
            after,
            status,
            count,
            clean_count,
            clean_days,
            day if clean else prev_day,
            int(objective_clean),
            now.isoformat() if lesson_id else None,
            now.isoformat(),
        ),
    )
    return MasteryDeltaView(
        kp_id=kp_id,
        p_before=round(before, 4),
        p_after=round(after, 4),
        status=status,
    )


def _format_solution_summary(mechanic: str, public_spec: dict[str, Any], private_ref: dict[str, Any]) -> str:
    expl = _norm(private_ref.get("explanation"))
    if mechanic == "concept_match":
        left_by_id = {x["id"]: x["text"] for x in public_spec.get("left_items") or []}
        right_by_id = {x["id"]: x["text"] for x in public_spec.get("right_items") or []}
        pairs = private_ref.get("pairs") or {}
        core = " ; ".join(f"{left_by_id.get(k, k)} -> {right_by_id.get(v, v)}" for k, v in pairs.items())
    elif mechanic == "sequence_order":
        steps_by_id = {x["id"]: x["text"] for x in public_spec.get("steps") or []}
        ordered = private_ref.get("ordered_ids") or []
        core = " -> ".join(steps_by_id.get(sid, sid) for sid in ordered)
    elif mechanic == "bucket_sort":
        buckets_by_id = {x["id"]: x["label"] for x in public_spec.get("buckets") or []}
        cards_by_id = {x["id"]: x["text"] for x in public_spec.get("cards") or []}
        assign = private_ref.get("assignments") or {}
        core = " ; ".join(f"{cards_by_id.get(c, c)}: {buckets_by_id.get(b, b)}" for c, b in assign.items())
    elif mechanic == "spot_error":
        fix_key = private_ref.get("fix_key")
        fixes_by_key = {x["key"]: x["text"] for x in public_spec.get("fixes") or []}
        core = f"{private_ref.get('error_line_id')}: {fixes_by_key.get(fix_key, fix_key)}"
    elif mechanic == "playable_world":
        rules = public_spec.get("knowledge_rules") or private_ref.get("knowledge_rules") or []
        core = " ; ".join(
            f"{r.get('id')}: {r.get('statement')} (Trap: {r.get('misconception')})"
            for r in rules
            if isinstance(r, dict)
        )
    else:
        answers = private_ref.get("answers") or {}
        core = ", ".join(f"{k}:{v}" for k, v in answers.items())
    if expl and core:
        return f"{core}\n{expl}"
    return core or expl


def _session_to_view(
    row: dict[str, Any],
    *,
    kp_name: str = "",
    board_event_seq: int | None = None,
) -> MinigameSessionView:
    state = row.get("state") or {}
    public_spec = dict(row.get("public_spec") or {})
    private_ref = row.get("private_ref") or {}
    mechanic = row["mechanic"]
    if mechanic == "speed_blitz":
        total_rounds = len(public_spec.get("rounds") or [])
    elif mechanic == "playable_world":
        total_rounds = len(public_spec.get("beats") or [])
    else:
        total_rounds = 1
    completed = row["status"] == "completed"
    public_spec["game_id"] = row["id"]
    if kp_name and not public_spec.get("kp_name"):
        public_spec["kp_name"] = kp_name
    revealed = {k: v for k, v in private_ref.items() if k != "bank_refs"} if completed else None
    explanation = _norm(private_ref.get("explanation")) or None if completed else None
    return MinigameSessionView(
        id=row["id"],
        course_id=row["space_id"],
        lesson_id=row.get("lesson_id"),
        kp_id=row["kp_id"],
        kp_name=kp_name or str(public_spec.get("kp_name") or ""),
        deck_id=row.get("deck_id"),
        slide_no=row.get("slide_no"),
        mechanic=mechanic,
        verify_status=row["verify_status"],
        status=row["status"],
        public_spec=public_spec,
        score=int(row.get("score", 0) or 0),
        max_score=int(row.get("max_score", 100) or 100),
        streak=int(state.get("streak", 0) or 0),
        combo_max=int(row.get("combo_max", 0) or 0),
        attempts=int(state.get("attempts", 0) or 0),
        hint_level=int(state.get("hint_level", 0) or 0),
        current_round=int(state.get("current_round", 0) or 0),
        total_rounds=max(1, total_rounds),
        verdict=row.get("verdict"),
        revealed_solution=revealed,
        explanation=explanation,
        board_event_seq=board_event_seq,
    )


class MinigameEngine:
    """Subject-agnostic classroom mini-game generator, independent verifier, and deterministic grader."""

    def __init__(self, repository: Any, gateway: LLMGateway) -> None:
        self.repository = repository
        self.gateway = gateway

    def _resolve_target_kp(
        self,
        space_id: str,
        *,
        kp_id: str | None = None,
        lesson_id: str | None = None,
        deck_id: str | None = None,
        slide_no: int | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, list[str]]:
        with self.repository.connection() as conn:
            ensure_minigame_table(conn)
            space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
            if space is None:
                raise ResourceNotFoundError("Course not found.", code="course_not_found")

            lesson: dict[str, Any] | None = None
            if lesson_id is not None:
                lesson = self.repository.get_lesson(space_id, lesson_id)
                if lesson is None:
                    raise ResourceNotFoundError("Classroom not found.", code="lesson_not_found")
                if lesson.get("status") in {"done", "abandoned"}:
                    raise CodedValueError(
                        "lesson_ended",
                        "Cannot launch a mini-game in an ended classroom.",
                        status_code=409,
                    )

            if deck_id is not None:
                has_decks_table = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'slide_decks'",
                ).fetchone()
                if has_decks_table is None:
                    raise ResourceNotFoundError("Slide deck not found.", code="deck_not_found")
                deck_row = conn.execute(
                    "SELECT 1 FROM slide_decks WHERE space_id = ? AND id = ?",
                    (space_id, deck_id),
                ).fetchone()
                if deck_row is None:
                    raise ResourceNotFoundError("Slide deck not found.", code="deck_not_found")

            slide_ctx = _load_slide_context(conn, space_id, deck_id, slide_no)
            if deck_id is not None and slide_no is not None and slide_ctx is None:
                raise ResourceNotFoundError("Slide page not found.", code="slide_not_found")

            resolved_kp_id = kp_id

            if not resolved_kp_id and slide_ctx:
                slide_kps = [str(x) for x in (slide_ctx.get("kp_ids") or []) if x]
                if slide_kps:
                    resolved_kp_id = slide_kps[0]

            if not resolved_kp_id and lesson is not None:
                saved_plan = self.repository.get_lesson_plan(
                    space_id, lesson["plan_item_id"], lesson_plan_id=lesson.get("lesson_plan_id"),
                )
                segments = ((saved_plan or {}).get("plan") or {}).get("segments") or []
                seg_idx = int((lesson.get("state") or {}).get("seg_idx", 0) or 0)
                if segments:
                    clamped = max(0, min(len(segments) - 1, seg_idx))
                    seg_kp = segments[clamped].get("kp_id")
                    if isinstance(seg_kp, str) and seg_kp:
                        resolved_kp_id = seg_kp

            if not resolved_kp_id:
                first_kp = conn.execute(
                    """SELECT id FROM knowledge_points
                       WHERE space_id = ? AND status = 'active'
                       ORDER BY ord ASC, id ASC LIMIT 1""",
                    (space_id,),
                ).fetchone()
                if first_kp is not None:
                    resolved_kp_id = str(first_kp["id"])

            if not resolved_kp_id:
                raise CodedValueError("knowledge_point_unavailable", "No active knowledge point available in course.")

            point = conn.execute(
                """SELECT id, name, kind, summary, formula, must_know_json, pitfalls_json
                   FROM knowledge_points
                   WHERE space_id = ? AND id = ? AND status = 'active'""",
                (space_id, resolved_kp_id),
            ).fetchone()
            if point is None:
                raise ResourceNotFoundError("Knowledge point not found.", code="knowledge_point_not_found")

            recent_rows = conn.execute(
                """SELECT mechanic FROM minigame_sessions
                   WHERE space_id = ? AND (? IS NULL OR lesson_id = ?)
                   ORDER BY created_at DESC, rowid DESC LIMIT 6""",
                (space_id, lesson_id, lesson_id),
            ).fetchall()
            recent_mechanics = [str(r["mechanic"]) for r in reversed(recent_rows)]

        kp_dict = {
            "id": str(point["id"]),
            "name": str(point["name"] or ""),
            "kind": str(point["kind"] or ""),
            "summary": str(point["summary"] or ""),
            "formula": str(point["formula"] or ""),
            "must_know": json.loads(point["must_know_json"] or "[]"),
            "pitfalls": json.loads(point["pitfalls_json"] or "[]"),
        }
        return kp_dict, slide_ctx, recent_mechanics

    async def launch(
        self,
        space_id: str,
        *,
        kp_id: str | None = None,
        mechanic: MinigameRequestMechanic = "auto",
        lesson_id: str | None = None,
        deck_id: str | None = None,
        slide_no: int | None = None,
        slide_index: int | None = None,
        inspiration: str | None = None,
        archetype: WorldArchetype | None = None,
        style_pack: StylePackId | None = None,
        difficulty_tier: int | None = None,
    ) -> MinigameSessionView:
        resolved_slide_no = slide_no if slide_no is not None else (slide_index + 1 if slide_index is not None else None)
        kp_info, slide_ctx, recent_mechanics = await asyncio.to_thread(
            self._resolve_target_kp,
            space_id,
            kp_id=kp_id,
            lesson_id=lesson_id,
            deck_id=deck_id,
            slide_no=resolved_slide_no,
        )
        target_kp_id = kp_info["id"]
        kp_name = kp_info["name"]

        wants_world = (
            mechanic == "playable_world"
            or (
                mechanic == "auto"
                and (
                    archetype is not None
                    or style_pack is not None
                    or (isinstance(inspiration, str) and bool(inspiration.strip()))
                )
            )
        )

        if wants_world:
            chosen_mechanic: MinigameMechanic = "playable_world"
            chunks = await asyncio.to_thread(
                retrieve_for_kp, self.repository, space_id=space_id, kp_id=target_kp_id, k=4,
            )
            excerpts = [
                {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content[:1200]}
                for chunk in chunks
            ]
            assembled = await build_playable_world(
                self.gateway,
                kp_info=kp_info,
                slide_ctx=slide_ctx,
                excerpts=excerpts,
                inspiration=inspiration,
                archetype=archetype,
                style_pack=style_pack,
                difficulty_tier=difficulty_tier,
            )
        else:
            blitz_candidate = await asyncio.to_thread(
                assemble_verified_bank_minigame,
                self.repository,
                space_id=space_id,
                kp_id=target_kp_id,
                kp_name=kp_name,
                mechanic="speed_blitz",
                deck_id=deck_id,
                slide_no=resolved_slide_no,
            )
            match_candidate = await asyncio.to_thread(
                assemble_verified_bank_minigame,
                self.repository,
                space_id=space_id,
                kp_id=target_kp_id,
                kp_name=kp_name,
                mechanic="concept_match",
                deck_id=deck_id,
                slide_no=resolved_slide_no,
            )

            chosen_mechanic = _choose_mechanic(
                mechanic,
                recent_mechanics=recent_mechanics,
                has_blitz_bank=blitz_candidate is not None,
                has_match_bank=match_candidate is not None,
            )

            assembled_opt: tuple[dict[str, Any], dict[str, Any]] | None = None
            if chosen_mechanic == "speed_blitz" and blitz_candidate is not None:
                assembled_opt = blitz_candidate
            elif chosen_mechanic == "concept_match" and match_candidate is not None:
                assembled_opt = match_candidate

            if assembled_opt is None:
                assembled_opt = await self._generate_and_verify(
                    space_id=space_id,
                    kp_info=kp_info,
                    mechanic=chosen_mechanic,
                    slide_ctx=slide_ctx,
                )
            assembled = assembled_opt

        public_spec, private_ref = assembled
        game_id = f"mg_{uuid4().hex[:16]}"
        public_spec["game_id"] = game_id
        saved = await asyncio.to_thread(
            save_minigame_session,
            self.repository,
            game_id=game_id,
            space_id=space_id,
            kp_id=target_kp_id,
            mechanic=chosen_mechanic,
            verify_status="verified",
            public_spec=public_spec,
            private_ref=private_ref,
            lesson_id=lesson_id,
            deck_id=deck_id,
            slide_no=resolved_slide_no,
            state={"streak": 0, "attempts": 0, "hint_level": 0, "current_round": 0, "evidence_recorded": False},
            max_score=100,
        )
        return _session_to_view(saved, kp_name=kp_name)

    async def remix(
        self,
        game_id: str,
        request: MinigameRemixRequest,
    ) -> MinigameSessionView:
        space_id = await asyncio.to_thread(locate_minigame_space, self.repository, game_id)
        if space_id is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        parent = await asyncio.to_thread(load_minigame_session, self.repository, space_id, game_id)
        if parent is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")

        kp_info, _, _ = await asyncio.to_thread(
            self._resolve_target_kp,
            space_id,
            kp_id=parent["kp_id"],
            lesson_id=None,
            deck_id=None,
            slide_no=None,
        )
        chunks = await asyncio.to_thread(
            retrieve_for_kp, self.repository, space_id=space_id, kp_id=kp_info["id"], k=4,
        )
        excerpts = [
            {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content[:1200]}
            for chunk in chunks
        ]
        parent_state = parent.get("state") or {}
        telemetry_state = parent_state.get("telemetry") if isinstance(parent_state.get("telemetry"), dict) else {}
        violated_rules: dict[str, int] = {}
        for src in (parent_state.get("violated_rules"), telemetry_state.get("violated_rules")):
            if isinstance(src, dict):
                for rk, rv in src.items():
                    try:
                        violated_rules[str(rk)] = max(violated_rules.get(str(rk), 0), int(rv))
                    except (TypeError, ValueError):
                        pass

        public_spec, private_ref = await remix_playable_world(
            self.gateway,
            parent_game_id=game_id,
            parent_spec=parent.get("public_spec") or {},
            kp_info=kp_info,
            instruction=request.instruction,
            archetype=request.archetype,
            style_pack=request.style_pack,
            difficulty_delta=request.difficulty_delta,
            focus_violated_rules=request.focus_violated_rules,
            violated_rules=violated_rules,
            excerpts=excerpts,
        )
        new_game_id = f"mg_{uuid4().hex[:16]}"
        public_spec["game_id"] = new_game_id
        saved = await asyncio.to_thread(
            save_minigame_session,
            self.repository,
            game_id=new_game_id,
            space_id=space_id,
            kp_id=parent["kp_id"],
            mechanic="playable_world",
            verify_status="verified",
            public_spec=public_spec,
            private_ref=private_ref,
            lesson_id=parent.get("lesson_id"),
            deck_id=parent.get("deck_id"),
            slide_no=parent.get("slide_no"),
            state={
                "streak": 0,
                "attempts": 0,
                "hint_level": 0,
                "current_round": 0,
                "evidence_recorded": False,
                "parent_game_id": game_id,
            },
            max_score=100,
        )
        return _session_to_view(saved, kp_name=kp_info["name"])

    def record_telemetry(
        self,
        game_id: str,
        request: MinigameTelemetryRequest,
        *,
        expected_space_id: str | None = None,
        expected_lesson_id: str | None = None,
    ) -> MinigameTelemetryResponse:
        space_id = expected_space_id or locate_minigame_space(self.repository, game_id)
        if space_id is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return self._record_telemetry(conn, space_id, game_id, request, expected_lesson_id=expected_lesson_id)

    def _record_telemetry(
        self,
        conn: sqlite3.Connection,
        space_id: str,
        game_id: str,
        request: MinigameTelemetryRequest,
        *,
        expected_lesson_id: str | None,
    ) -> MinigameTelemetryResponse:
        session = load_minigame_session(self.repository, space_id, game_id, transaction=conn)
        if session is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        if expected_lesson_id is not None and session.get("lesson_id") != expected_lesson_id:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")

        if session["status"] != "active":
            return MinigameTelemetryResponse(ok=True)

        public_spec = session.get("public_spec") or {}
        state = dict(session.get("state") or {})

        violated_rule_id: str | None = None
        for tag in request.action_tags:
            if isinstance(tag, str) and tag.endswith(":violate"):
                violated_rule_id = tag.split(":", 1)[0]
                break
        if violated_rule_id is None and request.cause_rule_id and request.last_cause:
            violated_rule_id = request.cause_rule_id

        nudge: MinigameCoachingNudge | None = None
        if violated_rule_id:
            rules = public_spec.get("knowledge_rules") or []
            matched = next(
                (r for r in rules if isinstance(r, dict) and str(r.get("id")) == violated_rule_id),
                None,
            )
            if matched is not None:
                nudge = MinigameCoachingNudge(
                    rule_id=str(matched["id"]),
                    statement=str(matched.get("statement") or ""),
                    misconception=str(matched.get("misconception") or ""),
                    visible_consequence=str(matched.get("visible_consequence") or ""),
                )

        telemetry_record: dict[str, Any] = {
            "beat_index": int(request.beat_index),
            "step": int(request.step),
            "status": str(request.status),
            "progress": float(request.progress),
            "action_tags": list(request.action_tags[:8]),
            "last_cause": request.last_cause,
            "cause_rule_id": request.cause_rule_id or violated_rule_id,
            "violated_rules": {str(k): int(v) for k, v in request.violated_rules.items()},
            "followed_rules": {str(k): int(v) for k, v in request.followed_rules.items()},
            "observe_text": request.observe_text,
            "updated_at": utcnow().isoformat(),
        }
        if nudge is not None:
            telemetry_record["coaching_nudge"] = nudge.model_dump()
        state["telemetry"] = telemetry_record
        if telemetry_record["violated_rules"]:
            state["violated_rules"] = telemetry_record["violated_rules"]

        persist_minigame_update(
            self.repository,
            space_id,
            game_id,
            state=state,
            status=session["status"],
            score=int(session.get("score", 0) or 0),
            max_score=int(session.get("max_score", 100) or 100),
            combo_max=int(session.get("combo_max", 0) or 0),
            verdict=session.get("verdict"),
            transaction=conn,
        )
        return MinigameTelemetryResponse(ok=True, coaching_nudge=nudge)

    async def _generate_and_verify(
        self,
        *,
        space_id: str,
        kp_info: dict[str, Any],
        mechanic: MinigameMechanic,
        slide_ctx: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        chunks = await asyncio.to_thread(
            retrieve_for_kp, self.repository, space_id=space_id, kp_id=kp_info["id"], k=5,
        )
        excerpts = [
            {"material_id": chunk.material_id, "page": chunk.page_no, "content": chunk.content[:1400]}
            for chunk in chunks
        ]
        context_payload: dict[str, Any] = {
            "requested_mechanic": mechanic,
            "knowledge_point": kp_info,
            "sources": excerpts,
        }
        if slide_ctx is not None:
            context_payload["slide_card"] = {
                "slide_no": slide_ctx["slide_no"],
                "title": slide_ctx["title"],
                "slide_spec": slide_ctx["slide_spec"],
                "speaker_notes": slide_ctx["speaker_notes"],
            }

        verifier = MinigameVerifier(self.gateway)
        last_reason = "Mini-game verification did not converge."
        for attempt in range(2):
            payload = (
                {**context_payload, "previous_rejection": last_reason}
                if attempt > 0
                else context_payload
            )
            try:
                raw = await self.gateway.complete_tagged(
                    "analysis",
                    "analysis/minigame_generate",
                    {"minigame_context": _json_block("minigame_request", payload)},
                    parse=_parse_generated_minigame,
                    cache=False,
                    max_tokens=3072,
                )
                raw["mechanic"] = mechanic
                public_spec, private_ref = validate_minigame_spec(
                    raw, kp_id=kp_info["id"], kp_name=kp_info["name"],
                )
                verification = await verifier.verify(public_spec, private_ref)
                if verification.get("status") == "verified":
                    return public_spec, private_ref
                last_reason = str(verification.get("reason") or "Failed independent verification.")
            except (LLMOutputError, ValueError, json.JSONDecodeError) as exc:
                last_reason = str(exc)[:220]

        raise CodedValueError(
            "minigame_verification_failed",
            f"Generated mini-game did not pass independent verification: {last_reason}",
        )

    def get_view(self, game_id: str) -> MinigameSessionView:
        space_id = locate_minigame_space(self.repository, game_id)
        if space_id is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        row = load_minigame_session(self.repository, space_id, game_id)
        if row is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        kp_names = self.repository.kp_names_by_id(space_id, [row["kp_id"]])
        return _session_to_view(row, kp_name=kp_names.get(row["kp_id"], ""))

    def submit(
        self,
        game_id: str,
        request: MinigameSubmitRequest,
        *,
        expected_space_id: str | None = None,
        expected_lesson_id: str | None = None,
        now: datetime | None = None,
    ) -> MinigameGradeResult:
        now_dt = now or utcnow()
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)

        space_id = expected_space_id or locate_minigame_space(self.repository, game_id)
        if space_id is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        # Read the session under the same write lock as its evidence, rewards, and final state.
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return self._grade_session(conn, space_id, game_id, request, expected_lesson_id, now_dt)

    def _grade_session(
        self,
        conn: sqlite3.Connection,
        space_id: str,
        game_id: str,
        request: MinigameSubmitRequest,
        expected_lesson_id: str | None,
        now_dt: datetime,
    ) -> MinigameGradeResult:
        session = load_minigame_session(self.repository, space_id, game_id, transaction=conn)
        if session is None:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        if expected_lesson_id is not None and session.get("lesson_id") != expected_lesson_id:
            raise ResourceNotFoundError("Mini-game session not found.", code="minigame_not_found")
        if session["verify_status"] != "verified":
            raise CodedValueError("minigame_unverified", "Unverified mini-game cannot be graded.")

        mechanic: MinigameMechanic = session["mechanic"]
        public_spec = session["public_spec"]
        private_ref = session["private_ref"]
        state = dict(session.get("state") or {})
        if mechanic == "speed_blitz":
            total_rounds = len(public_spec.get("rounds") or [])
        elif mechanic == "playable_world":
            total_rounds = max(1, len(public_spec.get("beats") or []))
        else:
            total_rounds = 1

        effective_submission = (
            request.submission
            if request.submission
            else (request.payload if isinstance(request.payload, dict) else {})
        )
        effective_dont_know = bool(request.dont_know or request.gave_up)
        if request.hints_used is not None and request.hints_used > int(state.get("hint_level", 0) or 0):
            state["hint_level"] = min(3, int(request.hints_used))

        if session["status"] == "completed":
            revealed = {k: v for k, v in private_ref.items() if k != "bank_refs"}
            return MinigameGradeResult(
                game_id=game_id,
                mechanic=mechanic,
                status="completed",
                verdict=session.get("verdict") or "correct",
                hits=total_rounds if session.get("verdict") == "correct" else 0,
                total=total_rounds,
                part_outcomes={},
                score=int(session.get("score", 0) or 0),
                max_score=int(session.get("max_score", 100) or 100),
                streak=int(state.get("streak", 0) or 0),
                combo_max=int(session.get("combo_max", 0) or 0),
                attempts=int(state.get("attempts", 0) or 0),
                hint_level=int(state.get("hint_level", 0) or 0),
                current_round=int(state.get("current_round", total_rounds) or total_rounds),
                total_rounds=total_rounds,
                avatar_oneshot="praise" if session.get("verdict") == "correct" else "encourage",
                revealed_solution=revealed,
                explanation=_norm(private_ref.get("explanation")) or None,
            )

        # Handle non-leaking structural hint request
        if request.hint_request:
            cur_hint = int(state.get("hint_level", 0) or 0)
            next_hint = min(2, cur_hint + 1)
            state["hint_level"] = next_hint
            hint_target = _compute_hint_target(mechanic, public_spec, private_ref, request.submission)
            persist_minigame_update(
                self.repository,
                space_id,
                game_id,
                state=state,
                status="active",
                score=int(session.get("score", 0) or 0),
                max_score=int(session.get("max_score", 100) or 100),
                combo_max=int(session.get("combo_max", 0) or 0),
                verdict=session.get("verdict"),
                transaction=conn,
            )
            return MinigameGradeResult(
                game_id=game_id,
                mechanic=mechanic,
                status="active",
                verdict="hint",
                hits=0,
                total=total_rounds,
                part_outcomes={},
                score=int(session.get("score", 0) or 0),
                max_score=int(session.get("max_score", 100) or 100),
                streak=int(state.get("streak", 0) or 0),
                combo_max=int(session.get("combo_max", 0) or 0),
                attempts=int(state.get("attempts", 0) or 0),
                hint_level=next_hint,
                hint_target_id=hint_target,
                current_round=int(state.get("current_round", 0) or 0),
                total_rounds=total_rounds,
                avatar_oneshot="hint",
                instant_ack_text=_msg("minigame_ack_hint", ""),
            )

        graded = grade_minigame(
            mechanic,
            public_spec,
            private_ref,
            effective_submission,
            round_index=request.round_index,
            prior_state=state,
            dont_know=effective_dont_know,
        )
        attempts = int(state.get("attempts", 0) or 0) + (1 if mechanic != "speed_blitz" or graded["completed"] else 0)
        hint_level = int(state.get("hint_level", 0) or 0)
        state["attempts"] = attempts
        state["streak"] = graded["streak"]
        state["combo_max"] = graded["combo_max"]
        state["current_round"] = graded["current_round"]
        if "round_results" in graded:
            state["round_results"] = graded["round_results"]
        if mechanic == "playable_world":
            if isinstance(graded.get("violated_rules"), dict):
                state["violated_rules"] = graded["violated_rules"]
            state["telemetry"] = {
                **(state.get("telemetry") if isinstance(state.get("telemetry"), dict) else {}),
                "violated_rules": graded.get("violated_rules") or {},
                "followed_rules": graded.get("followed_rules") or {},
                "last_cause": graded.get("last_cause"),
                "cause_rule_id": graded.get("cause_rule_id"),
                "observe_text": graded.get("observe_text") or "",
                "final_hash": graded.get("final_hash"),
                "status": "won" if graded["verdict"] == "correct" else "lost",
            }

        completed = bool(
            graded["completed"]
            or request.finalize
            or effective_dont_know
            or (mechanic != "speed_blitz" and attempts >= 3)
        )
        if mechanic == "speed_blitz" and completed and not graded["completed"]:
            round_results_fill = dict(state.get("round_results") or {})
            all_rounds = public_spec.get("rounds") or []
            total_r = max(1, len(all_rounds))
            for r_spec in all_rounds:
                rid = r_spec["id"]
                if rid not in round_results_fill:
                    round_results_fill[rid] = {"choice": None, "correct": False}
            state["round_results"] = round_results_fill
            state["current_round"] = total_r
            graded["round_results"] = round_results_fill
            graded["current_round"] = total_r
            hits_fill = sum(1 for v in round_results_fill.values() if v.get("correct"))
            graded["hits"] = hits_fill
            graded["score"] = round(100 * hits_fill / total_r)
            graded["part_outcomes"] = {
                rid: ("correct" if info.get("correct") else "incorrect")
                for rid, info in round_results_fill.items()
            }
            graded["verdict"] = (
                "correct" if hits_fill == total_r
                else ("partial" if hits_fill * 2 >= total_r and hits_fill > 0 else "incorrect")
            )
        next_status: Literal["active", "completed"] = "completed" if completed else "active"
        verdict: Literal["correct", "partial", "incorrect", "dont_know"] = graded["verdict"]

        mastery_delta: MasteryDeltaView | None = None
        xp_awarded = 0
        was_first_evidence = not bool(state.get("evidence_recorded"))

        should_record_first = (
            was_first_evidence
            and (mechanic != "speed_blitz" or completed)
        )
        should_record_retry_clear = (
            not was_first_evidence
            and not bool(state.get("retry_bonus_recorded"))
            and mechanic != "speed_blitz"
            and verdict == "correct"
        )

        if should_record_first or should_record_retry_clear:
            if mechanic == "speed_blitz":
                bank_ids = private_ref.get("bank_ids") or {}
                round_results = graded.get("round_results") or {}
                rounds_by_id = {r["id"]: r for r in public_spec.get("rounds") or []}
                solutions = private_ref.get("solutions") or {}
                answers = private_ref.get("answers") or {}
                for rid, r_info in round_results.items():
                    r_spec = rounds_by_id.get(rid) or {}
                    r_verdict: Literal["correct", "incorrect", "dont_know"] = (
                        "correct" if r_info.get("correct")
                        else ("dont_know" if r_info.get("choice") is None else "incorrect")
                    )
                    ref_id = str(bank_ids.get(rid) or f"{game_id}:{rid}")
                    mastery_delta = _record_verified_mastery(
                        conn,
                        space_id=space_id,
                        kp_id=session["kp_id"],
                        lesson_id=session.get("lesson_id"),
                        item_ref=ref_id,
                        verdict=r_verdict,
                        hint_level=hint_level,
                        n_options=max(2, len(r_spec.get("options") or [])),
                        retry=False,
                        detail={"game_id": game_id, "mechanic": mechanic, "round_id": rid, "choice": r_info.get("choice")},
                        now=now_dt,
                    )
                    if r_verdict != "correct":
                        _schedule_fsrs_card(
                            conn,
                            space_id=space_id,
                            kp_id=session["kp_id"],
                            lesson_id=session.get("lesson_id"),
                            item_ref=bank_ids.get(rid),
                            front=str(r_spec.get("stem") or public_spec.get("prompt") or ""),
                            back=str(solutions.get(rid) or answers.get(rid) or ""),
                            now=now_dt,
                        )
            else:
                is_retry = should_record_retry_clear
                mastery_delta = _record_verified_mastery(
                    conn,
                    space_id=space_id,
                    kp_id=session["kp_id"],
                    lesson_id=session.get("lesson_id"),
                    item_ref=game_id,
                    verdict=verdict,
                    hint_level=hint_level,
                    n_options=_combinatorial_option_count(mechanic, public_spec),
                    retry=is_retry,
                    detail={
                        "game_id": game_id,
                        "mechanic": mechanic,
                        "hits": graded["hits"],
                        "total": graded["total"],
                    },
                    now=now_dt,
                )
                if not is_retry and mechanic == "playable_world":
                    violated_map = graded.get("violated_rules") if isinstance(graded.get("violated_rules"), dict) else {}
                    rules_by_id = {
                        str(r["id"]): r
                        for r in (public_spec.get("knowledge_rules") or [])
                        if isinstance(r, dict) and r.get("id")
                    }
                    scheduled_any = False
                    for rid, count in violated_map.items():
                        if int(count) <= 0:
                            continue
                        rule_obj = rules_by_id.get(str(rid))
                        if rule_obj is not None:
                            _schedule_fsrs_card(
                                conn,
                                space_id=space_id,
                                kp_id=session["kp_id"],
                                lesson_id=session.get("lesson_id"),
                                item_ref=None,
                                front=f"{public_spec.get('title', '')} ({rid}): Avoid {rule_obj.get('misconception', '')}",
                                back=f"{rule_obj.get('statement', '')} — {rule_obj.get('visible_consequence', '')}",
                                now=now_dt,
                            )
                            scheduled_any = True
                    if not scheduled_any and verdict != "correct":
                        _schedule_fsrs_card(
                            conn,
                            space_id=space_id,
                            kp_id=session["kp_id"],
                            lesson_id=session.get("lesson_id"),
                            item_ref=None,
                            front=f"{public_spec.get('title', '')}: {public_spec.get('prompt', '')}",
                            back=_format_solution_summary(mechanic, public_spec, private_ref),
                            now=now_dt,
                        )
                elif not is_retry and verdict != "correct":
                    _schedule_fsrs_card(
                        conn,
                        space_id=space_id,
                        kp_id=session["kp_id"],
                        lesson_id=session.get("lesson_id"),
                        item_ref=None,
                        front=f"{public_spec.get('title', '')}: {public_spec.get('prompt', '')}",
                        back=_format_solution_summary(mechanic, public_spec, private_ref),
                        now=now_dt,
                    )

            if should_record_first:
                state["evidence_recorded"] = True
            if should_record_retry_clear:
                state["retry_bonus_recorded"] = True

            if verdict == "correct" and not state.get("xp_granted"):
                xp_source = "clean_correct" if hint_level == 0 and should_record_first else "hinted_correct"
                xp_res = award_xp(
                    self.repository,
                    source=xp_source,
                    space_id=space_id,
                    kp_id=session["kp_id"],
                    metadata={"game_id": game_id, "mechanic": mechanic},
                    now=now_dt,
                    transaction=conn,
                )
                xp_awarded = int(xp_res.get("awarded_xp", 0) or 0)
                state["xp_granted"] = True

        persist_minigame_update(
            self.repository,
            space_id,
            game_id,
            state=state,
            status=next_status,
            score=int(graded["score"]),
            max_score=int(session.get("max_score", 100) or 100),
            combo_max=int(graded["combo_max"]),
            verdict=verdict if completed else session.get("verdict"),
            completed_at=now_dt.isoformat() if completed else None,
            transaction=conn,
        )

        ack_key = (
            "instant_ack_correct" if verdict == "correct"
            else "instant_ack_partial" if verdict == "partial"
            else "instant_ack_retry"
        )
        revealed_solution = (
            {k: v for k, v in private_ref.items() if k != "bank_refs"}
            if completed
            else None
        )
        explanation = (
            (_norm(private_ref.get("explanation")) or _format_solution_summary(mechanic, public_spec, private_ref))
            if completed
            else None
        )

        return MinigameGradeResult(
            game_id=game_id,
            mechanic=mechanic,
            status=next_status,
            verdict=verdict,
            hits=int(graded["hits"]),
            total=int(graded["total"]),
            part_outcomes=graded["part_outcomes"],
            score=int(graded["score"]),
            max_score=int(session.get("max_score", 100) or 100),
            streak=int(graded["streak"]),
            combo_max=int(graded["combo_max"]),
            attempts=attempts,
            hint_level=hint_level,
            current_round=int(graded["current_round"]),
            total_rounds=int(graded["total_rounds"]),
            avatar_oneshot=graded["avatar_oneshot"],
            instant_ack_text=_msg(ack_key, ""),
            revealed_solution=revealed_solution,
            explanation=explanation,
            mastery_delta=mastery_delta,
            xp_awarded=xp_awarded,
        )


def list_lesson_minigame_views(repository: Any, space_id: str, lesson_id: str) -> list[MinigameSessionView]:
    rows = list_minigames_for_lesson(repository, space_id, lesson_id)
    if not rows:
        return []
    kp_names = repository.kp_names_by_id(space_id, [r["kp_id"] for r in rows])
    return [_session_to_view(r, kp_name=kp_names.get(r["kp_id"], "")) for r in rows]
