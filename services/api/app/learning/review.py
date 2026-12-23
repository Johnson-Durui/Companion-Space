from __future__ import annotations

import json
from datetime import datetime, timezone

from fsrs import Card, Rating, Scheduler

from app.core.days import local_day
from app.learning.answer_marking import OBJECTIVE_TYPES, grade_by_rule
from app.learning.evidence import option_count, record_evidence
from app.repositories.question_bank import ANSWERABLE

RATINGS = {
    "again": Rating.Again,
    "hard": Rating.Hard,
    "good": Rating.Good,
    "easy": Rating.Easy,
}
_SCHEDULER = Scheduler(enable_fuzzing=False)


def _now(value: datetime | None = None) -> datetime:
    value = value or datetime.now(timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _schedule(card: dict, rating: str, now: datetime) -> tuple[str, str]:
    state = Card.from_json(json.dumps(card["fsrs"])) if card.get("fsrs") else Card(due=now)
    state, _ = _SCHEDULER.review_card(state, RATINGS[rating], review_datetime=now)
    return state.to_json(), state.due.isoformat()


def rate_flashcard(repository, card_id: str, rating: str, *, now: datetime | None = None) -> dict | None:
    """The student rates a card. A question is rated by its marking, unless its last answer could not be judged."""
    card = repository.review_card(card_id)
    if card is None or rating not in RATINGS:
        return None
    reviewed_at = _now(now)
    fsrs_json, due_at = _schedule(card, rating, reviewed_at)
    with repository.connection() as conn:
        if card["kind"] != "flashcard" and not _left_open(conn, card) and conn.execute(
            "SELECT 1 FROM item_bank WHERE id = ?", (card["item_ref"],),
        ).fetchone():
            return None
        conn.execute(
            "UPDATE review_cards SET fsrs_json = ?, due_at = ?, state = 'active', updated_at = ? WHERE id = ?",
            (fsrs_json, due_at, reviewed_at.isoformat(), card_id),
        )
        kp_row = (
            conn.execute(
                """SELECT k.name, COALESCE(m.p, 0) AS p, COALESCE(m.status, 'unseen') AS status
                   FROM knowledge_points k
                   LEFT JOIN kp_mastery m ON m.space_id = k.space_id AND m.kp_id = k.id
                   WHERE k.space_id = ? AND k.id = ?""",
                (card["space_id"], card["kp_id"]),
            ).fetchone()
            if card.get("kp_id")
            else None
        )
    mastery = {"probability": float(kp_row["p"]), "status": kp_row["status"]} if kp_row else None
    return {
        **card,
        "fsrs": json.loads(fsrs_json),
        "due_at": due_at,
        "state": "active",
        "kp_name": kp_row["name"] if kp_row else None,
        "before_mastery": mastery,
        "mastery": mastery,
    }


def _left_open(conn, card: dict) -> bool:
    last = conn.execute(
        "SELECT detail_json, created_at FROM evidence WHERE space_id = ? AND item_ref = ? ORDER BY created_at DESC LIMIT 1",
        (card["space_id"], card["item_ref"]),
    ).fetchone()
    return last is not None and bool(json.loads(last["detail_json"] or "{}").get("unjudged")) and (
        last["created_at"] >= (card.get("updated_at") or "")
    )


def answer_item(
    repository, card_id: str, answer: object, *, dont_know: bool = False,
    hint_level: int = 0, now: datetime | None = None, graded: dict | None = None,
) -> dict | None:
    """Count an answer to a review question. `graded` is its marking, if a model has already been asked."""
    card = repository.review_card(card_id)
    if card is None or card["kind"] != "item" or not card["item_ref"]:
        return None
    reviewed_at = _now(now)
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            f"SELECT id, kp_id, type, item_json FROM item_bank WHERE id = ? AND space_id = ? AND {ANSWERABLE}",
            (card["item_ref"], card["space_id"]),
        ).fetchone()
        if row is None:
            return None
        item = json.loads(row["item_json"])
        item.update(id=row["id"], kp_id=row["kp_id"], type=row["type"])
        item["verify"] = {"status": "verified"}
        result = graded or grade_by_rule(item, answer, dont_know=dont_know)
        verdict = result["verdict"]
        rating = None if verdict == "unjudged" else "again" if verdict != "correct" else "hard" if hint_level else "good"
        fsrs_json, due_at = _schedule(card, rating, reviewed_at) if rating else (None, card["due_at"])
        kp_row = conn.execute(
            "SELECT name FROM knowledge_points WHERE space_id = ? AND id = ?", (card["space_id"], card["kp_id"]),
        ).fetchone() if card.get("kp_id") else None
        item_type = {"proof": "steps", "essay": "explain"}.get(item["type"], item["type"])
        change = record_evidence(
            conn, card["space_id"], card["kp_id"], item_ref=card["item_ref"], source="review", verdict=verdict,
            item_type=item_type, n_options=option_count(item), hint_level=hint_level,
            judged_by=result["judged_by"], now=reviewed_at, objective=item["type"] in OBJECTIVE_TYPES,
            detail={"answer": result.get("value"), "gap": result.get("gap", "")},
        )
        # Known on two days: the question leaves the mistake book. The schedule keeps it and asks again after a long gap.
        known_days = {local_day(row["created_at"]) for row in conn.execute(
            """SELECT created_at FROM evidence
               WHERE space_id = ? AND item_ref = ? AND source = 'review'
                 AND verdict = 'correct' AND hint_level = 0 AND retry = 0""",
            (card["space_id"], card["item_ref"]),
        )}
        state = card["state"]
        if rating:  # an answer that nobody could judge leaves the schedule as it is
            state = "archived" if verdict == "correct" and len(known_days) >= 2 else "active"
            conn.execute(
                "UPDATE review_cards SET fsrs_json = ?, due_at = ?, state = ?, updated_at = ? WHERE id = ?",
                (fsrs_json, due_at, state, reviewed_at.isoformat(), card_id),
            )
    return {
        "card_id": card_id,
        "verdict": verdict,
        "judged_by": result["judged_by"],
        "note": result.get("note"),
        "comment": result.get("gap") or "",
        "rating": rating,
        "answer": item.get("answer"),
        "solution": card["back"],
        "due_at": due_at,
        "state": state,
        "kp_id": card.get("kp_id"),
        "kp_name": kp_row["name"] if kp_row else None,
        "before_mastery": {"probability": change.before, "status": change.status_before},
        "mastery": {"probability": change.after, "status": change.status},
    }


def bring_back_card(conn, space_id: str, item_ref: str, now: datetime) -> bool:
    """The question was just missed: its card, if there is one, is due now and back in the mistake book."""
    stamp = now.isoformat()
    return conn.execute(
        """UPDATE review_cards SET due_at = MIN(COALESCE(due_at, ?), ?), updated_at = ?,
               state = CASE state WHEN 'archived' THEN 'active' ELSE state END
           WHERE space_id = ? AND item_ref = ?""",
        (stamp, stamp, stamp, space_id, item_ref),
    ).rowcount > 0
