"""A course may change its files, points and rules as often as it likes: what the student answered stays."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.analysis import version_gate
from app.analysis.results import CourseResults
from app.repositories import migrations
from app.services.repository import SQLiteRepository
from app.tracks.loader import get_rule_versions, list_tracks
from fakes.reading import Student

# Made with the program of version 1.0.0, not written by hand.
COURSE_FROM_VERSION_1 = Path(__file__).parent / "fixtures" / "course-1.0.0.sql"

MECHANICS = "# Collisions\n\nIdea: Momentum\n\nIdea: Energy\n"
PAPER = """# Final paper 2024

1) Momentum of two carts: 12 + 30 = ? Answer: 42 Points: 5
2) Momentum, the right sum: 7 + 6 = ? A: 12 B: 13 Answer: B Points: 4
3) Momentum of three carts: 50 + 8 = ? Answer: 58 Points: 3
4) Energy of one cart: 20 + 1 = ? Answer: 21 Points: 2
"""
ANSWERS = {"12 + 30": "41", "7 + 6": "B", "50 + 8": "59", "3 + 4": "1"}  # one right, three wrong: three cards


@pytest.fixture()
def student(isolated_settings):
    with Student(isolated_settings) as student:
        yield student


@pytest.fixture()
def worked(student):
    """A course that was read once, one question a lesson wrote, and one practice that was handed in."""
    student.book = student.add("mechanics.md", MECHANICS, "textbook")
    student.paper = student.add("paper.md", PAPER, "exam", year=2024)
    student.analyse()
    student.question("Momentum", "Momentum, once more: 3 + 4 = ?", "7")
    student.run = student.practise(["Momentum"], ANSWERS)["id"]
    return student


def answer_all_due_cards(student) -> dict[str, str]:
    """Answer every due card correctly, from what the card itself shows."""
    verdicts = {}
    for card in student.due():
        stem = card["item"]["stem"]
        left, right = (int(part) for part in stem.split(": ")[-1].removesuffix(" = ?").split(" + "))
        options = card["item"]["options"] or {}
        value = next((key for key, text in options.items() if text == str(left + right)), str(left + right))
        verdicts[stem] = student.answer(card, value)["verdict"]
    return verdicts


def test_adding_a_file_and_reading_again_keeps_every_answered_question(worked):
    before = worked.work(worked.run)
    assert len(before["due"]) == 3 and len(before["report"]) == 4

    worked.add("optics.md", "# Light\n\nIdea: Refraction\n", "textbook")
    worked.analyse()

    assert "Refraction" in worked.points()
    assert worked.work(worked.run) == before
    assert set(answer_all_due_cards(worked).values()) == {"correct"}


def test_removing_an_unread_file_changes_nothing(worked):
    unread = worked.add("receipt.md", "Nothing to learn here.\n", "notes")
    before = worked.work(worked.run), worked.points(), worked.offered(["Momentum", "Energy"])
    course = worked.call("GET", f"/courses/{worked.course}")

    worked.remove(unread)

    assert (worked.work(worked.run), worked.points(), worked.offered(["Momentum", "Energy"])) == before
    assert worked.call("GET", f"/courses/{worked.course}") == course


def test_removing_the_paper_keeps_what_was_answered_and_a_practice_that_is_running(worked):
    before = worked.work(worked.run)
    running = worked.practise(["Momentum"], {"50 + 8": "58", "7 + 6": "A"}, hand_in=False)["id"]

    worked.remove(worked.paper)

    assert worked.work(worked.run) == before
    result = worked.call("POST", f"/practice/{running}/submit")
    assert (result["score"], result["max_score"]) == (3, 5 + 4 + 3 + 1), "the points printed on the paper still count"
    assert worked.offered(["Energy"]) == set(), "a question nobody answered leaves with its file"
    assert worked.offered(["Momentum"]) == {"Momentum, once more: 3 + 4 = ?"}, "the paper's questions are not offered any more"
    assert set(answer_all_due_cards(worked).values()) == {"correct"}


def test_a_paper_that_comes_back_brings_the_same_questions_back(worked):
    before = worked.work(worked.run)
    known = {row["id"] for row in worked.rows("SELECT id FROM item_bank WHERE origin = 'exam'")}
    worked.remove(worked.paper)
    worked.add("paper-again.md", PAPER, "exam", year=2024)
    worked.analyse()

    assert worked.work(worked.run) == before
    exam = worked.rows("SELECT id, verify_status FROM item_bank WHERE origin = 'exam'")
    assert len(exam) == 4, "no question stands in the course twice"
    assert len(known & {row["id"] for row in exam}) == 3, "the three answered questions are the ones the student knows"
    assert {row["verify_status"] for row in exam} == {"verified"}


def test_a_point_the_student_deletes_takes_no_card_with_it(worked):
    before = worked.work(worked.run)
    worked.call("PATCH", f"/courses/{worked.course}/kps/{worked.points()['Momentum']['id']}", {"deleted": True})

    assert "Momentum" not in worked.points()
    assert worked.work(worked.run) == before
    assert {card["kp_active"] for card in worked.mistakes()} == {False}, "there is no lesson about it to repeat"
    assert worked.offered(["Momentum"]) == set()
    assert set(answer_all_due_cards(worked).values()) == {"correct"}


def test_merging_two_points_moves_the_cards_along(worked):
    before = worked.work(worked.run)
    points = worked.points()
    worked.call("PATCH", f"/courses/{worked.course}/kps/{points['Momentum']['id']}", {"merge_into": points["Energy"]["id"]})

    assert worked.work(worked.run)["due"] == before["due"]
    assert {card["kp_name"] for card in worked.due()} == {"Energy"}


def test_a_point_that_leaves_the_course_map_and_comes_back(worked):
    before = worked.work(worked.run)
    worked.remove(worked.book)
    worked.add("optics.md", "# Light\n\nIdea: Refraction\n", "textbook")
    worked.analyse()
    assert set(worked.points()) == {"Refraction"}
    assert worked.work(worked.run) == before
    assert worked.offered(["Momentum"]) == set()

    worked.add("mechanics-again.md", MECHANICS, "textbook")
    worked.analyse()
    assert "Momentum, once more: 3 + 4 = ?" in worked.offered(["Momentum"])
    assert worked.work(worked.run) == before


def test_a_card_follows_its_question_to_another_point(worked):
    """Another book may cut the same subject into other points."""
    worked.remove(worked.book)
    worked.add("carts.md", "# Carts\n\nIdea: two carts\n\nIdea: three carts\n", "textbook")
    worked.analyse()

    assert {(card["item"]["stem"].split(":")[0], card["kp_name"]) for card in worked.due()} == {
        ("Momentum of two carts", "two carts"), ("Momentum of three carts", "three carts"), ("Momentum, once more", "Momentum"),
    }


def test_reading_again_does_not_pay_for_the_same_question_twice(worked):
    checks = worked.gateway.calls.count("analysis/item_solve")
    asked = worked.gateway.calls.count("analysis/diagnostic_generate")
    assert checks and not asked  # the paper has questions for both points

    worked.add("optics.md", "# Light\n\nIdea: Refraction\n", "textbook")
    worked.analyse()
    assert worked.gateway.calls.count("analysis/diagnostic_generate") == 1, "only the new point needs a question"
    assert worked.gateway.calls.count("analysis/item_solve") == checks + 1

    worked.add("waves.md", "# Waves\n\nIdea: Frequency\n", "textbook")
    worked.analyse()
    assert worked.gateway.calls.count("analysis/diagnostic_generate") == 2
    assert worked.gateway.calls.count("analysis/item_solve") == checks + 2
    assert len(worked.rows("SELECT 1 FROM item_bank WHERE purpose = 'diagnostic' AND origin = 'generated'")) == 2


def test_reading_one_paper_again_under_another_name_keeps_its_answered_questions(worked):
    """The same file may be stored under a new paper record when its name or year was corrected."""
    before = worked.work(worked.run)
    results = CourseResults(worked.container.analysis.data)
    papers = results.papers(worked.course)
    items = [
        {**item.model_dump(), "material_id": worked.paper, "paper_id": "corrected"}
        for item in results.exam_items(worked.course, kp_id=None, unmapped=False) if "50 + 8" not in item.stem
    ]
    results.save_incremental_paper(
        worked.course, paper={**papers[0], "id": "corrected", "name": "Corrected name"}, items=items, bank=[],
        reserve_fn=lambda rows, locked_reserved_paper_id=None: set(),
    )

    assert [paper["name"] for paper in results.papers(worked.course)] == ["Corrected name"]
    assert worked.work(worked.run) == before
    assert not any("50 + 8" in stem for stem in worked.offered(["Momentum"])), "it is no longer on the paper"


def test_a_lesson_can_still_use_a_question_whose_file_was_removed(worked):
    """A lesson that runs keeps its questions and may still get a new one."""
    storage = worked.repository
    point = worked.points()["Momentum"]["id"]
    bank = worked.rows("SELECT id, item_json, type FROM item_bank WHERE origin = 'exam' AND kp_id = ?", point)[0]
    plan_item = storage.create_point_lesson_item(worked.course, point, minutes=20)
    question = {**json.loads(bank["item_json"]), "type": bank["type"], "kp_id": point, "bank_id": bank["id"], "verify": {"status": "verified"}}
    saved = storage.save_lesson_plan(worked.course, plan_item, plan={"items": {"c1": question}})
    worked.remove(worked.paper)

    changed = storage.revise_lesson_plan(worked.course, saved["id"], lambda plan: {**plan, "title": "Changed"})
    assert changed["title"] == "Changed"


# Courses that lost questions in an older version


@pytest.mark.parametrize("last_step", ["a file was added", "a file was removed"])
def test_a_course_from_version_1_gets_its_questions_and_answers_back(isolated_settings, monkeypatch, last_step):
    with monkeypatch.context() as patch:
        patch.setattr("app.repositories.mixins.infrastructure.CURRENT_SCHEMA_VERSION", 13)
        patch.setattr(migrations, "MIGRATIONS", tuple(step for step in migrations.MIGRATIONS if step.target_version <= 13))
        with SQLiteRepository(isolated_settings).connection() as conn:
            conn.executescript(COURSE_FROM_VERSION_1.read_text(encoding="utf-8"))
            run, course = conn.execute("SELECT id, space_id FROM practice_runs").fetchone()
            if last_step == "a file was removed":  # version 1 emptied the whole bank then
                conn.execute("DELETE FROM item_bank")

    with Student(isolated_settings, course=course) as student:
        report = student.report(run)
        assert (report["score"], report["max_score"], report["missing_items"]) == (5, 20, 1)
        assert {(entry["stem"], entry["learner_answer"], entry["verdict"], entry["score"], entry["max_score"], entry["answer"])
                for entry in report["debrief"]} == {
            ("What is 13 + 27?", "1", "incorrect", 0, 1, "40"), ("What is 16 + 34?", "42", "incorrect", 0, 1, "50"),
            ("What is 22 + 48?", "1", "incorrect", 0, 1, "70"), ("What is 19 + 41?", "42", "incorrect", 0, 1, "60"),
            ("7 + 6", "1", "incorrect", 0, 5, "13"), ("12 + 30", "42", "correct", 5, 5, "42"),
            ("50 - 8", None, "dont_know", 0, 5, "42"),
        }
        due = {card["front"]: card for card in student.due()}
        assert len(due) == 7 and len(student.mistakes()) == 7
        assert student.answer(due["What is 13 + 27?"], "40")["verdict"] == "correct"

        # Only the bank knew this one. The card kept its text and its solution, and that is what the student gets.
        lost = due["What is conserved in a collision?"]
        assert (lost["kind"], lost["question_state"], lost["back"]) == ("flashcard", "lost", "Momentum is conserved.")
        student.call("POST", f"/review/cards/{lost['id']}/rate", {"rating": "good"})
        assert len(student.due()) == 5


# Rules that change


@pytest.fixture()
def law(isolated_settings, monkeypatch):
    """A course whose track has a table of rules, with one practice about two rules that are in force."""
    track = next(track for track in list_tracks() if track.modules.version_gate is not None)
    table = get_rule_versions(track.id)
    rules = [entry for entry in table.entries if entry.status == "current"][:2]

    def change(rule: int, status: str) -> None:
        """An update of the app brings a new table, and the course is checked against it."""
        entries = [entry.model_copy(update={"status": status}) if entry is rules[rule] else entry for entry in table.entries]
        monkeypatch.setattr(version_gate, "get_rule_versions", lambda _track: table.model_copy(update={"entries": entries}))
        asyncio.run(version_gate.check_course_rule_versions(student.repository, student.course))

    with Student(isolated_settings, name="Law") as student:
        with student.repository.connection() as conn:
            conn.execute("UPDATE study_spaces SET track_id = ? WHERE id = ?", (track.id, student.course))
        student.repository.upsert_course_enrollment(student.course, {"self_level": "basic", "track_id": track.id})
        student.add("book.md", "# Law\n\nIdea: Liability\n", "textbook")
        student.add("paper.md", (
            f"# Paper 2024\n\n1) Liability under {rules[0].aliases[0]}: 12 + 30 = ? Answer: 42 Points: 5\n"
            f"2) Liability under {rules[1].aliases[0]}: 1 + 1 = ? Points: 5\n"
        ), "exam", year=2024)
        student.analyse()
        student.change_rule = change
        student.run = student.practise(["Liability"], {"12 + 30": "41", "1 + 1": "3"})["id"]
        yield student


def check_against_text(student, part: str) -> None:
    """The student gives the app the text of the rule in force, and the question is solved again with it."""
    item = student.rows("SELECT id FROM exam_items WHERE space_id = ? AND stem LIKE ?", student.course, f"%{part}%")[0]["id"]
    asyncio.run(version_gate.reverify_items_with_rule_text(
        student.repository, student.container.gateway, student.course, current_rule_text="The rule in force.", item_ids=[item],
    ))


def due_everywhere(student) -> int:
    cards = student.due()
    dashboard = next(entry for entry in student.call("GET", "/courses/dashboard") if entry["course_id"] == student.course)
    assert dashboard["due_review_count"] == len(cards)
    return len(cards)


def test_a_question_whose_rule_changed_waits_in_the_mistake_book(law):
    before = law.work(law.run)
    assert due_everywhere(law) == 2
    law.change_rule(0, "superseded")

    assert due_everywhere(law) == 1
    after = law.work(law.run)
    assert (after["mistakes"], after["report"], after["score"]) == (before["mistakes"], before["report"], before["score"])
    held = next(card for card in law.mistakes() if "12 + 30" in card["item"]["stem"])
    assert (held["question_state"], held["question_reason"]) == ("withdrawn", "rule_outdated")
    law.call("POST", f"/review/cards/{held['id']}/answer", {"answer": "42"}, status=404)
    law.analyse()
    assert due_everywhere(law) == 1

    law.change_rule(0, "current")
    assert law.work(law.run) == before and due_everywhere(law) == 2


def test_a_question_checked_against_the_new_rule_stays_checked(law):
    before = law.work(law.run)
    law.change_rule(0, "superseded")
    check_against_text(law, "12 + 30")
    assert law.work(law.run) == before

    law.analyse()
    assert law.work(law.run) == before and due_everywhere(law) == 2


def test_a_new_answer_under_a_new_rule_reaches_the_card_but_not_the_old_report(law):
    before = law.work(law.run)
    law.change_rule(1, "superseded")
    law.gateway.solver = {"1 + 1": "11"}
    check_against_text(law, "1 + 1")

    assert law.work(law.run)["report"] == before["report"], "the report shows what was right on the day of the practice"
    card = next(card for card in law.due() if "1 + 1" in card["item"]["stem"])
    assert card["is_variant"] is False and card["original_mistake"]["answer"] == "3"
    assert law.answer(card, "2")["verdict"] == "incorrect"
    assert law.answer(card, "11")["verdict"] == "correct"
    assert len([stem for stem in law.offered(["Liability"]) if "1 + 1" in stem]) == 1


def test_a_question_that_comes_back_stays_out_of_practice_when_its_paper_is_now_the_trial_exam(law):
    law.change_rule(0, "superseded")
    for year in (2022, 2023):
        law.add(f"{year}.md", f"# Paper {year}\n\n1) Liability in {year}: {year} + 1 = ? Answer: {year + 1}\n", "exam", year=year)
    law.analyse()  # with three papers the newest one is kept for the trial exam
    law.change_rule(0, "current")

    assert law.offered(["Liability"]) == {f"Liability in {year}: {year} + 1 = ?" for year in (2022, 2023)}


def test_a_withdrawn_question_in_a_running_practice_is_left_out_of_the_marks(law):
    running = law.practise(["Liability"], {"12 + 30": "42", "1 + 1": "2"}, hand_in=False)
    law.change_rule(0, "superseded")
    result = law.call("POST", f"/practice/{running['id']}/submit")

    assert (result["score"], result["max_score"], result["missing_items"]) == (5, 5, 1)
    assert ["1 + 1" in entry["stem"] for entry in result["debrief"]] == [True]
