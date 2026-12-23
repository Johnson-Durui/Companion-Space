"""Build and send the request of a role.

Lessons, the analysis and the connection test share this module. So the test sends what the work sends, and what
a model does not take, or needs before it can answer, is handled in one place.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from dataclasses import dataclass
import logging

from app.llm.presets import RoleAssignment
from app.llm.tagged_grammar import LOCAL_TAGGED_OUTPUT_PARAM
from app.providers.base import LLMProvider, LLMRequest, Message, StreamChunk, Usage
from app.providers.errors import ParameterRefusedError, ProviderConfigurationError
from app.providers.refusals import OUTPUT_LIMIT, without_settings

_LOG = logging.getLogger(__name__)
# These settings steer the app or have their own field in the request. They are not part of the request body.
_NOT_FOR_THE_SERVICE = {
    "max_tokens", "temperature", "timeout_s", "json_object", "stop", "thinking_allowance",
    "probe_max_tokens", "probe_timeout_s", LOCAL_TAGGED_OUTPUT_PARAM,
}
# Most services count hidden thinking against the output limit. The limits in the app are meant for the answer, so
# a model that thinks gets this many tokens on top. It is a limit, not an order: unused tokens cost nothing.
_THINKING_TOKENS = 16_384
_MOST_THINKING_TOKENS = 32_768
# Hidden thinking gives no sign of life, so a request with room for it may stay silent for longer.
_THINKING_SECONDS = 120.0
_ONE_WORD = 96


@dataclass
class Learned:
    """What is known about a saved model: first from its settings, then from its answers while the app runs."""

    refused: tuple[str, ...] = ()
    thinking_tokens: int = 0
    longest_output: int | None = None
    thinks_without_end: bool = False

    def room(self, request: LLMRequest) -> int:
        return self._within_the_model(request, self.thinking_tokens)

    def more_room(self, request: LLMRequest, room: int) -> int:
        if self.thinks_without_end:
            return room
        return self._within_the_model(request, min(_MOST_THINKING_TOKENS, max(_THINKING_TOKENS, room * 2)))

    def _within_the_model(self, request: LLMRequest, room: int) -> int:
        if self.longest_output is None:
            return room
        return max(0, min(room, self.longest_output - request.max_tokens))


def thinking_tokens(params: Mapping[str, object]) -> int:
    """How many tokens the settings of a role reserve for thinking."""
    reserved = params.get("thinking_allowance")
    if isinstance(reserved, int) and not isinstance(reserved, bool):
        return max(0, reserved)
    # Roles saved by version 1 only have a larger limit for the connection test. It says that the model thinks.
    probe = params.get("probe_max_tokens")
    return _THINKING_TOKENS if isinstance(probe, int) and probe > _ONE_WORD else 0


def build_request(
    assignment: RoleAssignment,
    *,
    provider: str,
    system: str,
    messages: list[Message],
    max_tokens: int,
    timeout_s: float,
    temperature: float | None = None,
) -> LLMRequest:
    """`max_tokens` is the room for the answer. The app adds no temperature: many models take only their own."""
    params = assignment.params
    try:
        return LLMRequest(
            model=assignment.model,
            system=system,
            messages=messages,
            max_tokens=max_tokens,
            temperature=params.get("temperature") if temperature is None else temperature,
            stop=params.get("stop"),
            timeout_s=params.get("timeout_s", timeout_s),
            json_object=params.get("json_object", False),
            extra_body={key: value for key, value in params.items() if key not in _NOT_FOR_THE_SERVICE},
        )
    except ValueError:
        raise ProviderConfigurationError(
            provider=provider, public_detail="Review the request options in the role settings.",
        ) from None


async def send(adapter: LLMProvider, request: LLMRequest, learned: Learned) -> AsyncIterator[StreamChunk]:
    """Stream the answer of the model.

    Nothing is repeated once a word of the answer is out. Before that, a setting that the service refuses is left
    out, and a model that used up the whole limit with thinking is asked once more with more room.
    """
    left_out = learned.refused
    room = learned.room(request)
    widened = False
    spent = Usage(input_tokens=0, output_tokens=0)
    while True:
        started = answered = cut_off = False
        used = Usage(input_tokens=0, output_tokens=0)
        more_room = room if widened else learned.more_room(request, room)
        try:
            async with aclosing(adapter.stream(_outgoing(request, left_out, room))) as chunks:
                async for chunk in chunks:
                    if not started:
                        started = True
                        learned.refused = tuple(dict.fromkeys((*learned.refused, *left_out)))
                    answered = answered or bool(chunk.text.strip())
                    if chunk.reasoning and not learned.thinking_tokens:
                        learned.thinking_tokens = _THINKING_TOKENS
                    if chunk.usage is not None:
                        used = chunk.usage.model_copy(update={
                            name: value for name, value in used.model_dump().items()
                            if getattr(chunk.usage, name) is None
                        })
                        chunk = chunk.model_copy(update={"usage": _sum(spent, used)})
                    if chunk.finish_reason == "length" and not answered and more_room > room:
                        cut_off = True
                        chunk = chunk.model_copy(update={"finish_reason": None})
                    yield chunk
        except ParameterRefusedError as error:
            if started:
                raise
            if error.settings == (OUTPUT_LIMIT,):
                if not room:
                    raise
                # The model cannot write that much. What it can write is found by halving, once.
                learned.longest_output = request.max_tokens + (room // 2 if room > 2048 else 0)
                room = learned.room(request)
                continue
            refused = [setting for setting in error.settings if setting not in left_out]
            if not refused:
                raise
            left_out = (*left_out, *refused)
            _LOG.warning(
                "%s does not accept %s for the model %s. The app leaves it out.",
                adapter.name, ", ".join(refused), request.model,
            )
            continue
        if not cut_off:
            if widened and answered:
                learned.thinking_tokens = max(learned.thinking_tokens, room)
            elif widened:
                learned.thinks_without_end = True
            return
        widened = True
        spent = _sum(spent, used)
        room = more_room


def _outgoing(request: LLMRequest, left_out: tuple[str, ...], room: int) -> LLMRequest:
    outgoing = without_settings(request, left_out)
    if not room:
        return outgoing
    return outgoing.model_copy(update={
        "max_tokens": request.max_tokens + room, "timeout_s": request.timeout_s + _THINKING_SECONDS,
    })


def _sum(first: Usage, second: Usage) -> Usage:
    return Usage(
        input_tokens=(first.input_tokens or 0) + (second.input_tokens or 0),
        output_tokens=(first.output_tokens or 0) + (second.output_tokens or 0),
    )
