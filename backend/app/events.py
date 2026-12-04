"""Event type constants and SSE serialization helpers.

Every event shares the same envelope::

    {"seq": int, "ts": float, "round_id": str, "type": str, ...}

The ``seq`` is assigned by the session and is strictly increasing within a
session. Clients remember the last ``seq`` they applied and reconnect with it
so the server can replay everything that was missed.
"""

from __future__ import annotations

import json
from typing import Any

# --- event type names -------------------------------------------------------
USER_MESSAGE = "user_message"
TOOL_START = "tool_start"
TOOL_END = "tool_end"
CONFIRM_REQUEST = "confirm_request"
CONFIRM_RESPONSE = "confirm_response"
TEXT_DELTA = "text_delta"
ROUND_END = "round_end"

# --- round end reasons ------------------------------------------------------
REASON_COMPLETED = "completed"
REASON_CANCELLED = "cancelled"
REASON_REJECTED = "rejected"
REASON_ERROR = "error"

ROUND_END_REASONS = frozenset(
    {REASON_COMPLETED, REASON_CANCELLED, REASON_REJECTED, REASON_ERROR}
)

# A bare SSE comment used as a keepalive while a session is idle.
SSE_KEEPALIVE = ": keepalive\n\n"


def sse_data(event: dict[str, Any]) -> str:
    """Serialize one event as an SSE frame carrying the JSON payload."""
    payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event['seq']}\ndata: {payload}\n\n"
