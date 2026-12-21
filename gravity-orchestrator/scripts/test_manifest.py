#!/usr/bin/env python3
"""Regression tests for scripts/manifest.py: atomic upserts, task preservation across updates,
monotonic counter guards, pending decisions, autonomous decisions ledger, and markdown rendering.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("manifest.py")


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gravity-orch-manifest-")
        self.addCleanup(self.temp.cleanup)
        self.scratch = Path(self.temp.name).resolve() / "gravity-orchestrator"

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_init_upsert_preserves_tasks_and_guards_counters(self):
        r0 = self.run_cli("init", str(self.scratch), "--session", "conv-123")
        self.assertEqual(r0.returncode, 0, r0.stderr)
        self.assertTrue((self.scratch / "manifest.json").is_file())
        self.assertTrue((self.scratch / "manifest.md").is_file())

        r1 = self.run_cli(
            "upsert", str(self.scratch), "--task", "TASK-A",
            "--json", json.dumps({
                "thread": "proj/auth",
                "attention": "working",
                "topology": "plan-then-wave",
                "surface": "claude-opus",
                "generation": 1,
                "repair_count": 2,
                "rejected_reviews_since_clean": 1,
                "workspace": "/tmp/wt-a",
            }),
        )
        self.assertEqual(r1.returncode, 0, r1.stderr)

        # Second task never wipes TASK-A
        r2 = self.run_cli(
            "upsert", str(self.scratch), "--task", "TASK-B",
            "--json", json.dumps({
                "thread": "proj/ui",
                "attention": "done",
                "generation": 1,
                "acceptance": "passed",
                "next_action": "done",
            }),
        )
        self.assertEqual(r2.returncode, 0, r2.stderr)

        doc = json.loads((self.scratch / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(doc["tasks"].keys()), ["TASK-A", "TASK-B"])

        # Decrementing repair_count or rejected_reviews_since_clean refused without explicit flag
        bad = self.run_cli(
            "upsert", str(self.scratch), "--task", "TASK-A",
            "--json", json.dumps({"repair_count": 0}),
        )
        self.assertEqual(bad.returncode, 2)
        self.assertIn("refusing to decrement repair_count", bad.stderr)

        # Explicit clean-review reset allowed with --allow-reset-counters
        ok_reset = self.run_cli(
            "upsert", str(self.scratch), "--task", "TASK-A", "--allow-reset-counters",
            "--json", json.dumps({"rejected_reviews_since_clean": 0, "attention": "done"}),
        )
        self.assertEqual(ok_reset.returncode, 0, ok_reset.stderr)
        doc2 = json.loads((self.scratch / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc2["tasks"]["TASK-A"]["repair_count"], 2)
        self.assertEqual(doc2["tasks"]["TASK-A"]["rejected_reviews_since_clean"], 0)

    def test_decisions_pending_and_resume_pointers_rendering(self):
        self.assertEqual(self.run_cli("init", str(self.scratch)).returncode, 0)
        (self.scratch / "threads").mkdir(parents=True)
        thread_file = self.scratch / "threads" / "proj--auth.md"
        thread_file.write_text("# Memory\n", encoding="utf-8")

        self.assertEqual(
            self.run_cli("decision", str(self.scratch), "--thread", "proj/auth", "--text", "Kept v2 schema").returncode,
            0,
        )
        # >3 options rejected
        too_many = self.run_cli(
            "pending", str(self.scratch),
            "--id", "PD-1", "--thread", "proj/auth", "--status", "open",
            "--summary", "Pick strategy",
            "--options-json", json.dumps(["A", "B", "C", "D"]),
        )
        self.assertEqual(too_many.returncode, 2)

        ok_pd = self.run_cli(
            "pending", str(self.scratch),
            "--id", "PD-1", "--thread", "proj/auth", "--status", "open",
            "--summary", "2nd rejected review",
            "--options-json", json.dumps(["Fix locally", "Re-scope", "Stop & leave feedback"]),
            "--recommendation", "Fix locally",
        )
        self.assertEqual(ok_pd.returncode, 0, ok_pd.stderr)

        md = (self.scratch / "manifest.md").read_text(encoding="utf-8")
        self.assertIn("1 threads · 1 need you · 0 done · 0 working", md)
        self.assertIn("PD-1", md)
        self.assertIn("Kept v2 schema", md)
        self.assertIn("## Resume Pointers (Plain Text)", md)
        self.assertIn(str(thread_file), md)

        show = self.run_cli("show", str(self.scratch))
        self.assertEqual(show.returncode, 0, show.stderr)
        sdata = json.loads(show.stdout)
        self.assertEqual(len(sdata["open_pending_decisions"]), 1)
        self.assertTrue(any(str(thread_file) in line for line in sdata["resume_pointers"]))

    def test_upsert_batch_atomic_and_sync_wave(self):
        self.assertEqual(self.run_cli("init", str(self.scratch)).returncode, 0)
        batch = [
            {"task": "W1", "thread": "proj/wave", "attention": "working", "generation": 1, "repair_count": 1},
            {"task": "W2", "thread": "proj/wave", "attention": "working", "generation": 1},
        ]
        r_ok = self.run_cli("upsert-batch", str(self.scratch), "--json", json.dumps(batch))
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
        out = json.loads(r_ok.stdout)
        self.assertEqual(out["updated_tasks"], ["W1", "W2"])
        self.assertEqual(out["count"], 2)

        # Atomic failure: second item decrements W1 repair_count -> neither W3 nor W1 updates
        bad_batch = [
            {"task": "W3", "thread": "proj/wave", "attention": "working"},
            {"task": "W1", "repair_count": 0},
        ]
        r_bad = self.run_cli("upsert-batch", str(self.scratch), "--json", json.dumps(bad_batch))
        self.assertEqual(r_bad.returncode, 2)
        doc = json.loads((self.scratch / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("W3", doc["tasks"])
        self.assertEqual(doc["tasks"]["W1"]["repair_count"], 1)

        # sync-wave ingests a dispatch_wave report in one call (enriches from sibling .run.json)
        rec_file = self.scratch / "W1.g1.run.json"
        rec_file.write_text(json.dumps({
            "task": "W1", "model": "claude-opus-5-6", "effort": "xhigh", "workspace": "/tmp/wt-w1",
        }), encoding="utf-8")
        wave_report = {
            "wave_ok": False,
            "total": 3,
            "completed": 1,
            "failed": 2,
            "legs": [
                {
                    "task": "W1",
                    "generation": 1,
                    "runner": "claude",
                    "record": str(rec_file),
                    "returncode": 0,
                    "summary": {"complete": True, "audit_ok": True, "status_line": "DONE"},
                },
                {
                    "task": "W2",
                    "generation": 1,
                    "runner": "claude",
                    "returncode": 0,
                    "summary": {"complete": True, "audit_ok": True, "status_line": "BLOCKED: allowLocalBinding"},
                },
                {
                    "task": "W3-REV",
                    "generation": 1,
                    "runner": "codex",
                    "returncode": 1,
                    "summary": {"complete": False, "auth_error": False, "error": "turn.failed"},
                },
            ],
        }
        wave_file = self.scratch / "wave.json"
        wave_file.write_text(json.dumps(wave_report), encoding="utf-8")
        r_sw = self.run_cli("sync-wave", str(self.scratch), "--file", str(wave_file), "--thread", "proj/wave")
        self.assertEqual(r_sw.returncode, 0, r_sw.stderr)
        doc2 = json.loads((self.scratch / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc2["tasks"]["W1"]["turn_state"], "done")
        self.assertEqual(doc2["tasks"]["W1"]["workspace"], "/tmp/wt-w1")
        self.assertEqual(doc2["tasks"]["W1"]["requested_model_effort"], "claude-opus-5-6 (xhigh)")
        self.assertEqual(doc2["tasks"]["W1"]["repair_count"], 1)
        self.assertEqual(doc2["tasks"]["W2"]["attention"], "needs-you")
        self.assertEqual(doc2["tasks"]["W3-REV"]["turn_state"], "failed")
        self.assertEqual(doc2["tasks"]["W3-REV"]["surface"], "codex-astra")


if __name__ == "__main__":
    unittest.main()
