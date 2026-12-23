from __future__ import annotations

import json
import re
from functools import cache
from typing import Any

from app.core.config import APP_ROOT

_FORMULA = re.compile(r"\$\$(.*?)\$\$|\$([^$\n]+)\$|\\\((.*?)\\\)|\\\[(.*?)\\\]", re.DOTALL)
_CODE = re.compile(r"\x60{3}.*?\x60{3}|\x60[^\x60]*\x60", re.DOTALL)
_MD_LINK = re.compile(r"\[([^\[\]\n]+)\]\((?:https?://|/)[^\s)]+\)")
_BARE_URL = re.compile(r"https?://\S+")
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_COMMAND = re.compile(r"\\[A-Za-z]+")

_TEXT_WRAPPER = re.compile(r"\\(?:text|mathrm|mathbf|mathit|mathsf|operatorname)\{([^{}]*)\}")
_IGNORED_LATEX = re.compile(r"\\(?:left|right|displaystyle|textstyle|quad|qquad|,|;|!|:)\b|\\[,;!]")
_FRAC = re.compile(r"\\(?:d|t)?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}")
_NTH_ROOT = re.compile(r"\\sqrt\s*\[([^\[\]]+)\]\s*\{([^{}]+)\}")
_SQRT_BRACE = re.compile(r"\\sqrt\s*\{([^{}]+)\}")
_SQRT_SIMPLE = re.compile(r"(?:\\sqrt|√)\s*([A-Za-z0-9]+)")
_ABS = re.compile(r"\|([^|]+)\|")
_PERCENT = re.compile(r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*\\?%")
_SIMPLE_RATIO = re.compile(r"(?<![A-Za-z0-9.])(\d+)\s*/\s*(\d+)(?![A-Za-z0-9.])")
_POWER_BRACE = re.compile(r"([A-Za-z0-9\u3400-\u9fff)]+)\s*\^\s*\{([^{}]+)\}")
_POWER_SIMPLE = re.compile(r"([A-Za-z0-9\u3400-\u9fff)]+)\s*\^\s*([+-]?[A-Za-z0-9]+|\\circ|°)")
_SUB_BRACE = re.compile(r"([A-Za-z\u3400-\u9fff]+)\s*_\s*\{([^{}]+)\}")
_SUB_SIMPLE = re.compile(r"([A-Za-z\u3400-\u9fff]+)\s*_\s*([A-Za-z0-9]+)")
_UNARY_MINUS = re.compile(r"(?:^|(?<=[=(<+\-,，\s]))-\s*(?=[A-Za-z0-9\\(\u3400-\u9fff])")
_MATH_TOKEN = re.compile(
    r"\\[A-Za-z]+|[+=<>-]|[αβγδΔθλμπσωΩ×÷±≠≈≤≥∞∵∴→⇒∈∑∫℃°√]"
)
_PRINTABLE_MATH = re.compile(r"[A-Za-z0-9\u3400-\u9fff.,，、()（）？！?!\s]+")

_LINE_BULLET = re.compile(
    r"^(?:\s*(?:[-*•·]+|\d{1,2}(?:\.(?!\d)|[)）、])|[（(]\d{1,2}[)）]|[①②③④⑤⑥⑦⑧⑨⑩])\s*)+"
)
_HEADING_PREFIX = re.compile(r"^\s*#{1,6}\s*")
_BLOCKQUOTE_PREFIX = re.compile(r"^\s*>+\s*")
_BRACKET_TAG = re.compile(r"【\s*([^【】]{1,24}?)\s*】")
_CJK_PAREN = re.compile(r"[（(]\s*([^()（）]*[\u3400-\u9fff][^()（）]*)\s*[）)]")
_RANGE_TILDE = re.compile(r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*[~～]\s*(\d+(?:\.\d+)?)(?![A-Za-z])")
_NUMERIC_STAR = re.compile(r"(?<=\d)\s*\*\s*(?=\d)")
_CJK_SLASH = re.compile(r"(?<=[\u3400-\u9fff])\s*/\s*(?=[\u3400-\u9fff])")
_UNICODE_SYMBOLS = re.compile(r"[αβγδΔθλμπσωΩ×÷±≠≈≤≥∞∵∴→⇒∈∑∫℃°]")
_STIFF_DASH = re.compile(r"(?:——+|—|--+|……+|\.{3,}|。{2,})")
_QUESTION_BLANK = re.compile(r"(?<![A-Za-z0-9_])(?:空格[ \t]*)?(?:_{3,}|＿{3,})(?![A-Za-z0-9_])")
_COMMA_ELLIPSIS = re.compile(r"([,，])\s*(?:\.{3,}|…+)")
_STIFF_COLON = re.compile(r"(?<=[\u3400-\u9fff])\s*[：:]\s*(?=[\u3400-\u9fffA-Za-z0-9])")
_STIFF_SEMICOLON = re.compile(r"(?<=[\u3400-\u9fff])\s*[；;]\s*(?=[\u3400-\u9fff])")
_ASCII_COMMA_AFTER_HAN = re.compile(r"(?<=[\u3400-\u9fff]),\s*")
_ASCII_QMARK_AFTER_HAN = re.compile(r"(?<=[\u3400-\u9fff])\?\s*")
_ASCII_BANG_AFTER_HAN = re.compile(r"(?<=[\u3400-\u9fff])!\s*")
_ASCII_PERIOD_AFTER_HAN = re.compile(r"(?<=[\u3400-\u9fff])\.(?!\d)\s*")
_SPACE_AROUND_CJK_PUNCT = re.compile(r"\s*([，。！？、；：])\s*")
_SPACE_BETWEEN_HAN = re.compile(
    r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff\d])|(?<=\d)\s+(?=[\u3400-\u9fff])"
)
_DUP_COMMAS = re.compile(r"[，、]{2,}")
_DUP_BANG = re.compile(r"[！!]{2,}")
_DUP_QMARK = re.compile(r"[？?]{2,}")
_COMMA_BEFORE_END = re.compile(r"[，、]+([。！？?!])")
_HAN_RUN = re.compile(r"[\u3400-\u9fffA-Za-z0-9]{20,}")


@cache
def speech_terms() -> dict[str, Any]:
    return json.loads((APP_ROOT / "content" / "speech" / "zh-CN.json").read_text(encoding="utf-8"))


def _templates() -> dict[str, str]:
    raw = speech_terms().get("formula_templates", {})
    return raw if isinstance(raw, dict) else {}


def _oralize_math_fragment(source: str, *, depth: int = 0) -> str:
    if depth > 6:
        return source
    terms = speech_terms()
    templates = _templates()
    unary_minus = str(terms.get("unary_minus", ""))
    expr = source.strip()
    if not expr:
        return ""

    for _ in range(4):
        updated = _TEXT_WRAPPER.sub(r"\1", expr)
        if updated == expr:
            break
        expr = updated
    expr = _IGNORED_LATEX.sub(" ", expr)

    for _ in range(4):
        prev = expr
        if "fraction" in templates:
            expr = _FRAC.sub(
                lambda m: templates["fraction"].format(
                    num=_oralize_math_fragment(m[1], depth=depth + 1),
                    den=_oralize_math_fragment(m[2], depth=depth + 1),
                ),
                expr,
            )
        if "nth_root" in templates:
            expr = _NTH_ROOT.sub(
                lambda m: templates["nth_root"].format(
                    deg=_oralize_math_fragment(m[1], depth=depth + 1),
                    rad=_oralize_math_fragment(m[2], depth=depth + 1),
                ),
                expr,
            )
        if "sqrt" in templates:
            expr = _SQRT_BRACE.sub(
                lambda m: templates["sqrt"].format(rad=_oralize_math_fragment(m[1], depth=depth + 1)),
                expr,
            )
        if expr == prev:
            break

    if "sqrt" in templates:
        expr = _SQRT_SIMPLE.sub(
            lambda m: templates["sqrt"].format(rad=_oralize_math_fragment(m[1], depth=depth + 1)),
            expr,
        )
    if "abs" in templates:
        expr = _ABS.sub(
            lambda m: templates["abs"].format(val=_oralize_math_fragment(m[1], depth=depth + 1)),
            expr,
        )
    if "percent" in templates:
        expr = _PERCENT.sub(lambda m: templates["percent"].format(num=m[1]), expr)

    def _render_power(base_raw: str, exp_raw: str) -> str:
        base = _oralize_math_fragment(base_raw, depth=depth + 1)
        clean_exp = exp_raw.strip()
        if clean_exp in {"\\circ", "°"}:
            return f"{base}{terms.get('°', '')}"
        if clean_exp == "2" and "square" in templates:
            return templates["square"].format(base=base)
        if clean_exp == "3" and "cube" in templates:
            return templates["cube"].format(base=base)
        exp = _oralize_math_fragment(clean_exp, depth=depth + 1)
        if "power" in templates:
            return templates["power"].format(base=base, exp=exp)
        return f"{base} {exp}"

    def _render_sub(base_raw: str, sub_raw: str) -> str:
        base = _oralize_math_fragment(base_raw, depth=depth + 1)
        clean_sub = sub_raw.strip()
        if len(clean_sub) == 1 and clean_sub.isascii() and clean_sub.isalnum():
            return f"{base}{clean_sub}"
        sub = _oralize_math_fragment(clean_sub, depth=depth + 1)
        if "subscript" in templates:
            return templates["subscript"].format(base=base, sub=sub)
        return f"{base}{sub}"

    for _ in range(3):
        prev = expr
        expr = _SUB_BRACE.sub(lambda m: _render_sub(m[1], m[2]), expr)
        expr = _SUB_SIMPLE.sub(lambda m: _render_sub(m[1], m[2]), expr)
        expr = _POWER_BRACE.sub(lambda m: _render_power(m[1], m[2]), expr)
        expr = _POWER_SIMPLE.sub(lambda m: _render_power(m[1], m[2]), expr)
        if expr == prev:
            break

    if "fraction" in templates:
        expr = _SIMPLE_RATIO.sub(lambda m: templates["fraction"].format(den=m[2], num=m[1]), expr)
    if unary_minus:
        expr = _UNARY_MINUS.sub(unary_minus, expr)

    expr = _MATH_TOKEN.sub(lambda m: str(terms.get(m[0], m[0])) if isinstance(terms.get(m[0], m[0]), str) else m[0], expr)
    expr = expr.replace("{", "").replace("}", "")
    expr = _SPACE_BETWEEN_HAN.sub("", " ".join(expr.split()))
    return expr


def _read_formula(source: str) -> str:
    spoken = _oralize_math_fragment(source)
    return spoken if spoken and _PRINTABLE_MATH.fullmatch(spoken) else ""


def _normalize_lines(text: str) -> str:
    lines = text.splitlines()
    if len(lines) <= 1:
        line = _HEADING_PREFIX.sub("", text)
        line = _BLOCKQUOTE_PREFIX.sub("", line)
        return _LINE_BULLET.sub("", line)
    cleaned_lines: list[str] = []
    for raw_line in lines:
        line = _HEADING_PREFIX.sub("", raw_line)
        line = _BLOCKQUOTE_PREFIX.sub("", line)
        line = _LINE_BULLET.sub("", line).strip()
        if not line:
            continue
        if cleaned_lines and cleaned_lines[-1][-1] not in ".!?。！？；;，,、:：":
            cleaned_lines[-1] = f"{cleaned_lines[-1]}，"
        cleaned_lines.append(line)
    return " ".join(cleaned_lines)


def _insert_breath_pauses(text: str) -> str:
    connectors = speech_terms().get("breath_connectors", [])
    if not isinstance(connectors, list) or not connectors:
        return text

    def _split_run(match: re.Match[str]) -> str:
        span = match.group(0)
        for conn in connectors:
            if not isinstance(conn, str) or not conn:
                continue
            idx = span.find(conn, 6)
            if idx >= 6 and len(span) - idx >= 6:
                return f"{span[:idx]}，{span[idx:]}"
        return span

    return _HAN_RUN.sub(_split_run, text)


def clean_speech(text: str, *, question: bool = False) -> str:
    terms = speech_terms()
    templates = _templates()
    # A clause that ends with a comma goes on in the next line. Read or heard without it, two clauses run together.
    goes_on = next((mark for mark in "，、,…" if text.rstrip().endswith(mark)), "")

    text = _CODE.sub("", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _BARE_URL.sub("", text)
    text = _FORMULA.sub(lambda match: _read_formula(next(part for part in match.groups() if part is not None)), text)
    text = _TAG.sub("", text)
    if question:
        text = _QUESTION_BLANK.sub(" 空格 ", text)
        text = _COMMA_ELLIPSIS.sub(r"\1", text)
    text = _normalize_lines(text)
    text = _COMMAND.sub(lambda match: str(terms.get(match[0], "")) if isinstance(terms.get(match[0]), str) else "", text)

    if "sqrt" in templates:
        text = _SQRT_SIMPLE.sub(lambda m: templates["sqrt"].format(rad=m[1]), text)
    if "percent" in templates:
        text = _PERCENT.sub(lambda m: templates["percent"].format(num=m[1]), text)
    if "range" in templates:
        text = _RANGE_TILDE.sub(lambda m: templates["range"].format(low=m[1], high=m[2]), text)
    if "slash_or" in templates:
        text = _CJK_SLASH.sub(templates["slash_or"], text)

    text = _UNICODE_SYMBOLS.sub(
        lambda m: str(terms.get(m[0], m[0])) if isinstance(terms.get(m[0]), str) else m[0],
        text,
    )

    text = _BRACKET_TAG.sub(r"\1，", text)
    text = _CJK_PAREN.sub(r"，\1，", text)
    text = _STIFF_DASH.sub("，", text)
    text = _STIFF_COLON.sub("，", text)
    text = _STIFF_SEMICOLON.sub("，", text)

    times_word = str(terms.get("×", ""))
    if times_word:
        text = _NUMERIC_STAR.sub(f" {times_word} ", text)
    text = re.sub(r"[*#_\x60$~]", "", text)
    text = _ASCII_COMMA_AFTER_HAN.sub("，", text)
    text = _ASCII_QMARK_AFTER_HAN.sub("？", text)
    text = _ASCII_BANG_AFTER_HAN.sub("！", text)
    text = _ASCII_PERIOD_AFTER_HAN.sub("。", text)

    text = " ".join(text.split())
    text = _SPACE_AROUND_CJK_PUNCT.sub(r"\1", text)
    text = _SPACE_BETWEEN_HAN.sub("", text)
    text = _insert_breath_pauses(text)

    text = _DUP_COMMAS.sub("，", text)
    text = _DUP_BANG.sub("！", text)
    text = _DUP_QMARK.sub("？", text)
    text = _COMMA_BEFORE_END.sub(r"\1", text)
    text = text.strip("，、").strip()
    return text + goes_on if text and text[-1] not in ",.!?。！？；…" else text
