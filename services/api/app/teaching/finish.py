from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import timedelta

from app.learning.memory import record_trace
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.supervision.focus import get_lesson_focus
from app.supervision.reports import generate_lesson_feedback_card, sync_homework_on_lesson_finish
from app.supervision.rewards import award_lesson_rewards


def _parse_recap(raw: str) -> str:
    records = parse_blocks(raw)
    if len(records) != 1 or records[0].tag != "recap" or not records[0].text.strip() or records[0].children:
        raise ValueError("Expected one nonempty classroom recap")
    return records[0].text.strip()


def _read_record(repository: SQLiteRepository, space_id: str, lesson_id: str) -> tuple[list, list[dict], str | None]:
    events = repository.list_lesson_events(space_id, lesson_id)
    with repository.connection() as conn:
        answers = conn.execute(
            """SELECT item_ref, kp_id, verdict, hint_level, retry, p_before, p_after
               FROM evidence WHERE space_id = ? AND lesson_id = ? ORDER BY rowid""",
            (space_id, lesson_id),
        ).fetchall()
        lesson_row = conn.execute(
            "SELECT character_id FROM lessons WHERE space_id = ? AND id = ?",
            (space_id, lesson_id),
        ).fetchone()
    character_id = lesson_row["character_id"] if lesson_row is not None else None
    return events, [dict(answer) for answer in answers], character_id


def _compute_beats_ratio(plan: dict, state: dict) -> float:
    segments = plan.get("segments") or []
    practice = plan.get("practice") or []
    total_kp_beats = sum(len(seg.get("keypoints") or []) for seg in segments if isinstance(seg, dict))
    total_beats = total_kp_beats + len(practice)
    if total_beats <= 0:
        return 1.0

    seg_idx = int(state.get("seg_idx", 0) or 0)
    kp_cursor = int(state.get("kp_cursor", 0) or 0)
    completed_kp = 0
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            continue
        seg_len = len(seg.get("keypoints") or [])
        if idx < seg_idx:
            completed_kp += seg_len
        elif idx == seg_idx:
            completed_kp += min(kp_cursor, seg_len)

    items_done = state.get("items_done") if isinstance(state.get("items_done"), dict) else {}
    completed_practice = sum(1 for pid in practice if pid in items_done)
    return min(1.0, (completed_kp + completed_practice) / total_beats)


def _finalize_supervision(
    repository: SQLiteRepository,
    *,
    space_id: str,
    lesson_id: str,
    character_id: str | None,
    plan: dict,
    state: dict,
    answers: list[dict],
    cards_count: int,
    recap_summary: str,
) -> dict:
    active_ms = int(state.get("active_ms", 0) or 0)
    beats_ratio = _compute_beats_ratio(plan, state)
    feedback_card = generate_lesson_feedback_card(
        repository,
        space_id,
        lesson_id,
        answers=answers,
        cards_count=cards_count,
        recap_summary=recap_summary,
        active_ms=active_ms,
        plan_title=str(plan.get("title") or ""),
    )
    rewards = award_lesson_rewards(
        repository,
        space_id=space_id,
        lesson_id=lesson_id,
        tutor_id=character_id,
        answers=answers,
        plan=plan,
        beats_ratio=beats_ratio,
        active_ms=active_ms,
    )
    checked_hw = state.get("checked_homework_ids")
    checked_ids = [str(x) for x in checked_hw] if isinstance(checked_hw, list) else []
    homework_updated = sync_homework_on_lesson_finish(
        repository,
        space_id,
        lesson_id,
        checked_homework_ids=checked_ids,
        items_done=state.get("items_done") if isinstance(state.get("items_done"), dict) else {},
    )
    focus = get_lesson_focus(repository, space_id, lesson_id)
    return {
        "feedback_card_id": feedback_card["id"],
        "focus": {
            "away_count": int(focus["away_count"]),
            "away_seconds": int(focus["away_seconds"]),
            "drift_count": int(focus["drift_count"]),
            "micro_checks_count": int(focus["micro_checks_count"]),
            "l1_count": int(focus["l1_count"]),
            "l2_count": int(focus["l2_count"]),
            "l3_count": int(focus["l3_count"]),
            "l4_count": int(focus["l4_count"]),
            "intensity": str(focus["intensity"]),
        },
        "rewards": {
            "xp_awarded": int(rewards.get("xp_awarded", 0)),
            "beats_ratio": round(beats_ratio, 3),
            "streak": rewards.get("streak"),
            "newly_unlocked": rewards.get("newly_unlocked"),
        },
        "homework_updated": [item["id"] for item in homework_updated],
    }


async def finish_lesson(
    repository: SQLiteRepository, gateway: LLMGateway, space_id: str, lesson_id: str,
    plan: dict, state: dict,
) -> tuple[dict, list[dict]]:
    events, answers, character_id = await asyncio.to_thread(_read_record, repository, space_id, lesson_id)
    recap = {"items_done": state.get("items_done", {}), "backfilled": state.get("backfilled", [])}
    speech = [event["data"]["text"] for event in events if event["type"] == "say"]
    facts = {"title": plan["title"], "spoken_lines": speech, "grading": answers, **recap}
    recap["summary"] = await gateway.complete_tagged(
        "analysis", "analysis/lesson_recap",
        {"course_context": data_block("class_record", json.dumps(facts, ensure_ascii=False))},
        parse=_parse_recap, cache=True, max_tokens=800,
    )
    reached = {segment["kp_id"] for segment in plan["segments"][:state.get("seg_idx", 0)]}
    cards = [
        {**card, "kind": "flashcard"}
        for card in (plan.get("wrap") or {}).get("cards", [])
        if isinstance(card, dict) and card.get("kp_id") in reached
        and all(isinstance(card.get(key), str) and card[key].strip() for key in ("front", "back"))
    ]
    bad_cards = {answer["item_ref"] for answer in answers if answer["verdict"] in {"incorrect", "dont_know", "revealed"}}
    used = {answer["item_ref"] for answer in answers}
    unseen = {
        item_id for item_id in plan["items"]
        if item_id not in recap["items_done"]
    }
    clean: dict[str, set[str]] = defaultdict(set)
    for answer in answers:
        if answer["verdict"] == "correct" and answer["hint_level"] == 0 and not answer["retry"]:
            clean[answer["kp_id"]].add(answer["item_ref"])

    due = (utcnow() + timedelta(days=2)).isoformat()
    for item_id, item in plan["items"].items():
        point, item_ref = item["kp_id"], item["bank_id"]
        needs_confirmation = len(clean[point]) >= 2 and item_id in unseen and item_ref not in used
        if item_ref not in bad_cards and not needs_confirmation:
            continue
        cards.append({
            "kind": "item", "kp_id": point, "item_ref": item_ref, "due_at": due,
            "front": item["stem"], "back": item.get("solution") or item["answer"],
        })
        bad_cards.discard(item_ref)
        if needs_confirmation:
            clean[point].clear()
    recap["review_cards_created"] = len(cards)
    primary_kp = plan["segments"][0]["kp_id"] if plan.get("segments") else None
    await asyncio.to_thread(
        record_trace,
        repository,
        space_id=space_id,
        surface="lesson",
        event_type="lesson_recap",
        summary=recap["summary"][:280],
        source_ref={"kind": "lesson", "id": lesson_id},
        kp_id=primary_kp,
    )
    supervision_summary = await asyncio.to_thread(
        _finalize_supervision,
        repository,
        space_id=space_id,
        lesson_id=lesson_id,
        character_id=character_id,
        plan=plan,
        state=state,
        answers=answers,
        cards_count=len(cards),
        recap_summary=recap["summary"],
    )
    recap.update(supervision_summary)
    return recap, cards
