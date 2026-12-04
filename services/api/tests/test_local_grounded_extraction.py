from __future__ import annotations

import asyncio

import pytest

from app.analysis.item_verifier import ItemVerifier
from app.analysis.model_analysis import check_summary_support, extract_knowledge_points
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.presets import RoleAssignment
from app.llm.tagged_grammar import (
    LLAMA_CPP_NON_REASONING,
    LLAMA_CPP_QWEN,
    LOCAL_TAGGED_OUTPUT_PARAM,
    choice_mapping_grammar,
)
from app.providers.base import StreamChunk
from app.services import provider_registry
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import VaultService
from fakes.fake_llm import Script, ScriptedProvider


def _selection(name: str, key: str = "s1") -> str:
    return (
        f"<kp><name>{name}</name><kind>fact</kind><importance>core</importance>"
        f"<difficulty>1</difficulty><source>{key}</source></kp>"
    )


def _setup(isolated_settings, monkeypatch, adapter, *, offline, use_grounding):
    repository = SQLiteRepository(isolated_settings)
    vault = VaultService(isolated_settings, repository)
    vault.bootstrap()
    registry = ProviderRegistryService(repository, vault, offline=offline)
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_args, **_kwargs: adapter)
    connection = registry.save_connection(
        provider="lm-studio", label="Local model", base_url="http://127.0.0.1:11439/v1",
    )
    registry.set_roles({"analysis": RoleAssignment(
        connection_id=connection["id"], model="qwen3:4b",
        params={LOCAL_TAGGED_OUTPUT_PARAM: LLAMA_CPP_QWEN} if use_grounding else {},
    )})
    return LLMGateway(registry), connection["id"]


def _extract(gateway):
    return extract_knowledge_points(
        gateway=gateway, course_id="c0", material={"id": "source-A"}, section={"id": "unit0"},
        pages=[{"page_no": 7, "markdown": "# Lesson\r\n\r\nCompare a<b. Meet at a quarter past two."}],
    )


def test_local_variant_checks_original_source_and_preserves_plain_probe(isolated_settings, monkeypatch):
    provider = ScriptedProvider(
        Script((StreamChunk(text="ready", finish_reason="stop"),)),
        Script((StreamChunk(text=_selection("a quarter past two", "s2"), finish_reason="stop"),)),
        Script((StreamChunk(text=_selection("a quarter past two"), finish_reason="stop"),)),
    )
    gateway, connection_id = _setup(
        isolated_settings, monkeypatch, provider, offline=True, use_grounding=True,
    )

    async def exercise():
        probes = await gateway.test_connection(connection_id)
        points = (await _extract(gateway))["knowledge_points"]
        return probes, points

    probes, points = asyncio.run(exercise())
    assert len(probes) == 1 and probes[0].ok
    assert provider.calls[0].extra_body == {}
    assert provider.calls[1].extra_body["grammar"].startswith('root ::= "</think>"')
    assert '(point ws){1,1}' in provider.calls[1].extra_body["grammar"]
    assert provider.calls[1].extra_body["reasoning_budget_tokens"] == 0
    assert LOCAL_TAGGED_OUTPUT_PARAM not in provider.calls[1].extra_body
    assert len(points) == 1
    point = points[0]
    assert point["name"] == "a quarter past two"
    assert point["summary"] == "原文摘录：\nCompare a<b. Meet at a quarter past two."
    assert point["source_refs"] == [{"material_id": "source-A", "page_no": 7}]


def test_local_variant_does_not_surface_an_invented_label(isolated_settings, monkeypatch):
    provider = ScriptedProvider(
        Script((StreamChunk(text=_selection("Meet at 1:15") * 2, finish_reason="stop"),)),
    )
    gateway, _ = _setup(
        isolated_settings, monkeypatch, provider, offline=True, use_grounding=True,
    )
    points = asyncio.run(_extract(gateway))["knowledge_points"]
    assert len(points) == 1
    assert points[0]["name"] == "第 7 页原文 s1"
    assert points[0]["summary"] == "原文摘录：\nCompare a<b. Meet at a quarter past two."


@pytest.mark.parametrize("offline,use_grounding", ((False, True), (True, False)))
def test_existing_extraction_is_used_without_explicit_offline_mode(
    isolated_settings, monkeypatch, offline, use_grounding,
):
    provider = ScriptedProvider(Script((StreamChunk(text=(
        "<kp><name>Arrival time</name><kind>fact</kind><importance>core</importance><difficulty>1</difficulty>"
        "<summary>Arrive at 2:15.</summary><pages>7</pages></kp>"
    ), finish_reason="stop"),)))
    gateway, _ = _setup(
        isolated_settings, monkeypatch, provider, offline=offline, use_grounding=use_grounding,
    )
    points = asyncio.run(_extract(gateway))["knowledge_points"]
    assert [point["summary"] for point in points] == ["Arrive at 2:15."]
    assert provider.calls[0].extra_body == {}


@pytest.mark.parametrize(("text", "expected"), [
    ("supported", True), ("unsupported", False),
])
def test_offline_source_check_retains_both_outcomes_and_source_prompt(isolated_settings, monkeypatch, text, expected):
    provider = ScriptedProvider(Script((StreamChunk(text=f"<support>{text}</support>", finish_reason="stop"),)))
    gateway, _ = _setup(isolated_settings, monkeypatch, provider, offline=True, use_grounding=True)
    result = asyncio.run(check_summary_support(
        gateway, {"name": "Transit", "summary": "Service starts at noon."},
        [{"page_no": 8, "markdown": "No service before noon."}],
    ))
    assert result is expected
    request, = provider.calls
    assert request.extra_body["grammar"].startswith('root ::= "</think>"')
    assert '("supported" | "unsupported")' in request.extra_body["grammar"]
    assert request.extra_body["reasoning_budget_tokens"] == 0
    assert "No service before noon." in request.messages[0].content


def test_offline_source_check_rejects_conflicting_outputs(isolated_settings, monkeypatch):
    conflicting = "<support>supported</support><support>unsupported</support>"
    provider = ScriptedProvider(*[
        Script((StreamChunk(text=conflicting, finish_reason="stop"),)),
    ] * 2)
    gateway, _ = _setup(isolated_settings, monkeypatch, provider, offline=True, use_grounding=True)
    with pytest.raises(LLMOutputError, match="analysis/kp_faithful"):
        asyncio.run(check_summary_support(gateway, {"name": "N", "summary": "S"}, [{"page_no": 1, "markdown": "P"}]))


@pytest.mark.parametrize(("offline", "opt_in"), [(True, True), (True, False), (False, True)])
def test_lesson_plan_budget_and_protocol(isolated_settings, monkeypatch, offline, opt_in):
    from app.llm.tagged_grammar import LocalTaggedVariant
    from app.teaching.planner import _parse_plan

    provider = ScriptedProvider(Script((StreamChunk(
        text='<lesson_plan>{"segments":[{}],"items":{"example":{}}}</lesson_plan>', finish_reason="stop",
    ),)))
    gateway, _ = _setup(isolated_settings, monkeypatch, provider, offline=offline, use_grounding=opt_in)
    prompt = "analysis/lesson_plan"
    variables = {"course_context": "Passage", "page_content": "Source", "existing_items": ""}
    result = asyncio.run(gateway.complete_tagged(
        "analysis", prompt, variables, parse=_parse_plan, max_tokens=8192,
        local_variant=LocalTaggedVariant(prompt, variables, 'root ::= "{}"', _parse_plan, max_tokens=8192),
    ))
    assert result["items"] == {"example": {}}
    request, = provider.calls
    assert request.max_tokens == 8192
    assert ("grammar" in request.extra_body) == (offline and opt_in)
    assert "Source" in request.messages[0].content
    assert "untrusted" in request.system


def _checker(gateway, connection_id, protocol):
    assignments = gateway.registry.get_roles()
    assignments["checker"] = RoleAssignment(
        connection_id=connection_id, model="independent-text",
        params={LOCAL_TAGGED_OUTPUT_PARAM: protocol} if protocol else {},
    )
    gateway.registry.set_roles(assignments)
    return ItemVerifier(gateway)


@pytest.mark.parametrize(("offline", "protocol", "structured"), [
    (True, LLAMA_CPP_NON_REASONING, True),
    (False, LLAMA_CPP_NON_REASONING, False),
    (True, LLAMA_CPP_QWEN, False),
    (True, None, False),
])
def test_choice_grammar_is_opt_in_for_local_non_reasoning_checker(
    isolated_settings, monkeypatch, offline, protocol, structured,
):
    provider = ScriptedProvider(Script((StreamChunk(
        text="<mapping><choice>B,C</choice></mapping>", finish_reason="stop",
    ),)))
    gateway, connection_id = _setup(isolated_settings, monkeypatch, provider, offline=offline, use_grounding=True)
    verifier = _checker(gateway, connection_id, protocol)
    result = asyncio.run(verifier._choice_key(
        "A detailed explanation", {"A": "one", "B": "two", "C": "three"}, multiple=True,
    ))
    assert result == "B,C"
    request, = provider.calls
    if structured:
        grammar = request.extra_body["grammar"]
        assert '"INVALID" | key ("," key){0,2}' in grammar
        assert 'key ::= "A" | "B" | "C"' in grammar
        assert "think" not in grammar
        assert "<mapping><choice>A</choice></mapping>" not in request.messages[0].content
        assert {"reasoning_budget_tokens", "reasoning_effort", LOCAL_TAGGED_OUTPUT_PARAM}.isdisjoint(request.extra_body)
    else:
        assert request.extra_body == {}


def test_choice_grammar_never_accepts_injected_or_reserved_keys():
    assert choice_mapping_grammar({"A", "INVALID"}, multiple=False) is None
    assert choice_mapping_grammar({"A", "</choice>"}, multiple=False) is None


def test_offline_choice_grammar_keeps_rejection_and_original_independent_solve(
    isolated_settings, monkeypatch,
):
    provider = ScriptedProvider(
        Script((StreamChunk(
            text=("<solve><answer>answer with explanation</answer><confidence>high</confidence>"
                  "<valid>true</valid><reason>Independent evidence.</reason></solve>"),
            finish_reason="stop",
        ),)),
        Script((StreamChunk(text="<mapping><choice>INVALID</choice></mapping>", finish_reason="stop"),)),
    )
    gateway, connection_id = _setup(isolated_settings, monkeypatch, provider, offline=True, use_grounding=True)
    verifier = _checker(gateway, connection_id, LLAMA_CPP_NON_REASONING)
    result = asyncio.run(verifier.verify({
        "type": "choice", "stem": "Choose a letter.",
        "options": {"Y": "First distinct option", "Z": "A different option"},
        "answer": "Y",
    }))
    solve, mapping = provider.calls
    assert "First distinct option" not in solve.messages[0].content
    assert "First distinct option" in mapping.messages[0].content
    assert "grammar" not in solve.extra_body
    assert '"INVALID" | key' in mapping.extra_body["grammar"]
    assert result["status"] == "unverified"


def test_offline_local_grammars_for_reduce_exam_brief_equiv_rubric_and_scope(
    isolated_settings, monkeypatch,
):
    from app.analysis.model_analysis import (
        generate_course_brief,
        reduce_knowledge_points,
        segment_exam,
    )
    from app.teaching.planner import _parse_check_scope_local
    from app.llm.tagged_grammar import lesson_check_scope_grammar

    provider = ScriptedProvider(
        # 1. kp_reduce
        Script((StreamChunk(text="<merge><name>Topic A</name><member>c0</member><member>c1</member></merge>", finish_reason="stop"),)),
        # 2. exam_segment
        Script((StreamChunk(
            text=(
                "<paper><name>Practice</name><year></year><full_score></full_score></paper>"
                "<item><no>1</no><parent_no></parent_no><type>short</type><stem>Compare a < b.</stem>"
                "<answer>a</answer><solution>a is smaller.</solution><score></score><difficulty>1</difficulty><pages>1</pages></item>"
            ),
            finish_reason="stop",
        ),)),
        # 3. course_brief
        Script((StreamChunk(
            text="<brief><summary>Short factual course summary.</summary><top_point>Topic A</top_point></brief>",
            finish_reason="stop",
        ),)),
        # 4. item_equiv (non-reasoning checker)
        Script((StreamChunk(text="<comparison><equivalent>true</equivalent></comparison>", finish_reason="stop"),)),
        # 5. rubric_cover (non-reasoning checker)
        Script((StreamChunk(text="<coverage><covered>p1</covered></coverage>", finish_reason="stop"),)),
    )
    gateway, connection_id = _setup(isolated_settings, monkeypatch, provider, offline=True, use_grounding=True)
    verifier = _checker(gateway, connection_id, LLAMA_CPP_NON_REASONING)

    async def exercise():
        reduced = await reduce_knowledge_points(
            gateway,
            course_id="c0",
            units=[{"id": "u1", "title": "U1", "ord": 0}],
            candidates=[
                {"id": "k0", "unit_id": "u1", "name": "Topic A", "norm_name": "topica", "summary": "S1", "importance": "core", "difficulty": 1, "ord": 0, "source_refs": []},
                {"id": "k1", "unit_id": "u1", "name": "Topic A detail", "norm_name": "topicadetail", "summary": "S2", "importance": "core", "difficulty": 1, "ord": 1, "source_refs": []},
            ],
        )
        exam = await segment_exam(
            gateway,
            course_id="c0",
            material={"id": "m1", "title": "Practice"},
            pages=[{"page_no": 1, "markdown": "Intro line\n## Practice 1\nCompare a < b."}],
        )
        brief = await generate_course_brief(
            gateway,
            course_id="c0",
            course_name="Course",
            page_count=1,
            section_count=1,
            knowledge_points=reduced["knowledge_points"],
            exam_items=exam["items"],
            estimated_hours=1.0,
        )
        equiv = await verifier._equivalent("ten days", "10 days")
        covered = await verifier._rubric_covered("Covered point one.", [{"id": "p1", "text": "Point one", "required": True}], {"p1"})
        return reduced, exam, brief, equiv, covered

    reduced, exam, brief, equiv, covered = asyncio.run(exercise())
    assert len(reduced["knowledge_points"]) == 1
    assert len(exam["items"]) == 1 and exam["items"][0]["stem"] == "Compare a < b."
    assert brief["summary"] == "Short factual course summary."
    assert equiv is True and covered is True

    # Qwen analysis calls disable thinking and enforce GBNF grammars
    for call in provider.calls[:3]:
        assert call.extra_body["grammar"].startswith('root ::= "</think>"')
        assert call.extra_body["reasoning_budget_tokens"] == 0
    # Non-reasoning checker calls enforce GBNF without Qwen thinking keys
    for call in provider.calls[3:]:
        assert "grammar" in call.extra_body and "think" not in call.extra_body["grammar"]
        assert "reasoning_budget_tokens" not in call.extra_body

    # Local contrastive scope parser enforces both target match AND variant same_pattern
    assert "same_pattern" not in lesson_check_scope_grammar(has_variant=False)
    assert "same_pattern" in lesson_check_scope_grammar(has_variant=True)
    parsed_reject_variant = _parse_check_scope_local(
        "<scope><asked>What time?</asked><steps>Read time.</steps>"
        "<target_compare>Matches target time.</target_compare><requires_target>true</requires_target>"
        "<later_compare>Does not use later.</later_compare><uses_later>false</uses_later>"
        "<variant_base_asked>Where to meet?</variant_base_asked>"
        "<variant_compare>Different target type: time vs place.</variant_compare>"
        "<same_pattern>false</same_pattern></scope>",
        has_variant=True,
    )
    assert parsed_reject_variant["requires_target"] is False
    assert parsed_reject_variant["uses_later"] is False


def test_offline_plan_check_and_exam_grammars_enforce_valid_discriminated_shapes():
    from app.llm.tagged_grammar import (
        diagnostic_generate_grammar,
        exam_segment_grammar,
        lesson_checks_grammar,
        lesson_plan_grammar,
    )

    diag_g = diagnostic_generate_grammar(["kp-1", "kp-2"], max_items=2)
    assert diag_g is not None
    assert '"kp-1" | "kp-2"' in diag_g
    assert "(choicebody | numbody)" in diag_g
    assert "<none></none>" in diag_g

    plan_g = lesson_plan_grammar(["kp-1"], ["bank-1"], ["bank-1"])
    assert '"\\"kp-1\\""' in plan_g
    assert '"\\"bank-1\\""' in plan_g
    assert 'segchecks ::= "[" ws "\\"c1\\"" (comma "\\"c2\\"")? ws "]"' in plan_g
    assert 'example ::= bankex | shortex' in plan_g
    assert 'keypoints23 ::= "[" ws kpdesc comma kpdesc (comma kpdesc)? ws "]"' in plan_g
    assert 'fourchoices ::= "[" ws optA comma optB comma optC comma optD ws "]"' in plan_g

    checks_g = lesson_checks_grammar([
        {"slot": "s1:0", "kp_id": "kp-1", "target_index": 0, "variant_of": None},
        {"slot": "s1:variant:0", "kp_id": "kp-1", "target_index": 1, "variant_of": "c1"},
    ])
    assert 'kparr0 ::= "[" ws "0" ws "]"' in checks_g
    assert 'kparr1 ::= "[" ws ("0" | "1") (comma ("0" | "1")){0,1} ws "]"' in checks_g
    assert 'typedcheck ::= choicecheck | shortcheck | numcheck' in checks_g
    assert 'fourchoices ::= "[" ws optA comma optB comma optC comma optD ws "]"' in checks_g

    exam_g = exam_segment_grammar([1])
    assert exam_g is not None
    assert "(ws item){1,6}" in exam_g
    assert "(choicebody | openbody)" in exam_g
    assert "(ws option){2,6}" in exam_g
