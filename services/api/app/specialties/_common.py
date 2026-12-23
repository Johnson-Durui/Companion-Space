"""Shared helpers for track-driven specialty practice modules (G7a/G7b/G7c)."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any
from uuid import uuid4

from fsrs import Card

from app.core.config import APP_ROOT
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.llm.prompts import data_block
from app.llm.safety import LLMEntrypoint, register_llm_entrypoint
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.tracks.loader import get_track, get_track_rubric, list_track_rubrics
from app.tracks.models import TrackPack, TrackRubric

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?\u3002\uff01\uff1f])\s+|\n+")


def now_utc() -> datetime:
    return utcnow().astimezone(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


@lru_cache(maxsize=1)
def _fixed_copy() -> dict[str, str]:
    return json.loads((APP_ROOT / "services/api/app/i18n/zh-CN.json").read_text(encoding="utf-8"))


def fixed_copy(key: str) -> str:
    """A fixed sentence in the language of the app."""
    return _fixed_copy()[key]


def json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def register_specialty_entrypoint(
    *,
    entrypoint_id: str,
    module: str,
    method: str,
    purpose: str,
    safety_policy: str,
    prompt_name: str | None = None,
) -> LLMEntrypoint:
    return register_llm_entrypoint(
        LLMEntrypoint(
            id=entrypoint_id,
            module=module,
            method=method,  # type: ignore[arg-type]
            purpose=purpose,
            safety_policy=safety_policy,  # type: ignore[arg-type]
            prompt_name=prompt_name,
        )
    )


def require_course(conn: Any, space_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, name, topic, goal, track_id, subject_id FROM study_spaces WHERE id = ?",
        (space_id,),
    ).fetchone()
    if row is None:
        raise ResourceNotFoundError("Course not found", code="course_not_found")
    return dict(row)


def resolve_course_track(
    repository: SQLiteRepository,
    space_id: str,
    *,
    track_id_override: str | None = None,
    subject_id_override: str | None = None,
) -> tuple[dict[str, Any], TrackPack | None, str | None, str | None]:
    """Load course metadata and dynamically resolve its TrackPack via app.tracks.loader."""
    with repository.connection() as conn:
        course = require_course(conn, space_id)
        enrollment_row = conn.execute(
            "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?",
            (space_id,),
        ).fetchone()
        profile_row = conn.execute(
            "SELECT profile_json FROM learner_profile WHERE id = 1",
        ).fetchone()

    enrollment = json.loads(enrollment_row["enrollment_json"] or "{}") if enrollment_row else {}
    profile = json.loads(profile_row["profile_json"] or "{}") if profile_row else {}

    resolved_track_id = (
        (track_id_override or "").strip()
        or str(course.get("track_id") or "").strip()
        or str(enrollment.get("track_id") or "").strip()
        or str(profile.get("track_id") or "").strip()
        or None
    )
    resolved_subject_id = (
        (subject_id_override or "").strip()
        or str(course.get("subject_id") or "").strip()
        or str(enrollment.get("subject_id") or "").strip()
        or None
    )

    pack: TrackPack | None = None
    if resolved_track_id:
        pack = get_track(resolved_track_id)
        if pack is None:
            raise ResourceNotFoundError(
                f"Configured track is unavailable: {resolved_track_id}",
                code="track_not_found",
            )
    return course, pack, resolved_track_id, resolved_subject_id


def resolve_track_rubric(
    pack: TrackPack,
    *,
    subject_id: str | None = None,
    rubric_path: str | None = None,
) -> tuple[TrackRubric, str]:
    """Resolve a rubric definition strictly from the TrackPack metadata."""
    candidates: list[str] = []
    if rubric_path:
        candidates.append(rubric_path)
    rg = pack.modules.rubric_grading
    if rg is not None:
        if subject_id and rg.by_subject and subject_id in rg.by_subject:
            candidates.append(rg.by_subject[subject_id])
        if rg.rubric:
            candidates.append(rg.rubric)
        if rg.by_subject:
            for rel in rg.by_subject.values():
                if rel not in candidates:
                    candidates.append(rel)
    if subject_id:
        for subj in pack.subjects:
            if subj.id == subject_id and subj.rubric and subj.rubric not in candidates:
                candidates.append(subj.rubric)
    for rel in pack.referenced_rubric_paths():
        if rel not in candidates:
            candidates.append(rel)

    for rel in candidates:
        rubric = get_track_rubric(pack.id, rel)
        if rubric is not None:
            return rubric, rel

    rubrics = list_track_rubrics(pack.id)
    if rubrics:
        first_rel, first_rubric = next(iter(rubrics.items()))
        return first_rubric, first_rel
    raise CodedValueError(
        "rubric_not_available",
        "No rubric definition is configured for the selected track.",
    )


def insert_specialty_review_card(
    conn: Any,
    *,
    space_id: str,
    card_subtype: str,
    front: str,
    back: str,
    source_ref: dict[str, Any],
    kp_id: str | None = None,
    created_at: datetime | None = None,
) -> str:
    """Insert an FSRS flashcard into review_cards tagged with card_subtype and source_ref_json."""
    ts = created_at or now_utc()
    ts_iso = ts.isoformat()
    card_id = str(uuid4())
    fsrs_card = Card(due=ts)
    conn.execute(
        """INSERT INTO review_cards (
               id, space_id, kp_id, kind, front, back, item_ref, fsrs_json,
               due_at, state, source_lesson_id, legacy_source_session_id,
               card_subtype, source_ref_json, created_at, updated_at
           ) VALUES (?, ?, ?, 'flashcard', ?, ?, NULL, ?, ?, 'active', NULL, NULL, ?, ?, ?, ?)""",
        (
            card_id,
            space_id,
            kp_id,
            front,
            back,
            fsrs_card.to_json(),
            ts_iso,
            card_subtype,
            json.dumps(source_ref, ensure_ascii=False),
            ts_iso,
            ts_iso,
        ),
    )
    return card_id


def parse_json_payload(raw: str) -> dict[str, Any]:
    """Extract and parse a JSON object from model output."""
    text = (raw or "").strip()
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object from model output.")
    return parsed


def is_cjk_char(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x20000 <= code <= 0x2EE5F
    )


def normalize_token_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def tokenize_mixed_text(text: str) -> list[str]:
    """Tokenize mixed CJK/Latin text into comparable unit tokens ignoring punctuation."""
    normalized = normalize_token_text(text)
    tokens: list[str] = []
    latin_buf: list[str] = []

    def flush() -> None:
        if latin_buf:
            tokens.append("".join(latin_buf).casefold())
            latin_buf.clear()

    for ch in normalized:
        if is_cjk_char(ch):
            flush()
            tokens.append(ch)
        elif ch.isalnum() or ch == "'":
            latin_buf.append(ch)
        else:
            flush()
    flush()
    return tokens


def split_sentences(text: str) -> list[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    parts = [part.strip() for part in _SENTENCE_SPLIT_RE.split(cleaned) if part.strip()]
    return parts if parts else [cleaned]


def verify_evidence_quotes(
    candidate_quotes: list[str],
    source_text: str,
    *,
    max_quotes: int = 3,
) -> list[str]:
    """Keep only verbatim quotes present in source_text; fall back to a verbatim excerpt if empty."""
    verified: list[str] = []
    folded_source = normalize_token_text(source_text).casefold()
    for quote in candidate_quotes:
        cleaned = str(quote or "").strip().strip("\"'")
        if not cleaned:
            continue
        if cleaned in source_text:
            if cleaned not in verified:
                verified.append(cleaned)
        else:
            folded_quote = normalize_token_text(cleaned).casefold()
            idx = folded_source.find(folded_quote)
            if idx != -1 and len(folded_quote) >= 2:
                excerpt = normalize_token_text(source_text)[idx : idx + len(folded_quote)]
                if excerpt and excerpt not in verified:
                    verified.append(excerpt)
        if len(verified) >= max_quotes:
            break
    if not verified:
        sentences = split_sentences(source_text)
        if sentences:
            verified.append(sentences[0][:160])
    return verified
