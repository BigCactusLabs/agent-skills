#!/usr/bin/env python3
"""Pin a restricted/sandboxed headless Claude start/resume/fork from one generation record,
inspect stream-json outputs, and verify linked worktree git integrity.

Modes:
  dispatch_claude.py [--ignore-cooldown] <run.json>
      Validate a generation record, check any active rate-limit cooldown, write an exclusive
      dispatch marker (and sandbox settings for workspace-write legs with Bash), print a single
      JSON launch receipt, and os.execv into `claude -p` with stdin from the brief file and
      stdout/stderr to fresh artifacts.

  dispatch_claude.py --parse <events.jsonl> [<events.jsonl> ...] [--write-last] [--cleanup-temps]
      Summarize one or more stream-json event logs (resolved model, session_id, tools,
      permission denials, terminal result, rate-limit info, status line), write `<prefix>.last.md`
      from a clean terminal result, record cross-session 429 cooldowns, and optionally clean up
      finished per-generation temp/cache directories.

  dispatch_claude.py --check-worktree <worktree-root> [--ignore-build-checkouts]
      Verify a linked git worktree's gitdir/commondir/nested-repo integrity before running
      any git command inside it. Exit 0 when clean, 1 with reasons otherwise.

  dispatch_claude.py --cleanup <dispatch.json> [<dispatch.json> ...]
      Remove per-generation TMPDIR and cache directories recorded in finished dispatch.json files.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time


REQUIRED = {
    "task", "generation", "brief_revision", "action", "workspace", "brief",
    "artifact_dir", "model", "effort", "permission_mode",
}
OPTIONAL = {
    "session_id", "user_approved_max", "allow_extra_review_round",
    "write_mode", "allow_bash", "allow_git_commit", "allow_local_binding",
    "allow_local_ports", "allowed_domains", "deny_read", "additional_dirs",
    "json_schema", "max_budget_usd", "require_worktree", "allow_subagents",
    "subagent_model", "forward_subagent_text", "session_name",
    "no_session_persistence",
}

EFFORTS = ("low", "medium", "high", "xhigh", "max")
PERMISSION_MODES = ("read-only", "workspace-write")
WRITE_MODES = ("auto", "acceptEdits")
READ_ONLY_TOOLS = "Read,Grep,Glob"
WRITE_FILE_TOOLS = "Read,Edit,Write,Grep,Glob"
WRITE_BASH_TOOLS = "Read,Edit,Write,Grep,Glob,Bash"

# Full explicit Claude model IDs only (blocks moving aliases like "opus"/"fable"/"sonnet" and bans Haiku).
PINNED_MODEL_RE = re.compile(r"^claude-(?!.*haiku)[a-z0-9]+-[0-9][a-z0-9.-]*$")
TASK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SESSION_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
STATUS_RE = re.compile(r"^(DONE|BLOCKED:\s*.+|ESCALATE:\s*.+|CHECKPOINT:\s*.+)$")

# Redirect package caches for write workers into a private per-generation cache root,
# never the user's ~/.cache, preventing cache poisoning across workers or host processes.
WORKER_CACHES = {
    "UV_CACHE_DIR": "uv",
    "npm_config_cache": "npm",
    "PIP_CACHE_DIR": "pip",
    "XDG_CACHE_HOME": "xdg",
}

DENY_READ_DEFAULTS = [
    "~/.ssh", "~/.aws", "~/.gnupg", "~/.netrc", "~/.config/gh", "~/.kube", "~/.docker/config.json",
]

# Scrub credential/token/agent-socket/host-metadata env vars inherited from the launching shell before execve.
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


def is_same_or_descendant(candidate, root):
    """True when candidate is root or sits inside root, compared by inode when existing."""
    try:
        cand_resolved = candidate.resolve()
        root_resolved = root.resolve()
    except OSError:
        return False
    if cand_resolved.exists() and root_resolved.exists():
        for ancestor in (cand_resolved, *cand_resolved.parents):
            try:
                if os.path.samefile(ancestor, root_resolved):
                    return True
            except OSError:
                continue
        return False
    try:
        cand_resolved.relative_to(root_resolved)
        return True
    except ValueError:
        return False


def lead_temp_root(workspace):
    """Return the lead's temp root, refusing any temp root inside the workspace or a git repo."""
    base = Path(tempfile.gettempdir()).resolve()
    if any(os.path.samefile(p, workspace) for p in (base, *base.parents)):
        raise ValueError(f"temp root is inside the workspace: {base}")
    repo = next((p for p in (base, *base.parents) if (p / ".git").exists()), None)
    if repo is not None:
        raise ValueError(f"temp root is inside the git repository {repo}: {base}")
    return base


def linked_worktree_info(workspace):
    """Inspect workspace for a linked git worktree layout without spawning git.

    Returns (top, gitdir, common, commit_roots) when workspace is inside a standard linked
    worktree created by `git worktree add`, else None.
    """
    top = next((p for p in (workspace, *workspace.parents) if os.path.lexists(p / ".git")), None)
    if top is None:
        return None
    pointer_file = top / ".git"
    if pointer_file.is_symlink() or not pointer_file.is_file():
        return None
    pointer = pointer_file.read_text(encoding="utf-8", errors="replace").strip()
    if not pointer.startswith("gitdir:"):
        return None
    gitdir = (top / pointer[len("gitdir:"):].strip()).resolve()
    if gitdir.parent.name != "worktrees":
        return None
    commondir = gitdir / "commondir"
    if commondir.is_symlink() or not commondir.is_file():
        return None
    common = (gitdir / commondir.read_text(encoding="utf-8", errors="replace").strip()).resolve()
    commit_roots = [gitdir, *(common / name for name in ("objects", "refs", "logs") if (common / name).is_dir())]
    return top, gitdir, common, commit_roots


def claude_model_family(model):
    """Extract Claude model family (e.g. 'opus', 'fable', 'sonnet') from a pinned model ID."""
    if not isinstance(model, str):
        return "all"
    m = re.match(r"^claude-([a-z0-9]+)-", model.strip().lower())
    return m.group(1) if m else "all"


def cooldown_file_path():
    """Return path to the shared cross-session Claude 429 cooldown marker."""
    override = os.environ.get("GRAVITY_ORCH_COOLDOWN_FILE")
    if override:
        return Path(override).expanduser().resolve()
    return Path(tempfile.gettempdir()).resolve() / "gravity-orch-claude-cooldown.json"


def read_active_cooldown(now=None, model=None):
    """Return active cooldown dict for all Claude models or the requested model family, else None."""
    now = time.time() if now is None else now
    cpath = cooldown_file_path()
    if not cpath.is_file():
        return None
    try:
        data = json.loads(cpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None

    scopes = data.get("scopes") if isinstance(data.get("scopes"), dict) else {}
    all_entry = scopes.get("all")
    if isinstance(all_entry, dict):
        r = all_entry.get("resets_at_epoch")
        if isinstance(r, (int, float)) and r > now:
            return all_entry

    # Legacy single-entry format (no scopes dict or global top-level marker)
    if data.get("scope", "all") == "all":
        resets_at = data.get("resets_at_epoch")
        if isinstance(resets_at, (int, float)) and resets_at > now:
            return data

    if model:
        fam = claude_model_family(model)
        fam_entry = scopes.get(fam)
        if isinstance(fam_entry, dict):
            r = fam_entry.get("resets_at_epoch")
            if isinstance(r, (int, float)) and r > now:
                return fam_entry
    return None


def write_cooldown(resets_at_epoch, message, source_events, scope="all"):
    """Persist a cross-session Claude rate-limit cooldown marker atomically; supports per-model scopes."""
    now = time.time()
    if not isinstance(resets_at_epoch, (int, float)) or resets_at_epoch <= now:
        return None
    cpath = cooldown_file_path()
    entry = {
        "scope": scope,
        "resets_at_epoch": resets_at_epoch,
        "resets_at": datetime.fromtimestamp(resets_at_epoch, timezone.utc).isoformat(),
        "message": message,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "source_events": str(source_events),
    }
    scopes = {}
    if cpath.is_file():
        try:
            existing = json.loads(cpath.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                raw_scopes = existing.get("scopes")
                if isinstance(raw_scopes, dict):
                    for k, v in raw_scopes.items():
                        if isinstance(v, dict) and isinstance(v.get("resets_at_epoch"), (int, float)) and v["resets_at_epoch"] > now:
                            scopes[k] = v
                elif existing.get("scope", "all") == "all" and isinstance(existing.get("resets_at_epoch"), (int, float)) and existing["resets_at_epoch"] > now:
                    scopes["all"] = {
                        "scope": "all",
                        "resets_at_epoch": existing["resets_at_epoch"],
                        "resets_at": existing.get("resets_at"),
                        "message": existing.get("message"),
                        "recorded_at": existing.get("recorded_at"),
                        "source_events": existing.get("source_events"),
                    }
        except (OSError, json.JSONDecodeError):
            pass
    scopes[scope] = entry

    payload = {"scopes": scopes}
    if "all" in scopes:
        payload.update(scopes["all"])
    else:
        payload["scope"] = scope
        payload["recorded_at"] = entry["recorded_at"]
    try:
        cpath.parent.mkdir(parents=True, exist_ok=True)
        tmp = cpath.with_name(f".{cpath.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, cpath)
        return str(cpath)
    except OSError:
        return None


def is_build_checkout_path(path, root):
    """True when path sits under a known SwiftPM/Xcode dependency checkout directory."""
    try:
        parts = Path(path).resolve().relative_to(root.resolve()).parts
    except ValueError:
        return False
    for idx in range(len(parts) - 1):
        parent_name, child_name = parts[idx], parts[idx + 1]
        if child_name == "checkouts" and (
            parent_name == ".build"
            or parent_name.startswith(".build-")
            or parent_name == "SourcePackages"
        ):
            return True
    return False


def pid_alive(pid):
    """Best-effort check whether a local PID is still alive."""
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def cleanup_dispatch_temps(dispatch_path):
    """Remove per-generation gravity-orch/gravity-cache temp dirs recorded in a finished dispatch.json."""
    dpath = Path(dispatch_path).resolve()
    if not dpath.is_file():
        return {"dispatch": str(dpath), "cleaned": [], "skipped": [f"missing: {dpath}"]}
    try:
        doc = json.loads(dpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"dispatch": str(dpath), "cleaned": [], "skipped": [f"unreadable: {exc}"]}
    if not isinstance(doc, dict):
        return {"dispatch": str(dpath), "cleaned": [], "skipped": ["invalid dispatch.json"]}

    pid = doc.get("pid")
    if pid_alive(pid):
        return {"dispatch": str(dpath), "cleaned": [], "skipped": [f"pid {pid} still running"]}

    cleaned = []
    skipped = []
    for key, prefixes in (("tmpdir", ("gravity-orch-", "neon-orch-")), ("cache_root", ("gravity-cache-", "neon-cache-"))):
        raw = doc.get(key)
        if not isinstance(raw, str) or not raw:
            continue
        target = Path(raw).resolve()
        if not target.name.startswith(prefixes):
            skipped.append(f"refused non-prefixed {key}: {target}")
            continue
        if any((p / ".git").exists() for p in (target, *target.parents)):
            skipped.append(f"refused git-repo path {key}: {target}")
            continue
        if target.is_dir():
            try:
                shutil.rmtree(target)
                cleaned.append(str(target))
            except OSError as exc:
                skipped.append(f"failed removing {target}: {exc}")
    return {"dispatch": str(dpath), "cleaned": cleaned, "skipped": skipped}


def check_worktree(top, ignore_build_checkouts=False):
    """Reasons not to run git in a linked worktree after a write worker used it; empty when clean.

    Verifies that a worker with write access did not tamper with `.git` pointers, `commondir`,
    `gitdir`, `config`, active `config.worktree`, or plant a nested `.git` repository that could
    trigger arbitrary config/hook execution when the lead runs git in that directory.
    """
    pointer_file = top / ".git"
    if not os.path.lexists(pointer_file):
        raise ValueError(f"no .git in {top}: pass the worktree root, not a path inside it")
    problems = []

    def unlisted(error):
        problems.append(f"inspect: cannot list {error.filename}: nothing inside it was checked")

    for folder, folders, _ in os.walk(top, onerror=unlisted):
        descend = []
        for name in folders:
            path = os.path.join(folder, name)
            if Path(folder) == top and os.path.samefile(path, pointer_file):
                continue
            if os.path.lexists(os.path.join(path, ".git")):
                if is_build_checkout_path(path, top):
                    if not ignore_build_checkouts:
                        problems.append(
                            f"inspect (build-checkout): dependency repository at {path} "
                            "(if created by a host SwiftPM/Xcode build, re-run with --ignore-build-checkouts)"
                        )
                else:
                    problems.append(
                        f"inspect: repository inside the worktree at {path}: git run there, or at the "
                        "root once it is staged, loads a config the worker could write"
                    )
            else:
                descend.append(name)
        folders[:] = descend
    if len(problems) > 10:
        problems[10:] = [f"inspect: {len(problems) - 10} more repositories inside the worktree"]

    outer = next((p for p in top.parents if os.path.lexists(p / ".git")), None)
    if outer is not None and (pointer_file.is_dir() or (outer / ".git").is_file()):
        problems.append(
            f"inspect: {top} sits inside the tree at {outer}: if that is the worker's worktree, "
            "check that root, and run no git here"
        )
    if pointer_file.is_dir():
        if not problems:
            print(f"note: {top} is not a linked worktree; only repositories inside it were looked for")
        return problems

    pointer = pointer_file.read_text(encoding="utf-8", errors="replace").strip()
    if pointer_file.is_symlink() or not pointer.startswith("gitdir:"):
        return [f"tampered: {pointer_file} is not a gitdir pointer", *problems]
    gitdir = (top / pointer[len("gitdir:"):].strip()).resolve()
    commondir = gitdir / "commondir"
    if gitdir.parent.name != "worktrees":
        return [
            *([f"inspect: {commondir} exists outside a worktrees/ directory"] if commondir.exists() else []),
            *problems,
        ]
    common = gitdir.parent.parent
    if common.parent.name == "worktrees" or os.path.lexists(common / "commondir"):
        problems.append(f"tampered: {gitdir} sits inside another worktree's gitdir, which a worker can write")
    if commondir.is_symlink() or not commondir.is_file():
        problems.append(
            f"tampered: {commondir} is missing or not a regular file: git would read its config from {gitdir}"
        )
    elif commondir.read_bytes() not in (b"../..\n", b"../.."):
        problems.append(
            f"tampered: {commondir} holds {commondir.read_bytes()[:200]!r}, not the '../..' that git "
            f"writes: git would read its config from somewhere other than {common}"
        )
    if os.path.lexists(gitdir / "config"):
        problems.append(f"tampered: {gitdir / 'config'} exists; git never writes a config in a worktree's gitdir")
    back = gitdir / "gitdir"
    target = gitdir / back.read_text(encoding="utf-8", errors="replace").rstrip("\r\n") if back.is_file() else None
    if target is None or not target.exists() or not os.path.samefile(target, pointer_file):
        problems.append(f"tampered: {back} does not point back at {pointer_file}")
    config = common / "config"
    if (
        os.path.lexists(gitdir / "config.worktree")
        and config.is_file()
        and "worktreeconfig" in config.read_text(encoding="utf-8", errors="replace").lower()
    ):
        problems.append(
            f"inspect: {gitdir / 'config.worktree'} is loaded by git (extensions.worktreeConfig) and the "
            "worker could write it: read it before running git here"
        )
    return sorted(problems, key=lambda reason: not reason.startswith("tampered:"))


AUTH_ERROR_PHRASES = (
    "failed to authenticate",
    "oauth session expired",
    "invalid authentication credentials",
    "authentication_error",
    "not logged in",
    "please run /login",
)

NETWORK_ERROR_PHRASES = (
    "enotfound",
    "econnreset",
    "etimedout",
    "econnrefused",
    "connection dropped",
    "can't reach the api server",
    "network error",
)


def find_cc_writes_dirs(top):
    """Return non-symlink `.claude/.cc-writes` directories anywhere under `top` (excluding `.git`)."""
    found = []
    for folder, folders, _ in os.walk(top):
        folders[:] = [f for f in folders if f != ".git"]
        if Path(folder).name == ".claude" and ".cc-writes" in folders:
            claude_dir = Path(folder)
            cc_dir = claude_dir / ".cc-writes"
            if not claude_dir.is_symlink() and not cc_dir.is_symlink() and cc_dir.is_dir():
                found.append(cc_dir)
                folders.remove(".cc-writes")
    return sorted(found)


def clean_cc_writes_dirs(top):
    """Remove untracked `.claude/.cc-writes` residue (and empty parent `.claude/` dirs) under `top`."""
    cleaned = []
    for cc_dir in find_cc_writes_dirs(top):
        try:
            shutil.rmtree(cc_dir)
            cleaned.append(str(cc_dir.relative_to(top)))
            parent = cc_dir.parent
            if parent.is_dir() and not parent.is_symlink() and not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            continue
    return cleaned


def check_brief_main_checkout_refs(brief_text, workspace, main_checkout):
    """Return a warning list when a linked-worktree write brief references the lead's main checkout path."""
    if not brief_text or main_checkout is None:
        return []
    main_str = str(main_checkout)
    if str(workspace) == main_str:
        return []
    pattern = re.compile(re.escape(main_str) + r"(?=/|$|[^A-Za-z0-9._-])")
    if pattern.search(brief_text):
        return [
            f"brief references main checkout path ({main_str}) inside linked-worktree write leg "
            f"({workspace}); --restricted denies Read/Glob outside the worktree unless inlined or mounted"
        ]
    return []


def parse_iso_epoch(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def check_claude_auth(executable=None, now=None):
    """Best-effort local OAuth/login check via `claude auth status --json` (~60ms, no network).

    Returns (True, None) when authenticated or when the binary does not expose `auth status` JSON.
    Returns (False, reason) when explicitly logged out or when `loginExpiresAt` is in the past.
    """
    if os.environ.get("GRAVITY_ORCH_SKIP_AUTH_CHECK"):
        return True, None
    exe = executable or find_claude_binary()
    try:
        proc = subprocess.run(
            [exe, "auth", "status", "--json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return True, None

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    data = None
    if stdout:
        try:
            parsed = json.loads(stdout)
            if isinstance(parsed, dict):
                data = parsed
        except json.JSONDecodeError:
            data = None

    if data is not None and "loggedIn" in data:
        if data.get("loggedIn") is False:
            return False, "Claude CLI is not logged in (`claude auth status`: loggedIn=false); run `claude auth login`"
        expires_at = data.get("loginExpiresAt")
        expires_epoch = parse_iso_epoch(expires_at)
        now_ts = time.time() if now is None else now
        if expires_epoch is not None and expires_epoch <= now_ts:
            return False, f"Claude OAuth login expired at {expires_at}; run `claude auth login`"
        return True, None

    combined = f"{stdout}\n{stderr}".lower()
    if proc.returncode != 0 and any(phrase in combined for phrase in AUTH_ERROR_PHRASES):
        detail = (stderr or stdout)[:200]
        return False, f"Claude auth check failed ({detail}); run `claude auth login`"
    return True, None


def find_claude_binary():
    """Locate the claude binary on PATH, falling back to ~/.local/bin/claude."""
    found = shutil.which("claude")
    if found:
        return found
    if not os.environ.get("GRAVITY_ORCH_NO_FALLBACK_CLAUDE"):
        fallback = Path.home() / ".local" / "bin" / "claude"
        if fallback.is_file() and os.access(fallback, os.X_OK):
            return str(fallback)
    raise ValueError("claude binary not found on PATH or at ~/.local/bin/claude")


def validate_bool(record, key, default):
    if key not in record:
        return default
    if type(record[key]) is not bool:
        raise ValueError(f"{key} must be a boolean")
    return record[key]


def prepare(record, record_path=None):
    """Validate record and compute paths, argv, optional sandbox settings, and env."""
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

    model = record["model"]
    if not isinstance(model, str) or not PINNED_MODEL_RE.fullmatch(model):
        raise ValueError(
            "model must be a pinned full Claude model ID (e.g. claude-opus-5-5, claude-fable-5-2); "
            "aliases and Haiku are refused"
        )

    for name in ("generation", "brief_revision"):
        if type(record[name]) is not int or record[name] < 1:
            raise ValueError(f"{name} must be a positive integer")

    action = record["action"]
    if action not in ("start", "resume", "fork"):
        raise ValueError("action must be start, resume, or fork")

    effort = record["effort"]
    if effort not in EFFORTS:
        raise ValueError("effort must be low, medium, high, xhigh, or max (ultra/minimal/persistent are refused)")
    user_approved_max = validate_bool(record, "user_approved_max", False)
    if effort == "max" and not user_approved_max:
        raise ValueError("effort 'max' is user-gated: set user_approved_max: true only after user approval")
    if effort != "max" and "user_approved_max" in record and user_approved_max:
        raise ValueError("user_approved_max applies only when effort is 'max'")

    perm_mode = record["permission_mode"]
    if perm_mode not in PERMISSION_MODES:
        raise ValueError(
            "permission_mode must be read-only or workspace-write; bypassPermissions is refused"
        )

    session_id = record.get("session_id")
    if action == "start":
        if session_id is not None:
            raise ValueError("start cannot have a session_id")
    elif not isinstance(session_id, str) or not UUID_RE.fullmatch(session_id):
        raise ValueError("resume/fork requires an exact session_id UUID")

    # Reject write-only options on read-only runs so records stay unambiguous.
    write_only_keys = (
        "write_mode", "allow_bash", "allow_git_commit", "allow_local_binding",
        "allow_local_ports", "allowed_domains", "deny_read", "require_worktree",
    )
    if perm_mode == "read-only":
        present = [k for k in write_only_keys if k in record]
        if present:
            raise ValueError(f"fields only apply to workspace-write: {', '.join(present)}")
    elif "allow_extra_review_round" in record:
        raise ValueError("allow_extra_review_round applies only to read-only review/audit legs")

    allow_extra_review_round = validate_bool(record, "allow_extra_review_round", False)
    if perm_mode == "read-only":
        if record["generation"] >= 3 and not allow_extra_review_round:
            raise ValueError(
                "read-only review/audit round cap reached (generation >= 3): ground remaining fixes "
                "in reproducible tests/Lead diff inspection, or set allow_extra_review_round: true "
                "after an explicit user ruling"
            )
        if record["generation"] < 3 and allow_extra_review_round:
            raise ValueError("allow_extra_review_round applies only when generation >= 3")

    allow_subagents = validate_bool(record, "allow_subagents", False)
    subagent_model = record.get("subagent_model")
    if allow_subagents:
        if not isinstance(subagent_model, str) or not PINNED_MODEL_RE.fullmatch(subagent_model):
            raise ValueError(
                "allow_subagents requires subagent_model to be a pinned full Claude model ID "
                "(e.g. claude-opus-5-5); aliases and Haiku are refused"
            )
        forward_subagent_text = validate_bool(record, "forward_subagent_text", False)
    else:
        subagent_only = [k for k in ("subagent_model", "forward_subagent_text") if k in record]
        if subagent_only:
            raise ValueError(f"fields require allow_subagents: true: {', '.join(subagent_only)}")
        subagent_model = None
        forward_subagent_text = False

    session_name = None
    if "session_name" in record:
        raw_name = record["session_name"]
        if not isinstance(raw_name, str) or ".." in raw_name or not SESSION_NAME_RE.fullmatch(raw_name):
            raise ValueError(
                "session_name must match [A-Za-z0-9][A-Za-z0-9._:/-]{0,79} with no '..'"
            )
        session_name = raw_name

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

    wt_info = linked_worktree_info(workspace)
    main_checkout = wt_info[2].parent if (wt_info and wt_info[2].name == ".git") else None

    additional_dirs = []
    if "additional_dirs" in record:
        raw_dirs = record["additional_dirs"]
        if not isinstance(raw_dirs, list) or not all(isinstance(d, str) for d in raw_dirs):
            raise ValueError("additional_dirs must be a list of absolute directory paths")
        for idx, item in enumerate(raw_dirs):
            resolved = absolute_path(item, f"additional_dirs[{idx}]")
            if not resolved.is_dir():
                raise ValueError(f"additional_dirs[{idx}] is missing: {resolved}")
            if perm_mode == "workspace-write":
                if is_same_or_descendant(resolved, artifacts) or is_same_or_descendant(artifacts, resolved):
                    raise ValueError(
                        "workspace-write additional_dirs cannot overlap artifact_dir (prevents cross-generation overwrites)"
                    )
                if main_checkout is not None and (
                    is_same_or_descendant(resolved, main_checkout) or is_same_or_descendant(main_checkout, resolved)
                ):
                    raise ValueError(
                        "workspace-write additional_dirs cannot overlap the lead's main checkout"
                    )
            additional_dirs.append(resolved)

    json_schema_text = None
    if "json_schema" in record:
        schema_path = absolute_path(record["json_schema"], "json_schema")
        if not schema_path.is_file():
            raise ValueError(f"json_schema is missing: {schema_path}")
        try:
            parsed_schema = json.loads(schema_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"json_schema is invalid JSON: {exc}") from exc
        if not isinstance(parsed_schema, dict):
            raise ValueError("json_schema must contain a JSON object")
        json_schema_text = json.dumps(parsed_schema, separators=(",", ":"))

    max_budget = None
    if "max_budget_usd" in record:
        val = record["max_budget_usd"]
        if type(val) not in (int, float) or val <= 0:
            raise ValueError("max_budget_usd must be a positive number")
        max_budget = val

    # Default True on fresh single-leg read-only starts so ~/.claude/projects/ does not accumulate
    # one-shot review/plan sessions (artifact_dir already captures events.jsonl and last.md).
    # Keep persistence on by default for workspace-write, sub-orchestrators, named sessions, and resume/fork.
    default_no_persist = (
        perm_mode == "read-only"
        and action == "start"
        and not allow_subagents
        and session_name is None
    )
    no_session_persistence = validate_bool(record, "no_session_persistence", default_no_persist)

    write_mode = None
    allow_bash = False
    allow_git_commit = False
    allow_local_binding = False
    allow_local_ports = []
    allowed_domains = []
    deny_read = []
    if perm_mode == "workspace-write":
        require_worktree = validate_bool(record, "require_worktree", True)
        if require_worktree and wt_info is None:
            raise ValueError(
                f"workspace-write requires a linked git worktree (`git worktree add`), got: {workspace} "
                "(set require_worktree: false only for explicitly non-git targets)"
            )
        write_mode = record.get("write_mode", "auto")
        if write_mode not in WRITE_MODES:
            raise ValueError(f"write_mode must be one of {', '.join(WRITE_MODES)}")
        allow_bash = validate_bool(record, "allow_bash", True)
        allow_git_commit = validate_bool(record, "allow_git_commit", False)
        allow_local_binding = validate_bool(record, "allow_local_binding", False)
        if allow_git_commit and not allow_bash:
            raise ValueError("allow_git_commit requires allow_bash: true")
        if allow_local_binding and not allow_bash:
            raise ValueError("allow_local_binding requires allow_bash: true")
        if allow_git_commit and wt_info is None:
            raise ValueError("allow_git_commit requires a linked git worktree")
        if "allow_local_ports" in record:
            if not allow_bash:
                raise ValueError("allow_local_ports requires allow_bash: true")
            raw_ports = record["allow_local_ports"]
            if not isinstance(raw_ports, list) or not all(
                type(p) is int and 1 <= p <= 65535 for p in raw_ports
            ):
                raise ValueError("allow_local_ports must be a list of integer port numbers (1..65535)")
            allow_local_ports = raw_ports
        if "allowed_domains" in record:
            raw_domains = record["allowed_domains"]
            if not isinstance(raw_domains, list) or not all(
                isinstance(d, str) and d.strip() and not any(ch.isspace() for ch in d) for d in raw_domains
            ):
                raise ValueError("allowed_domains must be a list of non-empty domain strings")
            allowed_domains = raw_domains
        if "deny_read" in record:
            if not allow_bash:
                raise ValueError("deny_read requires allow_bash: true (file tools are already confined by --restricted)")
            raw_deny = record["deny_read"]
            if not isinstance(raw_deny, list) or not all(isinstance(p, str) for p in raw_deny):
                raise ValueError("deny_read must be a list of absolute paths")
            for idx, item in enumerate(raw_deny):
                deny_read.append(str(absolute_path(item, f"deny_read[{idx}]")))

    prefix = f"{task}.g{record['generation']}"
    suffixes = [
        ("dispatch", "dispatch.json"),
        ("events", "events.jsonl"),
        ("stderr", "stderr"),
        ("last_message", "last.md"),
        ("report", "report.md"),
    ]
    if perm_mode == "workspace-write" and allow_bash:
        suffixes.append(("settings", "settings.json"))
    paths = {name: str(artifacts / f"{prefix}.{suffix}") for name, suffix in suffixes}
    for path in paths.values():
        if os.path.lexists(path):
            raise ValueError(f"artifact already exists; advance generation: {path}")

    argv = [
        "claude",
        "-p",
        "--model", model,
        "--effort", effort,
        "--safe-mode",
        "--restricted",
        "--strict-mcp-config",
        "--disable-slash-commands",
    ]
    if perm_mode == "read-only":
        ro_tools = f"{READ_ONLY_TOOLS},Agent" if allow_subagents else READ_ONLY_TOOLS
        argv += [
            "--tools", ro_tools,
            "--allowedTools", ro_tools,
            "--permission-mode", "dontAsk",
            "--permission-prompts", "none",
        ]
    else:
        base_tools = WRITE_BASH_TOOLS if allow_bash else WRITE_FILE_TOOLS
        tools = f"{base_tools},Agent" if allow_subagents else base_tools
        allowed_tools = f"{WRITE_FILE_TOOLS},Agent" if allow_subagents else WRITE_FILE_TOOLS
        # Pre-allow file tools (already confined by --restricted) and Agent when opted in; Bash
        # is NEVER blindly pre-allowed so it must pass the OS sandbox (and `auto` classifier).
        argv += [
            "--tools", tools,
            "--allowedTools", allowed_tools,
            "--permission-mode", write_mode,
            "--permission-prompts", "none",
        ]
        if allow_bash:
            argv += ["--settings", paths["settings"]]

    argv += ["--output-format", "stream-json", "--verbose"]
    if no_session_persistence:
        argv += ["--no-session-persistence"]
    if forward_subagent_text:
        argv += ["--forward-subagent-text"]
    if session_name is not None:
        argv += ["-n", session_name]

    for extra_dir in additional_dirs:
        argv += ["--add-dir", str(extra_dir)]
    if json_schema_text is not None:
        argv += ["--json-schema", json_schema_text]
    if max_budget is not None:
        argv += ["--max-budget-usd", str(max_budget)]
    if action == "resume":
        argv += ["--resume", session_id]
    elif action == "fork":
        argv += ["--resume", session_id, "--fork-session"]

    sandbox_config = None
    if perm_mode == "workspace-write" and allow_bash:
        sandbox_config = {
            "write_mode": write_mode,
            "allow_git_commit": allow_git_commit,
            "allow_local_binding": allow_local_binding,
            "allow_local_ports": allow_local_ports,
            "allowed_domains": allowed_domains,
            "deny_read": deny_read,
            "git_commit_roots": [str(p) for p in wt_info[3]] if (allow_git_commit and wt_info) else [],
        }

    return workspace, brief, artifacts, paths, argv, sandbox_config, subagent_model


def build_sandbox_settings(workspace, tmpdir, cache_root, sandbox_config):
    allow_write = [str(workspace), str(tmpdir), str(cache_root), *sandbox_config["git_commit_roots"]]
    deny_read = list(dict.fromkeys([*DENY_READ_DEFAULTS, *sandbox_config.get("deny_read", [])]))
    network = {
        "allowedDomains": sandbox_config["allowed_domains"],
    }
    if sandbox_config.get("allow_local_binding"):
        network["allowLocalBinding"] = True
    if sandbox_config.get("allow_local_ports"):
        network["allowLocalPorts"] = sandbox_config["allow_local_ports"]
    return {
        "sandbox": {
            "enabled": True,
            "autoAllowBashIfSandboxed": sandbox_config["write_mode"] == "acceptEdits",
            "allowUnsandboxedCommands": False,
            "filesystem": {
                "allowWrite": allow_write,
                "denyRead": deny_read,
            },
            "network": network,
        }
    }


def extract_status_line(text):
    if not text:
        return None
    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if stripped:
            return stripped if STATUS_RE.match(stripped) else None
    return None


def parse_events_file(events_path, write_last=False, overwrite_last=False, cleanup_temps=False):
    path = Path(events_path).resolve()
    if not path.is_file():
        return {
            "events": str(path),
            "complete": False,
            "error": f"events file missing: {path}",
        }

    init_event = None
    result_event = None
    last_nonempty_success_result = None
    result_events_count = 0
    total_num_turns = 0
    total_duration_ms = 0
    all_denials = []
    parse_errors = 0
    total_lines = 0
    agent_task_ids = set()
    bash_task_ids = set()
    bash_tasks_started = 0
    bash_tasks_completed = 0
    subagent_tasks_started = 0
    subagent_tasks_completed = 0
    subagent_failed_count = 0
    max_spawn_depth = 0
    agent_model_overrides = []
    rate_limit_rejected = False
    rate_limit_resets_at_epoch = None
    rate_limit_status = None
    rate_limit_type = None
    five_hour_utilization = None
    seven_day_utilization = None
    five_hour_rejected = False
    seven_day_rejected = False
    usage_scopes_at_limit = {}
    auth_error_event = False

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
        if etype == "system":
            esub = event.get("subtype")
            if esub == "init" and init_event is None:
                init_event = event
            elif esub == "task_started":
                tid = event.get("task_id")
                if event.get("task_type") == "local_bash":
                    bash_tasks_started += 1
                    if isinstance(tid, str):
                        bash_task_ids.add(tid)
                else:
                    subagent_tasks_started += 1
                    if isinstance(tid, str):
                        agent_task_ids.add(tid)
                    depth = event.get("spawn_depth")
                    if isinstance(depth, int):
                        max_spawn_depth = max(max_spawn_depth, depth)
                    else:
                        max_spawn_depth = max(max_spawn_depth, 1)
            elif esub == "task_notification":
                tid = event.get("task_id")
                if isinstance(tid, str) and tid in bash_task_ids:
                    bash_tasks_completed += 1
                else:
                    subagent_tasks_completed += 1
                    tstatus = event.get("status")
                    if isinstance(tstatus, str) and tstatus != "completed":
                        subagent_failed_count += 1
        elif etype == "assistant":
            if event.get("error") == "authentication_failed":
                auth_error_event = True
            api_params = event.get("api_error_params")
            if isinstance(api_params, dict) and api_params.get("login_expired") is True:
                auth_error_event = True
            msg = event.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if isinstance(content, list):
                for block in content:
                    if (
                        isinstance(block, dict)
                        and block.get("type") == "tool_use"
                        and block.get("name") == "Agent"
                    ):
                        inp = block.get("input")
                        if isinstance(inp, dict):
                            passed_model = inp.get("model")
                            if isinstance(passed_model, str) and passed_model.strip():
                                agent_model_overrides.append(passed_model.strip())
        elif etype == "rate_limit_event":
            info = event.get("rate_limit_info")
            if isinstance(info, dict):
                rl_st = info.get("status")
                if isinstance(rl_st, str):
                    rate_limit_status = rl_st
                rl_type = info.get("rateLimitType")
                if isinstance(rl_type, str):
                    rate_limit_type = rl_type
                if rl_st == "rejected":
                    rate_limit_rejected = True
                    resets_at = info.get("resetsAt")
                    if isinstance(resets_at, (int, float)):
                        rate_limit_resets_at_epoch = resets_at
                windows = info.get("unifiedWindows")
                if isinstance(windows, dict):
                    fh = windows.get("five_hour")
                    if isinstance(fh, dict):
                        util = fh.get("utilization")
                        if isinstance(util, (int, float)):
                            five_hour_utilization = util
                        if fh.get("status") == "rejected":
                            five_hour_rejected = True
                    sd = windows.get("seven_day")
                    if isinstance(sd, dict):
                        util = sd.get("utilization")
                        if isinstance(util, (int, float)):
                            seven_day_utilization = util
                        if sd.get("status") == "rejected":
                            seven_day_rejected = True
                scopes_obj = info.get("usageScopes")
                if isinstance(scopes_obj, dict) and isinstance(scopes_obj.get("others"), dict):
                    for sid, sdata in scopes_obj["others"].items():
                        if not isinstance(sdata, dict):
                            continue
                        sutil = sdata.get("utilization")
                        if sdata.get("at_limit") is True or (isinstance(sutil, (int, float)) and sutil >= 0.95):
                            sreset = sdata.get("resets_at")
                            usage_scopes_at_limit[str(sid)] = {
                                "scope": str(sid),
                                "utilization": sutil,
                                "at_limit": bool(sdata.get("at_limit")),
                                "resets_at": (
                                    datetime.fromtimestamp(sreset, timezone.utc).isoformat()
                                    if isinstance(sreset, (int, float))
                                    else None
                                ),
                            }
        elif etype == "result":
            result_event = event
            result_events_count += 1
            if isinstance(event.get("num_turns"), int):
                total_num_turns += event["num_turns"]
            if isinstance(event.get("duration_ms"), (int, float)):
                total_duration_ms += event["duration_ms"]
            ev_denials = event.get("permission_denials")
            if isinstance(ev_denials, list):
                all_denials.extend(ev_denials)
            ev_text = event.get("result")
            if (
                not event.get("is_error")
                and event.get("subtype") == "success"
                and isinstance(ev_text, str)
                and ev_text.strip()
            ):
                last_nonempty_success_result = event

    session_id = (
        (result_event.get("session_id") if result_event else None)
        or (init_event.get("session_id") if init_event else None)
    )
    observed_model = init_event.get("model") if init_event else None
    model_usage = result_event.get("modelUsage") if result_event else None
    if not observed_model and isinstance(model_usage, dict) and model_usage:
        observed_model = next(iter(model_usage.keys()))

    # Claude Code 2.1.336+ emits a trailing 0-turn empty success result after async subagent
    # handbacks complete; recover the final non-empty success text ONLY in that exact case.
    result_text = result_event.get("result") if result_event else None
    if not isinstance(result_text, str):
        result_text = ""
    subtype = result_event.get("subtype") if result_event else None
    is_error = bool(result_event.get("is_error")) if result_event else True
    if (
        result_event is not None
        and not is_error
        and subtype == "success"
        and not result_text.strip()
        and result_event.get("num_turns") == 0
        and last_nonempty_success_result is not None
    ):
        result_text = last_nonempty_success_result["result"]

    api_error_status = result_event.get("api_error_status") if result_event else None
    result_text_lower = result_text.lower()
    rate_limited = bool(
        rate_limit_rejected
        or api_error_status == 429
        or (is_error and result_event and result_event.get("api_error_type") == "rate_limit_error")
        or (is_error and ("5-hour limit" in result_text_lower or "rate limit" in result_text_lower))
    )
    auth_error = bool(
        auth_error_event
        or api_error_status in (401, 403)
        or (is_error and result_event and result_event.get("api_error_type") == "authentication_error")
        or (is_error and any(phrase in result_text_lower for phrase in AUTH_ERROR_PHRASES))
    )
    network_error = bool(
        is_error
        and not rate_limited
        and not auth_error
        and any(phrase in result_text_lower for phrase in NETWORK_ERROR_PHRASES)
    )
    rate_limit_resets_at = (
        datetime.fromtimestamp(rate_limit_resets_at_epoch, timezone.utc).isoformat()
        if isinstance(rate_limit_resets_at_epoch, (int, float))
        else None
    )

    denials_count = len(all_denials)
    denial_tools = [
        item.get("tool_name", "unknown") if isinstance(item, dict) else str(item)
        for item in all_denials
    ]

    complete = bool(result_event is not None and not is_error and subtype == "success" and result_text.strip())
    status_line = extract_status_line(result_text) if complete else None

    last_path = None
    if write_last and complete:
        name = path.name
        if name.endswith(".events.jsonl"):
            target = path.with_name(name[: -len(".events.jsonl")] + ".last.md")
        else:
            target = path.with_suffix(".last.md")
        mode = "w" if overwrite_last else "x"
        try:
            with open(target, mode, encoding="utf-8") as handle:
                handle.write(result_text)
                if not result_text.endswith("\n"):
                    handle.write("\n")
            last_path = str(target)
        except FileExistsError:
            last_path = str(target)

    model_usage_keys = sorted(model_usage.keys()) if isinstance(model_usage, dict) else []

    # Mechanical pin & telemetry audit against sibling <prefix>.dispatch.json when available.
    dispatch_path = (
        path.with_name(path.name[: -len(".events.jsonl")] + ".dispatch.json")
        if path.name.endswith(".events.jsonl")
        else path.with_suffix(".dispatch.json")
    )
    expected_models = None
    unexpected_models = []
    audit_issues = []
    audit_warnings = []
    audit_ok = None
    req_model_for_scope = None
    if dispatch_path.is_file():
        try:
            dispatch_doc = json.loads(dispatch_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            audit_issues.append(f"unreadable sibling dispatch.json: {exc}")
            audit_ok = False
        else:
            req = dispatch_doc.get("requested") if isinstance(dispatch_doc, dict) else {}
            req_model = req.get("model") if isinstance(req, dict) else None
            req_model_for_scope = req_model
            sub_model = dispatch_doc.get("subagent_model") if isinstance(dispatch_doc, dict) else None
            allow_subs = bool(dispatch_doc.get("allow_subagents")) if isinstance(dispatch_doc, dict) else False
            expected_models = sorted({m for m in (req_model, sub_model) if isinstance(m, str)})
            unexpected_models = [m for m in model_usage_keys if m not in expected_models]
            if req_model and observed_model and observed_model != req_model:
                audit_issues.append(f"observed_model {observed_model!r} != requested {req_model!r}")
            if unexpected_models:
                audit_issues.append(f"unexpected models billed: {', '.join(unexpected_models)}")
            if not allow_subs and subagent_tasks_started > 0:
                audit_issues.append(f"subagents spawned ({subagent_tasks_started}) when allow_subagents is false")
            if allow_subs and complete and subagent_tasks_started == 0:
                audit_warnings.append("allow_subagents is true but 0 subagents were spawned (parent worked solo)")
            bad_overrides = [m for m in agent_model_overrides if m != sub_model]
            if bad_overrides:
                audit_issues.append(
                    f"Agent tool passed explicit model override ({', '.join(sorted(set(bad_overrides)))}); "
                    f"omit model so CLAUDE_CODE_SUBAGENT_MODEL ({sub_model}) applies"
                )
            if subagent_tasks_started != subagent_tasks_completed:
                audit_issues.append(
                    f"subagent task count mismatch (started={subagent_tasks_started}, completed={subagent_tasks_completed})"
                )
            if subagent_failed_count > 0:
                audit_issues.append(f"{subagent_failed_count} subagent task(s) ended non-completed")
            if max_spawn_depth > 1:
                audit_issues.append(f"subagent nesting exceeded depth cap (max_spawn_depth={max_spawn_depth} > 1)")
            req_perm = req.get("permission_mode") if isinstance(req, dict) else None
            req_bash = req.get("allow_bash", True) if isinstance(req, dict) else False
            if req_perm == "workspace-write" and req_bash and (init_event.get("sandbox_enabled") if init_event else None) is not True:
                audit_issues.append("expected observed_sandbox_enabled=true on workspace-write+Bash leg")
            if auth_error:
                audit_issues.append("authentication failed (OAuth/session expired — run `claude auth login`)")
            audit_ok = bool(complete and not audit_issues)
    elif auth_error:
        audit_issues.append("authentication failed (OAuth/session expired — run `claude auth login`)")
        audit_ok = False

    if isinstance(five_hour_utilization, (int, float)) and five_hour_utilization >= 0.85:
        audit_warnings.append(f"high five_hour Claude utilization ({five_hour_utilization:.0%})")
    if isinstance(seven_day_utilization, (int, float)) and seven_day_utilization >= 0.85:
        audit_warnings.append(f"high seven_day Claude utilization ({seven_day_utilization:.0%})")

    rate_limit_scope = "all"
    if rate_limited:
        fam = claude_model_family(observed_model or req_model_for_scope)
        rl_type_l = (rate_limit_type or "").lower()
        if fam != "all" and not five_hour_rejected and not seven_day_rejected and (
            fam in rl_type_l
            or (f"{fam} limit" in result_text_lower)
            or (rl_type_l not in ("", "five_hour", "seven_day") and "5-hour limit" not in result_text_lower)
        ):
            rate_limit_scope = fam

    cooldown_written = None
    if rate_limited and isinstance(rate_limit_resets_at_epoch, (int, float)):
        cooldown_written = write_cooldown(
            rate_limit_resets_at_epoch,
            result_text.strip()[:300] or "Claude rate limit reached",
            path,
            scope=rate_limit_scope,
        )

    cleaned_temps = None
    if cleanup_temps and dispatch_path.is_file():
        cleaned_temps = cleanup_dispatch_temps(dispatch_path)

    summary = {
        "events": str(path),
        "lines": total_lines,
        "parse_errors": parse_errors,
        "session_id": session_id,
        "observed_model": observed_model or "unknown",
        "observed_effort": "unknown",  # Claude stream-json does not expose applied effort unless added later
        "observed_permission_mode": (init_event.get("permissionMode") if init_event else None) or "unknown",
        "observed_sandbox_enabled": init_event.get("sandbox_enabled") if init_event else None,
        "claude_code_version": init_event.get("claude_code_version") if init_event else None,
        "observed_tools": init_event.get("tools") if init_event else None,
        "mcp_servers": init_event.get("mcp_servers") if init_event else None,
        "result_subtype": subtype,
        "is_error": is_error,
        "complete": complete,
        "audit_ok": audit_ok,
        "audit_issues": audit_issues,
        "audit_warnings": audit_warnings,
        "expected_models": expected_models,
        "unexpected_models": unexpected_models,
        "status_line": status_line,
        "result_chars": len(result_text),
        "permission_denials_count": denials_count,
        "permission_denials_tools": denial_tools,
        "subagent_tasks_started": subagent_tasks_started,
        "subagent_tasks_completed": subagent_tasks_completed,
        "subagent_failed_count": subagent_failed_count,
        "max_spawn_depth": max_spawn_depth,
        "bash_tasks_started": bash_tasks_started,
        "bash_tasks_completed": bash_tasks_completed,
        "agent_model_overrides": agent_model_overrides,
        "result_events_count": result_events_count,
        "num_turns": total_num_turns if result_events_count else None,
        "duration_ms": total_duration_ms if result_events_count else None,
        "total_cost_usd": result_event.get("total_cost_usd") if result_event else None,
        "model_usage_keys": model_usage_keys,
        "last_message": last_path,
    }
    if result_event and isinstance(result_event.get("subagent_stats"), dict):
        summary["subagent_stats"] = result_event["subagent_stats"]
    if api_error_status is not None:
        summary["api_error_status"] = api_error_status
    if rate_limited:
        summary["rate_limited"] = True
        summary["rate_limit_scope"] = rate_limit_scope
        if rate_limit_resets_at is not None:
            summary["rate_limit_resets_at"] = rate_limit_resets_at
        if cooldown_written is not None:
            summary["cooldown_file"] = cooldown_written
    if auth_error:
        summary["auth_error"] = True
    if network_error:
        summary["network_error"] = True
    if five_hour_utilization is not None:
        summary["five_hour_utilization"] = five_hour_utilization
    if seven_day_utilization is not None:
        summary["seven_day_utilization"] = seven_day_utilization
    if rate_limit_status in ("allowed_warning", "rejected"):
        summary["rate_limit_status"] = rate_limit_status
    if usage_scopes_at_limit:
        summary["usage_scopes_at_limit"] = list(usage_scopes_at_limit.values())
    if cleaned_temps is not None:
        summary["cleaned_temps"] = cleaned_temps
    if result_event and result_event.get("errors"):
        summary["errors"] = result_event["errors"]
    if not complete:
        if result_text.strip():
            summary["error_detail"] = result_text.strip()[:500]
        if not summary.get("errors"):
            if result_event is None:
                summary["error"] = "no terminal result event in stream"
            elif is_error or subtype != "success":
                detail = result_text.strip()[:200]
                if detail:
                    summary["error"] = f"terminal result failed (subtype={subtype}, is_error={is_error}): {detail}"
                else:
                    summary["error"] = f"terminal result failed (subtype={subtype}, is_error={is_error})"
            else:
                summary["error"] = "terminal result text is empty"
    return summary


def cmd_dispatch(record_path, ignore_cooldown=False):
    record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    workspace, brief, artifacts, paths, argv, sandbox_config, subagent_model = prepare(record, record_path=record_path)
    if not ignore_cooldown and not os.environ.get("GRAVITY_ORCH_IGNORE_COOLDOWN"):
        active = read_active_cooldown(model=record.get("model"))
        if active is not None:
            scope = active.get("scope", "all")
            scope_note = f" ({scope})" if scope != "all" else ""
            raise ValueError(
                f"active Claude{scope_note} rate-limit cooldown until {active.get('resets_at', 'unknown')} "
                f"({active.get('message', 'rate limit')}); pass --ignore-cooldown to override"
            )

    executable = find_claude_binary()
    auth_ok, auth_err = check_claude_auth(executable)
    if not auth_ok:
        raise ValueError(auth_err)
    artifacts.mkdir(parents=True, exist_ok=True)

    brief_warnings = []
    if record.get("permission_mode") == "workspace-write":
        wt_info = linked_worktree_info(workspace)
        main_checkout = wt_info[2].parent if (wt_info and wt_info[2].name == ".git") else None
        brief_warnings = check_brief_main_checkout_refs(
            brief.read_text(encoding="utf-8", errors="replace"),
            workspace,
            main_checkout,
        )

    tmpdir = None
    cache_root = None
    worker_env = {}
    if subagent_model is not None:
        worker_env["CLAUDE_CODE_SUBAGENT_MODEL"] = subagent_model
        # Prevent Claude Code -p from killing active background subagents at its 10m wait ceiling.
        worker_env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] = "0"
    settings_doc = None
    if sandbox_config is not None:
        temp_root = lead_temp_root(workspace)

    child_env = dict(os.environ)
    child_env.pop("CLAUDE_CODE_EXPERIMENTAL_CODE_MODE", None)
    if subagent_model is None:
        child_env.pop("CLAUDE_CODE_SUBAGENT_MODEL", None)
        child_env.pop("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", None)
    scrubbed_env_count = scrub_sensitive_env(child_env)
    child_env.update(worker_env)

    # Atomic exclusive marker reserves this generation before creating temp dirs or launching.
    with open(paths["dispatch"], "x", encoding="utf-8") as output:
        try:
            if sandbox_config is not None:
                prefix = f"gravity-orch-{record['task']}.g{record['generation']}."
                tmpdir = tempfile.mkdtemp(prefix=prefix, dir=temp_root)
                cache_root = tempfile.mkdtemp(prefix=f"gravity-cache-{record['task']}.g{record['generation']}.", dir=temp_root)
                for env_key, sub in WORKER_CACHES.items():
                    sub_path = str(Path(cache_root) / sub)
                    worker_env[env_key] = sub_path
                    Path(sub_path).mkdir(parents=True, exist_ok=True)
                child_env.update(worker_env)
                child_env["TMPDIR"] = tmpdir
                # Claude Code's Seatbelt Bash wrapper overrides TMPDIR to /tmp/claude-*; expose the
                # --add-dir path under GRAVITY_SCRATCH_DIR so Write/Read/Edit and Bash share one path.
                worker_env["GRAVITY_SCRATCH_DIR"] = tmpdir
                child_env["GRAVITY_SCRATCH_DIR"] = tmpdir
                # Mount private per-gen scratch dir via --add-dir so --restricted allows Write/Read there.
                argv += ["--add-dir", str(tmpdir)]
                settings_doc = build_sandbox_settings(workspace, tmpdir, cache_root, sandbox_config)
                with open(paths["settings"], "x", encoding="utf-8") as settings_file:
                    json.dump(settings_doc, settings_file, indent=2)
                    settings_file.write("\n")
        except OSError:
            if os.path.lexists(paths["dispatch"]):
                os.unlink(paths["dispatch"])
            if "settings" in paths and os.path.lexists(paths["settings"]):
                os.unlink(paths["settings"])
            for created in (tmpdir, cache_root):
                if created and os.path.isdir(created):
                    shutil.rmtree(created, ignore_errors=True)
            raise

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
                "allow_subagents": subagent_model is not None,
                "subagent_model": subagent_model,
                "scrubbed_env_count": scrubbed_env_count,
                "tmpdir": tmpdir,
                "cache_root": cache_root,
                "worker_env": worker_env,
                "runtime_model": None,
                "runtime_effort": None,
                "brief_warnings": brief_warnings,
                "note": "Prepared dispatch only; not completion or acceptance evidence. Runtime settings unknown until observed.",
            },
            output,
            indent=2,
        )
        output.write("\n")

    receipt = {
        "dispatch": paths["dispatch"],
        "pid": os.getpid(),
        "events": paths["events"],
        "stderr": paths["stderr"],
        "tmpdir": tmpdir,
    }
    if brief_warnings:
        receipt["warnings"] = brief_warnings
    print(json.dumps(receipt), flush=True)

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
        help="JSON generation record (launch mode), events.jsonl files (--parse), or dispatch.json files (--cleanup)",
    )
    parser.add_argument(
        "--ignore-cooldown",
        action="store_true",
        help="launch mode: bypass an active cross-session Claude 429 cooldown marker",
    )
    parser.add_argument(
        "--check-worktree",
        metavar="WORKTREE",
        help="verify a linked worktree root before running git in it (exit 0 clean, 1 issues, 2 usage)",
    )
    parser.add_argument(
        "--ignore-build-checkouts",
        action="store_true",
        help="with --check-worktree, ignore known SwiftPM/Xcode dependency checkouts (.build*/checkouts, SourcePackages/checkouts)",
    )
    parser.add_argument(
        "--clean-cc-writes",
        action="store_true",
        help="with --check-worktree, remove untracked .claude/.cc-writes residue (and empty parent .claude/) when worktree is clean",
    )
    parser.add_argument(
        "--parse",
        action="store_true",
        help="parse one or more stream-json event logs (positional paths) into compact JSON summaries",
    )
    parser.add_argument(
        "--write-last",
        action="store_true",
        help="with --parse, write <prefix>.last.md for each complete successful stream",
    )
    parser.add_argument(
        "--overwrite-last",
        action="store_true",
        help="with --parse --write-last, overwrite an existing .last.md",
    )
    parser.add_argument(
        "--cleanup-temps",
        action="store_true",
        help="with --parse, remove finished per-generation TMPDIR and cache directories from sibling dispatch.json",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="remove per-generation TMPDIR and cache directories listed in one or more dispatch.json files",
    )
    args = parser.parse_args()

    mode_count = sum(bool(x) for x in (args.check_worktree is not None, args.parse, args.cleanup))
    if mode_count > 1:
        parser.error("cannot combine --check-worktree, --parse, and --cleanup")
    if (args.write_last or args.overwrite_last or args.cleanup_temps) and not args.parse:
        parser.error("--write-last / --overwrite-last / --cleanup-temps require --parse")
    if (args.ignore_build_checkouts or args.clean_cc_writes) and args.check_worktree is None:
        parser.error("--ignore-build-checkouts / --clean-cc-writes require --check-worktree")
    if args.ignore_cooldown and mode_count > 0:
        parser.error("--ignore-cooldown applies only to launch mode")

    if args.check_worktree is not None:
        if args.paths:
            parser.error("--check-worktree takes no extra positional paths")
        top = absolute_path(args.check_worktree, "workspace")
        if not top.is_dir():
            raise ValueError(f"workspace is missing: {top}")
        problems = check_worktree(top, ignore_build_checkouts=args.ignore_build_checkouts)
        for problem in problems:
            print(f"check-worktree: {problem}")
        if not problems:
            cc_dirs = find_cc_writes_dirs(top)
            if cc_dirs:
                if args.clean_cc_writes:
                    cleaned = clean_cc_writes_dirs(top)
                    if cleaned:
                        print(
                            f"check-worktree: cleaned untracked {', '.join(cleaned)}",
                            file=sys.stderr,
                        )
                else:
                    rels = ", ".join(str(p.relative_to(top)) for p in cc_dirs[:5])
                    print(
                        f"check-worktree: note: untracked {rels} exists "
                        "(pass --clean-cc-writes or remove before staging)",
                        file=sys.stderr,
                    )
        sys.exit(1 if problems else 0)

    if args.cleanup:
        if not args.paths:
            parser.error("--cleanup requires at least one dispatch.json path")
        results = [cleanup_dispatch_temps(item) for item in args.paths]
        output = results[0] if len(results) == 1 else results
        print(json.dumps(output, indent=2))
        sys.exit(0)

    if args.parse:
        if not args.paths:
            parser.error("--parse requires at least one events.jsonl path")
        summaries = [
            parse_events_file(
                item,
                write_last=args.write_last,
                overwrite_last=args.overwrite_last,
                cleanup_temps=args.cleanup_temps,
            )
            for item in args.paths
        ]
        output = summaries[0] if len(summaries) == 1 else summaries
        print(json.dumps(output, indent=2))
        ok = all(item.get("complete") and item.get("audit_ok") is not False for item in summaries)
        sys.exit(0 if ok else 1)

    if len(args.paths) != 1:
        parser.error("provide exactly one JSON generation record, --check-worktree, --parse, or --cleanup")

    cmd_dispatch(args.paths[0], ignore_cooldown=args.ignore_cooldown)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"dispatch_claude: {error}", file=sys.stderr)
        sys.exit(2)
