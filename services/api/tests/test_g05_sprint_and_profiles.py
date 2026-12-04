from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.learning.interview import TOPICS, allowed_fields, slots_for_track, topics_for_track
from app.learning.planner import PlanningPoint, build_plan
from app.learning.profiles import (
    EnrollmentSettings,
    LearnerProfile,
    SchoolExam,
    effective_target_date,
)
from app.learning.sprint import build_sprint_checklist, is_sprint_eligible
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.tracks import list_tracks


def _seed_sprint_course(
    client: TestClient,
    owner_token: str,
    repository: SQLiteRepository,
    *,
    with_reserved_paper: bool = False,
    with_due_card: bool = True,
    with_mistake: bool = True,
    as_of: date | None = None,
) -> str:
    headers = {"Authorization": f"Bearer {owner_token}"}
    course_id = client.post("/api/v2/courses", headers=headers, json={"name": "Sprint Course"}).json()["id"]
    now = utcnow().isoformat()
    past_due = ((as_of or date.today()) - timedelta(days=2)).isoformat() + "T00:00:00+00:00"
    item_payload = json.dumps({"stem": "Pick A.", "options": {"A": "Yes", "B": "No"}, "answer": "A"})
    with repository.connection() as conn:
        conn.execute("INSERT INTO units(id, space_id, title, ord) VALUES ('u1', ?, 'Unit 1', 1)", (course_id,))
        for kp_id, name, order, weight, prob, status in (
            ("kp-low", "Low Weight Topic", 1, 0.2, 0.3, "learning"),
            ("kp-high", "High Weight Topic", 2, 0.8, 0.2, "unseen"),
            ("kp-done", "Mastered Topic", 3, 0.9, 0.95, "mastered"),
        ):
            conn.execute(
                """INSERT INTO knowledge_points(id, space_id, unit_id, name, norm_name, kind, summary,
                       importance, difficulty, ord, created_at, updated_at)
                   VALUES (?, ?, 'u1', ?, ?, 'concept', ?, 'core', 2, ?, ?, ?)""",
                (kp_id, course_id, name, name.lower(), name, order, now, now),
            )
            conn.execute(
                """INSERT INTO kp_exam_stats(kp_id, space_id, n_items, score_share, recency_weight,
                       trend, types_json, novel_json, weight, updated_at)
                   VALUES (?, ?, 1, ?, 1, 'stable', '{}', '[]', ?, ?)""",
                (kp_id, course_id, weight, weight, now),
            )
            conn.execute(
                """INSERT INTO kp_mastery(space_id, kp_id, p, status, evidence_count, inferred)
                   VALUES (?, ?, ?, ?, 1, 0)""",
                (course_id, kp_id, prob, status),
            )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, difficulty,
                                     item_json, verify_status, reserved, created_at)
               VALUES ('item-1', ?, 'kp-high', 'generated', 'practice', 'choice', 2, ?, 'verified', 0, ?)""",
            (course_id, item_payload, now),
        )
        if with_due_card:
            conn.execute(
                """INSERT INTO review_cards(id, space_id, kp_id, kind, front, back, item_ref,
                                            fsrs_json, due_at, state, created_at, updated_at)
                   VALUES ('card-due', ?, 'kp-high', 'flashcard', 'Front', 'Back', NULL,
                           '{}', ?, 'review', ?, ?)""",
                (course_id, past_due, now, now),
            )
        if with_mistake:
            conn.execute(
                """INSERT INTO review_cards(id, space_id, kp_id, kind, front, back, item_ref,
                                            fsrs_json, due_at, state, created_at, updated_at)
                   VALUES ('card-wrong', ?, 'kp-high', 'item', 'Q', 'A', 'item-1',
                           '{}', ?, 'review', ?, ?)""",
                (course_id, past_due, now, now),
            )
            conn.execute(
                """INSERT INTO evidence(id, space_id, kp_id, item_ref, source, verdict,
                                        item_type, judged_by, via, p_before, p_after, created_at)
                   VALUES ('ev-wrong', ?, 'kp-high', 'item-1', 'practice', 'incorrect',
                           'choice', 'exact', 'control', 0.3, 0.2, ?)""",
                (course_id, now),
            )
    if with_reserved_paper:
        mat_resp = client.post(
            f"/api/v2/courses/{course_id}/materials/note",
            headers=headers,
            json={"title": "Reserved Exam", "content": "Exam paper body", "role": "exam", "year": 2025},
        )
        assert mat_resp.status_code == 201, mat_resp.json()
        mat_id = mat_resp.json()["id"]
        with repository.connection() as conn:
            conn.execute(
                """INSERT INTO exam_papers(id, space_id, material_id, name, year, reserved_for_mock)
                   VALUES ('paper-res', ?, ?, 'Reserved Past Paper', 2025, 1)""",
                (course_id, mat_id),
            )
    return course_id


def test_learner_profile_track_derivation_and_legacy_compatibility() -> None:
    # Legacy profile with track_id=None preserves arbitrary explicit level
    legacy = LearnerProfile(nickname="Alex", level="self_study")
    assert legacy.track_id is None
    assert legacy.level == "self_study"
    assert legacy.theme_band is None

    primary_manual = LearnerProfile(level="primary", birthday_md="02-29")
    assert primary_manual.level == "primary"
    assert primary_manual.birthday_md == "02-29"

    # Invalid calendar month-day rejected
    with pytest.raises(ValidationError):
        LearnerProfile(birthday_md="02-31")

    # Track-backed profile derives level and theme_band consistently from track.json
    for pack in list_tracks():
        sample_grade = pack.grades[0] if pack.grades else None
        profile = LearnerProfile(
            track_id=pack.id,
            grade=sample_grade,
            level="self_study",  # overridden deterministically by track_id
            theme_band="adult",  # overridden deterministically by track_id
        )
        assert profile.level == pack.learner_level
        assert profile.theme_band == pack.theme_band
        if pack.grades:
            with pytest.raises(ValidationError):
                LearnerProfile(track_id=pack.id, grade=12 if 12 not in pack.grades else 1)

    with pytest.raises(ValidationError):
        LearnerProfile(track_id="nonexistent-track")


def test_school_exam_stage_target_and_enrollment_persistence(
    client: TestClient,
    owner_token: str,
    isolated_settings,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    course_id = _seed_sprint_course(client, owner_token, repository)
    headers = {"Authorization": f"Bearer {owner_token}"}
    tracks = list_tracks()
    primary_track = next(pack for pack in tracks if pack.theme_band == "primary")
    today = date.today()
    midterm_day = today + timedelta(days=10)
    final_day = today + timedelta(days=60)

    payload = {
        "goal_type": "exam",
        "exam_name": "Term Final",
        "exam_date": final_day.isoformat(),
        "weekly_days": [1, 2, 3, 4, 5],
        "session_minutes": 20,
        "self_level": "basic",
        "track_id": primary_track.id,
        "subject_id": primary_track.subjects[0].id,
        "school_exams": [
            {"date": (today - timedelta(days=2)).isoformat(), "name": "Past Quiz"},
            {"date": midterm_day.isoformat(), "name": "Midterm Exam"},
        ],
        "local_reform_year": 2024,
        "preferred_time": "19:30",
    }
    resp = client.put(f"/api/v2/courses/{course_id}/enrollment", headers=headers, json=payload)
    assert resp.status_code == 200, resp.json()
    saved = resp.json()
    assert saved["track_id"] == primary_track.id
    assert saved["subject_id"] == primary_track.subjects[0].id
    assert saved["preferred_time"] == "19:30"

    # study_spaces columns synced in SQLite
    with repository.connection() as conn:
        row = conn.execute("SELECT track_id, subject_id FROM study_spaces WHERE id = ?", (course_id,)).fetchone()
    assert row["track_id"] == primary_track.id
    assert row["subject_id"] == primary_track.subjects[0].id

    # Effective target picks nearer upcoming school exam over later course exam_date
    settings = EnrollmentSettings.model_validate(payload)
    eff_date, eff_name, is_school = effective_target_date(settings, today)
    assert (eff_date, eff_name, is_school) == (midterm_day, "Midterm Exam", True)

    # Dashboard surfaces school exam countdown + sprint eligibility
    dash_resp = client.get("/api/v2/courses/dashboard", headers=headers)
    assert dash_resp.status_code == 200
    dash = next(item for item in dash_resp.json() if item["course_id"] == course_id)
    assert dash["track_id"] == primary_track.id
    assert dash["subject_id"] == primary_track.subjects[0].id
    assert dash["next_school_exam_name"] == "Midterm Exam"
    assert dash["next_school_exam_date"] == midterm_day.isoformat()
    assert dash["next_school_exam_days"] == 10
    assert dash["effective_target_date"] == midterm_day.isoformat()
    assert dash["sprint_eligible"] is True


def test_track_driven_interview_order_and_legacy_fallback(
    client: TestClient,
    owner_token: str,
    isolated_settings,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    course_id = _seed_sprint_course(client, owner_token, repository)
    headers = {"Authorization": f"Bearer {owner_token}"}

    # Legacy course (no track_id) uses default TOPICS
    assert topics_for_track(None) == TOPICS
    legacy_iv = client.get(f"/api/v2/courses/{course_id}/interview", headers=headers).json()
    assert legacy_iv["topics"] == list(TOPICS)

    # Pick a track whose first interview slot is exam_date (goal topic first)
    goal_first_track = next(pack for pack in list_tracks() if pack.interview_slots[0] == "exam_date")
    assert slots_for_track(goal_first_track.id) == list(goal_first_track.interview_slots)
    expected_topics = topics_for_track(goal_first_track.id)
    assert expected_topics[0] == "goal"
    assert "exam_date" in allowed_fields("goal", goal_first_track.id)

    client.put(
        f"/api/v2/courses/{course_id}/enrollment",
        headers=headers,
        json={"track_id": goal_first_track.id, "goal_type": "exam"},
    )
    tracked_iv = client.get(f"/api/v2/courses/{course_id}/interview", headers=headers).json()
    assert tracked_iv["topics"] == list(expected_topics)
    assert tracked_iv["current"] == expected_topics[0]


def test_sprint_eligibility_checklist_alternation_and_exam_eve(
    client: TestClient,
    owner_token: str,
    isolated_settings,
) -> None:
    today = date(2026, 12, 1)
    assert is_sprint_eligible(date(2026, 12, 31), today) is True
    assert is_sprint_eligible(date(2026, 12, 1), today) is True
    assert is_sprint_eligible(date(2027, 1, 1), today) is False
    assert is_sprint_eligible(date(2026, 11, 30), today) is False
    assert is_sprint_eligible(None, today) is False

    repository = SQLiteRepository(isolated_settings)
    course_id = _seed_sprint_course(client, owner_token, repository, with_reserved_paper=True, as_of=today)
    headers = {"Authorization": f"Bearer {owner_token}"}

    # Set exam 14 days out (full-paper alternation day!)
    exam_day = today + timedelta(days=14)
    client.put(
        f"/api/v2/courses/{course_id}/enrollment",
        headers=headers,
        json={"goal_type": "exam", "exam_date": exam_day.isoformat(), "session_minutes": 45},
    )
    sprint_day14 = client.get(
        f"/api/v2/courses/{course_id}/sprint",
        params={"today": today.isoformat()},
        headers=headers,
    )
    assert sprint_day14.status_code == 200
    body14 = sprint_day14.json()
    assert body14["eligible"] is True
    assert body14["sprint_mode"] is False
    assert body14["hide_gamification"] is False
    assert body14["exam_eve_checklist"] is False
    assert [item["kind"] for item in body14["items"]] == [
        "due_review",
        "mistake_redo",
        "timed_practice",
        "short_lesson",
    ]
    assert body14["items"][0]["count"] >= 1
    assert body14["items"][1]["count"] == 1
    assert body14["items"][2]["mode"] == "full_paper_practice"
    assert body14["items"][2]["has_reserved_paper"] is True
    assert body14["items"][2]["available"] is True
    assert body14["items"][3]["kp_id"] == "kp-high"
    assert 15 <= body14["items"][3]["est_minutes"] <= 20

    # Next day (13 days left) alternates to focused_practice
    sprint_day13 = build_sprint_checklist(
        repository,
        course_id,
        repository.get_course_enrollment(course_id),
        today=today + timedelta(days=1),
    )
    assert sprint_day13.items[2].mode == "focused_practice"

    # Toggle sprint_mode on -> hides gamification
    toggled = client.post(
        f"/api/v2/courses/{course_id}/sprint/toggle",
        json={"enabled": True, "today": (exam_day - timedelta(days=1)).isoformat()},
        headers=headers,
    )
    assert toggled.status_code == 200
    eve_body = toggled.json()
    assert eve_body["sprint_mode"] is True
    assert eve_body["hide_gamification"] is True
    assert eve_body["exam_eve_checklist"] is True
    assert eve_body["final_review_only"] is True
    assert eve_body["items"][3]["available"] is False


def test_final_three_days_planner_schedules_no_new_lessons_and_one_click_reschedule(
    client: TestClient,
    owner_token: str,
    isolated_settings,
) -> None:
    points = [
        PlanningPoint("kp1", "Core A", "concept", 2, 1, (), 0.6, 0.2),
        PlanningPoint("kp2", "Core B", "skill", 2, 2, ("kp1",), 0.4, 0.3),
    ]
    today = date(2026, 12, 16)
    plan_3d = build_plan(
        points,
        today=today,
        exam_date=date(2026, 12, 19),
        weekly_days=[1, 2, 3, 4, 5, 6, 7],
        session_minutes=40,
        has_practice={"kp1"},
        has_mock=True,
    )
    assert plan_3d["final_review_only"] is True
    assert all(item["kind"] != "lesson" for item in plan_3d["items"])
    assert any(item["kind"] == "review" for item in plan_3d["items"])
    assert any(item["kind"] != "lesson" and item["title"] == "Practice exam" for item in plan_3d["items"])

    # One-click reschedule API updates exam_date and rebuilds plan immediately
    repository = SQLiteRepository(isolated_settings)
    course_id = _seed_sprint_course(client, owner_token, repository, with_reserved_paper=True, as_of=today)
    headers = {"Authorization": f"Bearer {owner_token}"}
    client.put(
        f"/api/v2/courses/{course_id}/enrollment",
        headers=headers,
        json={"goal_type": "exam", "exam_date": "2027-02-01", "weekly_days": [1, 2, 3, 4, 5, 6, 7]},
    )
    initial_plan = client.post(
        f"/api/v2/courses/{course_id}/plan",
        headers=headers,
        json={"today": "2026-12-16", "reason": "setup"},
    )
    assert initial_plan.status_code == 200
    assert any(item["kind"] == "lesson" for item in initial_plan.json()["items"])

    # Reschedule exam to 3 days away -> rebuilds with zero lesson items!
    rescheduled = client.post(
        f"/api/v2/courses/{course_id}/reschedule",
        headers=headers,
        json={
            "exam_date": "2026-12-19",
            "school_exams": [SchoolExam(date=date(2026, 12, 25), name="Backup").model_dump(mode="json")],
            "today": "2026-12-16",
        },
    )
    assert rescheduled.status_code == 200, rescheduled.json()
    body = rescheduled.json()
    assert body["effective_target_date"] == "2026-12-19"
    assert body["effective_remaining_days"] == 3
    assert body["sprint_eligible"] is True
    assert body["plan"]["version"] == 2
    assert all(item["kind"] != "lesson" for item in body["plan"]["items"])
