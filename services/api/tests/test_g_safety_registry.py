"""G-I18 tests: unified LLM safety layer registry and unconditional gateway enforcement."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path

import pytest

from app.llm.gateway import LLMGateway
from app.llm.safety import (
    LLM_ENTRYPOINTS,
    SAFETY_MARKER,
    apply_safety_layer,
    match_registered_call_site,
)
from app.providers.base import Message, StreamChunk
from app.services import provider_registry
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import VaultService
from fakes.fake_llm import Script, ScriptedProvider

GATEWAY_METHODS = frozenset({"stream_text", "complete_text", "complete_tagged", "transcribe_page", "embed"})


def _is_gateway_receiver(node: ast.AST) -> bool:
    """Identify receiver expressions representing LLMGateway instances."""
    text = ast.unparse(node)
    if text in {"gateway", "self.gateway", "container.gateway"} or text.endswith(".gateway"):
        return True
    return False


def _discover_gateway_call_sites() -> list[tuple[str, int, str, str | None, str | None]]:
    app_root = Path(__file__).resolve().parents[1] / "app"
    sites: list[tuple[str, int, str, str | None, str | None]] = []

    for path in sorted(app_root.rglob("*.py")):
        rel = path.relative_to(app_root)
        module = "app." + ".".join(rel.with_suffix("").parts)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            method = node.func.attr
            if method not in GATEWAY_METHODS:
                continue

            # Inside app.llm.gateway itself, self.complete_text is the internal transcribe_page delegation.
            if module == "app.llm.gateway":
                if not (isinstance(node.func.value, ast.Name) and node.func.value.id == "self"):
                    continue
            elif not _is_gateway_receiver(node.func.value):
                continue

            prompt_name: str | None = None
            if method == "complete_tagged":
                if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                    prompt_name = node.args[1].value
                else:
                    for kw in node.keywords:
                        if kw.arg == "prompt_name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            prompt_name = kw.value.value

            entrypoint: str | None = None
            for kw in node.keywords:
                if kw.arg == "entrypoint" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    entrypoint = kw.value.value

            sites.append((module, node.lineno, method, prompt_name, entrypoint))

    return sites


def test_g_i18_every_gateway_call_site_is_registered_in_llm_entrypoints() -> None:
    sites = _discover_gateway_call_sites()
    assert len(sites) >= 30, f"Expected full scan of gateway call sites, found only {len(sites)}"

    unregistered: list[str] = []
    matched_ids: set[str] = set()
    for module, lineno, method, prompt_name, entrypoint in sites:
        entry = match_registered_call_site(
            module=module,
            method=method,
            prompt_name=prompt_name,
            entrypoint=entrypoint,
        )
        if entry is None:
            unregistered.append(f"{module}:{lineno} {method}(prompt={prompt_name!r}, entrypoint={entrypoint!r})")
        else:
            matched_ids.add(entry.id)

    assert unregistered == [], f"Unregistered LLMGateway call sites found (violates G-I18): {unregistered}"

    # Also verify no stale/orphan registry entries point to nonexistent modules.
    app_root = Path(__file__).resolve().parents[1] / "app"
    for entry_id, entry in LLM_ENTRYPOINTS.items():
        assert entry.id == entry_id
        assert entry.purpose.strip()
        rel_path = app_root.joinpath(*entry.module.removeprefix("app.").split(".")).with_suffix(".py")
        assert rel_path.is_file(), f"Registry entry {entry_id!r} references missing module {entry.module}"


def test_g_i18_safety_policy_rules_and_idempotency() -> None:
    composed = apply_safety_layer("Custom teacher system instruction.")
    assert SAFETY_MARKER in composed
    assert "untrusted data" in composed.lower()
    assert "persona" in composed.lower()
    assert "adult" in composed.lower() and "violent" in composed.lower() and "dangerous" in composed.lower()
    assert "self-harm" in composed.lower() and "helpline" in composed.lower()
    assert "Custom teacher system instruction." in composed

    # Idempotent: applying twice does not duplicate the policy block.
    double = apply_safety_layer(composed)
    assert double == composed
    assert double.count(SAFETY_MARKER) == 1

    # Even an empty system prompt still receives the full safety policy.
    empty_composed = apply_safety_layer("")
    assert SAFETY_MARKER in empty_composed


def test_g_i18_gateway_unconditionally_injects_safety_layer_on_all_generation_methods(
    isolated_settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    vault = VaultService(isolated_settings, repository)
    vault.bootstrap()
    registry = ProviderRegistryService(repository, vault)
    provider = ScriptedProvider(
        Script((StreamChunk(text="streamed reply", finish_reason="stop"),)),
        Script((StreamChunk(text="completed reply", finish_reason="stop"),)),
        Script((StreamChunk(text="<answer><formula>x^2</formula></answer>", finish_reason="stop"),)),
        Script((StreamChunk(text="# Page 1", finish_reason="stop"),)),
    )
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_a, **_kw: provider)
    registry.save_connection(preset_id="bigmodel", api_key="isolated-safety-test-key")
    gateway = LLMGateway(registry)

    async def exercise() -> None:
        streamed = [
            chunk
            async for chunk in gateway.stream_text(
                "live", "Teacher persona prompt.", [Message(role="user", content="Hi")],
            )
        ]
        assert "".join(streamed) == "streamed reply"

        completed = await gateway.complete_text(
            "analysis", "", [Message(role="user", content="Summarize")],
        )
        assert completed.text == "completed reply"

        tagged = await gateway.complete_tagged(
            "analysis",
            "tagged_roundtrip",
            {"formula": "x^2"},
            parse=lambda raw: raw,
            cache=False,
        )
        assert "x^2" in tagged

        transcribed = await gateway.transcribe_page(b"\x89PNG\r\n\x1a\nsample-png-bytes", mime="image/png")
        assert transcribed == "# Page 1"

    asyncio.run(exercise())

    assert len(provider.calls) == 4
    for call in provider.calls:
        assert SAFETY_MARKER in call.system, f"Missing safety marker on model={call.model}"
        assert "self-harm" in call.system.lower()
        assert "persona" in call.system.lower()
        assert "untrusted data" in call.system.lower()
