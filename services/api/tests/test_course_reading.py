"""A reading of a course keeps everything that was read, even if a page, a paper or the summary goes wrong."""
from __future__ import annotations

import pytest

from app.providers.errors import ProviderUnavailableError
from fakes.reading import ReadingGateway, Student, _data

BOOK = "# Momentum\n\nIdea: Momentum\n\nThe momentum of a body is its mass times its speed.\n"
ENERGY = "# Energy\n\nIdea: Energy\n\nThe energy of a moving body grows with the square of its speed.\n"
PREFACE = "# Preface\n\nThis book grew out of twenty years of teaching. Thanks go to all students.\n"
PAPER = (
    "Physics paper\n\n1) Momentum of two carts: 12 + 30 = ? Answer: 42 Points: 5\n\n"
    "2) Momentum of two balls: 7 + 6 = ? Answer: 13 Points: 5\n"
)


DOWN = ProviderUnavailableError(provider="stand-in", public_detail="The service does not answer.")


def _with(settings, answers: dict, **options) -> Student:
    """A student whose model answers a prompt as given; None means that it answers as usual."""
    class Gateway(ReadingGateway):
        def reply(self, prompt_name, variables):
            answer = answers.get(prompt_name)
            value = answer(variables) if callable(answer) else answer
            return super().reply(prompt_name, variables) if value is None else value

    return Student(settings, Gateway, **options)


def _brief(student: Student) -> dict:
    return student.call("GET", f"/courses/{student.course}/map")["brief"]


def _papers(student: Student) -> list[dict]:
    return student.rows("SELECT no, stem, answer, answer_status, parent_item_id, id FROM exam_items ORDER BY rowid")


def test_a_summary_that_is_too_long_ends_at_a_sentence(isolated_settings) -> None:
    long = "This course explains momentum and energy. " + "It starts with carts on a track and goes on to springs. " * 3
    with _with(isolated_settings, {"analysis/course_brief": f"<brief><summary>{long}</summary></brief>"}) as student:
        student.add("book.md", BOOK, "textbook")
        student.analyse()

        summary = _brief(student)["summary"]
        assert set(student.points()) == {"Momentum"}
        assert len(summary) <= 150 and summary.endswith("springs.") and long.startswith(summary)


@pytest.mark.parametrize("broken", ["analysis/course_brief", "analysis/kp_faithful"])
@pytest.mark.parametrize("reply", ["I am not able to do that.", DOWN])
def test_the_map_does_not_depend_on_the_last_steps(isolated_settings, broken, reply) -> None:
    with _with(isolated_settings, {broken: reply}) as student:
        student.add("book.md", BOOK, "textbook")
        student.add("paper.md", PAPER, "exam")
        student.analyse()

        brief = _brief(student)
        assert set(student.points()) == {"Momentum"}
        assert (brief["knowledge_point_count"], brief["item_count"]) == (1, 2)
        unchecked = broken == "analysis/kp_faithful"
        assert brief["summary_support"]["checked"] == (0 if unchecked else 1)
        assert ("summary_not_checked" in brief["warnings"]) is unchecked


def test_a_preface_has_nothing_to_teach(isolated_settings) -> None:
    def extract(variables):
        return "<none/>" if "Preface" in variables["page_content"] else None

    with _with(isolated_settings, {"analysis/kp_extract": extract}) as student:
        student.add("preface.md", PREFACE, "textbook")
        student.add("book.md", BOOK, "textbook")
        student.analyse()

        assert set(student.points()) == {"Momentum"}
        assert "pages_not_read" not in _brief(student)["warnings"]


def test_pages_that_could_not_be_read_are_named(isolated_settings) -> None:
    def extract(variables):
        return "I would rather talk about something else." if "Energy" in variables["page_content"] else None

    with _with(isolated_settings, {"analysis/kp_extract": extract}) as student:
        student.add("book.md", BOOK, "textbook")
        unread = student.add("energy.md", ENERGY, "textbook")
        student.analyse()

        brief = _brief(student)
        assert set(student.points()) == {"Momentum"}
        assert "pages_not_read" in brief["warnings"]
        assert brief["pages_not_read"] == [{"material_id": unread, "title": "energy", "pages": [1]}]


def test_what_was_known_from_a_page_stays_when_it_cannot_be_read_again(isolated_settings) -> None:
    tired = {"now": False}

    def extract(variables):
        return "No." if tired["now"] and "Energy" in variables["page_content"] else None

    with _with(isolated_settings, {"analysis/kp_extract": extract}) as student:
        student.add("book.md", BOOK, "textbook")
        student.add("energy.md", ENERGY, "textbook")
        student.analyse()
        tired["now"] = True
        student.analyse()

        assert set(student.points()) == {"Momentum", "Energy"}


def test_one_unusable_point_does_not_take_the_others_with_it(isolated_settings) -> None:
    def extract(variables):
        good = ReadingGateway.reply(None, "analysis/kp_extract", variables)
        return good + "<kp><name>Impulse</name><kind>concept</kind></kp>"

    with _with(isolated_settings, {"analysis/kp_extract": extract}) as student:
        student.add("book.md", BOOK, "textbook")
        student.analyse()

        assert set(student.points()) == {"Momentum"}
        assert "pages_not_read" in _brief(student)["warnings"]


def test_a_model_that_cannot_read_the_course_is_found_out_early(isolated_settings) -> None:
    with _with(isolated_settings, {"analysis/kp_extract": "No."}) as student:
        for number in range(8):
            student.add(f"part{number}.md", BOOK.replace("Momentum", f"Momentum {number}"), "textbook")
        job = student.analyse(expect="failed")

        assert job["error"] == "provider_output_invalid"
        assert student.gateway.calls.count("analysis/kp_extract") <= 2 * 3


def test_a_course_without_anything_to_learn_says_so(isolated_settings) -> None:
    with _with(isolated_settings, {"analysis/kp_extract": "<none/>"}) as student:
        student.add("preface.md", PREFACE, "textbook")
        assert student.analyse(expect="failed")["error"] == "course_without_points"


def test_two_sections_of_a_paper_may_both_start_at_one(isolated_settings) -> None:
    paper = (
        "Part one\n\n1) Momentum of two carts: 12 + 30 = ? Answer: 42 Points: 5\n\n"
        "2) Momentum of two balls: 7 + 6 = ? Answer: 13 Points: 5\n\n"
        "Part two\n\n1) Momentum of two ships: 100 + 1 = ? Answer: 101 Points: 9\n"
    )
    with Student(isolated_settings) as student:
        student.add("book.md", BOOK, "textbook")
        student.add("paper.md", paper, "exam")
        student.analyse()
        first = _papers(student)

        assert [item["stem"].split(":")[0] for item in first] == [
            "Momentum of two carts", "Momentum of two balls", "Momentum of two ships",
        ]
        assert len({item["no"] for item in first}) == 3
        assert {item["answer_status"] for item in first} == {"official_verified"}
        student.analyse()
        assert _papers(student) == first


def test_a_paper_that_could_not_be_read_leaves_the_rest_alone(isolated_settings) -> None:
    def segment(variables):
        return "Sorry." if "carts" in variables["page_content"] else None

    with _with(isolated_settings, {"analysis/exam_segment": segment}) as student:
        student.add("book.md", BOOK, "textbook")
        lost = student.add("paper.md", PAPER, "exam")
        student.add("other.md", "Other paper\n\n1) Momentum of two stones: 2 + 3 = ? Answer: 5 Points: 4\n", "exam")
        student.analyse()

        brief = _brief(student)
        assert [item["stem"] for item in _papers(student)] == ["Momentum of two stones: 2 + 3 = ?"]
        assert "papers_not_read" in brief["warnings"]
        assert brief["papers_not_read"] == [{"material_id": lost, "title": "paper"}]


def test_questions_without_a_place_on_the_map_are_kept(isolated_settings) -> None:
    with _with(isolated_settings, {"analysis/item_map": "Question 1 is about carts."}) as student:
        student.add("book.md", BOOK, "textbook")
        student.add("paper.md", PAPER, "exam")
        student.analyse()

        assert len(_papers(student)) == 2
        assert "questions_not_mapped" in _brief(student)["warnings"]
        unmapped = student.call("GET", f"/courses/{student.course}/exam-items?unmapped=true")
        assert len(unmapped) == 2


def test_a_wrong_key_in_a_list_of_merges_costs_only_that_merge(isolated_settings) -> None:
    def reduce(variables):
        keys = [candidate["key"] for candidate in _data(variables["knowledge_candidates"])]
        return (
            f"<merge><name>Momentum</name><member>{keys[0]}</member><member>{keys[1]}</member></merge>"
            f"<merge><name>Nothing</name><member>{keys[0]}</member><member>c99</member></merge>"
            f"<edge><before>c99</before><after>{keys[0]}</after></edge>"
        )

    with _with(isolated_settings, {"analysis/kp_reduce": reduce}) as student:
        student.add("book.md", BOOK, "textbook")
        student.add("again.md", BOOK.replace("Idea: Momentum", "Idea: Momentum of bodies"), "textbook")
        student.add("energy.md", ENERGY, "textbook")
        student.analyse()

        assert set(student.points()) == {"Momentum", "Energy"}


def test_what_was_read_stays_when_the_service_stops_answering(isolated_settings) -> None:
    down = {"now": True}

    def solve(variables):
        return DOWN if down["now"] and "balls" in variables["item_stem"] else None

    with _with(isolated_settings, {"analysis/item_solve": solve}) as student:
        student.add("book.md", BOOK, "textbook")
        student.add("paper.md", PAPER, "exam")
        job = student.analyse(expect="failed")

        assert job["error"] == "provider_unavailable"
        assert set(student.points()) == {"Momentum"}
        assert "reading_unfinished" in _brief(student)["warnings"]
        assert student.offered(["Momentum"]) == {"Momentum of two carts: 12 + 30 = ?"}

        down["now"], student.gateway.calls = False, []
        student.call("POST", f"/courses/{student.course}/analysis/retry", {"stage": job["stage"]})
        student.wait()
        assert "analysis/kp_extract" not in student.gateway.calls
        assert "reading_unfinished" not in _brief(student)["warnings"]
        assert len(student.offered(["Momentum"])) == 2


def test_an_order_that_the_student_fixed_wins_over_the_model(isolated_settings) -> None:
    """The student puts power first. The model then says momentum, energy, power, which would run in a circle."""
    order: list[str] = []

    def reduce(variables):
        keys = {candidate["name"]: candidate["key"] for candidate in _data(variables["knowledge_candidates"])}
        return "".join(
            f"<edge><before>{keys[first]}</before><after>{keys[second]}</after></edge>"
            for first, second in zip(order, order[1:])
        )

    with _with(isolated_settings, {"analysis/kp_reduce": reduce}) as student:
        for name in ("Momentum", "Energy", "Power"):
            student.add(f"{name}.md", BOOK.replace("Momentum", name), "textbook")
        student.analyse()
        points = {name: point["id"] for name, point in student.points().items()}
        student.call(
            "PATCH", f"/courses/{student.course}/kps/{points['Momentum']}", {"prerequisite_ids": [points["Power"]]},
        )
        order += ["Momentum", "Energy", "Power"]
        student.analyse()

        after = {name: point["prerequisite_ids"] for name, point in student.points().items()}
        assert after["Momentum"] == [points["Power"]]
        assert sum(map(len, after.values())) == 2
