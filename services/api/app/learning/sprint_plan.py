"""The plan for the last days before an exam.

A day has several short sessions instead of one lesson. It begins with what the student got wrong and
with what was new the day before. Then come short classes on the topics that bring most per minute, by
their weight in the exam and by what the student does not know yet. What does not fit is left out, the
least useful first, and the plan says so.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from math import ceil
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.learning.planner import PlanningPoint

SPRINT_DAYS = 7  # from here on a day has several short sessions
REVIEW_DAYS = 3  # from here on no ordinary lesson, only short classes on what counts most
CLASS_KINDS = ("lesson", "review")  # the plan items that are taught
_PER_CLASS, _PER_PRACTICE = 3, 4


def short_sessions(session_minutes: int) -> tuple[int, int]:
    """How long a short session is, and how many of them make a day."""
    length = min(25, max(15, round(session_minutes / 10) * 5))
    return length, min(6, max(3, round(session_minutes / length)))


class _Topics:
    """What is still open, and the best use of the next minutes."""

    def __init__(self, points: Mapping[str, PlanningPoint], questions: set[str], mistakes: set[str], length: int) -> None:
        self.points, self.length, self.covered = points, length, set()
        # A topic that has been seen before is asked, not taught again, as long as there are questions.
        self.asked = {key for key in points if key in questions and (key in mistakes or points[key].status != "unseen")}
        self.chain: list[str] = []

    def minutes(self, key: str) -> int:
        return ceil(self.length / _PER_PRACTICE) if key in self.asked else self.points[key].minutes

    def _needed(self, key: str) -> set[str]:
        """The topic and everything that has to be taught before it."""
        needed, pending = set(), [key]
        while pending:
            current = pending.pop()
            if current in needed or current in self.covered or current not in self.points:
                continue
            if current == key or self.points[current].status == "unseen":
                needed.add(current)
                pending.extend(self.points[current].prerequisites)
        return needed

    def _in_order(self, needed: set[str]) -> list[str]:
        ordered: list[str] = []
        while len(ordered) < len(needed):
            rest = needed.difference(ordered)
            ready = [key for key in rest if not rest.intersection(self.points[key].prerequisites)]
            ordered.append(min(ready or rest, key=lambda key: (self.points[key].order, key)))
        return ordered

    def _best(self, minutes: float, *, like: str | None = None) -> list[str]:
        """The topic that brings most per minute, after what it needs, if there is time for all of it.

        With `like`, one more topic for a session that has already begun with that one.
        """
        choices = []
        for key, point in self.points.items():
            if key in self.covered or (like is not None and (key in self.asked) != (like in self.asked)):
                continue
            needed = self._needed(key)
            cost = sum(self.minutes(item) for item in needed)
            alone = len(needed) == 1
            if cost > (minutes * 1.5 if alone and like is None else minutes) or (like is not None and not alone):
                continue
            choices.append((-sum(self.points[item].value for item in needed) / cost, point.order, key, needed))
        return self._in_order(min(choices)[3]) if choices else []

    def next_session(self, minutes: float) -> list[str]:
        """Topics for one short session: a class, or a practice on topics that were seen before."""
        self.chain = self.chain or self._best(minutes)
        if not self.chain:
            return []
        first = self.chain.pop(0)
        self.covered.add(first)
        topics, room = [first], self.length + 2 - self.minutes(first)
        while len(topics) < (_PER_PRACTICE if first in self.asked else _PER_CLASS):
            chosen = self.chain[:1] or self._best(room, like=first)
            if not chosen or self.minutes(chosen[0]) > room or (chosen[0] in self.asked) != (first in self.asked):
                break
            self.chain = self.chain[1:]
            self.covered.add(chosen[0])
            topics.append(chosen[0])
            room -= self.minutes(chosen[0])
        return topics


def _is_open(item: Mapping) -> bool:
    return item.get("status") not in {"done", "skipped"}


def build_sprint_plan(
    points: Mapping[str, PlanningPoint], everything: Mapping[str, PlanningPoint], *, today: date, exam_date: date,
    weekdays: set[int], session_minutes: int, has_practice: set[str], has_mock: bool,
    mistakes: Mapping[str, int] | None = None, kept: Sequence[dict] = (), done_today: int = 0,
) -> dict:
    """`points` are the topics the student does not know yet, `kept` what stays from the plan before."""
    mistakes = {key: count for key, count in (mistakes or {}).items() if key in everything and count > 0}
    questions = (has_practice | set(mistakes)) & set(everything)
    length, per_day = short_sessions(session_minutes)
    until_exam = [today + timedelta(days=offset) for offset in range(max(1, (exam_date - today).days))]
    days = [day for day in until_exam if day == today or day.isoweekday() in weekdays]
    if exam_date == today:
        per_day = 2
    topics = _Topics(points, questions, set(mistakes), length)

    def heaviest(keys: Iterable[str]) -> list[str]:
        return sorted(set(keys) & questions, key=lambda key: (-everything[key].weight, everything[key].order, key))

    taken, taught, seen_today = Counter({today: done_today}), {}, set()
    for item in kept:
        day = date.fromisoformat(item["scheduled_date"]) if item.get("scheduled_date") else today
        if _is_open(item):
            taken[max(today, day)] += 1
            topics.covered.update(item["kp_ids"])
        elif item["kind"] in CLASS_KINDS and (exam_date - day).days <= SPRINT_DAYS:
            taught.setdefault(day, []).extend(item["kp_ids"])
        elif day == today:
            seen_today.update(item["kp_ids"])
    wrong = heaviest(mistakes)
    known = heaviest(set(everything) - set(points))
    mock_day = days[-2] if has_mock and len(days) > 1 and not any(item["kind"] == "mock" for item in kept) else None

    def item_of(day: date, kind: str, keys: list[str], minutes: int, reasons: Mapping[str, str]) -> dict:
        return {
            "kind": kind, "kp_ids": keys, "title": " · ".join(everything[key].name for key in keys),
            "est_minutes": minutes, "scheduled_date": day.isoformat(),
            "why": [{
                "kp_id": key, "weight": round(everything[key].weight, 4), "mastery": round(everything[key].probability, 4),
                "reason": reasons[key], **({"mistakes": mistakes[key]} if reasons[key] == "mistakes" else {}),
            } for key in keys],
        }

    def practice(day: date, reasons: Mapping[str, str]) -> dict:
        keys = list(reasons)[:_PER_PRACTICE]
        topics.covered.update(keys)
        return item_of(day, "practice", keys, length, reasons)

    fresh: list[dict] = []
    repeated: set[str] = set()
    for index, day in enumerate(days):
        free = per_day - taken[day]
        if free <= 0:
            continue
        sessions, closing, last = [], [], index == len(days) - 1
        if day == mock_day:
            closing.append({
                "kind": "mock", "kp_ids": [], "title": "Practice exam", "est_minutes": session_minutes,
                "scheduled_date": day.isoformat(),
            })
        # First what was wrong and what was new the last time.
        latest = max((before for before in taught if before < day), default=None)
        warm = {key: "mistakes" for key in wrong if day != today or key not in seen_today}
        for key in heaviest(taught.get(latest, ())):
            if day != today or key not in seen_today:
                warm.setdefault(key, "yesterday")
        if warm and len(closing) < free:
            for key in heaviest(topics.asked - topics.covered):
                warm.setdefault(key, "again")
            sessions.append(practice(day, warm))
            wrong = [key for key in wrong if key not in sessions[0]["kp_ids"]]
        # On the last day the most important topics are asked once more at the end.
        asked_today = set(sessions[0]["kp_ids"]) if sessions else set()
        check = heaviest(key for keys in taught.values() for key in keys if key not in asked_today)
        if last and index and check and len(sessions) + len(closing) < free - 1:
            closing.append(practice(day, {key: "check" for key in check}))
        # The rest of the time goes to what brings most.
        later = sum(max(0, per_day - taken[after] - 1) for after in days[index + 1:])
        while (room := free - len(sessions) - len(closing)) > 0:
            kind = "lesson" if (exam_date - day).days > REVIEW_DAYS else "review"
            keys = topics.next_session((room + later) * length)
            if keys and keys[0] in topics.asked:
                sessions.append(item_of(day, "practice", keys, length, dict.fromkeys(keys, "again")))
            elif keys:
                reasons = {key: "new" if points[key].status == "unseen" else "again" for key in keys}
                sessions.append(item_of(day, kind, keys, max(10, sum(topics.minutes(key) for key in keys)), reasons))
                taught.setdefault(day, []).extend(keys)
            else:  # Everything has had its turn. Topics without questions are gone over once more.
                before = {key for earlier in taught if earlier < day for key in taught[earlier]} & set(points)
                keys = sorted(before - questions - repeated, key=lambda key: (-points[key].weight, points[key].order))[:_PER_CLASS]
                if not keys:
                    break
                repeated.update(keys)
                sessions.append(item_of(day, kind, keys, length, dict.fromkeys(keys, "again")))
        if not sessions and not closing and known:
            sessions.append(practice(day, dict.fromkeys(known, "keep")))
            known = known[_PER_PRACTICE:] or heaviest(set(everything) - set(points))
        fresh += sessions + closing

    in_time = topics.covered | {key for keys in taught.values() for key in keys}
    left_out = sorted((key for key in points if key not in in_time), key=lambda key: (-points[key].weight, points[key].order, key))
    left_weight = sum(points[key].weight for key in left_out)
    still_open = [item for item in kept if _is_open(item)]
    planned = sorted([*still_open, *fresh], key=lambda item: item.get("scheduled_date") or today.isoformat())
    return {
        "items": [*(item for item in kept if not _is_open(item)), *planned],
        "deferred": left_out, "deferred_weight": round(left_weight, 4), "over_capacity": False,
        "capacity_minutes": len(days) * per_day * length,
        "final_review_only": (exam_date - today).days <= REVIEW_DAYS,
        "sprint": {
            "days": len(days), "sessions_per_day": per_day, "session_minutes": length,
            "covered": len(points) - len(left_out), "covered_weight": round(1 - left_weight, 4) if points else 1.0,
            "unused_days": len(until_exam) - len(days), "mistakes": sum(mistakes.values()),
        },
    }
