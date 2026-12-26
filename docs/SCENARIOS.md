# Cancellation conformance scenarios (v0.1)

Adapters exercise the same cancellation questions through each framework’s native
APIs, using deterministic local stubs: no API keys or provider network calls.
The operation under observation can differ between adapters. The property under
test is whether cancelling an agent operation actually stops work, rather than
merely abandoning the caller.

| Id | Scenario | Property | Pass condition |
|---|---|---|---|
| `sibling_failure` | One run in a parallel batch raises while the others are in flight | A failed batch cancels its outstanding siblings instead of leaving them running | After the batch call raises, no sibling completes and none starts another model call during a 600 ms observation window |
| `stream_close` | Consumer closes an async result stream after the first result | Closing the stream prevents pending work from completing | Giskard: no pending batch run completes or starts another model call; LangGraph: no later node starts or completes. Events are counted from immediately before `aclose()` through the 800 ms / 700 ms post-close observation, respectively |
| `caller_cancel` | Caller cancels the task awaiting a run while a slow operation is pending | Cancellation propagates to the in-flight work | The awaiting task raises `CancelledError`; the model call observes cancellation and no later call starts, or (LangGraph) the pending node observes cancellation |
| `timeout` | Caller wraps a run in `asyncio.wait_for` while slow work is running | A timeout cancels the in-flight operation and propagates `TimeoutError` | `wait_for` raises `TimeoutError`; the instrumented operation observes cancellation. Giskard tests a model call; the other adapters test tools or a tool node, with no subsequent work as defined by each adapter |

`n/a` means the framework has no built-in API for that shape (for example, no
parallel batch runner); it is not a pass.

## What this is not

- Not a comparison of framework quality or speed.
- Not a trace-fidelity benchmark; telemetry and token-usage behaviour on
  cancellation are out of scope for v0.1.
- Not a test of HTTP provider cancellation; all model calls are local async stubs.

## Known timing choices

The batch and stream observation windows (600 ms, 700 ms or 800 ms) are much
longer than the scripted work (~50 ms for the first result and 400–500 ms for the pending siblings), so a
running sibling has time to finish and be counted. Adapters use `asyncio` only
and run with a single event loop.
