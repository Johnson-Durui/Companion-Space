"""Dictation: each written word is compared with its own number, letter by letter, and cards ask without telling."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from app.learning.answer_marking import same_spelling
from app.learning.review import rate_flashcard
from app.services.repository import SQLiteRepository
from app.specialties.dictation import create_dictation_session, grade_dictation_session
from app.specialties.error_print import build_printable_error_book

FRUIT = ["apple", "banana", "cherry", "grape", "lemon"]


class Reader:
    """A model that has read the photographed sheet."""

    def __init__(self, text: str) -> None:
        self.text = text

    async def transcribe_page(self, *_args, **_kwargs) -> str:
        return self.text


@pytest.fixture
def course(isolated_settings) -> tuple[SQLiteRepository, str]:
    repository = SQLiteRepository(isolated_settings)
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        conn.execute(
            "INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at) VALUES ('c', 'English', '', '', ?, ?)",
            (now, now),
        )
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance, difficulty, ord,
                                            created_at, updated_at)
               VALUES ('kp', 'c', 'osmosis', 'osmosis', 'concept',
                       'Osmosis is the movement of water through a membrane.', 'core', 2, 1, ?, ?)""",
            (now, now),
        )
    return repository, "c"


def _mark(course, words, *, sheet: str | None = None, answers=None, session: str | None = None, **options):
    repository, space_id = course
    session = session or create_dictation_session(repository, space_id, words=words)["id"]
    source = {"image_bytes": b"photo", "gateway": Reader(sheet)} if sheet is not None else {"answers": answers} if answers else {}
    return session, asyncio.run(grade_dictation_session(repository, space_id, session, **source, **options))


def _status(result) -> list[str]:
    return [row["status"] for row in result["results"]]


def _written(result) -> list[str]:
    return [row["written"] for row in result["results"]]


def _cards(course, *, state: str = "active") -> dict[str, str]:
    with course[0].connection() as conn:
        return {row["back"]: row["front"] for row in conn.execute(
            "SELECT front, back FROM review_cards WHERE state = ? ORDER BY rowid", (state,),
        )}


@pytest.mark.parametrize(("target", "written"), [
    ("ice cream", "ice cream"), ("ice cream", "  Ice   cream. "), ("don't", "don’t"), ("don't", "don`t"),
    ("well-known", "well‐known"), ("well-known", "well–known"), ("colour", "Colour"), ("O'Brien", "O’Brien"),
    ("How are you?", "how are you"), ("café", "cafe\u0301"), ("e.g.", "eg"), ("Ａpple", "apple"),
    ("森林", "森 林"), ("学而时习之，不亦说乎", "学而时习之不亦说乎。"), ("一石二鸟", "一石二鸟"), ("3.5", "3.5"), ("1,000", "1000"),
    ("naïve", "naïve"), ("the 1990s", "the 1990s"),
])
def test_the_same_spelling_counts(target, written):
    assert same_spelling(written, target)


@pytest.mark.parametrize(("target", "written"), [
    ("ice cream", "icecream"), ("don't", "dont"), ("well-known", "well known"), ("well-known", "wellknown"),
    ("its", "it's"), ("altogether", "all together"), ("colour", "color"), ("receive", "recieve"), ("apple", ""),
    ("café", "cafe"), ("溪流", "西流"), ("已经", "己经"), ("3.5", "35"), ("banana", "bananas"), ("their", "there"),
    ("everyday", "every day"), ("在", "再"), ("a lot", "alot"),
])
def test_another_spelling_is_a_mistake(target, written):
    assert not same_spelling(written, target)


def test_a_left_out_word_does_not_spoil_the_words_after_it(course):
    _, result = _mark(course, FRUIT, sheet="1. apple\n3. cherry\n4. grape\n5. lemon")
    assert _status(result) == ["correct", "skipped", "correct", "correct", "correct"]
    assert (result["correct_count"], result["missed_count"], result["skipped_count"]) == (4, 0, 1)
    assert list(_cards(course)) == ["banana"]


@pytest.mark.parametrize("sheet", [
    "Dictation, 23 December\n1. apple\n2. banana\n3. cherry\n4. grape\n5. lemon",
    "1. apple 2. banana 3. cherry 4. grape 5. lemon",
    "1) apple\n2) banana\n3) cherry\n4) grape\n5) lemon",
    "1、apple\n2、banana\n3、cherry\n4、grape\n5、lemon",
    "（1）apple （2）banana\n（3）cherry （4）grape （5）lemon",
    "① apple ② banana ③ cherry\n④ grape ⑤ lemon",
    "1 apple\n2 banana\n3 cherry\n4 grape\n5 lemon",
    "3. cherry\n4. grape\n5. lemon\n1. apple\n2. banana",
    "1. apple\nbanana\n3. cherry\n4. grape\n5. lemon",
    "apple\nbanana\ncherry\ngrape\nlemon",
    "Name: Li Lei\napple\nbanana\ncherry\ngrape\nlemon",
    "apple, banana, cherry, grape, lemon",
    "- apple\n- banana\n- cherry\n- grape\n- lemon",
])
def test_every_way_to_number_a_sheet_is_read(course, sheet):
    _, result = _mark(course, FRUIT, sheet=sheet)
    assert _written(result) == FRUIT
    assert _status(result) == ["correct"] * 5


def test_a_sheet_without_numbers_and_with_a_left_out_word(course):
    _, result = _mark(course, FRUIT, sheet="apple\ncherry\ngrap\nlemon")
    assert _written(result) == ["apple", "", "cherry", "grap", "lemon"]
    assert _status(result) == ["correct", "skipped", "correct", "missed", "correct"]


def test_a_wrong_word_stays_wrong_at_its_place(course):
    _, result = _mark(course, FRUIT, sheet="1. apple\n2. cherry\n3. cherry\n4. grape\n5. melon")
    assert _status(result) == ["correct", "missed", "correct", "correct", "missed"]
    _, result = _mark(course, FRUIT, sheet="apple\nhouse\ncherry\ngrape\nlemon")
    assert _written(result)[1] == "house" and _status(result)[1] == "missed"


def test_words_that_hold_numbers_themselves(course):
    words = ["3.5", "2 o'clock", "chapter 7", "1990"]
    _, result = _mark(course, words, sheet="1. 3.5\n2. 2 o'clock\n3. chapter 7\n4. 1990")
    assert _written(result) == words and _status(result) == ["correct"] * 4


def test_a_number_that_was_used_twice_is_asked_back(course):
    session, result = _mark(course, FRUIT[:2], sheet="1. apple\n2. bananna\n2. banana")
    assert _status(result) == ["correct", "needs_confirm"]
    _, result = _mark(course, None, session=session, confirmations={1: "banana"})
    assert _status(result) == ["correct", "correct"]
    assert _cards(course) == {}


def test_a_second_photo_adds_to_the_first_and_takes_back_what_it_corrects(course):
    session, first = _mark(course, FRUIT, sheet="1. apple\n2. bananna\n3. cherry")
    assert _status(first) == ["correct", "missed", "correct", "skipped", "skipped"]
    assert list(_cards(course)) == ["banana", "grape", "lemon"]

    _, both = _mark(course, None, session=session, sheet="4. grape\n5. lemmon")
    assert _status(both) == ["correct", "missed", "correct", "correct", "missed"]
    assert list(_cards(course)) == ["banana", "lemon"], "a word that turned out right needs no card"


def _asked(course) -> list[str]:
    return [card["back"] for card in course[0].due_review_cards("c", due_at="2100-01-01")]


def test_a_word_that_turned_out_right_is_not_asked_in_review(course):
    session, _ = _mark(course, FRUIT[:2], sheet="1. aple\n2. bananna")
    assert _asked(course) == ["apple", "banana"]
    _mark(course, None, session=session, sheet="1. apple")
    assert _asked(course) == ["banana"]
    _mark(course, None, session=session, sheet="1. aple")
    assert sorted(_asked(course)) == ["apple", "banana"], "missed again, so there is one card again"


def test_a_card_that_was_already_reviewed_stays_when_the_word_is_corrected(course):
    session, _ = _mark(course, FRUIT[:1], sheet="1. aple")
    repository = course[0]
    card = repository.due_review_cards("c", due_at="2100-01-01")[0]
    rate_flashcard(repository, card["id"], "good")
    _mark(course, None, session=session, sheet="1. apple")
    assert _asked(course) == ["apple"], "the student has worked with this card"


def test_typed_answers_with_a_question_mark_need_no_confirmation(course):
    _, result = _mark(course, ["How are you?", "森林", "banana"], answers=["How are you?", "", "banana"])
    assert _status(result) == ["correct", "skipped", "correct"]


def test_an_unreadable_word_on_a_photo_is_asked_back(course):
    _, result = _mark(course, FRUIT[:3], sheet="1. apple\n2. ban[unreadable]na\n3. ch?rry")
    assert _status(result) == ["correct", "needs_confirm", "needs_confirm"]
    assert _cards(course) == {}


def test_capitals_are_pointed_out_but_not_marked_down(course):
    _, result = _mark(course, ["Monday", "apple"], answers=["monday", "Apple"])
    assert _status(result) == ["correct", "correct"]
    assert [row["note"] for row in result["results"]] == ["capitals", None]


def test_the_front_of_a_card_does_not_tell_the_word(course):
    repository, space_id = course
    words = [
        "ice cream", "溪流", "well-known",
        {"word": "apple", "prompt": "苹果"}, {"word": "osmosis", "kp_id": "kp"}, {"word": "grape", "prompt": "Say: grape"},
    ]
    _, result = _mark(course, words, answers=["icecream", "西流", "well known", "aple", "osmose", "grap"])
    assert _status(result) == ["missed"] * 6
    cards = _cards(course)
    for word, front in cards.items():
        assert word.casefold() not in front.casefold(), front
    assert "8" in cards["ice cream"] and "2" in cards["溪流"] and "9" in cards["well-known"]
    assert not {"-", " cream"} & set(cards["well-known"]), "the hyphen is what the student has to know"
    assert "苹果" in cards["apple"]
    assert "movement of water through a membrane" in cards["osmosis"]

    printed = build_printable_error_book(repository, space_id)
    stems = {item["source_ref"]["word"]: item["stem"] for item in printed["items"]}
    assert set(stems) == set(cards) and all(word.casefold() not in stem.casefold() for word, stem in stems.items())


def test_old_cards_no_longer_tell_the_word_either(course):
    repository, _ = course
    _mark(course, ["溪流"], answers=["西流"])
    with repository.connection() as conn:
        conn.execute("UPDATE review_cards SET front = '溪流'")  # as version 1 wrote them
        card_id = conn.execute("SELECT id FROM review_cards").fetchone()[0]
    assert "溪流" not in repository.review_card(card_id)["front"]
    due = repository.due_review_cards("c", due_at="2100-01-01")
    assert [card["back"] for card in due] == ["溪流"] and "溪流" not in due[0]["front"]
    assert all("溪流" not in item["stem"] for item in build_printable_error_book(repository, "c")["items"])
