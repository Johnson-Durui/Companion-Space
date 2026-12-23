"""A small piece of real work for the connection test.

A model that greets back can still fail at an analysis: it may refuse the settings, think until its room is used
up, or ignore the form of the answer. So the test lets it solve one little exam question, asked in the same way.
"""

from __future__ import annotations

import json
from contextlib import aclosing
from pathlib import Path

from app.llm.errors import LLMOutputError
from app.llm.presets import Role, RoleAssignment
from app.llm.prompts import DATA_POLICY, data_block, render_prompt
from app.llm.requests import Learned, build_request, send
from app.llm.safety import apply_safety_layer
from app.llm.tagged import strip_fence
from app.providers.base import LLMProvider, LLMRequest, Message

_PROMPT = "analysis/item_solve"
_QUESTION = {"type": "numeric", "stem": "What is 12 + 30?"}


async def solve_a_question(
    adapter: LLMProvider, role: Role, assignment: RoleAssignment, learned: Learned, prompts: Path,
) -> None:
    from app.analysis.item_verifier import _parse_solve

    prompt = render_prompt(prompts, _PROMPT, {
        "item_stem": data_block("item", json.dumps(_QUESTION, separators=(",", ":"))), "solve_attempt": "1",
    })
    request = build_request(
        assignment, provider=adapter.name, system=apply_safety_layer(DATA_POLICY, role=role, entrypoint=_PROMPT),
        messages=[Message(role="user", content=prompt)], max_tokens=1024, timeout_s=60,
    )
    for correction in (False, True):
        text = await visible_answer(adapter, request, learned)
        try:
            _parse_solve(strip_fence(text))
            return
        except ValueError as error:
            if correction:
                raise LLMOutputError(
                    public_detail="The model does not keep to the form of answer that the app works with.",
                    prompt_name=_PROMPT,
                ) from None
            request = request.model_copy(update={"messages": [
                *request.messages,
                Message(role="assistant", content=text),
                Message(role="user", content=(
                    f"The output has this problem: {error} Return only the complete corrected result."
                )),
            ]})


async def visible_answer(adapter: LLMProvider, request: LLMRequest, learned: Learned) -> str:
    """The whole answer. One that is empty or was cut off is an error."""
    parts: list[str] = []
    cut_off = False
    async with aclosing(send(adapter, request, learned)) as stream:
        async for chunk in stream:
            parts.append(chunk.text)
            cut_off = cut_off or chunk.finish_reason == "length"
    text = "".join(parts).strip()
    if cut_off or not text:
        raise LLMOutputError(
            public_detail="The model reached the output limit." if text else "The model produced no visible answer.",
            finish_reason="length" if cut_off else None, answered=bool(text),
        )
    return text
