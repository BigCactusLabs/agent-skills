#!/usr/bin/env python3
"""Deterministic quiet wave runner for gravity-orchestrator (Plan-then-Wave and parallel review waves).

Runs 1..6 pinned headless Claude/Codex `.run.json` records in parallel up to `--max-concurrency`
(capped at 3), waits for all legs behind ONE wake-up to the Lead, forwards SIGINT/SIGTERM cleanly to
active children, parses every leg (`--write-last` on Claude), and prints one compact JSON summary.

Exit codes:
  0  Every leg exited 0, completed cleanly (`complete: true`), and passed audit (`audit_ok` != False).
  1  At least one leg failed, was interrupted, or failed audit.
  2  Validation, concurrency, or pre-launch cooldown error (no legs launched).
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import dispatch_claude
import dispatch_codex


MAX_WAVE_LEGS = 6
MAX_HEADLESS_CONCURRENCY = 3


def classify_runner(record):
    if not isinstance(record, dict):
        raise ValueError("generation record must be a JSON object")
    model = record.get("model")
    if not isinstance(model, str) or not model:
        raise ValueError("record missing string 'model'")
    if model.startswith("claude-"):
        return "claude"
    if model.startswith("gpt-"):
        return "codex"
    raise ValueError(f"unsupported model family for dispatch_wave: {model!r} (expected claude-* or gpt-*)")


def prevalidate_wave(record_paths, ignore_cooldown=False):
    """Fail closed before launching ANY leg if any record is invalid, overlaps artifacts, or hits cooldown."""
    if not record_paths:
        raise ValueError("provide 1 to 6 .run.json records")
    if len(record_paths) > MAX_WAVE_LEGS:
        raise ValueError(f"wave capped at {MAX_WAVE_LEGS} legs (got {len(record_paths)})")

    specs = []
    seen_dispatch_paths = set()
    has_claude = False

    for raw_path in record_paths:
        rpath = Path(raw_path).resolve()
        if not rpath.is_file():
            raise ValueError(f"run record missing: {rpath}")
        record = json.loads(rpath.read_text(encoding="utf-8"))
        runner = classify_runner(record)
        if runner == "claude":
            has_claude = True
            _, _, _, paths, _, _, _ = dispatch_claude.prepare(record, record_path=rpath)
        else:
            _, _, _, paths, _ = dispatch_codex.prepare(record, record_path=rpath)
        dpath = paths["dispatch"]
        if dpath in seen_dispatch_paths:
            raise ValueError(f"duplicate task/generation artifact target inside wave: {dpath}")
        seen_dispatch_paths.add(dpath)
        specs.append({
            "record_path": rpath,
            "runner": runner,
            "task": record["task"],
            "generation": record["generation"],
            "model": record["model"],
            "effort": record["effort"],
            "events": paths["events"],
            "dispatch": dpath,
        })

    if has_claude and not ignore_cooldown and not os.environ.get("GRAVITY_ORCH_IGNORE_COOLDOWN"):
        for spec in specs:
            if spec["runner"] != "claude":
                continue
            active = dispatch_claude.read_active_cooldown(model=spec["model"])
            if active is not None:
                scope = active.get("scope", "all")
                scope_note = f" ({scope})" if scope != "all" else ""
                raise ValueError(
                    f"active Claude{scope_note} rate-limit cooldown until {active.get('resets_at')} "
                    f"({active.get('message', 'rate limited')}); pass --ignore-cooldown to override"
                )

    if has_claude:
        auth_ok, auth_err = dispatch_claude.check_claude_auth()
        if not auth_ok:
            raise ValueError(auth_err)

    return specs


def run_single_leg(
    spec,
    active_procs,
    proc_lock,
    stop_event,
    claude_auth_failed,
    blocked_claude_scopes,
    ignore_cooldown=False,
    cleanup_temps=False,
):
    if stop_event.is_set():
        return {
            "record": str(spec["record_path"]),
            "runner": spec["runner"],
            "task": spec["task"],
            "generation": spec["generation"],
            "returncode": 130,
            "receipt": None,
            "summary": {"complete": False, "error": "wave stopped before leg launch"},
        }
    if spec["runner"] == "claude" and claude_auth_failed.is_set():
        return {
            "record": str(spec["record_path"]),
            "runner": spec["runner"],
            "task": spec["task"],
            "generation": spec["generation"],
            "returncode": 1,
            "receipt": None,
            "summary": {
                "complete": False,
                "auth_error": True,
                "audit_ok": False,
                "error": "skipped: earlier Claude leg failed authentication (OAuth/session expired)",
            },
        }
    if spec["runner"] == "claude":
        fam = dispatch_claude.claude_model_family(spec["model"])
        with proc_lock:
            hit_scope = "all" if "all" in blocked_claude_scopes else (fam if fam in blocked_claude_scopes else None)
        if hit_scope is not None:
            return {
                "record": str(spec["record_path"]),
                "runner": spec["runner"],
                "task": spec["task"],
                "generation": spec["generation"],
                "returncode": 1,
                "receipt": None,
                "summary": {
                    "complete": False,
                    "rate_limited": True,
                    "rate_limit_scope": hit_scope,
                    "audit_ok": False,
                    "error": f"skipped: earlier Claude leg hit rate limit (scope={hit_scope})",
                },
            }

    child_env = None
    if spec["runner"] == "claude":
        cmd = [sys.executable, str(SCRIPT_DIR / "dispatch_claude.py")]
        if ignore_cooldown:
            cmd.append("--ignore-cooldown")
        cmd.append(str(spec["record_path"]))
        # prevalidate_wave() already verified local Claude auth once for the whole wave.
        child_env = {**os.environ, "GRAVITY_ORCH_SKIP_AUTH_CHECK": "1"}
    else:
        cmd = [sys.executable, str(SCRIPT_DIR / "dispatch_codex.py"), str(spec["record_path"])]

    proc = subprocess.Popen(
        cmd,
        env=child_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    with proc_lock:
        active_procs.add(proc)
    try:
        stdout, stderr = proc.communicate()
    finally:
        with proc_lock:
            active_procs.discard(proc)

    receipt = None
    out_text = (stdout or "").strip()
    if out_text:
        try:
            receipt = json.loads(out_text.splitlines()[0])
        except json.JSONDecodeError:
            receipt = {"raw_stdout": out_text[:300]}

    if spec["runner"] == "claude":
        summary = dispatch_claude.parse_events_file(
            spec["events"],
            write_last=True,
            cleanup_temps=cleanup_temps,
        )
        if summary.get("auth_error"):
            claude_auth_failed.set()
        if summary.get("rate_limited"):
            scope = summary.get("rate_limit_scope") or "all"
            with proc_lock:
                blocked_claude_scopes.add(scope)
    else:
        summary = dispatch_codex.parse_events_file(spec["events"])

    result = {
        "record": str(spec["record_path"]),
        "runner": spec["runner"],
        "task": spec["task"],
        "generation": spec["generation"],
        "returncode": proc.returncode,
        "receipt": receipt,
        "summary": summary,
    }
    if stderr and stderr.strip():
        result["launcher_stderr"] = stderr.strip()[:400]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "records",
        type=Path,
        nargs="+",
        help="1..6 .run.json records to run in one parallel wave",
    )
    parser.add_argument(
        "--max-concurrency",
        type=int,
        default=MAX_HEADLESS_CONCURRENCY,
        help=f"maximum concurrent headless processes (1..{MAX_HEADLESS_CONCURRENCY}, default {MAX_HEADLESS_CONCURRENCY})",
    )
    parser.add_argument(
        "--cleanup-temps",
        action="store_true",
        help="clean up per-generation Claude TMPDIR/cache dirs after each leg finishes",
    )
    parser.add_argument(
        "--ignore-cooldown",
        action="store_true",
        help="pass --ignore-cooldown to Claude legs",
    )
    args = parser.parse_args()

    if args.max_concurrency < 1 or args.max_concurrency > MAX_HEADLESS_CONCURRENCY:
        raise ValueError(f"--max-concurrency must be between 1 and {MAX_HEADLESS_CONCURRENCY}")

    specs = prevalidate_wave(args.records, ignore_cooldown=args.ignore_cooldown)

    active_procs = set()
    proc_lock = threading.Lock()
    stop_event = threading.Event()
    claude_auth_failed = threading.Event()
    blocked_claude_scopes = set()

    def forward_stop(signum, _frame):
        stop_event.set()
        with proc_lock:
            for proc in list(active_procs):
                try:
                    proc.send_signal(signal.SIGINT)
                except OSError:
                    pass

    prev_int = signal.signal(signal.SIGINT, forward_stop)
    prev_term = signal.signal(signal.SIGTERM, forward_stop)
    results_by_idx = {}
    try:
        workers = min(args.max_concurrency, len(specs))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_map = {
                pool.submit(
                    run_single_leg,
                    spec,
                    active_procs,
                    proc_lock,
                    stop_event,
                    claude_auth_failed,
                    blocked_claude_scopes,
                    args.ignore_cooldown,
                    args.cleanup_temps,
                ): idx
                for idx, spec in enumerate(specs)
            }
            for fut in as_completed(fut_map):
                results_by_idx[fut_map[fut]] = fut.result()
    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)

    ordered = [results_by_idx[i] for i in range(len(specs))]

    def leg_ok(item):
        s = item.get("summary") or {}
        return item.get("returncode") == 0 and bool(s.get("complete")) and s.get("audit_ok") is not False

    completed_count = sum(1 for item in ordered if leg_ok(item))
    wave_ok = completed_count == len(ordered) and not stop_event.is_set()
    report = {
        "wave_ok": wave_ok,
        "interrupted": stop_event.is_set(),
        "total": len(ordered),
        "completed": completed_count,
        "failed": len(ordered) - completed_count,
        "legs": ordered,
    }
    if claude_auth_failed.is_set():
        report["claude_auth_error"] = True
    if blocked_claude_scopes:
        report["claude_rate_limited"] = True
        report["claude_rate_limit_scopes"] = sorted(blocked_claude_scopes)
    print(json.dumps(report, indent=2))
    sys.exit(0 if wave_ok else 1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"dispatch_wave: {error}", file=sys.stderr)
        sys.exit(2)
