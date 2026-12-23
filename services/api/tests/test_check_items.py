"""A question a model has written is asked only when it is fair and a second reader solves it to the same answer."""

import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.providers.errors import ProviderUnavailableError
from app.services.repository import SQLiteRepository
from app.teaching.check_items import prepare_question, solve_again
from fakes.page_lesson import BRIEF, PageModel

QUESTION = BRIEF["checks"][0]


@pytest.fixture()
def gateway(isolated_settings) -> PageModel:
    return PageModel(SimpleNamespace(repository=SQLiteRepository(isolated_settings)))


def _changed(**changes) -> dict:
    return {**deepcopy(QUESTION), **changes}


def test_a_question_is_brought_into_the_shape_of_the_question_bank():
    item = prepare_question(_changed(options={"A": "比实际的位置浅", "B": "就在实际的位置", "C": "比实际的位置深"}), "kp")

    assert item["kp_id"] == "kp" and item["type"] == "choice" and item["answer"] == "A"
    assert [option["key"] for option in item["options"]] == ["A", "B", "C"]
    # What a wrong choice gives away about the learner is kept, and the right one never carries a belief.
    assert item["distractors"] == {"B": {"text": "以为眼睛能看出光拐过弯"}, "C": {"text": "把偏折的方向弄反了"}}
    assert "A" not in prepare_question(_changed(distractors={"A": "right", "B": "wrong"}), "kp")["distractors"]


@pytest.mark.parametrize("changes", [
    {"stem": ""}, {"answer": None}, {"solution": ""}, {"answer": "D"}, {"options": []},
    {"fallback_hints": {"1": "只有一条"}},
    {"fallback_hints": {"1": "答案是比实际的位置浅。", "2": "选 A。"}},
])
def test_a_question_that_cannot_be_asked_fairly_is_dropped(changes):
    assert prepare_question(_changed(**changes), "kp") is None
    assert prepare_question("not a question", "kp") is None


def test_only_an_agreed_answer_comes_back(gateway):
    agreed = asyncio.run(solve_again(gateway, prepare_question(QUESTION, "kp")))
    assert agreed["verify"]["status"] == "verified" and agreed["distractors"]
    assert "kp_id" not in agreed and "forbidden" not in agreed

    gateway.brief["checks"][0]["answer"] = "C"  # The second reader reaches another option.
    assert asyncio.run(solve_again(gateway, prepare_question(QUESTION, "kp"))) is None


def test_a_solver_that_is_down_agrees_with_nothing(gateway, monkeypatch):
    async def down(*args, **options):
        raise ProviderUnavailableError(provider="test", public_detail="down")

    monkeypatch.setattr(gateway, "complete_tagged", down)
    assert asyncio.run(solve_again(gateway, prepare_question(QUESTION, "kp"))) is None
