"""API-level tests: conflict rules and validation around the SSE control plane."""

from __future__ import annotations

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app, store


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _cleanup(session_id: str) -> None:
    session = store.get(session_id)
    if session is None or session.current_round is None:
        return
    session.current_round.cancel_event.set()
    if session.current_round.task is not None:
        await asyncio.wait_for(session.current_round.task, timeout=5)


@pytest.mark.asyncio
async def test_health() -> None:
    async with _client() as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_second_message_rejected_while_round_runs() -> None:
    session_id = "api-busy"
    async with _client() as client:
        first = await client.post(
            "/api/message", json={"session_id": session_id, "content": "hello"}
        )
        assert first.status_code == 200
        second = await client.post(
            "/api/message", json={"session_id": session_id, "content": "again"}
        )
        assert second.status_code == 409
    await _cleanup(session_id)


@pytest.mark.asyncio
async def test_confirm_requires_matching_round() -> None:
    session_id = "api-confirm"
    async with _client() as client:
        created = await client.post(
            "/api/message", json={"session_id": session_id, "content": "hi"}
        )
        round_id = created.json()["round_id"]

        too_early = await client.post(
            "/api/confirm",
            json={"session_id": session_id, "round_id": round_id, "action": "approve"},
        )
        assert too_early.status_code == 409

        unknown_session = await client.post(
            "/api/confirm",
            json={"session_id": "does-not-exist", "round_id": round_id, "action": "approve"},
        )
        assert unknown_session.status_code == 404
    await _cleanup(session_id)


@pytest.mark.asyncio
async def test_cancel_without_round_returns_conflict() -> None:
    async with _client() as client:
        response = await client.post("/api/cancel", json={"session_id": "api-idle"})
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_empty_message_is_rejected() -> None:
    async with _client() as client:
        response = await client.post(
            "/api/message", json={"session_id": "api-empty", "content": ""}
        )
    assert response.status_code == 422
