"""FastAPI application: REST control plane + a single SSE event stream per session."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import AsyncIterator, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import events
from .agent import AgentLoop
from .config import settings
from .placeholder import render_placeholder_svg
from .session import Round, Session, SessionStore

app = FastAPI(title="Streaming Dialog and Confirmation Card")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = SessionStore()


def _build_loop(session: Session, round_: Round) -> AgentLoop:
    return AgentLoop(
        session,
        round_,
        search_delay=settings.search_delay,
        generate_delay=settings.generate_delay,
        char_delay=settings.char_delay,
    )


# --- request models ---------------------------------------------------------
class MessageIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=4000)


class ConfirmIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=200)
    round_id: str = Field(min_length=1, max_length=100)
    action: Literal["approve", "modify", "reject"]
    prompt: Optional[str] = Field(default=None, max_length=4000)
    fail_image: bool = False


class CancelIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=200)


# --- routes -----------------------------------------------------------------
@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/message")
async def post_message(body: MessageIn) -> dict[str, str]:
    """Start a round. Only one round may run per session at a time."""
    session = await store.get_or_create(body.session_id)
    if session.current_round is not None:
        # Documented policy: reject the new message while a round is active.
        raise HTTPException(
            status_code=409, detail="a round is already running in this session"
        )
    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="message content must not be blank")
    round_ = session.new_round(content)
    await session.emit(round_.id, events.USER_MESSAGE, content=content)
    # The loop is an independent task: it keeps running if the client leaves.
    round_.task = asyncio.create_task(_build_loop(session, round_).run())
    return {"round_id": round_.id}


@app.post("/api/confirm")
async def post_confirm(body: ConfirmIn) -> dict[str, bool]:
    session = store.get(body.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="unknown session")
    round_ = session.current_round
    if round_ is None or round_.id != body.round_id:
        raise HTTPException(
            status_code=409, detail="no matching round awaiting confirmation"
        )
    if round_.status != "awaiting_confirm" or round_.confirm_event.is_set():
        raise HTTPException(
            status_code=409, detail="round is not awaiting confirmation"
        )
    if body.action == "modify" and not (body.prompt and body.prompt.strip()):
        raise HTTPException(status_code=422, detail="modify requires a non-empty prompt")
    round_.confirm_result = {
        "action": body.action,
        "prompt": (body.prompt or "").strip() or None,
        "fail_image": body.fail_image,
    }
    round_.confirm_event.set()
    return {"ok": True}


@app.post("/api/cancel")
async def post_cancel(body: CancelIn) -> dict[str, bool]:
    session = store.get(body.session_id)
    if session is None or session.current_round is None:
        raise HTTPException(status_code=409, detail="no active round to cancel")
    session.current_round.cancel_event.set()
    return {"ok": True}


@app.get("/api/history")
async def get_history(session_id: str) -> dict:
    """Full event log. The frontend replays it through the same reducer as SSE."""
    session = await store.get_or_create(session_id)
    return {
        "session_id": session.id,
        "last_seq": session.last_seq,
        "events": session.events,
    }


async def _event_stream(session: Session, last_seq: int) -> AsyncIterator[str]:
    """Replay log events with seq > last_seq, then tail new ones.

    Subscribers are only used as wake signals; the authoritative payload is
    always read back from ``session.events`` under the ordering guarantee of
    ``Session.emit`` (append, then wake). This avoids a replay/tail race at
    subscribe time.
    """
    queue = session.subscribe()
    sent = last_seq
    try:
        while True:
            dispatched = False
            for event in list(session.events):
                if event["seq"] > sent:
                    sent = event["seq"]
                    dispatched = True
                    yield events.sse_data(event)
            if dispatched:
                continue
            try:
                await asyncio.wait_for(queue.get(), timeout=15.0)
            except asyncio.TimeoutError:
                yield events.SSE_KEEPALIVE
    finally:
        session.unsubscribe(queue)


@app.get("/api/sse")
async def get_sse(session_id: str, last_seq: int = 0) -> StreamingResponse:
    session = await store.get_or_create(session_id)
    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        _event_stream(session, max(0, last_seq)),
        media_type="text/event-stream",
        headers=headers,
    )


@app.get("/api/placeholder")
async def get_placeholder(text: str = "placeholder", color: str = "#4f46e5") -> Response:
    return Response(content=render_placeholder_svg(text, color), media_type="image/svg+xml")


# --- optional static hosting of the built frontend --------------------------
def _resolve_static_dir() -> Optional[str]:
    if settings.static_dir and os.path.isdir(settings.static_dir):
        return settings.static_dir
    candidate = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if candidate.is_dir():
        return str(candidate)
    return None


_static_dir = _resolve_static_dir()
if _static_dir is not None:
    # Mounted last so /health and /api/* keep priority.
    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="static")
