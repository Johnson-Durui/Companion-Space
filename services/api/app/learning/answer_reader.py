"""Read an answer the way a teacher reads it: by its meaning, not by its typing.

The reader knows the usual ways to write one and the same number, quantity, option or short text.
It does not calculate and it does not guess. What it cannot read is reported together with the
reason, so that the student can be told what is expected and write the answer again.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from itertools import product
from pathlib import Path

FORMS = json.loads(Path(__file__).with_name("answer_forms.json").read_text(encoding="utf-8"))

_LONGEST_NUMBER = 200
_LARGEST_EXPONENT = 400
_HAN = r"\u3400-\u4dbf\u4e00-\u9fff"
_LETTER = "A-Za-z\u0370-\u03ff"

_RAISED_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ"
_RAISED = re.compile(f"[{_RAISED_CHARS}]+")
_RAISED_PLAIN = str.maketrans(_RAISED_CHARS, "0123456789+-=()n")
_LOWERED_CHARS = "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"
_LOWERED_PLAIN = str.maketrans(_LOWERED_CHARS, "0123456789+-=()")
_RAISED_FRACTION = re.compile("([⁰¹²³⁴⁵⁶⁷⁸⁹]+)[⁄/]([₀₁₂₃₄₅₆₇₈₉]+)")
_WHOLE_BEFORE_FRACTION = re.compile(r"(?<=\d)(?=[\u00bc-\u00be\u2150-\u215e]|[⁰¹²³⁴⁵⁶⁷⁸⁹]+⁄)")
_GLYPHS = str.maketrans({
    **dict.fromkeys("‐‑‒–—―−﹣－", "-"),
    **dict.fromkeys("‘’‚‛′´`ʹʼ", "'"),
    **dict.fromkeys("“”„‟″", '"'),
    **dict.fromkeys("⁄∕", "/"),
    **dict.fromkeys("✕✖⨯", "×"),
    **dict.fromkeys("∙⋅•・‧", "·"),
    **dict.fromkeys("º˚", "°"),
    **dict.fromkeys("～〜", "~"),
    **dict.fromkeys("⟶⟹⇒", "→"),
    "∶": ":", "。": ".", "｡": ".",
})
_LATEX_NAMES = {
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓", "pi": "π", "mu": "μ", "Omega": "Ω", "omega": "ω",
    "alpha": "α", "beta": "β", "gamma": "γ", "theta": "θ", "lambda": "λ", "rho": "ρ", "Delta": "Δ", "infty": "∞",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠", "lt": "<", "gt": ">", "approx": "≈",
    "rightarrow": "→", "longrightarrow": "→", "to": "→", "rightleftharpoons": "⇌", "circ": "°", "degree": "°",
    "uparrow": "↑", "downarrow": "↓", "ldots": "...", "dots": "...", "cdots": "...", "cup": "∪", "cap": "∩", "in": "∈",
    "left": "", "right": "", "displaystyle": "", "quad": " ", "qquad": " ",
}
_LATEX_TEXT = re.compile(r"\\(?:text|textbf|mathrm|mathbf|mathit|mathsf|operatorname|ce|rm)\s*\{([^{}]*)\}")
_LATEX_FRACTION = re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_LATEX_ROOT = re.compile(r"\\sqrt\s*\{([^{}]*)\}")
_LATEX_MATH = re.compile(r"\$\$?(?=\S)([^$]*?\S)\$\$?(?!\d)")


class Unreadable(ValueError):
    """The text is not one readable value. `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _from_latex(text: str) -> str:
    text = _LATEX_MATH.sub(r"\1", text)
    if "\\" in text:
        text = re.sub(r"\\[()\[\]]", "", text)
        text = re.sub(r"\\([%$#&_{}])", r"\1", text)
        text = re.sub(r"\\[,;:! ]", " ", text)
        for _ in range(4):
            simpler = _LATEX_TEXT.sub(r"\1", text)
            simpler = re.sub(r"([\^_])\s*\{([^{}]*)\}", r"\1(\2)", simpler)
            simpler = _LATEX_FRACTION.sub(r"(\1)/(\2)", simpler)
            simpler = _LATEX_ROOT.sub(r"√(\1)", simpler)
            if simpler == text:
                break
            text = simpler
        text = re.sub(r"\\([A-Za-z]+)", lambda match: _LATEX_NAMES.get(match[1], match[0]), text)
    text = re.sub(r"([\^_])\s*\{([^{}]*)\}", r"\1(\2)", text)
    return re.sub(r"\^\s*\(?°\)?", "°", text)


def clean(raw: str) -> str:
    """Undo everything that only comes from the keyboard, the font or the formula editor."""
    text = _from_latex(raw)
    text = _RAISED_FRACTION.sub(
        lambda match: f" {match[1].translate(_RAISED_PLAIN)}/{match[2].translate(_LOWERED_PLAIN)}", text,
    )
    text = _WHOLE_BEFORE_FRACTION.sub(" ", text)
    text = _RAISED.sub(lambda match: "^" + match[0].translate(_RAISED_PLAIN), text)
    text = text.translate(_LOWERED_PLAIN).replace("——", "-").translate(_GLYPHS)
    text = unicodedata.normalize("NFKC", text).translate(_GLYPHS)
    text = "".join(char for char in text if unicodedata.category(char) != "Cf")
    text = re.sub(r"\^\(([+-]?\w+[+-]?|\d*[+-])\)", r"^\1", text)
    text = re.sub(rf"(?<![{_LETTER}\d]{{3}})_\(?(\d+)\)?", r"\1", text)
    text = re.sub(r"(?i)\bsqrt\s*(?=[\d(])|根号下?", "√", text)
    text = re.sub(r"√\(([\w.]+)\)", r"√\1", text)
    return " ".join(text.split())


# --- units -------------------------------------------------------------------------------------

Dimensions = tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class Unit:
    dimensions: Dimensions
    factor: Fraction

    def times(self, other: Unit, power: int = 1) -> Unit:
        total = dict(self.dimensions)
        for name, exponent in other.dimensions:
            total[name] = total.get(name, 0) + exponent * power
        kept = tuple(sorted((name, exponent) for name, exponent in total.items() if exponent))
        return Unit(kept, self.factor * other.factor ** power)


NO_UNIT = Unit((), Fraction(1))


def _dimensions(text: str) -> Dimensions:
    pairs = []
    for part in text.split():
        name, _, exponent = part.partition("^")
        pairs.append((name, int(exponent or 1)))
    return tuple(sorted(pairs))


def _unit_table() -> dict[str, tuple[Unit, ...]]:
    prefixes = {name: Fraction(value) for name, value in FORMS["symbol_prefixes"].items()}
    table: dict[str, list[Unit]] = {}

    def add(name: str, unit: Unit) -> None:
        readings = table.setdefault(name, [])
        if unit not in readings:
            readings.append(unit)

    for entry in FORMS["units"]:
        base = Unit(_dimensions(entry["is"]), Fraction(entry.get("times", "1")))
        allowed = entry.get("prefixes", "")
        for symbol in entry.get("symbols", ()):
            add(symbol, base)
            for prefix in allowed:
                add(prefix + symbol, replace(base, factor=base.factor * prefixes[prefix]))
        for word in entry.get("english", ()):
            for form in (word, word + "s"):
                add(form, base)
                for long, prefix in FORMS["english_prefixes"].items():
                    if prefix in allowed:
                        add(long + form, replace(base, factor=base.factor * prefixes[prefix]))
        for word in entry.get("han", ()):
            add(word, base)
            for char, prefix in FORMS["han_prefixes"].items():
                if prefix in allowed:
                    add(char + word, replace(base, factor=base.factor * prefixes[prefix]))
    return {name: tuple(units) for name, units in table.items()}


_UNITS = _unit_table()
_FOLDED_UNITS: dict[str, tuple[Unit, ...]] = {}
for _name, _readings in _UNITS.items():
    _known = _FOLDED_UNITS.get(_name.casefold(), ())
    _FOLDED_UNITS[_name.casefold()] = _known + tuple(unit for unit in _readings if unit not in _known)
_POWERS = FORMS["powers"]
_UNIT_TOKEN = re.compile(
    rf"\s*(?:(?P<per>/|每|per(?![A-Za-z]))|(?P<times>[·*×.])|(?P<open>\()|(?P<close>\))"
    rf"|(?P<power>(?:\^|\*\*)(?:\([+-]?\d\)|[+-]?\d)|[+-]?\d)|(?P<name>°[CF]?(?![A-Za-z])|[A-Za-zμΩ$¥€£]+|['\"]|[{_HAN}]+?(?=每|[^{_HAN}]|$)))",
)


def _named_units(name: str, power: int, loose: bool, joined: bool) -> list[Unit]:
    """Readings of one unit name with its exponent, the literal ones first."""
    found = [NO_UNIT.times(unit, power) for unit in _UNITS.get(name, ())]
    for word, own_power in _POWERS.items():
        if not word.isascii() and name.startswith(word):
            found += _named_units(name[len(word):], own_power * power, loose, joined)
    if loose:
        found += [NO_UNIT.times(unit, power) for unit in _FOLDED_UNITS.get(name.casefold(), ())]
        if joined and name.isascii():
            # "ms^-1" or "kgm/s" without the dot; the exponent belongs to the second symbol
            for cut in range(1, len(name)):
                for left, right in product(_UNITS.get(name[:cut], ()), _UNITS.get(name[cut:], ())):
                    found.append(left.times(right, power))
    return list(dict.fromkeys(found))


@lru_cache(maxsize=4096)
def unit_readings(text: str, loose: bool = False) -> tuple[Unit, ...]:
    """All readings of a unit such as `m/s`, `J/(kg·K)` or `km per hour`, the literal one first."""
    tokens: list[tuple[str, str]] = []
    position = 0
    text = text.strip()
    while position < len(text):
        match = _UNIT_TOKEN.match(text, position)
        if match is None or not match.lastgroup:
            return ()
        tokens.append((match.lastgroup, match[match.lastgroup]))
        position = match.end()
    if not tokens or len(tokens) > 16:
        return ()
    readings, rest = _read_product(tokens, 0, loose)
    if rest != len(tokens):
        return ()
    return tuple(dict.fromkeys(readings))[:16]


def _read_product(tokens: list[tuple[str, str]], start: int, loose: bool) -> tuple[list[Unit], int]:
    # Each reading keeps the literal value and the one where a slash covers all that follows,
    # because "J/kg·K" is commonly written for "J/(kg·K)".
    readings: list[tuple[Unit, Unit]] = [(NO_UNIT, NO_UNIT)]
    position, below, seen_slash, found, joined = start, False, False, False, True
    pending = 1
    while position < len(tokens):
        kind, value = tokens[position]
        if kind == "per":
            if below:
                return [], position
            below, seen_slash, joined = True, True, True
            position += 1
            continue
        if kind == "times":
            if not found or below:
                return [], position
            position, joined = position + 1, True
            continue
        if kind == "close":
            break
        if kind == "power":
            return [], position
        if kind == "open":
            if not joined:
                return [], position  # 克(g) names one unit twice
            inner, position = _read_product(tokens, position + 1, loose)
            if not inner or position >= len(tokens) or tokens[position][0] != "close":
                return [], position
            position += 1
        elif value.casefold() in _POWERS:
            pending, position = _POWERS[value.casefold()], position + 1
            continue
        else:
            position += 1
            power = pending
            following = tokens[position] if position < len(tokens) else ("", "")
            if following[0] == "power":
                power *= int(re.sub(r"[^\d-]", "", following[1]))
                position += 1
            elif following[1].casefold() in FORMS["powers_after"]:
                power *= FORMS["powers_after"][following[1].casefold()]
                position += 1
            inner = _named_units(value, power, loose, joined=len(tokens) > 1)
            if not inner:
                return [], position
        pending, found = 1, True
        literal_sign = -1 if below else 1
        grouped_sign = -1 if seen_slash else 1
        readings = [
            (literal.times(unit, literal_sign), grouped.times(unit, grouped_sign))
            for literal, grouped in readings for unit in inner
        ][:16]
        below, joined = False, False
    if not found or joined or pending != 1:
        return [], position
    return [pair[0] for pair in readings] + [pair[1] for pair in readings], position


def unit_at_start(text: str) -> tuple[str, tuple[Unit, ...]]:
    """The longest unit at the start of a text, for example in "km/h is the speed"."""
    text = text[:28]
    for end in range(len(text), 0, -1):
        if text[end - 1].isspace() or (
            end < len(text) and re.fullmatch(rf"[{_LETTER}][{_LETTER}\d]|[\d^-]\d", text[end - 1:end + 1])
        ):
            continue
        readings = unit_readings(text[:end])
        if readings:
            return text[:end].strip(), readings
    return "", ()


def units_like(unit: Unit) -> list[Unit]:
    """Every single unit of the same kind, to find out which scale a bare number may have."""
    return [other for readings in _UNITS.values() for other in readings if other.dimensions == unit.dimensions]


# --- numbers -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Quantity:
    value: Fraction
    notation: str  # integer, decimal, fraction, mixed, percent, scientific, scaled (3万) or words
    step: Fraction | None = None  # worth of the last written digit; None for an exact fraction
    digits: int = 0  # significant digits as written
    reduced: bool = True
    about: bool = False
    unit_text: str = ""
    units: tuple[Unit, ...] = ()
    loose_units: tuple[Unit, ...] = ()
    counted: str = ""  # "个苹果" or "apples": something counted instead of a unit

    @property
    def terminates(self) -> bool:
        rest = self.value.denominator
        for prime in (2, 5):
            while rest % prime == 0:
                rest //= prime
        return rest == 1


_DECIMAL = r"(?:\d+(?:\.\d*)?|\.\d+)"
_TIMES_TEN = r"\s*[×xX*·]\s*10\s*(?:\^|\*\*)\s*\(?([+-]?\d{1,4})\)?"
_SCIENTIFIC = re.compile(rf"({_DECIMAL})(?:[eE]([+-]?\d{{1,4}})|{_TIMES_TEN})")
_POWER_OF_TEN = re.compile(r"(?<!\d)10\s*(?:\^|\*\*)\s*\(?([+-]?\d{1,4})\)?")
_MIXED = re.compile(r"(\d+)(?:\s+|\s*又\s*)\(?(\d+)\)?\s*/\s*\(?(\d+)\)?")
_MIXED_HAN = re.compile(r"(\d+)\s*又\s*(\d+)\s*分之\s*(\d+)")
_FRACTION = re.compile(rf"\(?([+-]?{_DECIMAL})\)?\s*/\s*\(?([+-]?{_DECIMAL})\)?")
_FRACTION_HAN = re.compile(rf"(\d+)\s*分之\s*({_DECIMAL})")
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])|\d{1,3}(?: \d{3})+(?:\.\d+)?(?! ?\d)")
_PLAIN = re.compile(rf"{_DECIMAL}(?:\.\.\.)?")
_HAN_DIGITS = FORMS["han_digits"]
_HAN_DIGIT_CHARS = "".join(_HAN_DIGITS)
_PLACE = FORMS["han_places"]
_HAN_NUMBER = re.compile(rf"[{_HAN_DIGIT_CHARS}{_PLACE['all']}]+(?:{_PLACE['point']}[{_HAN_DIGIT_CHARS}]+)?")
_HAN_SECTION = re.compile(
    rf"(?:([{_HAN_DIGIT_CHARS}]){_PLACE['thousand']})?(?:{_PLACE['zero']}?([{_HAN_DIGIT_CHARS}]){_PLACE['hundred']})?"
    rf"(?:{_PLACE['zero']}?([{_HAN_DIGIT_CHARS}])?({_PLACE['ten']}))?({_PLACE['zero']}?)([{_HAN_DIGIT_CHARS}])?",
)
_MAGNITUDES = {word: int(value) for word, value in FORMS["magnitudes"].items()}
_ENGLISH_ONES = FORMS["english_numbers"]
_ENGLISH_SCALES = FORMS["english_scales"]
_ENGLISH_PARTS = FORMS["english_parts"]


def _exponent(text: str) -> int:
    value = int(text)
    if abs(value) > _LARGEST_EXPONENT:
        raise Unreadable("not_number")
    return value


def _decimal(text: str, exponent: int = 0, notation: str = "") -> Quantity:
    text = text.replace(",", "").replace(" ", "")
    whole, _, part = text.partition(".")
    significant = (whole + part).lstrip("0")
    return Quantity(
        Fraction(text if text != "." else "0") * Fraction(10) ** exponent,
        notation or ("decimal" if part else "integer"),
        step=Fraction(10) ** (exponent - len(part)),
        digits=len(significant),
    )


def _fraction(numerator: str, denominator: str, whole: str = "0", notation: str = "fraction") -> Quantity:
    top, bottom = Fraction(numerator), Fraction(denominator)
    if not bottom:
        raise Unreadable("not_number")
    plain = top.denominator == bottom.denominator == 1
    reduced = plain and bottom > 0 and Fraction(top, bottom).denominator == bottom and (whole == "0" or top < bottom)
    return Quantity(Fraction(whole) + top / bottom, notation, reduced=reduced)


def han_integer(text: str) -> int | None:
    """Read a number in Chinese characters, or the digit by digit form of a year."""
    if not text:
        return None
    if all(char in _HAN_DIGITS for char in text):
        return int("".join(str(_HAN_DIGITS[char]) for char in text))
    for word, size in (("亿", 10**8), ("万", 10**4)):
        head, found, tail = text.rpartition(word)
        if found:
            above = han_integer(head)
            below = han_integer(tail.lstrip("零")) if tail else 0
            if above is None or below is None:
                return None
            if len(tail) == 1:  # 三万五
                below *= size // 10
            return above * size + below
    match = _HAN_SECTION.fullmatch(text)
    if match is None:
        return None
    thousands, hundreds, tens, ten, zero, ones = match.groups()
    value = 1000 * _HAN_DIGITS.get(thousands, 0) + 100 * _HAN_DIGITS.get(hundreds, 0)
    value += 10 * _HAN_DIGITS.get(tens, 1) if ten else 0
    if ones:
        shortened = not ten and not zero and (hundreds or thousands)  # 一百二 is 120
        value += _HAN_DIGITS[ones] * ((10 if hundreds else 100) if shortened else 1)
    return value


def _han_value(text: str) -> Fraction | None:
    whole, _, part = text.partition("点")
    value = han_integer(whole)
    if value is None:
        return None
    digits = "".join(str(_HAN_DIGITS[char]) for char in part)
    return Fraction(f"{value}.{digits}") if digits else Fraction(value)


def _take_han(text: str) -> tuple[Quantity, str] | None:
    match = _HAN_NUMBER.match(text)
    if match is None:
        return None
    rest = text[match.end():]
    if rest.startswith("分之"):
        below = {"百": Fraction(100), "千": Fraction(1000), "万": Fraction(10000)}.get(match[0]) or _han_value(match[0])
        above = _HAN_NUMBER.match(rest, 2)
        if above is None or not below:
            return None
        top = _han_value(above[0])
        if top is None:
            return None
        rest = rest[above.end():]
        if below in (100, 1000):
            return Quantity(top / below, "percent"), rest
        return Quantity(top / below, "words", reduced=(top / below).denominator == below), rest
    if rest.startswith("又"):
        part = _take_han(rest[1:])
        whole = _han_value(match[0])
        if part and whole is not None and part[0].notation == "words":
            return replace(part[0], value=whole + part[0].value), part[1]
    value = _han_value(match[0])
    if value is None:
        return None
    return Quantity(value, "words", step=Fraction(1), digits=len(str(value))), rest


def _take_english(text: str) -> tuple[Quantity, str] | None:
    words = re.match(r"(?i)[a-z]+(?:(?:\s+|-)[a-z]+)*", text)
    if words is None:
        return None
    total = section = Fraction(0)
    used = end = 0
    part: Fraction | None = None
    expect_and = False
    for match in re.finditer(r"[a-z]+", words[0].casefold()):
        word = match[0]
        if word in {"a", "an"} and re.match(rf"\s+(?:{'|'.join([*_ENGLISH_SCALES, *_ENGLISH_PARTS])})\b", words[0].casefold()[match.end():]):
            section += 1
        elif word == "and" and used:
            expect_and = True
            continue
        elif word in _ENGLISH_ONES:
            section += _ENGLISH_ONES[word]
        elif word in _ENGLISH_SCALES and used:
            scale = _ENGLISH_SCALES[word]
            if scale == 100:
                section *= 100
            else:
                total, section = total + section * scale, Fraction(0)
        elif word in _ENGLISH_PARTS:
            if expect_and and total + section:
                # one and a half
                whole = total + section - 1
                part = whole + Fraction(1, _ENGLISH_PARTS[word])
            else:
                part = ((total + section) or 1) / Fraction(_ENGLISH_PARTS[word])
            end, used = match.end(), used + 1
            break
        elif word == "point" and used:
            digits = re.match(r"(?:\s+(?:zero|one|two|three|four|five|six|seven|eight|nine)\b)+", words[0].casefold()[match.end():])
            if digits is None:
                break
            decimals = "".join(str(_ENGLISH_ONES[digit]) for digit in digits[0].split())
            part = total + section + Fraction(f"0.{decimals}")
            end, used = match.end() + digits.end(), used + 1
            break
        else:
            break
        end, used = match.end(), used + 1
    if not used:
        return None
    value = part if part is not None else total + section
    return Quantity(value, "words", step=Fraction(1) if part is None else None, digits=len(str(value))), text[end:]


def _take_number(text: str) -> tuple[Quantity, str] | None:
    """Read the number at the start of an already cleaned text and return the rest."""
    if match := _SCIENTIFIC.match(text):
        exponent = _exponent(match[2] or match[3])
        number = _decimal(match[1], exponent, "scientific")
        mantissa = Fraction(match[1])
        return replace(number, reduced=1 <= mantissa < 10), text[match.end():]
    if match := _POWER_OF_TEN.match(text):
        exponent = _exponent(match[1])
        return Quantity(Fraction(10) ** exponent, "scientific", digits=1), text[match.end():]
    if match := _MIXED_HAN.match(text):
        return _fraction(match[3], match[2], match[1], "mixed"), text[match.end():]
    if match := _MIXED.match(text):
        return _fraction(match[2], match[3], match[1], "mixed"), text[match.end():]
    if match := _FRACTION_HAN.match(text):
        if match[1] in {"100", "1000"}:
            return Quantity(Fraction(match[2]) / int(match[1]), "percent"), text[match.end():]
        return _fraction(match[2], match[1]), text[match.end():]
    if match := _FRACTION.match(text):
        return _fraction(match[1], match[2]), text[match.end():]
    if match := _GROUPED.match(text):
        return _decimal(match[0]), text[match.end():]
    if match := _PLAIN.match(text):
        written = match[0].removesuffix("...")
        return replace(_decimal(written), about=match[0] != written), text[match.end():]
    return _take_han(text) or _take_english(text)


_PERCENT_WORDS = tuple(FORMS["percent_words"])


def _take_scale(number: Quantity, rest: str) -> tuple[Quantity, str]:
    """Percent signs and magnitudes such as 万 or million belong to the number."""
    tail = rest.lstrip()
    for sign, size in (("%", 100), ("‰", 1000), *((word, 100) for word in _PERCENT_WORDS)):
        if tail.casefold().startswith(sign):
            step = number.step / size if number.step else None
            return replace(number, value=number.value / size, step=step, notation="percent"), tail[len(sign):]
    if number.notation in {"integer", "decimal", "words"} and tail and not unit_readings(tail.strip(" .")):
        for word, size in _MAGNITUDES.items():
            if tail.casefold().startswith(word) and not (word.isascii() and tail[len(word):len(word) + 1].isalpha()):
                step = number.step * size if number.step else None
                return replace(number, value=number.value * size, step=step, notation="scaled"), tail[len(word):]
    return number, rest


def _name_like(text: str) -> bool:
    """A name on the left of an equals sign: x, v1, F_max, P(A), sin30°, ∠A, 速度."""
    return bool(re.fullmatch(
        rf"[∠△Δ]?[{_LETTER}{_HAN}][{_LETTER}{_HAN} ]{{0,24}}\d{{0,3}}'?(?:_\w{{1,8}})?(?:\([^()]{{0,20}}\))?"
        r"|(?:sin|cos|tan|cot|log|ln|lg)\s*\d*\s*\(?[^=]{1,16}\)?",
        text,
    ))


def _strip_talk(text: str) -> tuple[str, bool]:
    """Drop "x =", "the answer is", "about", quotes and full stops around a value."""
    about = False
    while True:
        before = text
        text = text.strip(" ,;:?\"").removesuffix(".").strip()
        lowered = text.casefold()
        for word in FORMS["about_before"]:
            if lowered.startswith(word) and not (word[-1:].isalpha() and word.isascii() and lowered[len(word):len(word) + 1].isalpha()):
                text, about = text[len(word):], True
                break
        else:
            for word in FORMS["about_after"]:
                if lowered.endswith(word) and len(text) > len(word):
                    text, about = text[:-len(word)], True
                    break
            else:
                for word in FORMS["labels"]:
                    after = lowered[len(word):len(word) + 1]
                    if lowered.startswith(word) and len(text) > len(word) and not (word.isascii() and after.isalnum()):
                        text = text[len(word):]
                        break
        if re.fullmatch(r"\(([^()]|\([^()]*\))*\)", text):
            text = text[1:-1]
        if text == before:
            return text, about


def _why_not(text: str) -> str:
    if re.search(r"[<>≤≥≠±∓∈∪∩]", text):
        return "not_a_value"
    if not re.search(r"\d|[π√]", text) and _take_han(text) is None:
        return "not_number"
    if re.search(r"[√π^+*×÷!]|\d\s*[-/(]\s*\d|\d[a-z]?\s*=|[a-z]\s*[-+*/^]", text):
        return "calculation"
    if len(re.findall(rf"{_DECIMAL}", text)) > 1:
        return "several"
    return "not_number"


def _read_unit(number: Quantity, rest: str, context: str) -> Quantity:
    rest = rest.strip().removesuffix(".").strip()
    if re.fullmatch(r"\(.*\)|\[.*\]", rest):
        rest = rest[1:-1].strip()
    if not rest:
        return number
    exact = unit_readings(rest)
    loose = tuple(unit for unit in unit_readings(rest, loose=True) if unit not in exact)
    counter = _counted(rest, context)
    if exact or loose:
        return replace(number, unit_text=rest, units=exact, loose_units=loose, counted=rest if counter else "")
    if counter:
        return replace(number, counted=rest)
    raise Unreadable("unit" if re.match(rf"[{_LETTER}{_HAN}°$¥€£]", rest) and not re.search(r"\d", rest) else _why_not(f"1 {rest}"))


def _counted(text: str, context: str) -> bool:
    """True for a counting word or for a thing that the question itself is about."""
    word = text.casefold()
    for counter in FORMS["counters"]:
        if word == counter:
            return True
        if not counter.isascii() and word.startswith(counter) and word[len(counter):] in context:
            return True
    if not re.fullmatch(rf"[{_LETTER}{_HAN} -]{{1,40}}", word):
        return False
    if not word.isascii():
        return word in context
    return all(
        re.search(rf"(?<![a-z]){re.escape(re.sub(r'(?:es|s)$', '', part) or part)}", context) for part in word.split()
    )


def _take_half(text: str) -> tuple[Quantity, str] | None:
    """Half an hour and four and a half hours, as they are written in Chinese."""
    half = Fraction(1, 2)
    if text.startswith("半"):
        return Quantity(half, "words"), text[1:].removeprefix("个")
    if "半" not in text:
        return None
    taken = _take_number(text)
    if taken is None or taken[0].value.denominator != 1:
        return None
    number, rest = taken
    if rest.startswith("个半"):
        return replace(number, value=number.value + half, step=None), rest[2:]
    if rest.endswith("半") and unit_readings(rest[:-1]):
        return replace(number, value=number.value + half, step=None), rest[:-1]
    return None


def _take_quantity(text: str, context: str) -> Quantity:
    sign = 1
    for word in FORMS["negative"]:
        if text.casefold().startswith(word):
            text, sign = text[len(word):].lstrip(), -1
            break
    else:
        if match := re.match(r"[+-]\s*(?=[\d.(¥$€£])", text):
            text, sign = text[match.end():], -1 if match[0][0] == "-" else 1
            if re.fullmatch(r"\([^()]*\)", text):
                text = text[1:-1]
    for symbol, name in FORMS["currency"].items():
        if text.startswith(symbol) and len(text) > len(symbol):
            text = f"{text[len(symbol):]} {name}".strip()
            break
    taken = _take_half(text) or _take_number(text)
    if taken is None:
        raise Unreadable(_why_not(text))
    number, rest = _take_scale(*taken)
    if sign < 0:
        number = replace(number, value=-number.value)
    if re.match(r"\s*(?:[\d.,:^+*×÷!=√π-]|/\s*\d)", rest):
        raise Unreadable(_why_not(text))
    return _compound(number, rest, context) or _read_unit(number, rest, context)


_NEXT_PART = re.compile(rf"\s*([{_LETTER}{_HAN}°'\"]+)\s*(?=[\d{_HAN_DIGIT_CHARS}十])")


def _compound(first: Quantity, rest: str, context: str) -> Quantity | None:
    """Add up 1 h 30 min or 5 ft 3 in: the same kind of unit, each smaller than the one before."""
    match = _NEXT_PART.match(rest)
    if match is None or first.notation not in {"integer", "words"}:
        return None
    try:
        tail = _take_quantity(rest[match.end():], context)
    except Unreadable:
        return None
    for large, small in product(unit_readings(match[1]), tail.units):
        if large.dimensions == small.dimensions and small.factor < large.factor and tail.value >= 0:
            share = tail.value * small.factor / large.factor
            if share >= 1:
                continue
            value = first.value + share if first.value >= 0 else first.value - share
            return Quantity(value, "mixed", unit_text=match[1], units=(large,))
    return None


_SEPARATOR = re.compile(r"[,、;]|或|和|与|\bor\b|\band\b")


def read_quantity(raw: object, context: str = "") -> Quantity:
    """Read one number, with its unit if there is one, or raise `Unreadable` with the reason."""
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        raise Unreadable("not_number")
    if isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")):
            raise Unreadable("not_number")
        raw = format(Decimal(repr(raw)), "f")
        raw = raw.rstrip("0").rstrip(".") if "." in raw else raw
    text = clean(str(raw))
    if not text:
        raise Unreadable("empty")
    if len(text) > _LONGEST_NUMBER:
        raise Unreadable("not_number")
    text, about = _strip_talk(text)
    if re.search(r"[<>≤≥≠±∓∈∪∩]", text):
        raise Unreadable("not_a_value")
    if re.search(r"[=≈]", text):
        if text.count("=") > 1 and _SEPARATOR.search(_GROUPED.sub("", text)):
            raise Unreadable("several")
        about = about or "≈" in text
        text = _right_side([part.strip() for part in re.split(r"[=≈]", text)])
        text, more = _strip_talk(text)
        about = about or more
    if not text:
        raise Unreadable("not_number")
    context = context.casefold()
    quantity = _take_quantity(text, context)
    return replace(quantity, about=about or quantity.about)


def _right_side(parts: list[str]) -> str:
    if not parts[0]:
        parts = parts[1:]
    if not parts or not parts[-1]:
        raise Unreadable("not_number")
    if len(parts) == 1:
        return parts[0]
    first = parts[0]
    if _name_like(first) or re.fullmatch(r"[\d\s.,+*×÷/()^%·-]+", first):
        return parts[-1]
    if len(parts) == 2 and _name_like(parts[1]):
        return first
    try:
        _take_quantity(first, "")
    except Unreadable:
        raise Unreadable("calculation") from None
    return parts[-1]


def quantities_in(text: str) -> list[Quantity]:
    """The numbers that a question mentions, with their units."""
    text = clean(text)
    found = []
    for match in re.finditer(rf"(?<![\d.{_LETTER}])[+-]?{_DECIMAL}|(?<![{_HAN_DIGIT_CHARS}十])[{_HAN_DIGIT_CHARS}]+分之[{_HAN_DIGIT_CHARS}]+", text):
        if found and match.start() < found[-1][1]:
            continue
        try:
            sign = match[0][0] == "-"
            start = match.start() + (match[0][0] in "+-")
            taken = _take_number(text[start:])
            if taken is None:
                continue
            number, rest = _take_scale(*taken)
        except Unreadable:
            continue
        unit_text, units = unit_at_start(rest)
        end = len(text) - len(rest) + (len(rest) - len(rest.lstrip()) + len(unit_text) if unit_text else 0)
        value = -number.value if sign else number.value
        found.append((replace(number, value=value, unit_text=unit_text, units=units), end))
    return [quantity for quantity, _ in found]


def contains_any(text: str, words: Iterable[str]) -> bool:
    lowered = text.casefold()
    return any(word in lowered for word in words)
