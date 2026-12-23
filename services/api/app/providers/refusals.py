"""Which optional setting of a request did a model service refuse?

A service answers "bad request" when one of its models does not take a setting, for example a temperature on
a model that thinks. The reason is only in the words of the answer, and every service words it differently.
This module finds the setting in those words, so the same request can go out again without it.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Iterator
from typing import Any

import httpx

from app.providers.base import LLMRequest
from app.providers.errors import ParameterRefusedError

_REFUSAL_STATUSES = {400, 422}
_MAX_BYTES = 64 * 1024
_MAX_CHARACTERS = 4000
# Under these keys a server repeats the request. Its words are not the reason for the refusal.
_REPEATED_REQUEST = {"input", "messages", "request", "prompt"}
_SAMPLING = {
    "temperature", "top_p", "topP", "top_k", "topK", "min_p", "n", "seed",
    "presence_penalty", "presencePenalty", "frequency_penalty", "frequencyPenalty",
}
_OTHER_NAMES = {
    "stop": ("stop", "stop_sequences"),
    "json_object": ("response_format", "json_object", "response_mime_type"),
}
_THINKING_WORDS = ("thinking", "reasoning", "effort", "budget")
OUTPUT_LIMIT = "max_tokens"
_OUTPUT_LIMIT_NAMES = ("max_tokens", "max_completion_tokens", "max_output_tokens", "context length", "context window")
_WORDS = re.compile(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])")


def explanation(body: bytes) -> str:
    """The words of an error answer, without the parts that repeat the request."""
    text = body[:_MAX_BYTES].decode("utf-8", errors="replace")
    try:
        text = " ".join(_texts(json.loads(text)))
    except (ValueError, RecursionError):
        pass
    return text[:_MAX_CHARACTERS]


def refused_settings(request: LLMRequest, text: str) -> tuple[str, ...]:
    """The optional settings of this request that the answer names as the reason."""
    settings = dict(_optional_settings(request))
    named = [setting for setting in settings if any(
        _mentions(text, name) for name in _OTHER_NAMES.get(setting, (_last(setting),))
    )]
    # "temperature may only be 1 when thinking is on" is about the temperature.
    sampling = [setting for setting in named if _last(setting) in _SAMPLING]
    if sampling or named:
        return tuple(sampling or named)
    if any(_mentions(text, name) for name in _OUTPUT_LIMIT_NAMES):
        return (OUTPUT_LIMIT,)
    words = [word for word in _THINKING_WORDS if _mentions(text, word)]
    return tuple(
        setting for setting, value in settings.items()
        if any(word in name.casefold() for word in words for name in (_last(setting), *_keys(value)))
    )


def without_settings(request: LLMRequest, settings: Iterable[str]) -> LLMRequest:
    changes: dict[str, Any] = {}
    options = copy.deepcopy(request.extra_body)
    for setting in settings:
        if setting in {"temperature", "stop"}:
            changes[setting] = None
        elif setting == "json_object":
            changes[setting] = False
        elif setting == "stream_options":
            # The adapter adds this one unless it is switched off.
            options[setting] = None
        else:
            group, _, name = setting.rpartition(".")
            container = options.get(group) if group else options
            if isinstance(container, dict):
                container.pop(name, None)
            if group and not container:
                options.pop(group, None)
    return request.model_copy(update={**changes, "extra_body": options})


async def raise_for_refusal(response: httpx.Response, request: LLMRequest, *, provider: str) -> None:
    """Raise when the service answered that it does not take one of the optional settings."""
    if response.status_code not in _REFUSAL_STATUSES:
        return
    body = bytearray()
    async for part in response.aiter_bytes():
        body += part
        if len(body) >= _MAX_BYTES:
            break
    raise_for_explanation(explanation(bytes(body)), request, provider=provider, status=response.status_code)


def raise_for_explanation(text: str, request: LLMRequest, *, provider: str, status: int) -> None:
    settings = refused_settings(request, text)
    if settings:
        raise ParameterRefusedError(provider=provider, settings=settings, upstream_status=status)


def _optional_settings(request: LLMRequest) -> Iterator[tuple[str, Any]]:
    if request.temperature is not None:
        yield "temperature", request.temperature
    if request.stop:
        yield "stop", request.stop
    if request.json_object:
        yield "json_object", True
    if "stream_options" not in request.extra_body:
        yield "stream_options", None
    for key, value in request.extra_body.items():
        if value is None:
            continue
        if isinstance(value, dict) and value and any(isinstance(nested, dict) for nested in value.values()):
            # A group of settings, such as generationConfig: only the refused one has to go.
            for name, nested in value.items():
                yield f"{key}.{name}", nested
        else:
            yield key, value


def _last(setting: str) -> str:
    return setting.rpartition(".")[2]


def _keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, nested in value.items():
            yield key
            yield from _keys(nested)


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in _REPEATED_REQUEST:
                yield from _texts(item)


def _mentions(text: str, name: str) -> bool:
    """top_p, topP, "top p" and top-p are the same name."""
    words = r"[\s_.\-]*".join(re.escape(word.casefold()) for word in _WORDS.findall(name))
    return re.search(rf"(?<![a-z0-9]){words}(?![a-z0-9])", text.casefold()) is not None
