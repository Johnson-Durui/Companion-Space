from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import ServiceContainer, get_container, require_owner
from app.api.local_session import _is_loopback_request, require_local_http
from app.llm.presets import ProviderPreset, Role, RoleAssignment, announced_end, list_presets
from app.providers.errors import ProviderConfigurationError, ProviderError, provider_error_code
from app.providers.factory import OFFLINE_PROVIDER_ROOTS, provider_runs_locally
from app.services.local_ai_scanner import (
    LocalEnvironmentScanResponse,
    ModelTag,
    infer_model_capabilities,
    recommend_models_for_list,
    scan_local_ai_environment,
)
from app.services.provider_registry import QuickConnectSlot, RoleTestResult
from app.voice.sherpa import ENGINE
from app.voice.stt import get_stt_engine
from app.voice.tts.engines import probe_voice_engines

router = APIRouter(dependencies=[Depends(require_owner)])
Container = Annotated[ServiceContainer, Depends(get_container)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ConnectionView(BaseModel):
    id: str
    provider: str
    label: str
    base_url: str | None
    capabilities: list[str]
    key_missing: bool = False
    created_at: datetime
    updated_at: datetime


class ConnectionPatch(BaseModel):
    label: Label | None = None
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str | None = Field(default=None, max_length=4096)


class ConnectionCreate(BaseModel):
    provider: str | None = Field(default=None, max_length=100)
    preset_id: str | None = Field(default=None, max_length=100)
    label: Label | None = None
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str = Field(default="", max_length=4096)
    role_models: dict[Role, str] | None = Field(
        default=None, description="Models that the learner picked. They go before those of the preset.",
    )
    use_for: list[Role] | None = Field(
        default=None,
        description="The work this service was added for, taken over from another service if need be. "
        "Without it the service gets only work that no service does yet.",
    )
    overwrite_roles: bool = False


class ModelList(BaseModel):
    models: list[str]


class LocalCliPathsUpdate(BaseModel):
    paths: dict[str, str | None] = Field(default_factory=dict)


class LocalCliPathsView(BaseModel):
    paths: dict[str, str]


class ProbeModelsRequest(BaseModel):
    preset_id: str | None = Field(default=None, max_length=100)
    provider: str | None = Field(default=None, max_length=100)
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str = Field(default="", max_length=4096)


class ProbeModelsResponse(BaseModel):
    models: list[str]
    capabilities: dict[str, list[ModelTag]] = Field(default_factory=dict)
    recommended_models: dict[Role, str] = Field(default_factory=dict)


class LocalQuickConnectRequest(BaseModel):
    slots: dict[Role, QuickConnectSlot]
    overwrite_roles: bool = True
    run_test: bool = False


class LocalQuickConnectResponse(BaseModel):
    connections: list[ConnectionView]
    roles: dict[Role, RoleAssignment]
    test_results: list[RoleTestResult] = Field(default_factory=list)


@router.get("/providers/presets", response_model=list[ProviderPreset])
def get_presets(container: Container) -> list[ProviderPreset]:
    return [
        preset for preset in list_presets()
        if not container.settings.offline_mode
        or (preset.adapter in OFFLINE_PROVIDER_ROOTS and (
            preset.id == "custom" or provider_runs_locally(preset.adapter, preset.base_url)
        ))
    ]


@router.get("/providers/local-scan", response_model=LocalEnvironmentScanResponse)
async def scan_local_environment(
    request: Request,
    container: Container,
    deep: bool = True,
) -> LocalEnvironmentScanResponse:
    result = await scan_local_ai_environment(
        container.settings,
        container.repository,
        deep_probe=deep,
    )
    if not _is_loopback_request(request):
        return result.model_copy(
            update={
                "cli_subscriptions": [
                    entry.model_copy(update={"executable_path": None, "custom_path": None})
                    for entry in result.cli_subscriptions
                ]
            }
        )
    return result


@router.get("/providers/local-cli-paths", response_model=LocalCliPathsView)
def get_local_cli_paths(request: Request, container: Container) -> LocalCliPathsView:
    if not _is_loopback_request(request):
        return LocalCliPathsView(paths={})
    return LocalCliPathsView(paths=container.providers.get_cli_paths())


@router.put("/providers/local-cli-paths", response_model=LocalCliPathsView)
def put_local_cli_paths(
    payload: LocalCliPathsUpdate,
    request: Request,
    container: Container,
) -> LocalCliPathsView:
    require_local_http(request, container)
    try:
        updated = container.providers.set_cli_paths(payload.paths)
    except ProviderError as error:
        raise HTTPException(
            400,
            detail={"code": provider_error_code(error), "message": error.public_detail},
        ) from error
    return LocalCliPathsView(paths=updated)


@router.post("/providers/probe-models", response_model=ProbeModelsResponse)
async def probe_unsaved_models(payload: ProbeModelsRequest, container: Container) -> ProbeModelsResponse:
    models = await container.providers.probe_unsaved_models(
        preset_id=payload.preset_id,
        provider=payload.provider,
        base_url=payload.base_url,
        api_key=payload.api_key,
    )
    caps = {m: infer_model_capabilities(m) for m in models}
    rec = recommend_models_for_list(models, capabilities_by_model=caps)
    return ProbeModelsResponse(models=models, capabilities=caps, recommended_models=rec)


@router.post("/providers/local-quick-connect", response_model=LocalQuickConnectResponse)
async def quick_connect_local(
    payload: LocalQuickConnectRequest,
    container: Container,
) -> LocalQuickConnectResponse:
    try:
        connections, roles, test_results = await container.providers.quick_connect_local(
            slots=payload.slots,
            overwrite_roles=payload.overwrite_roles,
            run_test=payload.run_test,
        )
    except ProviderConfigurationError as error:
        raise HTTPException(
            400,
            detail={"code": provider_error_code(error), "message": error.public_detail},
        ) from error
    return LocalQuickConnectResponse(
        connections=connections,
        roles=roles,
        test_results=test_results,
    )


@router.get("/providers/connections", response_model=list[ConnectionView])
def get_connections(container: Container):
    return container.providers.list_connections()


@router.get("/providers/connections/{connection_id}", response_model=ConnectionView)
def get_connection(connection_id: str, container: Container):
    connection = container.providers.get_connection(connection_id)
    if connection is None:
        raise HTTPException(404, detail={"code": "provider_connection_not_found", "message": "Model connection not found"})
    return connection


@router.post("/providers/connections", response_model=ConnectionView, status_code=201)
def create_connection(payload: ConnectionCreate, container: Container):
    try:
        return container.providers.save_connection(**payload.model_dump())
    except ProviderConfigurationError as error:
        raise HTTPException(400, detail={"code": provider_error_code(error), "message": error.public_detail}) from error


@router.patch("/providers/connections/{connection_id}", response_model=ConnectionView)
def patch_connection(connection_id: str, payload: ConnectionPatch, container: Container):
    get_connection(connection_id, container)
    try:
        return container.providers.update_connection(connection_id, **payload.model_dump(exclude_unset=True))
    except ProviderConfigurationError as error:
        raise HTTPException(400, detail={"code": provider_error_code(error), "message": error.public_detail}) from error


@router.delete("/providers/connections/{connection_id}", status_code=204)
def delete_connection(connection_id: str, container: Container) -> Response:
    if not container.providers.delete_connection(connection_id):
        raise HTTPException(404, detail={"code": "provider_connection_not_found", "message": "Model connection not found"})
    return Response(status_code=204)


@router.get("/providers/connections/{connection_id}/models", response_model=ModelList)
async def discover_models(connection_id: str, container: Container) -> ModelList:
    return ModelList(models=await container.gateway.discover_models(connection_id))


@router.post("/providers/connections/{connection_id}/test", response_model=list[RoleTestResult])
async def test_connection(connection_id: str, container: Container):
    return await container.gateway.test_connection(connection_id)


class RuntimeCapability(BaseModel):
    state: Literal["configured", "ready", "missing", "blocked", "analysis_fallback"]
    label: str | None = None
    model: str | None = None
    local: bool | None = None
    reason_code: str | None = None
    ends_on: date | None = Field(default=None, description="The day on which the vendor switches this model off.")
    replacement: str | None = Field(default=None, description="The model to use instead.")


class RuntimeStatus(BaseModel):
    mode: Literal["online", "offline"]
    capabilities: dict[str, RuntimeCapability]


def _model_capability(container: ServiceContainer, role: Role) -> RuntimeCapability:
    try:
        resolved = container.providers.resolve_role(role)
    except ProviderError as exc:
        code = provider_error_code(exc)
        return RuntimeCapability(
            state="missing" if code == "model_role_missing" else "blocked",
            reason_code=code,
        )
    connection = resolved.connection
    ending = announced_end(connection.provider, connection.base_url, resolved.assignment.model)
    return RuntimeCapability(
        state="analysis_fallback" if resolved.using_analysis_fallback else "configured",
        label=connection.label,
        model=resolved.assignment.model,
        local=provider_runs_locally(connection.provider, connection.base_url),
        reason_code="analysis_fallback" if resolved.using_analysis_fallback else None,
        ends_on=ending.on if ending else None,
        replacement=ending.instead if ending else None,
    )


@router.get("/settings/runtime", response_model=RuntimeStatus)
async def get_runtime_status(container: Container, refresh: bool = False) -> RuntimeStatus:
    roles: tuple[Role, ...] = ("live", "analysis", "checker", "vision", "embedding")
    caps = {role: await asyncio.to_thread(_model_capability, container, role) for role in roles}
    stt_engine = await asyncio.to_thread(get_stt_engine, container.repository)
    if stt_engine == ENGINE:
        stt_ready = container.local_stt.runtime_available() and container.local_stt.model_available()
        caps["stt"] = RuntimeCapability(
            state="ready" if stt_ready else "missing", label="SenseVoice", local=True,
        )
    else:
        caps["stt"] = await asyncio.to_thread(_model_capability, container, "stt")

    status = await probe_voice_engines(container, force=refresh)
    engine = status["active_engine"]
    active = next((probe for probe in status["engines"] if probe["engine"] == engine), None)
    caps["tts"] = RuntimeCapability(
        state=("configured" if engine == "edge" else "ready") if active and active["ready"] else "missing",
        label=str(engine),
        model=active.get("model") if active else None,
        local=not status["leaves_this_pc"],
    )
    return RuntimeStatus(mode="offline" if container.settings.offline_mode else "online", capabilities=caps)


@router.post("/settings/runtime/test", response_model=list[RoleTestResult])
async def test_runtime_models(container: Container) -> list[RoleTestResult]:
    results = await container.providers.test_runtime_models()
    if await asyncio.to_thread(get_stt_engine, container.repository) == ENGINE:
        ready = container.local_stt.runtime_available() and container.local_stt.model_available()
        results = [result for result in results if result.role != "stt"]
        results.append(RoleTestResult(role="stt", ok=ready, latency_ms=0, code="local_stt_installed" if ready else "model_role_missing"))
    return results


@router.get("/settings/model-roles", response_model=dict[Role, RoleAssignment])
def get_model_roles(container: Container):
    return container.providers.get_roles()


@router.put("/settings/model-roles", response_model=dict[Role, RoleAssignment])
def put_model_roles(payload: dict[Role, RoleAssignment], container: Container):
    return container.providers.set_roles(payload)
