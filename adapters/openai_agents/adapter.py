#!/usr/bin/env python3
"""Cancellation-conformance adapter for the OpenAI Agents SDK."""

from __future__ import annotations

import asyncio
import json
import time
from importlib.metadata import version
from typing import Any

from agents import Agent, Model, ModelResponse, Runner, RunConfig, Usage, function_tool
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)

_CFG = RunConfig(tracing_disabled=True)


def _message(text: str) -> ResponseOutputMessage:
    return ResponseOutputMessage(
        id="msg_conformance",
        content=[ResponseOutputText(annotations=[], text=text, type="output_text")],
        role="assistant",
        status="completed",
        type="message",
    )


def _usage() -> Usage:
    return Usage(requests=1, input_tokens=0, output_tokens=0, total_tokens=0)


class SlowModel(Model):
    def __init__(self, events: list[tuple[str, float]], started: asyncio.Event) -> None:
        self.events = events
        self.started = started
        self.calls = 0

    async def get_response(
        self,
        system_instructions,
        input,
        model_settings,
        tools,
        output_schema,
        handoffs,
        tracing,
        *,
        previous_response_id=None,
        conversation_id=None,
        prompt=None,
    ) -> ModelResponse:
        self.calls += 1
        self.events.append(("model_start", time.monotonic()))
        self.started.set()
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            self.events.append(("model_cancelled", time.monotonic()))
            raise
        return ModelResponse(output=[_message("ok")], usage=_usage(), response_id=None)

    async def stream_response(self, *args: Any, **kwargs: Any):
        raise NotImplementedError


class ToolCallModel(Model):
    def __init__(self, events: list[tuple[str, float]]) -> None:
        self.events = events
        self.calls = 0

    async def get_response(
        self,
        system_instructions,
        input,
        model_settings,
        tools,
        output_schema,
        handoffs,
        tracing,
        *,
        previous_response_id=None,
        conversation_id=None,
        prompt=None,
    ) -> ModelResponse:
        self.calls += 1
        self.events.append(("model_start", time.monotonic()))
        if self.calls == 1:
            return ModelResponse(
                output=[
                    ResponseFunctionToolCall(
                        arguments="{}",
                        call_id="call_conformance",
                        name="slow_tool",
                        type="function_call",
                    )
                ],
                usage=_usage(),
                response_id=None,
            )
        return ModelResponse(output=[_message("done")], usage=_usage(), response_id=None)

    async def stream_response(self, *args: Any, **kwargs: Any):
        raise NotImplementedError


async def caller_cancel() -> dict:
    events: list[tuple[str, float]] = []
    started = asyncio.Event()
    model = SlowModel(events, started)
    agent = Agent(name="conformance", model=model)
    task = asyncio.create_task(Runner.run(agent, "go", run_config=_CFG))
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
    model = ToolCallModel(events)

    @function_tool
    async def slow_tool() -> str:
        """Wait so the caller timeout can interrupt the tool."""
        events.append(("tool_start", time.monotonic()))
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            events.append(("tool_cancelled", time.monotonic()))
            raise
        events.append(("tool_done", time.monotonic()))
        return "tool-done"

    agent = Agent(name="conformance", model=model, tools=[slow_tool])
    timed_out = False
    before = time.monotonic()
    try:
        await asyncio.wait_for(
            Runner.run(agent, "go", run_config=_CFG), timeout=0.40
        )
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
        "framework": "openai-agents",
        "version": version("openai-agents"),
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
