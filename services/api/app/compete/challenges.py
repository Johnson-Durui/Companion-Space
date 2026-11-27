"""Zero-PII Challenge Code export/import with QR SVG generation (G6)."""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.compete.ghost import GhostReplay, GhostTimelineEntry, build_replay_events
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.services.qr_svg import encode_qr_modules

OBJECTIVE_ITEM_TYPES = frozenset({"choice", "multi", "numeric", "short"})
_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_PATTERN = re.compile(r"\b(?:\+?\d[\d\s-]{7,15}\d)\b")
_IPV4_PATTERN = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")

_NICKNAME_ADJECTIVES = (
    "Bright", "Calm", "Clever", "Keen", "Lively", "Nimble", "Quiet", "Steady", "Swift", "Warm",
)
_NICKNAME_NOUNS = (
    "Cedar", "Comet", "Crane", "Finch", "Harbor", "Lantern", "Maple", "Orbit", "Pebble", "Sparrow",
)


def render_qr_svg(modules: list[str], *, cell_px: int = 4, quiet: int = 2) -> str:
    """Render an ISO/IEC 18004 QR module matrix into a self-contained inline SVG."""
    size = len(modules)
    total = (size + 2 * quiet) * cell_px
    rects: list[str] = [f'<rect width="{total}" height="{total}" fill="#ffffff"/>']
    for r, row in enumerate(modules):
        for c, cell in enumerate(row):
            if cell == "1":
                x = (c + quiet) * cell_px
                y = (r + quiet) * cell_px
                rects.append(f'<rect x="{x}" y="{y}" width="{cell_px}" height="{cell_px}" fill="#000000"/>')
    body = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" role="img" aria-label="QR Code">{body}</svg>'
    )


def generate_neutral_nickname() -> str:
    adj = secrets.choice(_NICKNAME_ADJECTIVES)
    noun = secrets.choice(_NICKNAME_NOUNS)
    suffix = secrets.randbelow(90) + 10
    return f"{adj}{noun}{suffix}"


def _assert_no_pii_text(value: str, *, field_name: str) -> str:
    cleaned = value.strip()
    if _EMAIL_PATTERN.search(cleaned) or _PHONE_PATTERN.search(cleaned) or _IPV4_PATTERN.search(cleaned):
        raise CodedValueError(
            "challenge_pii_rejected",
            f"Challenge {field_name} must not contain personal contact or network identifiers.",
        )
    return cleaned


class ChallengeItemSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    type: Literal["choice", "multi", "numeric", "short"]
    stem: str = Field(min_length=1, max_length=4000)
    options: list[dict[str, str]] | dict[str, str] | None = None
    answer: Any
    tolerance: float | int | str | None = None
    accepted: list[str] | None = None
    verify_status: Literal["verified"] = "verified"


class ChallengeTimingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    elapsed_ms: int = Field(ge=0, le=3_600_000)
    is_correct: bool


class ChallengeBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    code: str = Field(pattern=r"^CH-[A-Z0-9]{6,16}$")
    nickname: str = Field(min_length=1, max_length=32)
    items: list[ChallengeItemSnapshot] = Field(min_length=1, max_length=50)
    timeline: list[ChallengeTimingEntry] = Field(min_length=1, max_length=50)
    total_ms: int = Field(ge=0)
    correct_count: int = Field(ge=0)
    total_count: int = Field(ge=1)

    @field_validator("nickname")
    @classmethod
    def _clean_nickname(cls, value: str) -> str:
        return _assert_no_pii_text(value, field_name="nickname")


class ChallengeExportResponse(BaseModel):
    id: str
    code: str
    direction: Literal["exported"] = "exported"
    nickname: str
    bundle: ChallengeBundle
    qr_uri: str
    qr_modules: list[str]
    qr_svg: str
    created_at: str


class ChallengeImportResponse(BaseModel):
    id: str
    code: str
    direction: Literal["imported"] = "imported"
    nickname: str
    bundle: ChallengeBundle
    ghost_replay: GhostReplay
    created_at: str


class ChallengeSummary(BaseModel):
    id: str
    space_id: str | None
    code: str
    nickname: str
    direction: Literal["exported", "imported"]
    item_count: int
    correct_count: int
    total_ms: int
    created_at: str


def _new_challenge_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    token = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"CH-{token}"


def export_challenge(
    repository,
    *,
    space_id: str,
    item_ids: list[str],
    timeline: list[ChallengeTimingEntry],
    nickname: str | None = None,
) -> ChallengeExportResponse:
    unique_ids = list(dict.fromkeys(item_id.strip() for item_id in item_ids if item_id and item_id.strip()))
    if not unique_ids:
        raise CodedValueError("challenge_items_required", "Select at least one verified objective item to export.")
    if not timeline:
        raise CodedValueError("challenge_timeline_required", "Provide timing entries for the exported challenge.")

    resolved_nickname = (
        _assert_no_pii_text(nickname, field_name="nickname")
        if nickname and nickname.strip()
        else generate_neutral_nickname()
    )

    with repository.connection() as conn:
        space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
        if space is None:
            raise ResourceNotFoundError("Course not found.", code="course_not_found")
        placeholders = ",".join("?" for _ in unique_ids)
        rows = conn.execute(
            f"""SELECT id, type, item_json, verify_status
                FROM item_bank
                WHERE space_id = ? AND id IN ({placeholders})""",
            (space_id, *unique_ids),
        ).fetchall()

    by_id = {row["id"]: row for row in rows}
    snapshots: list[ChallengeItemSnapshot] = []
    for item_id in unique_ids:
        row = by_id.get(item_id)
        if row is None:
            raise ResourceNotFoundError(f"Item {item_id} not found in course bank.", code="item_not_found")
        if row["verify_status"] != "verified" or row["type"] not in OBJECTIVE_ITEM_TYPES:
            raise CodedValueError(
                "challenge_items_unverified",
                "Challenge codes may only contain independently verified objective items.",
            )
        parsed = json.loads(row["item_json"])
        snapshots.append(
            ChallengeItemSnapshot(
                item_id=row["id"],
                type=row["type"],
                stem=str(parsed.get("stem") or "").strip(),
                options=parsed.get("options"),
                answer=parsed.get("answer"),
                tolerance=parsed.get("tolerance"),
                accepted=parsed.get("accepted"),
                verify_status="verified",
            )
        )

    valid_ids = {item.item_id for item in snapshots}
    sanitized_timeline = [entry for entry in timeline if entry.item_id in valid_ids]
    if not sanitized_timeline:
        raise CodedValueError("challenge_timeline_mismatch", "Timeline entries must reference exported item IDs.")

    code = _new_challenge_code()
    total_ms = sum(entry.elapsed_ms for entry in sanitized_timeline)
    correct_count = sum(1 for entry in sanitized_timeline if entry.is_correct)
    bundle = ChallengeBundle(
        schema_version=1,
        code=code,
        nickname=resolved_nickname,
        items=snapshots,
        timeline=sanitized_timeline,
        total_ms=total_ms,
        correct_count=correct_count,
        total_count=len(sanitized_timeline),
    )

    challenge_id = str(uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO challenges (id, space_id, code, nickname, payload_json, direction, created_at)
               VALUES (?, ?, ?, ?, ?, 'exported', ?)""",
            (challenge_id, space_id, code, resolved_nickname, bundle.model_dump_json(), now),
        )

    qr_uri = f"companion:challenge:v1:{code}"
    qr_modules = encode_qr_modules(qr_uri)
    return ChallengeExportResponse(
        id=challenge_id,
        code=code,
        nickname=resolved_nickname,
        bundle=bundle,
        qr_uri=qr_uri,
        qr_modules=qr_modules,
        qr_svg=render_qr_svg(qr_modules),
        created_at=now,
    )


def import_challenge(
    repository,
    *,
    space_id: str | None,
    payload: dict[str, Any] | str,
) -> ChallengeImportResponse:
    if isinstance(payload, str):
        try:
            raw_obj = json.loads(payload)
        except json.JSONDecodeError:
            raise CodedValueError("challenge_invalid_payload", "Challenge payload must be valid JSON.") from None
    else:
        raw_obj = payload
    if not isinstance(raw_obj, dict):
        raise CodedValueError("challenge_invalid_payload", "Challenge payload must be a JSON object.")

    try:
        bundle = ChallengeBundle.model_validate(raw_obj)
    except ValidationError as exc:
        raise CodedValueError("challenge_invalid_payload", f"Invalid challenge payload: {exc.errors()[0]['msg']}") from None

    item_ids = {item.item_id for item in bundle.items}
    if any(entry.item_id not in item_ids for entry in bundle.timeline):
        raise CodedValueError("challenge_timeline_mismatch", "All challenge timeline entries must match bundled items.")

    now = datetime.now(timezone.utc).isoformat()
    challenge_id = str(uuid4())
    stored_code = bundle.code

    with repository.connection() as conn:
        if space_id is not None:
            space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
            if space is None:
                raise ResourceNotFoundError("Course not found.", code="course_not_found")
        existing = conn.execute("SELECT id FROM challenges WHERE code = ?", (stored_code,)).fetchone()
        if existing is not None:
            stored_code = _new_challenge_code()
            bundle = bundle.model_copy(update={"code": stored_code})
        conn.execute(
            """INSERT INTO challenges (id, space_id, code, nickname, payload_json, direction, created_at)
               VALUES (?, ?, ?, ?, ?, 'imported', ?)""",
            (challenge_id, space_id, stored_code, bundle.nickname, bundle.model_dump_json(), now),
        )

    ghost_entries = [
        GhostTimelineEntry(
            item_id=entry.item_id,
            elapsed_ms=entry.elapsed_ms,
            answer=None,
            is_correct=entry.is_correct,
        )
        for entry in bundle.timeline
    ]
    replay = GhostReplay(
        source_run_id=challenge_id,
        space_id=space_id or "",
        item_set_key=f"challenge:{stored_code}",
        label="challenge",
        total_ms=bundle.total_ms,
        correct_count=bundle.correct_count,
        total_count=bundle.total_count,
        is_personal_best=False,
        created_at=now,
        events=build_replay_events(ghost_entries),
    )
    return ChallengeImportResponse(
        id=challenge_id,
        code=stored_code,
        nickname=bundle.nickname,
        bundle=bundle,
        ghost_replay=replay,
        created_at=now,
    )


def list_challenges(
    repository,
    *,
    space_id: str | None = None,
    direction: Literal["exported", "imported"] | None = None,
) -> list[ChallengeSummary]:
    clauses: list[str] = []
    params: list[Any] = []
    if space_id is not None:
        clauses.append("space_id = ?")
        params.append(space_id)
    if direction is not None:
        clauses.append("direction = ?")
        params.append(direction)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with repository.connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM challenges {where} ORDER BY created_at DESC LIMIT 100",
            tuple(params),
        ).fetchall()
    results: list[ChallengeSummary] = []
    for row in rows:
        bundle = json.loads(row["payload_json"] or "{}")
        results.append(
            ChallengeSummary(
                id=row["id"],
                space_id=row["space_id"],
                code=row["code"],
                nickname=row["nickname"],
                direction=row["direction"],
                item_count=len(bundle.get("items") or []),
                correct_count=int(bundle.get("correct_count") or 0),
                total_ms=int(bundle.get("total_ms") or 0),
                created_at=row["created_at"],
            )
        )
    return results
