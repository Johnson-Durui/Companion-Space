"""The learner decides which service and which model does what."""

from __future__ import annotations

from datetime import date

import pytest

from app.llm.presets import get_preset, list_presets

PICKED = "picked-by-the-learner"


@pytest.fixture
def app(client, owner_token):
    client.headers["Authorization"] = f"Bearer {owner_token}"
    return client


def connect(app, preset_id: str, **choices) -> str:
    key = "isolated-test-key" if get_preset(preset_id).requires_api_key else ""
    answer = app.post("/api/v2/providers/connections", json={"preset_id": preset_id, "api_key": key, **choices})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def in_use(app) -> dict[str, dict]:
    return app.get("/api/v2/settings/model-roles").json()


@pytest.mark.parametrize("preset_id", ["openai", "claude-code"])
def test_the_picked_model_is_used_and_not_the_one_of_the_preset(app, preset_id):
    connect(app, preset_id, role_models={"live": PICKED, "analysis": PICKED})
    preset, roles = get_preset(preset_id), in_use(app)
    assert roles["live"]["model"] == roles["analysis"]["model"] == PICKED
    assert roles["analysis"]["params"] == preset.params.get("analysis", {})
    assert roles["vision"]["model"] == preset.models["vision"]


def test_a_second_service_replaces_nothing_by_itself(app):
    connect(app, "openai")
    before = in_use(app)
    connect(app, "deepseek", role_models={"live": PICKED})
    after = in_use(app)
    assert {role: after[role] for role in before} == before


def test_a_second_service_does_what_it_was_added_for(app):
    first = connect(app, "openai")
    second = connect(app, "deepseek", use_for=["analysis", "checker"])
    roles = in_use(app)
    assert {role: roles[role]["connection_id"] for role in ("live", "vision", "analysis", "checker")} == {
        "live": first, "vision": first, "analysis": second, "checker": second,
    }
    assert roles["checker"] == roles["analysis"]


def test_a_service_can_be_saved_for_later(app):
    connect(app, "openai", use_for=[])
    assert in_use(app) == {}


def test_no_preset_offers_a_model_whose_end_is_announced():
    for preset in list_presets():
        assert not set(preset.models.values()) & {ending.model for ending in preset.ending}, preset.id


def test_a_model_that_ends_is_announced_with_its_replacement(app):
    preset = get_preset("openai")
    ending = preset.ending[0]
    connect(app, preset.id, role_models={"live": ending.model})
    capabilities = app.get("/api/v2/settings/runtime").json()["capabilities"]
    assert date.fromisoformat(capabilities["live"]["ends_on"]) == ending.on
    assert capabilities["live"]["replacement"] == ending.instead == preset.models["live"]
    assert capabilities["analysis"]["ends_on"] is None
