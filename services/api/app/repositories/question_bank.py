"""The questions of a course keep their identity while files, points and rules around them change.

`item_bank.verify_status` says what a question may be used for:

    verified    in use: lessons, practice, diagnosis and games may offer it
    retired     its file, its knowledge point or its place in the paper is gone. The answer is still right, so
                the student's cards, practices, reports and lessons go on using it; nothing new offers it.
    withdrawn   the answer can no longer be relied on. It is shown with the reason and never marked.

Whatever picks questions asks for `verified`; whatever looks up one question by its id asks for ANSWERABLE.
A question that the student has met is deleted only together with its course.
"""
from __future__ import annotations

import json
import sqlite3
import unicodedata
from collections.abc import Iterable
from functools import cached_property
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.repositories.mixins.common import _to_db, utcnow

ANSWERABLE = "verify_status IN ('verified', 'retired')"
# A card whose question was withdrawn waits. It is due again as soon as the question is back.
CARD_IS_ASKED = "NOT EXISTS (SELECT 1 FROM item_bank b WHERE b.id = review_cards.item_ref AND b.verify_status = 'withdrawn')"


def _json(column: str) -> str:
    return f"CASE WHEN json_valid({column}) THEN {column} END"


# Every place that holds on to a question for the student.
_STUDENT_WORK = f"""
    SELECT a.item_ref AS id FROM practice_answers a JOIN practice_runs r ON r.id = a.run_id WHERE r.space_id = :space
    UNION SELECT ref.value FROM practice_runs, json_each({_json('item_refs_json')}) ref WHERE space_id = :space
    UNION SELECT item_ref FROM evidence WHERE space_id = :space
    UNION SELECT item_ref FROM review_cards WHERE space_id = :space
    UNION SELECT json_extract({_json('source_ref_json')}, '$.original_item_ref') FROM review_cards WHERE space_id = :space
    UNION SELECT item_bank_id FROM paper_review_items WHERE space_id = :space
    UNION SELECT json_extract(ref.value, '$.bank_id') FROM lesson_plans, json_each({_json('plan_json')}, '$.items') ref
          WHERE space_id = :space
    UNION SELECT ref.value FROM solve_sessions, json_each({_json('mimic_item_refs_json')}) ref WHERE space_id = :space
    UNION SELECT ref.value FROM homework_assignments, json_each({_json('payload_json')}, '$.item_ids') ref
          WHERE space_id = :space
    UNION SELECT ref.value FROM slide_deck_pages, json_each({_json('check_item_ids_json')}) ref WHERE space_id = :space
    UNION SELECT ref.value FROM minigame_sessions, json_each({_json('private_ref_json')}, '$.bank_ids') ref
          WHERE space_id = :space
"""


# The kind of question the bank knows for a question type printed on a paper.
_BANK_TYPES = {"blank": "short", "proof": "steps", "essay": "explain"}


def bank_entry(item: dict[str, Any], verification: dict[str, Any], *, purpose: str) -> dict[str, Any]:
    """The entry for a question of a file, or for one that a model wrote, with the verdict of the check."""
    return {
        "id": item["id"],
        "kp_id": item["kp_ids"][0],
        "origin": "exam" if item.get("paper_id") else "textbook" if item.get("material_id") else "generated",
        "exam_item_id": item["id"] if item.get("material_id") else None,
        "purpose": purpose,
        "type": _BANK_TYPES.get(item["type"], item["type"]),
        "difficulty": item.get("difficulty"),
        "item": {
            "stem": item["stem"], "options": item.get("options", {}),
            "answer": item.get("answer") or verification["solved_answer"],
            "solution": item.get("solution"),
            "rubric": verification.get("rewritten_rubric") or verification.get("rubric") or item.get("rubric"),
        },
        "verify_status": verification["status"],
    }


def _plain(value: object) -> object:
    return " ".join(value.split()) if isinstance(value, str) else value


def question_content(item_type: str, item: dict[str, Any], *, answer: bool = True) -> str:
    """What makes it the same question: what the student reads and which answer counts."""
    item_type = _BANK_TYPES.get(item_type, item_type)
    options = item.get("options") or {}
    pairs = options.items() if isinstance(options, dict) else [(part.get("key"), part.get("text")) for part in options]
    return json.dumps([
        item_type, _plain(unicodedata.normalize("NFKC", str(item.get("stem") or ""))),
        sorted([str(key), str(_plain(text))] for key, text in pairs),
        _plain(item.get("answer")) if answer else None,
    ], ensure_ascii=False)


class QuestionBank:
    """The questions of one course, changed inside the caller's transaction."""

    def __init__(self, conn: sqlite3.Connection, space_id: str) -> None:
        self.conn = conn
        self.space_id = space_id

    def _rows(self, where: str, *params: object) -> list[sqlite3.Row]:
        return self.conn.execute(
            f"SELECT * FROM item_bank WHERE space_id = ? AND {where} ORDER BY created_at, id", (self.space_id, *params),
        ).fetchall()

    # Taking questions out of use

    @cached_property
    def _met(self) -> set[str]:
        return {row["id"] for row in self.conn.execute(_STUDENT_WORK, {"space": self.space_id})}

    def _take_out(self, ids: Iterable[str], status: str, reason: str) -> None:
        ids = list(ids)
        if not ids:
            return
        self.conn.executemany(
            "DELETE FROM item_bank WHERE space_id = ? AND id = ?",
            [(self.space_id, item_id) for item_id in ids if item_id not in self._met],
        )
        # A withdrawn question stays withdrawn: a file or point that leaves does not make its answer right again.
        self.conn.executemany(
            """UPDATE item_bank SET verify_status = ?, retired_reason = ?
               WHERE space_id = ? AND id = ? AND verify_status != 'withdrawn'""",
            [(status, reason, self.space_id, item_id) for item_id in ids],
        )

    def retire(self, ids: Iterable[str], reason: str) -> None:
        self._take_out(ids, "retired", reason)

    def withdraw(self, exam_item_id: str, reason: str) -> int:
        """Stop marking the questions of one exam item; returns how many that were."""
        ids = [row["id"] for row in self._rows("exam_item_id = ? AND verify_status != 'withdrawn'", exam_item_id)]
        self._take_out(ids, "withdrawn", reason)
        return len(ids)

    def keep(self, exam_item: dict[str, Any]) -> None:
        """An answer that was verified once still holds, unless its exam item now says something else."""
        answer = bool(exam_item.get("answer"))
        content = question_content(exam_item["type"], exam_item, answer=answer)
        for row in self._rows("exam_item_id = ?", exam_item["id"]):
            if question_content(row["type"], json.loads(row["item_json"]), answer=answer) == content:
                self.bring_back("rule_outdated", "id = ?", row["id"])
            else:
                self.retire([row["id"]], "replaced")

    def bring_back(self, reason: str, where: str, *params: object) -> None:
        """The reason for which a question was taken out of use no longer holds."""
        self.conn.execute(
            f"""UPDATE item_bank SET verify_status = 'verified', retired_reason = NULL
                WHERE space_id = ? AND retired_reason = ? AND {where}""",
            (self.space_id, reason, *params),
        )

    def follow_points(self) -> None:
        """Questions leave with their point and come back with it; a card follows its question to another point."""
        active = "kp_id IN (SELECT id FROM knowledge_points WHERE space_id = ? AND status = 'active')"
        self.retire(
            [row["id"] for row in self._rows(f"verify_status = 'verified' AND NOT {active}", self.space_id)], "point_removed",
        )
        self.bring_back("point_removed", active, self.space_id)
        self.conn.execute(
            f"""UPDATE review_cards SET kp_id = (SELECT kp_id FROM item_bank WHERE id = review_cards.item_ref)
                WHERE space_id = ? AND NOT {active}
                  AND item_ref IN (SELECT id FROM item_bank WHERE space_id = ? AND {active})""",
            (self.space_id,) * 4,
        )

    def known_decisions(self, items: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Verdicts for exam items that were checked before and still read the same, by exam item id."""
        known = {}
        for row in self._rows(ANSWERABLE):
            stored = json.loads(row["item_json"])
            for answer in (True, False):
                known[question_content(row["type"], stored, answer=answer)] = stored
        decisions = {}
        for item in items:
            stored = known.get(question_content(item["type"], item, answer=bool(item.get("answer"))))
            if stored:
                decisions[item["id"]] = {
                    "status": "verified", "solved_answer": stored["answer"], "rubric": stored.get("rubric"),
                }
        return decisions

    # Exam items that go away or are written anew: unlink, change them, relink, store, retire_unplaced

    def unlink(self, where: str, *params: object) -> dict[str, sqlite3.Row]:
        """Loosen questions from the exam items `i` that match; returns where each question belonged."""
        places = {row["id"]: row for row in self.conn.execute(
            f"""SELECT b.id, b.exam_item_id, i.score FROM item_bank b JOIN exam_items i ON i.id = b.exam_item_id
                WHERE b.space_id = ? AND {where}""",
            (self.space_id, *params),
        )}
        self.conn.executemany("UPDATE item_bank SET exam_item_id = NULL WHERE id = ?", [(item_id,) for item_id in places])
        return places

    def relink(self, places: dict[str, sqlite3.Row]) -> None:
        """Put questions back to their exam items, as far as these still exist."""
        self.conn.executemany(
            """UPDATE item_bank SET exam_item_id = ?1
               WHERE id = ?2 AND EXISTS (SELECT 1 FROM exam_items WHERE id = ?1 AND space_id = ?3)""",
            [(place["exam_item_id"], item_id, self.space_id) for item_id, place in places.items()],
        )

    def retire_unplaced(self, places: dict[str, sqlite3.Row], reason: str) -> None:
        """Retire questions whose exam item is gone. They keep the points that were printed on the paper."""
        ids = [row["id"] for row in self._rows("exam_item_id IS NULL") if row["id"] in places]
        self.conn.executemany(
            "UPDATE item_bank SET item_json = json_set(item_json, '$.points', ?) WHERE id = ?",
            [(places[item_id]["score"], item_id) for item_id in ids if places[item_id]["score"] is not None],
        )
        self.retire(ids, reason)

    @cached_property
    def _without_a_place(self) -> dict[str, str]:
        rows = self._rows("exam_item_id IS NULL AND origin IN ('exam', 'textbook')")
        return {question_content(row["type"], json.loads(row["item_json"])): row["id"] for row in rows}

    def store(self, entry: dict[str, Any]) -> str:
        """Put a verified question into use and return its id.

        The same question keeps its row, also when its file was removed and added again. If its answer or options
        changed, the old version stays with the student's old results and their cards go on with the new one.
        """
        item, exam_item_id = entry["item"], entry.get("exam_item_id")
        content = question_content(entry["type"], item)
        first_id = str(uuid5(NAMESPACE_URL, f"{self.space_id}:{entry['id']}"))
        other_id = str(uuid5(NAMESPACE_URL, f"{first_id}:{sha256(content.encode()).hexdigest()}"))
        rows = self._rows("(id IN (?, ?) OR exam_item_id = ?)", first_id, other_id, exam_item_id)
        without_a_place = self._without_a_place
        item_id = next(
            (row["id"] for row in rows if question_content(row["type"], json.loads(row["item_json"])) == content),
            without_a_place.get(content),
        )
        if item_id and without_a_place.get(content) == item_id:
            del without_a_place[content]
        values = {
            "id": item_id, "space": self.space_id, "kp": entry["kp_id"], "origin": entry["origin"],
            "exam_item": exam_item_id, "purpose": entry["purpose"], "type": entry["type"],
            "difficulty": entry.get("difficulty"), "item": json.dumps(item, ensure_ascii=False),
            "now": _to_db(utcnow()),
        }
        if item_id:
            self.conn.execute(
                """UPDATE item_bank SET kp_id = :kp, origin = :origin, exam_item_id = :exam_item, purpose = :purpose,
                       difficulty = :difficulty, item_json = :item, verify_status = 'verified', retired_reason = NULL
                   WHERE id = :id""",
                values,
            )
        else:
            item_id = values["id"] = other_id if any(row["id"] == first_id for row in rows) else first_id
            self.conn.execute(
                """INSERT INTO item_bank(id, space_id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                                         item_json, verify_status, created_at)
                   VALUES (:id, :space, :kp, :origin, :exam_item, :purpose, :type, :difficulty, :item, 'verified', :now)""",
                values,
            )
        self.reserve_papers("id = ?", item_id)
        for row in rows:
            if row["id"] != item_id and (row["exam_item_id"] or row["verify_status"] == "verified"):
                self._replace(row["id"], item_id, item)
        return item_id

    def reserve_papers(self, where: str, *params: object) -> None:
        """Questions of a paper that is kept for the full trial exam are offered nowhere else."""
        self.conn.execute(
            f"""UPDATE item_bank SET reserved = COALESCE((
                    SELECT p.reserved_for_mock FROM exam_items i JOIN exam_papers p ON p.id = i.paper_id
                    WHERE i.id = item_bank.exam_item_id), 0)
                WHERE space_id = ? AND {where}""",
            (self.space_id, *params),
        )

    def _replace(self, old: str, new: str, item: dict[str, Any]) -> None:
        self.conn.execute("UPDATE item_bank SET exam_item_id = NULL WHERE id = ?", (old,))
        moved = self.conn.execute(
            """UPDATE review_cards SET item_ref = :new, front = :front, back = :back, source_ref_json = json_set(
                   source_ref_json, '$.original_item_ref', COALESCE(json_extract(source_ref_json, '$.original_item_ref'), :old),
                   '$.same_question', json('true'))
               WHERE space_id = :space AND item_ref = :old AND kind = 'item' AND state != 'archived'""",
            {"new": new, "old": old, "space": self.space_id, "front": item.get("stem", ""),
             "back": item.get("solution") or str(item.get("answer") or "")},
        )
        if moved.rowcount:
            self._met.update((old, new))
        self.retire([old], "replaced")
