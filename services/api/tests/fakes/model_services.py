"""Stand-ins for model services that apply the rules in the services' own documentation.

The rules, their addresses and the day they were read are in model_services.json. A stand-in answers
what the real service answers to a request it does not accept, so a setting that a service refuses
shows up in the tests and not first at a learner's desk.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
from typing import Any

import httpx

_RULES = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
READ_ON = date.fromisoformat(_RULES["read_on"])
SERVICES: dict[str, dict] = _RULES["services"]


@dataclass(frozen=True)
class Exchange:
    """One request as the service saw it and the status it answered."""

    model: str
    body: dict[str, Any]
    status: int
    cut_off: bool = False

    @property
    def output_limit(self) -> int:
        settings = self.body.get("generationConfig") or self.body
        return settings.get("maxOutputTokens") or settings.get("max_completion_tokens") or settings["max_tokens"]


def ordinary_answer(text: str) -> str:
    """What any model that can work with the app answers to a connection check and to an exam question."""
    if "color is the square" in text:
        return "Red"
    if "<solve>" in text:
        return (
            "<solve><answer>42</answer><confidence>high</confidence>"
            "<valid>true</valid><reason>Added twice.</reason></solve>"
        )
    return "Ready"


def _matches(value: Any, rule: Any) -> bool:
    if rule == "*":
        return value is not None
    if isinstance(rule, dict):
        return isinstance(value, dict) and all(key in value and _matches(value[key], rule[key]) for key in rule)
    return value == rule


def _named(rule: dict[str, Any]) -> str:
    key, value = next(iter(rule.items()))
    if key == "generationConfig":
        return _named(value)
    return key


class ModelService:
    """Answers the chat requests of one service. `thinks_for` is the length of the hidden thinking in tokens."""

    def __init__(
        self, name: str, *, answer: Callable[[str], str] = ordinary_answer, thinks_for: int = 40,
        max_output: int | None = None, today: date = READ_ON,
    ) -> None:
        self.rules = SERVICES[name]
        self.max_output = max_output
        self.format = self.rules["format"]
        self.answer = answer
        self.thinks_for = thinks_for
        self.today = today
        self.exchanges: list[Exchange] = []

    @property
    def refused(self) -> list[Exchange]:
        return [exchange for exchange in self.exchanges if exchange.status != 200]

    def attach(self, adapter: Any) -> Any:
        """Give an adapter that the app built a line to this stand-in instead of the internet."""
        transport = httpx.MockTransport(self.handle)
        if self.format == "gemini":
            from google import genai
            from google.genai import types

            adapter._client_factory = lambda *, api_key, timeout_seconds: genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    api_version="v1beta", retry_options=types.HttpRetryOptions(attempts=1),
                    httpx_async_client=httpx.AsyncClient(transport=transport, timeout=timeout_seconds),
                ),
            )
        elif self.format == "anthropic":
            adapter.transport = transport
        else:
            adapter._transport = transport
        return adapter

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": model} for model in self.rules["models"]]})
        if path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": ""})
        body = json.loads(request.content)
        model = body.get("model") or path.rsplit("/", 1)[-1].partition(":")[0]
        if path.endswith("/embeddings"):
            rows = [{"index": index, "embedding": [1.0, 0.0]} for index, _ in enumerate(body["input"])]
            return httpx.Response(200, json={"data": rows})
        problem = self._problem(model, body)
        if problem:
            self.exchanges.append(Exchange(model, body, problem[0]))
            return self._refusal(*problem)
        return self._reply(model, body)

    def _problem(self, model: str, body: dict[str, Any]) -> tuple[int, str, str] | None:
        rule = self.rules["models"].get(model)
        if rule is None or ("ends" in rule and self.today >= date.fromisoformat(rule["ends"])):
            return 404, "model", f"The model `{model}` does not exist or you do not have access to it."
        for key in body:
            if key not in self.rules["accepts"]:
                return 400, key, f"{key}: Extra inputs are not permitted"
        for refused in rule.get("refuses", ()):
            if _matches(body, refused):
                return 400, _named(refused), f"Unsupported parameter: '{_named(refused)}' is not supported with this model."
        settings = body.get("generationConfig") or body
        temperature = settings.get("temperature")
        low, high = rule["temperature"]
        if self._thinks(rule, body):
            low, high = rule.get("temperature_while_thinking", (low, high))
        if temperature is not None and not low <= temperature <= high:
            allowed = f"only {low} is allowed for this model" if low == high else f"it must be between {low} and {high}"
            return 400, "temperature", f"invalid temperature: {allowed}"
        limit = Exchange(model, body, 200).output_limit
        longest = self.max_output or rule.get("max_output", limit)
        if limit > longest:
            return 400, "max_tokens", (
                f"max_tokens: {limit} > {longest}, which is the maximum allowed number of output tokens"
            )
        return None

    def _thinks(self, rule: dict[str, Any], body: dict[str, Any]) -> bool:
        switched_off = any(_matches(body, part) for part in self.rules.get("thinking_off", ()))
        if rule["thinks"] == "unless_off":
            return not switched_off
        if rule["thinks"] == "if_on":
            return not switched_off and any(_matches(body, part) for part in self.rules.get("thinking_on", ()))
        return rule["thinks"] == "always"

    def _refusal(self, status: int, parameter: str, message: str) -> httpx.Response:
        if self.format == "anthropic":
            kind = "not_found_error" if status == 404 else "invalid_request_error"
            return httpx.Response(status, json={"type": "error", "error": {"type": kind, "message": message}})
        if self.format == "gemini":
            return httpx.Response(status, json={"error": {
                "code": status, "message": message, "status": "NOT_FOUND" if status == 404 else "INVALID_ARGUMENT",
            }})
        return httpx.Response(status, json={"error": {
            "message": message, "type": "invalid_request_error", "param": parameter, "code": None,
        }})

    def _reply(self, model: str, body: dict[str, Any]) -> httpx.Response:
        rule = self.rules["models"][model]
        text = self.answer(_last_message(body))
        thinking = self.thinks_for if self._thinks(rule, body) else 0
        counted = thinking if rule.get("limit_covers_thinking", True) else 0
        limit = Exchange(model, body, 200).output_limit
        room = max(0, limit - counted)
        cut = _tokens(text) > room
        if cut:
            text = text[:room * 3]
            thinking = min(thinking, limit)
        self.exchanges.append(Exchange(model, body, 200, cut))
        events = getattr(self, f"_{self.format}_events")(text, thinking, cut)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=events)

    def _openai_events(self, text: str, thinking: int, cut: bool) -> str:
        chunks: list[dict[str, Any]] = []
        if thinking and not self.rules.get("thinking_is_hidden"):
            chunks.append({"choices": [{"index": 0, "delta": {"reasoning_content": "thinking"}, "finish_reason": None}]})
        if text:
            chunks.append({"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]})
        chunks.append({"choices": [{"index": 0, "delta": {}, "finish_reason": "length" if cut else "stop"}]})
        chunks.append({"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": thinking + _tokens(text)}})
        return "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"

    def _anthropic_events(self, text: str, thinking: int, cut: bool) -> str:
        events: list[dict[str, Any]] = [{"type": "message_start", "message": {"usage": {"input_tokens": 9}}}]
        if thinking:
            events.append({"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": ""}})
        if text:
            events.append({"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}})
        events.append({
            "type": "message_delta", "delta": {"stop_reason": "max_tokens" if cut else "end_turn"},
            "usage": {"output_tokens": thinking + _tokens(text)},
        })
        events.append({"type": "message_stop"})
        return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)

    def _gemini_events(self, text: str, thinking: int, cut: bool) -> str:
        candidate: dict[str, Any] = {"finishReason": "MAX_TOKENS" if cut else "STOP"}
        if text:
            candidate["content"] = {"role": "model", "parts": [{"text": text}]}
        chunk = {"candidates": [candidate], "usageMetadata": {
            "promptTokenCount": 9, "candidatesTokenCount": _tokens(text), "thoughtsTokenCount": thinking,
        }}
        return f"data: {json.dumps(chunk)}\n\n"


def _tokens(text: str) -> int:
    return max(1, len(text) // 3) if text else 0


def _last_message(body: dict[str, Any]) -> str:
    message = (body.get("messages") or body.get("contents"))[-1]
    content = message.get("content") or message.get("parts")
    if isinstance(content, str):
        return content
    return " ".join(part.get("text", "") for part in content)
