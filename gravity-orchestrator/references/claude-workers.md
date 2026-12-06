# Headless Claude workers (Opus 5.5 & Fable 5.2)

Read before the first headless Claude launch in a session, and again after any compaction. Every headless Opus or Fable call goes through `scripts/dispatch_claude.py` — never run bare `claude -p` in ad-hoc shell commands, which skips model/effort pinning, `--restricted`, `--safe-mode`, fresh generation markers, and OS sandboxing.

## Preflight and Antigravity sandbox rule

Run preflight once per session if Claude CLI availability or auth has not been verified yet:

- **PATH note:** On macOS, `claude` is often installed at `~/.local/bin/claude`, which may not be on a non-login shell's `PATH`. `dispatch_claude.py` checks `PATH` first and falls back to `~/.local/bin/claude`.
- **Auth & `--bare` warning:** Headless `claude -p` relies on local Claude OAuth/keychain authentication. Never pass `--bare` (it skips OAuth and keychain auth and requires `ANTHROPIC_API_KEY`). Check auth without printing credentials: `claude auth status` and `claude --version`.
- **Antigravity sandbox boundary (CRITICAL):**
  - When your AGY session has Terminal Sandbox enabled (`run_command` exposes `BypassSandbox`), Antigravity's default sandbox blocks `~/.local/share/claude`, `~/.claude` auth state, and outbound Anthropic API traffic: set `BypassSandbox: true` **only** on the single `dispatch_claude.py <run.json>` launch (and an explicit `claude --version` / `claude auth status` preflight), keeping all worktree prep, readiness checks, `--parse`, `--check-worktree`, diff inspection, and local tests sandboxed (`BypassSandbox: false`). When Terminal Sandbox is disabled (`BypassSandbox` is absent from `run_command`'s schema), omit the parameter.
  - **Never chain** prep commands and `dispatch_claude.py` into one command (`&&`, `;`, `\n`). Keep the launch command a single, literal, prefix-matchable invocation so the user can approve it cleanly:

```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py /abs/scratch/TASK.g1.run.json
```

Checked locally on **Claude Code 2.1.337** (updated from `2.1.336`, `--help` plus live bounded smoke probes through `dispatch_claude.py`): `-p`, `--model`, `--effort`, `--safe-mode`, `--restricted`, `--strict-mcp-config`, `--disable-slash-commands`, `--tools`, `--allowedTools`, `--permission-mode` (`dontAsk`, `auto`, `acceptEdits`), `--permission-prompts none`, `--settings`, `--add-dir`, `-n`/`--name`, `--forward-subagent-text`, `--output-format stream-json`, `--verbose`, `--json-schema`, `--max-budget-usd`, `--resume`, and `--fork-session` all exist. Live probes verified:
- Read-only `claude-opus-5-5` `medium` and `claude-fable-5-2` `medium` (and `high` creative review): exit `0`, `observed_tools: ["Glob", "Grep", "Read"]`, `mcp_servers: []`, `observed_permission_mode: "dontAsk"`, `permission_denials_count: 0`, `audit_ok: true`, `status_line: "DONE"`. (Applied effort is not exposed in `system/init`; model self-reports of effort are unreliable and ignored.)
- Linked-worktree `workspace-write` `claude-opus-5-5` `medium` (`write_mode: "auto"`, `allow_bash: true`, `allow_git_commit: false`, `allow_local_binding: true` on `2.1.337`): exit `0`, `observed_permission_mode: "auto"`, `observed_sandbox_enabled: true`, `observed_tools: ["Bash", "Edit", "Glob", "Grep", "Read", "Write"]`, `mcp_servers: []`, `Write` to `$GRAVITY_SCRATCH_DIR` (auto `--add-dir`) + `127.0.0.1` loopback bind succeeded with `permission_denials_count: 0`, `audit_ok: true`, `--cleanup-temps` removed temp/cache dirs, `--check-worktree` exit `0`, main checkout untouched.
- Mixed `dispatch_wave.py` (`claude-opus-5-5` `medium` + `gpt-6.2-astra` `high` with default `--ignore-user-config` on `2.1.337` + `codex-cli 0.173.0`): exit `0`, `wave_ok: true`, `completed: 2`, `audit_ok: true`, `command_failures: 0`.
- Quiet Sub-Orchestrator (`claude-fable-5-2` with `allow_subagents: true`, `subagent_model: "claude-opus-5-5"`):
  - `--safe-mode` intentionally ignores custom `--agents` definitions, while enabling built-in `Agent` + `CLAUDE_CODE_SUBAGENT_MODEL=claude-opus-5-5` preserves every `--safe-mode`/`--restricted`/Seatbelt guardrail and bills both `claude-fable-5-2` and `claude-opus-5-5`.
  - Read-only `2.1.337` Fable → Opus probe (`claude-fable-5-2` `low`, `allow_subagents: true`, `subagent_model: "claude-opus-5-5"`, `Explore` leaf, inside `dispatch_wave.py --cleanup-temps`): exit `0` in `4.75s` (`$0.104`), `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` set, `model_usage_keys == ["claude-fable-5-2", "claude-opus-5-5"]`, `unexpected_models: []`, `subagent_tasks_started == subagent_tasks_completed == 1`, `bash_tasks_started == 0`, `agent_model_overrides: []`, `max_spawn_depth: 1`, `audit_ok: true`, `audit_warnings: []`, `status_line: "DONE"`.
  - Read-only depth probe: `general-purpose` leaves retain `Agent` and can recurse (`spawn_depth: 2`, mechanically caught by `--parse` as `audit_ok: false`), whereas built-in `Explore` and `Plan` leaves cannot use `Agent` at all.
  - Linked-worktree `workspace-write` probe (2 parallel Opus leaves, `deny_read` sibling dir): `observed_sandbox_enabled: true`, `audit_ok: true`, `max_spawn_depth: 1`, `subagent_tasks_started: 2`, `subagent_tasks_completed: 2`, in-worktree writes succeeded, `$HOME` write and `deny_read` sibling read both denied (`Operation not permitted`), `--check-worktree` exit `0`, main checkout untouched. Claude Code emits a trailing 0-turn empty housekeeping `result` after async subagent handbacks; `--parse` recovers the final non-empty success result cleanly. Note: Claude Code creates an untracked `.claude/.cc-writes` dir inside write worktrees — ignore/exclude it when committing.
Recheck `claude --help` and re-run bounded probes after major CLI upgrades.

## Run JSON contract

Write one fresh record per generation under `<scratchpad>/<task>.g<gen>.run.json` (where `<scratchpad>` is `<appDataDir>/brain/<conversation-id>/scratch/gravity-orchestrator`).

### Read-only record (default: Opus code review, Fable thought partner)

```json
{
  "task": "auth-review",
  "generation": 1,
  "brief_revision": 1,
  "action": "start",
  "workspace": "/abs/path/to/repo",
  "brief": "/abs/scratch/auth-review.g1.brief.txt",
  "artifact_dir": "/abs/scratch/artifacts",
  "model": "claude-opus-5-5",
  "effort": "medium",
  "permission_mode": "read-only"
}
```

For a **Fable thought-partner** leg, change `"model"` to `"claude-fable-5-2"` and `"effort"` to `"medium"` (or `"high"` for super thought-partner exploration) and supply the [thought-partner brief](briefs-and-repairs.md#fable-thought-partner-brief).

What `dispatch_claude.py` enforces on `read-only`:
- `--safe-mode` (disables `CLAUDE.md`, skills, plugins, hooks, MCPs, custom agents/commands while preserving OAuth auth).
- `--restricted` (removes Bash/code-running/WebFetch tools, ignores user/project/local settings, confines file tools to `workspace` + `--add-dir`, refuses `bypassPermissions`, locks settings/git/tool-config writes).
- `--strict-mcp-config --disable-slash-commands`.
- `--tools Read,Grep,Glob --allowedTools Read,Grep,Glob`.
- `--permission-mode dontAsk --permission-prompts none` (anything outside `Read,Grep,Glob` is immediately denied without stalling).
- `--output-format stream-json --verbose`.
- Strips `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE` from child env so `-p` runs cleanly in plain mode.

If a read-only reviewer needs to read a diff, contract, or scout report located outside `workspace` (for example in a dedicated read-only scratch input folder), pass `"additional_dirs": ["/abs/scratch/inputs"]` (mapped to `--add-dir`). Because `Edit`, `Write`, and `Bash` are removed, `additional_dirs` is strictly read-only on `read-only` runs.

### Opt-in write record (Opus React/UI or scoped implementation)

```json
{
  "task": "settings-panel-ui",
  "generation": 1,
  "brief_revision": 1,
  "action": "start",
  "workspace": "/abs/path/to/repo-wt-settings-panel-ui",
  "brief": "/abs/scratch/settings-panel-ui.g1.brief.txt",
  "artifact_dir": "/abs/scratch/artifacts",
  "model": "claude-opus-5-5",
  "effort": "xhigh",
  "permission_mode": "workspace-write",
  "write_mode": "auto",
  "allow_bash": true,
  "allow_git_commit": false,
  "allow_local_binding": false,
  "allowed_domains": []
}
```

**Keep `write_mode: "auto"` as the strict default.** Production runs proved `acceptEdits` (`autoAllowBashIfSandboxed: true`) still auto-denies compound `Bash` (`;`, `&&`, `for`, heredocs `<<`, redirects) under `--permission-prompts none` (74 denials across 10 runs vs 4 total denials across 7 `auto` runs). Reserve `acceptEdits` only for `allow_bash: false` or trivial single-command checks.

What `dispatch_claude.py` enforces on `workspace-write`:
1. **Linked git worktree required by default** (`require_worktree: true`): refuses ordinary checkouts or non-git directories unless `"require_worktree": false` is explicitly set for a non-git target.
2. **Hardened CLI flags:** `--safe-mode --restricted --strict-mcp-config --disable-slash-commands --permission-prompts none`. `bypassPermissions` is refused before launch.
3. **Explicit tool allowlist:**
   - With `allow_bash: true` (default): `--tools Read,Edit,Write,Grep,Glob,Bash` and `--allowedTools Read,Edit,Write,Grep,Glob`. Notice `Bash` is **never** blindly pre-allowed in `--allowedTools`, so every shell command passes the `auto` safety classifier AND the OS sandbox.
   - With `allow_bash: false`: `--tools Read,Edit,Write,Grep,Glob` and `--allowedTools Read,Edit,Write,Grep,Glob` (zero shell execution; **required default for SwiftPM/Xcode/macOS-media targets** and ideal for pure edits where the Lead runs tests on host).
4. **Generated per-generation OS sandbox settings** (`<task>.g<gen>.settings.json`, passed via `--settings` when `allow_bash: true`):
   - `sandbox.enabled: true` (Seatbelt on macOS / bubblewrap on Linux)
   - `sandbox.allowUnsandboxedCommands: false` (disables the `dangerouslyDisableSandbox` escape hatch)
   - `sandbox.autoAllowBashIfSandboxed`: `false` for `write_mode: "auto"` (keeps the `auto` safety classifier active on top of Seatbelt), `true` for `write_mode: "acceptEdits"` (note: compound Bash still auto-denies under `--permission-prompts none`)
   - `sandbox.filesystem.allowWrite`: strictly `[workspace, <per-gen-TMPDIR>, <per-gen-cache-root>]` (plus linked-worktree `gitdir`, `objects`, `refs`, `logs` **only** if `allow_git_commit: true` — repo `config` and `hooks` are never granted)
   - `sandbox.filesystem.denyRead`: `["~/.ssh", "~/.aws", "~/.gnupg", "~/.netrc", "~/.config/gh", "~/.kube", "~/.docker/config.json"]` plus any optional `deny_read` paths (e.g., sibling Fork-and-Flush worktrees)
   - `sandbox.network.allowedDomains`: `[]` by default (offline shell commands; supply explicit hostnames only when a leg genuinely needs package/network access)
   - `sandbox.network.allowLocalBinding`: omitted by default; set `"allow_local_binding": true` in run JSON when tests bind localhost ports (HTTP/MCP/CLI e2e suites) so Seatbelt allows loopback without enabling outbound internet.
5. **Private per-generation `$GRAVITY_SCRATCH_DIR` (mounted via `--add-dir`), package caches, and env scrubbing:** creates fresh temp and cache dirs under the lead's temp root (refused if temp root sits inside `workspace` or any git repo), **passes `--add-dir <tmpdir>` AND exports `GRAVITY_SCRATCH_DIR=<tmpdir>` automatically** so `--restricted` allows `Write`/`Read`/`Edit` of scratch verification scripts and `INTERNAL_CONTRACT.md` there (Seatbelt overrides Bash's `$TMPDIR` to `/tmp/claude-*`, which `Write`/`Read` cannot access; tell workers to use `$GRAVITY_SCRATCH_DIR`), redirects `UV_CACHE_DIR`, `npm_config_cache`, `PIP_CACHE_DIR`, and `XDG_CACHE_HOME` there, and **scrubs secret-named & host-metadata env vars** (`KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH|PRIVATE|COOKIE|CSRF|DATABASE_URL|REDIS_URL|SSH_AGENT_PID|^ANTIGRAVITY_`) before `os.execve` (recording only `scrubbed_env_count` in `dispatch.json`, never names or values).
6. **Artifact, brief, & main-checkout protection:** refuses `brief` pointing to a `*.run.json` record, and refuses `additional_dirs` overlapping `artifact_dir` or the lead's main checkout on write legs.
7. **Notice on silent settings validation:** `claude -p` silently ignores `--settings` JSON that fails schema validation. Keep generated settings strictly to verified schema keys and inspect `permission_denials` / sandbox behavior in smoke tests after CLI upgrades.

### macOS Seatbelt toolchain matrix

Pick `allow_bash` and `allow_local_binding` by toolchain before dispatching so workers do not burn turns on unfixable Seatbelt blocks:

| Target toolchain | Recommended Claude config | Who runs build/tests |
|---|---|---|
| **SwiftPM, Xcode, iOS Simulator, VideoToolbox / HEVC** | `allow_bash: false` (pass SDK header dirs via `additional_dirs` if needed) | **Lead on host** (`swift test --scratch-path "$TMPDIR/..."`, `xcodebuild`) — macOS Seatbelt blocks nested SwiftPM `sandbox-exec`, Darwin `/var/folders/.../T` writes, and hardware encoders |
| **Rust / Node / Python with localhost HTTP, MCP, or CLI server tests** | `write_mode: "auto"`, `allow_bash: true`, `"allow_local_binding": true` | Worker runs unit + loopback tests inside Seatbelt; Lead runs full integration checks |
| **Rust / Node / Python pure unit tests or UI static checks** | `write_mode: "auto"`, `allow_bash: true`, `allow_local_binding: false` | Worker writes any scratch verify harness to `$GRAVITY_SCRATCH_DIR` (`Write`/`Read` allowed via auto `--add-dir`) and runs offline checks |

### Quiet Sub-Orchestrator record (Fable 5.2 → Opus 5.5)

Use when a multi-angle audit (`read-only`, preferred) or tightly coupled adaptive build (`workspace-write` in linked worktree) benefits from Fable 5.2 coordinating pinned Opus 5.5 leaves behind **one wake-up** ([topologies](topologies.md#three-level-stack-plan-then-wave-and-depth-cap), [sub-orchestrator brief](briefs-and-repairs.md#sub-orchestrator-brief)). For most multi-file builds — and any build needing React Opus `xhigh`, separate worktrees, or cross-family waves — use **Plan-then-Wave** via `dispatch_wave.py` instead.

```json
{
  "task": "settings-ui-build",
  "generation": 1,
  "brief_revision": 1,
  "action": "start",
  "workspace": "/abs/path/to/repo-wt-settings-ui",
  "brief": "/abs/scratch/settings-ui-build.g1.brief.txt",
  "artifact_dir": "/abs/scratch/artifacts",
  "model": "claude-fable-5-2",
  "effort": "medium",
  "permission_mode": "workspace-write",
  "write_mode": "auto",
  "allow_bash": true,
  "allow_git_commit": false,
  "allowed_domains": [],
  "allow_subagents": true,
  "subagent_model": "claude-opus-5-5",
  "max_budget_usd": 10.0
}
```

For a **read-only multi-angle audit sub-orchestrator**, switch `"permission_mode": "read-only"` and omit the write-only fields (`write_mode`, `allow_bash`, `allow_git_commit`, `allowed_domains`, `deny_read`). Instruct Fable to spawn `Explore` leaves so recursion is mechanically unavailable.

What `dispatch_claude.py` enforces when `allow_subagents: true`:
1. **Pinned subagent model + print-mode wait safety:** `subagent_model` must be an explicit full Claude model ID (e.g., `claude-opus-5-5`); aliases and Haiku are refused. Passed via `CLAUDE_CODE_SUBAGENT_MODEL` (stripped on leaf runs) alongside `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` (prevents Claude Code's 10m background kill ceiling). Instruct Fable in the brief NEVER to pass `model:` on `Agent` tool calls and to fan out parallel leaves in one foreground tool turn.
2. **Confinement preserved:** adds `Agent` to `--tools` and `--allowedTools` while keeping `--safe-mode`, `--restricted`, `--strict-mcp-config`, `--disable-slash-commands`, `--permission-prompts none`, env scrubbing, and Seatbelt OS sandboxing intact (`Bash` is still never blindly pre-allowed).
3. **Mechanical post-run audit:** `--parse` separates `local_bash` tasks (`bash_tasks_started/completed`) from real agent leaves (`subagent_tasks_started/completed`), reads sibling `<prefix>.dispatch.json`, and fails (`audit_ok: false`, exit `1`) if any unexpected model was billed, any `Agent(model=...)` override bypassed `subagent_model`, `subagent_tasks_started != subagent_tasks_completed`, `subagent_failed_count > 0`, `max_spawn_depth > 1`, or `observed_sandbox_enabled` is not `true` on a Bash write leg. Also emits `audit_warnings` if `allow_subagents: true` completed with `0` spawned leaves (parent worked solo).
4. **Compact parent events & 429 cooldown:** `--forward-subagent-text` is off by default. `--parse` recovers trailing 0-turn empty async-subagent housekeeping results, surfaces `error_detail` / `api_error_status` / `rate_limited` / `rate_limit_resets_at` on `is_error=True` runs, and writes a shared cross-session cooldown marker (`/var/folders/.../gravity-orch-claude-cooldown.json`) on 429 so parallel sessions fail fast before wasting generations (`--ignore-cooldown` overrides if needed).
5. **Memory-first threads (optional `session_name`):** persist workstream context in Lead-owned `<scratchpad>/threads/<slug>.md` inlined into briefs (never `--add-dir` on write legs); `session_name` (`-n <name>`) is optional for human-readable `/resume` history.

### All JSON record fields

| Field | Required | Rules |
|---|---|---|
| `task` | Yes | `[A-Za-z0-9][A-Za-z0-9._-]*` (no `/`) |
| `generation` | Yes | Positive integer (`>= 1`); never reuse a generation (helper uses exclusive `"x"` file creation) |
| `brief_revision` | Yes | Positive integer (`>= 1`); bump when instructions or contract change |
| `action` | Yes | `"start"`, `"resume"`, or `"fork"` |
| `workspace` | Yes | Absolute existing directory (linked git worktree for `workspace-write`) |
| `brief` | Yes | Absolute existing non-empty file; fed on stdin (literal bytes, never shell-evaluated) |
| `artifact_dir` | Yes | Absolute path; holds `<task>.g<gen>.*` artifacts |
| `model` | Yes | Pinned full Claude model ID (`claude-opus-5-5`, `claude-fable-5-2`); aliases & Haiku refused |
| `effort` | Yes | `low`, `medium`, `high`, `xhigh`, or `max` (`ultra`/`minimal`/`persistent` refused) |
| `permission_mode` | Yes | `"read-only"` or `"workspace-write"` (bypass refused) |
| `session_id` | On `resume`/`fork` | Exact UUID from prior `system/init` or `result`; forbidden on `start` |
| `user_approved_max` | When `effort: "max"` | Boolean `true` required when `effort` is `"max"` (enforces user gate) |
| `allow_subagents` | Optional | Boolean, default `false`; enables Claude's built-in `Agent` tool for Quiet Sub-Orchestrator runs |
| `subagent_model` | When `allow_subagents: true` | Pinned full Claude model ID (e.g., `claude-opus-5-5`) passed via `CLAUDE_CODE_SUBAGENT_MODEL`; refused when `allow_subagents` is `false` |
| `forward_subagent_text` | Optional (`allow_subagents: true`) | Boolean, default `false`; passes `--forward-subagent-text` for subagent debugging |
| `session_name` | Optional | Workstream display name (`[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}`, no `..`), e.g. `"ui/settings-panel"`, mapped to `-n` |
| `write_mode` | Optional (`workspace-write`) | `"auto"` (strict default) or `"acceptEdits"` (avoids classifier only on non-compound Bash) |
| `allow_bash` | Optional (`workspace-write`) | Boolean, default `true` (set `false` on SwiftPM/Xcode/macOS-media targets) |
| `allow_git_commit` | Optional (`workspace-write`) | Boolean, default `false` (requires `allow_bash: true` and linked worktree) |
| `allow_local_binding` | Optional (`workspace-write` + `allow_bash: true`) | Boolean, default `false`; enables `sandbox.network.allowLocalBinding: true` for localhost server/CLI tests |
| `allowed_domains` | Optional (`workspace-write`) | List of domain strings for sandboxed Bash network allowlist; default `[]` |
| `deny_read` | Optional (`workspace-write` + `allow_bash: true`) | List of absolute paths merged into Seatbelt `sandbox.filesystem.denyRead` (e.g., sibling Fork-and-Flush worktrees) |
| `additional_dirs` | Optional | List of absolute existing directories passed via `--add-dir` (never pass `<scratchpad>/threads/` on write legs) |
| `json_schema` | Optional | Absolute path to a JSON Schema object file passed via `--json-schema` |
| `max_budget_usd` | Optional | Positive number passed via `--max-budget-usd` |
| `require_worktree` | Optional (`workspace-write`) | Boolean, default `true` |

## Launch, supervision, and draining

1. **Launch** with `run_command`:
   - `BypassSandbox: true` (when exposed)
   - `WaitMsBeforeAsync: 5000`
   - `NotificationTimeoutSeconds: 600` for standard read-only Opus/Fable (`medium`/`high`), **`1500`** for Opus `xhigh` builds (routinely 13–31m), and **`2400`** (up to `3600` with `max_budget_usd`) for multi-worker Fable→Opus sub-orchestrator or `dispatch_wave.py` builds
   - Command: `python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py /abs/scratch/<task>.g<gen>.run.json` (or `dispatch_wave.py --cleanup-temps <a.run.json> <b.run.json>` for a multi-leg quiet wave)
   - If the record is invalid, artifacts already exist, or an active 429 cooldown is recorded, it fails synchronously with exit `2` without creating artifacts.
   - If launch succeeds, it prints one JSON receipt (`{"dispatch": ..., "pid": ..., "events": ..., "stderr": ..., "tmpdir": ...}`), `os.execv`s directly into `claude` (no wrapper shell, no `&`), and moves to an AGY background task. Record the returned `TaskId` via `manifest.py upsert`.
2. **Wait reactively:** after launching the fleet and doing any useful independent lead work, end your turn. AGY wakes you on task completion or timeout notification. Do **not** poll `manage_task(Action="status")` in a loop.
3. **Startup / timeout check (only if needed):** if a `NotificationTimeoutSeconds` fires or a worker exits unexpectedly early, run `--parse` (sandboxed) on its `events.jsonl` and inspect `.stderr` once. If `system/init` appeared and progress is healthy on a known slow task, wait for completion rather than killing it.
4. **Drain the fleet & clean up per-gen temp dirs in one sandboxed call:**

```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py --parse --write-last --cleanup-temps \
  /abs/scratch/artifacts/task1.g1.events.jsonl \
  /abs/scratch/artifacts/task2.g1.events.jsonl
```

(You can also reclaim temp dirs separately with `dispatch_claude.py --cleanup <dispatch.json ...>`.)

`--parse --write-last --cleanup-temps` returns compact JSON per run:
- `complete`, `audit_ok`, `audit_issues`, `audit_warnings`, `expected_models`, `unexpected_models`, `agent_model_overrides`: `complete` is `true` iff a terminal `result` succeeded with non-empty text (recovering final non-empty text across trailing 0-turn empty async-subagent housekeeping results). When sibling `<prefix>.dispatch.json` exists, `audit_ok` mechanically verifies pinned models, zero `Agent(model=...)` overrides, `observed_sandbox_enabled: true` on Bash write legs, `subagent_tasks_started == subagent_tasks_completed`, `subagent_failed_count == 0`, and `max_spawn_depth <= 1` (`local_bash` tasks are tracked separately in `bash_tasks_started`/`bash_tasks_completed`). Inspect `audit_warnings` (e.g., `allow_subagents: true` with `0` spawned leaves). Exit code is `0` only if every parsed stream has `complete: true` and `audit_ok` is not `false`.
- `api_error_status`, `rate_limited`, `rate_limit_resets_at`, `error_detail`, `cooldown_file`, `five_hour_utilization`: on 429 or `is_error=True` runs, `--parse` surfaces the exact error text directly and records the shared cooldown file so the Lead never needs to read raw `.events.jsonl`.
- `session_id`: exact Claude conversation UUID (store separately from AGY's `TaskId`).
- `observed_model`, `model_usage_keys`, `observed_permission_mode`, `observed_sandbox_enabled`, `claude_code_version`, `observed_tools`, `mcp_servers`, `subagent_tasks_started`, `subagent_tasks_completed`, `subagent_failed_count`, `max_spawn_depth`: inspect on any `audit_ok: false` or `permission_denials_count > 0`; keep `observed_effort: "unknown"` unless exposed by the runtime.
- `permission_denials_count` and `permission_denials_tools`: check whether the worker hit a sandbox/tool denial.
- `status_line`: parsed final status line (`DONE`, `BLOCKED: ...`, `ESCALATE: ...`, `CHECKPOINT: ...`).
- `last_message`: path to `<task>.g<gen>.last.md` extracted from the clean terminal result. Read `.last.md` (not the giant raw `events.jsonl`) to adjudicate the findings or verify the work.

**Completion criteria:** process exit `0` + `--parse` `complete: true` + non-empty `.last.md` + Lead verification of the actual diff/report. Partial assistant text or an empty stream is never completion.

## Stopping, resuming, and forking

- **Clean stop:** send Ctrl-C (SIGINT) via `manage_task(Action="send_input", TaskId=..., Input="\u0003")`. Wait for the process to exit; only use `manage_task(Action="kill", TaskId=...)` if SIGINT fails to stop it. An interrupted turn exits non-zero with no terminal `success` result — record it as stopped/interrupted, never as a failed implementation or a done review. Confirm no child process is still writing to the worktree before starting a replacement.
- **Resume / fork:** after the prior process has stopped, run the [resume check](briefs-and-repairs.md#task-record-and-resume-check), bump `generation`, write a new brief and run JSON with `action: "resume"` (same thread) or `action: "fork"` (new session ID via `--fork-session`), pass the exact `session_id` UUID, and **re-pin model, effort, workspace, and permissions**. Never use `--continue` in a fleet (it picks an arbitrary recent session in cwd).
- **Resume failure fallback:** a returned `session_id` does not guarantee session persistence across every headless configuration (`--resume` can fail with `No conversation found with session ID`). If that happens, preserve the failed generation artifacts and dispatch a **fresh** restricted generation seeded with the saved prior brief, `.last.md` report, and current snapshot — record in the manifest that context was reconstructed. Never weaken permissions or remove `--safe-mode`/`--restricted` to chase continuity.
- **Poisoned context:** never resume or fork a looping or wrong-premise worker — stop it and dispatch `action: "start"` with a sharper brief naming the dead end.

## What the sandbox does and does not stop

- **Read-only legs** (`Read,Grep,Glob`, `--restricted`, `--safe-mode`, `dontAsk`, `--permission-prompts none`): no shell, no file writes, no MCPs, file reads confined to `workspace` (+ explicit `additional_dirs`).
- **Write legs with `allow_bash: false`**: no shell at all; `Edit`/`Write` confined to `workspace` (+ `additional_dirs`), and `--restricted` blocks writes to settings, git, and tool-config files.
- **Write legs with `allow_bash: true`**: OS Seatbelt/bubblewrap sandbox (`allowUnsandboxedCommands: false`) confines shell writes to `workspace`, private `TMPDIR`, and private cache dir, with network blocked by default (`allowedDomains: []`). `dispatch_claude.py` scrubs secret-named & `ANTIGRAVITY_*` env vars before `execve` and denies reads to `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.netrc`, `~/.config/gh`, `~/.kube`, `~/.docker/config.json` (plus any explicit `deny_read` paths); this reduces local credential exposure significantly, though it is not a remote credential-gateway substitute if untrusted code reads non-standard local files.
- **Write legs with `allow_subagents: true`**: spawned Opus leaves share the linked worktree, Seatbelt sandbox, `TMPDIR`, process-wide toolset, and process-wide `--effort` with Fable. Require disjoint file ownership, `≤4` concurrent leaves, and Fable-owned sequential test runs in the [sub-orchestrator brief](briefs-and-repairs.md#sub-orchestrator-brief); check `audit_ok: true` (incl. `max_spawn_depth <= 1`) on `--parse`, run `--check-worktree`, exclude untracked `.claude/.cc-writes` from commits, and commission Lead + Codex Astra `high` cross-family review on non-trivial diffs.
- **Write legs with `allow_git_commit: true`**: grants write access to the linked worktree's `gitdir` plus shared `objects`, `refs`, and `logs` (never `config` or `hooks`). That still allows a compromised worker to modify `commondir`, `gitdir`, or any branch ref in `refs/heads/*`, or plant a nested `.git` repo inside the worktree. Therefore:
  1. Keep `allow_git_commit: false` unless committing inside the worktree is explicitly needed (prefer letting the Lead inspect and commit the worktree changes).
  2. Record `main` and integration-branch SHAs before launch and re-verify them before integrating.
  3. Always run `dispatch_claude.py --check-worktree <worktree-root>` (sandboxed) after the worker stops and before running any `git` command inside that worktree (`git worktree remove` included).
  4. Review the actual diff before running tests or scripts modified by the worker.
