"""Unit tests for the agent loop state machine.

The loop is driven with tiny delays so each test finishes in milliseconds, and
the async task is awaited directly so assertions run after the round settles.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app import events
from app.agent import AgentLoop
from app.session import Round, Session

FAST = dict(search_delay=0.01, generate_delay=0.01, char_delay=0.0)


async def _start(session: Session, content: str, **delays: Any) -> tuple[Round, AgentLoop]:
    round_ = session.new_round(content)
    await session.emit(round_.id, events.USER_MESSAGE, content=content)
    loop = AgentLoop(session, round_, **delays)
    round_.task = asyncio.create_task(loop.run())
    return round_, loop


async def _wait_event(session: Session, event_type: str, timeout: float = 5.0) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        for event in session.events:
            if event["type"] == event_type:
                return event
        if asyncio.get_running_loop().time() > deadline:
            raise TimeoutError(
                f"did not see {event_type}; got {[e['type'] for e in session.events]}"
            )
        await asyncio.sleep(0.005)


async def _answer(round_: Round, action: str, prompt: str | None = None, fail_image: bool = False) -> None:
    round_.confirm_result = {"action": action, "prompt": prompt, "fail_image": fail_image}
    round_.confirm_event.set()


def _final_event(session: Session) -> dict:
    assert session.events[-1]["type"] == events.ROUND_END
    return session.events[-1]


def _streamed_text(session: Session) -> str:
    return "".join(e["delta"] for e in session.events if e["type"] == events.TEXT_DELTA)


@pytest.mark.asyncio
async def test_happy_path_completes() -> None:
    session = Session("s-happy")
    round_, _ = await _start(session, "a cat reading a book", **FAST)
    await _wait_event(session, events.CONFIRM_REQUEST)
    await _answer(round_, "approve")
    await asyncio.wait_for(round_.task, timeout=5)

    assert _final_event(session)["reason"] == "completed"
    types = [e["type"] for e in session.events]
    assert types[0] == events.USER_MESSAGE
    assert events.TOOL_START in types and events.TOOL_END in types
    assert _streamed_text(session)
    assert session.current_round is None


@pytest.mark.asyncio
async def test_modify_uses_edited_prompt() -> None:
    session = Session("s-modify")
    round_, _ = await _start(session, "a cat", **FAST)
    await _wait_event(session, events.CONFIRM_REQUEST)
    await _answer(round_, "modify", prompt="a red fox in snow")
    await asyncio.wait_for(round_.task, timeout=5)

    response = next(e for e in session.events if e["type"] == events.CONFIRM_RESPONSE)
    assert response["action"] == "modify"
    assert response["prompt"] == "a red fox in snow"

    gen_end = next(
        e
        for e in session.events
        if e["type"] == events.TOOL_END and e["tool"] == "generate_image"
    )
    assert gen_end["ok"] is True
    assert gen_end["result"]["prompt"] == "a red fox in snow"
    assert "red" in gen_end["result"]["image_url"]


@pytest.mark.asyncio
async def test_reject_ends_round_without_generation() -> None:
    session = Session("s-reject")
    round_, _ = await _start(session, "a cat", **FAST)
    await _wait_event(session, events.CONFIRM_REQUEST)
    await _answer(round_, "reject")
    await asyncio.wait_for(round_.task, timeout=5)

    assert _final_event(session)["reason"] == "rejected"
    assert "generate_image" not in [
        e["tool"] for e in session.events if e["type"] == events.TOOL_START
    ]
    assert session.current_round is None


@pytest.mark.asyncio
async def test_cancel_during_search() -> None:
    session = Session("s-cancel-search")
    round_, _ = await _start(
        session, "a cat", search_delay=30, generate_delay=30, char_delay=0
    )
    await _wait_event(session, events.TOOL_START)
    round_.cancel_event.set()
    await asyncio.wait_for(round_.task, timeout=5)

    assert _final_event(session)["reason"] == "cancelled"
    tool_ends = [e for e in session.events if e["type"] == events.TOOL_END]
    assert tool_ends and tool_ends[-1]["ok"] is False
    assert tool_ends[-1]["error"] == "cancelled"
    assert session.current_round is None


@pytest.mark.asyncio
async def test_cancel_during_generation() -> None:
    session = Session("s-cancel-gen")
    round_, _ = await _start(session, "a cat", search_delay=0.01, generate_delay=30, char_delay=0)
    await _wait_event(session, events.CONFIRM_REQUEST)
    await _answer(round_, "approve")

    deadline = asyncio.get_running_loop().time() + 5
    while not any(
        e["type"] == events.TOOL_START and e["tool"] == "generate_image"
        for e in session.events
    ):
        if asyncio.get_running_loop().time() > deadline:
            raise TimeoutError("generation never started")
        await asyncio.sleep(0.005)

    round_.cancel_event.set()
    await asyncio.wait_for(round_.task, timeout=5)

    assert _final_event(session)["reason"] == "cancelled"
    gen_end = [
        e
        for e in session.events
        if e["type"] == events.TOOL_END and e["tool"] == "generate_image"
    ]
    assert gen_end and gen_end[-1]["ok"] is False and gen_end[-1]["error"] == "cancelled"


@pytest.mark.asyncio
async def test_image_failure_ends_round_with_error() -> None:
    session = Session("s-fail")
    round_, _ = await _start(session, "a cat", **FAST)
    await _wait_event(session, events.CONFIRM_REQUEST)
    await _answer(round_, "approve", fail_image=True)
    await asyncio.wait_for(round_.task, timeout=5)

    assert _final_event(session)["reason"] == "error"
    gen_end = next(
        e
        for e in session.events
        if e["type"] == events.TOOL_END and e["tool"] == "generate_image"
    )
    assert gen_end["ok"] is False
    assert "没能生成" in _streamed_text(session)
    assert session.current_round is None


@pytest.mark.asyncio
async def test_sequence_numbers_are_contiguous() -> None:
    session = Session("s-seq")
    round_, _ = await _start(session, "a cat", **FAST)
    await _wait_event(session, events.CONFIRM_REQUEST)
    await _answer(round_, "approve")
    await asyncio.wait_for(round_.task, timeout=5)

    seqs = [e["seq"] for e in session.events]
    assert seqs == list(range(1, len(seqs) + 1))
