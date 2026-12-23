"""Each service is connected the way a learner connects it and answers by its own published rules."""

from __future__ import annotations

import asyncio
import json

import pytest

from app.analysis.item_verifier import ItemVerifier
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.presets import RoleAssignment, get_preset
from app.llm.usage import list_usage
from app.providers.base import LLMRequest, Message
from app.providers.errors import ProviderProtocolError, provider_error_code
from app.services import provider_registry
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import VaultService
from fakes.model_services import SERVICES, ModelService, ordinary_answer

EXAM_QUESTION = {"type": "numeric", "stem": "What is 12 + 30?", "answer": "42"}


@pytest.fixture
def model_registry(isolated_settings):
    repository = SQLiteRepository(isolated_settings)
    vault = VaultService(isolated_settings, repository)
    vault.bootstrap()
    return ProviderRegistryService(repository, vault)


@pytest.fixture
def connect(model_registry, monkeypatch):
    """Save a connection and lead every adapter of the app to the stand-in for that service."""

    def connect_to(service_name: str, *, params: dict | None = None, **details):
        service = ModelService(service_name, **details)
        build = provider_registry.build_provider_adapter
        monkeypatch.setattr(
            provider_registry, "build_provider_adapter",
            lambda connection, **options: service.attach(build(connection, **options)),
        )
        preset = get_preset(service_name)
        chosen = None if preset.models.get("analysis") else next(iter(service.rules["models"]))
        connection = model_registry.save_connection(
            preset_id=service_name, api_key="isolated-test-key",
            role_models={"live": chosen, "analysis": chosen} if chosen else None,
        )
        if params is not None:
            roles = model_registry.get_roles()
            roles["analysis"] = roles["analysis"].model_copy(
                update={"params": {**roles["analysis"].params, **params}},
            )
            model_registry.set_roles(roles)
        return service, connection["id"]

    return connect_to


def ask(gateway: LLMGateway, role: str) -> str:
    return asyncio.run(gateway.complete_text(role, "Help.", [Message(role="user", content="Hello")])).text


@pytest.mark.parametrize("service_name", SERVICES)
def test_a_connected_service_passes_its_test_and_then_does_the_work(model_registry, connect, service_name):
    service, connection_id = connect(service_name)
    gateway = LLMGateway(model_registry)

    results = asyncio.run(gateway.test_connection(connection_id))
    assert {result.role: result.code for result in results if not result.ok} == {}
    checked = asyncio.run(ItemVerifier(gateway).verify(EXAM_QUESTION))
    assert checked["status"] == "verified"
    assert ask(gateway, "analysis") == "Ready"
    if "live" in model_registry.get_roles():
        assert ask(gateway, "live") == "Ready"

    # A preset sends what the service documents. What the reference does not list is tried once per role.
    refused = [set(exchange.body) & set(service.rules.get("not_in_the_reference", ())) for exchange in service.refused]
    assert all(refused)


def only_chats(text: str) -> str:
    return "Red" if "color is the square" in text else "Ready"


def test_a_model_that_only_chats_does_not_pass_the_test(model_registry, connect):
    _, connection_id = connect("openai", answer=only_chats)
    results = {result.role: result for result in asyncio.run(LLMGateway(model_registry).test_connection(connection_id))}
    assert results["live"].ok and results["vision"].ok
    assert (results["analysis"].ok, results["analysis"].code) == (False, "provider_output_invalid")


def test_a_model_may_correct_its_answer_once_like_in_an_analysis(model_registry, connect):
    asked = []

    def second_try(text: str) -> str:
        asked.append(text)
        return "42" if "<solve>" in text and len(asked) == 1 else ordinary_answer("<solve>")

    service, connection_id = connect("moonshot", answer=second_try)
    results = asyncio.run(LLMGateway(model_registry).test_connection(connection_id))
    assert [result.ok for result in results] == [True]
    assert len(service.exchanges) == 2


@pytest.mark.parametrize("service_name", SERVICES)
def test_the_test_asks_with_the_settings_of_an_analysis(model_registry, connect, service_name):
    service, connection_id = connect(service_name)
    gateway = LLMGateway(model_registry)
    asyncio.run(gateway.test_connection(connection_id))
    model = model_registry.get_roles()["analysis"].model
    tested = [exchange for exchange in service.exchanges if exchange.model == model]
    service.exchanges.clear()
    asyncio.run(ItemVerifier(gateway)._solve(EXAM_QUESTION, 1))
    worked = service.exchanges[-1]
    assert _settings(worked) in [_settings(exchange) for exchange in tested]
    assert worked.output_limit >= max(exchange.output_limit for exchange in tested)


def _settings(exchange) -> dict:
    """Everything but the question and the room for the answer, which may have grown since the test."""
    left_out = {"messages", "contents", "max_tokens", "max_completion_tokens", "maxOutputTokens"}
    settings = {**exchange.body, **exchange.body.get("generationConfig", {})}
    return {key: value for key, value in settings.items() if key not in {*left_out, "generationConfig"}}


def test_the_app_adds_no_temperature_of_its_own(model_registry, connect):
    service, _ = connect("deepseek")
    gateway = LLMGateway(model_registry)
    asyncio.run(ItemVerifier(gateway).verify(EXAM_QUESTION))
    ask(gateway, "analysis")
    assert service.exchanges and all("temperature" not in exchange.body for exchange in service.exchanges)


def test_a_temperature_set_by_the_learner_is_sent_where_the_service_takes_it(model_registry, connect):
    service, _ = connect("deepseek", params={"temperature": 0.3})
    ask(LLMGateway(model_registry), "analysis")
    assert service.exchanges[-1].body["temperature"] == 0.3
    assert not service.refused


@pytest.mark.parametrize("service_name", ["anthropic", "moonshot"])
def test_a_refused_temperature_is_left_out_said_and_not_tried_again(model_registry, connect, service_name):
    service, connection_id = connect(service_name, params={"temperature": 0.3})
    gateway = LLMGateway(model_registry)

    assert asyncio.run(ItemVerifier(gateway).verify(EXAM_QUESTION))["status"] == "verified"
    assert ask(gateway, "analysis") == "Ready"
    assert [exchange.body.get("temperature") for exchange in service.exchanges] == [0.3, None, None]

    result = next(
        result for result in asyncio.run(gateway.test_connection(connection_id)) if result.role == "analysis"
    )
    assert result.ok
    assert result.left_out == ["temperature"]
    # The learner's own setting stays saved: another model may take it.
    assert model_registry.get_roles()["analysis"].params["temperature"] == 0.3


def test_a_setting_of_the_preset_that_another_model_refuses_is_left_out(model_registry, connect):
    service, connection_id = connect("anthropic")
    model_registry.set_roles({"analysis": RoleAssignment(
        connection_id=connection_id, model="claude-haiku-4-5-20251001",
        params={"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}},
    )})
    assert ask(LLMGateway(model_registry), "analysis") == "Ready"
    assert "thinking" not in service.exchanges[-1].body
    assert "output_config" not in service.exchanges[-1].body


@pytest.mark.parametrize("service_name", ["anthropic", "deepseek", "gemini"])
def test_settings_meant_for_the_app_never_leave_it(model_registry, connect, service_name):
    service, connection_id = connect(service_name, params={"probe_timeout_s": 30, "probe_max_tokens": 4096})
    gateway = LLMGateway(model_registry)
    ask(gateway, "analysis")
    asyncio.run(gateway.test_connection(connection_id))
    assert not service.refused


def test_a_refusal_that_is_not_about_a_setting_stays_an_error(model_registry, connect):
    service, connection_id = connect("deepseek")
    model_registry.set_roles({"analysis": RoleAssignment(connection_id=connection_id, model="no-such-model")})
    with pytest.raises(ProviderProtocolError) as failure:
        ask(LLMGateway(model_registry), "analysis")
    assert failure.value.upstream_status == 404
    assert len(service.exchanges) == 1


@pytest.mark.parametrize("service_name", SERVICES)
def test_a_model_that_thinks_for_long_has_room_left_to_answer(model_registry, connect, service_name):
    """Most services count hidden thinking against the output limit of the request."""
    service, connection_id = connect(service_name, thinks_for=7000)
    gateway = LLMGateway(model_registry)
    assert asyncio.run(ItemVerifier(gateway).verify(EXAM_QUESTION))["status"] == "verified"
    assert ask(gateway, "analysis") == "Ready"
    results = asyncio.run(gateway.test_connection(connection_id))
    assert {result.role: result.code for result in results if not result.ok} == {}
    if get_preset(service_name).models.get("analysis"):
        # The preset knows how its models think, so no answer is lost on the way.
        assert not any(exchange.cut_off for exchange in service.exchanges)


def test_an_unknown_model_gets_room_after_the_first_answer_it_could_not_give(model_registry, connect):
    service, _ = connect("openrouter", thinks_for=7000)
    gateway = LLMGateway(model_registry)
    assert ask(gateway, "analysis") == "Ready"
    assert ask(gateway, "analysis") == "Ready"
    assert [exchange.cut_off for exchange in service.exchanges] == [True, False, False]
    # The attempt that failed was paid for as well, so it counts in the learner's overview.
    first, second, third = service.exchanges
    assert [row.tokens_out for row in list_usage(model_registry.repository)] == [
        first.output_limit + 2 * (7000 + 1),
    ]


def test_a_class_with_a_model_that_thinks_starts_to_speak(model_registry, connect):
    service, _ = connect("openrouter", thinks_for=7000)
    gateway = LLMGateway(model_registry)

    async def speak():
        return [text async for text in gateway.stream_text("live", "Teach.", [Message(role="user", content="Hello")])]

    assert "".join(asyncio.run(speak())) == "Ready"
    assert len(service.exchanges) == 2


def test_roles_saved_by_the_first_version_have_room_to_think(model_registry, connect):
    service, connection_id = connect("deepseek", thinks_for=7000)
    model_registry.set_roles({"analysis": RoleAssignment(
        connection_id=connection_id, model="deepseek-flash",
        params={"reasoning_effort": "high", "probe_max_tokens": 4096},
    )})
    assert asyncio.run(ItemVerifier(LLMGateway(model_registry)).verify(EXAM_QUESTION))["status"] == "verified"
    assert len(service.exchanges) == 1


def test_a_model_with_a_small_output_limit_keeps_working(model_registry, connect):
    """The learner chose another model of the service, which cannot write as much as the one in the preset."""
    service, _ = connect("deepseek", max_output=8192, thinks_for=3000)
    gateway = LLMGateway(model_registry)
    assert asyncio.run(ItemVerifier(gateway).verify(EXAM_QUESTION))["status"] == "verified"
    refused = len(service.refused)
    assert asyncio.run(ItemVerifier(gateway).verify({**EXAM_QUESTION, "stem": "What is 40 + 2?"}))["status"] == "verified"
    assert ask(gateway, "analysis") == "Ready"
    assert len(service.refused) == refused


def test_a_model_that_never_stops_thinking_is_named_as_the_reason(model_registry, connect):
    service, _ = connect("deepseek", thinks_for=10**6)
    with pytest.raises(LLMOutputError) as failure:
        asyncio.run(LLMGateway(model_registry).complete_tagged(
            "analysis", "tagged_roundtrip", {"formula": "x"}, parse=str,
        ))
    assert provider_error_code(failure.value) == "provider_thought_too_long"
    assert len(service.exchanges) == 2


REQUEST = LLMRequest(
    model="selected", system="Help.", messages=[Message(role="user", content="Hello")],
    temperature=0.2, stop=["END"], json_object=True,
    extra_body={
        "top_p": 0.8, "thinking": {"type": "disabled"}, "reasoning_effort": "none",
        "output_config": {"effort": "low"}, "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}},
    },
)


@pytest.mark.parametrize(("message", "expected"), [
    ("Unsupported value: 'temperature' does not support 0.2 with this model. Only the default (1) value is supported.",
     ("temperature",)),
    ("invalid temperature: only 1 is allowed for this model", ("temperature",)),
    ("`temperature` may only be set to 1 when thinking is enabled.", ("temperature",)),
    ("`temperature` and `top_p` cannot both be specified for this model.", ("temperature", "top_p")),
    ("Unsupported parameter: 'response_format' is not supported with this model.", ("json_object",)),
    ("stop_sequences: Extra inputs are not permitted", ("stop",)),
    ("reasoning_effort: Extra inputs are not permitted", ("reasoning_effort",)),
    ("This model does not support the effort parameter.", ("output_config", "reasoning_effort")),
    ("top_k: Extra inputs are not permitted", ()),
    ("The model `selected` does not exist.", ()),
    ("messages: at least one message is required", ()),
    ("", ()),
])
def test_the_refused_setting_is_read_from_the_answer_of_the_service(message, expected):
    from app.providers.refusals import refused_settings

    assert set(refused_settings(REQUEST, message)) == set(expected)


@pytest.mark.parametrize("message", [
    "Budget 0 is invalid. This model only works in thinking mode.",
    "Thinking level MINIMAL is not supported for this model.",
])
def test_a_refused_way_of_thinking_is_read_from_the_answer(message):
    from app.providers.refusals import refused_settings

    request = REQUEST.model_copy(update={
        "extra_body": {"generationConfig": {"thinkingConfig": {"thinkingBudget": 0}, "topP": 0.9}},
    })
    assert refused_settings(request, message) == ("generationConfig.thinkingConfig",)


def test_an_answer_that_repeats_the_question_names_no_setting():
    """Some servers send the rejected input back; the words in it are not the reason."""
    from app.providers.refusals import explanation

    body = json.dumps({"detail": [{
        "loc": ["body", "messages"], "msg": "Input should be a valid list", "input": "set the temperature and stop",
    }]}).encode()
    assert "temperature" not in explanation(body)
    assert "valid list" in explanation(body)
