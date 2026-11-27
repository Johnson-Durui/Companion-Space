"""G3c homework loop, evidence-backed lesson feedback cards, weekly/4-week reports, and Parent Dashboard."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from uuid import uuid4

from app.core.config import APP_ROOT
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.supervision.focus import VALID_INTENSITIES, get_lesson_focus
from app.supervision.rewards import evaluate_milestones, get_rewards_state

VALID_HOMEWORK_KINDS: frozenset[str] = frozenset({"items", "review_cards", "offline"})
VALID_HOMEWORK_STATUSES: frozenset[str] = frozenset({"assigned", "in_progress", "completed", "checked", "skipped"})
VALID_REPORT_KINDS: frozenset[str] = frozenset({"weekly", "stage_4w"})


@lru_cache(maxsize=4)
def _load_i18n() -> dict[str, str]:
    path = APP_ROOT / "services" / "api" / "app" / "i18n" / "zh-CN.json"
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _ensure_course_exists(repository: SQLiteRepository, space_id: str) -> dict[str, Any]:
    with repository.connection() as conn:
        row = conn.execute("SELECT id, name FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
    if row is None:
        raise ResourceNotFoundError("Course not found", code="course_not_found")
    return dict(row)


# ---------------------------------------------------------------------------
# Homework Assignments Loop
# ---------------------------------------------------------------------------


def _decode_homework(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "space_id": row["space_id"],
        "lesson_id": row["lesson_id"],
        "title": row["title"],
        "kind": row["kind"],
        "payload": json.loads(row["payload_json"] or "{}"),
        "due_at": row["due_at"],
        "status": row["status"],
        "checked_at": row["checked_at"],
        "created_at": row["created_at"],
    }


def assign_homework(
    repository: SQLiteRepository,
    space_id: str,
    *,
    title: str,
    kind: str = "items",
    payload: dict[str, Any] | None = None,
    due_at: str | None = None,
    lesson_id: str | None = None,
) -> dict[str, Any]:
    """Assign post-lesson homework (items must be verified in item_bank)."""
    _ensure_course_exists(repository, space_id)
    clean_title = title.strip()
    if not clean_title or len(clean_title) > 200:
        raise CodedValueError("invalid_homework_title", "Homework title must be 1 to 200 characters.")
    if kind not in VALID_HOMEWORK_KINDS:
        raise CodedValueError("invalid_homework_kind", "Unsupported homework kind.")

    clean_payload = dict(payload or {})
    if kind == "items":
        item_ids = clean_payload.get("item_ids")
        if isinstance(item_ids, list) and item_ids:
            with repository.connection() as conn:
                placeholders = ",".join("?" for _ in item_ids)
                verified_rows = conn.execute(
                    f"""SELECT id FROM item_bank
                        WHERE space_id = ? AND id IN ({placeholders}) AND verify_status = 'verified'""",
                    (space_id, *item_ids),
                ).fetchall()
            verified_set = {row["id"] for row in verified_rows}
            unverified = [iid for iid in item_ids if iid not in verified_set]
            if unverified:
                raise CodedValueError(
                    "unverified_homework_items",
                    "Homework item assignments may only reference verified bank items.",
                )

    hw_id = str(uuid4())
    created_at = utcnow().isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO homework_assignments (
                   id, space_id, lesson_id, title, kind, payload_json,
                   due_at, status, checked_at, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 'assigned', NULL, ?)""",
            (
                hw_id,
                space_id,
                lesson_id,
                clean_title,
                kind,
                json.dumps(clean_payload, ensure_ascii=False),
                due_at,
                created_at,
            ),
        )
        row = conn.execute("SELECT * FROM homework_assignments WHERE id = ?", (hw_id,)).fetchone()
    return _decode_homework(row)


def list_homework(
    repository: SQLiteRepository,
    space_id: str,
    *,
    status: str | None = None,
) -> list[dict[str, Any]]:
    _ensure_course_exists(repository, space_id)
    with repository.connection() as conn:
        if status is not None:
            rows = conn.execute(
                """SELECT * FROM homework_assignments
                   WHERE space_id = ? AND status = ?
                   ORDER BY COALESCE(due_at, '9999-12-31') ASC, created_at DESC""",
                (space_id, status),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM homework_assignments
                   WHERE space_id = ?
                   ORDER BY COALESCE(due_at, '9999-12-31') ASC, created_at DESC""",
                (space_id,),
            ).fetchall()
    return [_decode_homework(row) for row in rows]


def update_homework(
    repository: SQLiteRepository,
    space_id: str,
    homework_id: str,
    *,
    status: str | None = None,
    payload: dict[str, Any] | None = None,
    due_at: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    if status is not None and status not in VALID_HOMEWORK_STATUSES:
        raise CodedValueError("invalid_homework_status", "Unsupported homework status.")
    now_iso = utcnow().isoformat()

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT * FROM homework_assignments WHERE space_id = ? AND id = ?",
            (space_id, homework_id),
        ).fetchone()
        if existing is None:
            raise ResourceNotFoundError("Homework assignment not found", code="homework_not_found")
        new_status = status or existing["status"]
        new_title = title.strip()[:200] if isinstance(title, str) and title.strip() else existing["title"]
        new_payload_json = (
            json.dumps(payload, ensure_ascii=False)
            if payload is not None
            else existing["payload_json"]
        )
        new_due = due_at if due_at is not None else existing["due_at"]
        new_checked = now_iso if new_status in {"checked", "completed"} and not existing["checked_at"] else existing["checked_at"]

        conn.execute(
            """UPDATE homework_assignments
               SET title = ?, payload_json = ?, due_at = ?, status = ?, checked_at = ?
               WHERE space_id = ? AND id = ?""",
            (new_title, new_payload_json, new_due, new_status, new_checked, space_id, homework_id),
        )
        updated = conn.execute(
            "SELECT * FROM homework_assignments WHERE space_id = ? AND id = ?",
            (space_id, homework_id),
        ).fetchone()
    return _decode_homework(updated)


def check_homework_in_lesson(repository: SQLiteRepository, space_id: str) -> list[dict[str, Any]]:
    """Return pending homework assignments to check at the start of a lesson."""
    with repository.connection() as conn:
        rows = conn.execute(
            """SELECT * FROM homework_assignments
               WHERE space_id = ? AND status IN ('assigned', 'in_progress')
               ORDER BY COALESCE(due_at, '9999-12-31') ASC, created_at ASC
               LIMIT 5""",
            (space_id,),
        ).fetchall()
    return [_decode_homework(row) for row in rows]


def sync_homework_on_lesson_finish(
    repository: SQLiteRepository,
    space_id: str,
    lesson_id: str,
    *,
    checked_homework_ids: list[str] | tuple[str, ...] = (),
    items_done: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Mark homework checked/completed when reviewed in class or all assigned items are done."""
    now_iso = utcnow().isoformat()
    done_keys = set((items_done or {}).keys())
    checked_set = set(checked_homework_ids)
    updated_items: list[dict[str, Any]] = []

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        pending = conn.execute(
            """SELECT * FROM homework_assignments
               WHERE space_id = ? AND status IN ('assigned', 'in_progress')""",
            (space_id,),
        ).fetchall()
        for row in pending:
            hw_id = row["id"]
            payload = json.loads(row["payload_json"] or "{}")
            item_ids = payload.get("item_ids") if isinstance(payload.get("item_ids"), list) else []
            all_items_covered = bool(item_ids) and all(str(iid) in done_keys for iid in item_ids)
            if hw_id in checked_set or all_items_covered:
                new_status = "completed" if all_items_covered else "checked"
                conn.execute(
                    """UPDATE homework_assignments
                       SET status = ?, checked_at = ?
                       WHERE space_id = ? AND id = ?""",
                    (new_status, now_iso, space_id, hw_id),
                )
                refreshed = conn.execute(
                    "SELECT * FROM homework_assignments WHERE id = ?",
                    (hw_id,),
                ).fetchone()
                updated_items.append(_decode_homework(refreshed))
    return updated_items


# ---------------------------------------------------------------------------
# Evening Lesson Feedback Card (Strictly Evidence + lesson_focus Backed!)
# ---------------------------------------------------------------------------


def _format_wechat_copy(metrics: dict[str, Any], narrative: dict[str, Any]) -> str:
    messages = _load_i18n()
    lines = [
        messages["feedback_card_header"].format(
            course=metrics.get("course_name") or "",
            title=metrics.get("lesson_title") or "",
        ),
        messages["feedback_card_duration"].format(minutes=metrics.get("duration_minutes", 0)),
    ]
    total = int(metrics.get("total_answered", 0))
    if total > 0:
        correct_total = int(metrics.get("clean_correct_count", 0)) + int(metrics.get("hinted_correct_count", 0))
        lines.append(
            messages["feedback_card_accuracy"].format(
                correct=correct_total,
                total=total,
                clean=int(metrics.get("clean_correct_count", 0)),
            )
        )
    else:
        lines.append(messages["feedback_card_accuracy_none"])

    focus = metrics.get("focus") or {}
    away_count = int(focus.get("away_count", 0))
    away_seconds = int(focus.get("away_seconds", 0))
    if away_count > 0 or away_seconds > 0:
        away_minutes = round(away_seconds / 60, 1)
        lines.append(
            messages["feedback_card_focus_away"].format(
                away_count=away_count,
                away_minutes=away_minutes,
            )
        )
    else:
        lines.append(messages["feedback_card_focus_clean"])

    review_created = int(metrics.get("review_cards_created", 0))
    if review_created > 0:
        lines.append(messages["feedback_card_review"].format(count=review_created))

    highlights = narrative.get("highlights") or []
    if highlights:
        lines.append(messages["feedback_card_highlights"].format(items=" / ".join(highlights[:4])))

    next_focus = narrative.get("next_focus") or []
    if next_focus:
        lines.append(messages["feedback_card_next_focus"].format(items=" / ".join(next_focus[:4])))

    summary = str(narrative.get("summary") or "").strip()
    if summary:
        lines.append(messages["feedback_card_summary"].format(summary=summary[:160]))

    return "\n".join(lines)


def generate_lesson_feedback_card(
    repository: SQLiteRepository,
    space_id: str,
    lesson_id: str,
    *,
    answers: list[dict[str, Any]] | None = None,
    cards_count: int | None = None,
    recap_summary: str | None = None,
    active_ms: int | None = None,
    plan_title: str | None = None,
) -> dict[str, Any]:
    """Compute and persist an evening feedback card strictly from evidence + lesson_focus."""
    with repository.connection() as conn:
        lesson = conn.execute(
            """SELECT l.id, l.space_id, l.plan_item_id, l.status, l.state_json, l.recap_json,
                      l.started_at, l.ended_at, s.name AS course_name, p.title AS plan_item_title
               FROM lessons l
               JOIN study_spaces s ON s.id = l.space_id
               LEFT JOIN plan_items p ON p.id = l.plan_item_id AND p.space_id = l.space_id
               WHERE l.space_id = ? AND l.id = ?""",
            (space_id, lesson_id),
        ).fetchone()
        if lesson is None:
            raise ResourceNotFoundError("Classroom not found", code="lesson_not_found")

        if answers is None:
            ev_rows = [
                dict(r)
                for r in conn.execute(
                    """SELECT item_ref, kp_id, verdict, hint_level, retry, p_before, p_after
                       FROM evidence
                       WHERE space_id = ? AND lesson_id = ?
                       ORDER BY rowid""",
                    (space_id, lesson_id),
                ).fetchall()
            ]
        else:
            ev_rows = [dict(r) for r in answers]

        db_cards = int(
            conn.execute(
                "SELECT COUNT(*) FROM review_cards WHERE space_id = ? AND source_lesson_id = ?",
                (space_id, lesson_id),
            ).fetchone()[0]
        )
        kp_names = {
            r["id"]: r["name"]
            for r in conn.execute(
                "SELECT id, name FROM knowledge_points WHERE space_id = ?",
                (space_id,),
            ).fetchall()
        }

    state_data = json.loads(lesson["state_json"] or "{}")
    recap_data = json.loads(lesson["recap_json"] or "{}") if lesson["recap_json"] else {}
    resolved_active_ms = int(active_ms if active_ms is not None else (state_data.get("active_ms") or 0))
    resolved_title = plan_title or lesson["plan_item_title"] or ""
    resolved_summary = (
        recap_summary
        if recap_summary is not None
        else str(recap_data.get("summary") or "")
    )
    review_cards_created = max(db_cards, int(cards_count or 0))

    clean_correct = 0
    hinted_correct = 0
    incorrect = 0
    dont_know = 0
    revealed = 0
    per_kp: dict[str, dict[str, Any]] = {}
    kp_order: list[str] = []
    struggled_kps: list[str] = []

    for row in ev_rows:
        verdict = str(row.get("verdict") or "")
        hint_level = int(row.get("hint_level") or 0)
        retry = bool(row.get("retry"))
        kp_id = str(row.get("kp_id") or "")
        kp_name = kp_names.get(kp_id, kp_id)

        if verdict == "correct":
            if hint_level == 0 and not retry:
                clean_correct += 1
            else:
                hinted_correct += 1
        elif verdict in {"incorrect", "partial"}:
            incorrect += 1
            if kp_name and kp_name not in struggled_kps:
                struggled_kps.append(kp_name)
        elif verdict == "dont_know":
            dont_know += 1
            if kp_name and kp_name not in struggled_kps:
                struggled_kps.append(kp_name)
        elif verdict == "revealed":
            revealed += 1
            if kp_name and kp_name not in struggled_kps:
                struggled_kps.append(kp_name)

        if kp_id:
            p_before = float(row.get("p_before") or 0.0)
            p_after = float(row.get("p_after") or 0.0)
            if kp_id not in per_kp:
                per_kp[kp_id] = {
                    "kp_id": kp_id,
                    "kp_name": kp_name,
                    "p_before": round(p_before, 4),
                    "p_after": round(p_after, 4),
                }
                kp_order.append(kp_id)
            else:
                per_kp[kp_id]["p_after"] = round(p_after, 4)

    kps_covered = []
    highlights: list[str] = []
    for kp_id in kp_order:
        entry = per_kp[kp_id]
        delta = round(entry["p_after"] - entry["p_before"], 4)
        entry["delta"] = delta
        kps_covered.append(entry)
        if delta > 0 and entry["kp_name"]:
            highlights.append(entry["kp_name"])

    total_answered = len(ev_rows)
    accuracy_rate = (
        round((clean_correct + hinted_correct) / total_answered, 4)
        if total_answered > 0
        else None
    )

    focus_agg = get_lesson_focus(repository, space_id, lesson_id)
    focus_public = {
        "away_count": int(focus_agg["away_count"]),
        "away_seconds": int(focus_agg["away_seconds"]),
        "drift_count": int(focus_agg["drift_count"]),
        "micro_checks_count": int(focus_agg["micro_checks_count"]),
        "l1_count": int(focus_agg["l1_count"]),
        "l2_count": int(focus_agg["l2_count"]),
        "l3_count": int(focus_agg["l3_count"]),
        "l4_count": int(focus_agg["l4_count"]),
        "intensity": str(focus_agg["intensity"]),
    }

    metrics = {
        "lesson_id": lesson_id,
        "space_id": space_id,
        "course_name": lesson["course_name"],
        "lesson_title": resolved_title,
        "duration_minutes": round(resolved_active_ms / 60_000, 1),
        "active_ms": resolved_active_ms,
        "total_answered": total_answered,
        "clean_correct_count": clean_correct,
        "hinted_correct_count": hinted_correct,
        "incorrect_count": incorrect,
        "dont_know_count": dont_know,
        "revealed_count": revealed,
        "accuracy_rate": accuracy_rate,
        "kps_covered": kps_covered,
        "review_cards_created": review_cards_created,
        "focus": focus_public,
    }
    narrative = {
        "summary": resolved_summary,
        "highlights": highlights,
        "next_focus": struggled_kps,
    }
    narrative["wechat_copy"] = _format_wechat_copy(metrics, narrative)

    now_iso = utcnow().isoformat()
    card_id = str(uuid4())
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO lesson_feedback_cards (
                   id, lesson_id, space_id, metrics_json, narrative_json, created_at
               ) VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(lesson_id) DO UPDATE SET
                   metrics_json = excluded.metrics_json,
                   narrative_json = excluded.narrative_json,
                   created_at = excluded.created_at""",
            (
                card_id,
                lesson_id,
                space_id,
                json.dumps(metrics, ensure_ascii=False),
                json.dumps(narrative, ensure_ascii=False),
                now_iso,
            ),
        )
        saved = conn.execute(
            "SELECT * FROM lesson_feedback_cards WHERE lesson_id = ?",
            (lesson_id,),
        ).fetchone()

    return {
        "id": saved["id"],
        "lesson_id": saved["lesson_id"],
        "space_id": saved["space_id"],
        "metrics": json.loads(saved["metrics_json"]),
        "narrative": json.loads(saved["narrative_json"]),
        "created_at": saved["created_at"],
    }


def get_lesson_feedback_card(
    repository: SQLiteRepository,
    lesson_id: str,
) -> dict[str, Any]:
    with repository.connection() as conn:
        row = conn.execute(
            "SELECT * FROM lesson_feedback_cards WHERE lesson_id = ?",
            (lesson_id,),
        ).fetchone()
    if row is not None:
        return {
            "id": row["id"],
            "lesson_id": row["lesson_id"],
            "space_id": row["space_id"],
            "metrics": json.loads(row["metrics_json"]),
            "narrative": json.loads(row["narrative_json"]),
            "created_at": row["created_at"],
        }
    space_id = repository.lesson_course(lesson_id)
    if space_id is None:
        raise ResourceNotFoundError("Classroom not found", code="lesson_not_found")
    return generate_lesson_feedback_card(repository, space_id, lesson_id)


def list_course_feedback_cards(
    repository: SQLiteRepository,
    space_id: str,
    *,
    limit: int = 30,
) -> list[dict[str, Any]]:
    _ensure_course_exists(repository, space_id)
    with repository.connection() as conn:
        rows = conn.execute(
            """SELECT * FROM lesson_feedback_cards
               WHERE space_id = ?
               ORDER BY created_at DESC
               LIMIT ?""",
            (space_id, max(1, min(100, int(limit)))),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "lesson_id": row["lesson_id"],
            "space_id": row["space_id"],
            "metrics": json.loads(row["metrics_json"]),
            "narrative": json.loads(row["narrative_json"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Weekly Report & 4-Week Stage Assessment Report ("1 month ago vs now")
# ---------------------------------------------------------------------------


def _window_metrics(
    conn: Any,
    space_id: str,
    start_day: date,
    end_day: date,
) -> dict[str, Any]:
    start_iso = start_day.isoformat()
    end_iso = end_day.isoformat()
    ev_rows = conn.execute(
        """SELECT verdict, hint_level, retry, p_before, p_after, detail_json
           FROM evidence
           WHERE space_id = ?
             AND substr(created_at, 1, 10) >= ?
             AND substr(created_at, 1, 10) <= ?""",
        (space_id, start_iso, end_iso),
    ).fetchall()

    total = len(ev_rows)
    correct = 0
    clean = 0
    latencies: list[float] = []
    p_afters: list[float] = []

    for row in ev_rows:
        if row["verdict"] == "correct":
            correct += 1
            if int(row["hint_level"] or 0) == 0 and not int(row["retry"] or 0):
                clean += 1
        p_afters.append(float(row["p_after"] or 0.0))
        detail = json.loads(row["detail_json"] or "{}") if row["detail_json"] else {}
        lat = detail.get("latency_ms") or detail.get("response_ms")
        if isinstance(lat, (int, float)) and lat > 0:
            latencies.append(float(lat))

    lesson_rows = conn.execute(
        """SELECT id, status, state_json
           FROM lessons
           WHERE space_id = ?
             AND substr(COALESCE(ended_at, started_at), 1, 10) >= ?
             AND substr(COALESCE(ended_at, started_at), 1, 10) <= ?""",
        (space_id, start_iso, end_iso),
    ).fetchall()
    lessons_completed = sum(1 for r in lesson_rows if r["status"] == "done")
    total_active_ms = sum(
        int(json.loads(r["state_json"] or "{}").get("active_ms") or 0)
        for r in lesson_rows
    )

    focus_row = conn.execute(
        """SELECT COALESCE(SUM(f.away_count), 0) AS away_count,
                  COALESCE(SUM(f.away_seconds), 0) AS away_seconds,
                  COALESCE(SUM(f.micro_checks_count), 0) AS micro_checks_count
           FROM lesson_focus f
           JOIN lessons l ON l.id = f.lesson_id
           WHERE f.space_id = ?
             AND substr(COALESCE(l.ended_at, l.started_at), 1, 10) >= ?
             AND substr(COALESCE(l.ended_at, l.started_at), 1, 10) <= ?""",
        (space_id, start_iso, end_iso),
    ).fetchone()

    review_count = int(
        conn.execute(
            """SELECT COUNT(*) FROM review_cards
               WHERE space_id = ?
                 AND substr(created_at, 1, 10) >= ?
                 AND substr(created_at, 1, 10) <= ?""",
            (space_id, start_iso, end_iso),
        ).fetchone()[0]
    )

    return {
        "period_start": start_iso,
        "period_end": end_iso,
        "lessons_completed": lessons_completed,
        "studied_minutes": round(total_active_ms / 60_000, 1),
        "total_answered": total,
        "correct_count": correct,
        "clean_correct_count": clean,
        "accuracy_rate": round(correct / total, 4) if total > 0 else None,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "avg_mastery_p": round(sum(p_afters) / len(p_afters), 4) if p_afters else None,
        "review_cards_created": review_count,
        "focus_away_count": int(focus_row["away_count"]) if focus_row else 0,
        "focus_away_seconds": int(focus_row["away_seconds"]) if focus_row else 0,
        "micro_checks_count": int(focus_row["micro_checks_count"]) if focus_row else 0,
    }


def generate_report(
    repository: SQLiteRepository,
    space_id: str,
    *,
    period_kind: str = "weekly",
    period_end: date | None = None,
) -> dict[str, Any]:
    """Generate a weekly report or 4-week stage report with '1 month ago vs now' comparison."""
    if period_kind not in VALID_REPORT_KINDS:
        raise CodedValueError("invalid_report_kind", "Report kind must be 'weekly' or 'stage_4w'.")
    course = _ensure_course_exists(repository, space_id)

    end_day = period_end or date.today()
    span_days = 7 if period_kind == "weekly" else 28
    start_day = end_day - timedelta(days=span_days - 1)
    prev_end = start_day - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span_days - 1)

    with repository.connection() as conn:
        current_metrics = _window_metrics(conn, space_id, start_day, end_day)
        previous_metrics = _window_metrics(conn, space_id, prev_start, prev_end)
        mastered_kps = int(
            conn.execute(
                "SELECT COUNT(*) FROM kp_mastery WHERE space_id = ? AND status = 'mastered'",
                (space_id,),
            ).fetchone()[0]
        )
        total_kps = int(
            conn.execute(
                "SELECT COUNT(*) FROM knowledge_points WHERE space_id = ? AND status = 'active'",
                (space_id,),
            ).fetchone()[0]
        )

    current_metrics["course_name"] = course["name"]
    current_metrics["mastered_kps"] = mastered_kps
    current_metrics["total_kps"] = total_kps

    acc_now = current_metrics["accuracy_rate"]
    acc_prev = previous_metrics["accuracy_rate"]
    lat_now = current_metrics["avg_latency_ms"]
    lat_prev = previous_metrics["avg_latency_ms"]
    p_now = current_metrics["avg_mastery_p"]
    p_prev = previous_metrics["avg_mastery_p"]

    comparison = {
        "label": "month_ago_vs_now" if period_kind == "stage_4w" else "last_week_vs_this_week",
        "previous_period": previous_metrics,
        "current_period": {
            "period_start": current_metrics["period_start"],
            "period_end": current_metrics["period_end"],
            "accuracy_rate": acc_now,
            "avg_latency_ms": lat_now,
            "avg_mastery_p": p_now,
            "lessons_completed": current_metrics["lessons_completed"],
            "studied_minutes": current_metrics["studied_minutes"],
        },
        "accuracy_delta": round(acc_now - acc_prev, 4) if acc_now is not None and acc_prev is not None else None,
        "latency_delta_ms": round(lat_now - lat_prev, 1) if lat_now is not None and lat_prev is not None else None,
        "mastery_delta": round(p_now - p_prev, 4) if p_now is not None and p_prev is not None else None,
        "lessons_delta": current_metrics["lessons_completed"] - previous_metrics["lessons_completed"],
    }

    report_id = str(uuid4())
    created_at = utcnow().isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO weekly_reports (
                   id, space_id, period_kind, period_start, period_end,
                   metrics_json, comparison_json, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                report_id,
                space_id,
                period_kind,
                start_day.isoformat(),
                end_day.isoformat(),
                json.dumps(current_metrics, ensure_ascii=False),
                json.dumps(comparison, ensure_ascii=False),
                created_at,
            ),
        )

    if period_kind == "stage_4w":
        evaluate_milestones(repository)

    return {
        "id": report_id,
        "space_id": space_id,
        "period_kind": period_kind,
        "period_start": start_day.isoformat(),
        "period_end": end_day.isoformat(),
        "metrics": current_metrics,
        "comparison": comparison,
        "created_at": created_at,
    }


def list_reports(
    repository: SQLiteRepository,
    space_id: str,
    *,
    period_kind: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    _ensure_course_exists(repository, space_id)
    with repository.connection() as conn:
        if period_kind is not None:
            rows = conn.execute(
                """SELECT * FROM weekly_reports
                   WHERE space_id = ? AND period_kind = ?
                   ORDER BY period_end DESC, created_at DESC
                   LIMIT ?""",
                (space_id, period_kind, max(1, min(100, int(limit)))),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM weekly_reports
                   WHERE space_id = ?
                   ORDER BY period_end DESC, created_at DESC
                   LIMIT ?""",
                (space_id, max(1, min(100, int(limit)))),
            ).fetchall()
    return [
        {
            "id": row["id"],
            "space_id": row["space_id"],
            "period_kind": row["period_kind"],
            "period_start": row["period_start"],
            "period_end": row["period_end"],
            "metrics": json.loads(row["metrics_json"]),
            "comparison": json.loads(row["comparison_json"] or "{}"),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Parent Dashboard Settings, Praise Relay, & Transparent Settings Change Log
# ---------------------------------------------------------------------------


def _ensure_parent_settings_row(conn: Any, now_iso: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM parent_settings WHERE id = 1").fetchone()
    if row is None:
        conn.execute(
            """INSERT OR IGNORE INTO parent_settings (
                   id, supervision_intensity, reward_pledge,
                   rest_22_enabled, eye_40_enabled, pending_praise_json, updated_at
               ) VALUES (1, 'standard', '', 1, 1, '[]', ?)""",
            (now_iso,),
        )
        row = conn.execute("SELECT * FROM parent_settings WHERE id = 1").fetchone()
    return dict(row)


def _decode_parent_settings(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "supervision_intensity": str(row["supervision_intensity"]),
        "reward_pledge": str(row["reward_pledge"] or ""),
        "rest_22_enabled": bool(row["rest_22_enabled"]),
        "eye_40_enabled": bool(row["eye_40_enabled"]),
        "pending_praise": json.loads(row["pending_praise_json"] or "[]"),
        "updated_at": row["updated_at"],
    }


def get_parent_settings(repository: SQLiteRepository) -> dict[str, Any]:
    now_iso = utcnow().isoformat()
    with repository.connection() as conn:
        row = _ensure_parent_settings_row(conn, now_iso)
    return _decode_parent_settings(row)


def update_parent_settings(
    repository: SQLiteRepository,
    *,
    actor_role: str = "owner",
    supervision_intensity: str | None = None,
    reward_pledge: str | None = None,
    rest_22_enabled: bool | None = None,
    eye_40_enabled: bool | None = None,
) -> dict[str, Any]:
    """Update parent settings and log EVERY change transparently to settings_change_log."""
    if supervision_intensity is not None and supervision_intensity not in VALID_INTENSITIES:
        raise CodedValueError(
            "invalid_supervision_intensity",
            "Supervision intensity must be quiet, standard, or strict.",
        )
    if reward_pledge is not None and len(reward_pledge) > 500:
        raise CodedValueError("invalid_reward_pledge", "Reward pledge cannot exceed 500 characters.")

    now_iso = utcnow().isoformat()
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _ensure_parent_settings_row(conn, now_iso)

        new_intensity = supervision_intensity if supervision_intensity is not None else str(current["supervision_intensity"])
        new_pledge = reward_pledge.strip() if reward_pledge is not None else str(current["reward_pledge"] or "")
        new_rest_22 = int(bool(rest_22_enabled)) if rest_22_enabled is not None else int(current["rest_22_enabled"])
        new_eye_40 = int(bool(eye_40_enabled)) if eye_40_enabled is not None else int(current["eye_40_enabled"])

        diffs: list[tuple[str, Any, Any]] = []
        if new_intensity != str(current["supervision_intensity"]):
            diffs.append(("supervision_intensity", str(current["supervision_intensity"]), new_intensity))
        if new_pledge != str(current["reward_pledge"] or ""):
            diffs.append(("reward_pledge", str(current["reward_pledge"] or ""), new_pledge))
        if bool(new_rest_22) != bool(current["rest_22_enabled"]):
            diffs.append(("rest_22_enabled", bool(current["rest_22_enabled"]), bool(new_rest_22)))
        if bool(new_eye_40) != bool(current["eye_40_enabled"]):
            diffs.append(("eye_40_enabled", bool(current["eye_40_enabled"]), bool(new_eye_40)))

        conn.execute(
            """UPDATE parent_settings
               SET supervision_intensity = ?, reward_pledge = ?,
                   rest_22_enabled = ?, eye_40_enabled = ?, updated_at = ?
               WHERE id = 1""",
            (new_intensity, new_pledge, new_rest_22, new_eye_40, now_iso),
        )
        for key, old_val, new_val in diffs:
            conn.execute(
                """INSERT INTO settings_change_log
                   (id, actor_role, setting_key, old_value_json, new_value_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid4()),
                    actor_role,
                    key,
                    json.dumps(old_val, ensure_ascii=False),
                    json.dumps(new_val, ensure_ascii=False),
                    now_iso,
                ),
            )
        updated = conn.execute("SELECT * FROM parent_settings WHERE id = 1").fetchone()
    return _decode_parent_settings(dict(updated))


def add_parent_praise(
    repository: SQLiteRepository,
    *,
    message: str,
    from_label: str = "parent",
    actor_role: str = "owner",
) -> dict[str, Any]:
    """Queue a parent praise note for the tutor to warmly relay on the next lesson start."""
    clean_msg = message.strip()
    if not clean_msg or len(clean_msg) > 200:
        raise CodedValueError("invalid_praise_message", "Praise message must be 1 to 200 characters.")
    clean_from = from_label.strip()[:40] or "parent"
    now_iso = utcnow().isoformat()
    entry = {
        "id": str(uuid4()),
        "message": clean_msg,
        "from_label": clean_from,
        "created_at": now_iso,
    }

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _ensure_parent_settings_row(conn, now_iso)
        queue = list(json.loads(current["pending_praise_json"] or "[]"))
        old_count = len(queue)
        queue.append(entry)
        queue = queue[-20:]
        conn.execute(
            "UPDATE parent_settings SET pending_praise_json = ?, updated_at = ? WHERE id = 1",
            (json.dumps(queue, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """INSERT INTO settings_change_log
               (id, actor_role, setting_key, old_value_json, new_value_json, created_at)
               VALUES (?, ?, 'pending_praise', ?, ?, ?)""",
            (
                str(uuid4()),
                actor_role,
                json.dumps({"queued": old_count}),
                json.dumps({"queued": len(queue), "from_label": clean_from}, ensure_ascii=False),
                now_iso,
            ),
        )
    return {"praise": entry, "pending_praise": queue}


def peek_pending_praise(repository: SQLiteRepository) -> list[dict[str, Any]]:
    settings = get_parent_settings(repository)
    return list(settings["pending_praise"])


def consume_pending_praise(
    repository: SQLiteRepository,
    praise_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Pop delivered praise notes from pending_praise_json after the tutor relays them."""
    now_iso = utcnow().isoformat()
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _ensure_parent_settings_row(conn, now_iso)
        queue = list(json.loads(current["pending_praise_json"] or "[]"))
        if not queue:
            return []
        if praise_ids is None:
            consumed, remaining = queue, []
        else:
            id_set = set(praise_ids)
            consumed = [item for item in queue if item.get("id") in id_set]
            remaining = [item for item in queue if item.get("id") not in id_set]
        if consumed:
            conn.execute(
                "UPDATE parent_settings SET pending_praise_json = ?, updated_at = ? WHERE id = 1",
                (json.dumps(remaining, ensure_ascii=False), now_iso),
            )
    return consumed


def list_settings_change_log(
    repository: SQLiteRepository,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        rows = conn.execute(
            """SELECT id, actor_role, setting_key, old_value_json, new_value_json, created_at
               FROM settings_change_log
               ORDER BY created_at DESC, rowid DESC
               LIMIT ?""",
            (max(1, min(200, int(limit))),),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "actor_role": row["actor_role"],
            "setting_key": row["setting_key"],
            "old_value": json.loads(row["old_value_json"]) if row["old_value_json"] is not None else None,
            "new_value": json.loads(row["new_value_json"]) if row["new_value_json"] is not None else None,
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_parent_overview(
    repository: SQLiteRepository,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read-only Parent Dashboard overview (accessible to owner & parent_ro, zero PIN/age locks)."""
    now_dt = now or utcnow()
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    cutoff = (now_dt.date() - timedelta(days=6)).isoformat()

    settings = get_parent_settings(repository)
    rewards = get_rewards_state(repository, now=now_dt)

    with repository.connection() as conn:
        card_rows = conn.execute(
            "SELECT * FROM lesson_feedback_cards ORDER BY created_at DESC LIMIT 10",
        ).fetchall()
        report_rows = conn.execute(
            "SELECT * FROM weekly_reports ORDER BY period_end DESC, created_at DESC LIMIT 5",
        ).fetchall()
        hw_counts = {
            row["status"]: int(row["n"])
            for row in conn.execute(
                "SELECT status, COUNT(*) AS n FROM homework_assignments GROUP BY status",
            ).fetchall()
        }
        focus_7d = conn.execute(
            """SELECT COUNT(*) AS lessons_tracked,
                      COALESCE(SUM(away_count), 0) AS away_count,
                      COALESCE(SUM(away_seconds), 0) AS away_seconds,
                      COALESCE(SUM(drift_count), 0) AS drift_count,
                      COALESCE(SUM(micro_checks_count), 0) AS micro_checks_count
               FROM lesson_focus
               WHERE substr(updated_at, 1, 10) >= ?""",
            (cutoff,),
        ).fetchone()
        change_log_count = int(
            conn.execute("SELECT COUNT(*) FROM settings_change_log").fetchone()[0]
        )

    return {
        "settings": settings,
        "rewards_summary": {
            "level": rewards["level"],
            "total_xp": rewards["total_xp"],
            "weekly_goal_days": rewards["weekly_goal_days"],
            "weekly_days_completed": rewards["weekly_days_completed"],
            "weekly_goal_reached": rewards["weekly_goal_reached"],
            "daily_streak": rewards["daily_streak"],
            "weekly_streak": rewards["weekly_streak"],
            "freeze_cards": rewards["freeze_cards"],
            "gamification_visible": rewards["gamification_visible"],
            "weekly_goal_only": rewards["weekly_goal_only"],
        },
        "recent_feedback_cards": [
            {
                "id": row["id"],
                "lesson_id": row["lesson_id"],
                "space_id": row["space_id"],
                "metrics": json.loads(row["metrics_json"]),
                "narrative": json.loads(row["narrative_json"]),
                "created_at": row["created_at"],
            }
            for row in card_rows
        ],
        "recent_reports": [
            {
                "id": row["id"],
                "space_id": row["space_id"],
                "period_kind": row["period_kind"],
                "period_start": row["period_start"],
                "period_end": row["period_end"],
                "metrics": json.loads(row["metrics_json"]),
                "comparison": json.loads(row["comparison_json"] or "{}"),
                "created_at": row["created_at"],
            }
            for row in report_rows
        ],
        "homework_summary": {
            "assigned": hw_counts.get("assigned", 0),
            "in_progress": hw_counts.get("in_progress", 0),
            "completed": hw_counts.get("completed", 0),
            "checked": hw_counts.get("checked", 0),
        },
        "focus_summary_7d": {
            "lessons_tracked": int(focus_7d["lessons_tracked"]) if focus_7d else 0,
            "away_count": int(focus_7d["away_count"]) if focus_7d else 0,
            "away_seconds": int(focus_7d["away_seconds"]) if focus_7d else 0,
            "drift_count": int(focus_7d["drift_count"]) if focus_7d else 0,
            "micro_checks_count": int(focus_7d["micro_checks_count"]) if focus_7d else 0,
        },
        "gentle_reminders": {
            "rest_22_enabled": settings["rest_22_enabled"],
            "eye_40_enabled": settings["eye_40_enabled"],
            "rest_22_active_now": settings["rest_22_enabled"] and now_dt.hour >= 22,
            "hard_lock": False,
        },
        "change_log_count": change_log_count,
    }
