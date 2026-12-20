#!/usr/bin/env python3
"""Atomic, compaction-safe manifest manager for gravity-orchestrator.

Maintains `<scratchpad>/manifest.json` as the single source of truth (preserving all prior tasks
and monotonically guarding `repair_count` / `rejected_reviews_since_clean`) and deterministically
renders `<scratchpad>/manifest.md` plus plain-text cross-session `Resume pointers:`.

Modes:
  manifest.py init <scratchpad> [--session ID] [--review-policy default] [--delegation-policy default]
  manifest.py upsert <scratchpad> --task TASK_ID (--json '{...}' | --file patch.json) [--allow-reset-counters]
  manifest.py upsert-batch <scratchpad> (--json '[...]' | --file batch.json) [--allow-reset-counters]
  manifest.py sync-wave <scratchpad> (--file wave.json | --json '{...}') [--thread SLUG] [--topology TOPO]
  manifest.py decision <scratchpad> --thread SLUG --text "1-line decision"
  manifest.py pending <scratchpad> --id PD-1 --thread SLUG --status open|resolved --summary "..."
                      [--options-json '[...]'] [--recommendation "..."]
  manifest.py render <scratchpad>
  manifest.py show <scratchpad>
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys


PROTECTED_COUNTERS = ("repair_count", "rejected_reviews_since_clean")
VALID_ATTENTION = ("working", "needs-you", "done", "archived")


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def manifest_paths(scratchpad):
    root = Path(scratchpad).expanduser().resolve()
    return root, root / "manifest.json", root / "manifest.md"


def load_manifest(scratchpad, create_if_missing=False):
    root, jpath, _ = manifest_paths(scratchpad)
    if not jpath.is_file():
        if not create_if_missing:
            raise ValueError(f"manifest.json missing: {jpath} (run `manifest.py init` first)")
        return {
            "schema_version": 2,
            "session_id": None,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "review_policy": "default",
            "delegation_policy": "default",
            "tasks": {},
            "decisions": [],
            "pending_decisions": [],
        }
    data = json.loads(jpath.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"manifest.json must be a JSON object: {jpath}")
    # Normalize legacy list-shaped tasks if encountered.
    raw_tasks = data.get("tasks", {})
    if isinstance(raw_tasks, list):
        norm = {}
        for item in raw_tasks:
            if isinstance(item, dict) and item.get("task"):
                norm[str(item["task"])] = item
        data["tasks"] = norm
    elif not isinstance(raw_tasks, dict):
        data["tasks"] = {}
    if not isinstance(data.get("decisions"), list):
        data["decisions"] = []
    if not isinstance(data.get("pending_decisions"), list):
        data["pending_decisions"] = []
    return data


def compute_triage(doc):
    tasks = list(doc.get("tasks", {}).values())
    open_pending = [p for p in doc.get("pending_decisions", []) if p.get("status") == "open"]

    # Group by thread name (falling back to task ID) and take highest-priority attention per thread.
    prio = {"needs-you": 0, "working": 1, "done": 2, "archived": 3}
    thread_state = {}
    for task in tasks:
        if not isinstance(task, dict):
            continue
        thread = task.get("thread") or task.get("task") or "default"
        att = task.get("attention", "working")
        if att not in prio:
            att = "working"
        if thread not in thread_state or prio[att] < prio[thread_state[thread]]:
            thread_state[thread] = att
    for pd in open_pending:
        thread = pd.get("thread") or "general"
        thread_state[thread] = "needs-you"

    active_threads = {k: v for k, v in thread_state.items() if v != "archived"}
    needs_you = sum(1 for v in active_threads.values() if v == "needs-you")
    done = sum(1 for v in active_threads.values() if v == "done")
    working = sum(1 for v in active_threads.values() if v == "working")
    total = len(active_threads)
    triage_line = f"{total} threads · {needs_you} need you · {done} done · {working} working"
    return {
        "triage_line": triage_line,
        "threads_total": total,
        "needs_you": needs_you,
        "done": done,
        "working": working,
        "open_pending": open_pending,
    }


def collect_resume_pointers(scratchpad, doc):
    root, jpath, mpath = manifest_paths(scratchpad)
    threads_dir = root / "threads"
    thread_files = sorted(str(p) for p in threads_dir.glob("*.md")) if threads_dir.is_dir() else []
    worktrees = []
    seen_wt = set()
    for task in doc.get("tasks", {}).values():
        if not isinstance(task, dict):
            continue
        wt = task.get("workspace")
        if isinstance(wt, str) and wt and wt not in seen_wt and task.get("attention") != "archived":
            seen_wt.add(wt)
            worktrees.append(wt)
    lines = [
        f"scratchpad: {root}",
        f"manifest_json: {jpath}",
        f"manifest_md: {mpath}",
    ]
    if thread_files:
        lines.append(f"threads: {', '.join(thread_files)}")
    if worktrees:
        lines.append(f"worktrees: {', '.join(worktrees)}")
    return lines


def render_markdown(scratchpad, doc):
    triage = compute_triage(doc)
    lines = [
        "# Gravity Orchestrator Manifest",
        "",
        f"**Status:** `{triage['triage_line']}`  ",
        f"**Updated:** {doc.get('updated_at', 'unknown')} · "
        f"**Review policy:** `{doc.get('review_policy', 'default')}` · "
        f"**Delegation policy:** `{doc.get('delegation_policy', 'default')}`",
        "",
    ]

    open_pending = triage["open_pending"]
    if open_pending:
        lines.append("## Needs You (Pending Decisions)")
        lines.append("")
        for pd in open_pending:
            rec = f" · Rec: {pd['recommendation']}" if pd.get("recommendation") else ""
            lines.append(f"- **{pd.get('id', '?')}** (`{pd.get('thread', 'general')}`): {pd.get('summary', '')}{rec}")
            for idx, opt in enumerate(pd.get("options") or [], start=1):
                lines.append(f"  {idx}. {opt}")
        lines.append("")

    lines.append("## Tasks")
    lines.append("")
    tasks = list(doc.get("tasks", {}).values())
    if not tasks:
        lines.append("_No tasks recorded yet._")
    else:
        lines.append("| Task | Thread | Attention | Topology | Surface | Gen | Model / Effort | State | Acceptance | Next | R/Rej |")
        lines.append("|---|---|---|---|---|---:|---|---|---|---|---|")
        for t in tasks:
            if not isinstance(t, dict):
                continue
            r_cnt = t.get("repair_count", 0)
            rej_cnt = t.get("rejected_reviews_since_clean", 0)
            model_eff = t.get("requested_model_effort") or t.get("model") or "-"
            row = [
                str(t.get("task", "")),
                str(t.get("thread") or "-"),
                str(t.get("attention") or "working"),
                str(t.get("topology") or "flat"),
                str(t.get("surface") or "-"),
                str(t.get("generation") or 1),
                str(model_eff).replace("|", "/"),
                str(t.get("turn_state") or "-"),
                str(t.get("acceptance") or "pending"),
                str(t.get("next_action") or "-"),
                f"{r_cnt}/{rej_cnt}",
            ]
            lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    decisions = doc.get("decisions", [])
    if decisions:
        lines.append("## Autonomous Decisions Ledger")
        lines.append("")
        for item in decisions:
            if isinstance(item, dict):
                lines.append(f"- `{item.get('ts', '')}` (`{item.get('thread', 'general')}`): {item.get('decision', '')}")
            else:
                lines.append(f"- {item}")
        lines.append("")

    lines.append("## Resume Pointers (Plain Text)")
    lines.append("")
    lines.append("```text")
    lines.extend(collect_resume_pointers(scratchpad, doc))
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def save_and_render(scratchpad, doc):
    _, jpath, mpath = manifest_paths(scratchpad)
    doc["updated_at"] = now_iso()
    atomic_write_text(jpath, json.dumps(doc, indent=2) + "\n")
    md = render_markdown(scratchpad, doc)
    atomic_write_text(mpath, md)
    return jpath, mpath


def cmd_init(args):
    doc = load_manifest(args.scratchpad, create_if_missing=True)
    if args.session:
        doc["session_id"] = args.session
    if args.review_policy:
        doc["review_policy"] = args.review_policy
    if args.delegation_policy:
        doc["delegation_policy"] = args.delegation_policy
    jpath, mpath = save_and_render(args.scratchpad, doc)
    print(json.dumps({"manifest_json": str(jpath), "manifest_md": str(mpath), **compute_triage(doc)}, indent=2))


def load_json_arg(raw_json, file_path, flag_label):
    if raw_json and file_path:
        raise ValueError(f"pass only one of --json or --file for {flag_label}")
    if raw_json:
        return json.loads(raw_json)
    if file_path:
        if str(file_path) == "-":
            return json.loads(sys.stdin.read())
        return json.loads(Path(file_path).read_text(encoding="utf-8"))
    raise ValueError(f"{flag_label} requires --json or --file")


def validate_and_merge_task(tasks_map, patch, task_id=None, allow_reset_counters=False):
    if not isinstance(patch, dict):
        raise ValueError("task patch must be a JSON object")
    resolved_id = task_id or patch.get("task")
    if not isinstance(resolved_id, str) or not resolved_id.strip():
        raise ValueError("task ID required via --task or patch['task']")
    resolved_id = resolved_id.strip()

    if "attention" in patch and patch["attention"] not in VALID_ATTENTION:
        raise ValueError(f"attention must be one of {', '.join(VALID_ATTENTION)}")

    existing = tasks_map.get(resolved_id, {"task": resolved_id})
    if not isinstance(existing, dict):
        existing = {"task": resolved_id}

    for counter in PROTECTED_COUNTERS:
        if counter in patch:
            new_val = patch[counter]
            if type(new_val) is not int or new_val < 0:
                raise ValueError(f"{counter} must be a non-negative integer")
            old_val = existing.get(counter, 0)
            if isinstance(old_val, int) and new_val < old_val and not allow_reset_counters:
                raise ValueError(
                    f"refusing to decrement {counter} on {resolved_id} ({old_val} -> {new_val}); "
                    "pass --allow-reset-counters only on an explicit clean-review reset"
                )

    ts = now_iso()
    merged = {**existing, **patch, "task": resolved_id, "updated_at": ts}
    merged.setdefault("started_at", ts)
    return resolved_id, merged


def cmd_upsert(args):
    doc = load_manifest(args.scratchpad, create_if_missing=True)
    patch = load_json_arg(args.json, args.file, "upsert")
    task_id, merged = validate_and_merge_task(
        doc["tasks"], patch, task_id=args.task, allow_reset_counters=args.allow_reset_counters
    )
    doc["tasks"][task_id] = merged

    jpath, mpath = save_and_render(args.scratchpad, doc)
    print(json.dumps({
        "task": task_id,
        "manifest_json": str(jpath),
        "manifest_md": str(mpath),
        "triage_line": compute_triage(doc)["triage_line"],
    }, indent=2))


def cmd_upsert_batch(args):
    doc = load_manifest(args.scratchpad, create_if_missing=True)
    raw = load_json_arg(args.json, args.file, "upsert-batch")
    items = []
    if isinstance(raw, list):
        for patch in raw:
            items.append((None, patch))
    elif isinstance(raw, dict):
        for tid, patch in raw.items():
            items.append((str(tid), patch))
    else:
        raise ValueError("upsert-batch payload must be a JSON list of task objects or a dict of task_id -> object")
    if not items:
        raise ValueError("upsert-batch payload must contain at least one task")

    # Validate every entry against a staged copy so batch updates remain atomic.
    staged = dict(doc["tasks"])
    updated_ids = []
    for tid, patch in items:
        resolved_id, merged = validate_and_merge_task(
            staged, patch, task_id=tid, allow_reset_counters=args.allow_reset_counters
        )
        staged[resolved_id] = merged
        updated_ids.append(resolved_id)

    doc["tasks"] = staged
    jpath, mpath = save_and_render(args.scratchpad, doc)
    print(json.dumps({
        "updated_tasks": updated_ids,
        "count": len(updated_ids),
        "manifest_json": str(jpath),
        "manifest_md": str(mpath),
        "triage_line": compute_triage(doc)["triage_line"],
    }, indent=2))


def infer_surface(runner, model):
    m = (model or "").lower()
    if runner == "claude" or m.startswith("claude-"):
        if "fable" in m:
            return "claude-fable"
        if "opus" in m:
            return "claude-opus"
        return "claude"
    if runner == "codex" or m.startswith("gpt-"):
        if "sol" in m:
            return "codex-sol"
        return "codex-astra"
    return runner or "-"


def cmd_sync_wave(args):
    doc = load_manifest(args.scratchpad, create_if_missing=True)
    report = load_json_arg(args.json, args.file, "sync-wave")
    if not isinstance(report, dict) or not isinstance(report.get("legs"), list) or not report["legs"]:
        raise ValueError("sync-wave payload must be a dispatch_wave JSON report with a non-empty 'legs' list")

    staged = dict(doc["tasks"])
    updated_ids = []
    for leg in report["legs"]:
        if not isinstance(leg, dict):
            raise ValueError("each entry in legs must be a JSON object")
        task_id = leg.get("task")
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("wave leg missing string 'task'")
        summary = leg.get("summary") if isinstance(leg.get("summary"), dict) else {}
        runner = leg.get("runner") or ""

        rec_doc = {}
        rec_path = leg.get("record")
        if isinstance(rec_path, str) and Path(rec_path).is_file():
            try:
                parsed_rec = json.loads(Path(rec_path).read_text(encoding="utf-8"))
                if isinstance(parsed_rec, dict):
                    rec_doc = parsed_rec
            except (OSError, json.JSONDecodeError):
                rec_doc = {}

        model = rec_doc.get("model") or summary.get("observed_model") or ""
        effort = rec_doc.get("effort") or ""
        complete = bool(summary.get("complete"))
        audit_ok = summary.get("audit_ok")
        status_line = summary.get("status_line") or ""
        ok = leg.get("returncode") == 0 and complete and audit_ok is not False

        if summary.get("auth_error"):
            turn_state = "auth_error"
            attention = "needs-you"
            next_action = "claude auth login"
        elif summary.get("rate_limited"):
            turn_state = "rate_limited"
            attention = "working"
            next_action = "failover or wait cooldown"
        elif summary.get("network_error"):
            turn_state = "network_error"
            attention = "working"
            next_action = "retry fresh"
        elif ok:
            turn_state = "done"
            if status_line.startswith(("ESCALATE:", "BLOCKED:")):
                attention = "needs-you"
                next_action = status_line[:80]
            else:
                attention = "working"
                next_action = "verify/integrate"
        else:
            turn_state = "failed"
            attention = "working"
            next_action = (summary.get("error") or "inspect/repair")[:80]

        patch = {
            "task": task_id,
            "surface": infer_surface(runner, model),
            "turn_state": turn_state,
            "attention": attention,
            "next_action": next_action,
        }
        if isinstance(leg.get("generation"), int):
            patch["generation"] = leg["generation"]
        if args.thread:
            patch["thread"] = args.thread
        if args.topology:
            patch["topology"] = args.topology
        if model and effort:
            patch["requested_model_effort"] = f"{model} ({effort})"
        elif model:
            patch["requested_model_effort"] = model
        if isinstance(rec_doc.get("workspace"), str):
            patch["workspace"] = rec_doc["workspace"]
        if status_line:
            patch["status_line"] = status_line

        resolved_id, merged = validate_and_merge_task(staged, patch, task_id=task_id)
        staged[resolved_id] = merged
        updated_ids.append(resolved_id)

    doc["tasks"] = staged
    jpath, mpath = save_and_render(args.scratchpad, doc)
    print(json.dumps({
        "updated_tasks": updated_ids,
        "count": len(updated_ids),
        "wave_ok": bool(report.get("wave_ok")),
        "manifest_json": str(jpath),
        "manifest_md": str(mpath),
        "triage_line": compute_triage(doc)["triage_line"],
    }, indent=2))


def cmd_decision(args):
    doc = load_manifest(args.scratchpad, create_if_missing=True)
    entry = {"ts": now_iso(), "thread": args.thread, "decision": args.text.strip()}
    if not entry["decision"]:
        raise ValueError("--text must be non-empty")
    doc["decisions"].append(entry)
    jpath, mpath = save_and_render(args.scratchpad, doc)
    print(json.dumps({"recorded": entry, "total_decisions": len(doc["decisions"]), "manifest_md": str(mpath)}, indent=2))


def cmd_pending(args):
    doc = load_manifest(args.scratchpad, create_if_missing=True)
    options = None
    if args.options_json is not None:
        options = json.loads(args.options_json)
        if not isinstance(options, list) or len(options) > 3:
            raise ValueError("--options-json must be a JSON list of at most 3 options")

    existing = next((p for p in doc["pending_decisions"] if isinstance(p, dict) and p.get("id") == args.id), None)
    if existing is None:
        existing = {"id": args.id, "created_at": now_iso()}
        doc["pending_decisions"].append(existing)
    existing["thread"] = args.thread
    existing["status"] = args.status
    if args.summary is not None:
        existing["summary"] = args.summary
    if options is not None:
        existing["options"] = options
    if args.recommendation is not None:
        existing["recommendation"] = args.recommendation
    existing["updated_at"] = now_iso()

    jpath, mpath = save_and_render(args.scratchpad, doc)
    print(json.dumps({
        "pending_id": args.id,
        "status": args.status,
        "triage_line": compute_triage(doc)["triage_line"],
        "manifest_md": str(mpath),
    }, indent=2))


def cmd_render(args):
    doc = load_manifest(args.scratchpad, create_if_missing=False)
    _, _, mpath = manifest_paths(args.scratchpad)
    atomic_write_text(mpath, render_markdown(args.scratchpad, doc))
    print(json.dumps({"manifest_md": str(mpath), "triage_line": compute_triage(doc)["triage_line"]}, indent=2))


def cmd_show(args):
    doc = load_manifest(args.scratchpad, create_if_missing=False)
    triage = compute_triage(doc)
    active_tasks = [
        {
            "task": t.get("task"),
            "thread": t.get("thread"),
            "attention": t.get("attention"),
            "generation": t.get("generation"),
            "turn_state": t.get("turn_state"),
            "acceptance": t.get("acceptance"),
            "next_action": t.get("next_action"),
            "repair_count": t.get("repair_count", 0),
            "rejected_reviews_since_clean": t.get("rejected_reviews_since_clean", 0),
            "handle": t.get("handle"),
            "workspace": t.get("workspace"),
        }
        for t in doc.get("tasks", {}).values()
        if isinstance(t, dict) and t.get("attention") != "archived"
    ]
    print(json.dumps({
        "triage_line": triage["triage_line"],
        "review_policy": doc.get("review_policy", "default"),
        "delegation_policy": doc.get("delegation_policy", "default"),
        "open_pending_decisions": triage["open_pending"],
        "active_tasks": active_tasks,
        "decisions_count": len(doc.get("decisions", [])),
        "resume_pointers": collect_resume_pointers(args.scratchpad, doc),
    }, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="initialize manifest.json and manifest.md")
    p_init.add_argument("scratchpad", type=Path)
    p_init.add_argument("--session", default=None)
    p_init.add_argument("--review-policy", default=None)
    p_init.add_argument("--delegation-policy", default=None)
    p_init.set_defaults(func=cmd_init)

    p_up = sub.add_parser("upsert", help="merge fields into one task without touching other tasks")
    p_up.add_argument("scratchpad", type=Path)
    p_up.add_argument("--task", default=None)
    p_up.add_argument("--json", default=None)
    p_up.add_argument("--file", default=None)
    p_up.add_argument("--allow-reset-counters", action="store_true")
    p_up.set_defaults(func=cmd_upsert)

    p_ub = sub.add_parser("upsert-batch", help="atomically merge a JSON list or dict of task patches in one call")
    p_ub.add_argument("scratchpad", type=Path)
    p_ub.add_argument("--json", default=None)
    p_ub.add_argument("--file", default=None)
    p_ub.add_argument("--allow-reset-counters", action="store_true")
    p_ub.set_defaults(func=cmd_upsert_batch)

    p_sw = sub.add_parser("sync-wave", help="ingest a dispatch_wave.py JSON report into manifest.json in one call")
    p_sw.add_argument("scratchpad", type=Path)
    p_sw.add_argument("--json", default=None)
    p_sw.add_argument("--file", default=None)
    p_sw.add_argument("--thread", default=None)
    p_sw.add_argument("--topology", default="plan-then-wave")
    p_sw.set_defaults(func=cmd_sync_wave)

    p_dec = sub.add_parser("decision", help="append a 1-line autonomous decision to decisions[]")
    p_dec.add_argument("scratchpad", type=Path)
    p_dec.add_argument("--thread", required=True)
    p_dec.add_argument("--text", required=True)
    p_dec.set_defaults(func=cmd_decision)

    p_pd = sub.add_parser("pending", help="create or update a pending Needs-You decision")
    p_pd.add_argument("scratchpad", type=Path)
    p_pd.add_argument("--id", required=True)
    p_pd.add_argument("--thread", required=True)
    p_pd.add_argument("--status", choices=("open", "resolved"), required=True)
    p_pd.add_argument("--summary", default=None)
    p_pd.add_argument("--options-json", default=None)
    p_pd.add_argument("--recommendation", default=None)
    p_pd.set_defaults(func=cmd_pending)

    p_ren = sub.add_parser("render", help="re-render manifest.md from manifest.json")
    p_ren.add_argument("scratchpad", type=Path)
    p_ren.set_defaults(func=cmd_render)

    p_show = sub.add_parser("show", help="print compact triage, active tasks, and resume pointers")
    p_show.add_argument("scratchpad", type=Path)
    p_show.set_defaults(func=cmd_show)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"manifest: {error}", file=sys.stderr)
        sys.exit(2)
