"""Build and send the request of a role.

Lessons, the analysis and the connection test share this module. So the test sends what the work sends, and a
setting that a service refuses is handled in one place.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
import logging

from app.llm.presets import RoleAssignment
from app.llm.tagged_grammar import LOCAL_TAGGED_OUTPUT_PARAM
from app.providers.base import LLMProvider, LLMRequest, Message, StreamChunk
from app.providers.errors import ParameterRefusedError, ProviderConfigurationError
from app.providers.refusals import without_settings

_LOG = logging.getLogger(__name__)
# These settings steer the app or have their own field in the request. They are not part of the request body.
_NOT_FOR_THE_SERVICE = {
    "max_tokens", "temperature", "timeout_s", "json_object", "stop", "probe_max_tokens", "probe_timeout_s",
    LOCAL_TAGGED_OUTPUT_PARAM,
}


@dataclass
class Learned:
    """What a saved model has shown about itself since the app started."""

    refused: tuple[str, ...] = ()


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
    """The app sets no temperature of its own: many models refuse every value but their default."""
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
    """Stream the answer. A setting that the service refuses is left out, now and in later requests."""
    left_out = learned.refused
    while True:
        started = False
        try:
            async with aclosing(adapter.stream(without_settings(request, left_out))) as chunks:
                async for chunk in chunks:
                    if not started:
                        started = True
                        learned.refused = tuple(dict.fromkeys((*learned.refused, *left_out)))
                    yield chunk
            return
        except ParameterRefusedError as error:
            refused = [setting for setting in error.settings if setting not in left_out]
            if started or not refused:
                raise
            left_out = (*left_out, *refused)
            _LOG.warning(
                "%s does not accept %s for the model %s. The app leaves it out.",
                adapter.name, ", ".join(refused), request.model,
            )
