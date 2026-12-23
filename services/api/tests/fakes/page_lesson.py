"""A stand-in model for lessons on one page. It answers every call such a lesson makes, without a network."""

from __future__ import annotations

import asyncio
import json
import re
from copy import deepcopy

from app.llm.gateway import LLMGateway
from app.llm.presets import RoleAssignment

BRIEF = {
    "title": "水里的铅笔",
    "point": {"name": "折射与看到的位置", "summary": "眼睛把拐过弯的光当成直线射来的，所以水下的东西看着偏浅。"},
    "stuck_on": "铅笔没有弯，弯的是从笔尖到眼睛的光。",
    "keypoints": [
        "笔尖的光出水时拐了弯，眼睛却顺着直线倒推，所以笔尖看着比实际的浅。",
        "光从水斜射入空气时远离法线，因为空气的折射率比水小。",
    ],
    "approaches": [
        {"kind": "visual", "keypoint": "all", "outline": "画水面、笔尖和眼睛，再画拐弯的光和倒推的虚线。"},
        {"kind": "contrast", "keypoint": "all", "outline": "把直线射来和拐弯射来放在一起比。"},
        {"kind": "intuition", "keypoint": "all", "outline": "从眼睛不知道光拐过弯说起。"},
    ],
    "misconceptions": ["水把铅笔压弯了", "眼睛发出的光照到了铅笔上"],
    "checks": [
        {
            "id": "q1", "keypoints": [0], "type": "choice", "difficulty": 1,
            "stem": "池底有一枚硬币，从岸上斜着看，它看起来在什么位置？",
            "options": [
                {"key": "A", "text": "比实际的位置浅"}, {"key": "B", "text": "就在实际的位置"},
                {"key": "C", "text": "比实际的位置深"},
            ],
            "answer": "A", "solution": "光出水时拐弯，眼睛按直线倒推，看到的硬币比实际的位置浅。",
            "distractors": {"B": "以为眼睛能看出光拐过弯", "C": "把偏折的方向弄反了"},
            "fallback_hints": {"1": "想一想光是从哪里来到眼睛的。", "2": "顺着进入眼睛的那段光往回画直线。"},
        },
        {
            "id": "q2", "keypoints": [1], "type": "choice", "difficulty": 1,
            "stem": "光从玻璃斜射入空气，玻璃的折射率比空气大，折射光线会怎样？",
            "options": [
                {"key": "A", "text": "靠近法线"}, {"key": "B", "text": "远离法线"}, {"key": "C", "text": "方向不变"},
            ],
            "answer": "B", "solution": "从折射率大的进入折射率小的介质，折射角更大，光线远离法线。",
            "distractors": {"A": "把两种介质的顺序弄反了", "C": "以为斜射也不偏折"},
            "fallback_hints": {"1": "比较两种介质的折射率。", "2": "折射率小的一侧，角更大。"},
        },
        {
            "id": "q3", "keypoints": [0], "variant_of": "q1", "type": "choice", "difficulty": 2,
            "stem": "渔夫从船上斜着看见一条鱼，鱼叉应当对准哪里？",
            "options": [
                {"key": "A", "text": "看到的鱼的下方"}, {"key": "B", "text": "看到的鱼"},
                {"key": "C", "text": "看到的鱼的上方"},
            ],
            "answer": "A", "solution": "鱼看起来比实际的浅，真正的鱼更深，应当对准看到的鱼的下方。",
            "distractors": {"B": "以为看到的就是真实的位置", "C": "把浅和深弄反了"},
            "fallback_hints": {"1": "真正的鱼在哪儿？", "2": "看到的位置比真实的浅。"},
        },
        {
            "id": "q4", "keypoints": [1], "type": "choice", "difficulty": 2,
            "stem": "这一题的解答和答案对不上，应当被挡在课堂外面，对吗？",
            "options": [{"key": "A", "text": "对"}, {"key": "B", "text": "不对"}, {"key": "C", "text": "不好说"}],
            "answer": "A", "solution": "解答说的是另一个选项。",
            "fallback_hints": {"1": "看解答。", "2": "看答案。"},
        },
    ],
    "unsure": [],
}


def _text(block: str) -> str:
    return re.fullmatch(r"<data name=\"\w+\">(.*)</data>", block, re.DOTALL)[1]


def _inside(block: str) -> object:
    return json.loads(_text(block))


class PageModel(LLMGateway):
    def __init__(self, registry) -> None:
        super().__init__(registry)
        self.brief: dict | Exception | str = deepcopy(BRIEF)
        self.photo: str | Exception = ""
        self.reason = "sound"
        self.belief: dict | Exception = {"believed": "", "quote": ""}
        self.recap: str | Exception = "弄清了铅笔为什么看着断了。"
        self.told: list[str] = []
        self.spoken: dict[str, list[str]] = {}
        self.tried_again = 0
        self.asked_for: list[str] = []
        self.briefed_with: list[dict] = []
        self.pictures: list[bytes] = []
        self.may_plan = asyncio.Event()
        self.may_plan.set()

    async def stream_text(self, role, system, messages, **options):
        self.asked_for.append("live")
        self.told.append(messages[0].content)
        self.tried_again += "did not pick up a single phrase" in messages[0].content
        planned = self.spoken.get("TAKE_UP") if "The learner has just answered your small question" in messages[0].content else None
        if planned:
            yield f"<say>{planned.pop(0)}</say>"
            return
        yield "<board type=text>笔尖在下面</board><say>你看水面这里。</say><say>光在这里拐了弯。</say>"

    async def transcribe_page(self, image_bytes, **options):
        self.asked_for.append("vision")
        self.pictures.append(image_bytes)
        if isinstance(self.photo, Exception):
            raise self.photo
        return self.photo

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **options):
        self.asked_for.append(prompt_name)
        if prompt_name == "analysis/one_page_brief":
            self.briefed_with.append({key: _inside(value) for key, value in variables.items()})
            await self.may_plan.wait()
            if isinstance(self.brief, Exception):
                raise self.brief
            body = self.brief if isinstance(self.brief, str) else json.dumps(self.brief, ensure_ascii=False)
            return parse(f"<one_page_brief>{body}</one_page_brief>")
        if prompt_name == "analysis/item_solve":
            stem = _inside(variables["item_stem"])["stem"]
            check = next(check for check in self.brief["checks"] if check["stem"] == stem)
            answer = next(option["text"] for option in check["options"] if option["key"] == check["answer"])
            return parse(f"<solve><answer>{answer}</answer><confidence>high</confidence><valid>true</valid></solve>")
        if prompt_name == "analysis/item_choice_map":
            options, said = _inside(variables["item_options"]), _text(variables["candidate_answer"])
            solved = next((check for check in self.brief["checks"] if check["solution"] in said), None)
            fits = solved is not None and "另一个选项" not in said and {
                option["key"]: option["text"] for option in solved["options"]
            } == options
            return parse(f"<mapping><choice>{solved['answer'] if fits else 'INVALID'}</choice></mapping>")
        if prompt_name == "live/understand":
            if (_inside(variables["item_context"])["active_ask"] or {}).get("purpose") == "probe":
                said = _text(variables["candidate_answer"])
                return parse(f"<intent>answer</intent><reason>{self.reason}</reason><evidence>{said}</evidence>")
            return parse(f"<intent>question</intent><evidence>{_text(variables['candidate_answer'])}</evidence>")
        if prompt_name == "analysis/lesson_recap":
            if isinstance(self.recap, Exception):
                raise self.recap
            return parse(f"<recap>{self.recap}</recap>")
        if prompt_name == "analysis/page_belief":
            if isinstance(self.belief, Exception):
                raise self.belief
            return parse(f"<page_belief>{json.dumps(self.belief, ensure_ascii=False)}</page_belief>")
        raise AssertionError(f"Unexpected model call: {prompt_name}")


def connect(container, *roles: str) -> None:
    """Give the app a connection for these roles. Nothing is ever sent to it."""
    connection = container.providers.save_connection(
        provider="openai-compatible", label="test", base_url="http://127.0.0.1:9/v1",
    )
    container.providers.set_roles({role: RoleAssignment(connection_id=connection["id"], model="test") for role in roles})
