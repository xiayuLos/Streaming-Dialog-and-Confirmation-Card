"""Scripted agent loop: search -> confirm -> generate_image -> streamed reply.

There is no real model here. Each step is a timer plus hard-coded data, which
is enough to exercise the interesting engineering parts: an ordered event log,
cooperative cancellation, a blocking confirmation step, and streamed output.
"""

from __future__ import annotations

import asyncio
import urllib.parse
from typing import Any, Optional

from . import events
from .session import LoopCancelled, Round, Session

DEFAULT_SEARCH_DELAY = 1.4
DEFAULT_GENERATE_DELAY = 4.0
DEFAULT_CHAR_DELAY = 0.03

FAKE_SEARCH_RESULTS = [
    {
        "title": "扁平矢量插画入门简介",
        "url": "https://example.com/flat-illustration",
    },
    {
        "title": "好看的配色方案",
        "url": "https://example.com/color-palettes",
    },
    {
        "title": "提示词结构如何影响文生图效果",
        "url": "https://example.com/prompt-structure",
    },
]

ERROR_TEXT = "这次图片没能生成成功，所以本轮先结束。你可以再发一条消息重试。"


def build_prompt(content: str) -> str:
    """The initial image prompt shown on the confirmation card."""
    return f"一张简洁的扁平风格插画：{content}"


def placeholder_url(prompt: str) -> str:
    query = urllib.parse.urlencode({"text": prompt, "color": "#4f46e5"})
    return f"/api/placeholder?{query}"


class AgentLoop:
    """Executes exactly one round against a session."""

    def __init__(
        self,
        session: Session,
        round_: Round,
        *,
        search_delay: float = DEFAULT_SEARCH_DELAY,
        generate_delay: float = DEFAULT_GENERATE_DELAY,
        char_delay: float = DEFAULT_CHAR_DELAY,
    ) -> None:
        self.session = session
        self.round = round_
        self.search_delay = search_delay
        self.generate_delay = generate_delay
        self.char_delay = char_delay
        self.prompt = build_prompt(round_.content)
        self.confirmed_prompt = self.prompt
        self.fail_image = False
        self._active_tool: Optional[str] = None

    # -- helpers ------------------------------------------------------------
    async def _emit(self, event_type: str, **fields: Any) -> dict[str, Any]:
        return await self.session.emit(self.round.id, event_type, **fields)

    async def _sleep(self, seconds: float) -> None:
        """Sleep that wakes early and raises when the round is cancelled."""
        if self.round.cancelled():
            raise LoopCancelled()
        if seconds <= 0:
            await asyncio.sleep(0)
            return
        try:
            await asyncio.wait_for(self.round.cancel_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            return
        raise LoopCancelled()

    async def _wait_confirm(self) -> dict[str, Any]:
        """Block until the user answers the card or cancels the round."""
        confirm_task = asyncio.create_task(self.round.confirm_event.wait())
        cancel_task = asyncio.create_task(self.round.cancel_event.wait())
        try:
            await asyncio.wait(
                {confirm_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            for task in (confirm_task, cancel_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(confirm_task, cancel_task, return_exceptions=True)
        if self.round.cancelled() or not self.round.confirm_event.is_set():
            raise LoopCancelled()
        return self.round.confirm_result or {"action": "reject"}

    async def _stream_text(self, text: str) -> None:
        for char in text:
            await self._sleep(self.char_delay)
            await self._emit(events.TEXT_DELTA, delta=char)

    # -- pipeline -----------------------------------------------------------
    async def run(self) -> None:
        try:
            await self._step_search()
            if not await self._step_confirm():
                return
            if not await self._step_generate():
                return
            await self._step_final()
        except LoopCancelled:
            self.round.status = "cancelled"
            if self._active_tool is not None:
                await self._emit(
                    events.TOOL_END, tool=self._active_tool, ok=False, error="cancelled"
                )
                self._active_tool = None
            await self._emit(events.ROUND_END, reason=events.REASON_CANCELLED)
        except Exception as exc:  # pragma: no cover - defensive guard
            self.round.status = "error"
            await self._emit(events.ROUND_END, reason=events.REASON_ERROR, error=str(exc))
        finally:
            self.session.current_round = None

    async def _step_search(self) -> None:
        self.round.status = "searching"
        self._active_tool = "search"
        await self._emit(events.TOOL_START, tool="search")
        await self._sleep(self.search_delay)
        self._active_tool = None
        await self._emit(
            events.TOOL_END, tool="search", ok=True, result=FAKE_SEARCH_RESULTS
        )

    async def _step_confirm(self) -> bool:
        self.round.status = "awaiting_confirm"
        await self._emit(events.CONFIRM_REQUEST, prompt=self.prompt)
        result = await self._wait_confirm()
        action = result.get("action", "reject")
        chosen = (result.get("prompt") or "").strip() or self.prompt
        self.round.status = "confirmed" if action != "reject" else "rejected"
        await self._emit(events.CONFIRM_RESPONSE, action=action, prompt=chosen)
        if action == "reject":
            await self._emit(events.ROUND_END, reason=events.REASON_REJECTED)
            return False
        self.confirmed_prompt = chosen
        self.fail_image = bool(result.get("fail_image"))
        return True

    async def _step_generate(self) -> bool:
        self.round.status = "generating"
        self._active_tool = "generate_image"
        await self._emit(events.TOOL_START, tool="generate_image")
        await self._sleep(self.generate_delay)
        self._active_tool = None
        if self.fail_image:
            # Policy (documented in README): end the round with an error instead
            # of retrying or asking a follow-up question.
            await self._emit(
                events.TOOL_END,
                tool="generate_image",
                ok=False,
                error="image generation failed",
            )
            self.round.status = "error"
            await self._stream_text(ERROR_TEXT)
            await self._emit(events.ROUND_END, reason=events.REASON_ERROR)
            return False
        image_url = placeholder_url(self.confirmed_prompt)
        await self._emit(
            events.TOOL_END,
            tool="generate_image",
            ok=True,
            result={"image_url": image_url, "prompt": self.confirmed_prompt},
        )
        return True

    async def _step_final(self) -> None:
        self.round.status = "finalizing"
        text = (
            f"完成！我已经为“{self.confirmed_prompt}”生成了一张插画。"
            "如果想要别的风格，告诉我。"
        )
        await self._stream_text(text)
        self.round.status = "completed"
        await self._emit(
            events.ROUND_END, reason=events.REASON_COMPLETED, final_text=text
        )
