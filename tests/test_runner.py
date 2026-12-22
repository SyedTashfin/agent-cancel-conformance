import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from conformance import runner

BASE = json.loads((runner.ROOT / "results/baseline-2026-12-21.json").read_text())


class HarnessTests(unittest.TestCase):
    def run_script(self, source, timeout=3, python=sys.executable):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "giskard_agents"
            directory.mkdir()
            path = directory / "adapter.py"
            path.write_text(source)
            return runner.load_adapter(path, python, timeout)

    def test_known_framework_failure_is_valid_evidence(self):
        actual = self.run_script(f"print({json.dumps(BASE[0])!r})")
        self.assertNotIn("error", actual)
        self.assertFalse(actual["scenarios"]["sibling_failure"]["passed"])
        self.assertIn("FAIL", runner.render([actual]))

    def test_crash_without_output(self):
        result = self.run_script("raise SystemExit(4)")
        self.assertIn("adapter exited 4", result["error"])
        self.assertIn("| ERROR | ERROR | ERROR | ERROR |", runner.render([result]))

    def test_empty_output(self):
        self.assertIn("empty adapter output", self.run_script("pass")["error"])

    def test_invalid_json(self):
        self.assertIn("invalid adapter result", self.run_script("print('not JSON')")["error"])

    def test_non_object(self):
        self.assertIn("invalid adapter result", self.run_script("print('[]')")["error"])

    def test_missing_scenario(self):
        item = copy.deepcopy(BASE[0])
        del item["scenarios"]["timeout"]
        self.assertIn("scenario", self.run_script(f"print({json.dumps(item)!r})")["error"])

    def test_invalid_boolean_not_coerced(self):
        item = copy.deepcopy(BASE[0])
        item["scenarios"]["timeout"]["passed"] = "false"
        self.assertIn("passed must be a boolean", self.run_script(f"print({json.dumps(item)!r})")["error"])

    def test_missing_observation(self):
        item = copy.deepcopy(BASE[0])
        del item["scenarios"]["timeout"]["observed"]
        self.assertIn("missing observation", self.run_script(f"print({json.dumps(item)!r})")["error"])

    def test_infrastructure_timeout(self):
        self.assertIn("timed out", self.run_script("import time; time.sleep(2)", timeout=0.1)["error"])

    def test_unavailable_interpreter(self):
        self.assertIn("could not run", self.run_script("pass", python="/no/such/interpreter")["error"])

    def test_baseline_accepts_two_recorded_failures(self):
        self.assertEqual([], runner.compare_baseline(BASE, BASE))

    def test_improvement_requires_review(self):
        item = copy.deepcopy(BASE)
        item[0]["scenarios"]["sibling_failure"]["passed"] = True
        self.assertIn("giskard-agents/sibling_failure: FAIL -> PASS",
                      runner.compare_baseline(item, BASE))

    def test_regression_requires_review(self):
        item = copy.deepcopy(BASE)
        item[1]["scenarios"]["timeout"]["passed"] = False
        self.assertIn("langgraph/timeout: PASS -> FAIL", runner.compare_baseline(item, BASE))

    def test_version_change_requires_review(self):
        item = copy.deepcopy(BASE)
        item[0]["version"] = "9.0"
        self.assertTrue(any("version" in d for d in runner.compare_baseline(item, BASE)))

    def test_missing_framework_requires_review(self):
        self.assertIn("missing framework: giskard-agents", runner.compare_baseline(BASE[1:], BASE))

    def test_duplicate_framework_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate framework"):
            runner.result_signature([BASE[0], BASE[0]])

    def test_unsupported_is_not_pass(self):
        item = copy.deepcopy(BASE[1])
        self.assertIsNone(runner.result_signature([item])["langgraph"]["scenarios"]["sibling_failure"])
        item["scenarios"]["sibling_failure"]["passed"] = True
        with self.assertRaisesRegex(ValueError, "unsupported scenario"):
            runner.validate_result(item)

    def test_cli_failure_has_nonzero_status_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "result.json"
            p = subprocess.run([sys.executable, str(runner.ROOT / "conformance/runner.py"),
                                "--only", "langgraph", "--python", "langgraph=/no/such/python",
                                "--out", str(out)], capture_output=True, text=True)
            self.assertEqual(2, p.returncode)
            self.assertIn("error", json.loads(out.read_text())[0])
            self.assertIn("ERROR", p.stdout)

    def test_unknown_adapter_rejected(self):
        p = subprocess.run([sys.executable, str(runner.ROOT / "conformance/runner.py"),
                            "--only", "typo"], capture_output=True, text=True)
        self.assertEqual(2, p.returncode)
        self.assertIn("unknown --only", p.stderr)

    def test_refuses_overwriting_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "baseline.json"
            original = json.dumps(BASE)
            out.write_text(original)
            p = subprocess.run([sys.executable, str(runner.ROOT / "conformance/runner.py"),
                                "--expect-baseline", str(out), "--out", str(out)],
                               capture_output=True, text=True)
            self.assertEqual(2, p.returncode)
            self.assertEqual(original, out.read_text())


if __name__ == "__main__":
    unittest.main()
