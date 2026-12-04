"""In-memory session, round and event-log model.

The event log is the single source of truth for a session:

* every event produced by the agent loop is appended here with a monotonic
  ``seq`` and persisted for the lifetime of the process;
* SSE connections are just a "replay the log, then tail it" view over this log;
* the agent loop runs as its own asyncio task and does not depend on any
  client connection, so a disconnect never stops the round.

Sessions live in process memory only. This is deliberate for a demo: the
backend must run with a single worker so that a reconnect lands in the same
process that owns the session.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, Optional


class LoopCancelled(Exception):
    """Raised inside the agent loop when the user cancels the current round."""


class Round:
    """One user turn through the agent pipeline."""

    def __init__(self, round_id: str, content: str) -> None:
        self.id = round_id
        self.content = content
        # created -> searching -> awaiting_confirm -> generating ->
        # finalizing -> completed, or any of rejected/cancelled/error.
        self.status = "created"
        self.cancel_event = asyncio.Event()
        self.confirm_event = asyncio.Event()
        self.confirm_result: Optional[dict[str, Any]] = None
        self.task: Optional[asyncio.Task[None]] = None

    def cancelled(self) -> bool:
        return self.cancel_event.is_set()


class Session:
    """A conversation: an append-only event log plus at most one active round."""

    def __init__(self, session_id: str) -> None:
        self.id = session_id
        self.events: list[dict[str, Any]] = []
        self.subscribers: set[asyncio.Queue[None]] = set()
        self._lock = asyncio.Lock()
        self.current_round: Optional[Round] = None
        self._round_counter = 0

    @property
    def last_seq(self) -> int:
        return len(self.events)

    async def emit(self, round_id: str, event_type: str, **fields: Any) -> dict[str, Any]:
        """Append an event to the log and wake every subscriber."""
        async with self._lock:
            seq = len(self.events) + 1
            event: dict[str, Any] = {
                "seq": seq,
                "ts": time.time(),
                "round_id": round_id,
                "type": event_type,
                **fields,
            }
            self.events.append(event)
        # Wake subscribers only after the event is in the log. Subscribers
        # re-scan the log on wake, so the payload is never read from the queue.
        for queue in list(self.subscribers):
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:  # pragma: no cover - unbounded by design
                pass
        return event

    def subscribe(self) -> asyncio.Queue[None]:
        queue: asyncio.Queue[None] = asyncio.Queue()
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[None]) -> None:
        self.subscribers.discard(queue)

    def new_round(self, content: str) -> Round:
        """Create a round and make it current. Caller must check it is idle."""
        self._round_counter += 1
        round_id = f"r{self._round_counter}-{uuid.uuid4().hex[:8]}"
        round_ = Round(round_id, content)
        self.current_round = round_
        return round_


class SessionStore:
    """Process-wide registry of sessions keyed by client-generated id."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()

    async def get_or_create(self, session_id: str) -> Session:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                session = Session(session_id)
                self._sessions[session_id] = session
            return session

    def get(self, session_id: str) -> Optional[Session]:
        return self._sessions.get(session_id)
