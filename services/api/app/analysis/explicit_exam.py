from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field

from app.core.config import APP_ROOT

_SYNTAX_PATH = APP_ROOT / "content" / "analysis" / "explicit-exam-markdown.json"
_SYNTAX = json.loads(_SYNTAX_PATH.read_text(encoding="utf-8"))
_HEADING = re.compile(r"^ {0,3}(?P<level>#{1,6})[ \t]+(?P<title>.+?)(?:[ \t]+#+)?[ \t]*$")
_DIGITS = "0-9０-９"
_NUMBER_CHARACTERS = re.escape(_SYNTAX["question_number_characters"])
_NUMBER = rf"[{_DIGITS}{_NUMBER_CHARACTERS}]{{1,6}}"


def _alternatives(words: list[str]) -> str:
    return "|".join(re.escape(word) for word in words)


_ENGLISH_QUESTION = _alternatives(_SYNTAX["english_question_prefixes"])
_NUMBERED_PREFIX = re.escape(_SYNTAX["numbered_question_prefix"])
_NUMBERED_SUFFIX = re.escape(_SYNTAX["numbered_question_suffix"])
_EXERCISE = _alternatives(_SYNTAX["exercise_prefixes"])
_QUESTION = re.compile(
    rf"(?:(?:{_ENGLISH_QUESTION})[ \t]+(?P<english>[{_DIGITS}]{{1,6}})|"
    rf"{_NUMBERED_PREFIX}[ \t]*(?P<number>{_NUMBER})[ \t]*{_NUMBERED_SUFFIX}|"
    rf"(?:{_EXERCISE})[ \t]*(?P<exercise>{_NUMBER}))"
    r"(?:[ \t]*[:：][ \t]*(?P<stem>\S.*))?",
    re.IGNORECASE,
)
_OPTION = re.compile(r"^ {0,3}(?:[-*+][ \t]+)?(?P<key>[A-ZＡ-Ｚ])[.．、)）][ \t]*(?P<text>\S.*)$")
_REFERENCE_FIELDS = {
    label.casefold(): key for key, names in _SYNTAX["reference_labels"].items() for label in names
}
_REFERENCE = re.compile(rf"^(?P<label>{_alternatives(list(_REFERENCE_FIELDS))})[ \t]*[:：][ \t]*(?P<text>.*)$", re.IGNORECASE)
_PAGE_MARKER = re.compile(r"^\s*<!--\s*page:\s*\d+\s*-->\s*$")
_UNSUPPORTED_BOUNDARY = re.compile(
    r"^\s*(?:```|~~~|(?:[-*_][ \t]*){3,}$|"
    rf"(?:[{_DIGITS}]{{1,4}}[.．、)）]|[（(][a-zA-Z{_DIGITS}{_NUMBER_CHARACTERS}]+[)）])[ \t]+)"
)
_NUMERIC_ANSWER = re.compile(r"[+−-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")


@dataclass
class _QuestionBlock:
    number: str
    heading_page: int
    lines: list[tuple[int, str]] = field(default_factory=list)


def _text(lines: list[str]) -> str:
    return "\n".join(lines).strip()


def _read_question(block: _QuestionBlock) -> dict | None:
    stem: list[str] = []
    options: dict[str, list[str]] = {}
    references: dict[str, list[str]] = {}
    active = stem
    item_pages = {block.heading_page}
    for page_no, line in block.lines:
        stripped = line.strip()
        if stripped:
            item_pages.add(page_no)
        if reference := _REFERENCE.fullmatch(stripped):
            label = reference["label"].casefold()
            key = _REFERENCE_FIELDS[label]
            if key in references or not _text(stem):
                return None
            active = references.setdefault(key, [reference["text"]])
        elif option := _OPTION.fullmatch(line):
            key = unicodedata.normalize("NFKC", option["key"])
            if references or key != chr(ord("A") + len(options)) or not _text(stem):
                return None
            active = options.setdefault(key, [option["text"]])
        elif active is not stem and stripped and not line[:1].isspace():
            return None
        else:
            active.append(line)
    if not _text(stem) or len(options) == 1:
        return None

    answer = _text(references.get("answer", []))
    solution = "\n\n".join(_text(lines) for key, lines in references.items() if key != "answer").strip()
    if options:
        keys = re.split(r"[,，、;/； \t]+", unicodedata.normalize("NFKC", answer).upper())
        if answer and (len(set(keys)) != len(keys) or any(key not in options for key in keys)):
            return None
        item_type = "multi" if len(keys) > 1 else "choice"
    elif "rubric" in references:
        item_type = "essay"
    elif _NUMERIC_ANSWER.fullmatch(unicodedata.normalize("NFKC", answer)):
        item_type = "numeric"
    else:
        item_type = "short"
    return {
        "no": block.number,
        "type": item_type,
        "stem": _text(stem),
        "options": {key: _text(lines) for key, lines in options.items()},
        "answer": answer or None,
        "solution": solution or None,
        "pages": sorted(item_pages),
    }


def parse_explicit_exam(pages: list[dict]) -> tuple[str, list[dict]] | None:
    """Read a flat Markdown question sequence. Defer ambiguous layouts to the general parser."""
    title = ""
    level = 0
    blocks: list[_QuestionBlock] = []
    seen: set[str] = set()
    for page in pages:
        page_no = int(page["page_no"])
        for line in page["markdown"].splitlines():
            if _PAGE_MARKER.fullmatch(line):
                continue
            if _UNSUPPORTED_BOUNDARY.match(line):
                return None
            heading = _HEADING.fullmatch(line)
            if heading:
                question = _QUESTION.fullmatch(heading["title"])
                if not question:
                    if blocks or title or heading["level"] != "#":
                        return None
                    title = heading["title"]
                    continue
                number = question["english"] or question["number"] or question["exercise"]
                canonical = unicodedata.normalize("NFKC", number)
                level = level or len(heading["level"])
                if canonical in seen or len(heading["level"]) != level:
                    return None
                seen.add(canonical)
                block = _QuestionBlock(number, page_no)
                if question["stem"]:
                    block.lines.append((page_no, question["stem"]))
                blocks.append(block)
            elif blocks:
                blocks[-1].lines.append((page_no, line))
            elif line.strip():
                return None
    if not blocks:
        return None
    items = []
    for block in blocks:
        item = _read_question(block)
        if item is None:
            return None
        items.append(item)
    return title, items
