"""The recorder takes a real lesson through the classroom's own socket; the scorer reads what it wrote."""

import asyncio
import importlib.util
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import uvicorn

from app.teaching.sketch import read_sketch
from fakes.page_model_server import Player, create_model_server

ROOT = Path(__file__).resolve().parents[3]


def _recorder():
    spec = importlib.util.spec_from_file_location("page_lesson_recorder", ROOT / "evals/page_lesson.py")
    module = importlib.util.module_from_spec(spec)
    # The dataclass in it looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


recorder = _recorder()


@asynccontextmanager
async def _model(player: Player):
    port = recorder._free_port()
    server = uvicorn.Server(uvicorn.Config(create_model_server(player), host="127.0.0.1", port=port, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.02)
    try:
        yield recorder.Line(f"http://127.0.0.1:{port}/v1", "local", "page-player", 30)
    finally:
        server.should_exit = True
        await serving


@pytest.fixture(scope="module")
def lesson(tmp_path_factory):
    folder, player = tmp_path_factory.mktemp("rec"), Player()

    async def take() -> tuple[dict, dict]:
        async with _model(player) as line:
            made = await recorder.record("refraction", line, folder, patience=30)
            return made, await recorder.read(made, line)

    recording, reading = asyncio.run(asyncio.wait_for(take(), 90))
    return folder, player, recording, reading


def _of(recording: dict, kind: str) -> list[dict]:
    return [event["data"] for event in recording["events"] if event["type"] == kind]


def test_a_whole_lesson_is_recorded_through_the_classroom(lesson):
    folder, player, recording, _ = lesson
    moves = [data["move"] for data in _of(recording, "beat.start")]
    assert moves[0] == "OPEN" and moves[-1] == "WRAP"
    assert "ANSWER_QUESTION" in moves, "the student's own question in the middle was not taken up"
    assert [event["seq"] for event in recording["events"]] == list(range(1, len(recording["events"]) + 1))
    assert recording["recap"]["summary"].startswith("弄清了铅笔")
    assert recording["tomorrow"][0]["front"]
    assert recording["noted"] == ["以为目光从眼睛射出去，进水被折弯"]
    assert recording["page"]["marked"] and "眼睛觉察不到" in recording["page"]["text"]
    assert (folder / "page.jpg").read_bytes()[:3] == b"\xff\xd8\xff"
    assert any(read_sketch(data["content"]) for data in _of(recording, "board") if data.get("type") == "sketch")


def test_the_students_words_stand_where_they_were_said(lesson):
    _, _, recording, _ = lesson
    events = recording["events"]
    for index, event in enumerate(events):
        if event["type"] != "student":
            continue
        before = [entry["type"] for entry in events[:index] if entry["gen"] == event["gen"]]
        assert "say" in before
        assert all(entry["gen"] > event["gen"] for entry in events[index + 1:] if entry["type"] in {"say", "judge"})
    answers = [data for data in _of(recording, "student") if data.get("chose")]
    assert len(answers) == len(recording["questions"]) == 2
    assert [data["belief"] for data in _of(recording, "student")][:2] == ["holds", "wavers"]


def test_the_student_is_never_shown_the_plan_or_the_answers(lesson):
    _, player, recording, _ = lesson
    told = [json.loads(user) for part, _, user in player.told if part == "student"]
    assert told
    for payload in told:
        text = json.dumps(payload, ensure_ascii=False)
        assert set(payload) == {"student", "page", "student_asked", "lesson_so_far", "thought_before", "now"}
        assert set(payload["student"]) == {"name", "who", "believes", "because", "comes_out_as"}
        for question in recording["questions"]:
            assert question["solution"] not in text
        assert "answer" not in payload["now"]


def test_the_recording_says_what_the_tutor_had_been_told(lesson):
    _, _, recording, _ = lesson
    first = str(recording["events"][0]["gen"])
    assert recording["knew"][first]["asked"] == recording["page"]["question"]
    later = [entry for entry in recording["knew"].values() if entry.get("answers")]
    assert later and "correct" in later[-1]["answers"].values()
    assert "视线被水折弯" in json.dumps(recording["knew"], ensure_ascii=False)


def test_the_recording_names_what_it_took(lesson):
    folder, player, recording, _ = lesson
    calls = recording["made"]["calls"]
    kept = [json.loads(line) for line in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sum(calls.values()) == len(kept) == sum(player.calls.values()) - player.calls["facts"] - player.calls["teaching"]
    assert recording["model"] == "page-player" and recording["recorded_at"]
    assert "127.0.0.1" not in json.dumps(recording) and str(folder) not in json.dumps(recording)


def test_a_reader_is_told_nothing_but_the_lesson(lesson):
    _, player, recording, _ = lesson
    facts = next(user for part, _, user in player.told if part == "facts")
    assert recording["student"]["misunderstanding"] not in facts
    thoughts = {data["thinks"] for data in _of(recording, "student") if data["thinks"]}
    assert not any(thought in facts for thought in thoughts)
    assert "Explain" not in facts


def test_only_claims_with_a_true_quote_count(lesson):
    _, _, recording, reading = lesson
    row = recorder.score(recording, reading)
    assert row["misunderstanding_found"] and row["checked_understanding"]
    assert row["errors"] == [] and row["claims_without_a_quote"] == 1
    assert row["questions_asked"] == 2 and row["drawings"] >= 1 and row["belief_gone"]
    reading["teaching"]["found"]["quote"] = "老师没有说过的话"
    assert not recorder.score(recording, reading)["misunderstanding_found"]


def test_an_answer_that_was_given_away_is_found_without_a_model(lesson):
    _, _, recording, _ = lesson
    assert recorder.score(recording)["answer_said_before_try"] == []
    told = json.loads(json.dumps(recording))
    question = told["questions"][0]
    right = next(option["text"] for option in question["options"] if option["key"] == question["answer"])
    ask = next(i for i, event in enumerate(told["events"]) if event["type"] == "ask" and event["data"].get("item_id") == question["id"])
    say = max(i for i, event in enumerate(told["events"][:ask]) if event["type"] == "say")
    told["events"][say]["data"] = {"text": f"我先说了吧，{right}。"}
    assert recorder.score(told)["answer_said_before_try"] == [question["stem"]]
    assert "1 of 2" in recorder.table([recorder.score(told)])


def test_every_student_stands_on_a_page_of_the_repository():
    for path in recorder.STUDENTS.glob("*.json"):
        student = json.loads(path.read_text(encoding="utf-8"))
        assert (ROOT / student["page"]).is_file()
        assert list((ROOT / "content/characters").glob(f"*-{student['tutor'].removeprefix('tutor-')}.json"))
        html = (ROOT / student["page"]).with_suffix(".html").read_text(encoding="utf-8")
        assert recorder._squeezed(student["stuck_on"]) in recorder._squeezed(html)
        assert student["misunderstanding"] not in student["question"]
