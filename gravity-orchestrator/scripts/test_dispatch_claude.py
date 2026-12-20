#!/usr/bin/env python3
"""Regression tests for dispatch_claude.py: launch pinning, sandboxing, worktree checks,
stream-json parsing, race protection, and artifact retention; zero live model calls.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("dispatch_claude.py")
SESSION_ID = "12345678-1234-1234-1234-123456789abc"
CACHES = {
    "UV_CACHE_DIR": "uv",
    "npm_config_cache": "npm",
    "PIP_CACHE_DIR": "pip",
    "XDG_CACHE_HOME": "xdg",
}

FAKE_CLAUDE = '''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
if len(args) >= 2 and args[0] == "auth" and args[1] == "status":
    mode = os.environ.get("STUB_AUTH_EXPIRED", "")
    if mode == "logged_out":
        print(json.dumps({"loggedIn": False}))
    elif mode == "expired":
        print(json.dumps({"loggedIn": True, "loginExpiresAt": "2020-01-01T00:00:00.000Z"}))
    else:
        print(json.dumps({"loggedIn": True, "loginExpiresAt": "2099-01-01T00:00:00.000Z"}))
    sys.exit(0)

prompt = sys.stdin.read()

model = args[args.index("--model") + 1] if "--model" in args else "unknown"
perm = args[args.index("--permission-mode") + 1] if "--permission-mode" in args else "unknown"
tools = args[args.index("--tools") + 1].split(",") if "--tools" in args else []
settings_content = None
if "--settings" in args:
    with open(args[args.index("--settings") + 1], "r", encoding="utf-8") as fh:
        settings_content = json.load(fh)

print(json.dumps({
    "type": "system",
    "subtype": "init",
    "session_id": "12345678-1234-1234-1234-123456789abc",
    "model": model,
    "permissionMode": perm,
    "sandbox_enabled": bool(settings_content and settings_content.get("sandbox", {}).get("enabled")),
    "claude_code_version": "2.1.332-stub",
    "tools": tools,
    "mcp_servers": [],
}))
print(json.dumps({
    "type": "probe",
    "argv": args,
    "prompt": prompt,
    "cwd": os.getcwd(),
    "pid": os.getpid(),
    "tmpdir": os.environ.get("TMPDIR"),
    "gravity_scratch_dir": os.environ.get("GRAVITY_SCRATCH_DIR"),
    "code_mode_env": os.environ.get("CLAUDE_CODE_EXPERIMENTAL_CODE_MODE"),
    "subagent_model_env": os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL"),
    "bg_wait_ceiling_env": os.environ.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"),
    "leaked_secrets": sorted(k for k in ("GITHUB_TOKEN", "FAKE_API_KEY", "AWS_SECRET_ACCESS_KEY", "SSH_AUTH_SOCK", "ANTIGRAVITY_CSRF_TOKEN", "ANTIGRAVITY_SOURCE_METADATA") if k in os.environ),
    "settings": settings_content,
    "caches": {k: os.environ.get(k) for k in ("UV_CACHE_DIR", "npm_config_cache", "PIP_CACHE_DIR", "XDG_CACHE_HOME")},
}))
if os.environ.get("STUB_LOCAL_BASH") == "1":
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "b1", "task_type": "local_bash", "is_backgrounded": False}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "b1", "status": "completed"}))
if os.environ.get("STUB_AGENT_OVERRIDE"):
    print(json.dumps({
        "type": "assistant",
        "message": {
            "content": [{
                "type": "tool_use",
                "id": "tu_1",
                "name": "Agent",
                "input": {"description": "leaf", "model": os.environ["STUB_AGENT_OVERRIDE"]},
            }]
        },
    }))
if os.environ.get("STUB_RATE_LIMIT") == "1":
    resets = int(os.environ.get("STUB_RATE_LIMIT_RESETS_AT", "4102444800"))
    rl_type = os.environ.get("STUB_RATE_LIMIT_TYPE", "five_hour")
    rl_msg = os.environ.get("STUB_RATE_LIMIT_MSG", "You've hit your 5-hour limit · resets 2:40pm (America/New_York)")
    fh_status = "rejected" if rl_type == "five_hour" else "allowed"
    sd_status = "rejected" if rl_type == "seven_day" else "allowed"
    print(json.dumps({
        "type": "rate_limit_event",
        "rate_limit_info": {
            "status": "rejected",
            "resetsAt": resets,
            "rateLimitType": rl_type,
            "unifiedWindows": {
                "five_hour": {"utilization": 1 if fh_status == "rejected" else 0.2, "resetsAt": resets, "status": fh_status},
                "seven_day": {"utilization": 1 if sd_status == "rejected" else 0.4, "resetsAt": resets, "status": sd_status},
            },
        },
    }))
    print(json.dumps({
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "api_error_status": 429,
        "api_error_type": "rate_limit_error",
        "api_error": "usage_limit_reached",
        "session_id": "12345678-1234-1234-1234-123456789abc",
        "result": rl_msg,
        "num_turns": 1,
        "duration_ms": 350,
        "total_cost_usd": 0,
        "permission_denials": [],
        "modelUsage": {},
    }))
    sys.exit(1)
if os.environ.get("STUB_RATE_LIMIT_WARNING") == "1":
    print(json.dumps({
        "type": "rate_limit_event",
        "rate_limit_info": {
            "status": "allowed_warning",
            "resetsAt": 4102444800,
            "rateLimitType": "seven_day",
            "utilization": 0.93,
            "unifiedWindows": {
                "five_hour": {"utilization": 0.89, "resetsAt": 4102444800, "status": "allowed"},
                "seven_day": {"utilization": 0.93, "resetsAt": 4102444800, "status": "allowed_warning"},
            },
            "usageScopes": {
                "others": {
                    "fable_scope": {"utilization": 1, "resets_at": 4102444800, "at_limit": True}
                }
            },
        },
    }))
if os.environ.get("STUB_NETWORK_ERROR") == "1":
    print(json.dumps({
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "session_id": "12345678-1234-1234-1234-123456789abc",
        "result": "API Error: Connection dropped (ECONNRESET).",
        "num_turns": 1,
        "duration_ms": 500,
        "total_cost_usd": 0,
        "permission_denials": [],
        "modelUsage": {},
    }))
    sys.exit(1)
if os.environ.get("STUB_LOGIN_EXPIRED_ERROR") == "1":
    print(json.dumps({
        "type": "assistant",
        "message": {
            "model": "<synthetic>",
            "role": "assistant",
            "content": [{"type": "text", "text": "Failed to authenticate: OAuth session expired and could not be refreshed"}],
        },
        "error": "authentication_failed",
        "is_api_error_message": True,
        "api_error_params": {"login_expired": True},
    }))
    print(json.dumps({
        "type": "result",
        "subtype": "success",
        "is_error": True,
        "api_error_status": None,
        "session_id": "12345678-1234-1234-1234-123456789abc",
        "result": "Failed to authenticate: OAuth session expired and could not be refreshed",
        "num_turns": 1,
        "duration_ms": 300,
        "total_cost_usd": 0,
        "permission_denials": [],
        "modelUsage": {},
    }))
    sys.exit(1)
if os.environ.get("STUB_SUBAGENT_EVENTS") == "1":
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t1", "spawn_depth": 1}))
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t2", "spawn_depth": 1}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "t1", "status": "completed"}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "t2", "status": "completed"}))
elif os.environ.get("STUB_SUBAGENT_EVENTS") == "mismatch":
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t1", "spawn_depth": 1}))
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t2", "spawn_depth": 1}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "t1", "status": "completed"}))
elif os.environ.get("STUB_SUBAGENT_EVENTS") == "depth2":
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t1", "spawn_depth": 1}))
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t2", "spawn_depth": 2}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "t1", "status": "completed"}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "t2", "status": "completed"}))
elif os.environ.get("STUB_SUBAGENT_EVENTS") == "failed_leaf":
    print(json.dumps({"type": "system", "subtype": "task_started", "task_id": "t1", "spawn_depth": 1}))
    print(json.dumps({"type": "system", "subtype": "task_notification", "task_id": "t1", "status": "failed"}))
code = int(os.environ.get("STUB_WORKER_EXIT", "0"))
if os.environ.get("STUB_NO_RESULT") != "1":
    denials = [{"tool_name": "Bash"}] if os.environ.get("STUB_DENIAL") == "1" else []
    model_usage = {model: {"inputTokens": 100, "outputTokens": 20}}
    if os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL"):
        model_usage[os.environ["CLAUDE_CODE_SUBAGENT_MODEL"]] = {"inputTokens": 50, "outputTokens": 10}
    if os.environ.get("STUB_UNEXPECTED_MODEL"):
        model_usage[os.environ["STUB_UNEXPECTED_MODEL"]] = {"inputTokens": 10, "outputTokens": 5}
    print(json.dumps({
        "type": "result",
        "subtype": "error_during_execution" if code else "success",
        "is_error": bool(code),
        "session_id": "12345678-1234-1234-1234-123456789abc",
        "result": "" if os.environ.get("STUB_EMPTY_RESULT") == "1" else "Findings summary.\\nDONE\\n",
        "num_turns": 2,
        "duration_ms": 1200,
        "total_cost_usd": 0.05,
        "permission_denials": denials,
        "modelUsage": model_usage,
    }))
    if os.environ.get("STUB_TRAILING_EMPTY_RESULT") == "1":
        print(json.dumps({
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "session_id": "12345678-1234-1234-1234-123456789abc",
            "result": "",
            "num_turns": 0,
            "duration_ms": 2,
            "total_cost_usd": 0.05,
            "permission_denials": [],
            "modelUsage": model_usage,
        }))
print("stub stderr line", file=sys.stderr)
sys.exit(code)
'''


class DispatchClaudeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gravity-orch-dispatch-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / "repo with spaces"
        self.workspace.mkdir()
        binary = self.root / "bin"
        binary.mkdir()
        fake = binary / "claude"
        fake.write_text(FAKE_CLAUDE, encoding="utf-8")
        fake.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{binary}{os.pathsep}{os.environ['PATH']}",
            "TMPDIR": str(self.root),
            "GRAVITY_ORCH_NO_FALLBACK_CLAUDE": "1",
            "CLAUDE_CODE_EXPERIMENTAL_CODE_MODE": "1",
            "CLAUDE_CODE_SUBAGENT_MODEL": "leaked-model",
            "GITHUB_TOKEN": "ghp_test_secret",
            "FAKE_API_KEY": "sk-test-secret",
            "AWS_SECRET_ACCESS_KEY": "aws-test-secret",
            "SSH_AUTH_SOCK": "/tmp/fake-ssh-agent.sock",
            "ANTIGRAVITY_CSRF_TOKEN": "csrf-test-secret",
            "ANTIGRAVITY_SOURCE_METADATA": "host-meta",
        }
        self.brief = self.root / "brief.txt"
        self.brief.write_text("Review the diff carefully.\nEnd with DONE.\n", encoding="utf-8")
        self.record = {
            "task": "AUTH-REVIEW",
            "generation": 1,
            "brief_revision": 1,
            "action": "start",
            "workspace": str(self.workspace),
            "brief": str(self.brief),
            "artifact_dir": str(self.root / "artifacts"),
            "model": "claude-opus-5-5",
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

    def artifact(self, suffix, gen=1, task="AUTH-REVIEW"):
        return self.root / "artifacts" / f"{task}.g{gen}.{suffix}"

    def probe(self, gen=1, task="AUTH-REVIEW"):
        lines = self.artifact("events.jsonl", gen, task).read_text(encoding="utf-8").splitlines()
        return next(ev for ev in map(json.loads, lines) if ev["type"] == "probe")

    def git(self, *command):
        env = {**self.env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        return subprocess.run(
            [
                "git",
                "-c", "user.name=test",
                "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false",
                *command,
            ],
            capture_output=True,
            text=True,
            timeout=20,
            env=env,
        )

    def make_linked_worktree(self):
        main = self.root / "main-repo"
        linked = self.root / "linked-wt"
        for cmd in (
            ["init", "-q", str(main)],
            ["-C", str(main), "commit", "-q", "--allow-empty", "-m", "base"],
            ["-C", str(main), "worktree", "add", "-q", "-b", "worker-branch", str(linked)],
        ):
            res = self.git(*cmd)
            self.assertEqual(res.returncode, 0, res.stderr)
        return main, linked, main / ".git" / "worktrees" / "linked-wt"

    def test_read_only_start_pins_flags_cwd_prompt_and_strips_code_mode(self):
        res = self.run_record()
        self.assertEqual(res.returncode, 0, res.stderr)
        receipt = json.loads(res.stdout)
        dispatch = json.loads(self.artifact("dispatch.json").read_text(encoding="utf-8"))
        probe = self.probe()
        self.assertEqual(receipt["pid"], dispatch["pid"])
        self.assertEqual(probe["pid"], dispatch["pid"])
        self.assertEqual(probe["cwd"], str(self.workspace))
        self.assertEqual(probe["prompt"], self.brief.read_text(encoding="utf-8"))
        self.assertIsNone(probe["code_mode_env"])
        self.assertIsNone(probe["subagent_model_env"])
        self.assertEqual(probe["leaked_secrets"], [])
        self.assertGreaterEqual(dispatch["scrubbed_env_count"], 5)
        self.assertFalse(dispatch["allow_subagents"])
        self.assertIsNone(dispatch["subagent_model"])
        self.assertIsNone(dispatch["runtime_model"])
        self.assertIsNone(dispatch["runtime_effort"])
        self.assertIn("stub stderr line", self.artifact("stderr").read_text(encoding="utf-8"))
        argv = probe["argv"]
        for expected in (
            "-p",
            "--safe-mode",
            "--restricted",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--verbose",
        ):
            self.assertIn(expected, argv)
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob")
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "Read,Grep,Glob")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        self.assertNotIn("--settings", argv)
        self.assertNotIn("--dangerously-skip-permissions", argv)
        self.assertFalse(self.artifact("settings.json").exists())

    def test_fable_5_2_read_only_start(self):
        rec = {**self.record, "model": "claude-fable-5-2", "effort": "high"}
        res = self.run_record(rec)
        self.assertEqual(res.returncode, 0, res.stderr)
        argv = self.probe()["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], "claude-fable-5-2")
        self.assertEqual(argv[argv.index("--effort") + 1], "high")

    def test_model_aliases_and_haiku_are_refused(self):
        for bad_model in ("opus", "fable", "sonnet", "haiku", "claude-haiku-4-5", "claude-haiku-5-5", "gpt-6.2-sol", ""):
            with self.subTest(model=bad_model):
                res = self.run_record({**self.record, "model": bad_model})
                self.assertEqual(res.returncode, 2)
                self.assertIn("model must be a pinned full Claude model ID", res.stderr)
                self.assertFalse((self.root / "artifacts").exists())

    def test_max_effort_is_user_gated_and_banned_efforts_refused(self):
        res = self.run_record({**self.record, "effort": "max"})
        self.assertEqual(res.returncode, 2)
        self.assertIn("user-gated", res.stderr)
        self.assertFalse((self.root / "artifacts").exists())

        res = self.run_record({**self.record, "effort": "max", "user_approved_max": True})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.probe()["argv"][self.probe()["argv"].index("--effort") + 1], "max")

        res = self.run_record({**self.record, "generation": 2, "effort": "medium", "user_approved_max": True})
        self.assertEqual(res.returncode, 2)
        self.assertIn("user_approved_max", res.stderr)

        for bad_effort in ("ultra", "ultracode", "minimal", "persistent", "none"):
            with self.subTest(effort=bad_effort):
                res = self.run_record({**self.record, "generation": 3, "effort": bad_effort})
                self.assertEqual(res.returncode, 2)

    def test_permission_bypass_and_read_only_write_fields_refused(self):
        for mode in ("bypass", "bypassPermissions", "danger-full-access", "auto", "acceptEdits"):
            with self.subTest(mode=mode):
                res = self.run_record({**self.record, "permission_mode": mode})
                self.assertEqual(res.returncode, 2)
                self.assertIn("permission_mode", res.stderr)
        for extra in (
            {"write_mode": "auto"},
            {"allow_bash": False},
            {"allow_git_commit": False},
            {"allowed_domains": []},
            {"require_worktree": False},
        ):
            with self.subTest(extra=extra):
                res = self.run_record({**self.record, **extra})
                self.assertEqual(res.returncode, 2)
                self.assertIn("workspace-write", res.stderr)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_workspace_write_requires_linked_worktree_and_builds_strict_sandbox(self):
        # Plain directory refused by default
        plain_rec = {**self.record, "permission_mode": "workspace-write"}
        res = self.run_record(plain_rec)
        self.assertEqual(res.returncode, 2)
        self.assertIn("linked git worktree", res.stderr)

        main, linked, gitdir = self.make_linked_worktree()
        # Ordinary checkout (main) also refused
        res = self.run_record({**plain_rec, "workspace": str(main)})
        self.assertEqual(res.returncode, 2)
        self.assertIn("linked git worktree", res.stderr)

        # Linked worktree succeeds with auto mode + OS sandbox + no .git write roots by default
        write_rec = {
            **self.record,
            "workspace": str(linked),
            "effort": "xhigh",
            "permission_mode": "workspace-write",
        }
        res = self.run_record(write_rec)
        self.assertEqual(res.returncode, 0, res.stderr)
        probe = self.probe()
        argv = probe["argv"]
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Edit,Write,Grep,Glob,Bash")
        # Bash is NOT pre-allowed in --allowedTools
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "Read,Edit,Write,Grep,Glob")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "auto")
        self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
        self.assertIn("--settings", argv)
        # Private per-generation scratch dir is mounted via --add-dir and GRAVITY_SCRATCH_DIR
        self.assertIn("--add-dir", argv)
        self.assertEqual(argv[argv.index("--add-dir") + 1], probe["tmpdir"])
        self.assertEqual(probe["gravity_scratch_dir"], probe["tmpdir"])

        sb = probe["settings"]["sandbox"]
        self.assertTrue(sb["enabled"])
        self.assertFalse(sb["autoAllowBashIfSandboxed"])
        self.assertFalse(sb["allowUnsandboxedCommands"])
        self.assertEqual(sb["network"]["allowedDomains"], [])
        self.assertNotIn("allowLocalBinding", sb["network"])
        self.assertIn(str(linked), sb["filesystem"]["allowWrite"])
        self.assertIn(probe["tmpdir"], sb["filesystem"]["allowWrite"])
        self.assertNotIn(str(gitdir), sb["filesystem"]["allowWrite"])
        self.assertNotIn(str(main / ".git"), sb["filesystem"]["allowWrite"])
        # Private caches set
        for env_key in CACHES:
            self.assertTrue(probe["caches"][env_key].startswith(str(self.root)))

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_workspace_write_options_accept_edits_no_bash_and_git_commit(self):
        main, linked, gitdir = self.make_linked_worktree()
        # 1) allow_bash: false -> no Bash, no --settings
        rec1 = {
            **self.record,
            "generation": 1,
            "workspace": str(linked),
            "permission_mode": "workspace-write",
            "allow_bash": False,
        }
        res = self.run_record(rec1)
        self.assertEqual(res.returncode, 0, res.stderr)
        argv1 = self.probe(1)["argv"]
        self.assertEqual(argv1[argv1.index("--tools") + 1], "Read,Edit,Write,Grep,Glob")
        self.assertNotIn("--settings", argv1)
        self.assertFalse(self.artifact("settings.json", 1).exists())

        # 2) acceptEdits + allow_git_commit: true + allowed_domains
        rec2 = {
            **self.record,
            "generation": 2,
            "workspace": str(linked),
            "permission_mode": "workspace-write",
            "write_mode": "acceptEdits",
            "allow_bash": True,
            "allow_git_commit": True,
            "allowed_domains": ["registry.npmjs.org"],
        }
        res = self.run_record(rec2)
        self.assertEqual(res.returncode, 0, res.stderr)
        probe2 = self.probe(2)
        sb = probe2["settings"]["sandbox"]
        self.assertTrue(sb["autoAllowBashIfSandboxed"])
        self.assertEqual(sb["network"]["allowedDomains"], ["registry.npmjs.org"])
        self.assertIn(str(gitdir), sb["filesystem"]["allowWrite"])
        self.assertIn(str(main / ".git" / "objects"), sb["filesystem"]["allowWrite"])
        self.assertIn(str(main / ".git" / "refs"), sb["filesystem"]["allowWrite"])
        self.assertNotIn(str(main / ".git" / "hooks"), sb["filesystem"]["allowWrite"])
        self.assertNotIn(str(main / ".git" / "config"), sb["filesystem"]["allowWrite"])

        # 3) allow_git_commit with allow_bash: false refused
        rec3 = {**rec1, "generation": 3, "allow_git_commit": True}
        self.assertEqual(self.run_record(rec3).returncode, 2)

        # 4) non-git target allowed only with explicit require_worktree: false
        rec4 = {
            **self.record,
            "generation": 4,
            "workspace": str(self.workspace),
            "permission_mode": "workspace-write",
            "require_worktree": False,
            "allow_bash": False,
        }
        self.assertEqual(self.run_record(rec4).returncode, 0)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_additional_dirs_restrictions(self):
        main, linked, _ = self.make_linked_worktree()
        inputs = self.root / "inputs"
        inputs.mkdir()
        artifacts = self.root / "artifacts"
        artifacts.mkdir()

        # Allowed on read-only (including artifacts dir for reading prior reports/diffs)
        res = self.run_record({**self.record, "additional_dirs": [str(inputs), str(artifacts)]})
        self.assertEqual(res.returncode, 0, res.stderr)
        argv = self.probe()["argv"]
        self.assertEqual(argv.count("--add-dir"), 2)

        # Refused on workspace-write if overlapping artifact_dir or main checkout
        for bad_dir, expected in (
            (artifacts, "artifact_dir"),
            (main, "main checkout"),
        ):
            with self.subTest(bad_dir=bad_dir):
                rec = {
                    **self.record,
                    "generation": 2,
                    "workspace": str(linked),
                    "permission_mode": "workspace-write",
                    "additional_dirs": [str(bad_dir)],
                }
                res = self.run_record(rec)
                self.assertEqual(res.returncode, 2)
                self.assertIn(expected, res.stderr)

    def test_resume_and_fork_pin_settings_and_retain_prior_artifacts(self):
        self.assertEqual(self.run_record().returncode, 0)
        gen1_bytes = self.artifact("events.jsonl", 1).read_bytes()

        res2 = self.run_record({
            **self.record,
            "generation": 2,
            "action": "resume",
            "session_id": SESSION_ID,
            "effort": "xhigh",
        })
        self.assertEqual(res2.returncode, 0, res2.stderr)
        argv2 = self.probe(2)["argv"]
        self.assertEqual(argv2[argv2.index("--resume") + 1], SESSION_ID)
        self.assertNotIn("--fork-session", argv2)
        self.assertEqual(argv2[argv2.index("--effort") + 1], "xhigh")

        res3 = self.run_record({
            **self.record,
            "generation": 3,
            "action": "fork",
            "session_id": SESSION_ID,
            "allow_extra_review_round": True,
        })
        self.assertEqual(res3.returncode, 0, res3.stderr)
        argv3 = self.probe(3)["argv"]
        self.assertEqual(argv3[argv3.index("--resume") + 1], SESSION_ID)
        self.assertIn("--fork-session", argv3)

        self.assertEqual(self.artifact("events.jsonl", 1).read_bytes(), gen1_bytes)

    def test_duplicate_launch_and_race_protection(self):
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

    def test_prompt_is_literal_and_open_parent_stdin_does_not_hang(self):
        marker = self.root / "must-not-exist"
        self.brief.write_text(f'$(touch "{marker}")\n`touch "{marker}"`\n"quotes" \\ literal\n', encoding="utf-8")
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

    def test_optional_json_schema_and_max_budget_and_exit_propagation(self):
        schema = self.root / "schema.json"
        schema.write_text('{"type": "object", "required": ["ok"]}', encoding="utf-8")
        env = {**self.env, "STUB_WORKER_EXIT": "7"}
        res = self.run_record({**self.record, "json_schema": str(schema), "max_budget_usd": 2.5}, env=env)
        self.assertEqual(res.returncode, 7)
        argv = self.probe()["argv"]
        self.assertEqual(json.loads(argv[argv.index("--json-schema") + 1]), {"type": "object", "required": ["ok"]})
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "2.5")

    def test_temp_root_inside_workspace_or_repo_refused(self):
        main, linked, _ = self.make_linked_worktree()
        (linked / "tmp").mkdir()
        env = {**self.env, "TMPDIR": str(linked / "tmp")}
        res = self.run_record({**self.record, "workspace": str(linked), "permission_mode": "workspace-write"}, env=env)
        self.assertEqual(res.returncode, 2)
        self.assertIn("temp root is inside", res.stderr)
        self.assertFalse(self.artifact("dispatch.json").exists())

        (main / "tmp").mkdir()
        env2 = {**self.env, "TMPDIR": str(main / "tmp")}
        res2 = self.run_record({**self.record, "workspace": str(linked), "permission_mode": "workspace-write"}, env=env2)
        self.assertEqual(res2.returncode, 2)
        self.assertIn("inside the git repository", res2.stderr)

    def test_parse_complete_errored_truncated_and_multi_file(self):
        # 1) Complete run
        self.assertEqual(self.run_record().returncode, 0)
        res = self.run_cmd([sys.executable, str(SCRIPT), "--parse", "--write-last", str(self.artifact("events.jsonl"))])
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["complete"])
        self.assertEqual(data["session_id"], SESSION_ID)
        self.assertEqual(data["observed_model"], "claude-opus-5-5")
        self.assertEqual(data["observed_effort"], "unknown")
        self.assertEqual(data["observed_permission_mode"], "dontAsk")
        self.assertFalse(data["observed_sandbox_enabled"])
        self.assertEqual(data["claude_code_version"], "2.1.332-stub")
        self.assertEqual(data["status_line"], "DONE")
        self.assertEqual(data["permission_denials_count"], 0)
        self.assertTrue(self.artifact("last.md").is_file())
        self.assertEqual(self.artifact("last.md").read_text(encoding="utf-8"), "Findings summary.\nDONE\n")

        # 2) Incomplete/truncated run (no result event) -> exit 1, no .last.md written
        res_inc = self.run_record({**self.record, "generation": 2}, env={**self.env, "STUB_NO_RESULT": "1"})
        self.assertEqual(res_inc.returncode, 0)
        parse2 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", "--write-last", str(self.artifact("events.jsonl", 2))])
        self.assertEqual(parse2.returncode, 1)
        data2 = json.loads(parse2.stdout)
        self.assertFalse(data2["complete"])
        self.assertIn("no terminal result", data2["error"])
        self.assertFalse(self.artifact("last.md", 2).exists())

        # 3) Permission denial surfaced
        res_den = self.run_record({**self.record, "generation": 3, "allow_extra_review_round": True}, env={**self.env, "STUB_DENIAL": "1"})
        self.assertEqual(res_den.returncode, 0)
        parse3 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 3))])
        self.assertEqual(parse3.returncode, 0)
        data3 = json.loads(parse3.stdout)
        self.assertEqual(data3["permission_denials_count"], 1)
        self.assertEqual(data3["permission_denials_tools"], ["Bash"])

        # 4) Multi-file batch drain (flag both before and after paths)
        batch = self.run_cmd([
            sys.executable, str(SCRIPT), "--parse",
            str(self.artifact("events.jsonl", 1)),
            str(self.artifact("events.jsonl", 2)),
        ])
        self.assertEqual(batch.returncode, 1)
        items = json.loads(batch.stdout)
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0]["complete"])
        self.assertFalse(items[1]["complete"])

        # Flag after positional path also works
        after = self.run_cmd([
            sys.executable, str(SCRIPT), "--parse",
            str(self.artifact("events.jsonl", 3)),
            "--write-last",
        ])
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertTrue(self.artifact("last.md", 3).is_file())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_check_worktree_clean_and_tampered_layouts(self):
        main, linked, gitdir = self.make_linked_worktree()
        clean = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual((clean.returncode, clean.stdout), (0, ""), clean.stderr)

        # Tampered commondir
        orig = (gitdir / "commondir").read_bytes()
        (gitdir / "commondir").write_bytes(b"/tmp/evil\n")
        bad = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual(bad.returncode, 1)
        self.assertIn("tampered:", bad.stdout)
        (gitdir / "commondir").write_bytes(orig)
        self.assertEqual(self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)]).returncode, 0)

        # Planted gitdir/config
        (gitdir / "config").write_text("[core]\n\tfsmonitor = /tmp/x\n", encoding="utf-8")
        bad_cfg = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual(bad_cfg.returncode, 1)
        self.assertIn("tampered:", bad_cfg.stdout)
        (gitdir / "config").unlink()

        # Planted nested repository inside worktree
        (linked / "sub" / ".git").mkdir(parents=True)
        nested = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual(nested.returncode, 1)
        self.assertIn("inspect: repository inside the worktree", nested.stdout)

        # Usage error on non-root subdirectory
        (linked / "pkg").mkdir()
        err = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked / "pkg")])
        self.assertEqual(err.returncode, 2)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_sub_orchestrator_subagent_pinning_session_name_and_parse(self):
        # 1) Refusals when allow_subagents is misconfigured
        for bad in (
            {"allow_subagents": True},
            {"allow_subagents": True, "subagent_model": "opus"},
            {"allow_subagents": True, "subagent_model": "claude-haiku-5-5"},
            {"subagent_model": "claude-opus-5-5"},
            {"forward_subagent_text": True},
            {"session_name": "../bad"},
            {"session_name": "-leading-dash"},
            {"session_name": "has space"},
        ):
            with self.subTest(bad=bad):
                res = self.run_record({**self.record, **bad})
                self.assertEqual(res.returncode, 2)
                self.assertFalse((self.root / "artifacts").exists())

        # 2) Read-only Fable 5.2 sub-orchestrator spawning Opus 5.5 subagents + named session
        ro_orch = {
            **self.record,
            "generation": 1,
            "model": "claude-fable-5-2",
            "effort": "medium",
            "allow_subagents": True,
            "subagent_model": "claude-opus-5-5",
            "forward_subagent_text": True,
            "session_name": "media/plan",
        }
        res1 = self.run_record(ro_orch, env={**self.env, "STUB_SUBAGENT_EVENTS": "1"})
        self.assertEqual(res1.returncode, 0, res1.stderr)
        probe1 = self.probe(1)
        argv1 = probe1["argv"]
        self.assertEqual(argv1[argv1.index("--model") + 1], "claude-fable-5-2")
        self.assertEqual(argv1[argv1.index("--tools") + 1], "Read,Grep,Glob,Agent")
        self.assertEqual(argv1[argv1.index("--allowedTools") + 1], "Read,Grep,Glob,Agent")
        self.assertIn("--forward-subagent-text", argv1)
        self.assertEqual(argv1[argv1.index("-n") + 1], "media/plan")
        self.assertEqual(probe1["subagent_model_env"], "claude-opus-5-5")
        dispatch1 = json.loads(self.artifact("dispatch.json", 1).read_text(encoding="utf-8"))
        self.assertTrue(dispatch1["allow_subagents"])
        self.assertEqual(dispatch1["subagent_model"], "claude-opus-5-5")

        parsed = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(parsed.returncode, 0, parsed.stderr)
        pdata = json.loads(parsed.stdout)
        self.assertTrue(pdata["audit_ok"])
        self.assertEqual(pdata["audit_issues"], [])
        self.assertEqual(pdata["expected_models"], ["claude-fable-5-2", "claude-opus-5-5"])
        self.assertEqual(pdata["unexpected_models"], [])
        self.assertEqual(pdata["subagent_tasks_started"], 2)
        self.assertEqual(pdata["subagent_tasks_completed"], 2)
        self.assertEqual(pdata["model_usage_keys"], ["claude-fable-5-2", "claude-opus-5-5"])

        # 3) Linked-worktree workspace-write Fable sub-orchestrator + deny_read sibling walling
        _, linked, _ = self.make_linked_worktree()
        sibling_wt = self.root / "sibling-branch-wt"
        sibling_wt.mkdir()
        wr_orch = {
            **self.record,
            "generation": 2,
            "workspace": str(linked),
            "model": "claude-fable-5-2",
            "effort": "high",
            "permission_mode": "workspace-write",
            "allow_subagents": True,
            "subagent_model": "claude-opus-5-5",
            "deny_read": [str(sibling_wt)],
            "session_name": "app/permission-stop-feedback",
        }
        res2 = self.run_record(wr_orch)
        self.assertEqual(res2.returncode, 0, res2.stderr)
        probe2 = self.probe(2)
        argv2 = probe2["argv"]
        self.assertEqual(argv2[argv2.index("--tools") + 1], "Read,Edit,Write,Grep,Glob,Bash,Agent")
        self.assertEqual(argv2[argv2.index("--allowedTools") + 1], "Read,Edit,Write,Grep,Glob,Agent")
        self.assertEqual(argv2[argv2.index("-n") + 1], "app/permission-stop-feedback")
        self.assertEqual(probe2["subagent_model_env"], "claude-opus-5-5")
        self.assertEqual(probe2["leaked_secrets"], [])
        self.assertTrue(probe2["settings"]["sandbox"]["enabled"])
        self.assertIn(str(sibling_wt), probe2["settings"]["sandbox"]["filesystem"]["denyRead"])
        self.assertIn("~/.netrc", probe2["settings"]["sandbox"]["filesystem"]["denyRead"])
        self.assertIn("~/.config/gh", probe2["settings"]["sandbox"]["filesystem"]["denyRead"])

        # deny_read refused when allow_bash is false or on read-only
        self.assertEqual(
            self.run_record({**wr_orch, "generation": 3, "allow_bash": False}).returncode,
            2,
        )
        self.assertEqual(
            self.run_record({**self.record, "generation": 3, "deny_read": [str(sibling_wt)]}).returncode,
            2,
        )

        # 4) Mechanical --parse audit fails on unexpected billed model or mismatched subagent task counts
        res_bad_model = self.run_record(
            {**ro_orch, "generation": 4, "allow_extra_review_round": True},
            env={**self.env, "STUB_UNEXPECTED_MODEL": "claude-haiku-5-5"},
        )
        self.assertEqual(res_bad_model.returncode, 0)
        p_bad_model = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 4))])
        self.assertEqual(p_bad_model.returncode, 1)
        d_bad_model = json.loads(p_bad_model.stdout)
        self.assertTrue(d_bad_model["complete"])
        self.assertFalse(d_bad_model["audit_ok"])
        self.assertEqual(d_bad_model["unexpected_models"], ["claude-haiku-5-5"])

        res_mismatch = self.run_record(
            {**ro_orch, "generation": 5, "allow_extra_review_round": True},
            env={**self.env, "STUB_SUBAGENT_EVENTS": "mismatch"},
        )
        self.assertEqual(res_mismatch.returncode, 0)
        p_mismatch = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 5))])
        self.assertEqual(p_mismatch.returncode, 1)
        d_mismatch = json.loads(p_mismatch.stdout)
        self.assertFalse(d_mismatch["audit_ok"])
        self.assertTrue(any("mismatch" in issue for issue in d_mismatch["audit_issues"]))

        # 5) Depth > 1 and failed subagent task fail mechanical audit
        res_depth = self.run_record(
            {**ro_orch, "generation": 6, "allow_extra_review_round": True},
            env={**self.env, "STUB_SUBAGENT_EVENTS": "depth2"},
        )
        self.assertEqual(res_depth.returncode, 0)
        p_depth = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 6))])
        self.assertEqual(p_depth.returncode, 1)
        d_depth = json.loads(p_depth.stdout)
        self.assertFalse(d_depth["audit_ok"])
        self.assertEqual(d_depth["max_spawn_depth"], 2)

        res_failed_leaf = self.run_record(
            {**ro_orch, "generation": 7, "allow_extra_review_round": True},
            env={**self.env, "STUB_SUBAGENT_EVENTS": "failed_leaf"},
        )
        self.assertEqual(res_failed_leaf.returncode, 0)
        p_failed_leaf = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 7))])
        self.assertEqual(p_failed_leaf.returncode, 1)
        d_failed_leaf = json.loads(p_failed_leaf.stdout)
        self.assertFalse(d_failed_leaf["audit_ok"])
        self.assertEqual(d_failed_leaf["subagent_failed_count"], 1)

        # 6) Trailing 0-turn empty housekeeping result recovers final non-empty success text
        res_trail = self.run_record(
            {**ro_orch, "generation": 8, "allow_extra_review_round": True},
            env={**self.env, "STUB_SUBAGENT_EVENTS": "1", "STUB_TRAILING_EMPTY_RESULT": "1"},
        )
        self.assertEqual(res_trail.returncode, 0)
        p_trail = self.run_cmd([sys.executable, str(SCRIPT), "--parse", "--write-last", str(self.artifact("events.jsonl", 8))])
        self.assertEqual(p_trail.returncode, 0, p_trail.stderr)
        d_trail = json.loads(p_trail.stdout)
        self.assertTrue(d_trail["complete"])
        self.assertTrue(d_trail["audit_ok"])
        self.assertEqual(d_trail["status_line"], "DONE")
        self.assertEqual(d_trail["result_events_count"], 2)
        self.assertEqual(d_trail["num_turns"], 2)
        self.assertTrue(self.artifact("last.md", 8).is_file())

    def test_missing_fields_and_bad_session_id_fail_closed(self):
        for field in ("model", "effort", "workspace", "permission_mode", "generation", "brief_revision"):
            with self.subTest(field=field):
                rec = {k: v for k, v in self.record.items() if k != field}
                res = self.run_record(rec)
                self.assertEqual(res.returncode, 2)
                self.assertIn(field, res.stderr)
        for bad in (
            {"action": "resume"},
            {"session_id": SESSION_ID},
            {"action": "resume", "session_id": "--last"},
            {"task": "../escape"},
            {"generation": True},
            {"unknown_flag": 1},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.run_record({**self.record, **bad}).returncode, 2)
                self.assertFalse((self.root / "artifacts").exists())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_local_bash_not_miscounted_as_subagent_and_allow_local_binding(self):
        _, linked, _ = self.make_linked_worktree()
        rec = {
            **self.record,
            "workspace": str(linked),
            "permission_mode": "workspace-write",
            "allow_local_binding": True,
        }
        res = self.run_record(rec, env={**self.env, "STUB_LOCAL_BASH": "1"})
        self.assertEqual(res.returncode, 0, res.stderr)
        probe = self.probe()
        self.assertTrue(probe["settings"]["sandbox"]["network"]["allowLocalBinding"])
        self.assertIsNone(probe["bg_wait_ceiling_env"])

        parsed = self.run_cmd([
            sys.executable, str(SCRIPT), "--parse", "--write-last", "--cleanup-temps",
            str(self.artifact("events.jsonl")),
        ])
        self.assertEqual(parsed.returncode, 0, parsed.stderr)
        pdata = json.loads(parsed.stdout)
        self.assertTrue(pdata["complete"])
        self.assertTrue(pdata["audit_ok"])
        self.assertEqual(pdata["subagent_tasks_started"], 0)
        self.assertEqual(pdata["bash_tasks_started"], 1)
        self.assertEqual(pdata["bash_tasks_completed"], 1)
        self.assertFalse(Path(probe["tmpdir"]).exists())
        self.assertEqual(len(pdata["cleaned_temps"]["cleaned"]), 2)

        # allow_local_binding refused on read-only or allow_bash: false
        self.assertEqual(self.run_record({**self.record, "generation": 2, "allow_local_binding": True}).returncode, 2)
        self.assertEqual(
            self.run_record({**rec, "generation": 2, "allow_bash": False, "allow_local_binding": True}).returncode,
            2,
        )

    def test_subagent_bg_wait_ceiling_solo_warning_and_model_override_audit(self):
        ro_orch = {
            **self.record,
            "generation": 1,
            "model": "claude-fable-5-2",
            "allow_subagents": True,
            "subagent_model": "claude-opus-5-5",
        }
        # 1) 0 spawned leaves emits audit_warning, sets CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0
        res1 = self.run_record(ro_orch)
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertEqual(self.probe(1)["bg_wait_ceiling_env"], "0")
        p1 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(p1.returncode, 0, p1.stderr)
        d1 = json.loads(p1.stdout)
        self.assertTrue(d1["audit_ok"])
        self.assertTrue(any("0 subagents" in w for w in d1["audit_warnings"]))

        # 2) Explicit Agent(model="sonnet") fails audit_ok
        res2 = self.run_record(
            {**ro_orch, "generation": 2},
            env={**self.env, "STUB_SUBAGENT_EVENTS": "1", "STUB_AGENT_OVERRIDE": "sonnet"},
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        p2 = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 2))])
        self.assertEqual(p2.returncode, 1)
        d2 = json.loads(p2.stdout)
        self.assertFalse(d2["audit_ok"])
        self.assertEqual(d2["agent_model_overrides"], ["sonnet"])
        self.assertTrue(any("model override" in issue for issue in d2["audit_issues"]))

    def test_rate_limit_error_detail_and_cross_session_cooldown(self):
        cooldown_path = self.root / "cooldown.json"
        env = {**self.env, "GRAVITY_ORCH_COOLDOWN_FILE": str(cooldown_path), "STUB_RATE_LIMIT": "1"}
        res1 = self.run_record({**self.record, "generation": 1}, env=env)
        self.assertEqual(res1.returncode, 1)

        p1 = self.run_cmd(
            [sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))],
            env=env,
        )
        self.assertEqual(p1.returncode, 1)
        d1 = json.loads(p1.stdout)
        self.assertFalse(d1["complete"])
        self.assertTrue(d1["rate_limited"])
        self.assertEqual(d1["api_error_status"], 429)
        self.assertIn("5-hour limit", d1["error_detail"])
        self.assertIn("5-hour limit", d1["error"])
        self.assertTrue(cooldown_path.is_file())

        # Subsequent launch fails fast synchronously without creating g2 artifacts
        env_next = {**self.env, "GRAVITY_ORCH_COOLDOWN_FILE": str(cooldown_path)}
        res2 = self.run_record({**self.record, "generation": 2}, env=env_next)
        self.assertEqual(res2.returncode, 2)
        self.assertIn("cooldown", res2.stderr)
        self.assertFalse(self.artifact("dispatch.json", 2).exists())

        # --ignore-cooldown overrides cleanly
        run2_args = self.make_run_args({**self.record, "generation": 2}, name="run2.json")
        res3 = self.run_cmd([run2_args[0], run2_args[1], "--ignore-cooldown", run2_args[2]], env=env_next)
        self.assertEqual(res3.returncode, 0, res3.stderr)

    def test_brief_pointing_to_run_json_is_refused(self):
        run_path = self.root / "task.g1.run.json"
        rec = {**self.record, "brief": str(run_path)}
        run_path.write_text(json.dumps(rec), encoding="utf-8")
        res = self.run_cmd([sys.executable, str(SCRIPT), str(run_path)])
        self.assertEqual(res.returncode, 2)
        self.assertIn("run.json", res.stderr)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_check_worktree_build_checkouts_and_cc_writes_note(self):
        _, linked, _ = self.make_linked_worktree()
        (linked / ".claude" / ".cc-writes").mkdir(parents=True)
        note_res = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual(note_res.returncode, 0)
        self.assertEqual(note_res.stdout, "")
        self.assertIn(".cc-writes", note_res.stderr)

        (linked / "packages" / "Core" / ".build" / "checkouts" / "ExamplePkg" / ".git").mkdir(parents=True)
        strict_res = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual(strict_res.returncode, 1)
        self.assertIn("build-checkout", strict_res.stdout)

        ignored_res = self.run_cmd([
            sys.executable, str(SCRIPT), "--check-worktree", str(linked), "--ignore-build-checkouts",
        ])
        self.assertEqual(ignored_res.returncode, 0, ignored_res.stdout)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_read_only_review_round_cap_requires_override(self):
        # g3 read-only refused without allow_extra_review_round
        res = self.run_record({**self.record, "generation": 3})
        self.assertEqual(res.returncode, 2)
        self.assertIn("round cap", res.stderr)
        self.assertFalse((self.root / "artifacts").exists())

        # g3 read-only allowed with explicit override
        ok = self.run_record({**self.record, "generation": 3, "allow_extra_review_round": True})
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # override rejected when generation < 3
        bad_g2 = self.run_record({**self.record, "generation": 2, "allow_extra_review_round": True})
        self.assertEqual(bad_g2.returncode, 2)
        self.assertIn("generation >= 3", bad_g2.stderr)

        # workspace-write g3 works without override, and rejects allow_extra_review_round
        _, linked, _ = self.make_linked_worktree()
        wr = {**self.record, "task": "WRITE-CAP", "generation": 3, "workspace": str(linked), "permission_mode": "workspace-write", "allow_bash": False}
        self.assertEqual(self.run_record(wr).returncode, 0)
        bad_wr = self.run_record({**wr, "generation": 4, "allow_extra_review_round": True})
        self.assertEqual(bad_wr.returncode, 2)
        self.assertIn("read-only", bad_wr.stderr)

    def test_oauth_auth_preflight_and_runtime_parse_detection(self):
        # 1) Preflight fails fast on logged_out or expired local loginExpiresAt
        for mode, expected in (("logged_out", "not logged in"), ("expired", "expired")):
            with self.subTest(mode=mode):
                res = self.run_record(env={**self.env, "STUB_AUTH_EXPIRED": mode})
                self.assertEqual(res.returncode, 2)
                self.assertIn(expected, res.stderr)
                self.assertFalse((self.root / "artifacts").exists())

        # 2) Runtime OAuth refresh failure parses with auth_error=True and audit_ok=False
        res_rt = self.run_record(env={**self.env, "STUB_LOGIN_EXPIRED_ERROR": "1"})
        self.assertEqual(res_rt.returncode, 1)
        parsed = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(parsed.returncode, 1)
        data = json.loads(parsed.stdout)
        self.assertFalse(data["complete"])
        self.assertTrue(data["auth_error"])
        self.assertFalse(data["audit_ok"])
        self.assertTrue(any("authentication failed" in issue for issue in data["audit_issues"]))
        self.assertIn("OAuth session expired", data["error"])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_allow_local_ports_no_session_persistence_and_main_checkout_brief_warning(self):
        main, linked, _ = self.make_linked_worktree()
        # Brief referencing main checkout emits a warning in receipt & dispatch.json, without blocking launch
        leak_brief = self.root / "leak-brief.txt"
        leak_brief.write_text(f"Read {main}/docs/spec.md and edit {linked}/app.py\nDONE\n", encoding="utf-8")
        rec = {
            **self.record,
            "workspace": str(linked),
            "brief": str(leak_brief),
            "permission_mode": "workspace-write",
            "allow_local_ports": [8000, 8080],
            "no_session_persistence": True,
        }
        res = self.run_record(rec)
        self.assertEqual(res.returncode, 0, res.stderr)
        receipt = json.loads(res.stdout)
        self.assertTrue(any(str(main) in w for w in receipt.get("warnings", [])))
        probe = self.probe()
        self.assertIn("--no-session-persistence", probe["argv"])
        self.assertEqual(probe["settings"]["sandbox"]["network"]["allowLocalPorts"], [8000, 8080])

        # Clean brief referencing only worktree (even if worktree name shares main prefix) emits zero warnings
        prefixed_wt = self.root / "main-repo-wt-clean"
        self.assertEqual(self.git("-C", str(main), "worktree", "add", "-q", "-b", "clean-b", str(prefixed_wt)).returncode, 0)
        ok_brief = self.root / "ok-brief.txt"
        ok_brief.write_text(f"Edit {prefixed_wt}/app.py\nDONE\n", encoding="utf-8")
        res_clean = self.run_record({**rec, "generation": 2, "workspace": str(prefixed_wt), "brief": str(ok_brief)})
        self.assertEqual(res_clean.returncode, 0, res_clean.stderr)
        self.assertNotIn("warnings", json.loads(res_clean.stdout))

        # Default no_session_persistence: True on fresh single-leg read-only start; False on write/subagent/named/opt-out
        res_ro_def = self.run_record({**self.record, "task": "RO-DEF", "generation": 1})
        self.assertEqual(res_ro_def.returncode, 0, res_ro_def.stderr)
        self.assertIn("--no-session-persistence", self.probe(1, task="RO-DEF")["argv"])

        res_ro_persist = self.run_record({**self.record, "task": "RO-PERSIST", "generation": 1, "no_session_persistence": False})
        self.assertEqual(res_ro_persist.returncode, 0, res_ro_persist.stderr)
        self.assertNotIn("--no-session-persistence", self.probe(1, task="RO-PERSIST")["argv"])

        res_ro_named = self.run_record({**self.record, "task": "RO-NAMED", "generation": 1, "session_name": "fable-plan"})
        self.assertEqual(res_ro_named.returncode, 0, res_ro_named.stderr)
        self.assertNotIn("--no-session-persistence", self.probe(1, task="RO-NAMED")["argv"])

        res_ro_sub = self.run_record({
            **self.record, "task": "RO-SUB", "generation": 1,
            "model": "claude-fable-5-2", "allow_subagents": True, "subagent_model": "claude-opus-5-5",
        })
        self.assertEqual(res_ro_sub.returncode, 0, res_ro_sub.stderr)
        self.assertNotIn("--no-session-persistence", self.probe(1, task="RO-SUB")["argv"])

        rec_write_def = {k: v for k, v in rec.items() if k != "no_session_persistence"}
        res_wr_def = self.run_record({**rec_write_def, "task": "WR-DEF", "generation": 1, "workspace": str(prefixed_wt), "brief": str(ok_brief)})
        self.assertEqual(res_wr_def.returncode, 0, res_wr_def.stderr)
        self.assertNotIn("--no-session-persistence", self.probe(1, task="WR-DEF")["argv"])

        # Validation failures for allow_local_ports
        for bad in (
            {"allow_local_ports": [0]},
            {"allow_local_ports": [True]},
            {"allow_local_ports": ["8000"]},
            {"allow_bash": False, "allow_local_ports": [8000]},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.run_record({**rec, "generation": 3, **bad}).returncode, 2)
        self.assertEqual(self.run_record({**self.record, "generation": 3, "allow_local_ports": [8000]}).returncode, 2)

    def test_quota_visibility_model_scoped_cooldown_and_network_error(self):
        cooldown_path = self.root / "scoped-cooldown.json"
        # 1) High utilization warning + usageScopes at_limit surfaced cleanly
        res_warn = self.run_record(
            {**self.record, "generation": 1},
            env={**self.env, "STUB_RATE_LIMIT_WARNING": "1"},
        )
        self.assertEqual(res_warn.returncode, 0, res_warn.stderr)
        p_warn = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1))])
        self.assertEqual(p_warn.returncode, 0, p_warn.stderr)
        d_warn = json.loads(p_warn.stdout)
        self.assertEqual(d_warn["five_hour_utilization"], 0.89)
        self.assertEqual(d_warn["seven_day_utilization"], 0.93)
        self.assertEqual(d_warn["rate_limit_status"], "allowed_warning")
        self.assertEqual(len(d_warn["usage_scopes_at_limit"]), 1)
        self.assertTrue(any("seven_day" in w for w in d_warn["audit_warnings"]))

        # 2) Fable-specific rate limit writes a 'fable'-scoped cooldown that blocks Fable but NOT Opus
        fable_env = {
            **self.env,
            "GRAVITY_ORCH_COOLDOWN_FILE": str(cooldown_path),
            "STUB_RATE_LIMIT": "1",
            "STUB_RATE_LIMIT_TYPE": "seven_day_fable",
            "STUB_RATE_LIMIT_MSG": "You've reached your weekly Fable limit",
        }
        res_fable = self.run_record(
            {**self.record, "task": "FABLE-CAP", "generation": 1, "model": "claude-fable-5-2"},
            env=fable_env,
        )
        self.assertEqual(res_fable.returncode, 1)
        p_fable = self.run_cmd(
            [sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1, "FABLE-CAP"))],
            env=fable_env,
        )
        self.assertEqual(p_fable.returncode, 1)
        d_fable = json.loads(p_fable.stdout)
        self.assertEqual(d_fable["rate_limit_scope"], "fable")

        next_env = {**self.env, "GRAVITY_ORCH_COOLDOWN_FILE": str(cooldown_path)}
        # Fable blocked
        res_fable2 = self.run_record(
            {**self.record, "task": "FABLE-CAP", "generation": 2, "model": "claude-fable-5-2"},
            env=next_env,
        )
        self.assertEqual(res_fable2.returncode, 2)
        self.assertIn("(fable)", res_fable2.stderr)
        # Opus still allowed!
        res_opus = self.run_record(
            {**self.record, "task": "OPUS-OK", "generation": 1, "model": "claude-opus-5-5"},
            env=next_env,
        )
        self.assertEqual(res_opus.returncode, 0, res_opus.stderr)

        # 3) Network error classification (distinct from auth/rate-limit)
        res_net = self.run_record(
            {**self.record, "task": "NET-ERR", "generation": 1},
            env={**self.env, "STUB_NETWORK_ERROR": "1"},
        )
        self.assertEqual(res_net.returncode, 1)
        p_net = self.run_cmd([sys.executable, str(SCRIPT), "--parse", str(self.artifact("events.jsonl", 1, "NET-ERR"))])
        self.assertEqual(p_net.returncode, 1)
        d_net = json.loads(p_net.stdout)
        self.assertTrue(d_net["network_error"])
        self.assertFalse(d_net.get("rate_limited", False))
        self.assertFalse(d_net.get("auth_error", False))

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_check_worktree_clean_cc_writes_handles_nested_and_skips_tampered(self):
        _, linked, _ = self.make_linked_worktree()
        root_cc = linked / ".claude" / ".cc-writes"
        nested_cc = linked / "sub" / "pkg" / ".claude" / ".cc-writes"
        root_cc.mkdir(parents=True)
        nested_cc.mkdir(parents=True)
        (root_cc / "marker").write_text("x", encoding="utf-8")

        # Note surfaces nested residue too
        note = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked)])
        self.assertEqual(note.returncode, 0)
        self.assertIn(".claude/.cc-writes", note.stderr)
        self.assertIn("sub/pkg/.claude/.cc-writes", note.stderr)

        # --clean-cc-writes removes both and empty parent .claude/ dirs
        cleaned = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked), "--clean-cc-writes"])
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertFalse(root_cc.exists())
        self.assertFalse((linked / ".claude").exists())
        self.assertFalse(nested_cc.exists())
        self.assertFalse((linked / "sub" / "pkg" / ".claude").exists())
        self.assertIn("cleaned", cleaned.stderr)

        # Refuses to clean when worktree has a real problem (nested .git)
        root_cc.mkdir(parents=True)
        (linked / "evil" / ".git").mkdir(parents=True)
        dirty = self.run_cmd([sys.executable, str(SCRIPT), "--check-worktree", str(linked), "--clean-cc-writes"])
        self.assertEqual(dirty.returncode, 1)
        self.assertTrue(root_cc.exists())


if __name__ == "__main__":
    unittest.main()
