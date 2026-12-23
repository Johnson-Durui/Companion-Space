"""A lesson on one page, from the first sentence to the card that comes back tomorrow."""

import asyncio
import json
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.analysis.course_data import PAGE_DESK_ID
from app.api.deps import get_container
from app.api.routes.lessons import get_lesson_recap_summary
from app.main import create_app
from app.providers.errors import ProviderUnavailableError
from app.repositories.mixins.common import utcnow
from app.teaching import one_page
from app.teaching.director import Decision
from app.teaching.misconceptions import note_answer
from app.teaching.runtime import LessonRuntime
from fakes.page_lesson import BRIEF, PageModel, connect

PAGES = Path(__file__).resolve().parents[3] / "content" / "pages"
REFRACTION = (PAGES / "refraction.pdf").read_bytes()
OTHER_PAGE = (PAGES / "conditional-probability.pdf").read_bytes()
QUESTION = "铅笔明明是直的，为什么看着断了？"


@pytest.fixture()
def container(isolated_settings, monkeypatch):
    monkeypatch.setattr(one_page, "POLL_SECONDS", 0.01)
    app = create_app(settings=isolated_settings, gateway_factory=PageModel)
    container = app.dependency_overrides[get_container]()
    connect(container, "live", "analysis")
    yield container
    container.close()


def _tagged(brief: object) -> str:
    return f"<one_page_brief>{json.dumps(brief, ensure_ascii=False)}</one_page_brief>"


async def _settled(container) -> None:
    while container.jobs._tasks:
        await asyncio.sleep(0.01)


def _plan(container, lesson: dict) -> dict:
    return container.repository.get_lesson_plan(PAGE_DESK_ID, lesson["plan_item_id"])["plan"]


def _data(prompt: str) -> str:
    """What the tutor's model was told as data, without the instruction around it."""
    return "".join(re.findall(r"<data name=.*?</data>", prompt, re.DOTALL))


class Evening:
    """One learner, one page, one lesson. The learner answers what the test tells them to."""

    def __init__(self, container, **replies) -> None:
        self.container, self.replies = container, replies
        self.moves: list[str] = []
        self.events: list[dict] = []
        self.lesson: dict = {}

    async def open(self, **request) -> None:
        source = await self.container.pages.take_in("a.pdf", REFRACTION)
        self.lesson = await self.container.pages.open_lesson(
            source["material_id"], 1, **{"question": QUESTION, **request},
        )
        self.runtime = LessonRuntime(
            self.container.repository, self.container.gateway, PAGE_DESK_ID, self.lesson["lesson_id"],
        )

    @property
    def state(self) -> dict:
        return self.container.repository.get_lesson(PAGE_DESK_ID, self.lesson["lesson_id"])["state"]

    async def step(self, event: dict) -> list[dict]:
        rows = await self.runtime.step(event)
        self.events += rows
        self.moves += [row["data"]["move"] for row in rows if row["type"] == "beat.start"]
        return rows

    async def to_the_end(self, *, most: int = 40) -> None:
        event: dict = {"type": "lesson_start"}
        for _ in range(most):
            await self.step(event)
            if self.state["stage"] == "done":
                return
            ask = self.state.get("active_ask")
            if ask is None:
                event = {"type": "beat_done"}
            elif ask["kind"] == "item":
                event = self._answer(ask)
            else:
                said = self.replies.get(ask["purpose"], "skip")
                event = (
                    {"type": "quick_action", "kind": "skip"} if said == "skip"
                    else {"type": "ask_reply", "purpose": ask["purpose"], "value": said}
                )
        raise AssertionError(f"The lesson did not end: {self.moves}")

    def _answer(self, ask: dict) -> dict:
        item = _plan(self.container, self.lesson)["items"][ask["item_id"]]
        chosen = item["answer"]
        if self.replies.get("answers") == "wrong":
            chosen = next(option["key"] for option in item["options"] if option["key"] != item["answer"])
        return {"type": "student_answer", "item_id": ask["item_id"], "value": chosen}


def _play(container, evening: Evening, *, first=None, **request) -> None:
    async def run():
        await container.jobs.start()
        try:
            await evening.open(**request)
            if first is not None:
                await first()
            await evening.to_the_end()
            await _settled(container)
        finally:
            await container.jobs.aclose()
    asyncio.run(run())


def test_the_brief_is_read_and_kept_within_bounds():
    brief = one_page.read_brief(_tagged({
        **BRIEF, "keypoints": [*BRIEF["keypoints"], "第三点", "第四点"],
        "approaches": [*BRIEF["approaches"], {"kind": "visual", "outline": "again"}, {"kind": "song", "outline": "la"}],
    }))
    assert len(brief["keypoints"]) == 3
    assert [approach["kind"] for approach in brief["approaches"]] == ["visual", "contrast", "intuition"]
    assert brief["name"] == "折射与看到的位置" and len(brief["checks"]) == 4


@pytest.mark.parametrize("change", [
    {"keypoints": []}, {"point": {}}, {"approaches": BRIEF["approaches"][:1]}, {"keypoints": "one long text"},
])
def test_a_brief_without_anything_to_explain_is_refused(change):
    with pytest.raises(ValueError):
        one_page.read_brief(_tagged({**BRIEF, **change}))


def test_a_lesson_starts_on_the_page_and_ends_with_a_question_for_tomorrow(container):
    evening = Evening(
        container, predict="水把铅笔弄弯了", probe="眼睛按直线往回看", summary="光出水的时候拐了弯，眼睛还以为它是直的",
    )
    _play(container, evening)

    assert evening.moves == [
        "OPEN", "TAKE_UP", "EXPLAIN", "CHECK", "PROBE", "CHECK", "FEEDBACK_CORRECT", "STUDENT_SUMMARY", "WRAP",
    ]
    first_board = next(row for row in evening.events if row["type"] == "board")
    assert first_board["data"]["type"] == "slide" and first_board["gen"] == 1

    lesson = container.pages.lesson(evening.lesson["id"])
    assert lesson["lesson_status"] == "done" and lesson["recap"] == "弄清了铅笔为什么看着断了。"
    assert lesson["title"] == "水里的铅笔"
    with container.repository.connection() as conn:
        cards = conn.execute("SELECT * FROM review_cards WHERE space_id = ?", (PAGE_DESK_ID,)).fetchall()
        assert conn.execute("SELECT COUNT(*) FROM study_plans WHERE status = 'active'").fetchone()[0] == 0
    # All answers were right, and still one question comes back. Tomorrow, not in two days.
    assert len(cards) == 1
    assert cards[0]["due_at"] == one_page.next_morning().isoformat()
    assert json.loads(cards[0]["source_ref_json"])["sources"][0]["page_no"] == 1
    assert container.pages.due_reviews() == 0
    assert container.pages.due_reviews(utcnow() + timedelta(days=2)) == 1


def test_the_tutor_hears_what_the_learner_asked_and_what_they_expected(container):
    evening = Evening(container, predict="水把铅笔弄弯了", summary="光拐了弯")
    _play(container, evening, passages=[2])

    opening, explaining = container.gateway.told[0], container.gateway.told[1]
    assert QUESTION in opening and "把一支铅笔斜插进" in opening
    assert "Explain nothing yet" in opening
    assert "水把铅笔弄弯了" in explaining
    # What was asked aloud is remembered, so that a reply such as "the second one" can be understood.
    assert "光在这里拐了弯。" in explaining.split("prediction_prompt")[1][:200]
    briefed = container.gateway.briefed_with[0]
    assert briefed["student_question"]["question"] == QUESTION
    assert briefed["student_question"]["marked"].startswith("把一支铅笔斜插进")


def test_wrong_answers_are_followed_up_and_come_back_tomorrow(container):
    evening = Evening(container, answers="wrong", summary="光拐了弯")
    _play(container, evening)

    # After two questions that went wrong the tutor explains again, in another way, and offers no break.
    failed = [index for index, move in enumerate(evening.moves) if move == "SHOW_SOLUTION"]
    assert evening.moves[failed[1] + 1] == "REEXPLAIN" and "BREAK" not in evening.moves
    assert evening.moves[-2:] == ["STUDENT_SUMMARY", "WRAP"]
    with container.repository.connection() as conn:
        due = {row["due_at"] for row in conn.execute("SELECT due_at FROM review_cards WHERE space_id = ?", (PAGE_DESK_ID,))}
        held = [row["text"] for row in conn.execute("SELECT text FROM misconceptions WHERE space_id = ?", (PAGE_DESK_ID,))]
    assert due == {one_page.next_morning().isoformat()}
    assert "以为眼睛能看出光拐过弯" in held


def test_a_question_whose_solution_does_not_hold_never_reaches_the_learner(container):
    evening = Evening(container, predict="不知道", summary="光拐了弯")
    _play(container, evening)

    items = _plan(container, evening.lesson)["items"]
    assert set(items) == {"q1", "q2", "q3"}
    assert all(item["verify"]["status"] == "verified" for item in items.values())
    assert items["q3"]["variant_of"] == "q1"
    stems = [row["data"].get("content", "") for row in evening.events if row["type"] == "board"]
    assert not any("被挡在课堂外面" in str(stem) for stem in stems)


def test_the_lesson_waits_for_its_plan_instead_of_making_one_up(container, monkeypatch):
    waits = []
    evening = Evening(container, predict="水把铅笔弄弯了", summary="光拐了弯")
    container.gateway.may_plan.clear()

    async def release():
        await evening.step({"type": "lesson_start"})
        real_sleep = asyncio.sleep

        async def sleep(seconds):
            waits.append(seconds)
            if len(waits) == 5:
                container.gateway.may_plan.set()
            await real_sleep(0.002)
        monkeypatch.setattr("app.teaching.runtime.asyncio.sleep", sleep)
        await evening.step({"type": "ask_reply", "purpose": "predict", "value": "水把铅笔弄弯了"})
        assert not waits
        await evening.step({"type": "beat_done"})

    async def run():
        await container.jobs.start()
        try:
            await evening.open()
            await release()
        finally:
            await container.jobs.aclose()
    asyncio.run(run())

    # The learner's guess is answered at once. Only the explanation waits for the plan.
    assert len(waits) >= 5
    assert evening.moves == ["OPEN", "TAKE_UP", "EXPLAIN"]
    assert BRIEF["keypoints"][0][:20] in container.gateway.told[-1]


def test_a_lesson_whose_plan_failed_is_still_taught_and_says_that_nothing_was_checked(container):
    container.gateway.brief = ProviderUnavailableError(provider="test", public_detail="down")
    evening = Evening(container, predict="水把铅笔弄弯了", summary="光拐了弯")
    _play(container, evening)

    assert evening.moves == ["OPEN", "TAKE_UP", "EXPLAIN", "STUDENT_SUMMARY", "WRAP"]
    plan = _plan(container, evening.lesson)
    assert plan["problem"] == "provider_unavailable" and not plan["preparing"] and plan["items"] == {}
    farewell = container.gateway.told[-1]
    assert "no question for this page passed" in farewell
    assert '"questions_asked":0' in farewell.replace(" ", "")
    with container.repository.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM review_cards").fetchone()[0] == 0


def test_a_learner_who_leaves_every_open_question_open_still_gets_a_whole_lesson(container):
    evening = Evening(container)
    _play(container, evening, question="")
    assert evening.moves[0] == "OPEN" and evening.moves[-1] == "WRAP"
    told = [_data(prompt) for prompt in container.gateway.told]
    assert '"passed":true' in told[1].replace(" ", "")
    assert not any("student_request" in data for data in told)


def test_a_question_in_between_is_answered_from_this_page_alone(container):
    evening = Evening(container, predict="水把铅笔弄弯了", summary="光拐了弯")

    async def other_page():
        await container.pages.take_text("另一页：法线是垂直于分界面的直线，这一句属于别的课。")
        await evening.step({"type": "lesson_start"})
        await evening.step({"type": "student_utterance", "intent": "question", "text": "法线是什么？"})
    _play(container, evening, first=other_page)

    answer = container.gateway.told[1]
    assert "法线是什么？" in answer and "goes beyond the page" in answer
    assert "这一句属于别的课" not in answer
    assert "入射角" in answer


def test_what_the_learner_believed_is_kept_for_another_day_and_another_page(container):
    container.gateway.belief = {"believed": "以为目光从眼睛射出去", "quote": "目光斜着进水"}
    evening = Evening(container, predict="是目光斜着\n进水就折弯了吧", summary="光从笔尖来，出水时拐了弯")
    _play(container, evening)

    # Every answer was right, so only the learner's own words can have shown it.
    assert container.pages.lesson(evening.lesson["id"])["believed"] == "以为目光从眼睛射出去"
    with container.repository.connection() as conn:
        held = [tuple(row) for row in conn.execute("SELECT text, count, resolved_at FROM misconceptions")]
    assert held == [("以为目光从眼睛射出去", 1, None)]
    recap = container.repository.get_lesson(PAGE_DESK_ID, evening.lesson["lesson_id"])["recap"]
    assert recap["own_words"] == "光从笔尖来，出水时拐了弯"
    shown = get_lesson_recap_summary(evening.lesson["lesson_id"], container, None)
    assert (shown.believed, shown.own_words) == (recap["believed"], recap["own_words"])
    assert shown.page_lesson_id == evening.lesson["id"]

    other = Evening(container, predict="不知道", summary="分母不一样")
    container.gateway.told.clear()

    async def next_page():
        await container.jobs.start()
        try:
            source = await container.pages.take_in("b.pdf", OTHER_PAGE)
            other.lesson = await container.pages.open_lesson(source["material_id"], 1, question="为什么才 16.7%？")
            await _settled(container)
        finally:
            await container.jobs.aclose()
    asyncio.run(next_page())
    plan = _plan(container, other.lesson)
    assert plan["believed_elsewhere"] == [{"page": "折射与看到的位置", "believed": "以为目光从眼睛射出去"}]
    assert container.gateway.briefed_with[-1]["learner_context"]["believed_on_other_pages"] == plan["believed_elsewhere"]
    explaining = one_page.guide_for(plan, Decision("EXPLAIN", {}, None, {}))
    assert "Only when the very same idea is at work" in explaining.instruction
    assert "believed_on_other_pages" in one_page.tell({}, plan, {})


def test_a_belief_that_the_learner_never_voiced_is_not_put_in_their_mouth(container):
    container.gateway.belief = {"believed": "以为水把铅笔压弯了", "quote": "水把铅笔压弯了"}
    evening = Evening(container, predict="是光的缘故吧", summary="光拐了弯")
    _play(container, evening)
    assert container.pages.lesson(evening.lesson["id"])["believed"] is None
    with container.repository.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM misconceptions").fetchone()[0] == 0


def test_a_lesson_ends_with_its_question_for_tomorrow_even_when_the_model_is_gone_by_then(container):
    gone = ProviderUnavailableError(provider="test", public_detail="gone")
    container.gateway.belief = container.gateway.recap = gone
    evening = Evening(container, predict="不知道", summary="光拐了弯")
    _play(container, evening)
    lesson = container.pages.lesson(evening.lesson["id"])
    assert lesson["lesson_status"] == "done" and lesson["believed"] is None
    assert lesson["recap"] == BRIEF["point"]["summary"]
    with container.repository.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM review_cards").fetchone()[0] == 1


def test_the_page_is_told_once_and_nothing_stands_between_it_and_the_learner(container):
    evening = Evening(container, predict="水把铅笔弄弯了", summary="光拐了弯")
    _play(container, evening)
    told = [_data(prompt) for prompt in container.gateway.told]
    for data in told:
        for absent in ("slide_block_spec", "parent_praise", "pending_homework", "greeting_policy", "next_lesson_preview"):
            assert absent not in data
    explaining = told[evening.moves.index("EXPLAIN") + container.gateway.tried_again]
    assert '"starts_with"' in explaining
    # Once as the text of the page, once as the first words of a place to point at.
    assert explaining.count("笔尖反射的光从水中射到水面") == 2
    assert explaining.count("整支铅笔就像在水面处断开了") == 1


def test_the_answer_to_a_guess_starts_from_the_learners_own_words(container):
    guess = "是我看过去的视线被水折弯了吧？"
    container.gateway.spoken = {"TAKE_UP": [
        "你说对一半，光真是从笔尖来的。", "你说“视线被水折弯了”，差就差在这里：没有东西从眼睛里出去。",
    ]}
    evening = Evening(container, predict=guess, summary="光拐了弯")
    _play(container, evening)

    beat = evening.moves.index("TAKE_UP") + 1
    said = "".join(row["data"]["text"] for row in evening.events if row["gen"] == beat and row["type"] == "say")
    assert said.startswith("你说“视线被水折弯了”") and "说对一半" not in said
    second_try = container.gateway.told[2]
    assert guess in second_try and "did not pick up a single phrase of theirs" in second_try


def test_a_second_try_is_spoken_as_it_is(container):
    container.gateway.spoken = {"TAKE_UP": ["不对。", "还是不对。"]}
    evening = Evening(container, predict="是我看过去的视线被水折弯了吧？", summary="光拐了弯")
    _play(container, evening)
    said = [row["data"]["text"] for row in evening.events if row["type"] == "say"]
    assert "还是不对。" in said and "不对。" not in said and evening.moves[-1] == "WRAP"


@pytest.mark.parametrize("said, answer, picked_up", [
    ("视线进水是被折弯了，可它最后就是碰到笔尖我才看见的呀。", "你说对一半，光真是从笔尖来的。", False),
    ("视线进水是被折弯了，可它最后就是碰到笔尖我才看见的呀。", "“碰到笔尖我才看见”，差就差在这里。", True),
    ("the light bends my sight", "Your sight is not what bends.", False),
    ("the light bends my sight", "You say it bends my sight. Nothing leaves your eye.", True),
    # Too short to quote.
    ("摸空", "对，会摸空。", True), ("不知道", "那就从这里开始。", True), ("", "看图。", True),
])
def test_what_counts_as_picking_up_the_learners_words(said, answer, picked_up):
    assert one_page.takes_up(answer, said) is picked_up


def test_the_tutor_remembers_what_was_said_and_the_next_beat_can_build_on_it(container):
    evening = Evening(
        container, predict="水把铅笔弄弯了", probe="眼睛按直线往回看", summary="光出水的时候拐了弯",
    )
    _play(container, evening)
    # The second question comes straight after the reason, so its answer has not been said by anybody.
    asking = next(
        prompt for prompt in container.gateway.told
        if "Hand over to next_question" in prompt and "student_reason" in _data(prompt)
    )
    assert "眼睛按直线往回看" in _data(asking)
    talk = evening.state["talk"]
    assert {"learner": "光出水的时候拐了弯"} in talk and len(talk) <= 10
    assert any(set(turn) == {"tutor"} and "光在这里拐了弯。" in turn["tutor"] for turn in talk)
    feedback = next(prompt for prompt in container.gateway.told if "still_unsaid" in _data(prompt))
    assert BRIEF["keypoints"][1] in _data(feedback)
    assert "远离法线" in json.dumps(json.loads(re.search(r'"talk_so_far": (\[.*?\])', _data(feedback))[1]), ensure_ascii=False)


def test_a_question_that_was_just_answered_waits(container):
    container.gateway.brief["checks"][0]["answered_by"] = 0
    container.gateway.brief["checks"][2]["answered_by"] = 0
    evening = Evening(container, predict="水把铅笔弄弯了", probe="因为角更大", summary="光拐了弯")
    _play(container, evening)
    items = _plan(container, evening.lesson)["items"]
    assert items["q1"]["answered_by"] == 0 and "answered_by" not in items["q2"]
    asked = [row["data"]["item_id"] for row in evening.events if row["type"] == "ask" and row["data"].get("item_id")]
    explained = [index for index, move in enumerate(evening.moves) if move == "EXPLAIN"]
    # q1 is easier and comes first in the plan, but the explanation before it has just answered it.
    assert asked[0] == "q2" and evening.moves[explained[0] + 1] == "EXPLAIN"


def test_an_old_mistake_is_mentioned_to_the_tutor(container):
    evening = Evening(container, predict="水把铅笔弄弯了", summary="光拐了弯")

    async def remember():
        kp_id = _plan(container, evening.lesson)["segments"][0]["kp_id"]
        with container.repository.connection() as conn:
            note_answer(conn, PAGE_DESK_ID, {
                "item": {"kp_id": kp_id}, "verdict": "incorrect", "detail": {"gap": "以为眼睛会发光"},
            })
    _play(container, evening, first=remember)
    assert '"held_wrongly_before"' in _data(container.gateway.told[0])
    assert "以为眼睛会发光" in _data(container.gateway.told[0])


def test_the_page_comes_up_with_the_marked_place_lit(container):
    evening = Evening(container)
    _play(container, evening, passages=[5, 7])
    shown = json.loads(next(row for row in evening.events if row["type"] == "board")["data"]["content"])
    assert shown["active_bullet"] == 5
    assert container.pages.page(evening.lesson["material_id"], 1).passages[4].text[:20] in shown["bullets"][4]["text"]


def _decision(move: str, **args) -> Decision:
    return Decision(move, args, None, {})


def _preparing(**changes) -> dict:
    return {"kind": "page", "preparing": True, "preparing_since": utcnow().isoformat(), "briefed": False, **changes}


def test_how_long_a_beat_waits():
    def seconds(plan, move, *, playing, **state):
        return one_page.patience(plan, state, _decision(move), playing=playing)

    assert seconds(_preparing(), "EXPLAIN", playing=False) == 8
    assert seconds(_preparing(), "EXPLAIN", playing=True) == 12
    assert seconds(_preparing(briefed=True), "EXPLAIN", playing=False) == 0
    assert seconds(_preparing(briefed=True), "EXPLAIN", playing=True, explains_since_check=1) == 12
    assert seconds(_preparing(briefed=True), "EXPLAIN", playing=True) == 0
    assert seconds(_preparing(briefed=True), "STUDENT_SUMMARY", playing=True) == 25
    assert seconds(_preparing(briefed=True), "WRAP", playing=False, items_done={"q1": "correct"}) == 0
    assert seconds(_preparing(), "OPEN", playing=False) == 0
    assert seconds(_preparing(), "ANSWER_QUESTION", playing=False) == 0
    # Never for work that has ended or that a crash cut off, and never in a course lesson.
    assert seconds(_preparing(preparing=False), "EXPLAIN", playing=True) == 0
    assert seconds(
        _preparing(preparing_since=(utcnow() - timedelta(minutes=5)).isoformat()), "EXPLAIN", playing=True,
    ) == 0
    assert seconds({"preparing": True}, "EXPLAIN", playing=True) == 0


def test_a_drawing_that_nobody_read_is_not_described():
    unread = {"kind": "page", "figures": [{"bullet": 3, "labels": "空气 水"}]}
    read = {"kind": "page", "figures": [{"bullet": 3, "labels": "空气 水", "seen": "一支铅笔斜插在水里"}]}
    for move in ("OPEN", "EXPLAIN", "ANSWER_QUESTION"):
        assert "do not describe it" in one_page.guide_for(unread, _decision(move)).instruction
        assert "do not describe it" not in one_page.guide_for(read, _decision(move)).instruction
    assert one_page.guide_for(unread, _decision("HINT")) is None
    assert one_page.guide_for({"kind": "course"}, _decision("OPEN")) is None


def test_tomorrow_begins_at_four_and_the_evening_ends_after_midnight():
    evening = datetime(2026, 3, 5, 23, 10).astimezone()
    night = datetime(2026, 3, 6, 0, 40).astimezone()
    expected = datetime(2026, 3, 6, 4).astimezone().astimezone(timezone.utc)
    assert one_page.next_morning(evening) == expected == one_page.next_morning(night)


def test_cards_keep_what_went_wrong_and_add_nothing_to_it():
    plan = {
        "title": "t", "items": {"q1": {"kp_id": "k", "bank_id": "b1", "stem": "s", "answer": "A"},
                                "q2": {"kp_id": "k", "bank_id": "b2", "stem": "s2", "answer": "B", "solution": "why"}},
        "segments": [{"sources": [{"material_id": "m", "page_start": 4}]}],
    }
    wrong = [{"kind": "item", "item_ref": "b1", "due_at": "later"}]
    assert [card["item_ref"] for card in one_page.cards_for_tomorrow(wrong, plan, {})] == ["b1"]
    # A question that has not been asked yet is the better one to bring back.
    added, = one_page.cards_for_tomorrow([], plan, {"items_done": {"q1": "correct"}})
    assert (added["item_ref"], added["back"]) == ("b2", "why")
    assert added["source_ref"]["sources"][0]["page_no"] == 4
    assert one_page.cards_for_tomorrow([], {**deepcopy(plan), "items": {}}, {}) == []
