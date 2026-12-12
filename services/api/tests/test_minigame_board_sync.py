from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_container
from app.api.routes import minigames as minigame_routes
from app.repositories.mixins.common import utcnow
from app.teaching.minigames import MinigameSessionView
from app.teaching.runtime import LessonRuntime
from test_minigames_engine import _seed_course_with_kp


@pytest.fixture()
def classroom(client: TestClient) -> tuple[str, str, str, str]:
    repository = get_container().repository
    space_id, page_kp = _seed_course_with_kp(repository)
    teacher_kp = "teacher-topic"
    deck_id = "classroom-deck"
    now = utcnow().isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO knowledge_points (
                   id, space_id, name, norm_name, kind, summary, importance, difficulty,
                   ord, status, created_at, updated_at
               ) VALUES (?, ?, 'Teacher point', 'teacher point', 'concept', '', 'core', 2, 0, 'active', ?, ?)""",
            (teacher_kp, space_id, now, now),
        )
        conn.execute(
            """INSERT INTO slide_decks (id, space_id, origin, title, status, slide_count, created_at, updated_at)
               VALUES (?, ?, 'generated', 'Two pages', 'ready', 2, ?, ?)""",
            (deck_id, space_id, now, now),
        )
        conn.executemany(
            """INSERT INTO slide_deck_pages (deck_id, space_id, slide_no, title, layout_kind, kp_ids_json)
               VALUES (?, ?, ?, ?, 'bullets', ?)""",
            [
                (deck_id, space_id, 1, "Teacher page", json.dumps([teacher_kp])),
                (deck_id, space_id, 2, "Browsed page", json.dumps([page_kp])),
            ],
        )
    plan_item_id = repository.create_point_lesson_item(space_id, teacher_kp, minutes=20)
    assert plan_item_id is not None
    saved = repository.save_lesson_plan(
        space_id, plan_item_id, plan={"items": {}, "segments": [{"kp_id": teacher_kp}]},
    )
    assert saved is not None
    lesson = repository.create_or_resume_lesson(
        space_id, plan_item_id,
        state={"stage": "teaching", "seg_idx": 0, "deck_id": deck_id, "slide_no": 1},
    )
    assert lesson is not None
    return space_id, lesson["id"], deck_id, page_kp


def test_parallel_game_board_appends_keep_the_existing_classroom_checkpoint(
    classroom: tuple[str, str, str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    space_id, lesson_id, _, page_kp = classroom
    container = get_container()
    repository = container.repository
    lesson = repository.get_lesson(space_id, lesson_id)
    assert lesson is not None
    teacher_block = {"op": "add", "id": "teacher_note", "type": "text", "content": "Teacher note"}
    teacher_events = repository.append_lesson_events(
        space_id, lesson_id, gen=1, expected_seq=0, status="active", state=lesson["state"],
        board={teacher_block["id"]: teacher_block},
        events=[{"type": "board", "data": teacher_block, "t_ms": 1}],
    )
    assert teacher_events
    views = [
        MinigameSessionView(
            id=game_id, course_id=space_id, kp_id=page_kp, mechanic="concept_match",
            verify_status="verified", status="active", public_spec={"game_id": game_id},
        )
        for game_id in ("game-00000001", "game-00000002")
    ]
    ready = Barrier(2)

    def sync_dumps(*args, **kwargs) -> str:
        payload = json.dumps(*args, **kwargs)
        ready.wait(timeout=5)
        return payload

    with monkeypatch.context() as patch:
        # Pause both routes immediately before the board write. In the old implementation
        # they have both already read the same checkpoint.
        patch.setattr(minigame_routes, "json", SimpleNamespace(dumps=sync_dumps))
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(minigame_routes._append_minigame_board_block, container, space_id, lesson_id, view)
                for view in views
            ]
            written = [future.result(timeout=10) for future in futures]

    prior_seq = teacher_events[0]["seq"]
    assert set(written) == {prior_seq + 1, prior_seq + 2}
    events = repository.list_lesson_events(space_id, lesson_id)
    assert events[0] == teacher_events[0]
    checkpoint = repository.get_lesson(space_id, lesson_id)
    assert checkpoint is not None
    assert checkpoint["state"] == lesson["state"]
    assert checkpoint["status"] == lesson["status"]
    assert checkpoint["board"][teacher_block["id"]] == teacher_block
    for view, seq in zip(views, written, strict=True):
        event = next(item for item in events if item["seq"] == seq)
        assert event["gen"] == teacher_events[0]["gen"]
        assert json.loads(event["data"]["content"])["game_id"] == view.id
        assert checkpoint["board"][event["data"]["id"]] == event["data"]
        assert minigame_routes._append_minigame_board_block(container, space_id, lesson_id, view) == seq
    assert repository.list_lesson_events(space_id, lesson_id) == events


def test_pending_teacher_turn_preserves_games_that_arrived_while_generating(classroom):
    space_id, lesson_id, _, kp_id = classroom
    container = get_container()
    repo = container.repository
    runtime = LessonRuntime(repo, container.gateway, space_id, lesson_id)
    checkpoint = repo.get_lesson(space_id, lesson_id)
    view = MinigameSessionView(
        id="game-00000003", course_id=space_id, kp_id=kp_id, mechanic="concept_match",
        verify_status="verified", status="active", public_spec={"game_id": "game-00000003"},
    )
    game_seq = minigame_routes._append_minigame_board_block(container, space_id, lesson_id, view)
    note = {"op": "add", "id": "note", "type": "text", "content": "Prepared during the game launch"}

    def commit():
        return asyncio.run(runtime._commit(
            checkpoint, 1, [{"type": "board", "data": note, "t_ms": 42}],
            {**checkpoint["state"], "playback_after_seq": checkpoint["seq"]},
            {"note": note}, status="active",
        ))

    # Strict writers still reject stale checkpoints, even if a game is the only change.
    with pytest.raises(ValueError, match="sequence"):
        repo.append_lesson_events(
            space_id, lesson_id, gen=1, expected_seq=checkpoint["seq"], state=checkpoint["state"],
            board={}, status="active", events=[{"type": "state", "data": {}, "t_ms": 42}],
        )
    sent = commit()
    saved = repo.list_lesson_events(space_id, lesson_id)
    assert sent == saved
    assert [event["seq"] for event in sent] == [game_seq, game_seq + 1, game_seq + 2]
    board = repo.get_lesson(space_id, lesson_id)["board"]
    assert board == {sent[0]["data"]["id"]: sent[0]["data"], "note": note}
    assert list(board.values()) == [event["data"] for event in sent if event["type"] == "board"]
    # A second teacher cannot overwrite the first teacher's work.
    with pytest.raises(ValueError, match="sequence"):
        commit()
    assert repo.list_lesson_events(space_id, lesson_id) == saved
    # A reconnection must not wait for a game written in the previous generation.
    after = repo.get_lesson(space_id, lesson_id)["state"]["playback_after_seq"]
    resumed = asyncio.run(runtime.step({"type": "lesson_resume"}))
    assert [row["seq"] for row in resumed] == list(range(after + 1, resumed[-1]["seq"] + 1))


def test_interrupt_keeps_game_launched_between_checkpoint_and_history(classroom, monkeypatch):
    space_id, lesson_id, _, kp_id = classroom
    container = get_container()
    repo = container.repository
    runtime = LessonRuntime(repo, container.gateway, space_id, lesson_id)
    checkpoint = repo.get_lesson(space_id, lesson_id)
    repo.append_lesson_events(
        space_id, lesson_id, gen=1, expected_seq=0, status="active", state=checkpoint["state"], board={},
        events=[{"type": "say", "data": {"text": "Opening"}, "t_ms": 1}],
    )
    view = MinigameSessionView(
        id="game-00000004", course_id=space_id, kp_id=kp_id, mechanic="concept_match",
        verify_status="verified", status="active",
        public_spec={"game_id": "game-00000004", "mechanic": "concept_match", "prompt": "Match"},
    )
    list_events = repo.list_lesson_events

    def launch_then_read(*args, **kwargs):
        minigame_routes._append_minigame_board_block(container, space_id, lesson_id, view)
        return list_events(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(repo, "list_lesson_events", launch_then_read)
        sent = asyncio.run(runtime.step({"type": "interrupt", "gen": 1, "heard_seq": 1}))
    assert [event["type"] for event in sent] == ["board", "beat.cancelled", "state"]
    board = repo.get_lesson(space_id, lesson_id)["board"]
    assert list(board.values()) == [sent[0]["data"]]
    assert list_events(space_id, lesson_id, after=1) == sent


@pytest.mark.parametrize("correct", [True, False])
def test_lesson_api_grades_against_browsed_slide_and_records_only_its_topic(
    client: TestClient, owner_token: str, classroom: tuple[str, str, str, str], correct: bool,
) -> None:
    space_id, lesson_id, deck_id, page_kp = classroom
    headers = {"Authorization": f"Bearer {owner_token}"}
    launch = client.post(
        f"/api/v2/lessons/{lesson_id}/minigames/launch", headers=headers,
        json={"deck_id": deck_id, "slide_no": 2, "mechanic": "concept_match", "emit_to_board": True},
    )
    assert launch.status_code == 200, launch.text
    game = launch.json()
    assert game["kp_id"] == page_kp
    assert game["slide_no"] == 2
    assert game["board_event_seq"] is not None
    repository = get_container().repository
    with repository.connection() as conn:
        private = conn.execute(
            "SELECT private_ref_json FROM minigame_sessions WHERE id = ?",
            (game["id"],),
        ).fetchone()
    pairs = json.loads(private["private_ref_json"])["pairs"]
    if not correct:
        choices = list(pairs.values())
        pairs = dict(zip(pairs, choices[1:] + choices[:1], strict=True))
    verdict = "correct" if correct else "incorrect"
    grade = client.post(
        f"/api/v2/minigames/{game['id']}/submit", headers=headers,
        json={"submission": {"pairs": pairs}, "finalize": True},
    )
    assert grade.status_code == 200, grade.text
    assert grade.json()["status"] == "completed"
    assert grade.json()["verdict"] == verdict
    assert grade.json()["mastery_delta"]["kp_id"] == page_kp
    with repository.connection() as conn:
        evidence = conn.execute(
            "SELECT kp_id, verdict, lesson_id FROM evidence WHERE space_id = ?", (space_id,),
        ).fetchall()
        review = conn.execute(
            "SELECT kp_id, source_lesson_id FROM review_cards WHERE space_id = ?", (space_id,),
        ).fetchall()
    assert [tuple(row) for row in evidence] == [(page_kp, verdict, lesson_id)]
    assert [tuple(row) for row in review] == ([] if correct else [(page_kp, lesson_id)])
