"""A stand-in model that answers from what the uploaded files say, and a student who uses the app over HTTP.

Files are written for the stand-in:

    Idea: Momentum                                          one knowledge point
    1) Momentum of two carts: 12 + 30 = ? Answer: 42 Points: 5
    2) Momentum, the right sum: 7 + 6 = ? A: 12 B: 13 Answer: B Points: 5

Two files therefore give two different sets of points and questions, and the independent solver really adds up.
"""
from __future__ import annotations

import json
import re
import time
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_container
from app.llm.errors import LLMOutputError
from app.main import create_app
from app.services.browser_session import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from fakes.e2e import BrowserHarnessGateway

BASE = "http://127.0.0.1:8000"
_QUESTION = re.compile(
    r"^(?P<no>\S+)\) (?P<stem>.+?)(?P<options>(?: [A-D]: \S+)*)(?: Answer: (?P<answer>\S+))?(?: Points: (?P<score>\d+))?$",
    re.M,
)


def _data(block: str):
    return json.loads(re.search(r"<data[^>]*>(.*)</data>", block, re.S)[1])


def _sum(text: str) -> str:
    left, right = re.search(r"(\d+) \+ (\d+)", text).groups()
    return str(int(left) + int(right))


class ReadingGateway(BrowserHarnessGateway):
    calls: list[str] = []
    solver: dict[str, str] = {}

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **options):
        raw = self.reply(prompt_name, variables)
        type(self).calls.append(prompt_name)
        if raw is None:
            return await super().complete_tagged(role, prompt_name, variables, parse=parse, **options)
        if isinstance(raw, Exception):
            raise raw
        try:
            return parse(raw)
        except ValueError:
            type(self).calls.append(prompt_name)
        try:
            return parse(raw)  # Asked again, this model says the same.
        except ValueError:
            raise LLMOutputError(public_detail="The reply cannot be used.", prompt_name=prompt_name) from None

    def reply(self, prompt_name: str, variables: dict[str, str]) -> str | None:
        if prompt_name == "analysis/kp_extract":
            return "".join(
                f"<kp><name>{name}</name><kind>concept</kind><importance>core</importance><difficulty>1</difficulty>"
                f"<summary>{name} in one line.</summary><pages>{page['page_no']}</pages></kp>"
                for page in _data(variables["page_content"])
                for name in re.findall(r"^Idea: (.+?)\s*$", page["markdown"], re.M)
            )
        if prompt_name == "analysis/exam_segment":
            items = "".join(
                f"<item><no>{found['no']}</no><type>{'choice' if found['options'] else 'numeric'}</type>"
                f"<stem>{found['stem']}</stem>"
                + "".join(
                    f"<option><key>{key}</key><text>{text}</text></option>"
                    for key, text in re.findall(r"([A-D]): (\S+)", found["options"])
                )
                + f"<answer>{found['answer'] or ''}</answer><score>{found['score'] or ''}</score>"
                f"<difficulty>2</difficulty><pages>{page['page_no']}</pages></item>"
                for page in _data(variables["page_content"])
                for found in _QUESTION.finditer(page["markdown"])
            )
            return f"<paper><name>Paper</name></paper>{items}"
        if prompt_name == "analysis/item_map":
            points = _data(variables["knowledge_candidates"])
            return "".join(
                f"<map><item>{item['key']}</item>"
                + "".join(f"<kp>{point['key']}</kp>" for point in points if point["name"] in item["stem"])
                + "</map>"
                for item in _data(variables["exam_items"])
            )
        if prompt_name == "analysis/item_solve":
            stem = _data(variables["item_stem"])["stem"]
            answer = next((value for part, value in self.solver.items() if part in stem), None) or _sum(stem)
            return f"<solve><answer>{answer}</answer><confidence>high</confidence><valid>true</valid><reason>added</reason></solve>"
        if prompt_name == "analysis/item_equiv":
            last = [re.findall(r"\d+", variables[name])[-1:] for name in ("candidate_answer", "reference_answer")]
            return f"<comparison><equivalent>{str(last[0] == last[1]).lower()}</equivalent></comparison>"
        if prompt_name == "analysis/diagnostic_generate":
            return "".join(
                f"<item><kp>{point['id']}</kp><type>numeric</type><stem>Quick look at {point['name']}: 2 + 3 = ?</stem>"
                "<answer>5</answer><solution>2 + 3 = 5</solution><difficulty>2</difficulty></item>"
                for point in _data(variables["knowledge_candidates"])
            )
        return None


class Student:
    """One student and one course, used the way the pages use it."""

    def __init__(self, settings, gateway=ReadingGateway, name: str = "Physics", course: str | None = None) -> None:
        gateway.calls, gateway.solver = [], {}
        self.gateway = gateway
        self.app = create_app(settings=settings, gateway_factory=gateway)
        self.container = self.app.dependency_overrides[get_container]()
        self.repository = self.container.repository
        self._running = TestClient(self.app, base_url=BASE, client=("127.0.0.1", 51000))
        self.http = self._running.__enter__()
        assert self.http.post("/api/v2/session/bootstrap").status_code == 200
        self.headers = {CSRF_HEADER_NAME: self.http.cookies[CSRF_COOKIE_NAME], "Origin": BASE}
        self.course = course
        if course is None:
            self.course = self.call("POST", "/courses", {"name": name}, status=201)["id"]
            self.repository.upsert_course_enrollment(self.course, {"self_level": "basic"})

    def __enter__(self) -> "Student":
        return self

    def __exit__(self, *_exc) -> None:
        self._running.__exit__(None, None, None)

    def call(self, method: str, path: str, body=None, *, status: int = 200):
        response = self.http.request(method, f"/api/v2{path}", json=body, headers=self.headers)
        assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text[:300]}"
        return response.json() if response.content else None

    def rows(self, sql: str, *params) -> list[dict]:
        with self.repository.connection() as conn:
            return [dict(row) for row in conn.execute(sql, params)]

    # Files and the course map

    def add(self, name: str, text: str, role: str, **metadata) -> str:
        response = self.http.post(
            f"/api/v2/courses/{self.course}/materials", headers=self.headers,
            files=[("files", (name, text.encode()))], data={"metadata": json.dumps([{"role": role, **metadata}])},
        )
        assert response.status_code == 201, response.text
        return response.json()[0]["id"]

    def remove(self, material_id: str) -> None:
        self.call("DELETE", f"/courses/{self.course}/materials/{material_id}", status=204)

    def analyse(self, *, expect: str = "completed") -> dict:
        self.call("POST", f"/courses/{self.course}/analysis/start", {"confirmed": True})
        return self.wait(expect=expect)

    def wait(self, *, expect: str = "completed") -> dict:
        for _ in range(500):
            job = self.call("GET", f"/courses/{self.course}/analysis/status")
            if job and job["status"] in {"completed", "failed"}:
                assert job["status"] == expect, job
                return job
            time.sleep(0.02)
        raise AssertionError("The analysis did not come to an end.")

    def points(self) -> dict[str, dict]:
        units = self.call("GET", f"/courses/{self.course}/map")["units"]
        return {point["name"]: point for unit in units for point in unit["knowledge_points"]}

    # Questions and answers

    def question(self, point: str, stem: str, answer: str, **fields) -> str:
        """Put one more question into the course, as a prepared lesson or the solving room does."""
        now, item_id = "2026-12-01T09:00:00+00:00", str(uuid4())
        item = {"stem": stem, "answer": answer, "solution": f"It is {answer}.", "verify": {"status": "verified"}, **fields}
        with self.repository.connection() as conn:
            conn.execute(
                """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, difficulty, item_json,
                                         verify_status, created_at)
                   SELECT ?, space_id, id, 'generated', 'check', ?, 2, ?, 'verified', ?
                   FROM knowledge_points WHERE space_id = ? AND name = ?""",
                (item_id, "choice" if fields.get("options") else "numeric", json.dumps(item), now, self.course, point),
            )
        return item_id

    def practise(self, points: list[str], answers: dict[str, str] | None = None, *, hand_in: bool = True) -> dict:
        """Work through one practice; `answers` maps a part of the question to what the student writes."""
        plan_item = self.plan_practice(points)
        run = self.call("POST", f"/plan-items/{plan_item}/practice")
        for item in run["items"]:
            for part, value in (answers or {}).items():
                if part in item["stem"]:
                    self.call("PUT", f"/practice/{run['id']}/answer", {"item_id": item["id"], "answer": value})
        return self.call("POST", f"/practice/{run['id']}/submit") if hand_in else run

    def plan_practice(self, points: list[str]) -> str:
        item_id = str(uuid4())
        with self.repository.connection() as conn:
            marks = ",".join("?" for _ in points)
            ids = [row["id"] for row in conn.execute(
                f"SELECT id FROM knowledge_points WHERE space_id = ? AND name IN ({marks})", (self.course, *points),
            )]
            conn.execute(
                "INSERT INTO study_plans(id, space_id, version, status, created_at) VALUES (?, ?, ?, 'done', ?)",
                (f"plan-{item_id}", self.course, uuid4().int % 1_000_000, "2026-12-01T09:00:00+00:00"),
            )
            conn.execute(
                """INSERT INTO plan_items(id, plan_id, space_id, ord, kind, title, kp_ids_json, est_minutes)
                   VALUES (?, ?, ?, 1, 'practice', 'Practice', ?, 30)""",
                (item_id, f"plan-{item_id}", self.course, json.dumps(ids)),
            )
        return item_id

    def offered(self, points: list[str]) -> set[str]:
        """The questions that a new practice would hold now."""
        plan_item = self.plan_practice(points)
        response = self.http.post(f"/api/v2/plan-items/{plan_item}/practice", headers=self.headers, json={})
        return {item["stem"] for item in response.json()["items"]} if response.status_code == 200 else set()

    def report(self, run_id: str) -> dict:
        return self.call("GET", f"/practice/{run_id}")

    def due(self) -> list[dict]:
        return self.call("GET", f"/courses/{self.course}/review?limit=100")["cards"]

    def mistakes(self) -> list[dict]:
        return self.call("GET", f"/courses/{self.course}/mistakes")["cards"]

    def answer(self, card: dict, value) -> dict:
        return self.call("POST", f"/review/cards/{card['id']}/answer", {"answer": value})

    def work(self, run_id: str) -> dict:
        """What the student sees of their own work so far."""
        def shown(card: dict) -> tuple:
            item = card.get("item") or {}
            return card["id"], card["kind"], item.get("type"), item.get("stem"), json.dumps(item.get("options"))

        report = self.report(run_id)
        return {
            "due": sorted(shown(card) for card in self.due()),
            "mistakes": sorted(shown(card) for card in self.mistakes()),
            "score": (report["score"], report["max_score"]),
            "report": [
                (entry["stem"], entry["learner_answer"], entry["verdict"], entry["score"], entry["max_score"], entry["answer"])
                for entry in report["debrief"]
            ],
        }
