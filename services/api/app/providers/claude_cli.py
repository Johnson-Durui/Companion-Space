from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Sequence
import json
import os
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from app.models.domain import ProviderCapability
from app.providers.base import LLMProvider, LLMRequest, Message, StreamChunk, Usage
from app.providers.cli_utils import (
    build_cli_argv,
    resolve_cli_executable,
    resolve_cli_scratch_dir,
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
DEFAULT_CLAUDE_CLI_MODELS: tuple[str, ...] = (
    "sonnet",
    "opus",
    "haiku",
    "claude-sonnet-4-6",
    "claude-opus-4-6",
    "claude-haiku-4-5",
)
_STREAM_BUFFER_LIMIT = 8 * 1024 * 1024


class ClaudeLoginRequiredError(ProviderAuthenticationError):
    public_code = "provider_cli_not_logged_in"


class _ClaudeStreamError(RuntimeError):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class _ProcessExitedError(RuntimeError):
    def __init__(self, returncode: int | None, stderr_tail: str) -> None:
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        super().__init__(f"Claude CLI exited with code {returncode}: {stderr_tail}")


def resolve_claude_executable(custom_path: str | None = None) -> str:
    return resolve_cli_executable(
        "claude-code",
        custom_path=custom_path,
        missing_detail="Claude Code CLI (claude) is not installed on this machine.",
    )


async def probe_claude_auth_status(
    executable: str,
    *,
    cwd: Path,
    timeout: float = 8.0,
) -> tuple[bool | None, str]:
    """Check `claude auth status --json` without exposing account PII or tokens."""
    argv = build_cli_argv(executable, ("auth", "status", "--json"))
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
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except (OSError, TimeoutError):
        await terminate_cli_process(proc, wait_timeout=1.0)
        return None, ""
    stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
    stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
    try:
        parsed = json.loads(stdout_text)
    except ValueError:
        combined = f"{stdout_text} {stderr_text}".lower()
        if _looks_like_auth_error(combined):
            return False, "logged_out"
        return None, ""
    if not isinstance(parsed, dict):
        return None, ""
    logged_in = parsed.get("loggedIn")
    if logged_in is None:
        logged_in = parsed.get("authenticated")
    auth_method = str(parsed.get("authMethod") or parsed.get("subscriptionType") or "").strip()[:40]
    if isinstance(logged_in, bool):
        return logged_in, auth_method
    return None, auth_method


class ClaudeCLIProvider(LLMProvider):
    """Stateless LLM/VLM provider backed by local Claude Code subscription (`claude -p`).

    Never passes `--bare` so local OAuth / system keychain subscriptions work seamlessly,
    while passing `--safe-mode --tools "" --no-session-persistence --permission-prompts none`
    to disable all tools, hooks, plugins, skills, and disk session persistence.
    """

    name = "claude-cli"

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
        return resolve_cli_scratch_dir(
            "claude-cli",
            scratch_dir=self._scratch_dir_override,
            storage_root=self._storage_root,
            provider=self.name,
        )

    def _build_stream_command(
        self,
        *,
        model: str,
        system_prompt_file: Path | None,
        effort: str | None,
    ) -> tuple[str, ...]:
        safe_model = validate_cli_model_id(model, provider=self.name)
        if self._command_override is not None:
            return self._command_override
        executable = resolve_claude_executable(self._custom_cli_path)
        args: list[str] = [
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--safe-mode",
            "--tools",
            "",
            "--no-session-persistence",
            "--permission-prompts",
            "none",
            "--model",
            safe_model,
        ]
        if system_prompt_file is not None:
            args.extend(["--system-prompt-file", str(system_prompt_file)])
        if effort in {"low", "medium", "high", "xhigh", "max"}:
            args.extend(["--effort", effort])
        return build_cli_argv(executable, args)

    async def discover_models(self, capability: ProviderCapability | None = None) -> list[str]:
        if capability not in {None, ProviderCapability.chat_llm, ProviderCapability.analysis_llm}:
            return []
        cwd = self._resolve_cwd()
        if self._command_override is None:
            executable = resolve_claude_executable(self._custom_cli_path)
            logged_in, _ = await probe_claude_auth_status(
                executable, cwd=cwd, timeout=min(8.0, self.timeout)
            )
            if logged_in is False:
                raise ClaudeLoginRequiredError(
                    provider=self.name,
                    public_detail="Claude Code CLI is not signed in. Run `claude auth login` once to sign in.",
                )
        return list(DEFAULT_CLAUDE_CLI_MODELS)

    async def _stream_once(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        cwd = self._resolve_cwd()
        full_system = _build_system_prompt(request)
        system_file: Path | None = (cwd / f"sys-{uuid4().hex}.txt") if full_system else None

        raw_effort = request.extra_body.get("effort")
        effort = str(raw_effort).strip().lower() if isinstance(raw_effort, str) else None
        command = self._build_stream_command(
            model=request.model,
            system_prompt_file=system_file,
            effort=effort,
        )
        stdin_payload = _build_claude_stdin_message(
            request.messages,
            provider=self.name,
        )

        deadline = monotonic() + request.timeout_s
        proc: asyncio.subprocess.Process | None = None
        stderr_tail: deque[str] = deque(maxlen=25)
        stderr_task: asyncio.Task[None] | None = None

        def remaining() -> float:
            left = deadline - monotonic()
            if left <= 0:
                raise TimeoutError("Claude CLI request timed out")
            return left

        try:
            if system_file is not None:
                system_file.write_text(full_system, encoding="utf-8")
                if os.name != "nt":
                    try:
                        system_file.chmod(0o600)
                    except OSError:
                        pass
            try:
                proc = await asyncio.create_subprocess_exec(
                    *command,
                    cwd=str(cwd),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    limit=_STREAM_BUFFER_LIMIT,
                    creationflags=subprocess_windows_creationflags(),
                )
            except OSError as exc:
                raise ProviderUnavailableError(
                    provider=self.name,
                    public_detail="Could not start the local Claude Code CLI process.",
                ) from exc

            stderr_task = asyncio.create_task(_drain_stderr(proc, stderr_tail))
            assert proc.stdin is not None
            assert proc.stdout is not None
            wire = (json.dumps(stdin_payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            proc.stdin.write(wire)
            await asyncio.wait_for(proc.stdin.drain(), timeout=remaining())
            proc.stdin.close()

            reasoning_filter = ThinkingFilter()
            saw_stream_deltas = False
            saw_assistant_blocks = False
            completed = False
            latest_usage: Usage | None = None
            stop_reason: str | None = None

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
                if etype == "stream_event":
                    inner = event.get("event")
                    if not isinstance(inner, dict):
                        continue
                    inner_type = inner.get("type")
                    if inner_type == "content_block_delta":
                        delta = inner.get("delta")
                        if isinstance(delta, dict):
                            dtype = delta.get("type")
                            if dtype == "text_delta":
                                text = delta.get("text")
                                if isinstance(text, str) and text:
                                    saw_stream_deltas = True
                                    visible, hidden = reasoning_filter.feed(text)
                                    if visible or hidden:
                                        yield StreamChunk(text=visible, reasoning=hidden)
                            elif dtype == "thinking_delta":
                                thought = delta.get("thinking")
                                if isinstance(thought, str) and thought:
                                    yield StreamChunk(reasoning=thought)
                    elif inner_type == "message_delta":
                        delta_meta = inner.get("delta")
                        if isinstance(delta_meta, dict) and isinstance(delta_meta.get("stop_reason"), str):
                            stop_reason = _map_stop_reason(delta_meta["stop_reason"])
                        parsed_u = _extract_usage(inner.get("usage"))
                        if parsed_u is not None:
                            latest_usage = _merge_usage(latest_usage, parsed_u)
                    elif inner_type == "message_start":
                        msg_meta = inner.get("message")
                        if isinstance(msg_meta, dict):
                            parsed_u = _extract_usage(msg_meta.get("usage"))
                            if parsed_u is not None:
                                latest_usage = _merge_usage(latest_usage, parsed_u)

                elif etype == "assistant":
                    msg_obj = event.get("message")
                    if isinstance(msg_obj, dict):
                        if isinstance(msg_obj.get("stop_reason"), str):
                            stop_reason = _map_stop_reason(msg_obj["stop_reason"])
                        parsed_u = _extract_usage(msg_obj.get("usage"))
                        if parsed_u is not None:
                            latest_usage = _merge_usage(latest_usage, parsed_u)
                        if not saw_stream_deltas:
                            content_list = msg_obj.get("content")
                            if isinstance(content_list, list):
                                for block in content_list:
                                    if not isinstance(block, dict):
                                        continue
                                    btype = block.get("type")
                                    if btype == "text" and isinstance(block.get("text"), str) and block["text"]:
                                        saw_assistant_blocks = True
                                        visible, hidden = reasoning_filter.feed(block["text"])
                                        if visible or hidden:
                                            yield StreamChunk(text=visible, reasoning=hidden)
                                    elif btype == "thinking" and isinstance(block.get("thinking"), str):
                                        yield StreamChunk(reasoning=block["thinking"])

                elif etype == "result":
                    is_err = bool(event.get("is_error")) or str(event.get("subtype") or "").startswith("error")
                    if is_err:
                        err_msg = _extract_result_error(event)
                        raise _ClaudeStreamError(err_msg)
                    parsed_u = _extract_usage(event.get("usage"))
                    if parsed_u is not None:
                        latest_usage = _merge_usage(latest_usage, parsed_u)
                    if isinstance(event.get("stop_reason"), str):
                        stop_reason = _map_stop_reason(event["stop_reason"])
                    if not saw_stream_deltas and not saw_assistant_blocks:
                        result_text = event.get("result")
                        if isinstance(result_text, str) and result_text:
                            visible, hidden = reasoning_filter.feed(result_text)
                            if visible or hidden:
                                yield StreamChunk(text=visible, reasoning=hidden)
                    completed = True
                    tail_visible, tail_hidden = reasoning_filter.finish()
                    yield StreamChunk(
                        text=tail_visible,
                        reasoning=tail_hidden,
                        finish_reason=stop_reason or "stop",
                        usage=latest_usage,
                    )
                    break

                elif etype == "error":
                    raise _ClaudeStreamError(_extract_result_error(event))

            if not completed:
                rc = await asyncio.wait_for(proc.wait(), timeout=min(5.0, max(0.5, remaining())))
                stderr_summary = " | ".join(stderr_tail)
                if rc != 0:
                    raise _ProcessExitedError(rc, stderr_summary)
                tail_visible, tail_hidden = reasoning_filter.finish()
                if tail_visible or tail_hidden or saw_stream_deltas or saw_assistant_blocks:
                    yield StreamChunk(
                        text=tail_visible,
                        reasoning=tail_hidden,
                        finish_reason=stop_reason or "stop",
                        usage=latest_usage,
                    )
                else:
                    raise _ProcessExitedError(rc, stderr_summary)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stderr_summary = " | ".join(stderr_tail)
            raise self._map_error(exc, stderr=stderr_summary) from None
        finally:
            await terminate_cli_process(proc)
            if stderr_task is not None and not stderr_task.done():
                stderr_task.cancel()
                await asyncio.gather(stderr_task, return_exceptions=True)
            if system_file is not None:
                unlink_file_reliably(system_file)

    def _map_error(self, exc: Exception, *, stderr: str = "") -> ProviderError:
        if isinstance(exc, ProviderError):
            return exc
        if isinstance(exc, TimeoutError):
            return ProviderTimeoutError(
                provider=self.name,
                public_detail="Claude Code CLI request timed out. Please retry.",
            )
        if isinstance(exc, (_ClaudeStreamError, _ProcessExitedError)):
            raw_msg = exc.message if isinstance(exc, _ClaudeStreamError) else exc.stderr_tail
            details = f"{raw_msg} {stderr}".lower()
            if _looks_like_auth_error(details):
                return ClaudeLoginRequiredError(
                    provider=self.name,
                    public_detail="Claude Code CLI is not signed in. Run `claude auth login` once to sign in.",
                )
            if _looks_like_rate_limit(details):
                return ProviderRateLimitError(
                    provider=self.name,
                    public_detail="Claude subscription rate limit reached. Please retry later.",
                )
            if "model" in details and ("not found" in details or "unknown" in details or "invalid" in details):
                return ProviderConfigurationError(
                    provider=self.name,
                    public_detail="Selected Claude model is unavailable. Try `sonnet` or refresh models.",
                )
            if isinstance(exc, _ProcessExitedError):
                return ProviderUnavailableError(
                    provider=self.name,
                    public_detail="Claude Code CLI exited unexpectedly. Please retry.",
                )
            return ProviderProtocolError(
                provider=self.name,
                public_detail="Claude Code CLI returned an error response.",
            )
        return ProviderProtocolError(
            provider=self.name,
            public_detail="Claude Code CLI request failed.",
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


def _build_claude_stdin_message(
    messages: list[Message],
    *,
    provider: str,
) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []

    if len(messages) == 1 and messages[0].role == "user":
        blocks.extend(_content_to_anthropic_blocks(messages[0].content, provider=provider))
    else:
        history_lines: list[str] = []
        for message in messages[:-1]:
            role_label = "User" if message.role == "user" else "Assistant"
            if isinstance(message.content, str):
                history_lines.append(f"[{role_label}]: {message.content}")
            else:
                fragments: list[str] = []
                for part in message.content:
                    if part["type"] == "image":
                        blocks.append(_image_part_to_anthropic_block(part, provider=provider))
                        fragments.append("[image]")
                    else:
                        fragments.append(part.get("text", ""))
                history_lines.append(f"[{role_label}]: {''.join(fragments)}")
        if history_lines:
            blocks.append({
                "type": "text",
                "text": "Conversation history:\n" + "\n".join(history_lines) + "\n\nCurrent message:",
            })
        blocks.extend(_content_to_anthropic_blocks(messages[-1].content, provider=provider))

    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": blocks,
        },
    }


def _content_to_anthropic_blocks(
    content: str | list[dict[str, Any]],
    *,
    provider: str,
) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    blocks: list[dict[str, Any]] = []
    for part in content:
        if part["type"] == "image":
            blocks.append(_image_part_to_anthropic_block(part, provider=provider))
        else:
            blocks.append({"type": "text", "text": part.get("text", "")})
    return blocks


def _image_part_to_anthropic_block(part: dict[str, Any], *, provider: str) -> dict[str, Any]:
    encoded = part.get("image_b64")
    mime = part.get("mime")
    if not isinstance(encoded, str) or not encoded or not isinstance(mime, str) or not mime:
        raise ProviderConfigurationError(
            provider=provider,
            public_detail="An image needs bytes and a MIME type.",
        )
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": mime,
            "data": encoded,
        },
    }


def _map_stop_reason(raw: str) -> str:
    lowered = raw.strip().lower()
    if lowered in {"max_tokens", "length"}:
        return "length"
    if lowered in {"end_turn", "stop", "stop_sequence"}:
        return "stop"
    return lowered or "stop"


def _extract_usage(raw: Any) -> Usage | None:
    if not isinstance(raw, dict):
        return None
    in_tok = _nonneg_int(raw.get("input_tokens") or raw.get("inputTokens"))
    cache_create = _nonneg_int(raw.get("cache_creation_input_tokens")) or 0
    cache_read = _nonneg_int(raw.get("cache_read_input_tokens")) or 0
    out_tok = _nonneg_int(raw.get("output_tokens") or raw.get("outputTokens"))
    if in_tok is None and out_tok is None:
        return None
    total_in = (in_tok + cache_create + cache_read) if in_tok is not None else None
    return Usage(input_tokens=total_in, output_tokens=out_tok)


def _merge_usage(previous: Usage | None, current: Usage) -> Usage:
    if previous is None:
        return current
    return Usage(
        input_tokens=current.input_tokens if current.input_tokens is not None else previous.input_tokens,
        output_tokens=current.output_tokens if current.output_tokens is not None else previous.output_tokens,
    )


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _extract_result_error(event: dict[str, Any]) -> str:
    for key in ("result", "message", "error"):
        val = event.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict) and isinstance(val.get("message"), str):
            return val["message"].strip()
    errors = event.get("errors")
    if isinstance(errors, list) and errors:
        return "; ".join(str(item) for item in errors[:3])
    return "Claude CLI reported an execution error."


def _looks_like_auth_error(text: str) -> bool:
    markers = (
        "not logged in",
        "not signed in",
        "login required",
        "please run /login",
        "claude auth login",
        "authentication_error",
        "authentication failed",
        "invalid api key",
        "unauthenticated",
        "unauthorized",
        "oauth token has expired",
        "401",
    )
    return any(marker in text for marker in markers)


def _looks_like_rate_limit(text: str) -> bool:
    markers = (
        "rate_limit",
        "rate limit",
        "too many requests",
        "usage limit",
        "quota",
        "overloaded",
        "429",
    )
    return any(marker in text for marker in markers)
