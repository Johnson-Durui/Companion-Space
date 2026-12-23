"""Read JSON that a model wrote.

Models write formulas with one backslash into JSON strings. `\\frac`, `\\beta`, `\\rho`, `\\theta` and `\\nu` then begin
like a legal escape, and a plain parser turns them into control characters without a word. The rules here:

    \\b \\f        always the formula: nobody means a backspace or a form feed
    \\r           the formula, unless a line feed follows
    \\t \\n        the formula if the letters are a known command, otherwise the tab or line break
    \\sqrt \\( ..  not legal in JSON: the backslash itself was meant

Ordinary JSON comes out as it went in. What was cut off in the middle is refused, not completed.
"""
from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from json_repair import loads as repair_loads

_TAB_COMMANDS = frozenset("""
    tag tan tanh tau tbinom text textbf textcolor textit textmd textnormal textrm textsf textstyle texttt textup tfrac
    therefore theta thetasym thickapprox thicksim thickspace thinspace tilde times to top triangle triangledown
    triangleleft trianglelefteq triangleq triangleright trianglerighteq twoheadleftarrow twoheadrightarrow
""".split())
_LINE_COMMANDS = frozenset("""
    nabla natural ncong ne nearrow neg negmedspace negthickspace negthinspace neq newline nexists ngeq ngeqq ngeqslant
    ngtr ni nLeftarrow nleftarrow nLeftrightarrow nleftrightarrow nleq nleqq nleqslant nless nmid nobreakspace nolimits
    nonumber not notag notin nparallel nprec npreceq nRightarrow nrightarrow nshortmid nshortparallel nsim nsubseteq
    nsubseteqq nsucc nsucceq nsupseteq nsupseteqq ntriangleleft ntrianglelefteq ntriangleright ntrianglerighteq nu nVDash
    nVdash nvDash nvdash nwarrow
""".split())
# What is left of these commands also makes sense on a new line: "u = 3", "e^x", "e.g.", "i.e.", "less than".
# The pattern says what follows then.
_NEW_LINE = {
    "nu": r"\s*=", "ne": r"\s*[=^_]|\.\s?g", "neg": r"\.",
    "ni": "", "nless": "", "nexists": "", "nmid": "", "nparallel": "",
}
# ... and these after a tab at the beginning of a line: "an", "o".
_INDENTED = frozenset({"tag", "tan", "tanh", "tau", "text", "to", "top"})

_SEGMENT = re.compile(r'(?:[^"\\]|\\.)+', re.S)
_BACKSLASH = re.compile(r"\\(?:(u[0-9A-Fa-f]{4})|([A-Za-z]+)|(.))|(\$\$?)", re.S)
_WRITTEN_TWICE = re.compile(r"(?<!\\)\\\\[A-Za-z]{2}")
_WRITTEN_ONCE = re.compile(r"(?<!\\)(?:\\\\)*\\(?:[^\W\dbfnrtu_]|[bfr][A-Za-z]|u(?![0-9A-Fa-f]{4})[a-z]|[(\[{}|,;!%&$])")
_RAW_ENVIRONMENT = re.compile(r"(?<!\\)(?:\\\\)*\\begin\{")
_UNPRINTABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_JSON_START = re.compile(r"""[{\[](?=\s*(?:["'{\[}\]\-\d]|true|false|null|None|True|False))""")
_BRACKET = re.compile(r"[{\[]")
_WIDE_COLON = re.compile(r'(?<=")\s*：\s*(?=["\[{\d\-tfn])')
_WIDE_COMMA = re.compile(r'(?<=["\]}])\s*，\s*(?=["\[{])')
_CLOSING = {"{": "}", "[": "]"}
_DECODER = json.JSONDecoder(strict=False, parse_constant=lambda _name: None)

Found = TypeVar("Found", dict, list)


def _escape_formulas(segment: str, *, written_twice: bool) -> str:
    """Double the backslashes of formulas in one JSON string; `written_twice`: the rest of the reply does so already."""
    if "\\" not in segment:
        return segment
    once = _WRITTEN_ONCE.search(segment) is not None
    if _WRITTEN_TWICE.search(segment) and not once:
        written_twice = True
    elif once:
        written_twice = False
    has_marks = re.search(r"\$|\\[(\[]", segment) is not None
    raw_environment = _RAW_ENVIRONMENT.search(segment) is not None
    own_line = re.search(r"(?:\\n|\n)\s*\$\$", segment) is not None
    parts: list[str] = []
    cursor, formula = 0, once and not has_marks

    def command(name: str, start: int, end: int) -> bool:
        """`name` begins with t or n: is it a formula, or a tab or line break with a word after it?"""
        if name not in _TAB_COMMANDS and name not in _LINE_COMMANDS:
            return False
        if name not in _INDENTED and name not in _NEW_LINE:
            return True
        if written_twice:
            return False
        before = segment[:start]
        if before.endswith("$$") and own_line:
            return False
        if formula or (not has_marks and not before.strip()):
            return True
        if name in _INDENTED:
            return not re.search(r"(?:\\[nt]|[\n\t])\Z", before)
        return not re.match(_NEW_LINE[name], segment[end:])

    for match in _BACKSLASH.finditer(segment):
        parts.append(segment[cursor:match.start()])
        token, cursor = match[0], match.end()
        code, letters, sign, dollar = match.groups()
        if dollar:
            formula = not formula
        elif letters:
            legal = letters == "r" or letters[0] in "nt" and not command(letters, match.start(), match.end())
            token = token if legal else "\\" + token
        elif sign == "\\":
            following = segment[cursor:cursor + 2]
            if following[:1] in ("(", "["):
                formula = True
            elif following[:1] in (")", "]"):
                formula = False
            if raw_environment and not re.match(r"[A-Za-z]{2}|[(){}\],;:!%&|$]", following):
                token = "\\\\\\\\"  # the end of a row in a matrix
        elif sign == "'":
            token = "'"
        elif sign and sign not in '"/':
            token = "\\" + token
            formula = True if sign in "([" else False if sign in ")]" else formula
        parts.append(token)
    parts.append(segment[cursor:])
    return "".join(parts)


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return _UNPRINTABLE.sub("", value)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _prepare(text: str) -> str:
    # A provider that unpacked the reply once too often leaves the control characters themselves.
    text = text.replace("\x08", r"\\b").replace("\x0c", r"\\f")
    twice = _WRITTEN_TWICE.search(text) is not None and _WRITTEN_ONCE.search(text) is None
    return _SEGMENT.sub(lambda match: _escape_formulas(match[0], written_twice=twice), text)


def _repair(text: str, error: Exception) -> Any:
    """Mend commas and quotes of JSON that was written to its end."""
    body = text.rstrip().removesuffix("```").rstrip()
    if not body.endswith(_CLOSING[body[0]]) or getattr(error, "pos", 0) >= len(body):
        raise ValueError("The JSON ends before its last bracket.")
    try:
        return repair_loads(_WIDE_COMMA.sub(",", _WIDE_COLON.sub(":", body)))
    except (ValueError, RecursionError):
        raise ValueError(f"The JSON cannot be read: {error}") from None


def _as_kind(value: Any, kind: type) -> Any:
    if kind is dict:
        return value if isinstance(value, dict) else value[0] if len(value) == 1 and isinstance(value[0], dict) else None
    if isinstance(value, list):
        return value
    lists = [item for item in value.values() if isinstance(item, list)]
    return lists[0] if len(value) == len(lists) == 1 else [value] if value else []


def _find(text: str, kind: type) -> tuple[Any, str]:
    source = _prepare(text)
    start = _JSON_START.search(source) or _BRACKET.search(source)
    while start:
        rest = source[start.start():]
        try:
            value, end = _DECODER.raw_decode(rest)
        except (ValueError, RecursionError) as error:
            value, end = _repair(rest, error), len(rest)
        found = _as_kind(value, kind) if isinstance(value, (dict, list)) else None
        if found is not None:
            return _clean(found), rest[end:]
        start = _JSON_START.search(source, start.start() + end)
    raise ValueError(f"Return a JSON {'object' if kind is dict else 'list'}.")


def read_json(text: str, kind: type[Found] = dict) -> Found:
    """The JSON object or list in a model's reply. Words or a code fence around it do not matter."""
    return _find(text, kind)[0]


def read_tagged_json(text: str, tag: str, kind: type[Found] = dict) -> Found:
    """The JSON between `<tag>` and `</tag>`. Its strings may hold angle brackets: code, comparisons, markup."""
    opening = re.compile(rf"<{re.escape(tag)}(?:\s[^<>]*)?>")
    start = opening.search(text)
    end = text.rfind(f"</{tag}>")
    value, rest = _find(text[start.end() if start else 0:end if end > 0 else None], kind)
    if opening.search(rest):
        raise ValueError(f"Expected one <{tag}> block.")
    return value


def restore_formulas(value: Any) -> Any:
    """Undo in a stored value what a plain parser did to its formulas."""
    if isinstance(value, dict):
        return {key: restore_formulas(item) for key, item in value.items()}
    if isinstance(value, list):
        return [restore_formulas(item) for item in value]
    if not isinstance(value, str) or not re.search(r"[\b\f\r\t\n]", value):
        return value
    segment = json.dumps(value, ensure_ascii=False)[1:-1]
    return json.loads(f'"{_escape_formulas(segment, written_twice=False)}"', strict=False)
