# AgentCancelSpec

[![Reproducibility](https://github.com/SyedTashfin/agent-cancel-conformance/actions/workflows/conformance.yml/badge.svg)](https://github.com/SyedTashfin/agent-cancel-conformance/actions/workflows/conformance.yml)

**When an AI agent times out or is cancelled, does the work actually stop?**

Returning an error is not enough if background model calls or tools keep
running. AgentCancelSpec makes that distinction observable before an agent
framework upgrade. It runs small deterministic cancellation scenarios using
local stubs, with no paid inference or API keys.

[Recorded evidence (JSON)](results/baseline-2026-12-21.json) ·
[Scenario contracts](docs/SCENARIOS.md) ·
[Engineering decisions and trade-offs](docs/DESIGN.md) ·
[Run the suite](#run-it)

This is a v0.1 pilot, not a framework-wide quality ranking or a production
assurance claim.

## Recorded baseline (2026-12-21)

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
- **Stream close**: the two remaining runs completed after the stream began
  closing. The adapter marks time immediately before `aclose()` and checks
  the recorded events after its bounded observation window. This matches
  [giskard-oss#2876](https://github.com/Giskard-AI/giskard-oss/issues/2876),
  also with an open PR.

The suite does not claim these are new findings; the issue links are there so
they can be re-checked when the fixes land.

## Run it

The runner's validation tests use only the Python standard library. Run
`python3 -m unittest discover -s tests -v` from the repository root without
installing any agent SDK. This checks the harness, not framework behavior.

To reproduce the framework observations, use macOS or Linux, Bash and `uv`.

```bash
bash scripts/setup_envs.sh
.envs/langgraph/bin/python conformance/runner.py \
  --python giskard_agents=.envs/giskard/bin/python \
  --python pydantic_ai=.envs/pydantic_ai/bin/python \
  --python openai_agents=.envs/openai_agents/bin/python \
  --python langgraph=.envs/langgraph/bin/python \
  --expect-baseline results/baseline-2026-12-21.json \
  --out /tmp/agent-cancel-result.json
```

The runner prints a comparison table and writes observations and metrics as JSON.
Remove `--expect-baseline` for an exploratory run without comparing against the
2026-12-21 observation. Exit status distinguishes harness integrity from framework behaviour:

| Code | Meaning |
| --- | --- |
| 0 | All selected adapters completed with valid reports; with `--expect-baseline`, the versions and entire support/verdict matrix matched. |
| 1 | Observed matrix or versions differ from the frozen baseline; review improvements as well as regressions. |
| 2 | Adapter crashed, timed out, produced invalid/incomplete output, or CLI/baseline validation failed. |

**A passing CI run means the published baseline is reproduced, not that every
framework passes every scenario.** The two observed Giskard failures and five
unsupported cases remain distinct and visible. CI runs without model credentials,
using isolated environments, Python 3.12.12, pinned framework versions, and model
stubs. It uploads dependency snapshots, observations and the result matrix.
Transitive dependencies are recorded per run rather than claimed to be fully
locked. The workflow downloads public dependencies during setup.

## Layout

```
conformance/runner.py      stdlib runner: finds adapters, prints table, writes JSON
adapters/<name>/adapter.py standalone script using one framework environment
docs/SCENARIOS.md          definitions, pass conditions, limitations
docs/DESIGN.md             engineering decisions and trade-offs
scripts/setup_envs.sh      recreates the isolated uv environments
results/                   saved outputs and dated regression baseline
tests/                     standard-library runner regression tests
.github/workflows/         independent CI reproduction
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
