# Engineering decisions

**Scope:** the v0.1 deterministic cancellation pilot and its
[recorded baseline](../results/baseline-2026-12-21.json).

| Decision | Why | Trade-off |
| --- | --- | --- |
| Local scripted work instead of a hosted model | Isolate cancellation behavior from provider latency, charges and model variation. | Does not establish HTTP/provider cancellation, token usage or distributed execution safety. |
| Separate adapter subprocess and interpreter for each framework | Incompatible dependency trees cannot interfere; the runner can detect an adapter timeout or invalid report. | Setup downloads several separate environments. The subprocess boundary is not a security sandbox. |
| Observe the underlying operation, not just the caller's exception | A returned error can coexist with remaining work. The Giskard baseline records three siblings completing after a batch failure, and two pending runs completing after stream closure. | Native APIs differ; a model call, batch or graph node is not identical to a tool path. Unsupported shapes stay `n/a`; no ranking or shared latency threshold. |
| Compare the frozen versions, support and verdict matrix, not raw elapsed times | Catch behavioral changes without pretending scheduler-dependent timing is stable. A new PASS also requires review. | CI reproduces the observed matrix; it does not mean every adapter passed. Direct framework pins are fixed, but per-run transitive dependency snapshots are recorded rather than fully locked. |

The [scenario definitions](SCENARIOS.md) describe the actual monitored operations.
The standard-library runner rejects incomplete reports and distinguishes harness
failure (exit 2) from a changed baseline (exit 1).
