# Agent Cancellation Conformance

Small, executable conformance scenarios for **task cancellation** in AI-agent
frameworks. Each adapter runs the same deterministic scenario with a local
model stub — no API keys, no network calls — and reports whether cancellation
stops the work or only abandons the caller.

This is a v0.1 pilot. The full scenario definitions and pass conditions are in
[`docs/SCENARIOS.md`](docs/SCENARIOS.md).

## Results (2026-12-21)

| Framework | Version | Sibling failure | Stream close | Caller cancel | Timeout |
|---|---|---|---|---|---|
| giskard-agents | 1.0.7 | FAIL | FAIL | PASS | PASS |
| langgraph | 1.3.5 | n/a | PASS | PASS | PASS |
| openai-agents | 0.28.0 | n/a | n/a | PASS | PASS |
| pydantic-ai | 2.83.0 | n/a | n/a | PASS | PASS |

`n/a` means the framework has no built-in API for that shape; it is not a pass.

### What the two Giskard failures show

- **Sibling failure**: `ChatWorkflow.run_batch` raised `WorkflowError` after one
  run failed, then the three sibling runs still completed in the background
  (3 of 3). This matches the already-open
  [giskard-oss#2983](https://github.com/Giskard-AI/giskard-oss/issues/2983),
  which has an open PR in review.
- **Stream close**: after `stream_batch(...).aclose()` returned following the
  first result, the two remaining runs still completed. This matches
  [giskard-oss#2876](https://github.com/Giskard-AI/giskard-oss/issues/2876),
  also with an open PR.

The suite does not claim these are new findings; the issue links are there so
they can be re-checked when the fixes land.

## Run it

Requirements: macOS or Linux, `uv`, and `python3` (the runner is stdlib-only).

```bash
bash scripts/setup_envs.sh
python3 conformance/runner.py \
  --python giskard_agents=.envs/giskard/bin/python \
  --python pydantic_ai=.envs/pydantic_ai/bin/python \
  --python openai_agents=.envs/openai_agents/bin/python \
  --python langgraph=.envs/langgraph/bin/python
```

The runner prints a comparison table, appends the per-scenario metrics, and
writes `results/latest.json`.

## Layout

```
conformance/runner.py      stdlib runner: finds adapters, prints table, writes JSON
adapters/<name>/adapter.py standalone script using one framework environment
docs/SCENARIOS.md          definitions, pass conditions, limitations
scripts/setup_envs.sh      recreates the isolated uv environments
results/                   saved run output
```

Each adapter is a separate process with its own interpreter so framework
dependencies cannot interfere with one another.

## Limitations

- Deterministic async model stubs only; this does not exercise provider HTTP
  clients, SDK retries or network timeouts.
- Single event loop, single process. Thread and subprocess leaks are not
  measured in v0.1.
- Telemetry and token-usage behaviour on cancellation (span status, recorded
  usage) is planned for v0.2, not covered here.
- The scenarios are intentionally small. A PASS means the tested cancellation
  path propagates and stops the instrumented work for the listed version; it is
  not a general quality ranking.

## License

MIT — see [LICENSE](LICENSE).
