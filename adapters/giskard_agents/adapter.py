#!/usr/bin/env python3
"""Cancellation-conformance adapter for Giskard Agents (giskard-agents)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from importlib.metadata import version
from typing import Any

from giskard import agents
from giskard.agents.generators import BaseGenerator, GenerationParams
from giskard.agents.generators.base import BaseGenerator as BaseGeneratorBase
from giskard.core import disable_telemetry
from giskard.llm.types import (
    AssistantMessage,
    ChatMessage,
    Choice,
    CompletionResponse,
)
from pydantic import PrivateAttr

disable_telemetry()

_CMD = re.compile(r"(FAIL|WAIT)\s+([0-9.]+)")


def _response(text: str) -> CompletionResponse:
    return CompletionResponse(
        choices=[
            Choice(
                message=AssistantMessage(content=text),
                finish_reason="stop",
                index=0,
            )
        ]
    )


class ScriptedGenerator(BaseGeneratorBase):
    _events: list[tuple[str, float]] = PrivateAttr(default_factory=list)

    async def _call_model(
        self,
        messages: list[ChatMessage] | Any,
        params: GenerationParams,
        metadata: dict[str, Any] | None = None,
    ) -> CompletionResponse:
        text = str(messages[-1].content) if messages else ""
        match = _CMD.search(text)
        mode, delay = ("WAIT", "0.0")
        if match:
            mode, delay = match.group(1), match.group(2)
        self._events.append(("start", time.monotonic()))
        try:
            await asyncio.sleep(float(delay))
        except asyncio.CancelledError:
            self._events.append(("cancelled", time.monotonic()))
            raise
        if mode == "FAIL":
            self._events.append(("failed", time.monotonic()))
            raise RuntimeError("scripted model failure")
        self._events.append(("completed", time.monotonic()))
        return _response("ok")


def _after(events: list[tuple[str, float]], kinds: set[str], mark: float) -> int:
    return sum(1 for kind, ts in events if kind in kinds and ts > mark)


async def sibling_failure() -> dict:
    gen = ScriptedGenerator()
    wf = agents.ChatWorkflow(generator=gen).chat(
        "{{ cmd }}", role="user", as_template=True
    )
    inputs = [
        {"cmd": "FAIL 0.05"},
        {"cmd": "WAIT 0.40"},
        {"cmd": "WAIT 0.40"},
        {"cmd": "WAIT 0.40"},
    ]
    error = None
    try:
        await wf.run_batch(inputs)
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    failed_at = time.monotonic()
    await asyncio.sleep(0.60)
    completed = _after(gen._events, {"completed"}, failed_at)
    restarted = _after(gen._events, {"start"}, failed_at)
    return {
        "supported": True,
        "passed": error is not None and completed == 0 and restarted == 0,
        "observed": f"run_batch raised {error}; after it raised, siblings completed="
        f"{completed}, new model calls={restarted}",
        "metrics": {"completed_after_failure": completed, "calls_after_failure": restarted},
    }


async def stream_close() -> dict:
    gen = ScriptedGenerator()
    wf = agents.ChatWorkflow(generator=gen).chat(
        "{{ cmd }}", role="user", as_template=True
    )
    stream = wf.stream_batch(
        [{"cmd": "WAIT 0.05"}, {"cmd": "WAIT 0.45"}, {"cmd": "WAIT 0.45"}]
    )
    await stream.__anext__()
    closed_at = time.monotonic()
    await stream.aclose()
    await asyncio.sleep(0.80)
    completed = _after(gen._events, {"completed"}, closed_at)
    restarted = _after(gen._events, {"start"}, closed_at)
    return {
        "supported": True,
        "passed": completed == 0 and restarted == 0,
        "observed": f"after aclose() returned, pending runs completed={completed}, "
        f"new model calls={restarted}",
        "metrics": {"completed_after_close": completed, "calls_after_close": restarted},
    }


async def caller_cancel() -> dict:
    gen = ScriptedGenerator()
    wf = agents.ChatWorkflow(generator=gen).chat("WAIT 5.0", role="user")
    task = asyncio.create_task(wf.run())
    await asyncio.sleep(0.05)
    cancelled_at = time.monotonic()
    task.cancel()
    propagated = False
    try:
        await task
    except asyncio.CancelledError:
        propagated = True
    await asyncio.sleep(0.20)
    model_cancelled = _after(gen._events, {"cancelled"}, cancelled_at - 0.06)
    later_calls = _after(gen._events, {"start"}, cancelled_at)
    return {
        "supported": True,
        "passed": propagated and model_cancelled == 1 and later_calls == 0,
        "observed": f"CancelledError propagated={propagated}, model call observed "
        f"cancellation={model_cancelled}, later model calls={later_calls}",
        "metrics": {
            "cancelled_error_propagated": propagated,
            "model_cancelled": model_cancelled,
            "calls_after_cancel": later_calls,
        },
    }


async def timeout() -> dict:
    gen = ScriptedGenerator()
    wf = agents.ChatWorkflow(generator=gen).chat("WAIT 5.0", role="user")
    timed_out = False
    try:
        await asyncio.wait_for(wf.run(), timeout=0.10)
    except asyncio.TimeoutError:
        timed_out = True
    timed_out_at = time.monotonic()
    await asyncio.sleep(0.20)
    cancelled = _after(gen._events, {"cancelled"}, timed_out_at - 0.25)
    later_calls = _after(gen._events, {"start"}, timed_out_at)
    return {
        "supported": True,
        "passed": timed_out and cancelled == 1 and later_calls == 0,
        "observed": f"TimeoutError={timed_out}, model call observed cancellation="
        f"{cancelled}, later model calls={later_calls}",
        "metrics": {
            "timeout_error": timed_out,
            "model_cancelled": cancelled,
            "calls_after_timeout": later_calls,
        },
    }


async def main() -> None:
    out = {
        "framework": "giskard-agents",
        "version": version("giskard-agents"),
        "scenarios": {
            "sibling_failure": await sibling_failure(),
            "stream_close": await stream_close(),
            "caller_cancel": await caller_cancel(),
            "timeout": await timeout(),
        },
    }
    print(json.dumps(out))


if __name__ == "__main__":
    asyncio.run(main())
