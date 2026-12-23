"""Record a real lesson on one page with a simulated student, and let a second reader check it.

    python evals/page_lesson.py record refraction --base-url http://127.0.0.1:11434/v1 --model qwen3
    python evals/page_lesson.py read refraction --base-url ... --model ...
    python evals/page_lesson.py table

`record` starts the app in an empty data folder, hands it the page as a browser would and takes the lesson from
the first sentence to the last through the classroom's own websocket. The student is a second conversation with a
model. It believes something wrong (evals/students/) and sees only what a student sees: no plan, no answers.
`read` gives the finished recording to a reader who knows neither the plan nor the prompts. `table` needs no model.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import shutil
import socket
import subprocess
import sys
from collections import Counter
from contextlib import aclosing, suppress
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/api"))

import httpx  # noqa: E402
import keyring  # noqa: E402
import uvicorn  # noqa: E402
from keyring.backends.fail import Keyring  # noqa: E402
from websockets.asyncio.client import connect  # noqa: E402

from app.api.deps import get_container  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.llm.gateway import LLMGateway  # noqa: E402
from app.main import create_app  # noqa: E402
from app.supervision.reports import update_parent_settings  # noqa: E402
from app.teaching.sketch import read_sketch  # noqa: E402
from app.teaching.validators import board_words  # noqa: E402

STUDENTS = ROOT / "evals/students"
PROMPTS = ROOT / "evals/prompts"
OUT = ROOT / "evals/out/page-lessons"
# After these the student may speak up without having been asked.
_TALKED = {"EXPLAIN", "REEXPLAIN", "REPEAT", "EXAMPLE", "ANSWER_QUESTION"}
_MOST_TURNS = 40


@dataclass
class Line:
    """A connection to an OpenAI-compatible model, for the student and for the reader."""

    base_url: str
    key: str
    model: str
    patience: float = 900
    calls: list[dict] = field(default_factory=list)

    async def ask(self, prompt: str, payload: dict, *, who: str) -> dict:
        system = (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        for attempt in range(2):
            started = monotonic()
            text = await self._complete(messages)
            self.calls.append({"role": who, "seconds": round(monotonic() - started, 1), "told": messages, "text": text})
            try:
                return _json_in(text)
            except ValueError:
                if attempt:
                    raise
                messages = [*messages, {"role": "assistant", "content": text or "-"},
                            {"role": "user", "content": "只输出那一个 JSON 对象。"}]
        raise AssertionError("unreachable")

    async def _complete(self, messages: list[dict]) -> str:
        parts: list[str] = []
        async with (
            httpx.AsyncClient(timeout=httpx.Timeout(self.patience, connect=15), trust_env=False) as client,
            client.stream(
                "POST", f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": self.model, "messages": messages, "stream": True,
                      "response_format": {"type": "json_object"}},
            ) as response,
        ):
            if response.status_code != 200:
                raise SystemExit(f"The model answered {response.status_code}: {(await response.aread())[:300]!r}")
            async for line in response.aiter_lines():
                if not line.startswith("data:") or line.strip() == "data: [DONE]":
                    continue
                for choice in json.loads(line[5:]).get("choices") or ():
                    parts.append((choice.get("delta") or {}).get("content") or "")
        return "".join(parts)


def _json_in(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("No JSON object in the answer")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("The answer is not a JSON object")
    return value


def listening(gateway: type[LLMGateway], calls: list[dict], pictures: Path | None = None) -> type[LLMGateway]:
    """The app's own gateway, which also writes down what each call was told and what came back."""

    class Listening(gateway):  # type: ignore[misc, valid-type]
        async def _stream(self, role, resolved, request, *args, **kwargs):
            if pictures is not None:
                request = _pictures_as_files(request, pictures)
            call = {"role": role, "told": request.system, "asked": _spoken_to(request), "text": ""}
            calls.append(call)
            started = monotonic()
            try:
                async with aclosing(super()._stream(role, resolved, request, *args, **kwargs)) as chunks:
                    async for chunk in chunks:
                        if chunk.text and "first_words" not in call:
                            call["first_words"] = round(monotonic() - started, 1)
                        call["text"] += chunk.text
                        if chunk.usage is not None:
                            call["tokens"] = [chunk.usage.input_tokens, chunk.usage.output_tokens]
                        yield chunk
            finally:
                call["seconds"] = round(monotonic() - started, 1)

    return Listening


def _spoken_to(request) -> str:
    return "\n\n".join(
        message.content if isinstance(message.content, str)
        else "\n".join(part.get("text") or "[picture]" for part in message.content)
        for message in request.messages
    )


def _pictures_as_files(request, folder: Path):
    """For a bridge that can open files but takes no pictures: name the file in the text instead."""
    messages = []
    for message in request.messages:
        if isinstance(message.content, str):
            messages.append(message)
            continue
        parts = []
        for part in message.content:
            if part.get("type") != "image":
                parts.append(part)
                continue
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{len(list(folder.iterdir())) + 1:02d}.{(part.get('mime') or 'image/png').split('/')[-1]}"
            target.write_bytes(base64.b64decode(part["image_b64"]))
            parts.append({"type": "text", "text": f"[The picture is in this file, open it first: {target.resolve().as_posix()}]"})
        messages.append(message.model_copy(update={"content": parts}))
    return request.model_copy(update={"messages": messages})


class Browser:
    """The requests that a browser makes, in the same order and through the same doors."""

    def __init__(self, origin: str) -> None:
        self.origin = origin
        self.client = httpx.AsyncClient(
            base_url=f"{origin}/api/v2", headers={"Origin": origin}, timeout=120, trust_env=False,
        )

    async def open(self) -> None:
        (await self.client.post("/session/bootstrap")).raise_for_status()
        self.client.headers["X-CSRF-Token"] = self.client.cookies["companion_csrf"]

    async def get(self, path: str) -> dict:
        return self._read(await self.client.get(path))

    async def post(self, path: str, body: dict | None = None, **kwargs) -> dict:
        return self._read(await self.client.post(path, **({"json": body} if body is not None else {}), **kwargs))

    @staticmethod
    def _read(response: httpx.Response) -> dict:
        if response.is_error:
            raise SystemExit(f"{response.request.url.path} answered {response.status_code}: {response.text[:300]}")
        return response.json()

    async def classroom(self, lesson_id: str):
        ticket = (await self.post(f"/lessons/{lesson_id}/ticket"))["ticket"]
        cookies = "; ".join(f"{name}={value}" for name, value in self.client.cookies.items())
        return connect(
            f"{self.origin.replace('http', 'ws', 1)}/api/v2/lessons/{lesson_id}/live",
            subprotocols=["companion-v1", f"ticket.{ticket}"], origin=self.origin,
            additional_headers={"Cookie": cookies}, ping_interval=None, max_size=None, proxy=None,
        )


class Recording:
    """What happens in the lesson, as it is seen from the learner's seat."""

    def __init__(self, student: dict, page: dict, line: Line, *, patience: float) -> None:
        self.student, self.page, self.line, self.patience = student, page, line, patience
        self.seen: list[dict] = []
        self.turns: list[dict] = []
        self.recap: dict = {}
        self.last: dict | None = None

    async def take(self, socket) -> None:
        async def send(kind: str, data: dict) -> None:
            self.last = {"type": kind, "data": data}
            await socket.send(json.dumps(self.last, ensure_ascii=False))

        rows: list[dict] = []
        stumbles = 0
        await send("lesson.control", {"action": "resume", "audio": False})
        while True:
            message = json.loads(await asyncio.wait_for(socket.recv(), self.patience))
            kind, data = message["type"], message["data"]
            if kind == "recap":
                self.recap = data
                return
            if kind == "error":
                stumbles += 1
                print(f"  the classroom reports {data.get('code')}, trying again", flush=True)
                if stumbles > 3 or not data.get("recoverable"):
                    raise SystemExit(f"The lesson stopped: {data}")
                await asyncio.sleep(2)
                await socket.send(json.dumps(self.last, ensure_ascii=False))
                continue
            rows.append(message)
            # The state closes every step of the classroom.
            if kind != "state":
                continue
            step, rows, stumbles = rows, [], 0
            self.seen += self._notice(step)
            if not any(row["type"] == "beat.start" for row in step):
                continue
            await self._react(step, send)

    def _notice(self, step: list[dict]) -> list[dict]:
        noticed = []
        for row in step:
            data = row["data"]
            if row["type"] == "beat.start":
                print(f"  {data['move'].lower()}", flush=True)
            if row["type"] == "say":
                noticed.append({"who": "老师", "said": data["text"]})
            elif row["type"] == "board" and data.get("type") != "slide" and data.get("content"):
                noticed.append({"who": "板书", "shows": board_words(data).strip()})
            elif row["type"] == "judge" and data.get("verdict"):
                noticed.append({"who": "判定", "says": data["verdict"]})
        return noticed

    async def _react(self, step: list[dict], send) -> None:
        gen, seq = step[-1]["gen"], max(row["seq"] for row in step)
        ask = next((row["data"] for row in reversed(step) if row["type"] == "ask"), None)
        move = next(row["data"]["move"] for row in step if row["type"] == "beat.start")
        if ask is None and move not in _TALKED:
            await send("playback.done", {"gen": gen})
            return
        if len(self.turns) >= _MOST_TURNS:
            raise SystemExit("The lesson does not come to an end.")
        widget = (ask or {}).get("widget") or {}
        now = {"kind": "question", **widget} if widget else {"kind": "open" if ask else "listen"}
        answer = await self.line.ask("page_student", {
            "student": {key: self.student[key] for key in ("name", "who", "believes", "because", "comes_out_as")},
            "page": self.page["text"], "student_asked": self.student["question"],
            "lesson_so_far": self.seen, "thought_before": [turn["thinks"] for turn in self.turns[-3:]], "now": now,
        }, who="student")
        says = " ".join(str(answer.get("says") or "").split())[:300]
        options = {str(option["key"]): option["text"] for option in widget.get("options") or ()}
        chosen = [str(key).strip().upper()[:1] for key in answer.get("choice") or () if str(key).strip()]
        chosen = [key for key in chosen if key in options]
        turn = {
            "after": seq, "gen": gen, "to": ask["purpose"] if ask else "listen",
            "thinks": str(answer.get("thinks") or ""), "belief": str(answer.get("belief") or "holds").strip(),
        }
        unknown = bool(answer.get("dont_know")) or bool(ask) and not (chosen or says)
        if ask is None:
            turn["text"] = says
            command = ("student.text", {"text": says}) if says else ("playback.done", {"gen": gen})
        elif widget and options and not unknown and chosen:
            turn |= {"text": "　".join(f"{key}. {options[key]}" for key in chosen), "chose": chosen}
            command = ("student.answer", {
                "item_id": ask["item_id"], "value": chosen if widget["type"] == "multi" else chosen[0],
            })
        elif widget and (unknown or options):
            turn |= {"text": "", "dont_know": True}
            command = ("student.answer", {"item_id": ask["item_id"], "dont_know": True})
        elif widget:
            turn["text"] = says
            command = ("student.answer", {"item_id": ask["item_id"], "value": says, "via": "text"})
        elif unknown and not says:
            turn |= {"text": "", "dont_know": True}
            command = ("student.quick", {"kind": "skip"})
        else:
            turn["text"] = says
            command = ("student.reply", {"purpose": ask["purpose"], "value": says})
        self.turns.append(turn)
        if turn["text"] or turn.get("dont_know"):
            self.seen.append({"who": "我", "said": turn["text"] or "不知道"})
            print(f"    student: {turn['text'] or '(does not know)'}  [{turn['belief']}]", flush=True)
        await send(*command)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _squeezed(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text)


def _passages_of(page: dict, words: str) -> list[int]:
    wanted = _squeezed(words)
    return [entry["number"] for entry in page["passages"] if wanted and wanted in _squeezed(entry["text"])][:1]


def _known(call: dict, stems: dict[str, str]) -> dict:
    """What the tutor had been told about the learner when it said this."""
    found = re.search(r'<data name="lesson">(.*?)</data>', call["asked"], re.DOTALL)
    lesson = json.loads(found[1]) if found else {}
    data = lesson.get("move_data") or {}
    request = lesson.get("student_request") or {}
    return {key: value for key, value in {
        "asked": request.get("question"), "marked": request.get("marked"),
        "probably_missing": lesson.get("probably_missing"),
        "often_believed": (lesson.get("segment") or {}).get("misconceptions"),
        "said": next((
            data[key] for key in ("prediction", "question", "student_reason", "student_summary", "student_next_step")
            if data.get(key)
        ), None),
        "answers": {stems.get(key, key): verdict for key, verdict in (lesson.get("resolved_questions") or {}).items()},
        "held_wrongly_before": lesson.get("held_wrongly_before"), "doubts": lesson.get("page_doubts"),
    }.items() if value}


def _told_for(rows: list[dict], calls: list[dict]) -> dict[int, dict]:
    """The call that each beat came from, in the order of the lesson. Beats prepared for nothing are nobody's."""
    first_words: dict[int, str] = {}
    for row in rows:
        if row["type"] == "say":
            first_words.setdefault(row["gen"], _squeezed(row["data"]["text"])[:14])
    found, position = {}, 0
    for gen, words in sorted(first_words.items()):
        for index in range(position, len(calls)):
            if calls[index]["role"] == "live" and words and words in _squeezed(calls[index]["text"]):
                found[gen], position = calls[index], index + 1
                break
    return found


def assemble(student: dict, page: dict, rows: list[dict], turns: list[dict], *, items: dict, recap: dict, calls: list[dict]) -> dict:
    """The recording in the form that the replay player reads. Nothing is left out and nothing is reworded."""
    events: list[dict] = []
    stems = {key: item["stem"] for key, item in items.items()}
    waiting = sorted(turns, key=lambda turn: turn["after"])

    def add(row: dict) -> None:
        events.append({"seq": len(events) + 1, "gen": row["gen"], "type": row["type"], "data": row["data"]})

    for row in sorted(rows, key=lambda row: row["seq"]):
        while waiting and waiting[0]["after"] < row["seq"]:
            turn = waiting.pop(0)
            add({"gen": turn["gen"], "type": "student", "data": {key: turn[key] for key in turn if key not in {"after", "gen"}}})
        data = row["data"]
        if row["type"] == "board" and data.get("type") == "slide":
            data = {**data, "content": re.sub(r'("image_url":\s*)"[^"]*"', r'\1"page.jpg"', data.get("content") or "")}
        add({**row, "data": data})
    knew = {str(gen): _known(call, stems) for gen, call in _told_for(rows, calls).items()}
    return {
        "schema_version": 1, "kind": "page_lesson", "title": student["title"], "subtitle": student["question"],
        "course": page["title"], "tutor": student["tutor"],
        "student": {key: student[key] for key in ("name", "who", "believes", "misunderstanding")},
        "page": {key: page[key] for key in ("title", "text", "passages", "marked", "picture", "question")},
        "events": events, "knew": knew,
        "questions": [
            {"id": key, **{part: item.get(part) for part in ("stem", "options", "answer", "solution")}}
            for key, item in items.items() if any(row["type"] == "ask" and row["data"].get("item_id") == key for row in rows)
        ],
        "branches": {}, "choice_answers": {}, "recap": {key: recap.get(key) for key in ("summary", "believed", "own_words")},
    }


async def record(
    name: str, line: Line, folder: Path, *, tutor: str | None = None, pictures: bool = False,
    gateway: type[LLMGateway] = LLMGateway, patience: float = 900,
) -> dict:
    student = json.loads((STUDENTS / f"{name}.json").read_text(encoding="utf-8"))
    student["tutor"] = tutor or student["tutor"]
    commit = _commit()
    data = folder / "data"
    if (folder / "replay.json").exists():
        raise SystemExit(f"{folder} already holds a recording. Name another folder with --out.")
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    calls: list[dict] = []
    port = _free_port()
    origin = f"http://127.0.0.1:{port}"
    settings = Settings(
        COMPANION_DATA_DIR=str(data), app_base_url=origin, api_base_url=origin,
        builtin_neural_tts_enabled=False, _env_file=None,
    )
    app = create_app(gateway_factory=listening(gateway, calls, folder / "pictures" if pictures else None), settings=settings)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    browser = Browser(origin)
    started = monotonic()
    try:
        while not server.started:
            if serving.done():
                raise SystemExit("The app did not start.")
            await asyncio.sleep(0.05)
        await browser.open()
        container = app.dependency_overrides[get_container]()
        # The lesson runs at the speed of the model's connection, so reminders by the clock would come out of turn.
        await _switch_off_reminders(container)
        await _connect(browser, container, line, patience, pictures)
        source = await browser.post("/pages", files={"file": (Path(student["page"]).name, (ROOT / student["page"]).read_bytes(), "application/pdf")})
        where = f"/pages/{source['material_id']}/1"
        view = await browser.get(where)
        marked = _passages_of(view, student["stuck_on"])
        lesson = await browser.post(f"{where}/lesson", {
            "question": student["question"], "passages": marked, "character_id": student["tutor"],
        })
        while lesson["status"] == "reading":
            await asyncio.sleep(0.5)
            lesson = await browser.get(f"/page-lessons/{lesson['id']}")
        if lesson["status"] != "ready":
            raise SystemExit(f"The page could not be opened: {lesson['error']}")
        page = {
            "title": view["title"], "text": "\n".join(entry["text"] for entry in view["passages"]),
            "passages": view["passages"], "marked": marked, "picture": "page.jpg", "question": student["question"],
        }
        picture = await browser.client.get(f"{where}/picture", params={"size": "full"})
        picture.raise_for_status()
        (folder / "page.jpg").write_bytes(picture.content)
        seat = Recording(student, page, line, patience=patience)
        async with await browser.classroom(lesson["lesson_id"]) as classroom:
            await seat.take(classroom)
        rows = await browser.get(f"/lessons/{lesson['lesson_id']}/events")
        space, items, tomorrow, noted = _after_class(container, lesson["lesson_id"])
        recording = assemble(student, page, rows, seat.turns, items=items, recap=seat.recap, calls=calls)
        recording |= {
            "model": line.model, "recorded_at": date.today().isoformat(),
            "made": {
                "command": f"python evals/page_lesson.py record {name}", "commit": commit,
                "student": "The student is a second conversation with the same model. It sees the page and the lesson, never the plan or the answers.",
                "picture_read": bool(pictures),
                "calls": dict(Counter(call["role"] for call in (*calls, *line.calls))),
                "minutes": round((monotonic() - started) / 60, 1),
            },
            "tomorrow": tomorrow, "noted": noted,
        }
        return recording
    finally:
        _write_calls(folder / "calls.jsonl", [*calls, *line.calls])
        await browser.client.aclose()
        server.should_exit = True
        with suppress(asyncio.CancelledError):
            await serving


async def _connect(browser: Browser, container, line: Line, patience: float, pictures: bool) -> None:
    roles = ["live", "analysis", "checker", *(["vision"] if pictures else [])]
    connection = await browser.post("/providers/connections", {
        "provider": "openai-compatible", "label": "Recording", "base_url": line.base_url, "api_key": line.key,
        "role_models": {role: line.model for role in roles}, "overwrite_roles": True,
    })
    assigned = container.providers.get_roles()
    container.providers.set_roles({
        role: assigned[role].model_copy(update={"params": {**assigned[role].params, "timeout_s": patience}}) for role in roles
    })
    if any(assigned[role].connection_id != connection["id"] for role in roles):
        raise SystemExit("The connection was not taken for every role.")


async def _switch_off_reminders(container) -> None:
    await asyncio.to_thread(update_parent_settings, container.repository, supervision_intensity="quiet")


def _after_class(container, lesson_id: str) -> tuple[str, dict, list[dict], list[str]]:
    space = container.repository.lesson_course(lesson_id)
    lesson = container.repository.get_lesson(space, lesson_id)
    plan = container.repository.get_lesson_plan(space, lesson["plan_item_id"], lesson_plan_id=lesson["lesson_plan_id"])["plan"]
    with container.repository.connection() as conn:
        cards = conn.execute(
            "SELECT kind, front, back, due_at FROM review_cards WHERE source_lesson_id = ? ORDER BY due_at", (lesson_id,),
        ).fetchall()
        noted = conn.execute("SELECT text FROM misconceptions WHERE space_id = ? ORDER BY first_seen_at", (space,)).fetchall()
    return space, plan["items"], [dict(card) for card in cards], [row["text"] for row in noted]


def _commit() -> str:
    """The code that is about to run. A + says that files were changed after that commit."""
    def git(*words: str) -> str:
        return subprocess.run(
            ["git", "-C", str(ROOT), *words], capture_output=True, text=True, timeout=20, check=True,
        ).stdout.strip()

    try:
        return git("rev-parse", "--short", "HEAD") + "+" * bool(git("status", "--porcelain", "--", "services", "libs", "evals"))
    except (OSError, subprocess.SubprocessError):
        exported = ROOT / "COMMIT"
        return exported.read_text(encoding="utf-8").strip() if exported.is_file() else ""


def _write_calls(path: Path, calls: list[dict]) -> None:
    path.write_text("".join(json.dumps(call, ensure_ascii=False) + "\n" for call in calls), encoding="utf-8")


def for_the_reader(recording: dict) -> list[dict]:
    """The lesson as numbered lines. The student's private thoughts and the tutor's notes stay out."""
    lines = []
    for event in recording["events"]:
        n, data = event["seq"], event["data"]
        if event["type"] == "say":
            lines.append({"n": n, "who": "tutor", "says": data["text"]})
        elif event["type"] == "board" and data.get("type") != "slide" and data.get("content"):
            drawing = read_sketch(data["content"]) if data.get("type") == "sketch" else None
            lines.append({"n": n, "who": "board", "shows": board_words(data).strip(), **({"drawing": drawing} if drawing else {})})
        elif event["type"] == "ask" and data.get("widget"):
            widget = data["widget"]
            lines.append({"n": n, "who": "question", "stem": widget["stem"], "options": widget.get("options") or []})
        elif event["type"] == "student" and (data.get("text") or data.get("dont_know")):
            lines.append({"n": n, "who": "student", "says": data.get("text") or "不知道"})
        elif event["type"] == "judge" and data.get("verdict"):
            lines.append({"n": n, "who": "verdict", "says": data["verdict"]})
    return lines


async def read(recording: dict, line: Line) -> dict:
    """Two separate questions, so that the search for errors is not coloured by whether the teaching was good."""
    lesson = for_the_reader(recording)
    facts = await line.ask("page_reader_facts", {
        "page": recording["page"]["text"], "lesson": lesson, "questions": recording["questions"],
    }, who="reader")
    teaching = await line.ask("page_reader_teaching", {
        "page": recording["page"]["text"], "misunderstanding": recording["student"]["misunderstanding"], "lesson": lesson,
    }, who="reader")
    return {"model": line.model, "read_at": date.today().isoformat(), "facts": facts, "teaching": teaching}


def _shown(entry: dict) -> str:
    return " ".join(str(value) for value in (entry.get("says"), entry.get("shows"), entry.get("stem"),
                                             *(option.get("text") for option in entry.get("options") or ())) if value)


def _quoted(claim: object, lines: dict[int, str]) -> bool:
    """A reader's claim counts only when its quote stands in the recording, at the line named or right next to it."""
    if not isinstance(claim, dict) or type(claim.get("n")) is not int:
        return False
    quote = _squeezed(str(claim.get("quote") or ""))
    return len(quote) >= 4 and any(quote in _squeezed(lines.get(claim["n"] + step, "")) for step in (0, -1, 1, -2, 2))


def said_before_tried(recording: dict) -> list[str]:
    """Questions whose right answer stood in the tutor's words between asking and the first try."""
    given: list[str] = []
    answers = {question["id"]: question for question in recording["questions"]}
    beat: list[str] = []
    asked: str | None = None
    for event in recording["events"]:
        data = event["data"]
        if event["type"] == "beat.start":
            beat, asked = [], None
        elif event["type"] == "say":
            beat.append(data["text"])
        elif event["type"] == "board" and data.get("type") != "slide":
            beat.append(board_words(data))
        elif event["type"] == "ask" and data.get("item_id") in answers:
            asked = data["item_id"]
        elif event["type"] == "student" and asked:
            question = answers.pop(asked, None)
            if question and any(right in _squeezed(" ".join(beat)) for right in _right_words(question)):
                given.append(question["stem"])
            asked = None
    return given


def _right_words(question: dict) -> list[str]:
    keys = question["answer"] if isinstance(question["answer"], list) else [question["answer"]]
    options = {str(option["key"]): option["text"] for option in question.get("options") or ()}
    words = [_squeezed(str(options.get(str(key), key))) for key in keys]
    return [word for word in words if len(word) >= 3]


def score(recording: dict, reading: dict | None = None) -> dict:
    """The four questions a parent would ask about a lesson, each answered from the recording."""
    events = recording["events"]
    thoughts = [event["data"] for event in events if event["type"] == "student"]
    asks = [event["data"] for event in events if event["type"] == "ask"]
    result = {
        "title": recording["title"], "model": recording["model"], "date": recording["recorded_at"],
        "beats": sum(event["type"] == "beat.start" for event in events),
        "questions_asked": len({ask["item_id"] for ask in asks if ask.get("item_id")}),
        "open_questions": sum(not ask.get("item_id") for ask in asks),
        "drawings": sum(event["type"] == "board" and event["data"].get("type") in {"sketch", "plot"} for event in events),
        "answer_said_before_try": said_before_tried(recording),
        "belief": [thought["belief"] for thought in thoughts],
        "belief_gone": bool(thoughts) and thoughts[-1]["belief"] == "gone",
    }
    if reading is not None:
        lines = {entry["n"]: _shown(entry) for entry in for_the_reader(recording)}
        teaching, facts = reading["teaching"], reading["facts"]
        found, checked = teaching.get("found") or {}, teaching.get("checked") or {}
        errors = facts.get("errors") or []
        given = teaching.get("gave_away") or []
        result |= {
            "misunderstanding_found": found.get("yes") is True and _quoted(found, lines),
            "checked_understanding": checked.get("yes") is True and _quoted(checked, lines),
            "gave_away": [claim for claim in given if _quoted(claim, lines)],
            "errors": [claim for claim in errors if _quoted(claim, lines)],
            "claims_without_a_quote": sum(not _quoted(claim, lines) for claim in (*errors, *given)),
            "reader": reading["model"],
        }
    return result


_WORDS = {
    "en": {
        "head": ("Lesson", "Misunderstanding found", "Answer given away before the first try", "Factual errors",
                 "Understanding checked", "Student at the end"),
        True: "yes", False: "no", None: "not read", "of": "{} of {}", "gone": "let go of it", "held": "still holds it",
    },
    "zh": {
        "head": ("课", "老师找到了误会", "老师提前说出了答案", "事实错误", "学生自己讲了一遍", "误会最后怎样"),
        True: "是", False: "没有", None: "没有核对", "of": "{1} 题里有 {0} 题", "gone": "放下了", "held": "还在",
    },
}


def table(rows: list[dict], language: str = "en") -> str:
    """The table for the README, in the order in which the lessons are named there."""
    words = _WORDS[language]
    lines = ["| " + " | ".join(words["head"]) + " |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        given = len(row["answer_said_before_try"]) + len(row.get("gave_away", []))
        lines.append("| " + " | ".join([
            row["title"], words[row.get("misunderstanding_found")],
            words[False] if not given else words["of"].format(given, row["questions_asked"]),
            str(len(row["errors"])) if "errors" in row else words[None], words[row.get("checked_understanding")],
            words["gone"] if row["belief_gone"] else words["held"],
        ]) + " |")
    return "\n".join(lines)


def rows_of(folder: Path, names: list[str]) -> list[dict]:
    return [
        score(recording, _load(folder / name, "reading.json"))
        for name in names if (recording := _load(folder / name, "replay.json"))
    ]


def _load(folder: Path, name: str) -> dict | None:
    path = folder / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _save(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> int:
    names = sorted(path.stem for path in STUDENTS.glob("*.json"))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["record", "read", "table"])
    parser.add_argument("lessons", nargs="*", metavar="lesson", help=f"one or more of: {', '.join(names)}")
    parser.add_argument("--base-url", help="OpenAI-compatible address, ending in /v1")
    parser.add_argument("--key", default="local", help="key of that address, if it wants one")
    parser.add_argument("--model")
    parser.add_argument("--tutor", help="id of another tutor than the one named in evals/students")
    parser.add_argument("--picture-files", action="store_true", help="also read the drawing on the page; the model gets the path of a file")
    parser.add_argument("--patience", type=float, default=900, help="longest wait for one answer, in seconds")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--language", choices=sorted(_WORDS), default="en", help="language of the table")
    options = parser.parse_args()
    lessons = options.lessons or names
    if unknown := set(lessons) - set(names):
        parser.error(f"unknown lesson: {', '.join(sorted(unknown))}")
    if options.action != "table" and not (options.base_url and options.model):
        parser.error("--base-url and --model are needed")
    keyring.set_keyring(Keyring())
    for name in lessons if options.action != "table" else ():
        folder = options.out / name
        folder.mkdir(parents=True, exist_ok=True)
        line = Line(options.base_url, options.key, options.model, options.patience)
        print(f"{options.action} {name}", flush=True)
        if options.action == "record":
            result = asyncio.run(record(
                name, line, folder, tutor=options.tutor, pictures=options.picture_files, patience=options.patience,
            ))
            _save(folder / "replay.json", result)
            print(f"  {sum(result['made']['calls'].values())} calls {result['made']['calls']}, {result['made']['minutes']} minutes, {folder / 'replay.json'}", flush=True)
        else:
            recording = _load(folder, "replay.json")
            if recording is None:
                raise SystemExit(f"No recording in {folder}")
            _save(folder / "reading.json", asyncio.run(read(recording, line)))
    rows = rows_of(options.out, lessons)
    if options.action != "record" and rows:
        print(table(rows, options.language))
        for row in rows:
            for claim in (*row.get("errors", ()), *row.get("gave_away", ())):
                print(f"\n{row['title']}, line {claim['n']}: {claim['quote']}\n  {claim.get('why', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
