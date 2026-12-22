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


def adapter_error(path: Path, message: str) -> dict:
    return {"framework": path.parent.name.replace("_", "-"), "version": "?",
            "error": message, "scenarios": {}}


def validate_result(result: object, expected_framework: str | None = None) -> dict:
    """Reject malformed or incomplete observations; n/a must be explicit."""
    if not isinstance(result, dict):
        raise ValueError("adapter result must be a JSON object")
    framework = result.get("framework")
    if not isinstance(framework, str) or not framework:
        raise ValueError("missing framework name")
    if expected_framework is not None and framework != expected_framework:
        raise ValueError(f"unexpected framework {framework!r}; expected {expected_framework!r}")
    if not isinstance(result.get("version"), str) or result["version"] in ("", "?"):
        raise ValueError("missing framework version")
    if result.get("error"):
        raise ValueError("adapter reported an error")
    scenarios = result.get("scenarios")
    if not isinstance(scenarios, dict) or set(scenarios) != set(SCENARIOS):
        raise ValueError("missing or unexpected scenario results")
    for name in SCENARIOS:
        case = scenarios[name]
        if not isinstance(case, dict) or type(case.get("supported")) is not bool:
            raise ValueError(f"{name}: supported must be a boolean")
        if case["supported"]:
            if type(case.get("passed")) is not bool:
                raise ValueError(f"{name}: passed must be a boolean for supported scenarios")
            if not isinstance(case.get("observed"), str) or not case["observed"].strip():
                raise ValueError(f"{name}: missing observation")
            if not isinstance(case.get("metrics"), dict):
                raise ValueError(f"{name}: missing metrics")
        elif "passed" in case:
            raise ValueError(f"{name}: unsupported scenario must not assign a verdict")
    return result


def load_adapter(path: Path, python: str, timeout: int) -> dict:
    try:
        proc = subprocess.run(
            [python, str(path)],
            cwd=str(path.parent),
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "PYTHONWARNINGS": "ignore"},
        )
    except subprocess.TimeoutExpired:
        return adapter_error(path, f"adapter timed out after {timeout}s")
    except (OSError, UnicodeError) as exc:
        return adapter_error(path, f"adapter could not run: {exc}")
    if proc.returncode != 0:
        details = (proc.stderr or proc.stdout).strip().splitlines()
        return adapter_error(path, f"adapter exited {proc.returncode}: " +
                             (details[-1][:300] if details else "no output"))
    try:
        lines = proc.stdout.strip().splitlines()
        if not lines:
            raise ValueError("empty adapter output")
        return validate_result(json.loads(lines[-1]), path.parent.name.replace("_", "-"))
    except (ValueError, TypeError) as exc:
        return adapter_error(path, f"invalid adapter result: {exc}")


def result_signature(results: list[dict]) -> dict:
    """Compare versions, support and verdicts, not timing-dependent observations."""
    signature = {}
    if not isinstance(results, list) or not results:
        raise ValueError("expected a non-empty result list")
    for raw in results:
        result = validate_result(raw)
        framework = result["framework"]
        if framework in signature:
            raise ValueError(f"duplicate framework: {framework}")
        signature[framework] = {
            "version": result["version"],
            "scenarios": {
                name: (case["passed"] if case["supported"] else None)
                for name, case in result["scenarios"].items()
            },
        }
    return signature


def compare_baseline(results: list[dict], baseline: list[dict]) -> list[str]:
    actual = result_signature(results)
    expected = result_signature(baseline)
    differences = []
    for framework in sorted(set(actual) | set(expected)):
        if framework not in actual:
            differences.append(f"missing framework: {framework}")
            continue
        if framework not in expected:
            differences.append(f"unexpected framework: {framework}")
            continue
        a, e = actual[framework], expected[framework]
        if a["version"] != e["version"]:
            differences.append(f"{framework}: version {e['version']} -> {a['version']}")
        for scenario in SCENARIOS:
            old, new = e["scenarios"][scenario], a["scenarios"][scenario]
            if old is not new:
                differences.append(f"{framework}/{scenario}: {STATUS[old]} -> {STATUS[new]}")
    return differences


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
            if res.get("error") or not sc:
                cells.append("ERROR")
            elif not sc["supported"]:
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
    ap.add_argument("--expect-baseline", type=Path,
                    help="compare complete version/support/verdict matrix to immutable JSON baseline")
    ap.add_argument(
        "--out", default=str(ROOT / "results" / "latest.json"), help="JSON output path"
    )
    args = ap.parse_args()

    if args.expect_baseline and args.expect_baseline.resolve() == Path(args.out).resolve():
        ap.error("baseline and output must use different paths")
    if args.timeout <= 0:
        ap.error("--timeout must be positive")
    adapters = sorted(ADAPTERS_DIR.glob("*/adapter.py"))
    known = {a.parent.name for a in adapters}
    if not known:
        ap.error("no adapters discovered")
    if args.only and set(args.only) - known:
        ap.error("unknown --only adapter: " + ", ".join(sorted(set(args.only) - known)))
    pythons = {}
    for item in args.python:
        if "=" not in item:
            ap.error("--python expects KEY=PATH")
        key, value = item.split("=", 1)
        if key not in known or key in pythons or not value:
            ap.error(f"unknown, duplicate or empty interpreter mapping: {key}")
        if "/" in value:
            value = os.path.abspath(value)
        pythons[key] = value

    if args.only:
        adapters = [a for a in adapters if a.parent.name in args.only]
    results = []
    for adapter in adapters:
        python = pythons.get(adapter.parent.name, sys.executable)
        print(f"running {adapter.parent.name}...", file=sys.stderr)
        results.append(load_adapter(adapter, python, args.timeout))

    report = render(results)
    print(report)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n")
    if any(result.get("error") for result in results):
        print("Harness infrastructure or result validation error; see output.", file=sys.stderr)
        return 2
    if args.expect_baseline:
        try:
            baseline_path = args.expect_baseline.resolve()
            if baseline_path == out.resolve():
                raise ValueError("baseline and output must use different paths")
            baseline = json.loads(baseline_path.read_text())
            differences = compare_baseline(results, baseline)
        except (OSError, ValueError, TypeError) as exc:
            print(f"Invalid baseline: {exc}", file=sys.stderr)
            return 2
        if differences:
            print("Baseline changed (review both improvements and regressions):", file=sys.stderr)
            for difference in differences:
                print(f"- {difference}", file=sys.stderr)
            return 1
        print("Baseline matched; known framework FAIL results remain visible.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
