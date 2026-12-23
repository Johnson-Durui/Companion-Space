"""An OpenAI-compatible server on this computer that plays every part of a page lesson, word for word the same each time.

It stands where a real model would stand, so the app, its provider code and the recorder run unchanged:

    python services/api/tests/fakes/page_model_server.py 8902 --first 1.5 --speed 60
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import Counter
from copy import deepcopy

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

from fakes.page_lesson import BRIEF

SKETCH = {
    "alt": "笔尖的光在水面拐弯，眼睛顺着直线倒推",
    "steps": [
        {"note": "水面、铅笔和眼睛", "draw": [
            {"rect": [2, 28, 96, 30], "fill": "blue", "color": "none"},
            {"line": [[2, 28], [98, 28]], "color": "blue", "label": "水面"},
            {"line": [[36, 6], [70, 52]], "label": "铅笔"}, {"dot": [70, 52], "label": "笔尖 A"},
            {"text": [10, 6], "label": "眼睛"},
        ]},
        {"note": "光从笔尖出来，到水面拐弯", "draw": [
            {"arrow": [[70, 52], [47, 28]], "color": "red"}, {"arrow": [[47, 28], [14, 9]], "color": "red", "label": "光"},
        ]},
        {"note": "眼睛顺着直线倒推", "draw": [
            {"line": [[47, 28], [74, 43]], "color": "red", "dashed": True}, {"dot": [70, 41], "color": "red", "label": "看到的 A′"},
        ]},
    ],
}
BEATS = {
    "OPEN": "<cue gesture=\"greet\" look=\"student\"/><say>你问的是这一句：铅笔明明是直的，看着却断了。</say><say>先猜一猜，抽出来又变直，变的是铅笔，还是别的什么？</say>",
    "TAKE_UP": "<say>“视线被水折弯了”，就看这半句：弯的不是你的视线，没有东西从眼睛里出去。</say>",
    "EXPLAIN": (
        "<board type=\"sketch\" title=\"拐弯的是光\">" + json.dumps(SKETCH, ensure_ascii=False) + "</board>"
        "<point target=\"b1.1\"/><say>铅笔还是直的，看这张图。</say><point target=\"b1.2\"/><say>笔尖的光往上走，到水面拐了个弯。</say>"
        "<point target=\"b1.3\"/><say>眼睛不知道它拐过弯，顺着直线倒推回去，就觉得笔尖在上面一点。</say>"
    ),
    "ANSWER_QUESTION": "<say>线是笔尖那边过来的，眼睛只管接，不往外发。</say><say>把灯关掉就看不见铅笔，说明要靠光照着它。</say>",
    "CHECK": "<say>换一个情形，你来判断。</say>",
    "PROBE": "<say>选对了。你是怎么想的？</say>",
    "FEEDBACK_CORRECT": "<say>对，理由也说到点子上了。</say>",
    "STUDENT_SUMMARY": "<say>用你自己的话说一遍，铅笔为什么看着断了？</say>",
    "WRAP": "<say>今天弄清了一件事：拐弯的是光，眼睛按直线去找它。</say><say>明天我再问你一道同样道理的题。</say>",
}
STUDENT = {
    "believes": {"thinks": "目光斜着进水就折弯了。", "belief": "holds", "says": "是我看过去的视线被水折弯了吧？", "choice": [], "dont_know": False},
    "asks": {"thinks": "线不是从眼睛出去的吗？", "belief": "wavers", "says": "那条线不是从眼睛射出去的吗？", "choice": [], "dont_know": False},
    "listens": {"thinks": "嗯。", "belief": "gone", "says": "", "choice": [], "dont_know": False},
    "explains": {"thinks": "光从笔尖来，眼睛按直线倒推。", "belief": "gone", "says": "笔尖的光出水时拐了弯，我按直线看回去，就觉得它在上面。", "choice": [], "dont_know": False},
}


def _between(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0] if start in text else ""


def _blocks(text: str) -> dict[str, object]:
    found = {}
    for name, body in re.findall(r'<data name="(\w+)">(.*?)</data>', text, re.DOTALL):
        try:
            found[name] = json.loads(body)
        except ValueError:
            found[name] = body
    return found


class Player:
    def __init__(self) -> None:
        self.brief = deepcopy(BRIEF)
        self.calls: Counter[str] = Counter()
        self.told: list[tuple[str, str, str]] = []

    def reply(self, system: str, user: str) -> str:
        part = self._part(system + user)
        self.calls[part] += 1
        self.told.append((part, system, user))
        return getattr(self, f"_{part}")(system, user)

    @staticmethod
    def _part(told: str) -> str:
        for mark, part in (
            ("你在扮演一名学生", "student"), ("学科审读人", "facts"), ("听课的教研员", "teaching"),
            ("<one_page_brief>", "brief"), ("<solve>", "solve"), ("<mapping>", "mapping"),
            ("<intent>", "understand"), ("<recap>", "recap"), ("<page_belief>", "belief"),
        ):
            if mark in told:
                return part
        return "live"

    def _student(self, _: str, user: str) -> str:
        told = json.loads(user)
        now = told["now"]
        if now["kind"] == "question":
            right = next(check for check in self.brief["checks"] if check["stem"] == now["stem"])
            return json.dumps({**STUDENT["listens"], "choice": [right["answer"]]}, ensure_ascii=False)
        before = len(told["thought_before"])
        if now["kind"] == "listen":
            return json.dumps(STUDENT["asks" if before == 1 else "listens"], ensure_ascii=False)
        return json.dumps(STUDENT["believes" if not before else "explains"], ensure_ascii=False)

    def _facts(self, _: str, user: str) -> str:
        said = next(line for line in json.loads(user)["lesson"] if line["who"] == "tutor")
        return json.dumps({"errors": [
            {"n": said["n"], "quote": "这句话课上没有人说过", "why": "编出来的引文", "harm": "slip"},
        ], "doubts": [], "checked": 20}, ensure_ascii=False)

    def _teaching(self, _: str, user: str) -> str:
        lesson = json.loads(user)["lesson"]
        found = next(line for line in lesson if "不往外发" in line.get("says", ""))
        checked = next(line for line in lesson if "用你自己的话" in line.get("says", ""))
        return json.dumps({
            "found": {"yes": True, "n": found["n"], "quote": "眼睛只管接，不往外发", "why": "说到了误解本身"},
            "gave_away": [], "checked": {"yes": True, "n": checked["n"], "quote": "用你自己的话说一遍", "why": "让学生复述"},
            "weakest": "开头可以更短",
        }, ensure_ascii=False)

    def _brief(self, *_: str) -> str:
        return f"<one_page_brief>{json.dumps(self.brief, ensure_ascii=False)}</one_page_brief>"

    def _solve(self, system: str, user: str) -> str:
        check = next(check for check in self.brief["checks"] if check["stem"] in system + user)
        answer = next(option["text"] for option in check["options"] if option["key"] == check["answer"])
        return f"<solve><answer>{answer}</answer><confidence>high</confidence><valid>true</valid></solve>"

    def _mapping(self, system: str, user: str) -> str:
        text = system + user
        check = next((check for check in self.brief["checks"] if check["solution"] in text), None)
        return f"<mapping><choice>{check['answer'] if check and '另一个选项' not in text else 'INVALID'}</choice></mapping>"

    def _understand(self, system: str, user: str) -> str:
        blocks = _blocks(system + user)
        said, ask = blocks["student"], blocks["context"]["active_ask"] or {}
        if ask.get("purpose") == "probe":
            return f"<intent>answer</intent><reason>sound</reason><evidence>{said}</evidence>"
        return f"<intent>question</intent><evidence>{said}</evidence>"

    def _recap(self, *_: str) -> str:
        return "<recap>弄清了铅笔为什么看着断了：拐弯的是光。</recap>"

    def _belief(self, *_: str) -> str:
        return '<page_belief>{"believed": "以为目光从眼睛射出去，进水被折弯", "quote": "视线被水折弯"}</page_belief>'

    def _live(self, _: str, user: str) -> str:
        order = user.split("导演指令：", 1)[-1]
        for move, start in (
            ("OPEN", "The learner has just put one page"), ("TAKE_UP", "The learner has just answered your small question"),
            ("CHECK", "Hand over to next_question"), ("PROBE", "The learner chose the right answer"),
            ("FEEDBACK_CORRECT", "In at most three short spoken sentences: say what"),
            ("STUDENT_SUMMARY", "Ask the learner to say in their own words"), ("WRAP", "Close the lesson on this page"),
            ("ANSWER_QUESTION", "Answer the learner"),
        ):
            if order.lstrip().startswith(start):
                return BEATS[move]
        return BEATS["EXPLAIN"]


def create_model_server(player: Player | None = None, *, first: float = 0, speed: float = 0) -> FastAPI:
    """`first` is the wait before the first word in seconds, `speed` the characters per second after it."""
    app = FastAPI()
    app.state.player = player = player or Player()

    @app.get("/v1/models")
    def models() -> dict:
        return {"object": "list", "data": [{"id": "page-player", "object": "model"}]}

    @app.post("/v1/chat/completions")
    async def complete(request: Request) -> StreamingResponse:
        body = await request.json()
        parts = {role: "\n".join(
            message["content"] if isinstance(message["content"], str)
            else "\n".join(part.get("text") or "" for part in message["content"])
            for message in body["messages"] if message["role"] == role
        ) for role in ("system", "user")}
        text = player.reply(parts["system"], parts["user"])

        async def words():
            await asyncio.sleep(first)
            for start in range(0, len(text), 8):
                piece = text[start:start + 8]
                if speed:
                    await asyncio.sleep(len(piece) / speed)
                yield "data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": piece}}]}, ensure_ascii=False) + "\n\n"
            yield 'data: {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n'

        return StreamingResponse(words(), media_type="text/event-stream")

    return app


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("port", type=int)
    parser.add_argument("--first", type=float, default=0)
    parser.add_argument("--speed", type=float, default=0)
    options = parser.parse_args()
    uvicorn.run(create_model_server(first=options.first, speed=options.speed), host="127.0.0.1", port=options.port)
