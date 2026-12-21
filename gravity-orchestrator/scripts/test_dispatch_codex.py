#!/usr/bin/env python3
"""Regression tests for dispatch_codex.py: read-only enforcement, model/effort pinning,
--ignore-rules, resume/fork, race safety, and JSONL + .last.md drain parsing; zero live calls.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("dispatch_codex.py")
THREAD_ID = "12345678-1234-1234-1234-123456789abc"

FAKE_CODEX = '''#!/usr/bin/env python3
import json, os, pathlib, sys

args = sys.argv[1:]
prompt = sys.stdin.read()
last_path = pathlib.Path(args[args.index("--output-last-message") + 1])
mode = os.environ.get("STUB_MODE", "ok")

print(json.dumps({"type": "thread.started", "thread_id": "12345678-1234-1234-1234-123456789abc"}))
print(json.dumps({
    "type": "probe",
    "argv": args,
    "prompt": prompt,
    "cwd": os.getcwd(),
    "pid": os.getpid(),
    "leaked_secrets": sorted(k for k in ("GITHUB_TOKEN", "FAKE_API_KEY", "SSH_AUTH_SOCK", "ANTIGRAVITY_CSRF_TOKEN") if k in os.environ),
}))

if mode == "stopped":
    # Simulate Codex 0.171+/0.172 SIGINT stop: zero-byte .last.md, no turn.completed, exit 1
    last_path.write_text("", encoding="utf-8")
    sys.exit(1)
elif mode == "failed":
    last_path.write_text("partial", encoding="utf-8")
    print(json.dumps({"type": "turn.failed", "error": {"message": "rate limit"}}))
    sys.exit(1)
else:
    last_path.write_text("No blocking findings.\\nDONE\\n", encoding="utf-8")
    print(json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'git status'", "exit_code": 0}}))
    if os.environ.get("STUB_COMMAND_EVENTS"):
        for item in json.loads(os.environ["STUB_COMMAND_EVENTS"]):
            print(json.dumps({"type": "item.completed", "item": {"type": "command_execution", **item}}))
    if os.environ.get("STUB_WEB_SEARCHES"):
        for idx in range(int(os.environ["STUB_WEB_SEARCHES"])):
            print(json.dumps({"type": "item.completed", "item": {"type": "web_search", "id": f"ws_{idx}"}}))
    if os.environ.get("STUB_WARNING_EVENT"):
        print(json.dumps({"type": "error", "severity": "warning", "message": os.environ["STUB_WARNING_EVENT"]}))
        print(json.dumps({"type": "item.completed", "item": {"type": "error", "severity": "warning", "message": "item warning"}}))
    if os.environ.get("STUB_SUBAGENT_CALL") == "1":
        print(json.dumps({"type": "item.completed", "item": {"type": "collab_tool_call", "id": "sub_1"}}))
    print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 420, "cached_input_tokens": 100, "output_tokens": 55}}))
    print("stub codex stderr", file=sys.stderr)
    sys.exit(int(os.environ.get("STUB_WORKER_EXIT", "0")))
'''


class DispatchAstraTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gravity-orch-codex-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / "repo with spaces"
        self.workspace.mkdir()
        binary = self.root / "bin"
        binary.mkdir()
        fake = binary / "codex"
        fake.write_text(FAKE_CODEX, encoding="utf-8")
        fake.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{binary}{os.pathsep}{os.environ['PATH']}",
            "GRAVITY_ORCH_NO_FALLBACK_CODEX": "1",
            "GITHUB_TOKEN": "ghp_test",
            "FAKE_API_KEY": "sk_test",
            "SSH_AUTH_SOCK": "/tmp/fake.sock",
            "ANTIGRAVITY_CSRF_TOKEN": "csrf_test",
        }
        self.brief = self.root / "brief.txt"
        self.brief.write_text("Review the snapshot strictly read-only.\nEnd DONE.\n", encoding="utf-8")
        self.record = {
            "task": "OPUS-DIFF-REVIEW",
            "generation": 1,
            "brief_revision": 1,
            "action": "start",
            "workspace": str(self.workspace),
            "brief": str(self.brief),
            "artifact_dir": str(self.root / "artifacts"),
            "model": "gpt-6.3-astra",
            "effort": "medium",
            "permission_mode": "read-only",
        }

    def run_cmd(self, argv, env=None, **kwargs):
        return subprocess.run(
            argv,
            env=self.env if env is None else env,
            capture_output=True,
            text=True,
            timeout=10,
            **kwargs,
        )

    def make_run_args(self, record=None, name="run.json"):
        path = self.root / name
        path.write_text(json.dumps(self.record if record is None else record), encoding="utf-8")
        return [sys.executable, str(SCRIPT), str(path)]

    def run_record(self, record=None, env=None, **kwargs):
        return self.run_cmd(self.make_run_args(record), env=env, **kwargs)

    def artifact(self, suffix, gen=1, task="OPUS-DIFF-REVIEW"):
        return self.root / "artifacts" / f"{task}.g{gen}.{suffix}"

    def probe(self, gen=1, task="OPUS-DIFF-REVIEW"):
        lines = self.artifact("events.jsonl", gen, task).read_text(encoding="utf-8").splitlines()
        return next(ev for ev in map(json.loads, lines) if ev["type"] == "probe")

    def test_start_pins_astra_medium_read_only_and_ignore_rules(self):
        res = self.run_record()
        self.assertEqual(res.returncode, 0, res.stderr)
        receipt = json.loads(res.stdout)
        dispatch = json.loads(self.artifact("dispatch.json").read_text(encoding="utf-8"))
        probe = self.probe()
        self.assertEqual(receipt["pid"], dispatch["pid"])
        self.assertEqual(probe["pid"], dispatch["pid"])
        self.assertEqual(probe["cwd"], str(self.workspace))
        self.assertEqual(probe["prompt"], self.brief.read_text(encoding="utf-8"))
        self.assertEqual(probe["leaked_secrets"], [])
        self.assertGreaterEqual(dispatch["scrubbed_env_count"], 4)
        self.assertIsNone(dispatch["runtime_model"])
        self.assertIsNone(dispatch["runtime_effort"])
        argv = probe["argv"]
        self.assertEqual(
            argv[:6],
            ["exec", "-s", "read-only", "--no-subagents", "--ignore-rules", "--ignore-user-config"],
        )
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6.3-astra")
        self.assertIn('approval_policy="never"', argv)
        self.assertIn('model_reasoning_effort="medium"', argv)
        self.assertNotIn('sandbox_mode="read-only"', argv)
        self.assertIn('web_search="disabled"', argv)
        self.assertIn("--json", argv)
        self.assertEqual(argv[-1], "-")
        self.assertIn("--ephemeral", argv)
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", argv)
        self.assertNotIn("--add-dir", argv)
        self.assertEqual(self.artifact("last.md").read_text(encoding="utf-8"), "No blocking findings.\nDONE\n")

    def test_non_astra_models_and_aliases_refused(self):
        for bad in ("astra", "gpt-6.2-sol", "gpt-6-luna", "gpt-6.1-terra", "claude-opus-5-6", ""):
            with self.subTest(model=bad):
                res = self.run_record({**self.record, "model": bad})
                self.assertEqual(res.returncode, 2)
                self.assertIn("Astra model ID", res.stderr)
                self.assertFalse((self.root / "artifacts").exists())

    def test_non_read_only_permission_modes_refused(self):
        for bad_mode in ("workspace-write", "danger-full-access", "bypass", "auto"):
            with self.subTest(mode=bad_mode):
                res = self.run_record({**self.record, "permission_mode": bad_mode})
                self.assertEqual(res.returncode, 2)
                self.assertIn("read-only", res.stderr)
                self.assertFalse((self.root / "artifacts").exists())

    def test_effort_rungs_and_user_gated_max(self):
        for bad in ("none", "minimal", "low", "ultra", "persistent"):
            with self.subTest(effort=bad):
                self.assertEqual(self.run_record({**self.record, "effort": bad}).returncode, 2)

        # high allowed as step-up rung; xhigh allowed as rare explicit escalation
        self.assertEqual(self.run_record({**self.record, "generation": 1, "effort": "high"}).returncode, 0)
        self.assertIn('model_reasoning_effort="high"', self.probe(1)["argv"])
        self.assertEqual(self.run_record({**self.record, "task": "ESCALATE-XHIGH", "generation": 1, "effort": "xhigh"}).returncode, 0)
        self.assertIn('model_reasoning_effort="xhigh"', self.probe(1, task="ESCALATE-XHIGH")["argv"])

        # max refused without explicit approval
        res = self.run_record({**self.record, "generation": 2, "effort": "max"})
        self.assertEqual(res.returncode, 2)
        self.assertIn("user-gated", res.stderr)

        # max allowed with user_approved_max: true
        res2 = self.run_record({**self.record, "generation": 2, "effort": "max", "user_approved_max": True})
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertIn('model_reasoning_effort="max"', self.probe(2)["argv"])

    def test_resume_and_fork_preserve_ignore_rules_and_prior_runs(self):
        self.assertEqual(self.run_record().returncode, 0)
        gen1 = self.artifact("last.md", 1).read_bytes()
        for gen, action in ((2, "resume"), (3, "fork")):
            rec = {
                **self.record,
                "generation": gen,
                "action": action,
                "thread_id": THREAD_ID,
                "effort": "xhigh",
            }
            if gen >= 3:
                rec["allow_extra_review_round"] = True
            res = self.run_record(rec)
            self.assertEqual(res.returncode, 0, res.stderr)
            argv = self.probe(gen)["argv"]
            self.assertEqual(argv[:3], ["exec", action, "--ignore-rules"])
            self.assertNotIn("--no-subagents", argv)
            self.assertNotIn("-s", argv)
            self.assertNotIn("--ephemeral", argv)
            self.assertIn('approval_policy="never"', argv)
            self.assertIn('sandbox_mode="read-only"', argv)
            self.assertEqual(argv[-2:], [THREAD_ID, "-"])
        self.assertEqual(self.artifact("last.md", 1).read_bytes(), gen1)

    def test_optional_flags_schema_web_search_skip_git_and_ignore_user_config(self):
        schema = self.root / "schema.json"
        schema.write_text('{"type":"object"}', encoding="utf-8")
        res = self.run_record({
            **self.record,
            "web_search": "cached",
            "output_schema": str(schema),
            "skip_git_repo_check": True,
            "ignore_user_config": True,
            "ephemeral": False,
        })
        self.assertEqual(res.returncode, 0, res.stderr)
        argv = self.probe()["argv"]
        self.assertIn("--ignore-user-config", argv)
        self.assertNotIn("--ephemeral", argv)
        self.assertIn("--skip-git-repo-check", argv)
        self.assertIn('web_search="cached"', argv)
        self.assertEqual(argv[argv.index("--output-schema") + 1], str(schema))

    def test_race_and_duplicate_generation_protection(self):
        args = self.make_run_args()
        first = subprocess.Popen(args, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        second = subprocess.Popen(args, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            first.communicate(timeout=5)
            second.communicate(timeout=5)
            self.assertEqual(sorted([first.returncode, second.returncode]), [0, 2])
            lines = self.artifact("events.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(sum(json.loads(line)["type"] == "probe" for line in lines), 1)
        finally:
            for proc in (first, second):
                if proc.poll() is None:
                    proc.kill()
                proc.communicate(timeout=5)

    def test_prompt_literal_and_stdin_eof(self):
        marker = self.root / "must-not-exist"
        self.brief.write_text(f'$(touch "{marker}")\n`touch "{marker}"`\n', encoding="utf-8")
        proc = subprocess.Popen(
            self.make_run_args(),
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            self.assertEqual(proc.wait(timeout=5), 0)
            self.assertEqual(self.probe()["prompt"], self.brief.read_text(encoding="utf-8"))
            self.assertFalse(marker.exists())
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)

    def test_parse_complete_stopped_failed_and_batch(self):
        # 1) Complete
        self.assertEqual(self.run_record({**self.record, "generation": 1}).returncode, 0)
        p1 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(p1.returncode, 0, p1.stderr)
        d1 = json.loads(p1.stdout)
        self.assertTrue(d1["complete"])
        self.assertEqual(d1["thread_id"], THREAD_ID)
        self.assertEqual(d1["status_line"], "DONE")
        self.assertEqual(d1["usage"]["output_tokens"], 55)

        # 2) Stopped (zero-byte .last.md, no turn.completed) -> complete: False, exit 1
        r2 = self.run_record({**self.record, "generation": 2}, env={**self.env, "STUB_MODE": "stopped"})
        self.assertEqual(r2.returncode, 1)
        p2 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 2))])
        self.assertEqual(p2.returncode, 1)
        d2 = json.loads(p2.stdout)
        self.assertFalse(d2["complete"])
        self.assertEqual(d2["last_message_chars"], 0)
        self.assertIn("turn.completed", d2["error"])

        # 3) Failed turn -> complete: False, exit 1
        r3 = self.run_record({**self.record, "generation": 3, "allow_extra_review_round": True}, env={**self.env, "STUB_MODE": "failed"})
        self.assertEqual(r3.returncode, 1)
        p3 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 3))])
        self.assertEqual(p3.returncode, 1)
        d3 = json.loads(p3.stdout)
        self.assertFalse(d3["complete"])
        self.assertTrue(d3["turn_failed"])
        self.assertIn("rate limit", d3["errors"])

        # 4) Batch drain
        batch = self.run_cmd([
            sys.executable, str(SCRIPT), "--parse",
            str(self.artifact("events.jsonl", 1)),
            str(self.artifact("events.jsonl", 2)),
        ])
        self.assertEqual(batch.returncode, 1)
        arr = json.loads(batch.stdout)
        self.assertEqual([item["complete"] for item in arr], [True, False])

    def test_ignore_user_config_opt_out_images_brief_typo_and_frontier_sweep(self):
        img = self.root / "shot.png"
        img.write_bytes(b"\x89PNG\r\n\x1a\n")
        # 1) Explicit ignore_user_config: false + images + plan-critique
        res1 = self.run_record({
            **self.record,
            "generation": 1,
            "purpose": "plan-critique",
            "ignore_user_config": False,
            "images": [str(img)],
        })
        self.assertEqual(res1.returncode, 0, res1.stderr)
        argv1 = self.probe(1)["argv"]
        self.assertNotIn("--ignore-user-config", argv1)
        self.assertEqual(argv1[argv1.index("-i") + 1], str(img))

        # 2) Frontier-sweep requires web_search: live and allows pinned gpt-6.2-sol
        bad_sweep = self.run_record({
            **self.record,
            "generation": 2,
            "purpose": "frontier-sweep",
            "model": "gpt-6.2-sol",
            "web_search": "disabled",
        })
        self.assertEqual(bad_sweep.returncode, 2)
        self.assertIn("web_search: 'live'", bad_sweep.stderr)

        ok_sweep = self.run_record(
            {
                **self.record,
                "generation": 2,
                "purpose": "frontier-sweep",
                "model": "gpt-6.2-sol",
                "web_search": "live",
            },
            env={**self.env, "STUB_WEB_SEARCHES": "3"},
        )
        self.assertEqual(ok_sweep.returncode, 0, ok_sweep.stderr)
        p2 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 2))])
        self.assertEqual(p2.returncode, 0, p2.stderr)
        self.assertEqual(json.loads(p2.stdout)["web_search_count"], 3)

        # 3) Brief pointing to .run.json refused
        run_path = self.root / "review.g3.run.json"
        rec3 = {**self.record, "generation": 3, "brief": str(run_path)}
        run_path.write_text(json.dumps(rec3), encoding="utf-8")
        res3 = self.run_cmd([sys.executable, str(SCRIPT), str(run_path)])
        self.assertEqual(res3.returncode, 2)
        self.assertIn("run.json", res3.stderr)

    def test_review_round_cap_requires_override(self):
        # g3 review refused without allow_extra_review_round
        res = self.run_record({**self.record, "generation": 3})
        self.assertEqual(res.returncode, 2)
        self.assertIn("review round cap", res.stderr)
        self.assertFalse((self.root / "artifacts").exists())

        # g3 review succeeds with allow_extra_review_round: true
        ok = self.run_record({**self.record, "generation": 3, "allow_extra_review_round": True})
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # allow_extra_review_round rejected on g2 or non-review purposes
        bad_g2 = self.run_record({**self.record, "generation": 2, "allow_extra_review_round": True})
        self.assertEqual(bad_g2.returncode, 2)
        self.assertIn("generation >= 3", bad_g2.stderr)

        sweep_g3 = {
            **self.record,
            "task": "SWEEP-CAP",
            "generation": 3,
            "purpose": "frontier-sweep",
            "model": "gpt-6.2-sol",
            "web_search": "live",
        }
        self.assertEqual(self.run_record(sweep_g3).returncode, 0)
        bad_sweep = self.run_record({**sweep_g3, "generation": 4, "allow_extra_review_round": True})
        self.assertEqual(bad_sweep.returncode, 2)
        self.assertIn("purpose is 'review'", bad_sweep.stderr)

    def test_parse_separates_search_misses_from_command_failures(self):
        cmds = [
            # Benign exit-1 search/diff misses (6)
            {"command": '/bin/zsh -lc "rg -n foo src/"', "exit_code": 1, "aggregated_output": ""},
            {"command": '/bin/zsh -lc "grep -rn bar docs/"', "exit_code": 1, "aggregated_output": ""},
            {"command": '/bin/zsh -lc "git grep baz"', "exit_code": 1, "aggregated_output": ""},
            {"command": '/bin/zsh -lc "diff a.txt b.txt"', "exit_code": 1, "aggregated_output": "1c1\n< a\n---\n> b\n"},
            {"command": '/bin/zsh -lc "nl -ba a.py | sed -n 1,5p; rg -n missing a.py"', "exit_code": 1, "aggregated_output": "1\tx\n"},
            {"command": '/bin/zsh -lc "rg -n foo src/ | head -20 && rg -n missing src/ && true"', "exit_code": 1, "aggregated_output": "match\n"},
            # Real command failures (4)
            {"command": "/bin/zsh -lc 'gh issue view 345 -R org/repo'", "exit_code": 1, "aggregated_output": "error connecting"},
            {"command": '/bin/zsh -lc ".venv/bin/python -m pytest -q"', "exit_code": 1, "aggregated_output": "1 failed"},
            {"command": '/bin/zsh -lc "rg -n foo /nonexistent"', "exit_code": 2, "aggregated_output": "No such file"},
            {"command": '/bin/zsh -lc "rg -n foo /root/secret"', "exit_code": 1, "aggregated_output": "Permission denied"},
        ]
        res = self.run_record(env={**self.env, "STUB_COMMAND_EVENTS": json.dumps(cmds)})
        self.assertEqual(res.returncode, 0, res.stderr)
        parsed = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(parsed.returncode, 0, parsed.stderr)
        data = json.loads(parsed.stdout)
        self.assertEqual(data["search_misses"], 6)
        self.assertEqual(data["command_failures"], 4)

    def test_parse_separates_warnings_and_audits_subagent_calls(self):
        # 1) Warning events do not populate errors or fail audit
        r1 = self.run_record(
            {**self.record, "generation": 1},
            env={**self.env, "STUB_WARNING_EVENT": "legacy config notice"},
        )
        self.assertEqual(r1.returncode, 0, r1.stderr)
        p1 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(p1.returncode, 0, p1.stderr)
        d1 = json.loads(p1.stdout)
        self.assertTrue(d1["complete"])
        self.assertTrue(d1["audit_ok"])
        self.assertEqual(d1["errors"], [])
        self.assertEqual(d1["warnings"], ["legacy config notice", "item warning"])
        self.assertEqual(d1["subagent_calls"], 0)

        # 2) Subagent/collab tool call on read-only leg fails audit_ok and exits 1
        r2 = self.run_record(
            {**self.record, "generation": 2},
            env={**self.env, "STUB_SUBAGENT_CALL": "1"},
        )
        self.assertEqual(r2.returncode, 0, r2.stderr)
        p2 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 2))])
        self.assertEqual(p2.returncode, 1)
        d2 = json.loads(p2.stdout)
        self.assertTrue(d2["complete"])
        self.assertFalse(d2["audit_ok"])
        self.assertEqual(d2["subagent_calls"], 1)
        self.assertTrue(any("subagent" in issue for issue in d2["audit_issues"]))


if __name__ == "__main__":
    unittest.main()
