from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from app.models.domain import ProviderConnection
from app.providers.anthropic_provider import DEFAULT_ANTHROPIC_BASE_URL, AnthropicLLMProvider
from app.providers.antigravity_acp import AntigravityACPProvider
from app.providers.base import LLMProvider, ProviderAdapter
from app.providers.claude_cli import ClaudeCLIProvider
from app.providers.codex_app_server import CodexAppServerProvider
from app.providers.copilot_cli import CopilotCLIProvider
from app.providers.elevenlabs_provider import ElevenLabsProviderAdapter
from app.providers.errors import OfflineProviderError, ProviderConfigurationError
from app.providers.gemini_cli import GeminiCLIProvider
from app.providers.gemini_provider import GeminiLLMProvider
from app.providers.local_neural_tts import LOCAL_NEURAL_TTS_DEFAULT_BASE_URL, LocalNeuralTTSProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.url_policy import is_local_endpoint, is_loopback_endpoint

OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
OLLAMA_DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"
LM_STUDIO_DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"
LOCAL_OPENAI_DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
GEMINI_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com"
ELEVENLABS_DEFAULT_BASE_URL = "https://api.elevenlabs.io/v1"


OFFLINE_PROVIDER_ROOTS = {
    "openai-compatible": None,
    "ollama": OLLAMA_DEFAULT_BASE_URL,
    "lm-studio": LM_STUDIO_DEFAULT_BASE_URL,
    "local-neural": LOCAL_NEURAL_TTS_DEFAULT_BASE_URL,
}


def provider_runs_locally(provider: str, base_url: str | None) -> bool:
    return provider in OFFLINE_PROVIDER_ROOTS and is_loopback_endpoint(
        base_url or OFFLINE_PROVIDER_ROOTS.get(provider)
    )


def validate_offline_provider(provider: str, base_url: str | None) -> None:
    if not provider_runs_locally(provider, base_url):
        raise OfflineProviderError(
            provider=provider,
            public_detail="Offline mode requires a local model server at a numeric loopback address.",
        )


def build_provider_adapter(
    connection: ProviderConnection,
    *,
    api_key: str | None,
    offline: bool = False,
    cli_paths: Mapping[str, str] | None = None,
    storage_root: Path | None = None,
) -> ProviderAdapter:
    provider = connection.provider
    if offline:
        validate_offline_provider(provider, connection.base_url)
    paths = cli_paths or {}
    if provider == "antigravity-acp":
        return AntigravityACPProvider(
            custom_cli_path=paths.get("antigravity"),
            storage_root=storage_root,
        )
    if provider == "codex-app-server":
        return CodexAppServerProvider(
            custom_cli_path=paths.get("codex"),
            storage_root=storage_root,
        )
    if provider == "claude-cli":
        return ClaudeCLIProvider(
            custom_cli_path=paths.get("claude-code"),
            storage_root=storage_root,
        )
    if provider == "gemini-cli":
        return GeminiCLIProvider(
            custom_cli_path=paths.get("gemini-cli"),
            storage_root=storage_root,
        )
    if provider == "copilot-cli":
        return CopilotCLIProvider(
            custom_cli_path=paths.get("copilot-cli"),
            storage_root=storage_root,
        )
    if provider == "local-neural":
        return LocalNeuralTTSProvider(base_url=connection.base_url or LOCAL_NEURAL_TTS_DEFAULT_BASE_URL)
    roots = {
        "openai-compatible": OPENAI_DEFAULT_BASE_URL,
        "ollama": OLLAMA_DEFAULT_BASE_URL,
        "lm-studio": LM_STUDIO_DEFAULT_BASE_URL,
    }
    if provider in roots:
        if provider == "openai-compatible" and not api_key and not is_local_endpoint(connection.base_url):
            raise _missing_key(provider)
        return OpenAICompatibleProvider(
            api_key=api_key, base_url=connection.base_url or roots[provider],
            provider_name=provider, timeout=45, trust_env=not offline,
        )
    if provider in {"anthropic", "gemini", "elevenlabs"} and not api_key:
        raise _missing_key(provider)
    if provider == "anthropic":
        return AnthropicLLMProvider(api_key=api_key, base_url=connection.base_url or DEFAULT_ANTHROPIC_BASE_URL)
    if provider == "gemini":
        return GeminiLLMProvider(api_key=api_key)
    if provider == "elevenlabs":
        return ElevenLabsProviderAdapter(api_key=api_key, base_url=connection.base_url or ELEVENLABS_DEFAULT_BASE_URL)
    raise ProviderConfigurationError(provider="connection", public_detail="Select a supported provider.")


def _missing_key(provider: str) -> ProviderConfigurationError:
    return ProviderConfigurationError(
        provider=provider, public_detail="Store a valid API key for this connection in Settings.",
    )


def build_llm_provider(
    connection: ProviderConnection,
    *,
    api_key: str | None,
    cli_paths: Mapping[str, str] | None = None,
    storage_root: Path | None = None,
) -> LLMProvider:
    adapter = build_provider_adapter(
        connection,
        api_key=api_key,
        cli_paths=cli_paths,
        storage_root=storage_root,
    )
    if not isinstance(adapter, LLMProvider):
        raise ProviderConfigurationError(
            provider=connection.provider, public_detail="This connection does not support model conversations.",
        )
    return adapter
