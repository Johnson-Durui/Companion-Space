from __future__ import annotations

import asyncio
import base64
import sqlite3
import struct
import threading
import zlib
from collections.abc import Mapping
from contextlib import aclosing
from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, Field, TypeAdapter

from app.core.errors import CodedValueError, ResourceNotFoundError
from app.llm.presets import ProviderPreset, Role, RoleAssignment, get_preset, preset_of
from app.llm.requests import Learned, build_request, thinking_tokens
from app.llm.tagged_grammar import LOCAL_TAGGED_OUTPUT_PARAM
from app.llm.trial import solve_a_question, visible_answer
from app.models.domain import ModelAssignment, ProviderCapability, ProviderConnection
from app.providers.base import LLMProvider, Message, ProviderAdapter
from app.providers.cli_utils import (
    LOCAL_CLI_PATHS_KEY,
    SUPPORTED_CLI_IDS,
    validate_custom_cli_path,
)
from app.providers.errors import (
    MissingKeyError,
    MissingRoleError,
    ProviderConfigurationError,
    ProviderError,
    ProviderProtocolError,
    provider_error_code,
)
from app.providers.factory import (
    ELEVENLABS_DEFAULT_BASE_URL,
    GEMINI_DEFAULT_BASE_URL,
    build_provider_adapter,
    provider_runs_locally,
    validate_offline_provider,
)
from app.providers.url_policy import is_local_endpoint, is_loopback_endpoint, validate as validate_url
from app.services.repository import SQLiteRepository
from app.services.settings_store import get_setting, put_setting
from app.services.vault import VaultService


class _Unset:
    pass


UNSET = _Unset()

_TEXT_CAPABILITIES = (ProviderCapability.chat_llm, ProviderCapability.analysis_llm)
_CAPABILITIES = {
    "openai-compatible": (*_TEXT_CAPABILITIES, ProviderCapability.embedding, ProviderCapability.stt, ProviderCapability.tts),
    "ollama": (*_TEXT_CAPABILITIES, ProviderCapability.embedding),
    "lm-studio": (*_TEXT_CAPABILITIES, ProviderCapability.embedding),
    "anthropic": _TEXT_CAPABILITIES,
    "gemini": (*_TEXT_CAPABILITIES, ProviderCapability.embedding),
    "antigravity-acp": _TEXT_CAPABILITIES,
    "codex-app-server": _TEXT_CAPABILITIES,
    "claude-cli": _TEXT_CAPABILITIES,
    "gemini-cli": _TEXT_CAPABILITIES,
    "copilot-cli": _TEXT_CAPABILITIES,
    "elevenlabs": (ProviderCapability.tts,),
    "local-neural": (ProviderCapability.tts,),
}
_NO_KEY_PROVIDERS = {
    "local-neural",
    "antigravity-acp",
    "codex-app-server",
    "claude-cli",
    "gemini-cli",
    "copilot-cli",
}
_NO_URL_PROVIDERS = {
    "antigravity-acp",
    "codex-app-server",
    "claude-cli",
    "gemini-cli",
    "copilot-cli",
}
_OPTIONAL_KEY = {"ollama", "lm-studio", *_NO_KEY_PROVIDERS}
_NATIVE_BASES = {"gemini": GEMINI_DEFAULT_BASE_URL, "elevenlabs": ELEVENLABS_DEFAULT_BASE_URL}
_ROLE_CAPABILITIES: dict[Role, ProviderCapability] = {
    "live": ProviderCapability.chat_llm,
    "analysis": ProviderCapability.analysis_llm,
    "checker": ProviderCapability.analysis_llm,
    "vision": ProviderCapability.chat_llm,
    "embedding": ProviderCapability.embedding,
    "tts": ProviderCapability.tts,
    "stt": ProviderCapability.stt,
}
_ROLE_MAP = TypeAdapter(dict[Role, RoleAssignment])
PROVIDER_SPEECH_PREVIEW_MAX_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class ResolvedProvider:
    assignment: ModelAssignment
    connection: ProviderConnection
    adapter: ProviderAdapter


@dataclass(frozen=True)
class ResolvedRole:
    assignment: RoleAssignment
    connection: ProviderConnection
    adapter: ProviderAdapter
    using_analysis_fallback: bool = False


class RoleTestResult(BaseModel):
    role: Role
    ok: bool
    latency_ms: int
    code: str | None = None
    message: str | None = None
    left_out: list[str] = Field(
        default_factory=list, description="Settings of this role that the model does not accept. The app leaves them out.",
    )


class QuickConnectSlot(BaseModel):
    preset_id: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=240)
    base_url: str | None = Field(default=None, max_length=2048)
    label: str | None = Field(default=None, max_length=120)


def _read_roles(conn: sqlite3.Connection, key: str) -> dict[Role, RoleAssignment]:
    row = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
    return _ROLE_MAP.validate_json(row[0]) if row else {}


def _write_roles(conn: sqlite3.Connection, key: str, roles: dict[Role, RoleAssignment]) -> None:
    conn.execute(
        """
        INSERT INTO app_settings (key, value_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE
        SET value_json = excluded.value_json, updated_at = excluded.updated_at
        """,
        (key, _ROLE_MAP.dump_json(roles).decode(), datetime.now(timezone.utc).isoformat()),
    )


def _requires_key(provider: str, base_url: str | None) -> bool:
    if provider == "openai-compatible":
        return not is_local_endpoint(base_url)
    return provider not in _OPTIONAL_KEY


def _base_url(base_url: str | None, provider: str) -> str | None:
    if base_url is None:
        return None
    if provider in _NO_URL_PROVIDERS:
        if not base_url.strip():
            return None
        raise ProviderConfigurationError(
            provider=provider, public_detail="This local CLI connection does not use a base URL.",
        )
    result = validate_url(base_url, provider=provider)
    native = _NATIVE_BASES.get(provider)
    if native is not None and result != native:
        raise ProviderConfigurationError(
            provider=provider, public_detail="Use this provider's native endpoint.",
        )
    return result


def _same_service(one: str | None, other: str | None) -> bool:
    def place(address: str | None) -> tuple[str, str, int | None] | None:
        if address is None:
            return None
        parts = urlsplit(address)
        return parts.scheme, (parts.hostname or "").lower(), parts.port or {"http": 80, "https": 443}.get(parts.scheme)

    return place(one) == place(other)


def _probe_timeout_s(params: dict[str, object], *, default: float = 12.0) -> float:
    raw = params.get("probe_timeout_s")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(max(5.0, min(60.0, raw)))
    return default


def _validate_probe_models_url(
    normalized_url: str | None,
    *,
    preset: ProviderPreset | None,
    api_key: str,
    offline: bool,
    server_port: int,
    provider: str,
) -> None:
    if normalized_url is None:
        return

    parsed = urlsplit(normalized_url)
    host = (parsed.hostname or "").rstrip(".").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if (is_loopback_endpoint(normalized_url) or host == "localhost") and port == server_port:
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="Cannot probe the Companion Space server port itself.",
        )

    if preset is not None and preset.base_url:
        if normalized_url == validate_url(preset.base_url, provider=provider):
            return

    if is_loopback_endpoint(normalized_url) or (not offline and host == "localhost"):
        return

    if not offline and api_key and parsed.scheme == "https":
        if "." not in host or host.endswith((".localhost", ".local", ".lan", ".internal")):
            raise ProviderConfigurationError(
                provider=provider,
                public_detail="Model probing rejects private or internal hostnames.",
            )
        try:
            addr = ip_address(host)
        except ValueError:
            return
        if (
            addr.is_global
            and not addr.is_private
            and not addr.is_loopback
            and not addr.is_link_local
            and not addr.is_multicast
            and not addr.is_unspecified
            and not addr.is_reserved
        ):
            return

    raise ProviderConfigurationError(
        provider=provider,
        public_detail="Model probing only allows loopback ports, built-in presets, or HTTPS public endpoints with an API key.",
    )


class ProviderRegistryService:
    def __init__(self, repository: SQLiteRepository, vault: VaultService, *, offline: bool = False) -> None:
        self.repository = repository
        self.vault = vault
        self.offline = offline
        self._role_key = "offline_model_roles" if offline else "model_roles"
        self._write_lock = threading.RLock()
        self._learned: dict[tuple[str, datetime, str], Learned] = {}

    async def aclose(self) -> None:
        """Adapters close streams and clients at the end of each request."""

    def close(self) -> None:
        """Adapters do not retain clients between requests."""

    def list_connections(self) -> list[dict]:
        connections = self.repository.list_provider_connections()
        if self.offline:
            connections = [
                connection for connection in connections
                if provider_runs_locally(connection.provider, connection.base_url)
            ]
        saved = self.vault.provider_secret_ids() if self.vault.status().unlocked else None
        return [
            {
                **connection.model_dump(),
                "key_missing": saved is not None and connection.id not in saved
                and _requires_key(connection.provider, connection.base_url),
            }
            for connection in connections
        ]

    def get_connection(self, connection_id: str) -> dict | None:
        connection = self.repository.get_provider_connection(connection_id)
        return connection.model_dump() if connection is not None else None

    def get_cli_paths(self) -> dict[str, str]:
        raw = get_setting(self.repository, LOCAL_CLI_PATHS_KEY, {})
        if not isinstance(raw, dict):
            return {}
        return {
            str(k): str(v).strip()
            for k, v in raw.items()
            if k in SUPPORTED_CLI_IDS and isinstance(v, str) and v.strip()
        }

    def set_cli_paths(self, updates: Mapping[str, str | None]) -> dict[str, str]:
        with self._write_lock:
            current = self.get_cli_paths()
            for cli_id, raw_val in updates.items():
                if cli_id not in SUPPORTED_CLI_IDS:
                    raise CodedValueError("provider_unsupported", "Select a supported local CLI.")
                if raw_val is None or not raw_val.strip():
                    current.pop(cli_id, None)
                else:
                    validated = validate_custom_cli_path(
                        raw_val,
                        cli_id=cli_id,  # type: ignore[arg-type]
                    )
                    current[cli_id] = validated
            put_setting(self.repository, LOCAL_CLI_PATHS_KEY, current)
            return dict(current)

    def save_connection(
        self,
        *,
        provider: str | None = None,
        label: str | None = None,
        api_key: str = "",
        base_url: str | None = None,
        preset_id: str | None = None,
        role_models: Mapping[Role, str] | None = None,
        use_for: list[Role] | None = None,
        overwrite_roles: bool = False,
    ) -> dict:
        """Save a service and give it work.

        A model that the learner named goes before the one of the preset. `use_for` lists the work the service was
        added for. Without it the service gets the work that nobody does yet, and with `overwrite_roles` all.
        """
        preset = get_preset(preset_id) if preset_id is not None else None
        if preset is not None:
            if provider is not None and provider != preset.adapter:
                raise CodedValueError("provider_preset_mismatch", "This preset uses a different provider adapter.")
            provider = preset.adapter
            label = label or preset.label
            base_url = base_url if base_url is not None else preset.base_url
            if preset.id == "custom" and base_url is None:
                raise CodedValueError("provider_base_url_required", "Enter this connection's base URL.")
        if provider not in _CAPABILITIES:
            raise CodedValueError("provider_unsupported", "Select a supported provider.")
        if not label or not label.strip():
            raise CodedValueError("provider_label_required", "Enter a name for the connection.")
        base_url = _base_url(base_url, provider)
        if self.offline:
            validate_offline_provider(provider, base_url)
        api_key = api_key.strip()
        if _requires_key(provider, base_url) and not api_key:
            raise CodedValueError("provider_api_key_required", "Enter an API key for this connection.")
        if provider in _NO_KEY_PROVIDERS and api_key:
            raise CodedValueError("provider_api_key_not_supported", "This local connection does not accept an API key.")
        now = datetime.now(timezone.utc)
        connection = ProviderConnection(
            id=str(uuid4()), provider=provider, label=label.strip(),
            base_url=base_url, capabilities=list(_CAPABILITIES[provider]),
            created_at=now, updated_at=now,
        )
        work = _assignments(connection, preset, role_models or {}, use_for)
        for role in work:
            self._ensure_capability(connection, _ROLE_CAPABILITIES[role])
        with self._write_lock:
            if api_key:
                self.vault.put_provider_secret(connection.id, api_key)
            saved = False
            try:
                self.repository.upsert_provider_connection(connection)
                saved = True
                if work:
                    with self.repository.connection() as conn:
                        conn.execute("BEGIN IMMEDIATE")
                        roles = _read_roles(conn, self._role_key)
                        everything = overwrite_roles or use_for is not None
                        roles.update({role: work[role] for role in work if everything or role not in roles})
                        _write_roles(conn, self._role_key, roles)
            except Exception:
                if saved:
                    self.repository.delete_provider_connection(connection.id)
                if api_key:
                    self.vault.delete_provider_secret(connection.id)
                raise
        return connection.model_dump()

    def update_connection(
        self,
        connection_id: str,
        *,
        label: str | None = None,
        base_url: str | None | _Unset = UNSET,
        api_key: str | None = None,
    ) -> dict:
        with self._write_lock:
            existing = self._require_connection(connection_id)
            fields = {}
            if label is not None:
                if not label.strip():
                    raise CodedValueError("provider_label_required", "Enter a name for the connection.")
                fields["label"] = label.strip()
            if not isinstance(base_url, _Unset):
                fields["base_url"] = _base_url(base_url, existing.provider)
            if self.offline:
                validate_offline_provider(existing.provider, fields.get("base_url", existing.base_url))
            old_secret = None
            forget_key = False
            if "base_url" in fields and api_key is None and existing.provider not in _NO_KEY_PROVIDERS:
                saved = self.vault.get_provider_secret(connection_id)
                needed = _requires_key(existing.provider, fields["base_url"])
                if needed and not saved:
                    raise CodedValueError("provider_api_key_required", "Enter an API key for this connection.")
                if saved and not _same_service(existing.base_url, fields["base_url"]):
                    if needed:
                        raise CodedValueError(
                            "provider_key_for_new_address",
                            "The saved key belongs to the former address. Enter the key for the new one.",
                        )
                    old_secret, forget_key = saved, True
                    self.vault.delete_provider_secret(connection_id)
            if api_key is not None:
                api_key = api_key.strip()
                if not api_key or existing.provider in _NO_KEY_PROVIDERS:
                    raise CodedValueError("provider_api_key_not_supported", "Enter a key for a connection that accepts API keys.")
                old_secret = self.vault.get_provider_secret(connection_id)
                self.vault.put_provider_secret(connection_id, api_key)
            try:
                if fields or api_key is not None:
                    fields["updated_at"] = datetime.now(timezone.utc)
                    existing = self.repository.upsert_provider_connection(existing.model_copy(update=fields))
            except Exception:
                if api_key is not None or forget_key:
                    if old_secret is None:
                        self.vault.delete_provider_secret(connection_id)
                    else:
                        self.vault.put_provider_secret(connection_id, old_secret)
                raise
        return existing.model_dump()

    def delete_connection(self, connection_id: str) -> bool:
        with self._write_lock:
            existing = self.repository.get_provider_connection(connection_id)
            if existing is None:
                return False
            if existing.provider in _NO_KEY_PROVIDERS:
                secret = None
            elif not _requires_key(existing.provider, existing.base_url) and not self.vault.status().unlocked:
                secret = None
            else:
                secret = self.vault.get_provider_secret(connection_id)
                if secret is not None:
                    self.vault.delete_provider_secret(connection_id)
            try:
                with self.repository.connection() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    for key in ("model_roles", "offline_model_roles"):
                        roles = _read_roles(conn, key)
                        remaining = {
                            role: assignment for role, assignment in roles.items()
                            if assignment.connection_id != connection_id
                        }
                        if remaining != roles:
                            _write_roles(conn, key, remaining)
                    conn.execute("DELETE FROM provider_connections WHERE id = ?", (connection_id,))
            except Exception:
                if secret is not None:
                    self.vault.put_provider_secret(connection_id, secret)
                raise
        return True

    def get_roles(self) -> dict[Role, RoleAssignment]:
        with self.repository.connection() as conn:
            return _read_roles(conn, self._role_key)

    def set_roles(self, roles: dict[Role, RoleAssignment]) -> dict[Role, RoleAssignment]:
        roles = _ROLE_MAP.validate_python(roles)
        with self._write_lock:
            for role, assignment in roles.items():
                connection = self._require_connection(assignment.connection_id)
                if self.offline:
                    validate_offline_provider(connection.provider, connection.base_url)
                self._ensure_capability(connection, _ROLE_CAPABILITIES[role])
            with self.repository.connection() as conn:
                _write_roles(conn, self._role_key, roles)
        return roles

    def resolve_role(self, role: Role) -> ResolvedRole:
        roles = self.get_roles()
        assignment = roles.get(role)
        using_analysis_fallback = role == "checker" and assignment is None
        if using_analysis_fallback:
            assignment = roles.get("analysis")
        if assignment is None:
            raise MissingRoleError(
                provider="connection", public_detail=f"Connect a model for {role} in Settings.",
            )
        connection = self._require_connection(assignment.connection_id)
        self._ensure_capability(connection, _ROLE_CAPABILITIES[role])
        return ResolvedRole(assignment, connection, self._build_adapter(connection), using_analysis_fallback)

    def learned(self, connection: ProviderConnection, assignment: RoleAssignment) -> Learned:
        """What this model has shown so far. Another model, key, address or setting starts from nothing."""
        key = (connection.id, connection.updated_at, assignment.model_dump_json())
        return self._learned.setdefault(key, Learned(thinking_tokens=thinking_tokens(assignment.params)))

    async def probe_unsaved_models(
        self,
        *,
        preset_id: str | None = None,
        provider: str | None = None,
        base_url: str | None = None,
        api_key: str = "",
    ) -> list[str]:
        def prepare() -> ProviderAdapter:
            preset = get_preset(preset_id) if preset_id is not None else None
            resolved_provider = provider
            resolved_url = base_url
            if preset is not None:
                if resolved_provider is not None and resolved_provider != preset.adapter:
                    raise CodedValueError("provider_preset_mismatch", "This preset uses a different provider adapter.")
                resolved_provider = preset.adapter
                resolved_url = resolved_url if resolved_url is not None else preset.base_url
            if resolved_provider not in _CAPABILITIES:
                raise CodedValueError("provider_unsupported", "Select a supported provider.")
            normalized_url = _base_url(resolved_url, resolved_provider)
            if self.offline:
                validate_offline_provider(resolved_provider, normalized_url)
            cleaned_key = api_key.strip()
            if _requires_key(resolved_provider, normalized_url) and not cleaned_key:
                raise CodedValueError("provider_api_key_required", "Enter an API key for this connection.")
            if resolved_provider in _NO_KEY_PROVIDERS and cleaned_key:
                raise CodedValueError(
                    "provider_api_key_not_supported",
                    "This local connection does not accept an API key.",
                )
            _validate_probe_models_url(
                normalized_url,
                preset=preset,
                api_key=cleaned_key,
                offline=self.offline,
                server_port=self.repository.settings.server_port,
                provider=resolved_provider,
            )
            now = datetime.now(timezone.utc)
            ephemeral = ProviderConnection(
                id="probe-unsaved",
                provider=resolved_provider,
                label="Probe",
                base_url=normalized_url,
                capabilities=list(_CAPABILITIES[resolved_provider]),
                created_at=now,
                updated_at=now,
            )
            return build_provider_adapter(
                ephemeral,
                api_key=cleaned_key or None,
                offline=self.offline,
                cli_paths=self.get_cli_paths(),
                storage_root=self.repository.settings.storage_root,
            )

        adapter = await asyncio.to_thread(prepare)
        return await adapter.discover_models()

    async def quick_connect_local(
        self,
        *,
        slots: Mapping[Role, QuickConnectSlot],
        overwrite_roles: bool = True,
        run_test: bool = False,
    ) -> tuple[list[dict], dict[Role, RoleAssignment], list[RoleTestResult]]:
        if not slots:
            raise CodedValueError("provider_model_required", "Select at least one role to configure.")

        def apply_sync() -> tuple[list[ProviderConnection], dict[Role, RoleAssignment], list[tuple[ProviderConnection, Role, RoleAssignment]]]:
            with self._write_lock:
                existing_list = self.repository.list_provider_connections()
                by_signature: dict[tuple[str, str | None], ProviderConnection] = {
                    (c.provider, c.base_url): c for c in existing_list
                }
                touched_connections: dict[str, ProviderConnection] = {}
                role_updates: list[tuple[Role, ProviderConnection, str, dict]] = []

                for role, slot in slots.items():
                    preset = get_preset(slot.preset_id)
                    provider_name = preset.adapter
                    if _requires_key(provider_name, slot.base_url or preset.base_url):
                        raise CodedValueError(
                            "provider_api_key_required",
                            "Quick local connect only supports zero-API-key local providers.",
                        )
                    normalized_url = _base_url(
                        slot.base_url if slot.base_url is not None else preset.base_url,
                        provider_name,
                    )
                    if self.offline:
                        validate_offline_provider(provider_name, normalized_url)
                    sig = (provider_name, normalized_url)
                    conn_obj = by_signature.get(sig)
                    if conn_obj is None:
                        now = datetime.now(timezone.utc)
                        conn_obj = ProviderConnection(
                            id=str(uuid4()),
                            provider=provider_name,
                            label=(slot.label or preset.label).strip(),
                            base_url=normalized_url,
                            capabilities=list(_CAPABILITIES[provider_name]),
                            created_at=now,
                            updated_at=now,
                        )
                        self.repository.upsert_provider_connection(conn_obj)
                        by_signature[sig] = conn_obj
                    self._ensure_capability(conn_obj, _ROLE_CAPABILITIES[role])
                    touched_connections[conn_obj.id] = conn_obj
                    params = dict(preset.params.get(role, {}))
                    if role == "checker" and not params and "analysis" in preset.params:
                        params = {
                            k: v
                            for k, v in preset.params["analysis"].items()
                            if k == "probe_timeout_s"
                        }
                    role_updates.append((role, conn_obj, slot.model.strip(), params))

                applied_pairs: list[tuple[ProviderConnection, Role, RoleAssignment]] = []
                with self.repository.connection() as db_conn:
                    db_conn.execute("BEGIN IMMEDIATE")
                    roles = _read_roles(db_conn, self._role_key)
                    for role, conn_obj, model_name, params in role_updates:
                        if overwrite_roles or role not in roles:
                            assignment = RoleAssignment(
                                connection_id=conn_obj.id,
                                model=model_name,
                                params=params,
                            )
                            roles[role] = assignment
                            applied_pairs.append((conn_obj, role, assignment))
                    _write_roles(db_conn, self._role_key, roles)
                return list(touched_connections.values()), roles, applied_pairs

        connections, updated_roles, applied_pairs = await asyncio.to_thread(apply_sync)
        test_results: list[RoleTestResult] = []
        if run_test and applied_pairs:
            test_results = list(
                await asyncio.gather(
                    *(self._test_role(conn_obj, role, binding) for conn_obj, role, binding in applied_pairs)
                )
            )
        return [c.model_dump() for c in connections], updated_roles, test_results
    async def discover_models(
        self, connection_id: str, capability: ProviderCapability | None = None,
    ) -> list[str]:
        def build_adapter() -> ProviderAdapter:
            connection = self._require_connection(connection_id)
            if capability is not None:
                self._ensure_capability(connection, capability)
            return self._build_adapter(connection)

        adapter = await asyncio.to_thread(build_adapter)
        return await adapter.discover_models(capability)

    async def test_connection(self, connection_id: str) -> list[RoleTestResult]:
        connection = await asyncio.to_thread(self._require_connection, connection_id)
        roles = await asyncio.to_thread(self.get_roles)
        selected = [(role, binding) for role, binding in roles.items() if binding.connection_id == connection_id]
        if not selected:
            # A service that has no work yet is tested with the models that its preset would use.
            offered = _assignments(connection, preset_of(connection.provider, connection.base_url), {}, None)
            selected = list(offered.items())
        if not selected:
            raise MissingRoleError(provider="connection", public_detail="Assign a model role before testing.")

        return await asyncio.gather(*(self._test_role(connection, role, binding) for role, binding in selected))

    async def test_runtime_models(self) -> list[RoleTestResult]:
        results = []
        roles: tuple[Role, ...] = ("live", "analysis", "checker", "vision", "embedding", "stt")
        for role in roles:
            if role == "stt" and self.offline:
                continue
            try:
                selected = await asyncio.to_thread(self.resolve_role, role)
            except ProviderError as error:
                results.append(RoleTestResult(
                    role=role, ok=False, latency_ms=0, code=provider_error_code(error),
                    message=error.public_detail,
                ))
                continue
            if selected.using_analysis_fallback:
                results.append(RoleTestResult(
                    role=role, ok=False, latency_ms=0, code="analysis_fallback",
                    message="Choose a separate model for independent checking.",
                ))
                continue
            results.append(await self._test_role(selected.connection, role, selected.assignment))
        return results

    async def _test_role(
        self, connection: ProviderConnection, role: Role, assignment: RoleAssignment,
    ) -> RoleTestResult:
        started = monotonic()
        learned = self.learned(connection, assignment)
        patience = 60.0 if learned.thinking_tokens else 12.0
        outer_timeout = max(20.0, _probe_timeout_s(assignment.params, default=patience) + 8.0)
        if _works_like_an_analysis(role, assignment):
            outer_timeout = 120.0
        try:
            async with asyncio.timeout(outer_timeout):
                adapter = await asyncio.to_thread(self._build_adapter, connection)
                message = await _probe_role(
                    adapter, role, assignment, learned, self.repository.settings.repo_root / "libs/prompts/v3",
                )
        except ProviderError as error:
            return RoleTestResult(
                role=role, ok=False, latency_ms=round((monotonic() - started) * 1000),
                code=provider_error_code(error), message=error.public_detail,
            )
        except TimeoutError:
            return RoleTestResult(
                role=role, ok=False, latency_ms=round((monotonic() - started) * 1000),
                code="provider_timeout", message="The connection test timed out.",
            )
        return RoleTestResult(
            role=role,
            ok=True,
            latency_ms=round((monotonic() - started) * 1000),
            code="stt_verified_silent" if message else "ok",
            message=message,
            left_out=[setting for setting in learned.refused if setting.partition(".")[0] in assignment.params],
        )

    async def preview_speech(
        self, connection_id: str, *, model: str, text: str, voice_id: str, speaking_rate: float,
    ) -> bytes:
        def prepare() -> ProviderAdapter:
            connection = self._require_connection(connection_id)
            self._ensure_capability(connection, ProviderCapability.tts)
            return self._build_adapter(connection)

        adapter = await asyncio.to_thread(prepare)
        return await _collect_speech(adapter, model=model, text=text, voice_id=voice_id, speed=speaking_rate)

    def save_assignment(
        self, *, space_id: str, capability: ProviderCapability,
        provider_connection_id: str, model_name: str,
    ) -> ModelAssignment:
        if self.repository.get_space(space_id) is None:
            raise ResourceNotFoundError("Study space not found.")
        connection = self._require_connection(provider_connection_id)
        self._ensure_capability(connection, capability)
        if not model_name.strip():
            raise CodedValueError("provider_model_required", "Enter a model name.")
        now = datetime.now(timezone.utc)
        existing = self._find_assignment(space_id, capability)
        return self.repository.upsert_model_assignment(ModelAssignment(
            id=existing.id if existing else str(uuid4()),
            space_id=space_id, capability=capability, provider_connection_id=provider_connection_id,
            model_name=model_name.strip(), created_at=existing.created_at if existing else now, updated_at=now,
        ))

    def delete_assignment(self, *, space_id: str, capability: ProviderCapability) -> bool:
        if self.repository.get_space(space_id) is None:
            raise ResourceNotFoundError("Study space not found.")
        return self.repository.delete_model_assignment(space_id=space_id, capability=capability)

    def resolve(self, *, space_id: str, capability: ProviderCapability) -> ResolvedProvider:
        assignment = self._find_assignment(space_id, capability)
        if assignment is None:
            raise MissingRoleError(
                provider="connection", public_detail=f"Connect a {capability.value} model for this study space.",
            )
        connection = self._require_connection(assignment.provider_connection_id)
        self._ensure_capability(connection, capability)
        return ResolvedProvider(assignment, connection, self._build_adapter(connection))

    def _find_assignment(self, space_id: str, capability: ProviderCapability) -> ModelAssignment | None:
        return next((
            item for item in self.repository.list_model_assignments(space_id)
            if item.capability == capability
        ), None)

    def _build_adapter(self, connection: ProviderConnection) -> ProviderAdapter:
        if self.offline:
            validate_offline_provider(connection.provider, connection.base_url)
        if connection.provider in _NO_KEY_PROVIDERS:
            secret = None
        elif not _requires_key(connection.provider, connection.base_url) and not self.vault.status().unlocked:
            secret = None
        else:
            secret = self.vault.get_provider_secret(connection.id)
            if secret is None and _requires_key(connection.provider, connection.base_url):
                raise MissingKeyError(
                    provider=connection.provider,
                    public_detail=f"The API key of {connection.label} is not saved on this computer. Enter it again.",
                )
        return build_provider_adapter(
            connection,
            api_key=secret,
            offline=self.offline,
            cli_paths=self.get_cli_paths(),
            storage_root=self.repository.settings.storage_root,
        )

    def _require_connection(self, connection_id: str) -> ProviderConnection:
        connection = self.repository.get_provider_connection(connection_id)
        if connection is None:
            raise ProviderConfigurationError(
                provider="connection", public_detail="Select a saved provider connection.",
            )
        return connection

    @staticmethod
    def _ensure_capability(connection: ProviderConnection, capability: ProviderCapability) -> None:
        if capability not in connection.capabilities:
            raise ProviderConfigurationError(
                provider=connection.provider, public_detail=f"This connection does not support {capability.value}.",
            )


def _assignments(
    connection: ProviderConnection, preset: ProviderPreset | None, chosen: Mapping[Role, str], use_for: list[Role] | None,
) -> dict[Role, RoleAssignment]:
    """Which model of this service does which work, with the settings of the preset for that work."""
    models = {role: model.strip() for role, model in (preset.models if preset else {}).items() if model}
    models.update({role: model.strip() for role, model in chosen.items() if model and model.strip()})
    result: dict[Role, RoleAssignment] = {}
    for role in models if use_for is None else use_for:
        # Checking is done like analysing, so a service without a model of its own for it uses that one.
        source: Role = "analysis" if role == "checker" and role not in models else role
        if source not in models:
            raise CodedValueError("provider_model_required", "Enter a model name.")
        result[role] = RoleAssignment(
            connection_id=connection.id, model=models[source], params=preset.params.get(source, {}) if preset else {},
        )
    return result


async def _collect_speech(adapter: ProviderAdapter, *, model: str, text: str, voice_id: str, speed: float) -> bytes:
    audio = bytearray()
    stream = adapter.synthesize_speech_stream(model=model, text=text, voice_id=voice_id, speed=speed)
    async with aclosing(stream):
        async for chunk in stream:
            if len(audio) + len(chunk) > PROVIDER_SPEECH_PREVIEW_MAX_BYTES:
                raise ProviderProtocolError(
                    provider=adapter.name, public_detail="The speech preview exceeded the size limit.",
                )
            audio.extend(chunk)
    if not audio or len(audio) % 2:
        raise ProviderProtocolError(provider=adapter.name, public_detail="The provider returned invalid speech audio.")
    return bytes(audio)


def _probe_png() -> str:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    red = b"\xe2\x33\x38"
    white = b"\xff\xff\xff"
    rows = b"".join(
        b"\x00" + (white * 12 + red * 40 + white * 12 if 12 <= y < 52 else white * 64)
        for y in range(64)
    )
    parts = [
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)),
        chunk(b"IDAT", zlib.compress(rows)),
        chunk(b"IEND", b""),
    ]
    return base64.b64encode(b"".join(parts)).decode()


def _works_like_an_analysis(role: Role, assignment: RoleAssignment) -> bool:
    # A model on this PC that is held to the form by a grammar is asked in its own way in the analysis.
    return role in ("analysis", "checker") and LOCAL_TAGGED_OUTPUT_PARAM not in assignment.params


async def _probe_role(
    adapter: ProviderAdapter, role: Role, assignment: RoleAssignment, learned: Learned, prompts: Path,
) -> str | None:
    model = assignment.model
    error = ProviderProtocolError(provider=adapter.name, public_detail=f"The {role} test returned no usable result.")
    if role == "embedding":
        vectors = await adapter.embed(model=model, texts=["Connection check"])
        if len(vectors) != 1 or not vectors[0]:
            raise error
    elif role == "tts":
        voice = assignment.params.get("voice_id", "alloy")
        if not isinstance(voice, str) or not voice.strip():
            raise ProviderConfigurationError(provider=adapter.name, public_detail="Set voice_id for this speech model.")
        await _collect_speech(adapter, model=model, text="语音连接测试。", voice_id=voice, speed=1)
    elif role == "stt":
        # Silence validates format, authentication and endpoint availability.
        transcript = await adapter.transcribe_pcm16(model=model, pcm16=bytes(16000), sample_rate_hz=16000)
        if not transcript.strip():
            return "Speech-to-text endpoint verified with silent audio."
    else:
        if not isinstance(adapter, LLMProvider):
            raise ProviderConfigurationError(provider=adapter.name, public_detail="Choose a chat-capable connection.")
        if _works_like_an_analysis(role, assignment):
            await solve_a_question(adapter, role, assignment, learned, prompts)
            return None
        content = (
            [{"type": "image", "mime": "image/png", "image_b64": _probe_png()},
             {"type": "text", "text": "What color is the square? Answer with one English color word."}]
            if role == "vision" else "Reply with one word to verify this connection."
        )
        request = build_request(
            assignment, provider=adapter.name, system="This is a connection check.",
            messages=[Message(role="user", content=content)], max_tokens=96, timeout_s=60,
        ).model_copy(update={"timeout_s": _probe_timeout_s(assignment.params, default=12.0)})
        answer = await visible_answer(adapter, request, learned)
        if role == "vision" and answer.casefold().strip(" .!*\"'`") != "red":
            raise ProviderProtocolError(
                provider=adapter.name, public_detail="The vision model could not identify the red square.",
            )
    return None
