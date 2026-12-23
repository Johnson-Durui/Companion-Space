"""A lesson on one page: what the tutor is told, and how the lesson fills up while it runs.

The tutor starts as soon as the learner has put a page down. At that moment the plan knows the
page and the learner's question, and nothing else. A background job then works out what to
explain, writes a few questions and has each of them solved a second time. Whatever is ready
joins the running lesson. What is missing is said, never made up.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, time, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image

from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.providers.errors import ProviderError
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.teaching.check_items import prepare_question, solve_again
from app.teaching.director import Decision
from app.teaching.realizer import BeatGuide
from app.teaching.slide_decks import _parse_tagged_json, build_slide_block_spec

PAGE_PLAN = "page"
POLL_SECONDS = 0.3
MINUTES = 10

_QUESTIONS_WANTED = 3
_SOLVERS = 2
_FIGURES_READ = 2
_VISION_SECONDS = 25
_WORTH_WAITING_FOR = timedelta(minutes=4)
_REPLIES_KEPT, _WORDS = 8, 300
_TURNS_KEPT, _TURN = 10, 260
_LETTERS = re.compile(r"[^\W_]+")
_KINDS = ("visual", "intuition", "example", "contrast", "analogy", "formal")
_FIRST_APPROACHES = (
    ("visual", "Show the situation of this page with a drawing, a table of two cases or a few steps, "
               "and point at the step the learner asked about."),
    ("intuition", "Start from something the learner can see or has done, and lead from there to the "
                  "statement on the page."),
    ("contrast", "Put the two cases side by side that are easily mixed up here, and name the one "
                 "condition in which they differ."),
    ("formal", "Write the statement of the page in two or three short steps, each with its reason."),
)


def is_page_plan(plan: Mapping[str, Any]) -> bool:
    return plan.get("kind") == PAGE_PLAN


def first_plan(
    *, title: str, kp_id: str, deck: Mapping[str, Any], request: Mapping[str, Any], figures: Sequence[dict] = (),
    look_at: int | None = None, elsewhere: Sequence[Mapping[str, str]] = (),
) -> dict[str, Any]:
    """The plan a lesson opens with: the page, the learner's question, and nothing invented.

    ``look_at`` is the passage the learner marked. The page comes up with that place lit.
    ``elsewhere`` is what the learner believed wrongly on other pages and has not settled yet.
    """
    slide = deck["slides"][0]
    source = slide["source_ref"]
    aim = request.get("question") or request.get("marked") or title
    return {
        "kind": PAGE_PLAN,
        "title": title,
        "est_minutes": MINUTES,
        "deck_id": str(deck["id"]),
        "deck_slides": {"1": {
            "slide_no": 1,
            "title": str(slide.get("title") or ""),
            "layout_kind": str(slide.get("layout_kind") or "bullets"),
            "slide_block_spec": build_slide_block_spec(
                dict(deck), slide, active_bullet=look_at, spotlight_bbox=request.get("region"),
            ),
            "speaker_notes": str(slide.get("speaker_notes") or "")[:1500],
            "ai_script": {},
            "kp_ids": [kp_id],
        }},
        "objectives": [{"kp_id": kp_id, "text": aim}],
        "segments": [{
            "id": "s1",
            "kp_id": kp_id,
            "kind": "concept",
            "goal": aim,
            "est_minutes": MINUTES,
            "keypoints": [aim],
            "slide_nos": [1],
            "approaches": [
                {"kind": kind, "keypoint": "all", "outline": outline} for kind, outline in _FIRST_APPROACHES
            ],
            "examples": [],
            "misconceptions": [],
            "checks": [],
            "backfills": [],
            "sources": [{
                "material_id": source["material_id"], "page_start": source["page_no"], "page_end": source["page_no"],
            }],
        }],
        "practice": [],
        "wrap": {"summary_points": [], "cards": []},
        "items": {},
        "pacing": {
            "ask_first": True, "take_up": True, "ask_ahead": True, "summary_last": True,
            "auto_minigame": False, "test_out": False, "reteach": True,
        },
        "request": dict(request),
        "figures": list(figures),
        "believed_elsewhere": [dict(entry) for entry in elsewhere],
        "unsure": [],
        "preparing": True,
        "preparing_since": utcnow().isoformat(),
        "briefed": False,
    }


def _lines(value: object, *, most: int, longest: int) -> list[str]:
    if not isinstance(value, list):
        return []
    texts = [entry.strip()[:longest] for entry in value if isinstance(entry, str) and entry.strip()]
    return list(dict.fromkeys(texts))[:most]


def read_brief(raw: str) -> dict[str, Any]:
    """Read the worked-out lesson. Without something to explain it is no lesson, so that is refused."""
    data = _parse_tagged_json(raw, "one_page_brief")
    keypoints = _lines(data.get("keypoints"), most=3, longest=400)
    point = data.get("point") if isinstance(data.get("point"), Mapping) else {}
    name, summary = (str(point.get(key) or "").strip() for key in ("name", "summary"))
    approaches: dict[str, dict[str, Any]] = {}
    for entry in data.get("approaches") or ():
        if not isinstance(entry, Mapping):
            continue
        kind, outline = str(entry.get("kind") or "").strip().lower(), str(entry.get("outline") or "").strip()
        if kind not in _KINDS or kind in approaches or not outline:
            continue
        target = entry.get("keypoint")
        whole = type(target) is not int or not 0 <= target < len(keypoints)
        approaches[kind] = {"kind": kind, "keypoint": "all" if whole else target, "outline": outline[:900]}
    if not keypoints or not name or len(approaches) < 2:
        raise ValueError("A lesson on one page needs something to explain and two ways to explain it.")
    return {
        "title": str(data.get("title") or name).strip()[:60],
        "name": name[:60],
        "summary": (summary or keypoints[0])[:400],
        "stuck_on": str(data.get("stuck_on") or "").strip()[:300],
        "keypoints": keypoints,
        "approaches": list(approaches.values()),
        "misconceptions": _lines(data.get("misconceptions"), most=3, longest=200),
        "checks": [entry for entry in data.get("checks") or () if isinstance(entry, Mapping)][:5],
        "unsure": _lines(data.get("unsure"), most=3, longest=200),
    }


async def work_out(
    gateway: LLMGateway,
    *,
    page: str,
    before: str,
    notes: str,
    request: Mapping[str, Any],
    figures: Sequence[Mapping[str, Any]],
    learner: Mapping[str, Any],
) -> dict[str, Any]:
    """Ask once for the whole lesson: what to explain, how, which mistakes to expect, what to check."""
    content = {
        "page": page[:9000],
        **({"end_of_previous_page": before[-900:]} if before else {}),
        **({"notes_of_the_author": notes[:1500]} if notes else {}),
        **({"figures": [dict(figure) for figure in figures]} if figures else {}),
    }
    asked = {key: request[key] for key in ("question", "marked") if request.get(key)}
    return await gateway.complete_tagged(
        "analysis",
        "analysis/one_page_brief",
        {
            "page_content": _data("page_content", content),
            "student_question": _data("student_question", asked),
            "learner_context": _data("learner_context", learner),
        },
        parse=read_brief,
        cache=True,
        max_tokens=6000,
    )


def keep_words(state: Mapping[str, Any], event: Mapping[str, Any]) -> dict[str, Any]:
    """Keep what the learner says in their own words until the lesson ends. Taps and choices are no words."""
    said = {"ask_reply": event.get("value"), "student_utterance": event.get("text")}.get(str(event.get("type")))
    if not isinstance(said, str) or not said.strip():
        return dict(state)
    entry = {"in_reply_to": str(event.get("purpose") or "nothing, they spoke up"), "text": said.strip()[:_WORDS]}
    return {**state, "said": [*(state.get("said") or []), entry][-_REPLIES_KEPT:]}


def learner_turn(event: Mapping[str, Any], item: Mapping[str, Any] | None) -> str:
    """What the learner said or chose, as the tutor saw it."""
    kind = event.get("type")
    if kind != "student_answer":
        return str({"ask_reply": event.get("value"), "student_utterance": event.get("text")}.get(kind) or "")
    if event.get("dont_know"):
        return "(does not know)"
    options = {str(option["key"]): str(option["text"]) for option in (item or {}).get("options") or ()}
    value = str(event.get("value") or "").strip()
    return options.get(value, value)


def keep_turn(state: Mapping[str, Any], who: str, text: object) -> dict[str, Any]:
    """Remember the last turns, so that the tutor neither repeats an explanation nor forgets an answer."""
    said = " ".join(str(text or "").split())
    if not said:
        return dict(state)
    return {**state, "talk": [*(state.get("talk") or []), {who: said[:_TURN]}][-_TURNS_KEPT:]}


def _plain_words(text: str) -> str:
    return "".join(_LETTERS.findall(text)).casefold()


def takes_up(answer: str, said: str) -> bool:
    """Whether an answer picks up the learner's own words: four letters in a row, or two words, as they said them."""
    heard, wanted = _plain_words(answer), _plain_words(said)
    run = 8 if wanted.isascii() else 4
    if len(wanted) < run + 2:
        return True
    return any(wanted[start:start + run] in heard for start in range(len(wanted) - run + 1))


def own_summary(state: Mapping[str, Any]) -> str | None:
    """The learner's own sentence at the end, the best thing a page can be remembered by."""
    return next((
        entry["text"] for entry in reversed(state.get("said") or []) if entry["in_reply_to"] == "summary"
    ), None)


async def wrong_belief(gateway: LLMGateway, plan: Mapping[str, Any], state: Mapping[str, Any]) -> str | None:
    """What the learner believed wrongly, shown by their own words. The end of a lesson never waits on it in vain."""
    said = list(state.get("said") or [])
    asked = (plan.get("request") or {}).get("question")
    if asked:
        said.insert(0, {"in_reply_to": "what they came with", "text": asked})
    if not said:
        return None
    segment = plan["segments"][0]
    words = "".join("".join(entry["text"].split()) for entry in said)

    def read(raw: str) -> str | None:
        data = _parse_tagged_json(raw, "page_belief")
        believed, quote = (str(data.get(key) or "").strip() for key in ("believed", "quote"))
        shown = "".join(quote.split())
        return believed[:120] if believed and len(shown) >= 2 and shown in words else None

    try:
        return await gateway.complete_tagged(
            "analysis", "analysis/page_belief",
            {
                "course_context": _data("course_context", {
                    "title": plan["title"], "idea": segment["goal"], "keypoints": segment["keypoints"],
                    "often_mixed_up": segment["misconceptions"],
                }),
                "learner_context": _data("learner_context", {"said": said}),
            },
            parse=read, cache=True, max_tokens=300,
        )
    except (ProviderError, ValueError):
        return None


def _data(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def with_brief(plan: dict[str, Any], brief: Mapping[str, Any]) -> dict[str, Any]:
    segment = plan["segments"][0]
    plan.update(title=brief["title"], briefed=True, unsure=brief["unsure"], stuck_on=brief["stuck_on"])
    plan["objectives"] = [{"kp_id": segment["kp_id"], "text": brief["summary"]}]
    plan["wrap"]["summary_points"] = list(brief["keypoints"])
    segment.update(
        goal=brief["summary"], keypoints=list(brief["keypoints"]), approaches=list(brief["approaches"]),
        misconceptions=list(brief["misconceptions"]),
    )
    return plan


async def add_questions(
    repository: SQLiteRepository, gateway: LLMGateway, space_id: str, lesson_plan_id: str,
    plan: Mapping[str, Any], checks: Sequence[Mapping[str, Any]],
) -> int:
    """Have the drafted questions solved again and put each agreed one into the lesson at once."""
    segment = plan["segments"][0]
    kp_id, taught = segment["kp_id"], range(len(segment["keypoints"]))
    bank_ids = {ref: item["bank_id"] for ref, item in plan["items"].items()}
    solvers = asyncio.Semaphore(_SOLVERS)

    async def consider(ref: str, raw: Mapping[str, Any]) -> None:
        async with solvers:
            if ref in bank_ids or len(bank_ids) >= _QUESTIONS_WANTED:
                return
            item = prepare_question(raw, kp_id)
            stored = await solve_again(gateway, item) if item else None
            if item is None or stored is None or len(bank_ids) >= _QUESTIONS_WANTED:
                return
            needs = [index for index in raw.get("keypoints") or () if type(index) is int and index in taught]
            twin = str(raw.get("variant_of") or "")
            told_by = raw.get("answered_by")
            entry = {
                **stored,
                "bank_id": str(uuid4()),
                "kp_id": kp_id,
                "keypoints": sorted(set(needs)) or [0],
                "forbidden": item["forbidden"],
                **({"variant_of": twin} if twin and twin != ref else {}),
                **({"answered_by": told_by} if type(told_by) is int and told_by in taught else {}),
            }
            bank_ids[ref] = entry["bank_id"]

            def join(current: dict[str, Any]) -> dict[str, Any]:
                current["items"][ref] = entry
                current["segments"][0]["checks"].append(ref)
                return current

            await asyncio.to_thread(
                repository.revise_lesson_plan, space_id, lesson_plan_id, join,
                generated_items=[{
                    "id": entry["bank_id"], "kp_id": kp_id, "purpose": "check", "type": item["type"],
                    "difficulty": item["difficulty"], "variant_of": bank_ids.get(twin), "item": stored,
                }],
            )

    drafts = [(str(raw.get("id") or f"q{number}").strip()[:12], raw) for number, raw in enumerate(checks, 1)]
    await asyncio.gather(*(consider(ref, raw) for ref, raw in dict(drafts).items()))
    return len(bank_ids)


async def read_picture(gateway: LLMGateway, picture: bytes) -> str:
    """Let the vision model read a page, or a part of one, out of a picture."""
    async with asyncio.timeout(_VISION_SECONDS * 3):
        return (await gateway.transcribe_page(
            picture, mime="image/jpeg", cache=True, entrypoint="one_page.transcribe_page",
        )).strip()


async def read_figures(gateway: LLMGateway, picture: Path, figures: Sequence[dict]) -> list[dict]:
    """Describe the drawings of a page. A drawing that cannot be read stays marked as not read."""
    async def describe(figure: dict) -> dict:
        try:
            async with asyncio.timeout(_VISION_SECONDS):
                cut = await asyncio.to_thread(cut_out, picture, figure["bbox"])
                seen = (await gateway.transcribe_page(
                    cut, mime="image/jpeg", cache=True, entrypoint="one_page.transcribe_page",
                )).strip()
        except (ProviderError, OSError, TimeoutError):
            return figure
        return {**figure, "seen": seen[:1200]} if seen else figure

    read = await asyncio.gather(*(describe(figure) for figure in figures[:_FIGURES_READ]))
    return [*read, *figures[_FIGURES_READ:]]


def cut_out(picture: Path, box: Sequence[float], *, margin: float = 0.03) -> bytes:
    """Cut a region out of a page picture, with a little of what is around it."""
    with Image.open(picture) as page:
        width, height = page.size
        left, top = max(0.0, box[0] - margin), max(0.0, box[1] - margin)
        right, bottom = min(1.0, box[2] + margin), min(1.0, box[3] + margin)
        part = page.convert("RGB").crop((
            round(left * width), round(top * height), max(round(right * width), 1), max(round(bottom * height), 1),
        ))
    out = BytesIO()
    part.save(out, format="JPEG", quality=90)
    return out.getvalue()


def _too_old(since: object) -> bool:
    """A lesson does not wait for work that a crash has cut off."""
    try:
        return utcnow() - datetime.fromisoformat(str(since)) > _WORTH_WAITING_FOR
    except ValueError:
        return True


def patience(plan: Mapping[str, Any], state: Mapping[str, Any], decision: Decision, *, playing: bool) -> float:
    """Seconds a beat may wait for the lesson to be worked out.

    While the tutor is still speaking nobody notices a wait, so it can be longer.
    """
    if not is_page_plan(plan) or not plan.get("preparing") or _too_old(plan.get("preparing_since")):
        return 0.0
    closing = decision.move in {"STUDENT_SUMMARY", "TRANSITION", "WRAP"}
    explaining = decision.move in {"EXPLAIN", "REEXPLAIN"}
    if closing and not state.get("items_done"):
        return 25.0 if playing else 6.0
    if explaining and not plan.get("briefed"):
        return 12.0 if playing else 8.0
    if explaining and playing and int(state.get("explains_since_check") or 0) + bool(state.get("pending_beat")) > 0:
        # The next explanation would follow without a question about the last one.
        return 12.0
    return 0.0


_OPEN = (
    "The learner has just put one page in front of you because something on it does not make sense to them. "
    "Use at most three short spoken sentences. First greet them in one clause, in character. Then name the exact "
    "place where they are stuck: take it from student_request, or without one choose the step of this page that "
    "most people trip over. Then ask one small question about that place which they can answer by picturing it or by "
    "guessing. Ask what they expect to happen or which of two things it is, never whether they understand and never "
    "for a definition. Explain nothing yet and give no hint of the answer. Do not list goals."
)
_OPEN_CHOREOGRAPHY = (
    "Choreography: start with <cue gesture=\"wave\" look=\"student\" emotion=\"warm\"/>. Emit "
    "<point target=\"slide_main.K\"/> on the bullet of active_slide where the learner is stuck right before you name "
    "that place, and <cue gesture=\"check_in\" look=\"student\" emotion=\"curious\"/> right before the question. "
    "Write nothing on the board in this beat."
)
_TAKE_UP = (
    "The learner has just answered your small question (move_data.prediction_prompt) with move_data.prediction. Answer "
    "exactly that, in at most two short spoken sentences. Begin with the words of theirs that matter most, repeated "
    "letter by letter inside quotation marks. Then name the one point in which what really happens parts from these "
    "words, or say that they hold. If their words show a wrong idea of how the thing works, that idea is the point to "
    "name, even when the guess itself was right. Attribute nothing to them that they did not say, and praise nothing "
    "they did not say. If they only said that they do not know, say in one clause that this is the place to start. "
    "Leave the reason for the explanation that follows at once."
)
_TAKE_UP_AGAIN = "Your last attempt did not pick up a single phrase of theirs. Quote them this time."
_TAKE_UP_CHOREOGRAPHY = (
    "Choreography: start with <cue gesture=\"nod\" look=\"student\" emotion=\"warm\"/>, then speak at once. "
    "Write nothing on the board in this beat."
)
_EXPLAIN = (
    "Explain keypoint number move_data.keypoint (counted from 0) of segment.keypoints, and only that one, with the "
    "selected approach. Make the reason visible on the board with a drawing, a table of two cases or a few steps, and "
    "talk about what can be seen there. Where the learner's own words in talk_so_far are at odds with what you show, "
    "point at the place in the drawing where the two part. Come back to the place on the page that the learner asked "
    "about. When talk_so_far or the board already holds an explanation, this one is shorter: point at what stands "
    "there and add only what is new, in at most four short sentences."
)
_ASK_ON = (
    "Hand over to next_question in at most two short spoken sentences. If move_data.student_reason is supplied, first "
    "say in one short sentence that it holds, with the words the learner used, and add nothing to it. Then say in half "
    "a sentence that the same thing is now tried on something else. The learner has to find the way without you: name "
    "no rule, no reason, no condition to look at and no hint, and do not recall what was explained before. Write "
    "nothing on the board."
)
_WHY = (
    "The learner chose the right answer. Confirm it in one short clause and ask in one sentence why it has to be so. "
    "Your question names no rule and nothing the reason would have to mention. Write nothing on the board."
)
_RIGHT = (
    "In at most three short spoken sentences: say what in the learner's own answer or reason carries it, in their words. "
    "If move_data.still_unsaid is supplied, give the reason behind it now, tied to the question just answered; the "
    "learner got there without it. Write that reason on the board as one or two short lines and say it once. Repeat "
    "nothing that talk_so_far or the board already holds."
)
_SUMMARY = (
    "Ask the learner to say in their own words the answer to what they came with (student_request, otherwise the "
    "goal of the segment). Make it one concrete request, such as explaining it in one or two sentences to a classmate "
    "who holds one of the segment's misconceptions; quote that misconception as the classmate would say it. Then stop. "
    "Do not give the explanation and do not say which word is wrong."
)
_ONE_MORE = (
    "Take up what the learner just said in one or two short sentences: name what is right in it and the one thing that "
    "is missing or mixed up, checked against move_data.summary_keypoints. If move_data.passed is set, give the idea of "
    "the page in one plain sentence instead. Then say that one question about it comes now."
)
_WRAP = (
    "Close the lesson on this page in at most four short sentences. If move_data.student_summary is supplied, answer "
    "it first: name what is right in it, and correct or add the one thing that matters most, checked against "
    "move_data.summary_keypoints. If move_data.passed is set, give the idea of the page yourself in two plain "
    "sentences. Then use lesson_record: when questions_asked is 0, say openly that no question for this page passed "
    "the second check today, so none was asked; when question_tomorrow is true, say that one question about this page "
    "is waiting tomorrow. Say goodbye in character. Promise no mastery and announce no next lesson."
)
_NO_TIP = " Give no advice for the next time in this beat."
_WRAP_CHOREOGRAPHY = (
    "Choreography: write the idea of the page on <board> as one short line the learner can keep, then close with "
    "<cue gesture=\"farewell\" look=\"student\" emotion=\"warm\"/>."
)
_ANSWER = (
    "Answer the learner's question first and directly. Where the page holds the answer, use it and point at the place. "
    "Where it does not, say in one clause that this goes beyond the page, give the well-established school "
    "explanation briefly, and say which part of it you are not sure about. Never invent numbers, sources or names."
)
_DRAWING_NOT_READ = (
    " The drawing on this page has not been read (page_figures has no \"seen\"): do not describe it, and when it "
    "matters say in half a sentence that you only have the words of the page."
)
_DOUBTS = " If page_doubts touches what you are explaining, say so in one plain sentence."
_ELSEWHERE = (
    " believed_on_other_pages lists what this learner mixed up on earlier pages. Only when the very same idea is at work "
    "here, say in half a sentence that it is the one from that page. Otherwise do not mention the list."
)


def guide_for(plan: Mapping[str, Any], decision: Decision) -> BeatGuide | None:
    """The app's own instruction for the beats in which a lesson on one page differs from a course lesson."""
    if not is_page_plan(plan):
        return None
    unread = _DRAWING_NOT_READ if any(not figure.get("seen") for figure in plan.get("figures") or ()) else ""
    if decision.move == "OPEN":
        return BeatGuide(_OPEN + unread, _OPEN_CHOREOGRAPHY)
    if decision.move == "TAKE_UP":
        said = str(decision.args.get("prediction") or "")
        return BeatGuide(
            _TAKE_UP + _NO_TIP, _TAKE_UP_CHOREOGRAPHY,
            accepts=lambda spoken: takes_up(spoken, said), if_refused=_TAKE_UP_AGAIN,
        )
    if decision.move == "TRANSITION":
        return BeatGuide(_ONE_MORE + _NO_TIP)
    if decision.move == "EXPLAIN" and "next_step_prompt" not in decision.args:
        return BeatGuide(
            _EXPLAIN + unread + (_DOUBTS if plan.get("unsure") else "")
            + (_ELSEWHERE if plan.get("believed_elsewhere") else "") + _NO_TIP,
        )
    if decision.move == "CHECK":
        return BeatGuide(_ASK_ON)
    if decision.move == "PROBE":
        return BeatGuide(_WHY)
    if decision.move == "FEEDBACK_CORRECT":
        return BeatGuide(_RIGHT + _NO_TIP)
    if decision.move == "STUDENT_SUMMARY":
        return BeatGuide(_SUMMARY)
    if decision.move == "WRAP":
        return BeatGuide(_WRAP, _WRAP_CHOREOGRAPHY)
    if decision.move == "ANSWER_QUESTION":
        return BeatGuide(_ANSWER + unread + _NO_TIP)
    return None


# A course lesson greets with these. Here they would stand between the learner and the page.
_LEFT_OUT = frozenset({"pending_homework", "parent_praise", "greeting_policy", "next_lesson_preview", "objectives"})


def tell(
    context: Mapping[str, Any], plan: Mapping[str, Any], state: Mapping[str, Any], *, held_before: Sequence[str] = (),
) -> dict[str, Any]:
    """The lesson data for one beat. The page is in it once, not three times."""
    told = {key: value for key, value in context.items() if key not in _LEFT_OUT}
    slide = told.get("active_slide")
    if isinstance(slide, Mapping):
        spec = slide.get("slide_block_spec") or {}
        told["active_slide"] = {
            "slide_no": slide.get("slide_no", 1),
            "title": slide.get("title", ""),
            "bullets": [
                {"bullet": number, "starts_with": str(bullet.get("text") or "")[:60]}
                for number, bullet in enumerate(spec.get("bullets") or (), 1)
            ],
            **({"speaker_notes": slide["speaker_notes"]} if slide.get("speaker_notes") else {}),
        }
    told["recent_board"] = [
        {"id": block.get("id"), "type": "slide", "content": "the learner's page, see active_slide"}
        if isinstance(block, Mapping) and block.get("type") == "slide" else block
        for block in told.get("recent_board") or ()
    ]
    request = plan.get("request") or {}
    asked = {key: request[key] for key in ("question", "marked") if request.get(key)}
    if asked:
        told["student_request"] = asked
    if plan.get("stuck_on"):
        told["probably_missing"] = plan["stuck_on"]
    if plan.get("figures"):
        told["page_figures"] = [
            {key: figure[key] for key in ("bullet", "labels", "seen") if figure.get(key)}
            for figure in plan["figures"]
        ]
    if plan.get("unsure"):
        told["page_doubts"] = list(plan["unsure"])
    if state.get("talk"):
        told["talk_so_far"] = list(state["talk"])
    if held_before:
        told["held_wrongly_before"] = list(held_before)
    if plan.get("believed_elsewhere"):
        told["believed_on_other_pages"] = list(plan["believed_elsewhere"])
    told["lesson_record"] = {
        "questions_asked": len(state.get("items_done") or {}),
        "question_tomorrow": bool(plan.get("items")),
    }
    return told


def next_morning(now: datetime | None = None) -> datetime:
    """Four o'clock on the learner's next day. After midnight the evening is not over yet."""
    local = (now or datetime.now(timezone.utc)).astimezone()
    day = local.date() + timedelta(days=0 if local.hour < 4 else 1)
    return datetime.combine(day, time(4), tzinfo=local.tzinfo).astimezone(timezone.utc)


def cards_for_tomorrow(
    cards: Sequence[Mapping[str, Any]], plan: Mapping[str, Any], state: Mapping[str, Any],
    *, now: datetime | None = None,
) -> list[dict[str, Any]]:
    """What the learner got wrong comes back tomorrow. When all went well, one question still does."""
    due = next_morning(now).isoformat()
    kept = [{**card, "due_at": due} for card in cards]
    if any(card.get("kind") == "item" for card in kept) or not plan.get("items"):
        return kept
    asked = state.get("items_done") or {}
    items = plan["items"]
    ref = next((ref for ref in items if ref not in asked), next(iter(items)))
    item = items[ref]
    source = plan["segments"][0]["sources"][0]
    return [*kept, {
        "kind": "item",
        "kp_id": item["kp_id"],
        "item_ref": item["bank_id"],
        "due_at": due,
        "front": item["stem"],
        "back": item.get("solution") or str(item["answer"]),
        "source_ref": {"is_variant": False, "sources": [{
            "material_id": source["material_id"], "title": plan["title"], "filename": "",
            "page_no": source["page_start"], "excerpt": "",
        }]},
    }]
