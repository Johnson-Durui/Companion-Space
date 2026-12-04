from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.analysis.course_analysis import segment_with_cache
from app.analysis.explicit_exam import parse_explicit_exam
from app.analysis.model_analysis import map_exam_items

_REPO = Path(__file__).resolve().parents[3]


def _page(text: str, number: int = 1) -> dict:
    return {"page_no": number, "markdown": text}


class _Gateway:
    def __init__(self, *, offline: bool = True, output: str | None = None) -> None:
        self.registry = SimpleNamespace(offline=offline)
        self.output = output
        self.calls = []

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **options):
        self.calls.append((role, prompt_name, variables, options))
        assert self.output is not None
        return parse(self.output)


class _Cache:
    def __init__(self) -> None:
        self.writes = []

    def get_cached_segments(self, key):
        return None

    def put_cached_segments(self, key, packet):
        self.writes.append((key, packet))


def test_local_original_exam_bypasses_old_model_segmentation_and_keeps_checker_pending():
    source = _REPO / "content/sample-course/representative/cet4/校园活动听力练习.md"
    text = source.read_text(encoding="utf8")
    gateway = _Gateway()

    class UnusedCache:
        def __getattr__(self, key):
            raise AssertionError(f"Explicit questions must use their input pages, not {key}")

    result, hit = asyncio.run(segment_with_cache(
        UnusedCache(), gateway, course_id="course", material={"id": "m", "year": 2025},
        pages=[_page(text)],
    ))
    assert hit is False and not gateway.calls
    assert result["paper"]["name"] == "校园活动听力练习"
    assert result["paper"]["year"] == 2025
    assert [item["no"] for item in result["items"]] == ["1", "2"]
    assert [item["answer"] for item in result["items"]] == ["B", "A"]
    for item in result["items"]:
        assert item["stem"] in text
        assert item["solution"] in text
        assert len(item["options"]) == 4
        assert all(f"{key}. {value}" in text for key, value in item["options"].items())
        assert item["answer_status"] == "unverified"
        assert item["page_refs"] == [{"material_id": "m", "page_no": 1}]


def test_cross_page_question_and_inline_chinese_heading_preserve_source_fields():
    parsed = parse_explicit_exam([
        _page("# 工程基础\n\n## 第 ３ 题：请选择匹配的量。\n\n题干中的表达式为 $x^2-4$。\n\nA． 选项一", 4),
        _page("<!-- page: 5 -->\nB、 选项二\nC) 选项三\n\n答案：Ａ、Ｃ\n解析：原说明。\n\n## 练习四\n\n请填写结果。\n答案：－2.5", 5),
    ])
    assert parsed is not None
    title, [choice, numeric] = parsed
    assert title == "工程基础"
    assert choice == {
        "no": "３", "type": "multi", "stem": "请选择匹配的量。\n\n题干中的表达式为 $x^2-4$。",
        "options": {"A": "选项一", "B": "选项二", "C": "选项三"},
        "answer": "Ａ、Ｃ", "solution": "原说明。", "pages": [4, 5],
    }
    assert numeric["type"] == "numeric"
    assert numeric["no"] == "四" and numeric["answer"] == "－2.5"


def test_open_question_keeps_reference_criteria_out_of_public_stem():
    _, [question] = parse_explicit_exam([_page(
        "## Question 7: Describe a process.\n\nGive two examples.\n\n"
        "Reference points for practice: Explain how timing affects the process."
    )])
    assert question["stem"] == "Describe a process.\n\nGive two examples."
    assert question["answer"] is None
    assert question["solution"] == "Explain how timing affects the process."
    assert question["type"] == "essay"


@pytest.mark.parametrize("text", [
    "## Question 1\nQuestion text\n\n## Question １\nAnother question",
    "## Question 1\nQuestion text\n\n## Answer Key\n1. B",
    "## Question 1\nExplanation context\n(a) First question\n(b) Second question",
    "## Question 1\nQuestion text\n\nA. First\nC. Not second",
    "## Question 1\nQuestion text\n\n### Part A\nAnother question",
    "Source excerpt used by the questions.\n\n## Question 1\nQuestion text",
    "Question 1\nNo Markdown heading",
])
def test_ambiguous_markdown_defers_the_whole_document(text):
    assert parse_explicit_exam([_page(text)]) is None


@pytest.mark.parametrize("offline,text", [(False, "## Question 1\nOriginal"), (True, "Unmarked source")])
def test_online_and_ambiguous_offline_exams_use_existing_model_and_cache(offline, text):
    gateway = _Gateway(offline=offline, output=(
        "<paper><name>Example</name></paper>"
        "<item><no>1</no><type>short</type><stem>Original</stem><pages>1</pages></item>"
    ))
    cache = _Cache()
    result, hit = asyncio.run(segment_with_cache(
        cache, gateway, course_id="course", material={"id": "m"}, pages=[_page(text)],
    ))
    assert not hit and len(cache.writes) == 1
    assert gateway.calls[0][1] == "analysis/exam_segment"
    assert result["items"][0]["stem"] == "Original"


def test_local_item_map_grammar_uses_only_the_real_item_and_knowledge_keys():
    gateway = _Gateway(output="<map><item>i0</item><kp>k1</kp></map><map><item>i1</item></map>")
    items = [{"id": str(i), "stem": f"Question {i}", "type": "short"} for i in range(2)]
    points = [{"id": str(i), "name": f"Topic {i}"} for i in range(2)]
    result = asyncio.run(map_exam_items(gateway, course_id="course", items=items, knowledge_points=points))
    assert [item["kp_ids"] for item in result["items"]] == [["1"], []]
    variant = gateway.calls[0][3]["local_variant"]
    assert variant.grammar.startswith('root ::= "</think>" ws map-i0 ws map-i1 ws\n')
    assert '("k0" | "k1")' in variant.grammar
    with pytest.raises(ValueError, match="unknown key"):
        variant.parse("<map><item>i0</item><kp>k9</kp></map>")
