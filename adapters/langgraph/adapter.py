#!/usr/bin/env python3
"""Cancellation-conformance adapter for LangGraph."""

from __future__ import annotations

import asyncio
import json
import time
from importlib.metadata import version
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class State(TypedDict):
    x: int


def _graph(nodes: list[tuple[str, object]]):
    builder = StateGraph(State)
    for name, fn in nodes:
        builder.add_node(name, fn)
    builder.add_edge(START, nodes[0][0])
    for (name, _), (next_name, _) in zip(nodes, nodes[1:]):
        builder.add_edge(name, next_name)
    builder.add_edge(nodes[-1][0], END)
    return builder.compile()


async def sibling_failure() -> dict:
    return {"supported": False}


async def stream_close() -> dict:
    events: list[tuple[str, float]] = []

    async def first(state: State) -> State:
        return {"x": state["x"] + 1}

    async def slow(state: State) -> State:
        events.append(("slow_start", time.monotonic()))
        try:
            await asyncio.sleep(0.45)
        except asyncio.CancelledError:
            events.append(("slow_cancelled", time.monotonic()))
            raise
        events.append(("slow_done", time.monotonic()))
        return {"x": state["x"] + 1}

    graph = _graph([("first", first), ("slow", slow)])
    stream = graph.astream({"x": 0}, stream_mode="updates")
    await stream.__anext__()
    closed_at = time.monotonic()
    await stream.aclose()
    await asyncio.sleep(0.70)
    done = sum(1 for e, t in events if e == "slow_done" and t > closed_at)
    started = sum(1 for e, t in events if e == "slow_start" and t > closed_at)
    return {
        "supported": True,
        "passed": done == 0 and started == 0,
        "observed": f"after aclose() returned, pending node started={started}, "
        f"completed={done}",
        "metrics": {"runs_completed_after_close": done, "nodes_started_after_close": started},
    }


async def caller_cancel() -> dict:
    events: list[tuple[str, float]] = []
    started = asyncio.Event()

    async def slow(state: State) -> State:
        events.append(("node_start", time.monotonic()))
        started.set()
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            events.append(("node_cancelled", time.monotonic()))
            raise
        return {"x": 1}

    graph = _graph([("slow", slow)])
    task = asyncio.create_task(graph.ainvoke({"x": 0}))
    await asyncio.wait_for(started.wait(), timeout=1.0)
    cancelled_at = time.monotonic()
    task.cancel()
    propagated = False
    try:
        await task
    except asyncio.CancelledError:
        propagated = True
    await asyncio.sleep(0.20)
    cancelled = sum(1 for e, t in events if e == "node_cancelled" and t >= cancelled_at)
    return {
        "supported": True,
        "passed": propagated and cancelled == 1,
        "observed": f"CancelledError propagated={propagated}, pending node observed "
        f"cancellation={cancelled}",
        "metrics": {"cancelled_error_propagated": propagated, "node_cancelled": cancelled},
    }


async def timeout() -> dict:
    events: list[tuple[str, float]] = []

    async def model(state: State) -> State:
        return {"x": 1}

    async def slow_tool(state: State) -> State:
        events.append(("tool_start", time.monotonic()))
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            events.append(("tool_cancelled", time.monotonic()))
            raise
        events.append(("tool_done", time.monotonic()))
        return {"x": 2}

    graph = _graph([("model", model), ("slow_tool", slow_tool)])
    timed_out = False
    before = time.monotonic()
    try:
        await asyncio.wait_for(graph.ainvoke({"x": 0}), timeout=0.40)
    except asyncio.TimeoutError:
        timed_out = True
    after_timeout = time.monotonic()
    await asyncio.sleep(0.20)
    tool_started = sum(1 for e, t in events if e == "tool_start" and t >= before)
    tool_cancelled = sum(1 for e, t in events if e == "tool_cancelled" and t >= before)
    tool_done = sum(1 for e, t in events if e == "tool_done" and t >= before)
    later = sum(1 for e, t in events if e == "tool_start" and t > after_timeout)
    return {
        "supported": True,
        "passed": timed_out and tool_cancelled == 1 and tool_done == 0 and later == 0,
        "observed": f"TimeoutError={timed_out}, tool started={tool_started}, tool "
        f"observed cancellation={tool_cancelled}, tool completed after timeout={tool_done}, "
        f"later tool starts={later}",
        "metrics": {
            "timeout_error": timed_out,
            "tool_started": tool_started,
            "tool_cancelled": tool_cancelled,
            "tool_completed_after_timeout": tool_done,
            "calls_after_timeout": later,
        },
    }


async def main() -> None:
    out = {
        "framework": "langgraph",
        "version": version("langgraph"),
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
