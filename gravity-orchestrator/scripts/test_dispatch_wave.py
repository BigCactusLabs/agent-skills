#!/usr/bin/env python3
"""Regression tests for scripts/dispatch_wave.py: deterministic mixed Claude+Codex waves,
concurrency cap enforcement, fail-closed pre-validation, cooldown checks, and partial failure reporting.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from test_dispatch_codex import FAKE_CODEX
from test_dispatch_claude import FAKE_CLAUDE

WAVE_SCRIPT = SCRIPT_DIR / "dispatch_wave.py"


class DispatchWaveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gravity-orch-wave-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / "repo"
        self.workspace.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for name, body in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
            exe = self.bin / name
            exe.write_text(body, encoding="utf-8")
            exe.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "TMPDIR": str(self.root),
            "GRAVITY_ORCH_NO_FALLBACK_CLAUDE": "1",
            "GRAVITY_ORCH_NO_FALLBACK_CODEX": "1",
        }
        self.brief = self.root / "brief.txt"
        self.brief.write_text("Review cleanly.\nDONE\n", encoding="utf-8")

    def write_rec(self, name, rec):
        path = self.root / name
        path.write_text(json.dumps(rec), encoding="utf-8")
        return path

    def claude_rec(self, task="LEG-CLAUDE", gen=1):
        return {
            "task": task,
            "generation": gen,
            "brief_revision": 1,
            "action": "start",
            "workspace": str(self.workspace),
            "brief": str(self.brief),
            "artifact_dir": str(self.root / "artifacts"),
            "model": "claude-opus-5-6",
            "effort": "medium",
            "permission_mode": "read-only",
        }

    def astra_rec(self, task="LEG-ASTRA", gen=1):
        return {
            "task": task,
            "generation": gen,
            "brief_revision": 1,
            "action": "start",
            "workspace": str(self.workspace),
            "brief": str(self.brief),
            "artifact_dir": str(self.root / "artifacts"),
            "model": "gpt-6.3-astra",
            "effort": "high",
            "permission_mode": "read-only",
        }

    def run_wave(self, *args, env=None):
        return subprocess.run(
            [sys.executable, str(WAVE_SCRIPT), *args],
            env=self.env if env is None else env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_mixed_claude_and_astra_wave_succeeds_in_one_report(self):
        r1 = self.write_rec("c1.run.json", self.claude_rec("OPUS-REV", 1))
        r2 = self.write_rec("a1.run.json", self.astra_rec("ASTRA-REV", 1))
        res = self.run_wave(str(r1), str(r2))
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        report = json.loads(res.stdout)
        self.assertTrue(report["wave_ok"])
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["completed"], 2)
        self.assertEqual(report["failed"], 0)
        self.assertEqual([leg["runner"] for leg in report["legs"]], ["claude", "codex"])
        self.assertTrue((self.root / "artifacts" / "OPUS-REV.g1.last.md").is_file())
        self.assertTrue((self.root / "artifacts" / "ASTRA-REV.g1.last.md").is_file())

    def test_prevalidation_fails_closed_before_any_launch(self):
        good = self.write_rec("good.run.json", self.astra_rec("GOOD", 1))
        bad = self.write_rec("bad.run.json", {**self.claude_rec("BAD", 1), "model": "opus"})
        res = self.run_wave(str(good), str(bad))
        self.assertEqual(res.returncode, 2)
        self.assertFalse((self.root / "artifacts").exists())

        # Duplicate artifact target refused
        dup1 = self.write_rec("d1.run.json", self.astra_rec("SAME", 1))
        dup2 = self.write_rec("d2.run.json", self.astra_rec("SAME", 1))
        res_dup = self.run_wave(str(dup1), str(dup2))
        self.assertEqual(res_dup.returncode, 2)
        self.assertIn("duplicate", res_dup.stderr)

        # Concurrency > 3 refused
        res_cap = self.run_wave("--max-concurrency", "4", str(good))
        self.assertEqual(res_cap.returncode, 2)

    def test_partial_failure_returns_exit_1_with_full_summary(self):
        r1 = self.write_rec("c1.run.json", self.claude_rec("OK-CLAUDE", 1))
        r2 = self.write_rec("a1.run.json", self.astra_rec("FAIL-ASTRA", 1))
        res = self.run_wave(str(r1), str(r2), env={**self.env, "STUB_MODE": "failed"})
        self.assertEqual(res.returncode, 1)
        report = json.loads(res.stdout)
        self.assertFalse(report["wave_ok"])
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["failed"], 1)
        self.assertTrue(report["legs"][0]["summary"]["complete"])
        self.assertFalse(report["legs"][1]["summary"]["complete"])

    def test_prevalidation_fails_closed_on_expired_claude_auth(self):
        r1 = self.write_rec("c1.run.json", self.claude_rec("AUTH-C", 1))
        r2 = self.write_rec("a1.run.json", self.astra_rec("AUTH-A", 1))
        res = self.run_wave(str(r1), str(r2), env={**self.env, "STUB_AUTH_EXPIRED": "expired"})
        self.assertEqual(res.returncode, 2)
        self.assertIn("expired", res.stderr)
        self.assertFalse((self.root / "artifacts").exists())

    def test_runtime_claude_auth_error_aborts_queued_claude_legs_without_blocking_codex(self):
        c1 = self.write_rec("c1.run.json", self.claude_rec("CLAUDE-1", 1))
        c2 = self.write_rec("c2.run.json", self.claude_rec("CLAUDE-2", 1))
        a1 = self.write_rec("a1.run.json", self.astra_rec("CODEX-1", 1))
        res = self.run_wave(
            "--max-concurrency", "1",
            str(c1), str(c2), str(a1),
            env={**self.env, "STUB_LOGIN_EXPIRED_ERROR": "1"},
        )
        self.assertEqual(res.returncode, 1)
        report = json.loads(res.stdout)
        self.assertFalse(report["wave_ok"])
        self.assertTrue(report["claude_auth_error"])
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["failed"], 2)
        self.assertTrue(report["legs"][0]["summary"]["auth_error"])
        self.assertTrue(report["legs"][1]["summary"]["auth_error"])
        self.assertIn("skipped", report["legs"][1]["summary"]["error"])
        self.assertFalse((self.root / "artifacts" / "CLAUDE-2.g1.dispatch.json").exists())
        self.assertTrue(report["legs"][2]["summary"]["complete"])

    def test_runtime_claude_rate_limit_aborts_matching_scope_without_blocking_codex(self):
        # 1) Global 5-hour rate limit aborts queued Claude legs but lets Codex finish
        c1 = self.write_rec("rl1.run.json", self.claude_rec("RL-CLAUDE-1", 1))
        c2 = self.write_rec("rl2.run.json", self.claude_rec("RL-CLAUDE-2", 1))
        a1 = self.write_rec("rla.run.json", self.astra_rec("RL-CODEX-1", 1))
        cd_file = self.root / "wave-rl-cooldown.json"
        res = self.run_wave(
            "--max-concurrency", "1",
            str(c1), str(c2), str(a1),
            env={
                **self.env,
                "GRAVITY_ORCH_COOLDOWN_FILE": str(cd_file),
                "STUB_RATE_LIMIT": "1",
            },
        )
        self.assertEqual(res.returncode, 1)
        report = json.loads(res.stdout)
        self.assertFalse(report["wave_ok"])
        self.assertTrue(report["claude_rate_limited"])
        self.assertEqual(report["claude_rate_limit_scopes"], ["all"])
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["failed"], 2)
        self.assertTrue(report["legs"][0]["summary"]["rate_limited"])
        self.assertTrue(report["legs"][1]["summary"]["rate_limited"])
        self.assertIn("skipped", report["legs"][1]["summary"]["error"])
        self.assertFalse((self.root / "artifacts" / "RL-CLAUDE-2.g1.dispatch.json").exists())
        self.assertTrue(report["legs"][2]["summary"]["complete"])

    def test_runtime_fable_scoped_rate_limit_skips_fable_only(self):
        f1 = self.write_rec("f1.run.json", {**self.claude_rec("FABLE-1", 1), "model": "claude-fable-5-2"})
        f2 = self.write_rec("f2.run.json", {**self.claude_rec("FABLE-2", 1), "model": "claude-fable-5-2"})
        a1 = self.write_rec("a1.run.json", self.astra_rec("CODEX-OK", 1))
        cd_file = self.root / "wave-fable-cooldown.json"
        res = self.run_wave(
            "--max-concurrency", "1",
            str(f1), str(f2), str(a1),
            env={
                **self.env,
                "GRAVITY_ORCH_COOLDOWN_FILE": str(cd_file),
                "STUB_RATE_LIMIT": "1",
                "STUB_RATE_LIMIT_TYPE": "seven_day_fable",
                "STUB_RATE_LIMIT_MSG": "You've reached your weekly Fable limit",
            },
        )
        self.assertEqual(res.returncode, 1)
        report = json.loads(res.stdout)
        self.assertEqual(report["claude_rate_limit_scopes"], ["fable"])
        self.assertFalse((self.root / "artifacts" / "FABLE-2.g1.dispatch.json").exists())
        self.assertIn("scope=fable", report["legs"][1]["summary"]["error"])
        self.assertTrue(report["legs"][2]["summary"]["complete"])


if __name__ == "__main__":
    unittest.main()
