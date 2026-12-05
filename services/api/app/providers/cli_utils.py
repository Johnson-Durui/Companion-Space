from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Literal
from uuid import uuid4

from app.providers.base import Message
from app.providers.errors import ProviderConfigurationError, ProviderUnavailableError

LOCAL_CLI_PATHS_KEY = "local_cli_paths"
CliId = Literal["antigravity", "codex", "claude-code", "gemini-cli", "copilot-cli"]
SUPPORTED_CLI_IDS: tuple[CliId, ...] = (
    "antigravity",
    "codex",
    "claude-code",
    "gemini-cli",
    "copilot-cli",
)

CLI_ENV_VARS: dict[CliId, str] = {
    "antigravity": "AGY_CLI_PATH",
    "codex": "CODEX_CLI_PATH",
    "claude-code": "CLAUDE_CLI_PATH",
    "gemini-cli": "GEMINI_CLI_PATH",
    "copilot-cli": "COPILOT_CLI_PATH",
}

CLI_BINARY_NAMES: dict[CliId, str] = {
    "antigravity": "agy",
    "codex": "codex",
    "claude-code": "claude",
    "gemini-cli": "gemini",
    "copilot-cli": "copilot",
}

CLI_PROVIDER_NAMES: dict[CliId, str] = {
    "antigravity": "antigravity-acp",
    "codex": "codex-app-server",
    "claude-code": "claude-cli",
    "gemini-cli": "gemini-cli",
    "copilot-cli": "copilot-cli",
}

_NPM_DP0_SCRIPT = re.compile(r'"%~dp0\\([^"]+\.(?:m?js|cjs))"', re.IGNORECASE)
_SAFE_CLI_MODEL_ID = re.compile(r"^[A-Za-z0-9._:@/-]{1,160}$")
_CMD_UNSAFE_ARG = re.compile(r"[\r\n&|<>^%]")
_WIN_ALLOWED_CLI_SUFFIXES = frozenset({"", ".exe", ".cmd", ".bat"})
_MIME_SUFFIX = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_MAX_IMAGE_BYTES = 8 * 1024 * 1024


def is_vscode_copilot_shim_path(path_str: str) -> bool:
    normalized = path_str.replace("/", "\\").lower()
    return "\\copilot-shim\\copilot" in normalized


def is_vscode_copilot_stub_output(output: str) -> bool:
    lowered = output.lower()
    return (
        "github copilot cli was not found" in lowered
        or "install-copilot-cli" in lowered
    )


def validate_cli_model_id(model: str, *, provider: str) -> str:
    cleaned = model.strip()
    if not cleaned or cleaned.startswith("-") or not _SAFE_CLI_MODEL_ID.fullmatch(cleaned):
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="Model identifier contains unsupported characters.",
        )
    return cleaned


def validate_custom_cli_path(raw_path: str, *, cli_id: CliId) -> str:
    provider = CLI_PROVIDER_NAMES[cli_id]
    expected_stem = CLI_BINARY_NAMES[cli_id].lower()
    cleaned = raw_path.strip().strip('"')
    if not cleaned or "\x00" in cleaned or cleaned.startswith(("\\\\", "//")):
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="Enter a valid local executable file path (UNC network paths are not allowed).",
        )
    candidate = Path(cleaned).expanduser()
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="Executable file path is invalid.",
        ) from exc
    resolved_str = str(resolved)
    if resolved_str.startswith(("\\\\", "//")) or resolved.drive.startswith("\\\\"):
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="UNC network executable paths are not allowed.",
        )
    if not resolved.is_file():
        raise ProviderUnavailableError(
            provider=provider,
            public_detail="Configured CLI executable file was not found.",
        )
    if resolved.stem.lower() != expected_stem:
        raise ProviderConfigurationError(
            provider=provider,
            public_detail=f"Executable file name must match `{expected_stem}`.",
        )
    if sys.platform == "win32":
        if resolved.suffix.lower() not in _WIN_ALLOWED_CLI_SUFFIXES:
            raise ProviderConfigurationError(
                provider=provider,
                public_detail="Executable must be a `.exe`, `.cmd`, or `.bat` binary.",
            )
    elif not os.access(resolved, os.X_OK):
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="Configured CLI file is not executable.",
        )
    return resolved_str


def iter_platform_cli_candidates(cli_id: CliId) -> list[str]:
    binary = CLI_BINARY_NAMES[cli_id]
    seen: set[str] = set()
    results: list[str] = []

    def add(candidate: str | Path | None) -> None:
        if not candidate:
            return
        text = str(candidate).strip()
        if not text:
            return
        norm = os.path.normcase(os.path.normpath(text))
        if norm in seen:
            return
        try:
            if Path(text).is_file():
                seen.add(norm)
                results.append(text)
        except OSError:
            return

    if sys.platform == "win32":
        for ext in (".exe", ".cmd", ".bat"):
            found = shutil.which(f"{binary}{ext}")
            if found and not (cli_id == "copilot-cli" and is_vscode_copilot_shim_path(found)):
                add(found)
        generic = shutil.which(binary)
        if generic and not generic.lower().endswith(".ps1"):
            if not (cli_id == "copilot-cli" and is_vscode_copilot_shim_path(generic)):
                add(generic)

        home = Path.home()
        local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        roaming_app = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        prog_files = Path(os.environ.get("ProgramFiles") or r"C:\Program Files")

        if cli_id == "antigravity":
            add(local_app / "agy" / "bin" / "agy.exe")
            add(home / ".antigravity" / "bin" / "agy.exe")
            add(prog_files / "Antigravity" / "bin" / "agy.exe")
        elif cli_id == "codex":
            windows_apps = prog_files / "WindowsApps"
            try:
                for match in sorted(
                    windows_apps.glob("OpenAI.Codex_*/app/resources/codex.exe"),
                    reverse=True,
                ):
                    add(match)
            except OSError:
                pass
            add(local_app / "Programs" / "codex" / "codex.exe")
        elif cli_id == "claude-code":
            add(home / ".local" / "bin" / "claude.exe")
            add(local_app / "Programs" / "claude" / "claude.exe")
            add(home / ".claude" / "local" / "claude.exe")
        elif cli_id == "gemini-cli":
            add(home / ".local" / "bin" / "gemini.exe")
        elif cli_id == "copilot-cli":
            add(local_app / "GitHub Copilot CLI" / "copilot.exe")
            add(home / ".local" / "bin" / "copilot.exe")

        # Shared Windows Node/Volta/Scoop/npm global locations
        add(local_app / "Volta" / "bin" / f"{binary}.exe")
        add(home / "scoop" / "shims" / f"{binary}.exe")
        add(home / "scoop" / "shims" / f"{binary}.cmd")
        add(roaming_app / "npm" / f"{binary}.cmd")

        # Keep VS Code's copilot-shim last so a real standalone install always wins first.
        if cli_id == "copilot-cli":
            shim = shutil.which("copilot")
            if shim and is_vscode_copilot_shim_path(shim):
                add(shim)
    else:
        add(shutil.which(binary))
        home = Path.home()
        add(home / ".local" / "bin" / binary)
        add(home / ".npm-global" / "bin" / binary)
        add(home / ".volta" / "bin" / binary)
        add(Path("/opt/homebrew/bin") / binary)
        add(Path("/usr/local/bin") / binary)
        if cli_id == "claude-code":
            add(home / ".claude" / "local" / "claude")
        elif cli_id == "antigravity":
            add(Path("/Applications/Antigravity.app/Contents/Resources/app/bin/agy"))

    return results


def resolve_cli_executable(
    cli_id: CliId,
    *,
    custom_path: str | None = None,
    missing_detail: str,
) -> str:
    provider = CLI_PROVIDER_NAMES[cli_id]
    if custom_path and custom_path.strip():
        return validate_custom_cli_path(custom_path, cli_id=cli_id)

    env_var = CLI_ENV_VARS[cli_id]
    env_val = os.environ.get(env_var, "").strip()
    if env_val:
        candidate = Path(env_val).expanduser()
        if candidate.is_file():
            return str(candidate)
        raise ProviderUnavailableError(
            provider=provider,
            public_detail=f"Configured {env_var} executable was not found.",
        )

    candidates = iter_platform_cli_candidates(cli_id)
    if candidates:
        return candidates[0]

    raise ProviderUnavailableError(provider=provider, public_detail=missing_detail)


def build_cli_argv(executable: str, args: Sequence[str]) -> tuple[str, ...]:
    """Build an argv tuple safe for asyncio.create_subprocess_exec across OSes.

    On Windows, npm global CLIs install `.cmd` shims that fail under direct
    CreateProcessW unless unwrapped to `node.exe <entry.js>` or run via cmd.exe.
    Unwrapping npm's `%~dp0` JS entry avoids cmd.exe quoting quirks and prevents
    orphaned child processes on cancellation.
    """
    if sys.platform == "win32" and executable.lower().endswith((".cmd", ".bat")):
        cmd_path = Path(executable)
        try:
            wrapper_text = cmd_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            wrapper_text = ""
        match = _NPM_DP0_SCRIPT.search(wrapper_text)
        if match:
            rel_script = match.group(1).replace("\\", os.sep)
            js_entry = (cmd_path.parent / rel_script).resolve()
            local_node = cmd_path.parent / "node.exe"
            node_bin = str(local_node) if local_node.is_file() else shutil.which("node")
            if node_bin and js_entry.is_file():
                return (node_bin, str(js_entry), *args)
        for arg in args:
            if _CMD_UNSAFE_ARG.search(arg):
                raise ProviderConfigurationError(
                    provider="cli",
                    public_detail="CLI arguments contain unsafe shell characters for batch wrapper execution.",
                )
        comspec = os.environ.get("ComSpec") or "cmd.exe"
        return (comspec, "/d", "/c", executable, *args)
    return (executable, *args)


def subprocess_windows_creationflags() -> int:
    if sys.platform == "win32":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0


async def terminate_cli_process(proc: asyncio.subprocess.Process | None, *, wait_timeout: float = 2.0) -> None:
    if proc is None:
        return
    if proc.stdin is not None:
        try:
            proc.stdin.close()
        except Exception:
            pass
    if proc.returncode is None:
        pid = proc.pid
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
        except Exception:
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=wait_timeout)
        except TimeoutError:
            if sys.platform == "win32" and pid:
                system_root = Path(os.environ.get("SystemRoot") or r"C:\Windows")
                taskkill = system_root / "System32" / "taskkill.exe"
                if taskkill.is_file():
                    try:
                        killer = await asyncio.create_subprocess_exec(
                            str(taskkill),
                            "/PID",
                            str(pid),
                            "/T",
                            "/F",
                            stdout=asyncio.subprocess.DEVNULL,
                            stderr=asyncio.subprocess.DEVNULL,
                            creationflags=subprocess_windows_creationflags(),
                        )
                        await asyncio.wait_for(killer.wait(), timeout=2.0)
                    except Exception:
                        pass
            try:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass
            except Exception:
                pass
    transport = getattr(proc, "_transport", None)
    if transport is not None:
        try:
            transport.close()
        except Exception:
            pass
    try:
        await asyncio.sleep(0)
    except asyncio.CancelledError:
        pass


def unlink_file_reliably(path: Path) -> None:
    """Delete an ephemeral file, retrying briefly on Windows handle-teardown races."""
    for attempt in range(6):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError:
            if not path.exists() or attempt == 5:
                return
            time.sleep(0.015)


def remove_dir_reliably(path: Path) -> None:
    """Delete an ephemeral per-turn directory, retrying briefly on Windows cwd handle locks."""
    for attempt in range(10):
        if not path.exists():
            return
        try:
            shutil.rmtree(path)
            return
        except OSError:
            if attempt == 9:
                shutil.rmtree(path, ignore_errors=True)
                return
            time.sleep(0.02)


def resolve_cli_scratch_dir(
    slug: str,
    *,
    scratch_dir: Path | None = None,
    storage_root: Path | None = None,
    provider: str,
) -> Path:
    if scratch_dir is not None:
        root = scratch_dir
    elif storage_root is not None:
        root = storage_root / "cli_scratch" / slug
    else:
        data_env = os.environ.get("COMPANION_DATA_DIR", "").strip()
        if data_env:
            root = Path(data_env).resolve() / "cli_scratch" / slug
        else:
            root = Path(tempfile.gettempdir()) / f"companion-space-{slug}"
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ProviderUnavailableError(
            provider=provider,
            public_detail=f"Could not prepare the local scratch directory for {provider}.",
        ) from exc
    return root


@asynccontextmanager
async def stage_ephemeral_images(
    messages: Sequence[Message],
    *,
    scratch_dir: Path,
    provider: str,
) -> AsyncIterator[list[Path]]:
    """Stage base64 image parts as restricted temporary files deleted immediately after the turn."""
    created: list[Path] = []
    try:
        for message in messages:
            if isinstance(message.content, str):
                continue
            for part in message.content:
                if part["type"] != "image":
                    continue
                encoded = part.get("image_b64")
                mime = part.get("mime")
                if not isinstance(encoded, str) or not encoded or not isinstance(mime, str):
                    raise ProviderConfigurationError(
                        provider=provider,
                        public_detail="An image needs bytes and a MIME type.",
                    )
                suffix = _MIME_SUFFIX.get(mime.lower())
                if suffix is None:
                    raise ProviderConfigurationError(
                        provider=provider,
                        public_detail="Unsupported image MIME type.",
                    )
                try:
                    raw_bytes = base64.b64decode(encoded, validate=True)
                except ValueError as exc:
                    raise ProviderConfigurationError(
                        provider=provider,
                        public_detail="Image base64 data is invalid.",
                    ) from exc
                if not 0 < len(raw_bytes) <= _MAX_IMAGE_BYTES:
                    raise ProviderConfigurationError(
                        provider=provider,
                        public_detail="Image must be non-empty and up to 8 MB.",
                    )
                file_path = scratch_dir / f"img-{uuid4().hex}{suffix}"
                file_path.write_bytes(raw_bytes)
                if os.name != "nt":
                    try:
                        file_path.chmod(0o600)
                    except OSError:
                        pass
                created.append(file_path)
        yield created
    finally:
        for path in created:
            unlink_file_reliably(path)
