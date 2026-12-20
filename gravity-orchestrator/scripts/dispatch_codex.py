#!/usr/bin/env python3
"""Pin a strictly read-only Codex reviewer / frontier-sweep leg (`codex exec`) from one generation
record and parse Codex JSONL event logs into compact drain summaries.

Modes:
  dispatch_codex.py <run.json>
      Validate a read-only Codex generation record, write an exclusive dispatch marker,
      print a single JSON launch receipt, and os.execv into `codex exec` with `--ignore-rules`,
      `--ignore-user-config` (default), `sandbox_mode="read-only"`, stdin from the brief file,
      and stdout/stderr to fresh artifacts.

  dispatch_codex.py --parse <events.jsonl> [<events.jsonl> ...]
      Summarize one or more Codex JSONL event logs (thread_id, turn.completed/turn.failed,
      non-empty .last.md verification, web_search_count, usage, errors, status line) without
      flooding lead context.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys


REQUIRED = {
    "task", "generation", "brief_revision", "action", "workspace", "brief",
    "artifact_dir", "model", "effort", "permission_mode",
}
OPTIONAL = {
    "thread_id", "user_approved_max", "allow_extra_review_round",
    "web_search", "output_schema", "skip_git_repo_check",
    "ignore_user_config", "images", "purpose", "ephemeral",
}

EFFORTS = ("medium", "high", "xhigh", "max")
WEB_SEARCH_MODES = ("disabled", "cached", "live")
PURPOSES = ("review", "plan-critique", "frontier-sweep")

# Pinned full GPT Astra model IDs (default review mode) and pinned Sol IDs (explicit frontier-sweep mode only).
PINNED_ASTRA_RE = re.compile(r"^gpt-[0-9]+(?:\.[0-9]+)*-astra$")
PINNED_SWEEP_MODEL_RE = re.compile(r"^gpt-[0-9]+(?:\.[0-9]+)*-(?:astra|sol)$")
TASK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
STATUS_RE = re.compile(r"^(DONE|BLOCKED:\s*.+|ESCALATE:\s*.+|CHECKPOINT:\s*.+)$")

SECRET_ENV_RE = re.compile(
    r"(?:KEY|TOKEN|SECRET|PASS(?:WORD|WD)?|CREDENTIAL|AUTH|PRIVATE|COOKIE|CSRF|DATABASE_URL|REDIS_URL|SSH_AGENT_PID|^ANTIGRAVITY_)",
    re.IGNORECASE,
)


def scrub_sensitive_env(env):
    """Remove secret-named env vars from env in place; return count removed (never values/names)."""
    to_remove = [k for k in env if SECRET_ENV_RE.search(k)]
    for key in to_remove:
        env.pop(key, None)
    return len(to_remove)


def absolute_path(value, name):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"{name} must be an absolute path")
    return Path(value).resolve()


def validate_bool(record, key, default):
    if key not in record:
        return default
    if type(record[key]) is not bool:
        raise ValueError(f"{key} must be a boolean")
    return record[key]


def find_codex_binary():
    """Locate codex on PATH, falling back to /opt/homebrew/bin/codex."""
    found = shutil.which("codex")
    if found:
        return found
    if not os.environ.get("GRAVITY_ORCH_NO_FALLBACK_CODEX"):
        fallback = Path("/opt/homebrew/bin/codex")
        if fallback.is_file() and os.access(fallback, os.X_OK):
            return str(fallback)
    raise ValueError("codex binary not found on PATH or at /opt/homebrew/bin/codex")


def prepare(record, record_path=None):
    """Validate a read-only Codex reviewer / sweep generation record and build exact codex exec argv."""
    if not isinstance(record, dict):
        raise ValueError("generation record must be a JSON object")
    missing = REQUIRED - record.keys()
    if missing:
        raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
    unknown = record.keys() - REQUIRED - OPTIONAL
    if unknown:
        raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")

    task = record["task"]
    if not isinstance(task, str) or not TASK_RE.fullmatch(task):
        raise ValueError("task must match [A-Za-z0-9][A-Za-z0-9._-]* with no path separators")

    purpose = record.get("purpose", "review")
    if purpose not in PURPOSES:
        raise ValueError(f"purpose must be one of {', '.join(PURPOSES)}")

    model = record["model"]
    if purpose == "frontier-sweep":
        if not isinstance(model, str) or not PINNED_SWEEP_MODEL_RE.fullmatch(model):
            raise ValueError(
                "frontier-sweep model must be a pinned full Astra or Sol model ID "
                "(e.g. gpt-6.3-astra, gpt-6.2-sol); aliases and other models are refused"
            )
    elif not isinstance(model, str) or not PINNED_ASTRA_RE.fullmatch(model):
        raise ValueError(
            "model must be a pinned full Astra model ID (e.g. gpt-6.3-astra, gpt-6.2-astra); "
            "aliases and non-Astra models are refused by the Codex reviewer helper"
        )

    for name in ("generation", "brief_revision"):
        if type(record[name]) is not int or record[name] < 1:
            raise ValueError(f"{name} must be a positive integer")

    action = record["action"]
    if action not in ("start", "resume", "fork"):
        raise ValueError("action must be start, resume, or fork")

    effort = record["effort"]
    if effort not in EFFORTS:
        raise ValueError("effort must be medium, high, xhigh, or max (default reviewer rung is medium; high for silent-failure/plan critique)")
    user_approved_max = validate_bool(record, "user_approved_max", False)
    if effort == "max" and not user_approved_max:
        raise ValueError("effort 'max' is user-gated: set user_approved_max: true only after user approval")
    if effort != "max" and "user_approved_max" in record and user_approved_max:
        raise ValueError("user_approved_max applies only when effort is 'max'")

    if record["permission_mode"] != "read-only":
        raise ValueError(
            "Codex reviewer helper enforces permission_mode: 'read-only'; "
            "write and bypass modes are refused"
        )

    thread_id = record.get("thread_id")
    if action == "start":
        if thread_id is not None:
            raise ValueError("start cannot have a thread_id")
    elif not isinstance(thread_id, str) or not UUID_RE.fullmatch(thread_id):
        raise ValueError("resume/fork requires an exact thread_id UUID")

    web_search = record.get("web_search", "disabled")
    if web_search not in WEB_SEARCH_MODES:
        raise ValueError(f"web_search must be one of {', '.join(WEB_SEARCH_MODES)}")
    if purpose == "frontier-sweep" and web_search != "live":
        raise ValueError("purpose 'frontier-sweep' requires web_search: 'live'")

    skip_git = validate_bool(record, "skip_git_repo_check", False)
    # Default True so ~/.codex/config.toml memories and desktop notify hooks never leak into headless reviews.
    ignore_user_config = validate_bool(record, "ignore_user_config", True)
    # Default True on fresh read-only starts so ~/.codex/sessions/ does not accumulate one-shot rollouts;
    # artifact_dir already captures events.jsonl and last.md. Pass ephemeral: false to keep a resumable rollout.
    ephemeral = validate_bool(record, "ephemeral", action == "start")

    workspace = absolute_path(record["workspace"], "workspace")
    brief = absolute_path(record["brief"], "brief")
    artifacts = absolute_path(record["artifact_dir"], "artifact_dir")
    if not workspace.is_dir():
        raise ValueError(f"workspace is missing: {workspace}")
    if not brief.is_file() or not brief.read_text(encoding="utf-8").strip():
        raise ValueError(f"brief is missing or empty: {brief}")
    if brief.name.endswith(".run.json") or (
        record_path is not None and brief == Path(record_path).resolve()
    ):
        raise ValueError(f"brief points to a run.json record instead of a brief file: {brief}")

    allow_extra_review_round = validate_bool(record, "allow_extra_review_round", False)
    if purpose == "review":
        if record["generation"] >= 3 and not allow_extra_review_round:
            raise ValueError(
                "review round cap reached (generation >= 3): ground remaining fixes in reproducible "
                "tests/Lead diff inspection, or set allow_extra_review_round: true after an explicit user ruling"
            )
        if record["generation"] < 3 and allow_extra_review_round:
            raise ValueError("allow_extra_review_round applies only when generation >= 3")
    elif allow_extra_review_round:
        raise ValueError("allow_extra_review_round applies only when purpose is 'review'")

    images = []
    if "images" in record:
        raw_images = record["images"]
        if not isinstance(raw_images, list) or not all(isinstance(p, str) for p in raw_images):
            raise ValueError("images must be a list of absolute existing image file paths")
        for idx, item in enumerate(raw_images):
            img_path = absolute_path(item, f"images[{idx}]")
            if not img_path.is_file():
                raise ValueError(f"images[{idx}] is missing: {img_path}")
            images.append(img_path)

    schema_path = None
    if "output_schema" in record:
        schema_path = absolute_path(record["output_schema"], "output_schema")
        if not schema_path.is_file():
            raise ValueError(f"output_schema is missing: {schema_path}")

    prefix = f"{task}.g{record['generation']}"
    paths = {
        name: str(artifacts / f"{prefix}.{suffix}")
        for name, suffix in (
            ("dispatch", "dispatch.json"),
            ("events", "events.jsonl"),
            ("stderr", "stderr"),
            ("last_message", "last.md"),
            ("report", "report.md"),
        )
    }
    for path in paths.values():
        if os.path.lexists(path):
            raise ValueError(f"artifact already exists; advance generation: {path}")

    argv = ["codex", "exec"]
    if action != "start":
        argv.append(action)
    else:
        # Dedicated flags on fresh local `codex exec` (0.179.0 rejects --no-subagents on resume/fork).
        argv += ["-s", "read-only", "--no-subagents"]
    # Ignore execpolicy .rules so broad `allow` entries cannot run bare commands outside read-only.
    argv.append("--ignore-rules")
    if ignore_user_config:
        argv.append("--ignore-user-config")
    if ephemeral:
        argv.append("--ephemeral")
    # Pass approval_policy="never" inside `exec` (top-level `-a never` does not propagate to `exec` in 0.179.0).
    argv += [
        "-m", model,
        "-c", 'approval_policy="never"',
        "-c", f'model_reasoning_effort="{effort}"',
        "-c", f'web_search="{web_search}"',
    ]
    if action != "start":
        argv += ["-c", 'sandbox_mode="read-only"']
    if skip_git:
        argv.append("--skip-git-repo-check")
    for img_path in images:
        argv += ["-i", str(img_path)]
    if schema_path is not None:
        argv += ["--output-schema", str(schema_path)]
    argv += ["--json", "--output-last-message", paths["last_message"]]
    if action != "start":
        argv.append(thread_id)
    argv.append("-")

    return workspace, brief, artifacts, paths, argv


SEARCH_MISS_BINS = frozenset({"rg", "grep", "egrep", "fgrep", "diff"})
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HARD_SHELL_ERRORS = (
    "command not found",
    "operation not permitted",
    "permission denied",
    "no such file or directory",
)


def _strip_shell_wrapper(command):
    """Unwrap `/bin/zsh -lc '...'` / `/bin/bash -lc '...'` / `sh -c '...'` wrappers."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return command
    if len(tokens) >= 3 and Path(tokens[0]).name in ("sh", "bash", "zsh", "dash"):
        if tokens[1] in ("-c", "-lc", "-cl"):
            return tokens[2]
        if tokens[1] in ("-l", "--login") and len(tokens) >= 4 and tokens[2] == "-c":
            return tokens[3]
    return command


def _split_shell_segments(cmd):
    """Split a shell command string on unquoted `;`, `&&`, `||`, `|`, and newlines."""
    segments = []
    cur = []
    in_single = False
    in_double = False
    escape = False
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if escape:
            cur.append(ch)
            escape = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            cur.append(ch)
            escape = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            cur.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            cur.append(ch)
            i += 1
            continue
        if not in_single and not in_double:
            if ch in (";", "\n"):
                seg = "".join(cur).strip()
                if seg:
                    segments.append(seg)
                cur = []
                i += 1
                continue
            if cmd[i : i + 2] in ("&&", "||"):
                seg = "".join(cur).strip()
                if seg:
                    segments.append(seg)
                cur = []
                i += 2
                continue
            if ch == "|":
                seg = "".join(cur).strip()
                if seg:
                    segments.append(seg)
                cur = []
                i += 1
                continue
        cur.append(ch)
        i += 1
    seg = "".join(cur).strip()
    if seg:
        segments.append(seg)
    return segments


def _segment_executable(segment):
    """Return (bin_name, next_arg) for a shell command segment, skipping env assignments."""
    try:
        tokens = shlex.split(segment)
    except ValueError:
        tokens = segment.split()
    idx = 0
    while idx < len(tokens) and ENV_ASSIGN_RE.match(tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return "", ""
    exe = Path(tokens[idx]).name
    nxt = tokens[idx + 1] if idx + 1 < len(tokens) else ""
    return exe, nxt


def is_benign_search_miss(command, exit_code, aggregated_output=""):
    """True when exit_code == 1 is a standard no-match / diff-found exit from rg/grep/diff."""
    if exit_code != 1 or not isinstance(command, str) or not command.strip():
        return False
    out_lower = (aggregated_output or "").lower()
    # Keep real shell/permission errors as command_failures even if rg/grep was the target command.
    if len(out_lower) < 400 and any(err in out_lower for err in HARD_SHELL_ERRORS):
        return False
    inner = _strip_shell_wrapper(command.strip())
    segments = _split_shell_segments(inner)
    if not segments:
        return False
    exe, nxt = _segment_executable(segments[-1])
    if exe in SEARCH_MISS_BINS:
        return True
    if exe == "git" and nxt in ("grep", "diff"):
        return True
    # Also handle `rg ... | head -N` / `tail -N` or `... && rg ... && true` (where `true` cannot exit 1).
    if exe in ("head", "tail", "true", ":") and len(segments) >= 2:
        prev_exe, prev_nxt = _segment_executable(segments[-2])
        if prev_exe in SEARCH_MISS_BINS or (prev_exe == "git" and prev_nxt in ("grep", "diff")):
            return True
    return False


def extract_status_line(text):
    if not text:
        return None
    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if stripped:
            return stripped if STATUS_RE.match(stripped) else None
    return None


def parse_events_file(events_path):
    path = Path(events_path).resolve()
    if not path.is_file():
        return {
            "events": str(path),
            "complete": False,
            "error": f"events file missing: {path}",
        }

    name = path.name
    if name.endswith(".events.jsonl"):
        last_path = path.with_name(name[: -len(".events.jsonl")] + ".last.md")
    else:
        last_path = path.with_suffix(".last.md")

    thread_id = None
    turn_completed = False
    turn_failed = False
    usage = None
    errors = []
    warnings = []
    parse_errors = 0
    total_lines = 0
    command_failures = 0
    search_misses = 0
    web_search_count = 0
    subagent_calls = 0

    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        total_lines += 1
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            parse_errors += 1
            continue
        if not isinstance(event, dict):
            continue
        etype = event.get("type")
        if etype == "thread.started" and thread_id is None:
            thread_id = event.get("thread_id")
        elif etype == "turn.completed":
            turn_completed = True
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
        elif etype == "turn.failed":
            turn_failed = True
            err = event.get("error")
            if err:
                errors.append(err.get("message", str(err)) if isinstance(err, dict) else str(err))
        elif etype == "error":
            msg = event.get("message") or str(event)
            if event.get("severity") == "warning":
                warnings.append(msg)
            else:
                errors.append(msg)
        elif etype == "item.completed":
            item = event.get("item")
            if isinstance(item, dict):
                itype = item.get("type")
                if itype == "command_execution":
                    rc = item.get("exit_code")
                    if isinstance(rc, int) and rc != 0:
                        if is_benign_search_miss(
                            item.get("command", ""),
                            rc,
                            item.get("aggregated_output", ""),
                        ):
                            search_misses += 1
                        else:
                            command_failures += 1
                elif itype == "web_search":
                    web_search_count += 1
                elif itype == "error":
                    msg = item.get("message") or str(item)
                    if item.get("severity") == "warning":
                        warnings.append(msg)
                    else:
                        errors.append(msg)
                elif itype in ("collab_tool_call", "subagent_call", "agent_call"):
                    subagent_calls += 1
                elif itype == "tool_call":
                    tname = str(item.get("name") or item.get("tool_name") or "").lower()
                    if any(tok in tname for tok in ("spawn_agent", "subagent", "collab")):
                        subagent_calls += 1

    last_exists = last_path.is_file()
    last_text = last_path.read_text(encoding="utf-8", errors="replace") if last_exists else ""
    last_chars = len(last_text.strip())
    # Codex 0.171+/0.172 leaves a 0-byte .last.md on SIGINT stop: require non-empty content AND turn.completed.
    complete = bool(turn_completed and not turn_failed and last_chars > 0)
    status_line = extract_status_line(last_text) if complete else None
    audit_issues = []
    if subagent_calls > 0:
        audit_issues.append(f"read-only Codex leg spawned {subagent_calls} subagent/collab call(s)")
    audit_ok = bool(complete and not audit_issues)

    summary = {
        "events": str(path),
        "lines": total_lines,
        "parse_errors": parse_errors,
        "thread_id": thread_id,
        "observed_model": "unknown",   # codex exec JSONL does not emit applied model/effort; verify from rollout if needed
        "observed_effort": "unknown",
        "turn_completed": turn_completed,
        "turn_failed": turn_failed,
        "last_message": str(last_path) if last_exists else None,
        "last_message_chars": last_chars,
        "complete": complete,
        "audit_ok": audit_ok,
        "audit_issues": audit_issues,
        "status_line": status_line,
        "command_failures": command_failures,
        "search_misses": search_misses,
        "web_search_count": web_search_count,
        "subagent_calls": subagent_calls,
        "usage": usage,
        "warnings": warnings,
        "errors": errors,
    }
    if not complete:
        if turn_failed:
            summary["error"] = "turn.failed event emitted"
        elif not turn_completed:
            summary["error"] = "no turn.completed event in stream (interrupted or incomplete)"
        else:
            summary["error"] = "last.md is missing or empty"
    return summary


def cmd_dispatch(record_path):
    record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    workspace, brief, artifacts, paths, argv = prepare(record, record_path=record_path)
    executable = find_codex_binary()
    artifacts.mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ)
    scrubbed_env_count = scrub_sensitive_env(child_env)

    with open(paths["dispatch"], "x", encoding="utf-8") as output:
        json.dump(
            {
                "prepared_at": datetime.now(timezone.utc).isoformat(),
                "record": str(Path(record_path).resolve()),
                "requested": record,
                "workspace": str(workspace),
                "brief_sha256": hashlib.sha256(brief.read_bytes()).hexdigest(),
                "argv": argv,
                "executable": executable,
                "pid": os.getpid(),
                "artifacts": paths,
                "scrubbed_env_count": scrubbed_env_count,
                "runtime_model": None,
                "runtime_effort": None,
                "note": "Prepared read-only Codex dispatch only; runtime settings unknown until observed.",
            },
            output,
            indent=2,
        )
        output.write("\n")

    print(
        json.dumps(
            {
                "dispatch": paths["dispatch"],
                "pid": os.getpid(),
                "events": paths["events"],
                "last_message": paths["last_message"],
                "stderr": paths["stderr"],
            }
        ),
        flush=True,
    )

    with brief.open("rb") as prompt, open(paths["events"], "xb") as events, open(paths["stderr"], "xb") as errors:
        os.dup2(prompt.fileno(), 0)
        os.dup2(events.fileno(), 1)
        os.dup2(errors.fileno(), 2)
    os.chdir(workspace)
    os.execve(executable, argv, child_env)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "paths",
        type=Path,
        nargs="*",
        help="JSON generation record (launch mode), or one or more events.jsonl files (with --parse)",
    )
    parser.add_argument(
        "--parse",
        action="store_true",
        help="parse one or more Codex JSONL event logs (positional paths) into compact JSON summaries",
    )
    args = parser.parse_args()

    if args.parse:
        if not args.paths:
            parser.error("--parse requires at least one events.jsonl path")
        summaries = [parse_events_file(item) for item in args.paths]
        output = summaries[0] if len(summaries) == 1 else summaries
        print(json.dumps(output, indent=2))
        ok = all(item.get("complete") and item.get("audit_ok") is not False for item in summaries)
        sys.exit(0 if ok else 1)

    if len(args.paths) != 1:
        parser.error("provide exactly one JSON generation record or --parse <events.jsonl...>")

    cmd_dispatch(args.paths[0])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"dispatch_codex: {error}", file=sys.stderr)
        sys.exit(2)
