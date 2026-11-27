"""AI sparring partner simulator and mastery-improvement weekly league (G6, G-I7)."""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.errors import CodedValueError, ResourceNotFoundError

AiSparringPersona = Literal["steady", "daring"]
LEAGUE_RANKING_BASIS: Literal["mastery_improvement"] = "mastery_improvement"
MIN_SPARRING_ACCURACY = 0.15
MAX_SPARRING_ACCURACY = 0.98

_AI_PARTNERS: dict[AiSparringPersona, tuple[tuple[str, str], ...]] = {
    "steady": (
        ("ai-steady-1", "AI Pace Partner A"),
        ("ai-steady-2", "AI Pace Partner B"),
    ),
    "daring": (
        ("ai-daring-1", "AI Sprint Partner A"),
        ("ai-daring-2", "AI Sprint Partner B"),
    ),
}

_LEAGUE_AI_PEERS: tuple[tuple[str, str, AiSparringPersona, float], ...] = (
    ("ai-league-1", "AI Sparring North", "steady", 0.03),
    ("ai-league-2", "AI Sparring East", "daring", 0.06),
    ("ai-league-3", "AI Sparring South", "steady", 0.09),
    ("ai-league-4", "AI Sparring West", "daring", 0.13),
    ("ai-league-5", "AI Sparring Apex", "steady", 0.17),
)


class AiSparringTurn(BaseModel):
    index: int
    item_id: str
    elapsed_ms: int
    offset_ms: int
    is_correct: bool
    cumulative_correct: int


class AiSparringMatch(BaseModel):
    match_id: str
    space_id: str
    partner_id: str
    partner_name: str
    is_ai: Literal[True] = True
    ai_badge: Literal["AI"] = "AI"
    persona: AiSparringPersona
    student_mastery: float
    target_accuracy: float
    seed: int
    turns: list[AiSparringTurn]
    correct_count: int
    total_count: int
    total_ms: int


class AiLeagueEntry(BaseModel):
    rank: int
    participant_id: str
    display_name: str
    is_self: bool
    is_ai: bool
    ai_badge: Literal["AI"] | None
    mastery_before: float
    mastery_after: float
    mastery_improvement: float
    persona: AiSparringPersona | None = None


class AiWeeklyLeague(BaseModel):
    space_id: str
    week_key: str
    ranking_basis: Literal["mastery_improvement"] = LEAGUE_RANKING_BASIS
    ranks_by_study_time: Literal[False] = False
    bottom_rank_hidden: bool = False
    peer_board_hidden_by_default: bool = False
    entries: list[AiLeagueEntry] = Field(default_factory=list)


def _utcnow(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    return current if current.tzinfo else current.replace(tzinfo=timezone.utc)


def compute_sparring_accuracy(
    student_mastery: float,
    persona: AiSparringPersona = "steady",
    *,
    seed: int = 0,
) -> float:
    """Compute AI sparring target accuracy = student mastery + [0.05..0.10], clamped [0.15, 0.98]."""
    base = max(0.0, min(1.0, float(student_mastery)))
    rng = random.Random(seed)
    if persona == "steady":
        boost = rng.uniform(0.05, 0.085)
    else:
        boost = rng.uniform(0.06, 0.10)
    return round(max(MIN_SPARRING_ACCURACY, min(MAX_SPARRING_ACCURACY, base + boost)), 4)


def _space_mastery(conn, space_id: str) -> float:
    row = conn.execute(
        "SELECT AVG(p) AS avg_p FROM kp_mastery WHERE space_id = ?",
        (space_id,),
    ).fetchone()
    if row is None or row["avg_p"] is None:
        return 0.5
    return max(0.0, min(1.0, float(row["avg_p"])))


def simulate_ai_sparring(
    repository,
    *,
    space_id: str,
    item_ids: list[str],
    persona: AiSparringPersona = "steady",
    seed: int | None = None,
    student_mastery_override: float | None = None,
) -> AiSparringMatch:
    cleaned_items = [item.strip() for item in item_ids if item and item.strip()]
    if not cleaned_items:
        raise CodedValueError("sparring_items_required", "Provide at least one item ID for AI sparring.")

    with repository.connection() as conn:
        space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
        if space is None:
            raise ResourceNotFoundError("Course not found.", code="course_not_found")
        student_mastery = (
            max(0.0, min(1.0, float(student_mastery_override)))
            if student_mastery_override is not None
            else _space_mastery(conn, space_id)
        )

    resolved_seed = (
        int(seed)
        if seed is not None
        else int.from_bytes(
            hashlib.sha256(f"{space_id}:{persona}:{','.join(cleaned_items)}".encode()).digest()[:4],
            "big",
        )
    )
    target_accuracy = compute_sparring_accuracy(student_mastery, persona, seed=resolved_seed)
    rng = random.Random(resolved_seed ^ 0x5A5A5A5A)
    partners = _AI_PARTNERS[persona]
    partner_id, partner_name = partners[resolved_seed % len(partners)]

    turns: list[AiSparringTurn] = []
    offset_ms = 0
    cumulative_correct = 0
    for index, item_id in enumerate(cleaned_items):
        if persona == "steady":
            elapsed_ms = rng.randint(9_000, 15_000)
            p_correct = target_accuracy
        else:
            fast_burst = rng.random() < 0.6
            elapsed_ms = rng.randint(4_500, 9_500) if fast_burst else rng.randint(14_000, 21_000)
            # Daring swings slightly around the same target accuracy.
            swing = -0.04 if fast_burst else 0.04
            p_correct = max(MIN_SPARRING_ACCURACY, min(MAX_SPARRING_ACCURACY, target_accuracy + swing))
        is_correct = rng.random() < p_correct
        offset_ms += elapsed_ms
        if is_correct:
            cumulative_correct += 1
        turns.append(
            AiSparringTurn(
                index=index,
                item_id=item_id,
                elapsed_ms=elapsed_ms,
                offset_ms=offset_ms,
                is_correct=is_correct,
                cumulative_correct=cumulative_correct,
            )
        )

    return AiSparringMatch(
        match_id=str(uuid4()),
        space_id=space_id,
        partner_id=partner_id,
        partner_name=partner_name,
        is_ai=True,
        ai_badge="AI",
        persona=persona,
        student_mastery=round(student_mastery, 4),
        target_accuracy=target_accuracy,
        seed=resolved_seed,
        turns=turns,
        correct_count=cumulative_correct,
        total_count=len(turns),
        total_ms=offset_ms,
    )


def build_ai_weekly_league(
    repository,
    *,
    space_id: str,
    reference_time: datetime | None = None,
    primary_theme: bool = False,
) -> AiWeeklyLeague:
    now = _utcnow(reference_time)
    iso_year, iso_week, _ = now.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    week_start = (now - timedelta(days=7)).isoformat()

    with repository.connection() as conn:
        space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
        if space is None:
            raise ResourceNotFoundError("Course not found.", code="course_not_found")
        current_mastery = _space_mastery(conn, space_id)
        rows = conn.execute(
            """SELECT kp_id, p_before, p_after
               FROM evidence
               WHERE space_id = ? AND created_at >= ?
               ORDER BY created_at ASC, rowid ASC""",
            (space_id, week_start),
        ).fetchall()

    per_kp_bounds: dict[str, tuple[float, float]] = {}
    for row in rows:
        kp_id = str(row["kp_id"])
        p_before = float(row["p_before"])
        p_after = float(row["p_after"])
        if kp_id not in per_kp_bounds:
            per_kp_bounds[kp_id] = (p_before, p_after)
        else:
            per_kp_bounds[kp_id] = (per_kp_bounds[kp_id][0], p_after)

    if per_kp_bounds:
        before_avg = sum(pair[0] for pair in per_kp_bounds.values()) / len(per_kp_bounds)
        after_avg = sum(pair[1] for pair in per_kp_bounds.values()) / len(per_kp_bounds)
        self_delta = round(after_avg - before_avg, 4)
    else:
        before_avg = current_mastery
        after_avg = current_mastery
        self_delta = 0.0

    week_seed = int.from_bytes(hashlib.sha256(f"{space_id}:{week_key}".encode()).digest()[:4], "big")
    rng = random.Random(week_seed)

    raw_entries: list[dict] = [
        {
            "participant_id": "self",
            "display_name": "You",
            "is_self": True,
            "is_ai": False,
            "ai_badge": None,
            "mastery_before": round(before_avg, 4),
            "mastery_after": round(after_avg, 4),
            "mastery_improvement": self_delta,
            "persona": None,
        }
    ]
    for peer_id, peer_name, persona, base_delta in _LEAGUE_AI_PEERS:
        jitter = rng.uniform(-0.015, 0.02)
        peer_before = round(max(0.15, min(0.85, current_mastery + rng.uniform(-0.1, 0.08))), 4)
        peer_delta = round(max(0.01, base_delta + jitter), 4)
        peer_after = round(min(0.98, peer_before + peer_delta), 4)
        raw_entries.append(
            {
                "participant_id": peer_id,
                "display_name": peer_name,
                "is_self": False,
                "is_ai": True,
                "ai_badge": "AI",
                "mastery_before": peer_before,
                "mastery_after": peer_after,
                "mastery_improvement": round(peer_after - peer_before, 4),
                "persona": persona,
            }
        )

    # Strictly rank by mastery improvement (NEVER study time).
    raw_entries.sort(
        key=lambda item: (-item["mastery_improvement"], -item["mastery_after"], item["participant_id"])
    )

    # Never publicly shame last place: omit the bottom non-self entry from display.
    bottom_hidden = False
    if len(raw_entries) >= 2 and not raw_entries[-1]["is_self"]:
        raw_entries = raw_entries[:-1]
        bottom_hidden = True

    entries = [
        AiLeagueEntry(rank=idx, **item)
        for idx, item in enumerate(raw_entries, start=1)
    ]
    return AiWeeklyLeague(
        space_id=space_id,
        week_key=week_key,
        ranking_basis=LEAGUE_RANKING_BASIS,
        ranks_by_study_time=False,
        bottom_rank_hidden=bottom_hidden,
        peer_board_hidden_by_default=primary_theme,
        entries=entries,
    )
