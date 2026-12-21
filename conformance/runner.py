#!/usr/bin/env python3
"""Run the cancellation-conformance adapters and print one comparison table."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS_DIR = ROOT / "adapters"
SCENARIOS = ["sibling_failure", "stream_close", "caller_cancel", "timeout"]
SCENARIO_TITLES = {
    "sibling_failure": "Sibling failure",
    "stream_close": "Stream close",
    "caller_cancel": "Caller cancel",
    "timeout": "Timeout",
}
STATUS = {True: "PASS", False: "FAIL", None: "n/a"}


def load_adapter(path: Path, python: str, timeout: int) -> dict:
    proc = subprocess.run(
        [python, str(path)],
        cwd=str(path.parent),
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**os.environ, "PYTHONWARNINGS": "ignore"},
    )
    if proc.returncode != 0:
        return {
            "framework": path.parent.name,
            "version": "?",
            "error": (proc.stderr or proc.stdout).strip().splitlines()[-1][:300],
            "scenarios": {},
        }
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        return {
            "framework": path.parent.name,
            "version": "?",
            "error": f"invalid JSON: {exc}: {proc.stdout[-200:]}",
            "scenarios": {},
        }


def render(results: list[dict]) -> str:
    lines = []
    header = "| Framework | Version | " + " | ".join(
        SCENARIO_TITLES[s] for s in SCENARIOS
    ) + " |"
    sep = "|---|---|" + "---|" * len(SCENARIOS)
    lines += [header, sep]
    for res in results:
        cells = []
        for name in SCENARIOS:
            sc = res.get("scenarios", {}).get(name)
            if not sc or not sc.get("supported"):
                cells.append("n/a")
            else:
                cells.append(STATUS[bool(sc.get("passed"))])
        lines.append(
            f"| {res.get('framework', '?')} | {res.get('version', '?')} | "
            + " | ".join(cells)
            + " |"
        )
    lines.append("")
    for res in results:
        lines.append(f"## {res.get('framework', '?')} {res.get('version', '')}".rstrip())
        if res.get("error"):
            lines.append(f"ERROR: {res['error']}")
        for name in SCENARIOS:
            sc = res.get("scenarios", {}).get(name)
            if not sc or not sc.get("supported"):
                continue
            verdict = "PASS" if sc.get("passed") else "FAIL"
            lines.append(f"- **{SCENARIO_TITLES[name]}**: {verdict}")
            if sc.get("observed"):
                lines.append(f"  - {sc['observed']}")
            if sc.get("metrics"):
                lines.append(
                    "  - metrics: `"
                    + json.dumps(sc["metrics"], sort_keys=True)
                    + "`"
                )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--python",
        action="append",
        default=[],
        metavar="KEY=PATH",
        help="interpreter for an adapter directory (repeatable); default: this python",
    )
    ap.add_argument("--only", action="append", default=[], help="adapter directory name")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument(
        "--out", default=str(ROOT / "results" / "latest.json"), help="JSON output path"
    )
    args = ap.parse_args()

    pythons = {}
    for item in args.python:
        if "=" not in item:
            ap.error("--python expects KEY=PATH")
        key, value = item.split("=", 1)
        if "/" in value:
            value = os.path.abspath(value)
        pythons[key] = value

    adapters = sorted(ADAPTERS_DIR.glob("*/adapter.py"))
    if args.only:
        adapters = [a for a in adapters if a.parent.name in args.only]
    results = []
    for adapter in adapters:
        python = pythons.get(adapter.parent.name, sys.executable)
        print(f"running {adapter.parent.name}...", file=sys.stderr)
        try:
            results.append(load_adapter(adapter, python, args.timeout))
        except subprocess.TimeoutExpired:
            results.append(
                {
                    "framework": adapter.parent.name,
                    "version": "?",
                    "error": f"adapter timed out after {args.timeout}s",
                    "scenarios": {},
                }
            )

    report = render(results)
    print(report)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
