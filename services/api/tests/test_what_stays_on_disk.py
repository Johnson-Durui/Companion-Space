"""What this computer keeps of a course, and what goes when the student says so."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

from app.api.deps import get_container
from app.llm import cache
from app.llm.cache import LLMResult, put_cached
from app.llm.gateway import LLMGateway
from app.providers.base import Message, StreamChunk
from app.services import provider_registry
from app.services.jobs import JobRunner, get_job
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import VaultService
from fakes.fake_llm import Script, ScriptedProvider

NOW = datetime.now(timezone.utc).isoformat()


def _kept_replies(repository) -> list[str]:
    with repository.connection() as conn:
        return sorted(row[0] for row in conn.execute("SELECT response FROM llm_cache"))


def _course(repository, name: str) -> str:
    with repository.connection() as conn:
        conn.execute(
            "INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at) VALUES (?, ?, '', '', ?, ?)",
            (name, name, NOW, NOW),
        )
    return name


@pytest.fixture
def analysed(isolated_settings, monkeypatch):
    """Two courses about which a model was asked in the background, the way an analysis does it."""
    repository = SQLiteRepository(isolated_settings)
    vault = VaultService(isolated_settings, repository)
    vault.bootstrap()
    registry = ProviderRegistryService(repository, vault)
    provider = ScriptedProvider(*(Script((StreamChunk(text=f"reply about {name}"),)) for name in ("physics", "law", "none")))
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_args, **_kwargs: provider)
    registry.save_connection(preset_id="bigmodel", api_key="isolated-unit-test-secret")
    gateway = LLMGateway(registry)
    for name in ("physics", "law"):
        _course(repository, name)

    async def ask(question: str) -> str:
        message = Message(role="user", content=question)
        return (await gateway.complete_text("analysis", "Read.", [message], cache=True)).text

    async def read_course(job, report) -> None:
        await ask(job.payload["question"])

    async def work(*jobs: tuple[str, str]) -> None:
        runner = JobRunner(repository, concurrency=1)
        runner.register("parse", read_course)
        await runner.start()
        for space_id, question in jobs:
            job = await runner.submit("parse", payload={"question": question}, space_id=space_id)
            async with asyncio.timeout(10):
                while get_job(repository, job.id).status not in {"completed", "failed"}:
                    await asyncio.sleep(0.01)
            assert get_job(repository, job.id).status == "completed"
        await runner.aclose()

    asyncio.run(work(("physics", "What is in physics?"), ("law", "What is in law?")))
    return repository, provider, work, ask


def test_what_a_model_wrote_about_a_course_goes_with_the_course(analysed):
    repository, provider, work, ask = analysed
    assert _kept_replies(repository) == ["reply about law", "reply about physics"]

    assert repository.delete_space("physics")

    assert _kept_replies(repository) == ["reply about law"]
    asyncio.run(work(("law", "What is in law?")))
    assert len(provider.calls) == 2, "the other course still has its replies and does not pay again"


def test_replies_of_unknown_origin_do_not_outlive_a_deleted_course(analysed):
    repository, _, _, ask = analysed
    asyncio.run(ask("Asked outside of any course"))
    with repository.connection() as conn:  # kept by version 1, which did not note the course
        conn.execute(
            "INSERT INTO llm_cache(key, model, response, created_at) VALUES ('0a1b2c', 'm', 'old reply about physics', ?)",
            (NOW,),
        )

    assert repository.delete_space("physics")

    assert _kept_replies(repository) == ["reply about law"]


def test_a_reply_that_comes_after_the_course_was_deleted_is_not_kept(analysed):
    repository, provider, _, ask = analysed
    async def late() -> None:
        cache.work_on_course("physics")
        repository.delete_space("physics")
        assert await ask("One more thing about physics") == "reply about none"

    asyncio.run(late())
    assert _kept_replies(repository) == ["reply about law"]


def test_a_reply_kept_while_the_page_asks_about_a_course_belongs_to_that_course(client, owner_token, monkeypatch):
    headers = {"Authorization": f"Bearer {owner_token}"}
    first, second = (
        client.post("/api/v2/courses", headers=headers, json={"name": name}).json()["id"] for name in ("A", "B")
    )
    container = get_container()
    read = container.analysis.data.course

    def read_and_keep(course_id: str):
        put_cached(container.repository, f"key-{course_id}", LLMResult(text=f"about {course_id}", model="m"))
        return read(course_id)

    monkeypatch.setattr(container.analysis.data, "course", read_and_keep)
    for course_id in (first, second):
        assert client.get(f"/api/v2/courses/{course_id}/history", headers=headers).status_code == 200
    monkeypatch.undo()
    assert client.delete(f"/api/v2/courses/{first}", headers=headers).status_code == 204
    assert _kept_replies(container.repository) == [f"about {second}"]


@pytest.fixture
def finished_class(client, owner_token):
    headers = {"Authorization": f"Bearer {owner_token}"}
    course_id = client.post("/api/v2/courses", headers=headers, json={"name": "Physics"}).json()["id"]
    repository = get_container().repository
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance, difficulty, ord,
                                            created_at, updated_at)
               VALUES ('kp', ?, 'Force', 'force', 'concept', '', 'core', 2, 1, ?, ?)""",
            (course_id, NOW, NOW),
        )
        conn.execute("INSERT INTO study_plans(id, space_id, version, status, created_at) VALUES ('plan', ?, 1, 'active', ?)",
                     (course_id, NOW))
        conn.execute(
            """INSERT INTO plan_items(id, plan_id, space_id, ord, kind, title, kp_ids_json, est_minutes)
               VALUES ('item', 'plan', ?, 0, 'lesson', 'Force', '["kp"]', 20)""",
            (course_id,),
        )
        conn.execute(
            """INSERT INTO lessons(id, space_id, plan_item_id, status, started_at, ended_at, state_json, board_json, recap_json)
               VALUES ('class', ?, 'item', 'done', ?, ?, ?, ?, ?)""",
            (course_id, NOW, NOW,
             json.dumps({"active_ms": 60000, "active_ask": {"spoken_prompt": ["WORDS of the tutor"]}}),
             json.dumps({"b1": {"id": "b1", "type": "text", "content": "WORDS on the board"}}),
             json.dumps({"summary": "You know what a force is."})),
        )
        for seq, (kind, data) in enumerate((
            ("beat.start", {"move": "EXPLAIN"}), ("say", {"text": "WORDS said"}), ("board", {"content": "WORDS on the board"}),
        ), start=1):
            conn.execute("INSERT INTO lesson_events(lesson_id, seq, gen, type, data_json, t_ms) VALUES ('class', ?, 1, ?, ?, 0)",
                         (seq, kind, json.dumps(data)))
    return headers, course_id, repository


def _lesson(client, headers, course_id) -> dict:
    return client.get(f"/api/v2/courses/{course_id}/history", headers=headers).json()["lessons"][0]


def _everything_stored(repository) -> str:
    with repository.connection() as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return "\n".join(str(tuple(row)) for table in tables for row in conn.execute(f'SELECT * FROM "{table}"'))


def test_the_words_of_a_class_can_be_deleted_and_the_results_stay(client, finished_class):
    headers, course_id, repository = finished_class
    assert _lesson(client, headers, course_id)["has_recording"] is True
    assert "WORDS" in _everything_stored(repository)

    for _ in range(2):
        assert client.delete(f"/api/v2/courses/{course_id}/history/class", headers=headers).status_code == 204

    assert "WORDS" not in _everything_stored(repository)
    after = _lesson(client, headers, course_id)
    assert after["has_recording"] is False
    assert (after["summary_first_line"], after["active_ms"]) == ("You know what a force is.", 60000)
    assert client.get("/api/v2/lessons/class/events", headers=headers).json() == []


def test_only_the_words_of_an_own_class_that_is_over_can_be_deleted(client, finished_class):
    headers, course_id, repository = finished_class
    other = client.post("/api/v2/courses", headers=headers, json={"name": "Law"}).json()["id"]
    assert client.delete(f"/api/v2/courses/{course_id}/history/class").status_code == 401
    assert client.delete(f"/api/v2/courses/{other}/history/class", headers=headers).status_code == 404
    with repository.connection() as conn:
        conn.execute("UPDATE lessons SET status = 'paused', ended_at = NULL")
    refused = client.delete(f"/api/v2/courses/{course_id}/history/class", headers=headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "lesson_not_over")
    assert "WORDS said" in _everything_stored(repository)


def test_a_class_that_was_left_early_can_go_on_after_its_words_were_deleted(client, finished_class):
    headers, course_id, repository = finished_class
    with repository.connection() as conn:
        conn.execute("UPDATE lessons SET status = 'abandoned', state_json = ?", (
            json.dumps({"stage": "teach", "seg_idx": 1, "kp_cursor": 2, "playback_after_seq": 2}),
        ))
    assert client.delete(f"/api/v2/courses/{course_id}/history/class", headers=headers).status_code == 204
    lesson = repository.reopen_abandoned_lesson(course_id, "class")
    assert (lesson["state"]["seg_idx"], lesson["state"]["kp_cursor"]) == (1, 2)
    assert "playback_after_seq" not in lesson["state"]
    assert repository.append_lesson_events(
        course_id, "class", gen=1, events=[{"type": "say", "data": {"text": "Welcome back"}, "t_ms": 0}],
        state=lesson["state"], board={}, status="active", expected_seq=lesson["seq"],
    )
    assert [row["seq"] for row in repository.list_lesson_events(course_id, "class")] == [1]
