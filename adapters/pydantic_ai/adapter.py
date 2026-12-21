#!/usr/bin/env python3
"""Cancellation-conformance adapter for Pydantic AI."""

from __future__ import annotations

import os

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")

import asyncio
import json
import time
from importlib.metadata import version

from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel


async def caller_cancel() -> dict:
    events: list[tuple[str, float]] = []
    started = asyncio.Event()

    async def model(messages, info: AgentInfo) -> ModelResponse:
        events.append(("model_start", time.monotonic()))
        started.set()
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            events.append(("model_cancelled", time.monotonic()))
            raise
        return ModelResponse(parts=[TextPart("ok")])

    agent = Agent(FunctionModel(model))
    task = asyncio.create_task(agent.run("go"))
    await asyncio.wait_for(started.wait(), timeout=1.0)
    cancelled_at = time.monotonic()
    task.cancel()
    propagated = False
    try:
        await task
    except asyncio.CancelledError:
        propagated = True
    await asyncio.sleep(0.20)
    cancelled = sum(1 for e, t in events if e == "model_cancelled" and t >= cancelled_at)
    later = sum(1 for e, t in events if e == "model_start" and t > cancelled_at)
    return {
        "supported": True,
        "passed": propagated and cancelled == 1 and later == 0,
        "observed": f"CancelledError propagated={propagated}, model call observed "
        f"cancellation={cancelled}, later model calls={later}",
        "metrics": {
            "cancelled_error_propagated": propagated,
            "model_cancelled": cancelled,
            "calls_after_cancel": later,
        },
    }


async def timeout() -> dict:
    events: list[tuple[str, float]] = []
    model_calls = 0

    async def model(messages, info: AgentInfo) -> ModelResponse:
        nonlocal model_calls
        model_calls += 1
        events.append(("model_start", time.monotonic()))
        if model_calls == 1:
            return ModelResponse(parts=[ToolCallPart("slow_tool", {})])
        return ModelResponse(parts=[TextPart("done")])

    agent = Agent(FunctionModel(model))

    @agent.tool_plain
    async def slow_tool() -> str:
        events.append(("tool_start", time.monotonic()))
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            events.append(("tool_cancelled", time.monotonic()))
            raise
        events.append(("tool_done", time.monotonic()))
        return "tool-done"

    timed_out = False
    before = time.monotonic()
    try:
        await asyncio.wait_for(agent.run("go"), timeout=0.40)
    except asyncio.TimeoutError:
        timed_out = True
    after_timeout = time.monotonic()
    await asyncio.sleep(0.20)
    tool_started = sum(1 for e, t in events if e == "tool_start" and t >= before)
    tool_cancelled = sum(
        1 for e, t in events if e == "tool_cancelled" and t >= before
    )
    tool_done = sum(1 for e, t in events if e == "tool_done" and t >= before)
    later_models = sum(1 for e, t in events if e == "model_start" and t > after_timeout)
    return {
        "supported": True,
        "passed": timed_out and tool_cancelled == 1 and tool_done == 0 and later_models == 0,
        "observed": f"TimeoutError={timed_out}, tool observed cancellation="
        f"{tool_cancelled}, tool completed after timeout={tool_done}, later model calls={later_models}",
        "metrics": {
            "timeout_error": timed_out,
            "tool_started": tool_started,
            "tool_cancelled": tool_cancelled,
            "tool_completed_after_timeout": tool_done,
            "calls_after_timeout": later_models,
        },
    }


async def main() -> None:
    out = {
        "framework": "pydantic-ai",
        "version": version("pydantic-ai"),
        "scenarios": {
            "sibling_failure": {"supported": False},
            "stream_close": {"supported": False},
            "caller_cancel": await caller_cancel(),
            "timeout": await timeout(),
        },
    }
    print(json.dumps(out))


if __name__ == "__main__":
    asyncio.run(main())
