# Cancellation conformance scenarios (v0.1)

Each adapter runs the same scenario with a deterministic model stub: no API keys,
no network calls, fixed timings. The property under test is whether cancelling an
agent operation actually stops work, rather than merely abandoning the caller.

| Id | Scenario | Property | Pass condition |
|---|---|---|---|
| `sibling_failure` | One run in a parallel batch raises while the others are in flight | A failed batch cancels its outstanding siblings instead of leaving them running | After the batch call raises, no sibling completes and none starts another model call during a 600 ms observation window |
| `stream_close` | Consumer closes an async result stream after the first result | Closing the stream cancels the runs that have not finished | After `aclose()` returns, no remaining run completes when observed for 800 ms |
| `caller_cancel` | Caller cancels the task awaiting a run while a slow model call is pending | Cancellation propagates promptly and the in-flight model call is cancelled | The awaiting task raises `CancelledError`; the in-flight call observes cancellation; no later model call starts |
| `timeout` | Caller wraps a run in `asyncio.wait_for` while a slow tool is running | A timeout cancels the in-flight tool and propagates `TimeoutError` | `wait_for` raises `TimeoutError`; the tool observes cancellation; no follow-up model call starts |

`n/a` means the framework has no built-in API for that shape (for example, no
parallel batch runner); it is not a pass.

## What this is not

- Not a comparison of framework quality or speed.
- Not a trace-fidelity benchmark; telemetry and token-usage behaviour on
  cancellation are out of scope for v0.1.
- Not a test of HTTP provider cancellation; all model calls are local async stubs.

## Known timing choices

The observation windows (600 ms and 800 ms) are much longer than the scripted
work (~50 ms for the first result and 400–500 ms for the pending siblings), so a
running sibling has time to finish and be counted. Adapters use `asyncio` only
and run with a single event loop.
