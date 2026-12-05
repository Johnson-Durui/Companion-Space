from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from pathlib import Path
import shutil
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.llm.presets import Role
from app.providers.antigravity_acp import DEFAULT_ANTIGRAVITY_MODELS, AntigravityACPProvider
from app.providers.claude_cli import DEFAULT_CLAUDE_CLI_MODELS, probe_claude_auth_status
from app.providers.cli_utils import (
    CLI_ENV_VARS,
    CLI_PROVIDER_NAMES,
    LOCAL_CLI_PATHS_KEY,
    CliId,
    build_cli_argv,
    is_vscode_copilot_shim_path,
    is_vscode_copilot_stub_output,
    iter_platform_cli_candidates,
    resolve_cli_scratch_dir,
    subprocess_windows_creationflags,
    terminate_cli_process,
    validate_custom_cli_path,
)
from app.providers.codex_app_server import DEFAULT_CODEX_MODELS, CodexAppServerProvider
from app.providers.copilot_cli import DEFAULT_COPILOT_MODELS, CopilotCLIProvider
from app.providers.errors import ProviderAuthenticationError, ProviderError
from app.providers.gemini_cli import DEFAULT_GEMINI_CLI_MODELS, has_gemini_cli_local_auth
from app.services.repository import SQLiteRepository
from app.services.settings_store import get_setting

AuthState = Literal["logged_in", "logged_out", "unknown", "not_installed"]
CliStatusCode = Literal[
    "ready",
    "cli_not_logged_in",
    "cli_not_installed",
    "vscode_shim_only",
    "offline_mode_blocked",
    "binary_check_failed",
]
ModelTag = Literal["chat", "vision", "embedding"]

_EMBEDDING_MARKERS = (
    "embed",
    "bge-",
    "bge_",
    "gte-",
    "e5-",
    "jina-embeddings",
    "text-embedding",
    "arctic-embed",
)
_VISION_MARKERS = (
    "-vl",
    "_vl",
    "vl-",
    "vl:",
    "qwen2.5vl",
    "qwen3-vl",
    "qwen2-vl",
    "vision",
    "llava",
    "minicpm-v",
    "pixtral",
    "gemma3",
    "gemma-3",
    "moondream",
    "internvl",
    "glm-4v",
    "glm-4.6v",
    "kimi-vl",
    "gpt-4o",
    "gpt-4.1",
    "gpt-5",
    "gpt-6",
    "claude-",
    "sonnet",
    "opus",
    "haiku",
    "gemini-",
)


class LocalCliDiagnostic(BaseModel):
    cli_id: CliId
    preset_id: str
    adapter: str
    label: str
    installed: bool
    executable_path: str | None = None
    custom_path: str | None = None
    env_var: str
    version: str | None = None
    auth_state: AuthState
    available_in_current_mode: bool = True
    status_code: CliStatusCode
    models: list[str] = Field(default_factory=list)
    recommended_models: dict[Role, str] = Field(default_factory=dict)
    login_command: str
    install_command: str
    install_url: str


class LocalRuntimeModelInfo(BaseModel):
    id: str
    capabilities: list[ModelTag] = Field(default_factory=list)


class LocalRuntimeDiagnostic(BaseModel):
    runtime_id: str
    preset_id: str
    adapter: str
    label: str
    base_url: str
    reachable: bool
    models: list[LocalRuntimeModelInfo] = Field(default_factory=list)
    recommended_models: dict[Role, str] = Field(default_factory=dict)
    install_url: str | None = None


class RecommendedRoleSlot(BaseModel):
    source_kind: Literal["cli", "runtime"]
    preset_id: str
    adapter: str
    label: str
    base_url: str | None = None
    model: str


class LocalEnvironmentScanResponse(BaseModel):
    offline_mode: bool
    cli_subscriptions: list[LocalCliDiagnostic]
    local_runtimes: list[LocalRuntimeDiagnostic]
    recommended_plan: dict[Role, RecommendedRoleSlot] = Field(default_factory=dict)
    independent_checker_ready: bool = False


_CLI_METADATA: tuple[dict[str, Any], ...] = (
    {
        "cli_id": "antigravity",
        "preset_id": "antigravity",
        "label": "Antigravity 本机订阅",
        "default_models": DEFAULT_ANTIGRAVITY_MODELS,
        "login_command": "agy",
        "install_command": "agy install",
        "install_url": "https://antigravity.google/docs/cli/reference.md",
    },
    {
        "cli_id": "claude-code",
        "preset_id": "claude-code",
        "label": "Claude Code 本机订阅",
        "default_models": DEFAULT_CLAUDE_CLI_MODELS,
        "login_command": "claude auth login",
        "install_command": "npm install -g @anthropic-ai/claude-code",
        "install_url": "https://docs.anthropic.com/en/docs/claude-code/cli-reference",
    },
    {
        "cli_id": "codex",
        "preset_id": "codex",
        "label": "ChatGPT / Codex 本机订阅",
        "default_models": DEFAULT_CODEX_MODELS,
        "login_command": "codex login",
        "install_command": "npm install -g @openai/codex",
        "install_url": "https://developers.openai.com/codex/cli",
    },
    {
        "cli_id": "gemini-cli",
        "preset_id": "gemini-cli",
        "label": "Gemini CLI 本机订阅",
        "default_models": DEFAULT_GEMINI_CLI_MODELS,
        "login_command": "gemini",
        "install_command": "npm install -g @google/gemini-cli",
        "install_url": "https://geminicli.com/docs/cli/headless",
    },
    {
        "cli_id": "copilot-cli",
        "preset_id": "copilot-cli",
        "label": "GitHub Copilot 本机订阅",
        "default_models": DEFAULT_COPILOT_MODELS,
        "login_command": "copilot login",
        "install_command": "npm install -g @github/copilot",
        "install_url": "https://docs.github.com/en/copilot/how-tos/copilot-cli",
    },
)


def infer_model_capabilities(
    model_id: str,
    *,
    ollama_families: Sequence[str] | None = None,
) -> list[ModelTag]:
    lowered = model_id.strip().lower()
    fams = {f.lower() for f in (ollama_families or ())}
    if any(marker in lowered for marker in _EMBEDDING_MARKERS) or "bert" in fams or "nomic-bert" in fams:
        return ["embedding"]
    has_vision = (
        any(marker in lowered for marker in _VISION_MARKERS)
        or "clip" in fams
        or "mllama" in fams
        or any("vl" in fam or "vision" in fam for fam in fams)
    )
    if has_vision:
        return ["chat", "vision"]
    return ["chat"]


def recommend_models_for_list(
    model_ids: Sequence[str],
    *,
    capabilities_by_model: Mapping[str, Sequence[ModelTag]] | None = None,
    assume_all_vision: bool = False,
) -> dict[Role, str]:
    cleaned = [m.strip() for m in model_ids if isinstance(m, str) and m.strip()]
    if not cleaned:
        return {}

    caps_map: dict[str, list[ModelTag]] = {}
    for model_id in cleaned:
        if capabilities_by_model and model_id in capabilities_by_model:
            caps_map[model_id] = list(capabilities_by_model[model_id])
        elif assume_all_vision:
            caps_map[model_id] = ["chat", "vision"]
        else:
            caps_map[model_id] = infer_model_capabilities(model_id)

    chat_models = [m for m in cleaned if "chat" in caps_map[m]]
    vision_models = [m for m in cleaned if "vision" in caps_map[m]]
    embed_models = [m for m in cleaned if "embedding" in caps_map[m]]

    rec: dict[Role, str] = {}
    if chat_models:
        live_choice = _pick_preferred_live_model(chat_models)
        analysis_choice = _pick_preferred_analysis_model(chat_models, default=live_choice)
        rec["live"] = live_choice
        rec["analysis"] = analysis_choice
        distinct_checker = _pick_distinct_checker_model(chat_models, primary=analysis_choice)
        if distinct_checker:
            rec["checker"] = distinct_checker
    if vision_models:
        rec["vision"] = _pick_preferred_live_model(vision_models)
    if embed_models:
        rec["embedding"] = embed_models[0]
    return rec


def _model_family(model_id: str) -> str:
    lowered = model_id.lower()
    if "claude" in lowered or lowered in {"sonnet", "opus", "haiku"}:
        return "claude"
    if "gemini" in lowered:
        return "gemini"
    if lowered.startswith(("gpt-", "o1", "o3", "o4")):
        return "openai"
    if "qwen" in lowered:
        return "qwen"
    if "deepseek" in lowered:
        return "deepseek"
    if "llama" in lowered:
        return "llama"
    if "glm" in lowered:
        return "glm"
    return lowered.split(":", 1)[0].split("-", 1)[0]


def _pick_preferred_live_model(candidates: Sequence[str]) -> str:
    for preferred in ("sonnet", "gemini-2.5-flash", "gemini-4-hydrogen-low", "gpt-6.2-astra", "claude-sonnet-4.5"):
        if preferred in candidates:
            return preferred
    for item in candidates:
        low = item.lower()
        if any(fast in low for fast in ("flash", "low", "sonnet", "mini", "lite")):
            return item
    return candidates[0]


def _pick_preferred_analysis_model(candidates: Sequence[str], *, default: str) -> str:
    for preferred in (
        "gemini-4-hydrogen-medium",
        "gemini-2.5-pro",
        "sonnet",
        "gpt-6.2-astra",
        "claude-sonnet-4.5",
    ):
        if preferred in candidates:
            return preferred
    for item in candidates:
        low = item.lower()
        if any(strong in low for strong in ("medium", "pro", "opus", "sonnet", "max")):
            return item
    return default


def _pick_distinct_checker_model(candidates: Sequence[str], *, primary: str) -> str | None:
    if len(candidates) < 2:
        return None
    primary_family = _model_family(primary)
    for item in candidates:
        if item != primary and _model_family(item) != primary_family:
            return item
    for item in candidates:
        if item != primary:
            return item
    return None


async def _run_quick_cmd(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: float = 4.0,
) -> tuple[int | None, str, str]:
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=subprocess_windows_creationflags(),
        )
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return (
            proc.returncode,
            out_b.decode("utf-8", errors="replace").strip(),
            err_b.decode("utf-8", errors="replace").strip(),
        )
    except (OSError, TimeoutError):
        await terminate_cli_process(proc, wait_timeout=1.0)
        return None, "", ""


def _sanitize_version(stdout: str, stderr: str) -> str | None:
    for text in (stdout, stderr):
        for line in text.splitlines():
            cleaned = line.strip()
            if cleaned and not is_vscode_copilot_stub_output(cleaned):
                # Strip anything resembling an email or path token
                if "@" in cleaned and " " not in cleaned:
                    continue
                return cleaned[:80]
    return None


def _has_codex_local_auth_file(home_dir: Path | None = None) -> bool | None:
    home = home_dir or Path.home()
    codex_dir = home / ".codex"
    auth_file = codex_dir / "auth.json"
    try:
        if auth_file.is_file() and auth_file.stat().st_size > 10:
            return True
        if not codex_dir.exists():
            return False
    except OSError:
        return None
    return None


async def _probe_copilot_auth(cwd: Path, home_dir: Path | None = None) -> AuthState:
    home = home_dir or Path.home()
    copilot_dir = home / ".copilot"
    try:
        if copilot_dir.is_dir():
            for name in ("config.json", "hosts.json", "apps.json"):
                candidate = copilot_dir / name
                if candidate.is_file() and candidate.stat().st_size > 10:
                    return "logged_in"
    except OSError:
        pass
    gh_bin = shutil.which("gh")
    if gh_bin:
        rc, _, _ = await _run_quick_cmd(
            build_cli_argv(gh_bin, ("auth", "status")),
            cwd=cwd,
            timeout=3.5,
        )
        if rc == 0:
            return "logged_in"
    return "unknown"


async def _scan_single_cli(
    meta: Mapping[str, Any],
    *,
    custom_paths: Mapping[str, str],
    settings: Settings,
    deep_probe: bool = True,
) -> LocalCliDiagnostic:
    cli_id: CliId = meta["cli_id"]
    adapter = CLI_PROVIDER_NAMES[cli_id]
    env_var = CLI_ENV_VARS[cli_id]
    custom_path = custom_paths.get(cli_id)
    default_models = list(meta["default_models"])
    available_in_mode = not settings.offline_mode

    scratch = resolve_cli_scratch_dir(
        f"scan-{cli_id}",
        storage_root=settings.storage_root,
        provider=adapter,
    )

    # Locate candidate binary strictly through validated paths without raising
    executable: str | None = None
    if custom_path and custom_path.strip():
        try:
            executable = validate_custom_cli_path(custom_path, cli_id=cli_id)
        except ProviderError:
            executable = None
    if executable is None:
        import os

        env_val = os.environ.get(env_var, "").strip()
        if env_val:
            try:
                executable = validate_custom_cli_path(env_val, cli_id=cli_id)
            except ProviderError:
                executable = None
    if executable is None:
        candidates = iter_platform_cli_candidates(cli_id)
        if candidates:
            executable = candidates[0]

    if executable is None:
        return LocalCliDiagnostic(
            cli_id=cli_id,
            preset_id=meta["preset_id"],
            adapter=adapter,
            label=meta["label"],
            installed=False,
            executable_path=None,
            custom_path=custom_path,
            env_var=env_var,
            version=None,
            auth_state="not_installed",
            available_in_current_mode=available_in_mode,
            status_code="cli_not_installed",
            models=default_models,
            recommended_models=recommend_models_for_list(default_models, assume_all_vision=True),
            login_command=meta["login_command"],
            install_command=meta["install_command"],
            install_url=meta["install_url"],
        )

    rc, ver_out, ver_err = await _run_quick_cmd(
        build_cli_argv(executable, ("--version",)),
        cwd=scratch,
        timeout=4.0,
    )
    combined_ver = f"{ver_out}\n{ver_err}"
    if cli_id == "copilot-cli" and (
        is_vscode_copilot_stub_output(combined_ver)
        or (rc not in {0, None} and is_vscode_copilot_shim_path(executable))
    ):
        return LocalCliDiagnostic(
            cli_id=cli_id,
            preset_id=meta["preset_id"],
            adapter=adapter,
            label=meta["label"],
            installed=False,
            executable_path=executable,
            custom_path=custom_path,
            env_var=env_var,
            version=None,
            auth_state="not_installed",
            available_in_current_mode=available_in_mode,
            status_code="vscode_shim_only",
            models=default_models,
            recommended_models=recommend_models_for_list(default_models, assume_all_vision=True),
            login_command=meta["login_command"],
            install_command=meta["install_command"],
            install_url=meta["install_url"],
        )

    if rc not in {0, None} and not ver_out:
        return LocalCliDiagnostic(
            cli_id=cli_id,
            preset_id=meta["preset_id"],
            adapter=adapter,
            label=meta["label"],
            installed=False,
            executable_path=executable,
            custom_path=custom_path,
            env_var=env_var,
            version=None,
            auth_state="not_installed",
            available_in_current_mode=available_in_mode,
            status_code="binary_check_failed",
            models=default_models,
            recommended_models=recommend_models_for_list(default_models, assume_all_vision=True),
            login_command=meta["login_command"],
            install_command=meta["install_command"],
            install_url=meta["install_url"],
        )

    version = _sanitize_version(ver_out, ver_err)
    auth_state: AuthState = "unknown"
    discovered_models: list[str] = list(default_models)

    if not settings.offline_mode:
        if cli_id == "claude-code":
            logged_in, _ = await probe_claude_auth_status(executable, cwd=scratch, timeout=5.0)
            if logged_in is True:
                auth_state = "logged_in"
            elif logged_in is False:
                auth_state = "logged_out"
        elif cli_id == "antigravity" and deep_probe:
            try:
                agy_provider = AntigravityACPProvider(
                    timeout=8.0,
                    custom_cli_path=executable,
                    storage_root=settings.storage_root,
                )
                live_models = await asyncio.wait_for(agy_provider.discover_models(), timeout=8.0)
                if live_models:
                    discovered_models = live_models
                auth_state = "logged_in"
            except ProviderAuthenticationError:
                auth_state = "logged_out"
            except Exception:
                auth_state = "unknown"
        elif cli_id == "codex":
            has_auth = _has_codex_local_auth_file()
            if has_auth is False:
                auth_state = "logged_out"
            elif deep_probe:
                try:
                    codex_provider = CodexAppServerProvider(
                        timeout=8.0,
                        custom_cli_path=executable,
                        storage_root=settings.storage_root,
                    )
                    live_models = await asyncio.wait_for(codex_provider.discover_models(), timeout=8.0)
                    if live_models:
                        discovered_models = live_models
                    auth_state = "logged_in"
                except ProviderAuthenticationError:
                    auth_state = "logged_out"
                except Exception:
                    auth_state = "logged_in" if has_auth is True else "unknown"
            elif has_auth is True:
                auth_state = "logged_in"
        elif cli_id == "gemini-cli":
            has_gem = has_gemini_cli_local_auth()
            if has_gem is True:
                auth_state = "logged_in"
            elif has_gem is False:
                auth_state = "logged_out"
        elif cli_id == "copilot-cli":
            auth_state = await _probe_copilot_auth(scratch)
            if deep_probe and auth_state == "logged_in":
                try:
                    cop_provider = CopilotCLIProvider(
                        timeout=7.0,
                        custom_cli_path=executable,
                        storage_root=settings.storage_root,
                    )
                    live_models = await asyncio.wait_for(cop_provider.discover_models(), timeout=7.0)
                    if live_models:
                        discovered_models = live_models
                except ProviderAuthenticationError:
                    auth_state = "logged_out"
                except Exception:
                    pass

    if not available_in_mode:
        status_code: CliStatusCode = "offline_mode_blocked"
    elif auth_state == "logged_out":
        status_code = "cli_not_logged_in"
    else:
        status_code = "ready"

    return LocalCliDiagnostic(
        cli_id=cli_id,
        preset_id=meta["preset_id"],
        adapter=adapter,
        label=meta["label"],
        installed=True,
        executable_path=executable,
        custom_path=custom_path,
        env_var=env_var,
        version=version,
        auth_state=auth_state,
        available_in_current_mode=available_in_mode,
        status_code=status_code,
        models=discovered_models,
        recommended_models=recommend_models_for_list(discovered_models, assume_all_vision=True),
        login_command=meta["login_command"],
        install_command=meta["install_command"],
        install_url=meta["install_url"],
    )


async def _probe_local_runtime(
    *,
    runtime_id: str,
    preset_id: str,
    adapter: str,
    label: str,
    base_url: str,
    install_url: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LocalRuntimeDiagnostic:
    ollama_families_by_id: dict[str, list[str]] = {}
    parsed = urlsplit(base_url)
    root_origin = f"{parsed.scheme}://{parsed.netloc}"

    try:
        async with httpx.AsyncClient(
            timeout=1.8,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            if adapter == "ollama":
                try:
                    tags_resp = await client.get(f"{root_origin}/api/tags")
                    if tags_resp.status_code == 200:
                        tags_json = tags_resp.json()
                        if isinstance(tags_json, dict) and isinstance(tags_json.get("models"), list):
                            for item in tags_json["models"]:
                                if not isinstance(item, dict):
                                    continue
                                name = item.get("name") or item.get("model")
                                details = item.get("details")
                                fams = details.get("families") if isinstance(details, dict) else None
                                if isinstance(name, str) and name.strip():
                                    ollama_families_by_id[name.strip()] = (
                                        [str(f) for f in fams if isinstance(f, str)]
                                        if isinstance(fams, list)
                                        else []
                                    )
                except (httpx.HTTPError, ValueError):
                    pass

            resp = await client.get(f"{base_url.rstrip('/')}/models")
            if resp.status_code != 200:
                return LocalRuntimeDiagnostic(
                    runtime_id=runtime_id,
                    preset_id=preset_id,
                    adapter=adapter,
                    label=label,
                    base_url=base_url,
                    reachable=False,
                    install_url=install_url,
                )
            payload = resp.json()
    except (httpx.HTTPError, ValueError, OSError):
        return LocalRuntimeDiagnostic(
            runtime_id=runtime_id,
            preset_id=preset_id,
            adapter=adapter,
            label=label,
            base_url=base_url,
            reachable=False,
            install_url=install_url,
        )

    raw_data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_data, list):
        return LocalRuntimeDiagnostic(
            runtime_id=runtime_id,
            preset_id=preset_id,
            adapter=adapter,
            label=label,
            base_url=base_url,
            reachable=False,
            install_url=install_url,
        )

    model_infos: list[LocalRuntimeModelInfo] = []
    caps_by_id: dict[str, list[ModelTag]] = {}
    seen_ids: set[str] = set()
    for entry in raw_data:
        if not isinstance(entry, dict):
            continue
        mid = entry.get("id")
        if not isinstance(mid, str) or not mid.strip() or mid.strip() in seen_ids:
            continue
        clean_id = mid.strip()
        seen_ids.add(clean_id)
        caps = infer_model_capabilities(
            clean_id,
            ollama_families=ollama_families_by_id.get(clean_id),
        )
        caps_by_id[clean_id] = caps
        model_infos.append(LocalRuntimeModelInfo(id=clean_id, capabilities=caps))

    rec = recommend_models_for_list(
        [m.id for m in model_infos],
        capabilities_by_model=caps_by_id,
        assume_all_vision=False,
    )
    return LocalRuntimeDiagnostic(
        runtime_id=runtime_id,
        preset_id=preset_id,
        adapter=adapter,
        label=label,
        base_url=base_url,
        reachable=True,
        models=model_infos,
        recommended_models=rec,
        install_url=install_url,
    )


def _compute_recommended_plan(
    *,
    clis: Sequence[LocalCliDiagnostic],
    runtimes: Sequence[LocalRuntimeDiagnostic],
    offline_mode: bool,
) -> tuple[dict[Role, RecommendedRoleSlot], bool]:
    ready_clis = [
        c
        for c in clis
        if not offline_mode and c.installed and c.available_in_current_mode and c.auth_state == "logged_in"
    ]
    if not ready_clis and not offline_mode:
        # Fallback to installed CLIs with unknown auth state if none confirmed logged_in yet
        ready_clis = [
            c
            for c in clis
            if c.installed and c.available_in_current_mode and c.auth_state == "unknown"
        ]

    ready_runtimes = [r for r in runtimes if r.reachable and r.recommended_models.get("live")]

    plan: dict[Role, RecommendedRoleSlot] = {}
    independent_checker = False

    if ready_clis:
        primary = ready_clis[0]
        for role in ("live", "analysis", "vision"):
            model = primary.recommended_models.get(role)  # type: ignore[arg-type]
            if model:
                plan[role] = RecommendedRoleSlot(  # type: ignore[index]
                    source_kind="cli",
                    preset_id=primary.preset_id,
                    adapter=primary.adapter,
                    label=primary.label,
                    base_url=None,
                    model=model,
                )
        # Prefer a second independent provider for `checker` if available!
        if len(ready_clis) >= 2:
            secondary = ready_clis[1]
            sec_model = secondary.recommended_models.get("analysis") or secondary.recommended_models.get("live")
            if sec_model:
                plan["checker"] = RecommendedRoleSlot(
                    source_kind="cli",
                    preset_id=secondary.preset_id,
                    adapter=secondary.adapter,
                    label=secondary.label,
                    base_url=None,
                    model=sec_model,
                )
                independent_checker = True
        elif ready_runtimes:
            rt = ready_runtimes[0]
            rt_model = rt.recommended_models.get("analysis") or rt.recommended_models.get("live")
            if rt_model:
                plan["checker"] = RecommendedRoleSlot(
                    source_kind="runtime",
                    preset_id=rt.preset_id,
                    adapter=rt.adapter,
                    label=rt.label,
                    base_url=rt.base_url,
                    model=rt_model,
                )
                independent_checker = True
        elif "checker" in primary.recommended_models:
            plan["checker"] = RecommendedRoleSlot(
                source_kind="cli",
                preset_id=primary.preset_id,
                adapter=primary.adapter,
                label=primary.label,
                base_url=None,
                model=primary.recommended_models["checker"],
            )
            independent_checker = True

    elif ready_runtimes:
        primary_rt = ready_runtimes[0]
        for role in ("live", "analysis", "vision"):
            model = primary_rt.recommended_models.get(role)  # type: ignore[arg-type]
            if model:
                plan[role] = RecommendedRoleSlot(  # type: ignore[index]
                    source_kind="runtime",
                    preset_id=primary_rt.preset_id,
                    adapter=primary_rt.adapter,
                    label=primary_rt.label,
                    base_url=primary_rt.base_url,
                    model=model,
                )
        if len(ready_runtimes) >= 2:
            sec_rt = ready_runtimes[1]
            sec_model = sec_rt.recommended_models.get("analysis") or sec_rt.recommended_models.get("live")
            if sec_model:
                plan["checker"] = RecommendedRoleSlot(
                    source_kind="runtime",
                    preset_id=sec_rt.preset_id,
                    adapter=sec_rt.adapter,
                    label=sec_rt.label,
                    base_url=sec_rt.base_url,
                    model=sec_model,
                )
                independent_checker = True
        elif "checker" in primary_rt.recommended_models:
            plan["checker"] = RecommendedRoleSlot(
                source_kind="runtime",
                preset_id=primary_rt.preset_id,
                adapter=primary_rt.adapter,
                label=primary_rt.label,
                base_url=primary_rt.base_url,
                model=primary_rt.recommended_models["checker"],
            )
            independent_checker = True

    # Attach zero-key local embedding or missing vision from any reachable local runtime
    for rt in runtimes:
        if not rt.reachable:
            continue
        if "embedding" not in plan and "embedding" in rt.recommended_models:
            plan["embedding"] = RecommendedRoleSlot(
                source_kind="runtime",
                preset_id=rt.preset_id,
                adapter=rt.adapter,
                label=rt.label,
                base_url=rt.base_url,
                model=rt.recommended_models["embedding"],
            )
        if "vision" not in plan and "vision" in rt.recommended_models:
            plan["vision"] = RecommendedRoleSlot(
                source_kind="runtime",
                preset_id=rt.preset_id,
                adapter=rt.adapter,
                label=rt.label,
                base_url=rt.base_url,
                model=rt.recommended_models["vision"],
            )

    return plan, independent_checker


async def scan_local_ai_environment(
    settings: Settings,
    repository: SQLiteRepository,
    *,
    deep_probe: bool = True,
    runtime_transport: httpx.AsyncBaseTransport | None = None,
) -> LocalEnvironmentScanResponse:
    raw_paths = await asyncio.to_thread(get_setting, repository, LOCAL_CLI_PATHS_KEY, {})
    custom_paths = (
        {str(k): str(v) for k, v in raw_paths.items() if isinstance(k, str) and isinstance(v, str) and v.strip()}
        if isinstance(raw_paths, dict)
        else {}
    )

    tts_port = urlsplit(settings.local_neural_tts_base_url).port
    blocked_ports = {settings.server_port}
    if tts_port:
        blocked_ports.add(tts_port)

    runtime_targets: list[dict[str, Any]] = [
        {
            "runtime_id": "ollama",
            "preset_id": "ollama",
            "adapter": "ollama",
            "label": "Ollama",
            "port": 11434,
            "base_url": "http://127.0.0.1:11434/v1",
            "install_url": "https://ollama.com/download",
        },
        {
            "runtime_id": "lm-studio",
            "preset_id": "lm-studio",
            "adapter": "lm-studio",
            "label": "LM Studio",
            "port": 1234,
            "base_url": "http://127.0.0.1:1234/v1",
            "install_url": "https://lmstudio.ai",
        },
        {
            "runtime_id": "local-8080",
            "preset_id": "local-server",
            "adapter": "openai-compatible",
            "label": "本地推理服务 (:8080 · llama.cpp / LocalAI / vLLM)",
            "port": 8080,
            "base_url": "http://127.0.0.1:8080/v1",
            "install_url": None,
        },
        {
            "runtime_id": "local-1337",
            "preset_id": "local-server",
            "adapter": "openai-compatible",
            "label": "本地推理服务 (:1337 · Jan / Local Server)",
            "port": 1337,
            "base_url": "http://127.0.0.1:1337/v1",
            "install_url": None,
        },
    ]

    cli_coros = [
        _scan_single_cli(meta, custom_paths=custom_paths, settings=settings, deep_probe=deep_probe)
        for meta in _CLI_METADATA
    ]
    runtime_coros = [
        _probe_local_runtime(
            runtime_id=rt["runtime_id"],
            preset_id=rt["preset_id"],
            adapter=rt["adapter"],
            label=rt["label"],
            base_url=rt["base_url"],
            install_url=rt["install_url"],
            transport=runtime_transport,
        )
        for rt in runtime_targets
        if rt["port"] not in blocked_ports
    ]

    cli_results, all_runtime_results = await asyncio.gather(
        asyncio.gather(*cli_coros),
        asyncio.gather(*runtime_coros),
    )

    # Keep primary Ollama & LM Studio always visible; only show auxiliary ports (:8080/:1337) when reachable
    visible_runtimes = [
        rt
        for rt in all_runtime_results
        if rt.runtime_id in {"ollama", "lm-studio"} or rt.reachable
    ]

    plan, independent_checker = _compute_recommended_plan(
        clis=cli_results,
        runtimes=all_runtime_results,
        offline_mode=settings.offline_mode,
    )

    return LocalEnvironmentScanResponse(
        offline_mode=settings.offline_mode,
        cli_subscriptions=list(cli_results),
        local_runtimes=visible_runtimes,
        recommended_plan=plan,
        independent_checker_ready=independent_checker,
    )
