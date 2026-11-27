"""G3a & G3c tests: focus channel, G-I5/G-I6/G-I8 invariants, rewards, reports, homework & parent dashboard."""

from __future__ import annotations

import ast
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api.deps import get_container
from app.api.routes.supervision import router as supervision_router
from app.core.config import APP_ROOT
from app.main import create_app
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.supervision.focus import (
    create_study_room_session,
    generate_tutor_call_ics,
    get_lesson_focus,
    record_focus_aggregate,
    update_study_room_session,
)
from app.supervision.reports import (
    add_parent_praise,
    assign_homework,
    generate_lesson_feedback_card,
    generate_report,
    get_parent_settings,
    list_homework,
)
from app.supervision.rewards import (
    award_xp,
    compute_level,
    detect_fresh_start,
    get_rewards_collection,
    get_rewards_state,
    record_valid_study_session,
)
from app.teaching.director import decide
from app.teaching.live import LiveLesson, _validate_focus_state
from app.teaching.runtime import LessonRuntime
from app.teaching.timers import FocusTimerTracker, focus_thresholds
from app.tracks.loader import list_tracks
from fakes.e2e import BrowserHarnessGateway, seed_classroom
from fakes.teaching import LessonTestGateway
from test_teaching_storage import _seed_plan


def _base_state(**overrides: Any) -> dict[str, Any]:
    state: dict[str, Any] = {
        "stage": "teaching",
        "seg_idx": 0,
        "kp_cursor": 1,
        "explains_since_check": 0,
        "approaches_used": [],
        "examples_used": [],
        "active_ask": None,
        "item": None,
        "items_done": {},
        "seg_clean_streak": 0,
        "probed_seg": False,
        "skip_used": False,
        "predicted_kp": False,
        "confusion_streak": 0,
        "offtopic_streak": 0,
        "unclear_streak": 0,
        "failed_items": 0,
        "backfilled": [],
        "backfill": None,
        "pending_beat": None,
        "queued": [],
        "wrap_pending": False,
        "pace": "normal",
        "style_id": "guided",
        "active_ms": 0,
    }
    state.update(overrides)
    return state


def _sample_plan() -> dict[str, Any]:
    return {
        "title": "Sample Lesson",
        "segments": [
            {
                "id": "s1",
                "kp_id": "kp1",
                "est_minutes": 5,
                "keypoints": ["point-a", "point-b"],
                "approaches": [{"kind": "intuition", "keypoint": "all", "outline": "o"}],
                "examples": [],
                "checks": ["c1"],
                "backfills": [],
            }
        ],
        "practice": [],
        "items": {
            "c1": {
                "kp_id": "kp1",
                "bank_id": "bank-c1",
                "keypoints": [0],
                "type": "choice",
                "difficulty": 1,
                "stem": "Choose the right option.",
                "answer": "A",
                "options": [{"key": "A", "text": "Yes"}, {"key": "B", "text": "No"}],
                "verify": {"status": "verified"},
            }
        },
    }


def _seed_course_with_kp(
    repository: SQLiteRepository,
    space_id: str = "course-g3",
    *,
    track_id: str | None = None,
    enrollment_extra: dict[str, Any] | None = None,
) -> None:
    now = utcnow().isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO study_spaces(id, name, topic, goal, track_id, created_at, updated_at)
               VALUES (?, 'Focus Course', 'General', 'Master fundamentals', ?, ?, ?)""",
            (space_id, track_id, now, now),
        )
        enr = {"session_minutes": 30, "weekly_days": [1, 3, 5], "preferred_time": "19:30", **(enrollment_extra or {})}
        conn.execute(
            """INSERT INTO course_enrollment(space_id, enrollment_json, interview_status, placement_status, updated_at)
               VALUES (?, ?, 'done', 'done', ?)""",
            (space_id, json.dumps(enr), now),
        )
        kp_id = f"{space_id}-kp1"
        conn.execute(
            """INSERT INTO knowledge_points(
                   id, space_id, name, norm_name, kind, summary, importance, difficulty, ord, created_at, updated_at
               ) VALUES (?, ?, 'Core Principle', 'core-principle', 'concept', 'Summary', 'core', 1, 1, ?, ?)""",
            (kp_id, space_id, now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(
                   id, space_id, kp_id, origin, purpose, type, difficulty, item_json, verify_status, reserved, created_at
               ) VALUES (?, ?, ?, 'generated', 'check', 'choice', 1, '{}', 'verified', 0, ?)""",
            (f"{space_id}-bank-verified-1", space_id, kp_id, now),
        )
        conn.execute(
            """INSERT INTO item_bank(
                   id, space_id, kp_id, origin, purpose, type, difficulty, item_json, verify_status, reserved, created_at
               ) VALUES (?, ?, ?, 'generated', 'check', 'choice', 1, '{}', 'failed', 0, ?)""",
            (f"{space_id}-bank-unverified-1", space_id, kp_id, now),
        )


def _mount_supervision_app(isolated_settings, gateway_factory=BrowserHarnessGateway):
    app = create_app(settings=isolated_settings, gateway_factory=gateway_factory)
    app.include_router(supervision_router, prefix="/api/v2")
    container = app.dependency_overrides[get_container]()
    container.vault.bootstrap()
    owner_tok = container.vault.issue_owner_token()
    parent_tok = container.vault.issue_parent_token()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    return app, client, container, owner_tok, parent_tok


# ---------------------------------------------------------------------------
# 1. G3a & G-I5: Focus Intervention Ladder (L0-L4), Intensities, Cooldowns & Caps
# ---------------------------------------------------------------------------


def test_g3a_director_l0_to_l4_ladder_cooldowns_caps_and_intensities() -> None:
    plan = _sample_plan()

    # L0: micro_check_due inserts verified CHECK when available
    l0_check = decide(_base_state(), {"type": "micro_check_due"}, {}, plan)
    assert l0_check.move == "CHECK"
    assert l0_check.args["focus_level"] == "L0"
    assert l0_check.ask == {"kind": "item", "item_id": "c1", "purpose": "check"}
    assert l0_check.state_patch["focus"]["micro_checks_count"] == 1

    # L0: when no verified check remains -> ungraded MICRO_RECAP (no item ask, zero evidence!)
    l0_recap = decide(_base_state(items_done={"c1": "correct"}), {"type": "micro_check_due"}, {}, plan)
    assert l0_recap.move == "MICRO_RECAP"
    assert l0_recap.args["ungraded"] is True
    assert "evidence" not in l0_recap.args
    assert l0_recap.ask == {"kind": "open", "purpose": "micro_recap"}

    # Replying to ungraded micro_recap NEVER emits evidence
    after_recap = decide(
        _base_state(active_ask={"kind": "open", "purpose": "micro_recap", "nudged": False}),
        {"type": "ask_reply", "purpose": "micro_recap", "value": "My summary"},
        {},
        plan,
    )
    assert "evidence" not in after_recap.args

    # L1: silent GLANCE on return after >=10s away, 60s cooldown enforced
    l1 = decide(
        _base_state(),
        {"type": "focus_event", "state": "present", "away_ms": 12_000, "source": "visibility", "now_ms": 20_000},
        {},
        plan,
    )
    assert l1.move == "GLANCE"
    assert l1.args["silent"] is True
    assert l1.ask is None
    assert "evidence" not in l1.args

    l1_cd = decide(
        _base_state(**l1.state_patch),
        {"type": "focus_event", "state": "present", "away_ms": 12_000, "source": "visibility", "now_ms": 50_000},
        {},
        plan,
    )
    assert l1_cd.move is None  # Still inside 60s cooldown

    # L2: NUDGE_FOCUS after >=30s away during explanation, 3m cooldown
    l2 = decide(
        _base_state(),
        {"type": "focus_event", "state": "away", "away_ms": 35_000, "source": "blur", "now_ms": 100_000},
        {},
        plan,
    )
    assert l2.move == "NUDGE_FOCUS"
    assert l2.args["focus_level"] == "L2"
    assert "evidence" not in l2.args

    l2_cd = decide(
        _base_state(**l2.state_patch),
        {"type": "focus_event", "state": "away", "away_ms": 35_000, "source": "blur", "now_ms": 150_000},
        {},
        plan,
    )
    assert l2_cd.move is None  # Inside 3m cooldown and <60s L3 follow-up

    # L3: CALL_NAME ungraded mini-question 60s after L2 with no response
    l3 = decide(
        _base_state(**l2.state_patch),
        {"type": "focus_event", "state": "away", "away_ms": 95_000, "source": "blur", "now_ms": 165_000},
        {},
        plan,
    )
    assert l3.move == "CALL_NAME"
    assert l3.args["focus_level"] == "L3"
    assert l3.args["ungraded"] is True
    assert l3.ask == {"kind": "open", "purpose": "focus_check"}
    assert "evidence" not in l3.args

    # L4: SUGGEST_BREAK after >=2m away -> pauses lesson with focus_break resume button
    l4 = decide(
        _base_state(),
        {"type": "focus_event", "state": "away", "away_ms": 125_000, "source": "idle", "now_ms": 400_000},
        {},
        plan,
    )
    assert l4.move == "SUGGEST_BREAK"
    assert l4.args["focus_level"] == "L4"
    assert l4.state_patch["status"] == "paused"
    assert l4.ask == {"kind": "ack", "purpose": "focus_break"}
    assert "evidence" not in l4.args

    # L3+ cap: max 3 per lesson -> 4th L3/L4 only records & sets suggest_reschedule
    capped_state = _base_state(focus={"intensity": "standard", "l3_count": 2, "l4_count": 1})
    capped = decide(
        capped_state,
        {"type": "focus_event", "state": "away", "away_ms": 150_000, "source": "idle", "now_ms": 900_000},
        {},
        plan,
    )
    assert capped.move is None
    assert capped.args["focus_capped"] is True
    assert capped.state_patch["focus"]["suggest_reschedule"] is True

    # Quiet mode: record only, never intervenes
    quiet = decide(
        _base_state(),
        {"type": "focus_event", "state": "away", "away_ms": 180_000, "intensity": "quiet", "now_ms": 500_000},
        {},
        plan,
    )
    assert quiet.move is None
    assert quiet.args["focus_recorded_only"] is True

    # Strict mode: thresholds halved (15s triggers L2, 60s triggers L4)
    strict_th = focus_thresholds(intensity="strict", micro_check_minutes=4)
    assert strict_th.l1_away_ms == 5_000
    assert strict_th.l2_away_ms == 15_000
    assert strict_th.l4_away_ms == 60_000
    assert strict_th.micro_check_ms == 120_000
    strict_l2 = decide(
        _base_state(),
        {"type": "focus_event", "state": "away", "away_ms": 16_000, "intensity": "strict", "now_ms": 50_000},
        {},
        plan,
    )
    assert strict_l2.move == "NUDGE_FOCUS"


def test_g_i5_focus_never_resets_silence_timer_never_double_nudges_awaiting_and_writes_no_evidence(
    isolated_settings,
) -> None:
    # 1. Payload validation whitelist
    assert _validate_focus_state({"state": "away", "away_ms": 5000, "source": "visibility"}) == {
        "state": "away",
        "away_ms": 5000,
        "source": "visibility",
    }
    for bad in (
        {"state": "sleeping"},
        {"state": "away", "away_ms": True},
        {"state": "away", "away_ms": -1},
        {"state": "away", "source": "gps"},
        {"state": "away", "frame_bytes": "raw-camera-data"},
    ):
        with pytest.raises(ValueError):
            _validate_focus_state(bad)

    # 2. Director awaiting invariant: NO L2/L3/L4 nudge when active_ask is present
    active_ask = {"kind": "item", "item_id": "c1", "purpose": "check", "nudged": False}
    plan = _sample_plan()
    for away_ms in (35_000, 95_000, 150_000):
        res = decide(
            _base_state(active_ask=active_ask),
            {"type": "focus_event", "state": "away", "away_ms": away_ms, "source": "visibility", "now_ms": 200_000},
            {},
            plan,
        )
        assert res.move is None
        assert res.args.get("focus_suppressed") == "awaiting"
        assert "active_ask" not in res.state_patch

    # Silent L1 GLANCE on return in awaiting does NOT mutate active_ask or emit evidence
    glance_awaiting = decide(
        _base_state(active_ask=active_ask),
        {"type": "focus_event", "state": "present", "away_ms": 12_000, "source": "visibility", "now_ms": 210_000},
        {},
        plan,
    )
    assert glance_awaiting.move == "GLANCE"
    assert glance_awaiting.args["silent"] is True
    assert "active_ask" not in glance_awaiting.state_patch
    assert "evidence" not in glance_awaiting.args

    # 3. Independent timer on LiveLesson: focus.state NEVER resets self.deadline / self.next_event!
    app = create_app(settings=isolated_settings, gateway_factory=BrowserHarnessGateway)
    container = app.dependency_overrides[get_container]()
    seed_classroom(container, "gi5")
    course_id = "browser-gi5-course"
    lesson_id = "browser-gi5-lesson"

    sent_frames: list[dict[str, Any]] = []

    class _StubSocket:
        async def send_json(self, payload: dict[str, Any]) -> None:
            sent_frames.append(payload)

    live = LiveLesson(_StubSocket(), container, course_id, lesson_id)  # type: ignore[arg-type]

    async def exercise_live() -> None:
        await live._reload()
        live.lesson["state"]["active_ask"] = active_ask
        live.lesson["status"] = "active"
        live._arm("silence", 30.0)
        original_deadline = live.deadline
        original_waiting = live.waiting

        # Focus away during awaiting: must NOT alter silence deadline or send a second nudge!
        task = await live._handle_focus_state(
            {"state": "away", "away_ms": 35_000, "source": "visibility"},
            work_busy=False,
        )
        assert task is None
        assert live.next_event == "silence"
        assert live.deadline == original_deadline
        assert live.waiting == original_waiting

        # Returning to present after 12s: silent GLANCE cue only, silence deadline STILL untouched!
        task2 = await live._handle_focus_state(
            {"state": "present", "away_ms": 12_000, "source": "visibility"},
            work_busy=False,
        )
        assert task2 is None
        assert live.next_event == "silence"
        assert live.deadline == original_deadline
        assert any(f["type"] == "cue" and f["data"].get("focus_level") == "L1" for f in sent_frames)
        assert not any(f["type"] == "say" for f in sent_frames)

    asyncio.run(exercise_live())

    # 4. Verify ZERO evidence and ZERO kp_mastery mutation, and G-I6 aggregates only in lesson_focus!
    with container.repository.connection() as conn:
        ev_count = conn.execute("SELECT COUNT(*) FROM evidence WHERE lesson_id = ?", (lesson_id,)).fetchone()[0]
        mastery_count = conn.execute("SELECT COUNT(*) FROM kp_mastery WHERE space_id = ?", (course_id,)).fetchone()[0]
        raw_focus_events = conn.execute(
            "SELECT COUNT(*) FROM lesson_events WHERE lesson_id = ? AND type LIKE '%focus%'",
            (lesson_id,),
        ).fetchone()[0]
    assert ev_count == 0
    assert mastery_count == 0
    assert raw_focus_events == 0

    focus_row = get_lesson_focus(container.repository, course_id, lesson_id)
    assert focus_row["away_count"] == 1
    assert focus_row["away_seconds"] >= 12
    assert focus_row["l1_count"] == 1
    assert focus_row["l2_count"] == 0

    # Verify independent tracker never schedules focus events while awaiting
    tracker = FocusTimerTracker(intensity="standard", micro_check_minutes=4, started_at=100.0)
    tracker.observe_state(100.0, "away", source="visibility")
    assert tracker.next_due(100.0, stage="teaching", has_active_ask=True, paused=False) is None
    due = tracker.next_due(100.0, stage="teaching", has_active_ask=False, paused=False)
    assert due is not None and due[0] == "focus_l2"


# ---------------------------------------------------------------------------
# 2. G-I8: Zero Randomness / Gacha / Purchase Routes or Code
# ---------------------------------------------------------------------------


def test_g_i8_no_random_or_purchase_mechanics_in_rewards_engine_or_routes() -> None:
    forbidden_route_terms = ("shop", "store", "buy", "purchase", "redeem", "gacha", "loot", "roll", "drop", "currency")
    for route in supervision_router.routes:
        if isinstance(route, APIRoute):
            lower_path = route.path.lower()
            for term in forbidden_route_terms:
                assert term not in lower_path, f"G-I8 forbidden route path: {route.path}"

    rewards_src = (APP_ROOT / "services" / "api" / "app" / "supervision" / "rewards.py").read_text(encoding="utf-8")
    tree = ast.parse(rewards_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "random", "G-I8 forbids random module in rewards.py"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "random", "G-I8 forbids random imports in rewards.py"


# ---------------------------------------------------------------------------
# 3. G3c: XP Rules, Pomodoro = 0 XP, 6th Same-KP Halving, Freeze Cards & 48h Recovery
# ---------------------------------------------------------------------------


def test_g3c_xp_rules_pomodoro_zero_xp_and_same_kp_halving(isolated_settings) -> None:
    repository = SQLiteRepository(isolated_settings)
    _seed_course_with_kp(repository, "course-xp")
    day1 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)

    # Zero-XP activities & Study Room Pomodoro strictly grant 0 XP
    for zero_src in ("study_duration", "idle_time", "page_stay", "ui_clicks", "pomodoro_timer"):
        res = award_xp(repository, source=zero_src, space_id="course-xp", kp_id="kp1", now=day1)
        assert res["awarded_xp"] == 0
        assert res["total_xp"] == 0

    session = create_study_room_session(
        repository,
        space_id="course-xp",
        tutor_id="tutor-xuechuan",
        goal_text="Finish chapter 1 review",
        tasks=[{"title": "Read summary", "done": False}],
        now=day1,
    )
    assert session["planned_minutes"] == 25
    assert session["xp_awarded"] == 0

    completed = update_study_room_session(
        repository,
        session["id"],
        status="completed",
        completed_minutes=25,
        report_text="Completed all summary notes",
        now=day1 + timedelta(minutes=25),
    )
    assert completed["xp_awarded"] == 0
    assert completed["stretch_break_recommended"] is True
    assert completed["focus_growth"]["focus_blocks"] == 1
    assert completed["focus_growth"]["grants_xp"] is False
    assert get_rewards_state(repository, now=day1)["total_xp"] == 0

    # Lesson complete: <60% beats = 0 XP; >=60% beats = +20 XP
    too_short = award_xp(repository, source="lesson_complete", space_id="course-xp", beats_ratio=0.4, now=day1)
    assert too_short["awarded_xp"] == 0
    valid_lesson = award_xp(repository, source="lesson_complete", space_id="course-xp", beats_ratio=0.8, now=day1)
    assert valid_lesson["awarded_xp"] == 20

    # Same-KP daily halving: first 5 items on kp1 get full +5; 6th item halves to +2
    for idx in range(5):
        r = award_xp(repository, source="clean_correct", space_id="course-xp", kp_id="kp1", now=day1)
        assert r["awarded_xp"] == 5, f"Item {idx + 1} should get full 5 XP"
        assert r["diminished"] is False

    sixth = award_xp(repository, source="clean_correct", space_id="course-xp", kp_id="kp1", now=day1)
    assert sixth["awarded_xp"] == 2
    assert sixth["diminished"] is True

    # Different KP on the same day still gets full +5
    other_kp = award_xp(repository, source="clean_correct", space_id="course-xp", kp_id="kp-other", now=day1)
    assert other_kp["awarded_xp"] == 5
    assert other_kp["diminished"] is False

    # Other Appendix D sources (hinted +2, variant +3, error_correction +5)
    assert award_xp(repository, source="hinted_correct", space_id="course-xp", kp_id="kp-other", now=day1)["awarded_xp"] == 2
    assert award_xp(repository, source="variant_correct", space_id="course-xp", kp_id="kp-other", now=day1)["awarded_xp"] == 3
    assert award_xp(repository, source="error_revision", space_id="course-xp", kp_id="kp-other", now=day1)["awarded_xp"] == 5

    # Review card +1 with daily cap 50 (no kp_id so daily cap is exercised cleanly)
    review_total = 0
    for _ in range(55):
        review_total += award_xp(repository, source="review_card", space_id="course-xp", now=day1)["awarded_xp"]
    assert review_total == 50

    # Level calculation: cumulative = 100 * n
    assert compute_level(0)["level"] == 1
    assert compute_level(199)["level"] == 1
    assert compute_level(200)["level"] == 2
    assert compute_level(350)["level"] == 3


def test_g3c_freeze_card_auto_consume_and_48h_streak_recovery(isolated_settings) -> None:
    repository = SQLiteRepository(isolated_settings)
    _seed_course_with_kp(repository, "course-streak")

    # Week 1: Mon-Thu (4 valid days -> completes default 4-day weekly goal -> earns 1 freeze card!)
    mon = datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc)
    for offset in range(4):
        res = record_valid_study_session(
            repository,
            space_id="course-streak",
            completed_lesson=True,
            now=mon + timedelta(days=offset),
        )
    assert res["daily_streak"] == 4
    assert res["weekly_streak"] == 1
    assert res["freeze_cards"] == 1
    assert res["freeze_card_earned"] is True

    # Miss Friday (day +4); study Saturday (day +5): freeze card auto-consumes, daily streak preserved & increments!
    sat = mon + timedelta(days=5)
    sat_state = get_rewards_state(repository, now=sat)
    assert sat_state["freeze_cards"] == 0
    assert sat_state["daily_streak"] == 4

    sat_res = record_valid_study_session(repository, space_id="course-streak", completed_lesson=True, now=sat)
    assert sat_res["daily_streak"] == 5
    assert sat_res["freeze_cards"] == 0

    # Now freeze_cards == 0. Miss Sunday (day +6). On Monday (day +7, 10:00 -> within 48h of Sun midnight break!):
    next_mon = mon + timedelta(days=7)
    broken_state = get_rewards_state(repository, now=next_mon)
    assert broken_state["daily_streak"] == 0
    assert broken_state["can_recover_streak"] is True
    assert broken_state["recovery_sessions"] == 0

    # Complete 2 valid sessions within 48 hours -> restores previous streak (5 + 1 = 6)!
    rec1 = record_valid_study_session(repository, space_id="course-streak", completed_lesson=True, now=next_mon)
    assert rec1["streak_recovered"] is False
    assert rec1["recovery_sessions"] == 1

    rec2 = record_valid_study_session(
        repository,
        space_id="course-streak",
        study_minutes=15,
        now=next_mon + timedelta(hours=4),
    )
    assert rec2["streak_recovered"] is True
    assert rec2["daily_streak"] == 6
    assert rec2["streak_broken_at"] is None


def test_g3c_primary_and_adult_theme_band_sprint_hiding_and_fresh_start(isolated_settings) -> None:
    tracks = list_tracks()
    primary_track = next(t for t in tracks if t.theme_band == "primary")
    adult_track = next(t for t in tracks if t.theme_band == "adult")

    repository = SQLiteRepository(isolated_settings)
    _seed_course_with_kp(repository, "course-primary", track_id=primary_track.id)
    _seed_course_with_kp(repository, "course-adult", track_id=adult_track.id)
    _seed_course_with_kp(repository, "course-sprint", track_id=primary_track.id, enrollment_extra={"sprint_mode": True})

    # Primary Pomodoro defaults to 15/5; weekly_goal_only=True, show_streak_breaks=False
    p_sess = create_study_room_session(repository, space_id="course-primary")
    assert p_sess["planned_minutes"] == 15
    assert p_sess["break_minutes"] == 5
    p_state = get_rewards_state(repository, course_id="course-primary")
    assert p_state["weekly_goal_only"] is True
    assert p_state["show_streak_breaks"] is False
    assert p_state["gamification_visible"] is True

    # Adult defaults gamification off
    a_state = get_rewards_state(repository, course_id="course-adult")
    assert a_state["gamification_enabled"] is False
    assert a_state["gamification_visible"] is False

    # Sprint mode hides ALL gamification even on primary track
    s_state = get_rewards_state(repository, course_id="course-sprint")
    assert s_state["sprint_mode_hidden"] is True
    assert s_state["gamification_visible"] is False

    # Fresh Start cards: Monday, 1st of month, Sep 1, Mar 1; none on ordinary Wed Jun 17
    mon_fs = detect_fresh_start(repository, on_date=date(2026, 6, 15))  # Monday
    assert mon_fs["is_fresh_start"] is True
    assert any(c["id"] == "fresh-start-monday" for c in mon_fs["cards"])
    assert mon_fs["collectible"] is False and mon_fs["grants_xp"] is False

    first_fs = detect_fresh_start(repository, on_date=date(2026, 7, 1))  # 1st of month
    assert any(c["id"] == "fresh-start-month" for c in first_fs["cards"])

    sep1_fs = detect_fresh_start(repository, on_date=date(2026, 9, 1))
    assert any(c["id"] == "fresh-start-semester" for c in sep1_fs["cards"])

    mar1_fs = detect_fresh_start(repository, on_date=date(2026, 3, 1))
    assert any(c["id"] == "fresh-start-semester" for c in mar1_fs["cards"])

    ordinary = detect_fresh_start(repository, on_date=date(2026, 6, 17))  # Wednesday
    assert ordinary["is_fresh_start"] is False


# ---------------------------------------------------------------------------
# 4. Homework Loop, Parent Praise Relay, Finish Lesson Feedback Card & Rewards
# ---------------------------------------------------------------------------


def test_g3_lesson_praise_relay_homework_loop_and_feedback_card_evidence_consistency(isolated_settings) -> None:
    app = create_app(settings=isolated_settings, gateway_factory=LessonTestGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository

    item = {
        "type": "numeric",
        "kp_id": "kp1",
        "bank_id": "bank-1",
        "keypoints": [0],
        "stem": "What is the next score?",
        "answer": "314",
        "verify": {"status": "verified"},
    }
    with repository.connection() as conn:
        _seed_plan(conn, "course-hw", "plan-item-hw")
        now = utcnow().isoformat()
        conn.execute(
            """INSERT INTO knowledge_points(
                   id, space_id, name, norm_name, kind, summary, importance, difficulty, ord, created_at, updated_at
               ) VALUES ('kp1', 'course-hw', 'Rule One', 'rule-one', 'concept', 'Summary', 'core', 1, 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-1', 'course-hw', 'kp1', 'generated', 'check', 'numeric', ?, 'verified', ?)""",
            (json.dumps(item), now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-bad', 'course-hw', 'kp1', 'generated', 'check', 'numeric', '{}', 'failed', ?)""",
            (now,),
        )

    plan = {
        "title": "Homework & Praise Lesson",
        "segments": [{
            "id": "s1",
            "kp_id": "kp1",
            "keypoints": ["Rule One"],
            "checks": ["q1"],
            "approaches": [{"kind": "visual", "keypoint": "all", "outline": "Read the source"}],
        }],
        "items": {"q1": item},
    }
    repository.save_lesson_plan("course-hw", "plan-item-hw", plan=plan)
    repository.upsert_course_enrollment("course-hw", {})

    # Reject unverified homework item; accept verified item
    with pytest.raises(ValueError):
        assign_homework(repository, "course-hw", title="Bad HW", kind="items", payload={"item_ids": ["bank-bad"]})
    hw = assign_homework(
        repository,
        "course-hw",
        title="Verify Rule One",
        kind="items",
        payload={"item_ids": ["bank-1"]},
        due_at="2026-12-01T12:00:00+00:00",
    )
    assert hw["status"] == "assigned"

    # Queue parent praise (no PIN!)
    add_parent_praise(repository, message="Proud of your steady focus this week!", from_label="Mom")
    assert len(get_parent_settings(repository)["pending_praise"]) == 1

    lesson = repository.create_or_resume_lesson(
        "course-hw",
        "plan-item-hw",
        state={"stage": "opening"},
        character_id="tutor-xuechuan",
    )
    lesson_id = lesson["id"]

    # Record focus aggregate (away 2 times, 120s total)
    record_focus_aggregate(repository, "course-hw", lesson_id, away_count_delta=2, away_seconds_delta=120, l2_delta=1)

    async def run_lesson() -> None:
        runtime = LessonRuntime(repository, container.gateway, "course-hw", lesson_id)
        await runtime.step({"type": "lesson_start"})
        # Verify OPEN prompt carried homework, parent praise, and guilt-free greeting policy!
        open_prompt = container.gateway.prompts[0]
        assert "Verify Rule One" in open_prompt
        assert "Proud of your steady focus this week!" in open_prompt
        assert "guilt_free_welcome" in open_prompt
        # Pending praise was consumed after OPEN committed!
        assert get_parent_settings(repository)["pending_praise"] == []

        # Teach -> Check -> Answer cleanly -> Wrap -> Finish
        await runtime.step({"type": "beat_done"})
        await runtime.step({"type": "beat_done"})
        await runtime.step({"type": "student_answer", "item_id": "q1", "value": "314", "via": "control"}, elapsed_ms=15_000)
        await runtime.step({"type": "control", "action": "end"})
        await runtime.step({"type": "beat_done"})

    try:
        asyncio.run(run_lesson())
    finally:
        container.close()

    # Check evidence-backed feedback card consistency
    card = generate_lesson_feedback_card(repository, "course-hw", lesson_id)
    with repository.connection() as conn:
        ev_rows = conn.execute("SELECT verdict, hint_level, retry FROM evidence WHERE lesson_id = ?", (lesson_id,)).fetchall()
    assert card["metrics"]["total_answered"] == len(ev_rows) == 1
    assert card["metrics"]["clean_correct_count"] == 1
    assert card["metrics"]["hinted_correct_count"] == 0
    assert card["metrics"]["incorrect_count"] == 0
    assert card["metrics"]["focus"]["away_count"] == 2
    assert card["metrics"]["focus"]["away_seconds"] == 120
    assert card["metrics"]["focus"]["l2_count"] == 1
    assert "1/1" in card["narrative"]["wechat_copy"]
    assert "2" in card["narrative"]["wechat_copy"]

    # Check homework marked checked after lesson finished
    hw_list = list_homework(repository, "course-hw")
    assert hw_list[0]["status"] == "checked"
    assert hw_list[0]["checked_at"] is not None

    # Check deterministic rewards, sticker slot 1, achievement, and story chapter 1 unlocked!
    r_state = get_rewards_state(repository)
    assert r_state["total_xp"] == 25  # +20 lesson_complete + 5 clean_correct
    assert r_state["daily_streak"] == 1

    collection = get_rewards_collection(repository, tutor_id="tutor-xuechuan")
    assert any(a["id"] == "ach-first-lesson" and a["unlocked"] for a in collection["achievements"])
    assert any(s["id"] == "sticker-xuechuan-01" and s["unlocked"] for s in collection["stickers"]["tutor-xuechuan"])
    assert any(c["tutor_id"] == "tutor-xuechuan" and c["chapter_no"] == 1 for c in collection["story_chapters"])


# ---------------------------------------------------------------------------
# 5. RFC 5545 .ics Export & 4-Week Stage Report ("1 month ago vs now")
# ---------------------------------------------------------------------------


def test_g3a_ics_calendar_export_format_and_stage_4w_report_comparison(isolated_settings) -> None:
    repository = SQLiteRepository(isolated_settings)
    _seed_course_with_kp(repository, "course-ics", enrollment_extra={"preferred_time": "20:15", "weekly_days": [1, 3, 5], "session_minutes": 40})

    ics = generate_tutor_call_ics(
        repository,
        "course-ics",
        now=datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc),
    )
    assert "\r\n" in ics
    assert ics.startswith("BEGIN:VCALENDAR\r\n")
    assert "VERSION:2.0\r\n" in ics
    assert "BEGIN:VEVENT\r\n" in ics
    assert "DTSTART:20260601T201500\r\n" in ics
    assert "DURATION:PT40M\r\n" in ics
    assert "RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR\r\n" in ics
    assert "BEGIN:VALARM\r\n" in ics
    assert "TRIGGER:-PT5M\r\n" in ics
    assert ics.endswith("END:VCALENDAR\r\n")

    # Seed evidence 35 days ago (50% accuracy, 8000ms latency) vs 3 days ago (100% accuracy, 3000ms latency)
    end_day = date(2026, 7, 1)
    old_ts = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc).isoformat()
    new_ts = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc).isoformat()
    with repository.connection() as conn:
        conn.executemany(
            """INSERT INTO evidence (
                   id, space_id, kp_id, item_ref, source, verdict, hint_level, item_type,
                   judged_by, via, retry, p_before, p_after, detail_json, created_at
               ) VALUES (?, 'course-ics', 'course-ics-kp1', 'course-ics-bank-verified-1', 'lesson_check', ?, 0, 'choice',
                         'exact', 'control', 0, 0.3, ?, ?, ?)""",
            [
                ("ev-old-1", "correct", 0.45, json.dumps({"latency_ms": 8000}), old_ts),
                ("ev-old-2", "incorrect", 0.35, json.dumps({"latency_ms": 8000}), old_ts),
                ("ev-new-1", "correct", 0.70, json.dumps({"latency_ms": 3000}), new_ts),
                ("ev-new-2", "correct", 0.85, json.dumps({"latency_ms": 3000}), new_ts),
            ],
        )

    stage = generate_report(repository, "course-ics", period_kind="stage_4w", period_end=end_day)
    assert stage["period_kind"] == "stage_4w"
    assert stage["comparison"]["label"] == "month_ago_vs_now"
    assert stage["comparison"]["previous_period"]["accuracy_rate"] == 0.5
    assert stage["comparison"]["current_period"]["accuracy_rate"] == 1.0
    assert stage["comparison"]["accuracy_delta"] == 0.5
    assert stage["comparison"]["latency_delta_ms"] == -5000.0


# ---------------------------------------------------------------------------
# 6. HTTP Router, Parent Dashboard, parent_ro Read-Only Guard, Time Capsules & Change Log
# ---------------------------------------------------------------------------


def test_g3_supervision_routes_role_guards_parent_dashboard_and_time_capsules(isolated_settings) -> None:
    _app, client, container, owner_tok, parent_tok = _mount_supervision_app(isolated_settings)
    owner_h = {"Authorization": f"Bearer {owner_tok}"}
    parent_h = {"Authorization": f"Bearer {parent_tok}"}

    _seed_course_with_kp(container.repository, "course-api")

    with client:
        # Owner configures parent settings directly (NO PIN gate!) -> logged transparently in change-log
        upd = client.patch(
            "/api/v2/parent/settings",
            headers=owner_h,
            json={
                "supervision_intensity": "strict",
                "reward_pledge": "Weekend park trip when weekly goal completes",
                "rest_22_enabled": True,
                "eye_40_enabled": False,
            },
        )
        assert upd.status_code == 200
        assert upd.json()["supervision_intensity"] == "strict"
        assert upd.json()["eye_40_enabled"] is False

        # Owner posts praise
        praise = client.post(
            "/api/v2/parent/praise",
            headers=owner_h,
            json={"message": "Great job sticking to your plan!", "from_label": "Dad"},
        )
        assert praise.status_code == 201
        assert len(praise.json()["pending_praise"]) == 1

        # Owner creates homework, study room session, report, and time capsules
        hw = client.post(
            "/api/v2/courses/course-api/homework",
            headers=owner_h,
            json={"title": "Review key concept", "kind": "offline", "due_at": "2026-12-10"},
        )
        assert hw.status_code == 201
        hw_id = hw.json()["id"]
        assert client.patch(
            f"/api/v2/courses/course-api/homework/{hw_id}",
            headers=owner_h,
            json={"status": "completed"},
        ).status_code == 200

        sr = client.post(
            "/api/v2/study-room/sessions",
            headers=owner_h,
            json={"space_id": "course-api", "goal_text": "25m focus sprint"},
        )
        assert sr.status_code == 201
        sr_id = sr.json()["id"]
        sr_done = client.patch(
            f"/api/v2/study-room/sessions/{sr_id}",
            headers=owner_h,
            json={"status": "completed", "completed_minutes": 25, "report_text": "Done!"},
        )
        assert sr_done.status_code == 200
        assert sr_done.json()["xp_awarded"] == 0

        rep = client.post(
            "/api/v2/courses/course-api/reports",
            headers=owner_h,
            json={"period_kind": "weekly"},
        )
        assert rep.status_code == 201

        # Time capsules: future sealed hides message, past unlocked shows message
        cap_future = client.post(
            "/api/v2/rewards/time-capsules",
            headers=owner_h,
            json={"space_id": "course-api", "message": "Future secret note", "unlock_date": "2099-01-01"},
        )
        assert cap_future.status_code == 201
        assert cap_future.json()["is_unlocked"] is False
        assert cap_future.json()["message"] is None

        cap_past = client.post(
            "/api/v2/rewards/time-capsules",
            headers=owner_h,
            json={"space_id": "course-api", "message": "Unlocked milestone note", "unlock_date": "2020-01-01"},
        )
        assert cap_past.status_code == 201
        assert cap_past.json()["is_unlocked"] is True
        assert cap_past.json()["message"] == "Unlocked milestone note"

        caps = client.get("/api/v2/rewards/time-capsules", headers=owner_h).json()["capsules"]
        assert len(caps) == 2

        # Transparent change log visible to both owner and parent_ro
        log_resp = client.get("/api/v2/parent/change-log", headers=parent_h)
        assert log_resp.status_code == 200
        logged_keys = {entry["setting_key"] for entry in log_resp.json()["entries"]}
        assert {"supervision_intensity", "reward_pledge", "eye_40_enabled", "pending_praise"} <= logged_keys

        # parent_ro CAN read all reporting / dashboard / calendar endpoints
        for read_path in (
            "/api/v2/parent/overview",
            "/api/v2/parent/change-log",
            "/api/v2/courses/course-api/feedback-cards",
            "/api/v2/courses/course-api/reports",
            "/api/v2/courses/course-api/homework",
            "/api/v2/courses/course-api/calendar.ics",
            "/api/v2/rewards/state",
            "/api/v2/rewards/collection",
            "/api/v2/rewards/fresh-start",
        ):
            r = client.get(read_path, headers=parent_h)
            assert r.status_code == 200, f"parent_ro should read {read_path}, got {r.status_code}"

        # parent_ro gets 403 role_forbidden on ALL writes and owner-only routes
        for method, write_path, body in (
            ("PATCH", "/api/v2/parent/settings", {"supervision_intensity": "quiet"}),
            ("POST", "/api/v2/parent/praise", {"message": "Blocked"}),
            ("PATCH", "/api/v2/rewards/settings", {"weekly_goal_days": 5}),
            ("POST", "/api/v2/courses/course-api/homework", {"title": "Blocked", "kind": "offline"}),
            ("PATCH", f"/api/v2/courses/course-api/homework/{hw_id}", {"status": "checked"}),
            ("POST", "/api/v2/courses/course-api/reports", {"period_kind": "weekly"}),
            ("POST", "/api/v2/study-room/sessions", {"goal_text": "Blocked"}),
            ("POST", "/api/v2/rewards/time-capsules", {"message": "No", "unlock_date": "2099-01-01"}),
        ):
            r = client.request(method, write_path, headers=parent_h, json=body)
            assert r.status_code == 403, f"parent_ro must be blocked on {method} {write_path}, got {r.status_code}"
            assert r.json()["code"] == "role_forbidden"


def test_g3a_live_websocket_focus_state_whitelist_l1_cue_and_gi6_aggregates(isolated_settings) -> None:
    app = create_app(settings=isolated_settings, gateway_factory=BrowserHarnessGateway)
    container = app.dependency_overrides[get_container]()
    seed_classroom(container, "wsfocus")
    course_id = "browser-wsfocus-course"
    lesson_id = "browser-wsfocus-lesson"
    room = f"/api/v2/lessons/{lesson_id}"

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000)) as client:
        container.vault.bootstrap()
        owner = container.vault.issue_owner_token()
        headers = {"Authorization": f"Bearer {owner}"}
        ticket = client.post(f"{room}/ticket", headers=headers).json()["ticket"]
        protocols = ["companion-v1", f"ticket.{ticket}"]
        origin = {"Origin": "http://127.0.0.1:8000"}

        with client.websocket_connect(f"{room}/live", subprotocols=protocols, headers=origin) as socket:
            socket.send_json({"type": "lesson.control", "data": {"action": "resume", "audio": False}})
            for _ in range(30):
                msg = socket.receive_json()
                if msg["type"] == "state":
                    break

            # Invalid focus.state (raw frame field) must be rejected cleanly
            socket.send_json({"type": "focus.state", "data": {"state": "away", "frame": "forbidden-bytes"}})
            err = socket.receive_json()
            assert err["type"] == "error"
            assert err["data"]["code"] == "lesson_action_failed"

            # Valid focus.state away -> present (>=10s) emits silent L1 cue and writes aggregates only
            socket.send_json({"type": "focus.state", "data": {"state": "away", "away_ms": 12_000, "source": "visibility"}})
            socket.send_json({"type": "focus.state", "data": {"state": "present", "away_ms": 12_000, "source": "visibility"}})
            cue = socket.receive_json()
            assert cue["type"] == "cue"
            assert cue["data"]["focus_level"] == "L1"
            assert cue["data"]["look"] == "student"

    focus = get_lesson_focus(container.repository, course_id, lesson_id)
    assert focus["away_count"] == 1
    assert focus["away_seconds"] >= 12
    assert focus["l1_count"] == 1
    with container.repository.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM evidence WHERE lesson_id = ?", (lesson_id,)).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM lesson_events WHERE lesson_id = ? AND type = 'focus.state'",
            (lesson_id,),
        ).fetchone()[0] == 0

