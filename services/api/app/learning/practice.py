from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from app.core.days import day_span, local_day
from app.learning.answer_marking import MARKED, OBJECTIVE_TYPES, is_empty, mark_answer, reading_of, settle
from app.learning.evidence import option_count, record_evidence
from app.learning.review import bring_back_card
from app.repositories.question_bank import ANSWERABLE

OBJECTIVE = OBJECTIVE_TYPES


def _now(value: datetime | None = None) -> datetime:
    value = value or datetime.now(timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _item(row) -> dict:
    value = json.loads(row["item_json"])
    value.update(id=row["id"], kp_id=row["kp_id"], type=row["type"])
    value.setdefault("verify", {"status": "verified"})
    return value


def _select_items(conn, plan) -> list:
    """The questions of a practice: first what was wrong the last time, then new ones, the easy ones before the others."""
    if plan["kind"] == "mock":
        return conn.execute(
            """SELECT b.* FROM item_bank b JOIN exam_items i ON i.id = b.exam_item_id
               JOIN exam_papers p ON p.id = i.paper_id
               WHERE b.space_id = ? AND b.verify_status = 'verified' AND b.type IN (?, ?, ?, ?)
                 AND p.reserved_for_mock = 1 ORDER BY i.rowid""",
            (plan["space_id"], *OBJECTIVE),
        ).fetchall()
    kp_ids = json.loads(plan["kp_ids_json"])
    if not kp_ids:
        return []
    return conn.execute(
        """SELECT b.* FROM item_bank b WHERE b.space_id = ? AND b.kp_id IN (%s)
           AND b.verify_status = 'verified' AND b.reserved = 0 AND b.type IN (?, ?, ?, ?)
           ORDER BY COALESCE((
               SELECT CASE e.verdict WHEN 'correct' THEN 2 ELSE 0 END FROM evidence e
               WHERE e.space_id = b.space_id AND e.item_ref = b.id ORDER BY e.created_at DESC LIMIT 1
           ), 1), b.difficulty, b.id LIMIT 12""" % ",".join("?" for _ in kp_ids),
        (plan["space_id"], *kp_ids, *OBJECTIVE),
    ).fetchall()


def _latest_run(conn, plan_item_id: str) -> dict | None:
    """The run that the student sees for this plan item. One that was handed in empty is as good as none."""
    row = conn.execute(
        """SELECT r.id, r.status, r.item_refs_json, EXISTS(
               SELECT 1 FROM practice_answers a WHERE a.run_id = r.id AND COALESCE(a.verdict, '') != 'skipped'
           ) AS answered
           FROM practice_runs r WHERE r.plan_item_id = ? ORDER BY r.started_at DESC LIMIT 1""",
        (plan_item_id,),
    ).fetchone()
    return None if row is None or (row["status"] == "submitted" and not row["answered"]) else dict(row)


def preview_run(repository, plan_item_id: str) -> dict | None:
    with repository.connection() as conn:
        plan = conn.execute(
            "SELECT * FROM plan_items WHERE id = ? AND kind IN ('practice', 'mock')",
            (plan_item_id,),
        ).fetchone()
        if plan is None:
            return None
        current = _latest_run(conn, plan_item_id)
        kp_names_map = {
            row["id"]: row["name"]
            for row in conn.execute(
                "SELECT id, name FROM knowledge_points WHERE space_id = ?",
                (plan["space_id"],),
            )
        }
        if current is not None:
            refs = json.loads(current["item_refs_json"] or "[]")
            rows = (
                conn.execute(
                    "SELECT kp_id FROM item_bank WHERE id IN (%s)" % ",".join("?" for _ in refs),
                    refs,
                ).fetchall()
                if refs
                else []
            )
            item_count = len(rows)
        else:
            rows = _select_items(conn, plan)
            item_count = len(rows)
        seen_kps: list[str] = []
        for row in rows:
            kp_id = row["kp_id"]
            if kp_id and kp_id not in seen_kps:
                seen_kps.append(kp_id)
        if not seen_kps:
            for kp_id in json.loads(plan["kp_ids_json"] or "[]"):
                if kp_id and kp_id not in seen_kps:
                    seen_kps.append(kp_id)
        return {
            "plan_item_id": plan["id"],
            "course_id": plan["space_id"],
            "kind": plan["kind"],
            "title": plan["title"],
            "est_minutes": max(1, int(plan["est_minutes"] or 15)),
            "item_count": item_count,
            "kp_names": [kp_names_map.get(kp_id, kp_id) for kp_id in seen_kps],
            "active_run_id": current["id"] if current and current["status"] == "active" else None,
            "submitted_run_id": current["id"] if current and current["status"] == "submitted" else None,
        }


def start_run(repository, plan_item_id: str, *, now: datetime | None = None, restart: bool = False) -> dict | None:
    """Open the practice of a plan item: the run in progress, the last result or, on request, a new attempt."""
    started = _now(now)
    with repository.connection() as conn:
        plan = conn.execute(
            "SELECT * FROM plan_items WHERE id = ? AND kind IN ('practice', 'mock')", (plan_item_id,),
        ).fetchone()
        if plan is None:
            return None
        current = _latest_run(conn, plan_item_id)
        if current and not (restart and current["status"] == "submitted"):
            return get_run(repository, current["id"], reveal=current["status"] == "submitted")
        rows = _select_items(conn, plan)
        if not rows:
            return None
        run_id = str(uuid4())
        duration = max(1, plan["est_minutes"]) * 60
        conn.execute(
            """INSERT INTO practice_runs
               (id, space_id, plan_item_id, kind, item_refs_json, duration_seconds, status, started_at, deadline_at)
               VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)""",
            (run_id, plan["space_id"], plan_item_id, plan["kind"],
             json.dumps([row["id"] for row in rows]), duration, started.isoformat(),
             (started + timedelta(seconds=duration)).isoformat()),
        )
        conn.execute("UPDATE plan_items SET status = 'active' WHERE id = ? AND status != 'done'", (plan_item_id,))
    return get_run(repository, run_id)


def get_run(repository, run_id: str, *, reveal: bool = False) -> dict | None:
    with repository.connection() as conn:
        run = conn.execute("SELECT * FROM practice_runs WHERE id = ?", (run_id,)).fetchone()
        if run is None:
            return None
        refs = json.loads(run["item_refs_json"] or "[]")
        rows = (
            conn.execute(
                "SELECT * FROM item_bank WHERE id IN (%s)" % ",".join("?" for _ in refs), refs,
            ).fetchall()
            if refs
            else []
        )
        saved = {row["item_ref"]: dict(row) for row in conn.execute(
            "SELECT * FROM practice_answers WHERE run_id = ?", (run_id,),
        )}
        # A question that was withdrawn is shown only where it was marked while its answer still counted.
        by_id = {
            row["id"]: _item(row) for row in rows
            if row["verify_status"] != "withdrawn" or saved.get(row["id"], {}).get("verdict")
        }
        kp_names = {
            row["id"]: row["name"]
            for row in conn.execute(
                "SELECT id, name FROM knowledge_points WHERE space_id = ?",
                (run["space_id"],),
            )
        }
        opinions = {
            row["item_ref"]: {**json.loads(row["detail_json"] or "{}"), "judged_by": row["judged_by"]}
            for row in conn.execute(
                """SELECT item_ref, judged_by, detail_json FROM evidence WHERE space_id = ? AND source = 'practice'
                   AND json_extract(detail_json, '$.practice_run_id') = ?""",
                (run["space_id"], run_id),
            )
        } if reveal else {}
    present_refs = [ref for ref in refs if ref in by_id]
    items = []
    for ref in present_refs:
        item = by_id[ref]
        saved_row = saved.get(ref)
        saved_val = json.loads(saved_row["answer_json"]) if saved_row and saved_row.get("answer_json") else None
        public = {key: item.get(key) for key in ("id", "kp_id", "type", "stem", "options")}
        public["kp_name"] = kp_names.get(item.get("kp_id"), "")
        public["answer_saved"] = ref in saved
        public["saved_answer"] = saved_val
        if reveal:
            public.update(answer=item.get("answer"), solution=item.get("solution") or str(item.get("answer", "")))
        items.append(public)
    result = dict(run)
    result.pop("item_refs_json")
    result["items"] = items
    result["missing_items"] = len(refs) - len(present_refs)
    if reveal:
        result["debrief"] = [
            _debrief(by_id[ref], saved.get(ref) or {}, opinions.get(ref) or {}, kp_names) for ref in present_refs
        ]
        result["counts"] = dict(Counter(entry["verdict"] for entry in result["debrief"]))
    return result


def _debrief(item: dict, saved: dict, opinion: dict, kp_names: dict) -> dict:
    answer = json.loads(saved["answer_json"]) if saved.get("answer_json") else None
    verdict = saved.get("verdict") or "dont_know"
    marked = mark_answer(item, answer)
    return {
        "item_id": item["id"],
        "kp_id": item.get("kp_id"),
        "kp_name": kp_names.get(item.get("kp_id"), ""),
        "type": item.get("type"),
        "stem": item.get("stem", ""),
        "options": item.get("options"),
        "learner_answer": answer,
        "verdict": verdict,
        "judged_by": opinion.get("judged_by", "exact"),
        "comment": opinion.get("gap") or "",
        "note": marked.get("note") if verdict in {"correct", "unjudged"} else None,
        "reason": marked.get("reason") if verdict == "unreadable" else None,
        "expected": marked.get("expected") if verdict == "unreadable" else None,
        "score": float(saved.get("score") or 0),
        "max_score": float(saved["max_score"]) if saved.get("max_score") is not None else 1.0,
        "answer": item.get("answer"),
        "solution": item.get("solution") or str(item.get("answer", "")),
        "moves": ["CHECK"] if verdict == "correct" else ["SHOW_SOLUTION", "REEXPLAIN", "CHECK"],
    }


def get_debrief_item(repository, run_id: str, item_ref: str) -> dict | None:
    """Load the immutable, verified source used for a submitted practice result."""
    with repository.connection() as conn:
        run = conn.execute("SELECT * FROM practice_runs WHERE id = ?", (run_id,)).fetchone()
        if run is None or run["status"] != "submitted" or item_ref not in json.loads(run["item_refs_json"]):
            return None
        row = conn.execute(
            f"SELECT * FROM item_bank WHERE id = ? AND {ANSWERABLE}", (item_ref,),
        ).fetchone()
        answer = conn.execute(
            "SELECT * FROM practice_answers WHERE run_id = ? AND item_ref = ?", (run_id, item_ref),
        ).fetchone()
    if row is None or answer is None:
        return None
    item = _item(row)
    item["verify"] = {"status": "verified"}
    return {
        "item": item,
        "learner_answer": json.loads(answer["answer_json"]) if answer["answer_json"] else None,
        "verdict": answer["verdict"],
        "score": answer["score"],
        "max_score": answer["max_score"],
    }


def save_answer(repository, run_id: str, item_ref: str, answer: object, *, now: datetime | None = None) -> bool:
    submitted = _now(now)
    with repository.connection() as conn:
        run = conn.execute("SELECT * FROM practice_runs WHERE id = ?", (run_id,)).fetchone()
        if run is None or run["status"] != "active" or submitted > datetime.fromisoformat(run["deadline_at"]):
            return False
        if item_ref not in json.loads(run["item_refs_json"]):
            return False
        conn.execute(
            """INSERT INTO practice_answers(run_id, item_ref, answer_json, submitted_at)
               VALUES (?, ?, ?, ?) ON CONFLICT(run_id, item_ref) DO UPDATE SET
               answer_json = excluded.answer_json, submitted_at = excluded.submitted_at""",
            (run_id, item_ref, json.dumps(answer, ensure_ascii=False), submitted.isoformat()),
        )
    return True


def answer_reading(repository, run_id: str, item_ref: str, answer: object) -> dict[str, Any]:
    """Whether a saved answer can be read, so that the page can say what is expected right next to it."""
    with repository.connection() as conn:
        row = conn.execute(
            """SELECT b.* FROM item_bank b JOIN practice_runs r ON r.space_id = b.space_id
               WHERE r.id = ? AND b.id = ?""", (run_id, item_ref),
        ).fetchone()
    return reading_of(_item(row), answer) if row else {"status": "ok"}


def submit_run(repository, run_id: str, *, now: datetime | None = None) -> dict | None:
    """Hand in a practice. Every answer is marked by itself: none of them can stop the others.

    What was not answered is skipped, and what cannot be read or judged is not counted; neither is
    held against the student. `judge_run` can decide the open ones afterwards.
    """
    submitted = _now(now)
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        run = conn.execute("SELECT * FROM practice_runs WHERE id = ?", (run_id,)).fetchone()
        if run is None:
            return None
        if run["status"] == "active":
            answers = {row["item_ref"]: json.loads(row["answer_json"]) if row["answer_json"] else None for row in conn.execute(
                "SELECT item_ref, answer_json FROM practice_answers WHERE run_id = ?", (run_id,),
            )}
            answered = False
            for row in _rows_of(conn, run):
                answer = answers.get(row["id"])
                answered = answered or not is_empty(answer)
                conn.execute(
                    """INSERT INTO practice_answers(run_id, item_ref, answer_json, max_score, submitted_at)
                       VALUES (?, ?, ?, ?, ?) ON CONFLICT(run_id, item_ref) DO UPDATE SET max_score = excluded.max_score""",
                    (run_id, row["id"], json.dumps(answer, ensure_ascii=False), _points(conn, row), submitted.isoformat()),
                )
                result = mark_answer(_item(row), answer)
                if result.get("note") == "unit_unchecked":
                    result["verdict"] = "unjudged"  # the number is right; the unit deserves a second look
                _settle_answer(conn, run, _item(row), result, submitted)
            conn.execute(
                "UPDATE practice_runs SET status = 'submitted', submitted_at = ? WHERE id = ?",
                (submitted.isoformat(), run_id),
            )
            _add_up(conn, run_id)
            if run["plan_item_id"]:
                conn.execute(
                    "UPDATE plan_items SET status = ? WHERE id = ? AND status != 'done'",
                    ("done" if answered or not json.loads(run["item_refs_json"] or "[]") else "todo", run["plan_item_id"]),
                )
    return get_run(repository, run_id, reveal=True)


async def judge_run(
    repository, gateway, run_id: str, *, now: datetime | None = None, patience: float = 45,
) -> dict | None:
    """Let the model look at the answers that no rule could decide, and count what it can decide."""
    submitted = _now(now)
    pending = await asyncio.to_thread(_open_answers, repository, run_id)
    if pending:
        opinions = await asyncio.gather(*(
            settle(gateway, item, mark_answer(item, answer), patience=patience) for item, answer in pending
        ))
        decided = [
            (item, opinion) for (item, _), opinion in zip(pending, opinions, strict=True) if opinion["verdict"] in MARKED
        ]
        if decided:
            await asyncio.to_thread(_count_opinions, repository, run_id, decided, submitted)
    return await asyncio.to_thread(get_run, repository, run_id, reveal=True)


def _rows_of(conn, run) -> list:
    refs = json.loads(run["item_refs_json"] or "[]")
    return conn.execute(
        f"SELECT * FROM item_bank WHERE {ANSWERABLE} AND id IN (%s)" % ",".join("?" for _ in refs), refs,
    ).fetchall()


def _open_answers(repository, run_id: str) -> list[tuple[dict, object]]:
    with repository.connection() as conn:
        rows = conn.execute(
            f"""SELECT b.*, a.answer_json FROM practice_answers a JOIN item_bank b ON b.id = a.item_ref
                JOIN practice_runs r ON r.id = a.run_id
                WHERE a.run_id = ? AND a.verdict = 'unjudged' AND r.status = 'submitted' AND b.{ANSWERABLE}""", (run_id,),
        ).fetchall()
    return [(_item(row), json.loads(row["answer_json"] or "null")) for row in rows]


def _count_opinions(repository, run_id: str, decided: list[tuple[dict, dict]], now: datetime) -> None:
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        run = conn.execute("SELECT * FROM practice_runs WHERE id = ?", (run_id,)).fetchone()
        for item, result in decided:
            if conn.execute(
                "SELECT 1 FROM practice_answers WHERE run_id = ? AND item_ref = ? AND verdict = 'unjudged'",
                (run_id, item["id"]),
            ).fetchone():
                _settle_answer(conn, run, item, result, now)
        _add_up(conn, run_id)


def _points(conn, row) -> float:
    points = conn.execute("SELECT score FROM exam_items WHERE id = ?", (row["exam_item_id"],)).fetchone()
    return float(points["score"] if points and points["score"] is not None else _item(row).get("points") or 1)


def _settle_answer(conn, run, item: dict, result: dict, now: datetime) -> None:
    """Store the verdict of one answer, and what it proves if it proves anything."""
    verdict = result["verdict"]
    conn.execute(
        """UPDATE practice_answers SET verdict = ?, score = CASE ? WHEN 'correct' THEN max_score ELSE 0 END
           WHERE run_id = ? AND item_ref = ?""", (verdict, verdict, run["id"], item["id"]),
    )
    if verdict not in MARKED:
        return
    shown_today = conn.execute(
        """SELECT 1 FROM practice_answers a JOIN practice_runs r ON r.id = a.run_id
           WHERE a.item_ref = ? AND r.id != ? AND r.submitted_at >= ? AND r.submitted_at < ? LIMIT 1""",
        (item["id"], run["id"], *day_span(local_day(now))),
    ).fetchone()
    record_evidence(
        conn, run["space_id"], item["kp_id"], item_ref=item["id"], source="practice", verdict=verdict,
        item_type=item["type"], n_options=option_count(item), judged_by=result["judged_by"], now=now,
        retry=shown_today is not None,
        detail={"answer": result.get("value"), "gap": result.get("gap", ""), "practice_run_id": run["id"]},
    )
    if verdict != "correct":
        _add_wrong_card(conn, run["space_id"], item, now)


def _add_up(conn, run_id: str) -> None:
    conn.execute(
        """UPDATE practice_runs SET (score, max_score) = (
               SELECT COALESCE(SUM(score), 0), COALESCE(SUM(max_score), 0) FROM practice_answers
               WHERE run_id = ? AND verdict NOT IN ('unreadable', 'unjudged')
           ) WHERE id = ?""", (run_id, run_id),
    )


def _add_wrong_card(conn, space_id: str, item: dict, now: datetime) -> None:
    if bring_back_card(conn, space_id, item["id"], now):
        return
    conn.execute(
        """INSERT INTO review_cards(id, space_id, kp_id, kind, front, back, item_ref, due_at, state, created_at, updated_at)
           VALUES (?, ?, ?, 'item', ?, ?, ?, ?, 'pending', ?, ?)""",
        (str(uuid4()), space_id, item["kp_id"], item.get("stem", ""), item.get("solution") or str(item.get("answer", "")),
         item["id"], now.isoformat(), now.isoformat(), now.isoformat()),
    )
