from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import unescape

_NAME = r"say|board_param|slide_step|board|mark|point|cue|pause|ask"
_TAG_START = re.compile(rf"</?(?:{_NAME})(?=[\s/>])")
_TAG = re.compile(
    rf"""<(?P<end>/)?(?P<name>{_NAME})(?=[\s/>])(?P<attrs>(?:[^<>"'“‘]|"[^"]*"|'[^']*'|“[^”]*”|‘[^’]*’)*)>"""
)
_ATTR = re.compile(r"""([a-z_]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|“([^”]*)”|‘([^’]*)’|([^\s>]+))""")
# A closing quotation mark belongs to the sentence before it.
_SENTENCES = re.compile(
    r"(?<=[。！？；…])(?![。！？；…”’」』）])|(?<=[。！？；…][”’」』）])(?![”’」』）])|(?<=[.!?])\s+"
)
_CLAUSES = re.compile(r"(?<=[，、,])")
_IN_ONE_BREATH = 28

CANONICAL_EMOTIONS: frozenset[str] = frozenset({
    "neutral", "warm", "cheerful", "curious", "focused", "playful", "concerned",
})
CANONICAL_CUE_LOOKS: frozenset[str] = frozenset({
    "student", "board", "thinking",
})
CANONICAL_CUE_GESTURES: frozenset[str] = frozenset({
    "wave",
    "farewell",
    "explain",
    "point_list",
    "point_board",
    "glance_board",
    "write",
    "nod",
    "check_in",
    "think",
    "hint",
    "praise",
    "cheer",
    "comfort",
    "encourage",
    "shrug",
})

_EMOTION_ALIASES: dict[str, str] = {
    "calm": "warm",
    "caring": "warm",
    "gentle": "warm",
    "comfort": "warm",
    "comforting": "warm",
    "empathy": "warm",
    "reassuring": "warm",
    "happy": "cheerful",
    "praise": "cheerful",
    "proud": "cheerful",
    "excited": "cheerful",
    "surprise": "cheerful",
    "celebrate": "cheerful",
    "thinking": "curious",
    "questioning": "curious",
    "wondering": "curious",
    "attentive": "curious",
    "serious": "focused",
    "rigorous": "focused",
    "analytical": "focused",
    "hint": "playful",
    "witty": "playful",
    "lively": "playful",
    "teasing": "playful",
    "worried": "concerned",
    "sorry": "concerned",
}

_LOOK_ALIASES: dict[str, str] = {
    "camera": "student",
    "learner": "student",
    "user": "student",
    "front": "student",
    "eye_contact": "student",
    "whiteboard": "board",
    "screen": "board",
    "notes": "board",
    "right": "board",
    "left": "board",
    "up": "thinking",
    "away": "thinking",
    "ponder": "thinking",
    "sky": "thinking",
}

_GESTURE_ALIASES: dict[str, str] = {
    "greet": "wave",
    "greet_wave": "wave",
    "hello": "wave",
    "farewell_wave": "farewell",
    "bye": "farewell",
    "open_hand": "explain",
    "hand": "explain",
    "speak_hand": "explain",
    "speak_calm": "explain",
    "speak_explain_a": "explain",
    "speak_explain_b": "explain",
    "gesture": "explain",
    "list": "point_list",
    "count": "point_list",
    "enumerate": "point_list",
    "speak_point_list": "point_list",
    "board_point": "point_board",
    "point": "point_board",
    "speak_board": "point_board",
    "board_glance": "glance_board",
    "speak_glance_board": "glance_board",
    "board_write": "write",
    "draw": "write",
    "ack": "nod",
    "ack_nod": "nod",
    "nod_yes": "nod",
    "empathy_nod": "nod",
    "listen_nod": "nod",
    "invite": "check_in",
    "tilt": "check_in",
    "listen_tilt": "check_in",
    "ask_check": "check_in",
    "think_chin": "think",
    "think_gaze": "think",
    "think_up": "think",
    "ponder": "think",
    "hint_finger": "hint",
    "nudge_hint": "hint",
    "thumbs_up": "praise",
    "praise_thumbs_up": "praise",
    "react_praise": "praise",
    "clap": "cheer",
    "praise_clap": "cheer",
    "react_clap": "cheer",
    "celebrate": "cheer",
    "react_celebrate": "cheer",
    "surprise": "cheer",
    "react_surprise": "cheer",
    "react_comfort": "comfort",
    "reassure": "comfort",
    "soothe": "comfort",
    "gentle_encourage": "encourage",
    "react_encourage": "encourage",
    "cheer_on": "encourage",
    "relax": "shrug",
}

_GESTURE_DEFAULTS: dict[str, dict[str, str]] = {
    "wave": {
        "look": "student", "emotion": "cheerful",
        "oneshot": "greet", "action": "greet", "pose": "greeting",
    },
    "farewell": {
        "look": "student", "emotion": "warm",
        "oneshot": "farewell", "action": "farewell", "pose": "idle_companion",
    },
    "explain": {
        "look": "student", "emotion": "focused",
        "pose": "lecturing",
    },
    "point_list": {
        "look": "student", "emotion": "focused",
        "pose": "lecturing",
    },
    "point_board": {
        "look": "board", "emotion": "focused",
        "oneshot": "board_point", "action": "board_point", "pose": "board_guiding",
    },
    "glance_board": {
        "look": "board", "emotion": "focused",
        "oneshot": "board_glance", "pose": "board_guiding",
    },
    "write": {
        "look": "board", "emotion": "focused",
        "oneshot": "board_point", "action": "board_point", "pose": "board_guiding",
    },
    "nod": {
        "look": "student", "emotion": "warm",
        "oneshot": "ack", "action": "empathy_nod", "pose": "listening_empathy",
    },
    "check_in": {
        "look": "student", "emotion": "curious",
        "pose": "listening_empathy",
    },
    "think": {
        "look": "thinking", "emotion": "curious",
        "action": "think_chin", "pose": "thinking",
    },
    "hint": {
        "look": "student", "emotion": "playful",
        "oneshot": "hint", "action": "think_chin", "pose": "thinking",
    },
    "praise": {
        "look": "student", "emotion": "cheerful",
        "oneshot": "praise", "action": "praise_thumbs_up", "pose": "feedback_reaction",
    },
    "cheer": {
        "look": "student", "emotion": "cheerful",
        "oneshot": "celebrate", "action": "praise_clap", "pose": "feedback_reaction",
    },
    "comfort": {
        "look": "student", "emotion": "warm",
        "oneshot": "comfort", "action": "gentle_encourage", "pose": "feedback_reaction",
    },
    "encourage": {
        "look": "student", "emotion": "warm",
        "oneshot": "encourage", "action": "gentle_encourage", "pose": "feedback_reaction",
    },
    "shrug": {
        "look": "student", "emotion": "warm",
        "pose": "lecturing",
    },
}


@dataclass(frozen=True)
class LspEvent:
    type: str
    data: dict[str, Any]


def normalize_emotion(raw: object, *, default: str = "neutral") -> str:
    if not isinstance(raw, str):
        return default
    token = raw.strip().lower()
    if token in CANONICAL_EMOTIONS:
        return token
    return _EMOTION_ALIASES.get(token, default)


def normalize_cue_data(attrs: Mapping[str, Any]) -> dict[str, str] | None:
    raw_gesture = attrs.get("gesture") or attrs.get("oneshot") or attrs.get("action")
    gesture: str | None = None
    raw_gesture_token = str(raw_gesture).strip().lower() if isinstance(raw_gesture, str) else ""
    if raw_gesture_token:
        if raw_gesture_token in CANONICAL_CUE_GESTURES:
            gesture = raw_gesture_token
        else:
            gesture = _GESTURE_ALIASES.get(raw_gesture_token)

    raw_look = attrs.get("look")
    look: str | None = None
    if isinstance(raw_look, str) and raw_look.strip():
        look_token = raw_look.strip().lower()
        if look_token in CANONICAL_CUE_LOOKS:
            look = look_token
        else:
            look = _LOOK_ALIASES.get(look_token)

    raw_emotion = attrs.get("emotion")
    emotion: str | None = None
    if isinstance(raw_emotion, str) and raw_emotion.strip():
        em_token = raw_emotion.strip().lower()
        if em_token in CANONICAL_EMOTIONS:
            emotion = em_token
        elif em_token in _EMOTION_ALIASES:
            emotion = _EMOTION_ALIASES[em_token]

    if gesture is None and look is None and emotion is None:
        return None

    defaults = _GESTURE_DEFAULTS.get(gesture or "", {})
    resolved_look = look or defaults.get("look") or "student"
    resolved_emotion = emotion or defaults.get("emotion") or ("focused" if resolved_look == "board" else "warm")

    result: dict[str, str] = {
        "look": resolved_look,
        "emotion": resolved_emotion,
    }
    if gesture is not None:
        result["gesture"] = gesture
    elif resolved_look == "board":
        result["gesture"] = "glance_board"

    oneshot = defaults.get("oneshot")
    if raw_gesture_token in {"surprise", "react_surprise"}:
        oneshot = "surprise"
    elif gesture is None and resolved_look == "board":
        oneshot = "board_glance"
    if oneshot:
        result["oneshot"] = oneshot

    action = defaults.get("action")
    if action:
        result["action"] = action

    pose = defaults.get("pose") or ("board_guiding" if resolved_look == "board" else "")
    if pose:
        result["pose"] = pose

    if isinstance(attrs.get("target"), str) and attrs["target"].strip():
        result["target"] = attrs["target"].strip()
    return result


def normalize_pause_data(attrs: Mapping[str, Any]) -> dict[str, int] | None:
    raw_ms = attrs.get("ms", "350")
    try:
        ms = int(float(str(raw_ms).strip()))
    except (TypeError, ValueError):
        return None
    if ms <= 0:
        return None
    return {"ms": max(80, min(2000, ms))}


def normalize_slide_step_data(attrs: Mapping[str, Any]) -> dict[str, Any] | None:
    raw_slide = attrs.get("slide") or attrs.get("slide_no") or attrs.get("page")
    try:
        slide_no = int(str(raw_slide).strip()) if raw_slide is not None else 0
    except (TypeError, ValueError):
        return None
    if not (1 <= slide_no <= 500):
        return None
    result: dict[str, Any] = {"slide": slide_no}
    raw_bullet = attrs.get("bullet") or attrs.get("line")
    if raw_bullet is not None and str(raw_bullet).strip():
        try:
            bullet_idx = int(str(raw_bullet).strip())
            if 1 <= bullet_idx <= 20:
                result["bullet"] = bullet_idx
        except (TypeError, ValueError):
            pass
    raw_bbox = attrs.get("bbox")
    if isinstance(raw_bbox, str) and raw_bbox.strip():
        parts = [p.strip() for p in raw_bbox.split(",")]
        if len(parts) == 4:
            try:
                coords = [round(float(p), 4) for p in parts]
                if 0.0 <= coords[0] < coords[2] <= 1.0 and 0.0 <= coords[1] < coords[3] <= 1.0:
                    result["bbox"] = coords
            except ValueError:
                pass
    raw_target = attrs.get("target")
    if isinstance(raw_target, str) and raw_target.strip():
        result["target"] = raw_target.strip()
    return result


def split_speech(content: str) -> Iterator[str]:
    """Sentences, and long sentences in parts that can be said in one breath. Nothing is lost between them."""
    part = ""

    def says_something() -> bool:
        return len(part.strip()) > 3 or bool(part.strip()) and part.isascii()

    for sentence in filter(None, _SENTENCES.split(content.strip())):
        for clause in _CLAUSES.split(sentence) if len(sentence) > _IN_ONE_BREATH else [sentence]:
            if says_something() and len(part) + len(clause) > _IN_ONE_BREATH:
                yield part.strip()
                part = ""
            part += clause
        if says_something():
            yield part.strip()
            part = ""
    if part.strip():
        yield part.strip()


class LspParser:
    """Parse complete operations as chunks arrive and preserve literal block contents."""

    def __init__(self, existing_ids: Iterable[str] = ()) -> None:
        self._buffer = ""
        self._outside: list[str] = []
        self._active: tuple[str, dict[str, str]] | None = None
        self._saw_tag = False
        self._seen_ids = set(existing_ids)
        self._aliases: dict[str, str] = {}
        self._next_id = 1
        self.stray_ask = 0
        self.stray_text = 0

    def feed(self, chunk: str) -> list[LspEvent]:
        self._buffer += chunk
        events: list[LspEvent] = []
        while self._buffer:
            if self._active:
                name, attrs = self._active
                close = f"</{name}>"
                end = self._buffer.find(close)
                if end < 0:
                    break
                events.extend(self._emit(name, attrs, self._buffer[:end]))
                self._buffer = self._buffer[end + len(close):]
                self._active = None
                continue

            candidate = _TAG_START.search(self._buffer)
            if candidate is None:
                break
            tag = _TAG.match(self._buffer, candidate.start())
            if tag is None:
                break
            self._outside.append(self._buffer[:tag.start()])
            self._buffer = self._buffer[tag.end():]
            name = tag["name"]
            if tag["end"]:
                continue
            if name == "ask":
                self.stray_ask += 1
            else:
                self._saw_tag = True
            raw_attrs = tag["attrs"].strip()
            empty = raw_attrs.endswith("/")
            attrs = {
                attr[1]: next(value for value in attr.groups()[1:] if value is not None)
                for attr in _ATTR.finditer(raw_attrs.removesuffix("/") if empty else raw_attrs)
            }
            is_block = name in {"say", "board", "ask"} and attrs.get("op") != "clear"
            if is_block and not empty:
                self._active = (name, attrs)
            else:
                events.extend(self._emit(name, attrs, ""))
        return events

    def finish(self) -> list[LspEvent]:
        if self._active:
            name, attrs = self._active
            events = list(self._emit(name, attrs, self._buffer))
        else:
            self._outside.append(self._buffer)
            events = []
        outside = "".join(self._outside).strip()
        self.stray_text += len(outside) if self._saw_tag else 0
        self._buffer = ""
        self._outside.clear()
        self._active = None
        if not self._saw_tag:
            events.extend(self._emit("say", {}, outside))
        return events

    def _new_id(self) -> str:
        while f"b{self._next_id}" in self._seen_ids:
            self._next_id += 1
        return f"b{self._next_id}"

    def _resolve_target(self, raw_target: str) -> str:
        block_id, separator, line = raw_target.partition(".")
        return self._aliases.get(block_id, block_id) + separator + line

    def _emit(self, name: str, attrs: dict[str, str], content: str) -> Iterator[LspEvent]:
        if name == "ask":
            return
        if name == "say":
            clauses = list(split_speech(content))
            if not clauses:
                return
            if any(key in attrs for key in ("gesture", "look", "action", "oneshot")):
                inline_cue = normalize_cue_data(attrs)
                if inline_cue is not None:
                    if "target" in inline_cue:
                        inline_cue["target"] = self._resolve_target(inline_cue["target"])
                    yield LspEvent("cue", inline_cue)
            emotion = normalize_emotion(attrs.get("emotion"), default="neutral")
            for text in clauses:
                yield LspEvent("say", {"text": text, "emotion": emotion})
            return

        if name == "cue":
            normalized = normalize_cue_data(attrs)
            if normalized is None:
                yield LspEvent("cue", {"_invalid": True})
                return
            if "target" in normalized:
                normalized["target"] = self._resolve_target(normalized["target"])
            yield LspEvent("cue", normalized)
            return

        if name == "pause":
            pause_data = normalize_pause_data(attrs)
            if pause_data is None:
                yield LspEvent("pause", {"_invalid": True})
                return
            yield LspEvent("pause", pause_data)
            return

        if name == "slide_step":
            step_data = normalize_slide_step_data(attrs)
            if step_data is None:
                yield LspEvent("slide_step", {"_invalid": True})
                return
            if "target" in step_data:
                step_data["target"] = self._resolve_target(str(step_data["target"]))
            yield LspEvent("slide_step", step_data)
            return

        data = dict(attrs)
        if name == "board":
            op = attrs.get("op", "add")
            data["op"] = op
            if op == "add":
                requested = attrs.get("id")
                block_id = requested if requested and requested not in self._seen_ids else self._new_id()
                if requested:
                    self._aliases[requested] = block_id
                self._seen_ids.add(block_id)
                data["id"] = block_id
                data.setdefault("type", "text")
            if op != "clear":
                data["content"] = unescape(content.strip(), {"&quot;": '"', "&apos;": "'"})
        if "target" in attrs:
            data["target"] = self._resolve_target(attrs["target"])
        yield LspEvent(name, data)
