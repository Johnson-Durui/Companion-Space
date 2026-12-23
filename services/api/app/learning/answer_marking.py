"""Compare a student's answer with the verified reference. The whole app marks answers here.

A rule only decides when it is sure: the answer is the same, or it is another value. Two texts that
merely look different are left open. A model may then judge them, and if none can be reached the
answer stays unjudged: it is shown next to the reference and counts neither for nor against anyone.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from typing import Any, Literal

from app.learning.answer_reader import (
    FORMS,
    NO_UNIT,
    Quantity,
    Unit,
    Unreadable,
    clean,
    contains_any,
    han_integer,
    quantities_in,
    read_quantity,
    unit_at_start,
    unit_readings,
    units_like,
)
from app.core.errors import CodedValueError
from app.llm.prompts import data_block
from app.llm.safety import LLMEntrypoint, register_llm_entrypoint
from app.llm.tagged import parse_blocks
from app.providers.errors import ProviderError

_LOG = logging.getLogger(__name__)

register_llm_entrypoint(
    LLMEntrypoint(
        id="analysis/answer_check",
        module="app.learning.answer_marking",
        method="complete_tagged",
        prompt_name="analysis/answer_check",
        purpose="Judge a short answer that is worded differently from the verified reference",
        safety_policy="student_facing",
    ),
)

OBJECTIVE_TYPES = ("choice", "multi", "numeric", "short")
OPEN_TYPES = ("explain", "steps", "proof", "essay")
_DONT_KNOW = frozenset(FORMS["dont_know_words"])
MARKED = frozenset({"correct", "partial", "incorrect", "dont_know"})  # what may count as evidence
Relation = Literal["same", "different", "unsure"]


class InvalidAnswer(CodedValueError):
    """The answer is empty or cannot be read for this kind of question.

    `reason` names what went wrong and `expected` what the question asks for, so that the page can
    say it next to the answer.
    """

    def __init__(self, message: str, *, reason: str = "not_readable", expected: dict | None = None) -> None:
        super().__init__("invalid_answer", message)
        self.reason = reason
        self.expected = expected or {}
        self.extra = {"reason": self.reason, "expected": self.expected}


@dataclass(frozen=True, slots=True)
class Comparison:
    relation: Relation
    note: str = ""  # unit_missing or unit_unchecked


SAME, DIFFERENT, UNSURE = Comparison("same"), Comparison("different"), Comparison("unsure")


# --- the question ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Question:
    stem: str
    solution: str
    figures: tuple[Quantity, ...]  # the numbers that the question itself mentions
    solution_figures: tuple[Quantity, ...]
    asked_unit: str
    asked: tuple[Unit, ...]
    converts: bool  # asks for another way of writing the same value
    precise: bool  # asks for a number of digits
    percent: bool

    @property
    def words(self) -> str:
        return f"{self.stem} {self.solution}"


def _pattern(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


_UNIT_CUE = re.compile(
    rf"(?i)(?:{_pattern(FORMS['unit_cues'])})\s*[:]?\s*|(?<![a-z])(?:in|to|into)\s+|_{{2,}}\s*|\(\s*\)\s*"
    r"|(?<![/·a-z\d])\(\s*(?:in\s+)?",
)


@lru_cache(maxsize=512)
def _question(stem: str, solution: str) -> Question:
    stem, solution = clean(stem[:4000]), clean(solution[:4000])
    asked_unit, asked = _asked_unit(stem)
    asked += _rate_units(stem, asked_unit)
    return Question(
        stem, solution, tuple(quantities_in(stem)[:40]), tuple(quantities_in(solution)[:60]), asked_unit, asked,
        contains_any(stem, FORMS["convert_words"]), contains_any(stem, FORMS["precision_words"]),
        contains_any(stem, FORMS["percent_questions"]),
    )


def question_of(item: Mapping[str, Any]) -> Question:
    unit = item.get("unit")
    stem = str(item.get("stem") or "")
    if isinstance(unit, str) and unit.strip():
        stem = f"{stem} ({unit.strip()})"
    return _question(stem, str(item.get("solution") or ""))


def _asked_unit(stem: str) -> tuple[str, tuple[Unit, ...]]:
    """The unit that the question itself names for the answer, if it names exactly one."""
    found: dict[tuple[Unit, ...], str] = {}
    for cue in _UNIT_CUE.finditer(stem):
        text, units = unit_at_start(stem[cue.end():])
        if not units:
            continue
        after = stem[cue.end() + len(text):].lstrip()
        word = re.sub(r"\s", "", cue[0].casefold())
        if word.startswith("(") and word != "()" and not after.startswith(")"):
            continue
        if word in {"以", "用"} and not after.startswith(tuple(FORMS["unit_closers"])):
            continue
        if word in {"in", "to", "into"} and after and after[0] not in ".,;:?)" and len(text) < 2:
            continue
        found.setdefault(units, text)
    if len({unit for units in found for unit in units[:1]}) != 1:
        return "", ()
    units = next(iter(found))
    return found[units], units


_EACH = re.compile(r"(?i)每一?|\b(?:per|each|every)\s+")


def _rate_units(stem: str, asked_unit: str) -> tuple[Unit, ...]:
    """"How many metres does it run per second?" is answered by 5 m and by 5 m/s."""
    if not asked_unit or "/" in asked_unit:
        return ()
    for clause in re.split(r"[,;?]|\.(?!\d)", stem):
        asks = [match.start() for word in FORMS["how_many"] for match in re.finditer(re.escape(word), clause.casefold())]
        for each in _EACH.finditer(clause):
            text, _ = unit_at_start(clause[each.end():])
            if text and any(not re.search(r"\d", clause[min(ask, each.end()):max(ask, each.end())]) for ask in asks):
                return unit_readings(f"{asked_unit}/{text}")
    return ()


# --- numbers -----------------------------------------------------------------------------------


def _ratio(unit: Unit, targets: Iterable[Unit]) -> Fraction | None:
    for target in targets:
        if unit.dimensions == target.dimensions:
            return unit.factor / target.factor
    return None


def _ratios(units: Iterable[Unit], targets: Iterable[Unit]) -> list[Fraction]:
    return list(dict.fromkeys(ratio for unit in units if (ratio := _ratio(unit, targets)) is not None))


_SCALES = ({"K", "°C", "°F"}, {"°", "rad"})


def _other_scale(given: Iterable[Unit], targets: Iterable[Unit]) -> bool:
    """Degrees and radians, or two temperature scales, are not a wrong kind of unit."""
    names = [{name for unit in units for name, _ in unit.dimensions} for units in (given, targets)]
    return any(names[0] & scale and names[1] & scale for scale in _SCALES)


def _shows(exact: Fraction, shown: Quantity, scale: Fraction = Fraction(1)) -> bool:
    """True if `shown` is `exact` rounded to the digits that were written down."""
    if shown.step is None or abs(exact - shown.value * scale) * 2 > shown.step * scale:
        return False
    if shown.notation in {"scientific", "scaled"}:
        return shown.digits >= 2 or abs(exact - shown.value * scale) * 100 <= abs(exact)
    return shown.step < 1 or (shown.digits >= 3 and exact.denominator != 1)


def compare_quantities(
    given: Quantity, reference: Quantity, question: Question, tolerance: Fraction = Fraction(0),
) -> Comparison:
    target, certain = reference.units or question.asked, True
    if not target:
        target, certain = _solution_units(reference, question), False

    def equal(value: Fraction) -> bool:
        return abs(value - reference.value) <= tolerance

    if given.units or given.loose_units:
        exact, loose = _ratios(given.units, target), _ratios(given.loose_units, target)
        if not target:
            return _without_known_unit(given, reference, question, equal)
        if not exact and not loose:
            if given.counted and not given.units:
                return UNSURE if equal(given.value) else DIFFERENT
            if _other_scale((*given.units, *given.loose_units), target):
                return UNSURE
            return DIFFERENT if certain or not equal(given.value) else UNSURE
        scale = next((ratio for ratio in exact if equal(given.value * ratio)), None)
        if scale is None and any(equal(given.value * ratio) for ratio in loose):
            # 5 KM/H is clear enough, 60 mw is milliwatt or megawatt
            if exact or not all(equal(given.value * ratio) for ratio in loose):
                return UNSURE
            scale = next(ratio for ratio in loose if equal(given.value * ratio))
        if scale is not None:
            return _asked_form(given, reference, question, target)
        return _nearly(given, reference, question, (exact or loose)[0])

    percent = _compare_percent(given, reference, question, equal)
    if percent is not None:
        return percent
    if given.counted and target and target != (NO_UNIT,):
        return UNSURE if equal(given.value) else DIFFERENT
    if not equal(given.value):
        return _nearly(given, reference, question, Fraction(1))
    result = _asked_form(given, reference, question, target)
    if result.relation != "same":
        return result
    if given.counted and not _counts_what_is_asked(given.counted, question):
        return UNSURE
    if reference.units and not question.asked:
        return Comparison("same", "unit_missing")
    return result


def _solution_units(reference: Quantity, question: Question) -> tuple[Unit, ...]:
    found = [
        figure.units for figure in question.solution_figures if figure.units and figure.value == reference.value
    ]
    return found[-1] if found and len({units[0] for units in found}) == 1 else ()


def _without_known_unit(given: Quantity, reference: Quantity, question: Question, equal) -> Comparison:
    """The student wrote a unit, but nothing in the question or its solution says which one is right."""
    if equal(given.value):
        result = _asked_form(given, reference, question, ())
        return Comparison("same", "unit_unchecked") if result.relation == "same" else result
    if given.counted:
        return DIFFERENT
    if _nearly(given, reference, question, Fraction(1)).relation != "different":
        return UNSURE
    for unit in given.units:
        scales = units_like(unit)
        if not scales or any(equal(given.value * unit.factor / other.factor) for other in scales):
            return UNSURE
    return DIFFERENT if given.units else UNSURE  # 1k is a thousand for some, but no unit


def _compare_percent(given: Quantity, reference: Quantity, question: Question, equal) -> Comparison | None:
    """25 % can be written as 25 %, 0.25, 1/4 or, if the question asks for percent, as 25."""
    written = given.notation == "percent"
    if reference.notation == "percent":
        if written or equal(given.value):
            return None
        if equal(given.value / 100):
            return SAME
        return None
    if not question.percent:
        if written and not equal(given.value) and any(
            figure.notation == "percent" and figure.value * 100 == reference.value
            for figure in question.solution_figures
        ):
            return SAME if equal(given.value * 100) else DIFFERENT
        return None
    # The question asks for percent and the reference is a plain number: 25 or 0.25?
    figures = {figure.value for figure in question.solution_figures if figure.notation == "percent"}
    as_share = reference.value in figures or (reference.value / 100 not in figures and reference.notation == "fraction")
    as_percent = reference.value / 100 in figures or reference.value > 1
    if written:
        if equal(given.value * 100):
            return SAME if as_percent else UNSURE
        if equal(given.value):
            return SAME if as_share and not as_percent else UNSURE
        return DIFFERENT
    if equal(given.value):
        return None
    if equal(given.value / 100) or equal(given.value * 100):
        return SAME if as_share and not as_percent and equal(given.value / 100) else UNSURE
    return None


def _form(quantity: Quantity) -> tuple[str, bool]:
    return quantity.notation, quantity.reduced


def _asked_form(given: Quantity, reference: Quantity, question: Question, target: tuple[Unit, ...]) -> Comparison:
    """The value is right. If the question already contains it, the form is what was asked for."""
    if question.precise and reference.notation == "decimal" and given.step and reference.step and given.step > reference.step:
        return UNSURE
    for figure in question.figures:
        if figure.units and target:
            ratio = _ratio(figure.units[0], target)
            if ratio is None or figure.value * ratio != reference.value:
                continue
            if ratio != 1:  # 18 km/h = ____ m/s
                own = _ratios(given.units or given.loose_units, target)
                if not own or 1 in own:
                    return SAME
                return DIFFERENT if ratio in own else UNSURE
        elif figure.value != reference.value:
            continue
        restated = _form(figure) == _form(reference)
        if restated and not question.converts:
            continue
        if not restated and _form(given) == _form(reference):
            return SAME
        if not restated and _form(given) == _form(figure):
            return DIFFERENT
        return UNSURE
    return SAME


def _nearly(given: Quantity, reference: Quantity, question: Question, scale: Fraction) -> Comparison:
    """The value differs. Is one of the two only a rounded form of the other?"""
    value = given.value * scale
    finer = _shows(value, reference)
    coarser = _shows(reference.value, given, scale)
    if not finer and not coarser:
        return DIFFERENT
    if any(figure.value == given.value for figure in question.figures):
        return DIFFERENT  # the question's own figure, not the rounded one it asks for
    if question.precise:
        return UNSURE
    if finer and reference.digits >= 3:
        if given.step is None and not given.terminates:
            return SAME  # 1/3 for 0.333
        for figure in question.solution_figures:
            if figure.step and given.step and figure.step < reference.step and _shows(figure.value, reference):
                if abs(figure.value - value) <= max(figure.step, given.step * scale) / 2:
                    return SAME  # 3.1416 for 3.14, when the solution says 3.14159
    if coarser and given.digits >= 3 and reference.step is None and not reference.terminates:
        return SAME  # 0.333 for 1/3
    return UNSURE


def _counts_what_is_asked(counted: str, question: Question) -> bool:
    """Three boys are not three girls: the counted thing must stand in the sentence that asks."""
    things = counted.casefold()
    for counter in FORMS["counters"]:
        if things == counter:
            return True
        if not counter.isascii() and things.startswith(counter):
            things = things[len(counter):]
            break
    clauses = [clause for clause in re.split(r"[.,;!]|(?<=\?)", question.stem.casefold()) if clause.strip()]
    asking = [clause for clause in clauses if "?" in clause or contains_any(clause, FORMS["how_many"])]
    root = re.sub(r"(?:es|s)$", "", things) if things.isascii() else things
    return not asking or any(root in clause for clause in asking)


# --- texts -------------------------------------------------------------------------------------

_LONGEST = 500  # characters of a short answer; what is longer is prose and not compared piece by piece
_NUMERAL = re.compile(rf"(?<=第)([{''.join(FORMS['han_digits'])}十百]+)")
_PAIRS = {'"': '"', "'": "'", "《": "》", "「": "」", "『": "』", "【": "】", "(": ")"}
_TIGHT = r"=+\-*/^×÷·<>≤≥≠→⇌≈~(),:;%°\[\]{}|&'\"."
_HAN = r"\u3400-\u4dbf\u4e00-\u9fff"
_SAID = re.compile(rf"(?i)^(?:(?:{_pattern(FORMS['labels'])})\s*:|(?:{_pattern(FORMS['answer_is'])}))\s*")


def _bare(text: str) -> str:
    """Drop quotes, brackets and punctuation around a text, but never the whole text."""
    while True:
        before = text
        text = text.strip(" ,;:")
        text = re.sub(r"(?<!\.)\.$|\?+$|(?<=[^\W\d]{2})!+$", "", text)
        if len(text) > 2 and _PAIRS.get(text[0]) == text[-1]:
            inner = text[1:-1]
            if not re.search(r"[,()\"《》]", inner) and not (text[0] == "'" and "'" in inner):
                text = inner
        if not text:
            return before
        if text == before:
            return text


def text_key(raw: str) -> str:
    """One spelling for all the ways of typing the same text; capitals are kept."""
    text = clean(raw)
    text = _bare(_SAID.sub("", text) or text)
    text = text.replace("、", ",").replace("<=", "≤").replace(">=", "≥").replace("!=", "≠")
    text = re.sub(r"[=-]+>", "→", text)
    text = re.sub(r"={2,}", "=", text)
    text = re.sub(rf"\s*([{_TIGHT}{_HAN}])\s*", r"\1", text)
    text = re.sub(r"(?<=\d) (?=[^\W\d])|(?<=[^\W\d]) (?=\d)", "", text)
    text = re.sub(r"(?<=\d)[*×·](?=[a-zα-ω(])", "", text)
    text = text.replace("*", "×")
    text = re.sub(r"(?<![A-Za-z])pi(?![A-Za-z])", "π", text)
    return _NUMERAL.sub(lambda match: str(han_integer(match[1]) or match[1]), text)


# Two capital letters that are also the symbol of one element: CO and Co, NO and No, HF and Hf ...
_TWO_ELEMENTS = frozenset(
    "co no hf cs os sn si bi po sc pb in np nb cu yb ho cn ni pu cf bk bh nh".split(),
)


def _same_but_for_capitals(reference: str, given: str) -> bool:
    """Capitals are a matter of typing in words, but not in CO and Co, Aa and aa, mW and MW."""
    words = [re.findall(r"[^\W_]+", text) for text in (reference, given)]
    if len(words[0]) != len(words[1]):
        return False
    phrase = sum(word.isalpha() for word in words[0]) > 1
    for wanted, typed in zip(*words, strict=True):
        if wanted == typed:
            continue
        letters = re.sub(r"\d", "", wanted)
        plain = typed in {typed.lower(), typed.upper(), typed.capitalize()}
        regular = wanted.isalpha() and wanted in {wanted.lower(), wanted.upper(), wanted.capitalize()}
        folded = letters.casefold()
        if regular and len(wanted) >= 4:
            continue
        if len(letters) < 2 or not plain or folded == folded[0] * len(folded):
            return False
        if regular:
            if wanted.islower():
                if not re.search("[aeiouy]", wanted):
                    return False  # mg, cm: a unit or a product, not a word
                continue
            if phrase and wanted == wanted.capitalize():
                continue
            if len(wanted) == 2 and folded in _TWO_ELEMENTS:
                return False
            if _unit_changes(wanted, typed):
                return False
            continue
        if typed not in {typed.lower(), typed.upper()} or folded == "cocl":
            return False
        if {char for char in letters if char.isupper()} & {char.upper() for char in letters if char.islower()}:
            return False  # Aa, BbCc
        if _unit_changes(wanted, typed):
            return False
    return True


def spelling(text: str) -> str:
    """Every letter, space, hyphen and apostrophe of a word, but not the ways of typing them."""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", clean(text))
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", "", text)
    text = " ".join(re.sub(r"[^\w\s'.\-%]", " ", text).split())
    if len(text) > 2 and text[0] == text[-1] == "'":
        text = text[1:-1]
    return re.sub(rf"\s*([{_HAN}])\s*", r"\1", text)


def same_spelling(written: str, word: str) -> bool:
    """For a dictation: "ice cream" is not "icecream", and "don't" is not "dont". Capitals don't decide."""
    return bool(spelling(word)) and spelling(written).casefold() == spelling(word).casefold()


def capitals_missing(written: str, word: str) -> bool:
    """Whether a capital that belongs to the word was written small: "monday"."""
    return any(
        wanted.isupper() and given.islower()
        for wanted, given in zip(spelling(word), spelling(written), strict=False)
    )


def _unit_changes(wanted: str, typed: str) -> bool:
    _, exact = unit_at_start(wanted)
    if not exact or unit_at_start(wanted)[0] != wanted:
        return False
    text, readings = unit_at_start(typed)
    return text == typed and not set(readings) & set(exact) or wanted[0] in "mM"


@dataclass(frozen=True, slots=True)
class _Date:
    before_christ: bool | None
    year: int | None
    month: int | None = None
    day: int | None = None


_MONTH = _pattern(FORMS["months"])
_ERA_BEFORE = r"(?P<bc>b\.?c\.?(?:e\.?)?)"
_YEAR, _MOON, _DAY = (f"[{mark}]" for mark in FORMS["date_marks"].values())
_DATES = [re.compile(pattern) for pattern in (
    rf"(?:(?P<before>{_pattern(FORMS['before_christ'])})|(?P<after>{_pattern(FORMS['anno_domini'])}))?\s*(?P<y>\d{{1,4}})\s*{_YEAR}"
    rf"(?:\s*(?P<m>\d{{1,2}})\s*{_MOON}(?:\s*(?P<d>\d{{1,2}})\s*{_DAY}?)?)?",
    rf"(?P<before>{_pattern(FORMS['before_christ'])})\s*(?P<y>\d{{1,4}})",
    r"(?P<y>\d{3,4})\s*[./-]\s*(?P<m>\d{1,2})(?:\s*[./-]\s*(?P<d>\d{1,2}))?",
    rf"(?P<m>\d{{1,2}})\s*{_MOON}\s*(?P<d>\d{{1,2}})\s*{_DAY}?",
    rf"(?P<y>\d{{1,4}})\s*{_ERA_BEFORE}",
    rf"{_ERA_BEFORE}\s*(?P<y>\d{{1,4}})",
    r"(?P<y>\d{1,4})\s*(?P<after>a\.?d\.?|c\.?e\.?)",
    r"(?P<after>a\.?d\.?)\s*(?P<y>\d{1,4})",
    rf"(?P<name>{_MONTH})\.?\s*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,?\s*(?P<y>\d{{3,4}}))?",
    rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?(?P<name>{_MONTH})\.?(?:\s*,?\s*(?P<y>\d{{3,4}}))?",
    rf"(?P<name>{_MONTH})\.?\s*,?\s*(?P<y>\d{{3,4}})",
)]
_HAN_DATE = re.compile(rf"[{''.join(FORMS['han_digits'])}十]+(?=\s*(?:{_YEAR}|{_MOON}|{_DAY}))")


def _read_date(text: str) -> _Date | None:
    text = _bare(clean(text)).casefold()
    text = _HAN_DATE.sub(lambda match: str(han_integer(match[0]) or match[0]), text)
    for pattern in _DATES:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        parts = match.groupdict()
        month = FORMS["months"][parts["name"]] if parts.get("name") else int(parts["m"]) if parts.get("m") else None
        day = int(parts["d"]) if parts.get("d") else None
        if (month is not None and not 1 <= month <= 12) or (day is not None and not 1 <= day <= 31):
            return None
        era = True if parts.get("before") or parts.get("bc") else False if parts.get("after") else None
        return _Date(era, int(parts["y"]) if parts.get("y") else None, month, day)
    return None


def _compare_dates(reference: str, given: str) -> Comparison | None:
    wanted = _read_date(reference)
    if wanted is None:
        return None
    typed = _read_date(given)
    if typed is None and wanted.month is None and re.fullmatch(r"\d{3,4}", _bare(clean(given))):
        typed = _Date(None, int(_bare(clean(given))))
    if typed is None:
        return None
    for left, right in ((wanted.year, typed.year), (wanted.month, typed.month), (wanted.day, typed.day)):
        if left is not None and right is not None and left != right:
            return DIFFERENT
    if bool(wanted.before_christ) != bool(typed.before_christ):
        return UNSURE if None in (wanted.before_christ, typed.before_christ) else DIFFERENT
    same_detail = (wanted.year is None, wanted.month is None, wanted.day is None) == (
        typed.year is None, typed.month is None, typed.day is None,
    )
    return SAME if same_detail else UNSURE


def _truth(text: str) -> bool | None:
    word = _bare(clean(text)).casefold()
    return True if word in FORMS["true_words"] else False if word in FORMS["false_words"] else None


def _compare_truth(reference: str, given: str) -> Comparison | None:
    wanted, typed = _truth(reference), _truth(given)
    if wanted is None or typed is None:
        return None
    if len(reference.strip()) == len(given.strip()) == 1 and reference.isascii() and given.isascii():
        return None  # N and F are both "false", but also nitrogen and fluorine
    return SAME if wanted == typed else DIFFERENT


_LIST_SPLIT = re.compile(rf"(?i)\s*(?:[,;]|(?:{_pattern(word for word in FORMS['list_words'] if not word.isascii())})|\b(?:or|and)\b)\s*")


def _solutions(text: str) -> tuple[str, list[tuple[str, Quantity]]] | None:
    """Read x=2或x=-3, x1=2, x2=-3 or ±3 as a set of values, and x=2, y=3 as named values."""
    text = _bare(clean(text)).replace("、", ",")
    named = re.fullmatch(r"(?:([^\W\d]\w{0,8})\s*=\s*)?±\s*(.+)", text)
    if named:
        text = f"{named[1] or 'x'}={named[2]}, {named[1] or 'x'}=-{named[2]}"
    parts = [part for part in _LIST_SPLIT.split(text) if part]
    values, names = [], []
    for part in parts:
        name, equals, value = part.rpartition("=")
        if equals and not re.fullmatch(r"\s*[^\W\d_][^\W_]{0,8}\s*", name):
            return None
        try:
            values.append(read_quantity(value))
        except Unreadable:
            return None
        names.append(name.strip())
    if not values:
        return None
    roots = {re.sub(r"\d+$", "", name).casefold() for name in names if name}
    if len(parts) > 1 and not roots and not re.search(rf"(?i)±|\bor\b|{_pattern(FORMS['list_words'][:2])}", text):
        return None  # 1, 2, 3 may be a sequence
    if len(roots) <= 1:
        return next(iter(roots), ""), [("", value) for value in values]
    if len(set(names)) != len(names):
        return None
    return "", sorted(((name.casefold(), value) for name, value in zip(names, values, strict=True)), key=lambda pair: pair[0])


def _compare_solutions(reference: str, given: str) -> Comparison | None:
    wanted, typed = _solutions(reference), _solutions(given)
    if wanted is None or typed is None or (len(wanted[1]) == 1 and len(typed[1]) == 1):
        return None
    if wanted[0] and typed[0] and wanted[0] != typed[0]:
        return UNSURE
    sets = [{(name, value.value, value.units) for name, value in side[1]} for side in (wanted, typed)]
    if sets[0] == sets[1]:
        return SAME
    if [name for name, _ in wanted[1]] != [name for name, _ in typed[1]] and any(name for name, _ in wanted[1]):
        return UNSURE
    return DIFFERENT


_FORMULA = r"(?:[A-Z][a-z]?\d*|\((?:[A-Z][a-z]?\d*)+\)\d*)+(?:\^?\d*[+-])?"
_TERM = re.compile(rf"(\d*)({_FORMULA})")


def _equation(text: str) -> tuple[str, list[list[tuple[int, str]]]] | None:
    """A chemical equation as its terms on both sides, whatever their order and the arrow."""
    sides = re.split(r"(=|→|⇌)", re.sub(r"[↑↓\s]", "", text))
    if len(sides) != 3:
        return None
    terms = []
    for side in (sides[0], sides[2]):
        matches = [_TERM.fullmatch(term) for term in re.split(r"(?<=[\w)])\+(?=[\dA-Z(])", side)]
        if not all(matches):
            return None
        terms.append(sorted((int(match[1] or 1), match[2].replace("^", "")) for match in matches))
    if len(terms[0]) + len(terms[1]) < 3:
        return None
    return "⇌" if sides[1] == "⇌" else "=", terms


def _compare_formulas(reference: str, given: str) -> Comparison | None:
    wanted, typed = _equation(reference), _equation(given)
    if wanted is not None and typed is not None:
        return SAME if wanted == typed else UNSURE
    ion = re.compile(r"[A-Za-z()\d]*[A-Z][A-Za-z()\d]*\^?\d*[+-]")
    if ("^" in reference) != ("^" in given) and ion.fullmatch(reference) and ion.fullmatch(given):
        # SO42- is the usual typed form of SO4^2-, but O2- may be the oxide or the superoxide ion
        plain = reference.replace("^", "")
        if plain == given.replace("^", "") and plain not in {"O2-", "H2+"}:
            return SAME
    return None


def compare_texts(reference: str, given: str, question: Question) -> Comparison:
    """Compare two short answers. Only what is certain is decided; other wording stays open."""
    if len(given) > _LONGEST or len(reference) > _LONGEST:
        return SAME if clean(reference) == clean(given) else UNSURE
    wanted, typed = text_key(reference), text_key(given)
    if wanted == typed:
        return SAME
    if wanted.casefold() == typed.casefold():
        return SAME if _same_but_for_capitals(wanted, typed) else UNSURE
    for compare in (_compare_truth, _compare_dates):
        result = compare(reference, given)
        if result is not None:
            return result
    result = _compare_solutions(reference, given) or _compare_formulas(wanted, typed)
    if result is not None:
        return result
    return _compare_as_numbers(reference, given, question)


def _compare_as_numbers(reference: str, given: str, question: Question) -> Comparison:
    if not re.search(r"\d", clean(reference)):
        wanted_words = clean(reference)
        if not any(char in wanted_words for char in FORMS["han_digits"]) and not wanted_words.isascii():
            return UNSURE
    if re.match(r"0\d", clean(reference)):
        return UNSURE  # 007 is a name, not a number
    try:
        wanted = read_quantity(reference, question.words)
        typed = read_quantity(given, question.words)
    except Unreadable:
        return UNSURE
    if wanted.notation == "words" and (wanted.unit_text or wanted.counted or typed.notation != "words"):
        return UNSURE  # the question may ask for the number in words
    names = [re.match(r"\s*([^\W\d_])[\w ]*=", clean(text)) for text in (reference, given)]
    if all(names) and names[0][1].casefold() != names[1][1].casefold():
        return UNSURE
    result = compare_quantities(typed, wanted, question)
    if result.note == "unit_missing" or (result.note == "unit_unchecked" and typed.unit_text):
        return UNSURE
    if wanted.counted and typed.counted and wanted.counted != typed.counted and result.relation == "same":
        return UNSURE
    return result


# --- marking -----------------------------------------------------------------------------------


def _key(value: str) -> str:
    return clean(value).casefold()


def _options(item: Mapping[str, Any]) -> dict[str, str]:
    options = item.get("options") or []
    pairs = options.items() if isinstance(options, Mapping) else [
        (option["key"], option.get("text", "")) for option in options
    ]
    by_key = {str(key): text for key, text in pairs}
    folded = {_key(key) for key in by_key}
    if len(by_key) < 2 or len(folded) != len(by_key) or "" in folded:
        raise ValueError("A choice item must have distinct nonempty options.")
    return by_key


_OPTION_TALK = re.compile(rf"(?i)^(?:{_pattern([*FORMS['answer_is'], *FORMS['option_words'], *FORMS['labels']])})\s*:?\s*(?=\S)")


def _read_option(value: str, options: Mapping[str, str]) -> str | None:
    by_key = {_key(key): key for key in options}
    text = _key(value)
    if text in by_key:
        return by_key[text]
    for candidate in (_bare(text), _bare(_OPTION_TALK.sub("", _bare(text)))):
        if candidate in by_key:
            return by_key[candidate]
        first = re.match(r"\(?([a-z0-9]{1,2})\)?\s*[.:,)]\s*(.+)", candidate)
        if first and first[1] in by_key and text_key(options[by_key[first[1]]]).casefold() == text_key(first[2]).casefold():
            return by_key[first[1]]
    wording = text_key(value).casefold()
    same = [key for key, text in options.items() if isinstance(text, str) and text and text_key(text).casefold() == wording]
    return same[0] if len(same) == 1 else None


def _read_choice(item: Mapping[str, Any], value: object) -> str | list[str]:
    options = _options(item)
    multiple = item["type"] == "multi"
    if any(isinstance(part, str) and len(part) > _LONGEST and part not in options for part in _parts(value)):
        raise Unreadable("option")
    if isinstance(value, str) and not multiple:
        option = _read_option(value, options)
        if option is None:
            raise Unreadable("option")
        return option
    if isinstance(value, str):
        text = _bare(_OPTION_TALK.sub("", clean(value)))
        parts = [part for part in re.split(r"(?i)[,、;/&+\s]+|(?:和|与|及)|\band\b", text) if part]
        if len(parts) == 1 and all(len(key) == 1 for key in options) and _read_option(parts[0], options) is None:
            parts = list(parts[0])
    elif multiple and isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise Unreadable("option")
    selected = [_read_option(part, options) if isinstance(part, str) else None for part in parts]
    if not selected or None in selected or len(set(selected)) != len(selected):
        raise Unreadable("option")
    return sorted(selected)


def _parts(value: object) -> Iterable[object]:
    return value if isinstance(value, (list, tuple)) else (value,)


def expected_form(item: Mapping[str, Any]) -> dict[str, Any]:
    """What to write, in terms the page can put into words. Never tells more than the question does."""
    kind = {"choice": "option", "multi": "options", "numeric": "number"}.get(str(item.get("type")), "text")
    return {"kind": kind, "unit": question_of(item).asked_unit or None} if kind == "number" else {"kind": kind}


def is_empty(value: object) -> bool:
    return value is None or (isinstance(value, str) and not clean(value)) or (isinstance(value, (list, tuple)) and not value)


def _reference_quantity(item: Mapping[str, Any]) -> Quantity | None:
    try:
        return read_quantity(item.get("answer"), question_of(item).words)
    except Unreadable:
        return None


_MESSAGES = {
    "empty": "Enter an answer.",
    "option": "Select an available option.",
    "calculation": "Enter the result of the calculation as one number.",
    "several": "Enter one number only.",
    "unit": "The unit could not be read. Enter one number with a common unit.",
    "not_a_value": "Enter one number, not a range.",
    "not_number": "Enter a valid numeric answer.",
    "not_readable": "The answer could not be read.",
    "unjudged": "The answer could not be compared with the solution. Try other words.",
}


def invalid_answer(item: Mapping[str, Any], reason: str) -> InvalidAnswer:
    return InvalidAnswer(_MESSAGES.get(reason, _MESSAGES["not_readable"]), reason=reason, expected=expected_form(item))


def read_answer(item: Mapping[str, Any], value: object) -> str | list[str]:
    """The answer as it will be marked, or `InvalidAnswer` if it is empty or cannot be read."""
    if is_empty(value):
        raise invalid_answer(item, "empty")
    kind = item.get("type")
    try:
        if kind in {"choice", "multi"}:
            return _read_choice(item, value)
        if kind == "numeric" and _reference_quantity(item) is not None:
            read_quantity(value, question_of(item).words)
    except Unreadable as problem:
        raise invalid_answer(item, problem.reason) from None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise invalid_answer(item, "not_readable")
    return str(value).strip()


def reading_of(item: Mapping[str, Any], value: object) -> dict[str, Any]:
    """Tell the student while they type whether the answer can be read, and what is expected if not."""
    try:
        read_answer(item, value)
    except InvalidAnswer as problem:
        if problem.reason == "empty":
            return {"status": "empty"}
        return {"status": "unreadable", "reason": problem.reason, "expected": problem.expected}
    except (KeyError, TypeError, ValueError):
        return {"status": "ok"}  # the stored question is broken, not the answer
    return {"status": "ok"}


def _choice_reference(item: Mapping[str, Any]) -> str | list[str]:
    try:
        return _read_choice(item, item.get("answer"))
    except Unreadable as exc:
        raise ValueError("The verified choice answer is invalid.") from exc


def _tolerance(item: Mapping[str, Any]) -> Fraction:
    raw = item.get("tolerance")
    if raw is None or raw == "":
        return Fraction(0)
    try:
        tolerance = read_quantity(raw).value
    except Unreadable:
        tolerance = Fraction(-1)
    if tolerance < 0:
        raise ValueError("The verified numeric answer or tolerance is invalid.")
    return tolerance


def _accepted(item: Mapping[str, Any]) -> list[str]:
    accepted = item.get("accepted") or [item.get("answer")]
    if isinstance(accepted, (list, tuple)):
        accepted = [str(answer) if isinstance(answer, (int, float)) and not isinstance(answer, bool) else answer for answer in accepted]
        if accepted and all(isinstance(answer, str) and answer.strip() for answer in accepted):
            return accepted
    raise ValueError("The verified short answer is missing or invalid.")


def compare_answer(item: Mapping[str, Any], value: object) -> Comparison:
    """Compare a readable answer with the reference of an objective item."""
    kind, question = item.get("type"), question_of(item)
    if kind in {"choice", "multi"}:
        return SAME if _read_choice(item, value) == _choice_reference(item) else DIFFERENT
    if kind == "numeric":
        reference = _reference_quantity(item)
        if reference is not None:
            return compare_quantities(read_quantity(value, question.words), reference, question, _tolerance(item))
        references = [str(item.get("answer") or "")]
        if not references[0].strip():
            raise ValueError("The verified numeric answer or tolerance is invalid.")
    else:
        references = _accepted(item)
    results = [compare_texts(reference, str(value), question) for reference in references]
    for relation in ("same", "unsure"):
        for result in results:
            if result.relation == relation:
                return result
    return DIFFERENT


def grade_objective(item: Mapping[str, Any], value: object, *, dont_know: bool = False) -> dict[str, Any]:
    """Mark an answer by rule. `unjudged` means that a rule cannot decide whether it is right."""
    verify = item.get("verify")
    if not isinstance(verify, Mapping) or verify.get("status") != "verified":
        raise ValueError("Only a verified item may be graded.")
    if item.get("type") not in OBJECTIVE_TYPES:
        raise ValueError("Expected an objective item.")
    result: dict[str, Any] = {"judged_by": "exact", "value": None, "verdict": "dont_know"}
    if dont_know:
        return result
    result["value"] = read_answer(item, value)
    comparison = compare_answer(item, value)
    result["verdict"] = {"same": "correct", "different": "incorrect", "unsure": "unjudged"}[comparison.relation]
    if comparison.note:
        result["note"] = comparison.note
    if item["type"] == "choice" and result["verdict"] == "incorrect":
        distractor = (item.get("distractors") or {}).get(result["value"]) or {}
        result.update(gap=distractor.get("text", ""), prereq_kp=distractor.get("prereq_kp"))
    return result


def is_dont_know(value: object) -> bool:
    return isinstance(value, str) and _bare(clean(value)).casefold() in _DONT_KNOW


def grade_by_rule(item: Mapping[str, Any], value: object, *, dont_know: bool = False) -> dict[str, Any]:
    """Mark an answer by rule where possible; leave open-ended questions (`explain`, `steps`) for `settle`."""
    verify = item.get("verify")
    if not isinstance(verify, Mapping) or verify.get("status") != "verified":
        raise ValueError("Only a verified item may be graded.")
    if dont_know or is_dont_know(value):
        return {"judged_by": "exact", "value": None, "verdict": "dont_know"}
    if item.get("type") in OBJECTIVE_TYPES:
        return grade_objective(item, value)
    if item.get("type") in OPEN_TYPES:
        return {"judged_by": "exact", "value": read_answer(item, value), "verdict": "unjudged"}
    raise ValueError("Expected an objective item.")


def mark_answer(item: Mapping[str, Any], value: object, *, dont_know: bool = False) -> dict[str, Any]:
    """Mark one answer among several. Whatever is wrong with one of them never stops the others."""
    try:
        return grade_by_rule(item, value, dont_know=dont_know)
    except InvalidAnswer as problem:
        if problem.reason == "empty":
            return {"judged_by": "exact", "value": None, "verdict": "skipped"}
        return {
            "judged_by": "exact", "value": value, "verdict": "unreadable",
            "reason": problem.reason, "expected": problem.expected,
        }
    except (KeyError, TypeError, ValueError):
        _LOG.warning("A stored question could not be marked", extra={"item_id": item.get("id")}, exc_info=True)
        return {"judged_by": "exact", "value": value, "verdict": "unjudged", "note": "question_broken"}


def _parse_check(raw: str) -> dict[str, str]:
    nodes = [node for node in parse_blocks(raw) if node.tag == "check"]
    if len(nodes) != 1:
        raise ValueError("Expected exactly one <check>.")
    verdicts, reasons = nodes[0].many("verdict"), nodes[0].many("reason")
    verdict = verdicts[0].text.strip().casefold() if len(verdicts) == 1 else ""
    if verdict not in {"correct", "incorrect", "unclear"}:
        raise ValueError("Expected correct, incorrect or unclear.")
    return {"verdict": verdict, "reason": reasons[0].text.strip()[:300] if reasons else ""}


async def ask_about(gateway: Any, item: Mapping[str, Any], value: object) -> dict[str, str]:
    """Let the checking model compare an answer with the verified reference."""
    question = {"type": item.get("type"), "stem": item.get("stem", "")}
    references = [
        str(answer) for answer in (item.get("accepted") or [item.get("answer")])
        if answer is not None and str(answer).strip()
    ]
    if not references and item.get("type") in OPEN_TYPES:
        for key in ("solution", "rubric"):
            fallback = item.get(key)
            if fallback:
                references.append(fallback if isinstance(fallback, str) else json.dumps(fallback, ensure_ascii=False))
                break
    if not references:
        return {"verdict": "unclear", "reason": ""}
    return await gateway.complete_tagged(
        "checker",
        "analysis/answer_check",
        {
            "item_stem": data_block("question", json.dumps(question, ensure_ascii=False)),
            "reference_answer": data_block("reference", " | ".join(references)),
            "candidate_answer": data_block("student", str(value)[:2000]),
        },
        parse=_parse_check,
        cache=False,
        max_tokens=1024,
    )


async def settle(
    gateway: Any, item: Mapping[str, Any], result: Mapping[str, Any], *, patience: float = 45,
) -> dict[str, Any]:
    """Ask the model about an answer that the rules left open. If it cannot help, nothing is decided."""
    settled = dict(result)
    unchecked = settled.get("note") == "unit_unchecked"
    if settled.get("note") == "question_broken" or (settled.get("verdict") != "unjudged" and not unchecked):
        return settled
    try:
        opinion = await asyncio.wait_for(ask_about(gateway, item, settled.get("value")), patience)
    except (ProviderError, TimeoutError) as problem:
        _LOG.info("An answer stays unjudged: %s", type(problem).__name__)
        return settled
    if opinion["verdict"] == "unclear" or (unchecked and opinion["verdict"] == "correct"):
        return settled
    settled.pop("note", None)
    settled.update(verdict=opinion["verdict"], judged_by="model")
    if opinion["verdict"] == "incorrect":
        settled["gap"] = opinion["reason"]
    return settled


async def grade_answer(
    gateway: Any, item: Mapping[str, Any], value: object, *, dont_know: bool = False, patience: float = 45,
) -> dict[str, Any]:
    """Mark a single answer by rule and, where a rule cannot decide, with the model's opinion."""
    return await settle(gateway, item, grade_by_rule(item, value, dont_know=dont_know), patience=patience)


__all__ = [
    "MARKED", "OBJECTIVE_TYPES", "OPEN_TYPES", "Comparison", "InvalidAnswer", "compare_answer", "compare_texts",
    "expected_form", "grade_answer", "grade_by_rule", "grade_objective", "invalid_answer", "is_dont_know", "is_empty",
    "mark_answer", "question_of", "read_answer", "reading_of", "settle", "text_key",
]
