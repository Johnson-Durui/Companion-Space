from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Sequence
import json
import os
from pathlib import Path
import re
from time import monotonic
from typing import Any
from uuid import uuid4

from app.models.domain import ProviderCapability
from app.providers.base import LLMProvider, LLMRequest, Message, StreamChunk, Usage
from app.providers.cli_utils import (
    build_cli_argv,
    remove_dir_reliably,
    resolve_cli_executable,
    resolve_cli_scratch_dir,
    stage_ephemeral_images,
    subprocess_windows_creationflags,
    terminate_cli_process,
    unlink_file_reliably,
    validate_cli_model_id,
)
from app.providers.errors import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderError,
    ProviderProtocolError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.thinking import ThinkingFilter

DEFAULT_TIMEOUT_SECONDS = 90.0
DEFAULT_GEMINI_CLI_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3-pro-preview",
)
_STREAM_BUFFER_LIMIT = 8 * 1024 * 1024
_STATELESS_GEMINI_SETTINGS = json.dumps(
    {
        "tools": {
            "core": [],
            "exclude": [
                "run_shell_command",
                "write_file",
                "replace",
                "edit",
                "web_fetch",
                "google_web_search",
            ],
        }
    },
    indent=2,
)


class GeminiCLILoginRequiredError(ProviderAuthenticationError):
    public_code = "provider_cli_not_logged_in"


class _GeminiStreamError(RuntimeError):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class _ProcessExitedError(RuntimeError):
    def __init__(self, returncode: int | None, stderr_tail: str) -> None:
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        super().__init__(f"Gemini CLI exited with code {returncode}: {stderr_tail}")


def resolve_gemini_cli_executable(custom_path: str | None = None) -> str:
    return resolve_cli_executable(
        "gemini-cli",
        custom_path=custom_path,
        missing_detail="Gemini CLI (gemini) is not installed on this machine.",
    )


def has_gemini_cli_local_auth(home_dir: Path | None = None) -> bool | None:
    """Check whether Gemini CLI local OAuth credentials exist without reading secret contents."""
    home = home_dir or Path.home()
    gemini_dir = home / ".gemini"
    oauth_file = gemini_dir / "oauth_creds.json"
    accounts_file = gemini_dir / "google_accounts.json"
    try:
        if oauth_file.is_file() and oauth_file.stat().st_size > 10:
            return True
        if accounts_file.is_file() and accounts_file.stat().st_size > 10:
            return True
        if os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip():
            return True
        if not gemini_dir.exists():
            return False
    except OSError:
        return None
    return None


def ensure_gemini_cli_scratch_dir(
    *,
    scratch_dir: Path | None = None,
    storage_root: Path | None = None,
) -> Path:
    root = resolve_cli_scratch_dir(
        "gemini-cli",
        scratch_dir=scratch_dir,
        storage_root=storage_root,
        provider="gemini-cli",
    )
    cfg_dir = root / ".gemini"
    try:
        cfg_dir.mkdir(parents=True, exist_ok=True)
        settings_file = cfg_dir / "settings.json"
        if not settings_file.is_file() or settings_file.read_text(encoding="utf-8") != _STATELESS_GEMINI_SETTINGS:
            settings_file.write_text(_STATELESS_GEMINI_SETTINGS, encoding="utf-8")
    except OSError as exc:
        raise ProviderUnavailableError(
            provider="gemini-cli",
            public_detail="Could not prepare the local Gemini CLI scratch workspace.",
        ) from exc
    return root


class GeminiCLIProvider(LLMProvider):
    """Stateless LLM/VLM provider backed by local Google Gemini CLI subscription (`gemini -p`)."""

    name = "gemini-cli"

    def __init__(
        self,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        command_override: Sequence[str] | None = None,
        custom_cli_path: str | None = None,
        scratch_dir: Path | None = None,
        storage_root: Path | None = None,
    ) -> None:
        if timeout <= 0:
            raise ProviderConfigurationError(
                provider=self.name,
                public_detail="Timeout must be greater than zero.",
            )
        self.timeout = timeout
        self._command_override = tuple(command_override) if command_override is not None else None
        self._custom_cli_path = custom_cli_path
        self._scratch_dir_override = scratch_dir
        self._storage_root = storage_root

    def _resolve_cwd(self) -> Path:
        return ensure_gemini_cli_scratch_dir(
            scratch_dir=self._scratch_dir_override,
            storage_root=self._storage_root,
        )

    def _build_command(self, *, model: str, has_images: bool, cwd: Path) -> tuple[str, ...]:
        safe_model = validate_cli_model_id(model, provider=self.name)
        if self._command_override is not None:
            return self._command_override
        executable = resolve_gemini_cli_executable(self._custom_cli_path)
        args: list[str] = [
            "--output-format",
            "stream-json",
            "--model",
            safe_model,
            "-p",
            "Respond strictly to the provided input." if has_images else "",
        ]
        if has_images:
            args.extend(["--include-directories", str(cwd)])
        return build_cli_argv(executable, args)

    async def discover_models(self, capability: ProviderCapability | None = None) -> list[str]:
        if capability not in {None, ProviderCapability.chat_llm, ProviderCapability.analysis_llm}:
            return []
        _ = self._resolve_cwd()
        if self._command_override is None:
            _ = resolve_gemini_cli_executable(self._custom_cli_path)
            if has_gemini_cli_local_auth() is False:
                raise GeminiCLILoginRequiredError(
                    provider=self.name,
                    public_detail="Gemini CLI is not signed in. Run `gemini` once in a terminal to sign in with Google.",
                )
        return list(DEFAULT_GEMINI_CLI_MODELS)

    async def _stream_once(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        base_scratch = self._resolve_cwd()
        turn_dir = base_scratch / f"turn-{uuid4().hex}"
        system_text = _build_system_prompt(request)
        system_file = base_scratch / f"sys-{uuid4().hex}.md"
        deadline = monotonic() + request.timeout_s
        proc: asyncio.subprocess.Process | None = None
        stderr_tail: deque[str] = deque(maxlen=25)
        stderr_task: asyncio.Task[None] | None = None

        def remaining() -> float:
            left = deadline - monotonic()
            if left <= 0:
                raise TimeoutError("Gemini CLI request timed out")
            return left

        try:
            (turn_dir / ".gemini").mkdir(parents=True, exist_ok=True)
            (turn_dir / ".gemini" / "settings.json").write_text(
                _STATELESS_GEMINI_SETTINGS, encoding="utf-8"
            )
            if system_text:
                system_file.write_text(system_text, encoding="utf-8")
                if os.name != "nt":
                    try:
                        system_file.chmod(0o600)
                    except OSError:
                        pass

            async with stage_ephemeral_images(
                request.messages,
                scratch_dir=turn_dir,
                provider=self.name,
            ) as staged_images:
                try:
                    prompt_text = _build_gemini_stdin_prompt(
                        request.messages,
                        staged_images=staged_images,
                    )
                    command = self._build_command(
                        model=request.model,
                        has_images=bool(staged_images),
                        cwd=turn_dir,
                    )
                    env = dict(os.environ)
                    if system_text:
                        env["GEMINI_SYSTEM_MD"] = str(system_file)

                    try:
                        proc = await asyncio.create_subprocess_exec(
                            *command,
                            cwd=str(turn_dir),
                            env=env,
                            stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.PIPE,
                            stderr=asyncio.subprocess.PIPE,
                            limit=_STREAM_BUFFER_LIMIT,
                            creationflags=subprocess_windows_creationflags(),
                        )
                    except OSError as exc:
                        raise ProviderUnavailableError(
                            provider=self.name,
                            public_detail="Could not start the local Gemini CLI process.",
                        ) from exc

                    stderr_task = asyncio.create_task(_drain_stderr(proc, stderr_tail))
                    assert proc.stdin is not None
                    assert proc.stdout is not None
                    proc.stdin.write((prompt_text + "\n").encode("utf-8"))
                    await asyncio.wait_for(proc.stdin.drain(), timeout=remaining())
                    proc.stdin.close()

                    reasoning_filter = ThinkingFilter()
                    saw_assistant_deltas = False
                    saw_assistant_full = False
                    completed = False
                    latest_usage: Usage | None = None

                    while True:
                        raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining())
                        if not raw_line:
                            break
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(event, dict):
                            continue

                        etype = event.get("type")
                        if etype == "message":
                            role = str(event.get("role") or "").lower()
                            if role in {"assistant", "model"}:
                                content = event.get("content")
                                is_delta = event.get("delta") is True
                                if isinstance(content, str) and content:
                                    if is_delta:
                                        saw_assistant_deltas = True
                                        visible, hidden = reasoning_filter.feed(content)
                                        if visible or hidden:
                                            yield StreamChunk(text=visible, reasoning=hidden)
                                    elif not saw_assistant_deltas:
                                        saw_assistant_full = True
                                        visible, hidden = reasoning_filter.feed(content)
                                        if visible or hidden:
                                            yield StreamChunk(text=visible, reasoning=hidden)
                        elif etype == "thought":
                            thought_text = event.get("content") or event.get("text")
                            if isinstance(thought_text, str) and thought_text:
                                yield StreamChunk(reasoning=thought_text)
                        elif etype == "error":
                            severity = str(event.get("severity") or "error").lower()
                            if severity != "warning":
                                raise _GeminiStreamError(
                                    str(event.get("message") or event.get("error") or "Gemini CLI stream error")
                                )
                        elif etype == "result":
                            status = str(event.get("status") or "success").lower()
                            if status in {"error", "failed"}:
                                err_obj = event.get("error")
                                msg = (
                                    err_obj.get("message")
                                    if isinstance(err_obj, dict) and isinstance(err_obj.get("message"), str)
                                    else str(err_obj or event.get("message") or "Gemini CLI execution failed")
                                )
                                raise _GeminiStreamError(msg)
                            latest_usage = _extract_gemini_stats(event.get("stats")) or latest_usage
                            if not saw_assistant_deltas and not saw_assistant_full:
                                resp_text = event.get("response")
                                if isinstance(resp_text, str) and resp_text:
                                    visible, hidden = reasoning_filter.feed(resp_text)
                                    if visible or hidden:
                                        yield StreamChunk(text=visible, reasoning=hidden)
                            completed = True
                            tail_visible, tail_hidden = reasoning_filter.finish()
                            yield StreamChunk(
                                text=tail_visible,
                                reasoning=tail_hidden,
                                finish_reason="stop",
                                usage=latest_usage,
                            )
                            break

                    if not completed:
                        rc = await asyncio.wait_for(proc.wait(), timeout=min(5.0, max(0.5, remaining())))
                        stderr_summary = " | ".join(stderr_tail)
                        if rc != 0:
                            raise _ProcessExitedError(rc, stderr_summary)
                        tail_visible, tail_hidden = reasoning_filter.finish()
                        if tail_visible or tail_hidden or saw_assistant_deltas or saw_assistant_full:
                            yield StreamChunk(
                                text=tail_visible,
                                reasoning=tail_hidden,
                                finish_reason="stop",
                                usage=latest_usage,
                            )
                        else:
                            raise _ProcessExitedError(rc, stderr_summary)
                finally:
                    await terminate_cli_process(proc)
                    if stderr_task is not None and not stderr_task.done():
                        stderr_task.cancel()
                        await asyncio.gather(stderr_task, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stderr_summary = " | ".join(stderr_tail)
            raise self._map_error(exc, stderr=stderr_summary) from None
        finally:
            unlink_file_reliably(system_file)
            remove_dir_reliably(turn_dir)

    def _map_error(self, exc: Exception, *, stderr: str = "") -> ProviderError:
        if isinstance(exc, ProviderError):
            return exc
        if isinstance(exc, TimeoutError):
            return ProviderTimeoutError(
                provider=self.name,
                public_detail="Gemini CLI request timed out. Please retry.",
            )
        if isinstance(exc, (_GeminiStreamError, _ProcessExitedError)):
            raw_msg = exc.message if isinstance(exc, _GeminiStreamError) else exc.stderr_tail
            details = f"{raw_msg} {stderr}".lower()
            if _looks_like_auth_error(details):
                return GeminiCLILoginRequiredError(
                    provider=self.name,
                    public_detail="Gemini CLI is not signed in. Run `gemini` once in a terminal to sign in with Google.",
                )
            if _looks_like_rate_limit(details):
                return ProviderRateLimitError(
                    provider=self.name,
                    public_detail="Gemini CLI rate limit reached. Please retry later.",
                )
            if "model" in details and ("not found" in details or "unknown" in details or "invalid" in details):
                return ProviderConfigurationError(
                    provider=self.name,
                    public_detail="Selected Gemini CLI model is unavailable. Refresh or switch model.",
                )
            if isinstance(exc, _ProcessExitedError):
                return ProviderUnavailableError(
                    provider=self.name,
                    public_detail="Gemini CLI exited unexpectedly. Please retry.",
                )
            return ProviderProtocolError(
                provider=self.name,
                public_detail="Gemini CLI returned an error response.",
            )
        return ProviderProtocolError(
            provider=self.name,
            public_detail="Gemini CLI request failed.",
        )


async def _drain_stderr(proc: asyncio.subprocess.Process, tail: deque[str]) -> None:
    if proc.stderr is None:
        return
    try:
        while True:
            raw = await proc.stderr.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                tail.append(line[:300])
    except asyncio.CancelledError:
        raise
    except Exception:
        return


def _build_system_prompt(request: LLMRequest) -> str:
    parts: list[str] = []
    if request.system.strip():
        parts.append(request.system.strip())
    if request.json_object:
        parts.append("Return only a valid JSON object without markdown fences or extra text.")
    if request.stop:
        joined = ", ".join(repr(item) for item in request.stop[:6])
        parts.append(f"Stop generating immediately before emitting any of: {joined}.")
    return "\n\n".join(parts)


_AT_FILE_REF = re.compile(r"@(?=[A-Za-z0-9_./\\~-])")


def _escape_untrusted_at_refs(text: str) -> str:
    """Neutralize `@path` directives in untrusted user/material text so Gemini CLI never reads arbitrary files."""
    return _AT_FILE_REF.sub("@\u200b", text)


def _build_gemini_stdin_prompt(
    messages: list[Message],
    *,
    staged_images: list[Path],
) -> str:
    img_iter = iter(staged_images)

    def render_content(content: str | list[dict[str, Any]]) -> str:
        if isinstance(content, str):
            return _escape_untrusted_at_refs(content)
        parts: list[str] = []
        for part in content:
            if part["type"] == "image":
                staged = next(img_iter, None)
                if staged is not None:
                    parts.append(f"@{staged.name} ")
            else:
                parts.append(_escape_untrusted_at_refs(part.get("text", "")))
        return "".join(parts)

    if len(messages) == 1 and messages[0].role == "user":
        return render_content(messages[0].content)

    lines: list[str] = []
    for msg in messages[:-1]:
        role_label = "User" if msg.role == "user" else "Assistant"
        lines.append(f"[{role_label}]: {render_content(msg.content)}")
    latest_rendered = render_content(messages[-1].content)
    return "Conversation history:\n" + "\n".join(lines) + "\n\nCurrent message:\n" + latest_rendered


def _extract_gemini_stats(stats: Any) -> Usage | None:
    if not isinstance(stats, dict):
        return None
    in_tok = _nonneg_int(stats.get("input_tokens") or stats.get("inputTokens"))
    out_tok = _nonneg_int(stats.get("output_tokens") or stats.get("outputTokens"))
    if in_tok is None and out_tok is None:
        models_block = stats.get("models")
        if isinstance(models_block, dict):
            sum_in = 0
            sum_out = 0
            found = False
            for entry in models_block.values():
                if not isinstance(entry, dict):
                    continue
                tokens = entry.get("tokens") if isinstance(entry.get("tokens"), dict) else entry
                p = _nonneg_int(tokens.get("prompt") or tokens.get("input") or tokens.get("inputTokens"))
                c = _nonneg_int(tokens.get("candidates") or tokens.get("output") or tokens.get("outputTokens"))
                if p is not None:
                    sum_in += p
                    found = True
                if c is not None:
                    sum_out += c
                    found = True
            if found:
                return Usage(input_tokens=sum_in, output_tokens=sum_out)
        return None
    return Usage(input_tokens=in_tok, output_tokens=out_tok)


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _looks_like_auth_error(text: str) -> bool:
    markers = (
        "not logged in",
        "not signed in",
        "login required",
        "authentication required",
        "authentication failed",
        "unauthenticated",
        "please set an auth method",
        "oauth",
        "unauthorized",
        "401",
    )
    return any(marker in text for marker in markers)


def _looks_like_rate_limit(text: str) -> bool:
    markers = (
        "rate limit",
        "too many requests",
        "resource_exhausted",
        "quota",
        "429",
    )
    return any(marker in text for marker in markers)
