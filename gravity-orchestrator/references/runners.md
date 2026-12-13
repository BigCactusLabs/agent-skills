# Runners: Headless Claude, Codex, Waves, & Native AGY

Read before the first headless dispatch or native subagent wave in a session. Every headless Claude or Codex run goes through `scripts/dispatch_claude.py`, `scripts/dispatch_codex.py`, or `scripts/dispatch_wave.py` — never bare `claude -p` or `codex exec`. Run `--help` on any script for full CLI flags; invalid records exit `2` synchronously with exact field errors before creating artifacts.

*Verified locally on `claude-code 2.1.346`, `codex-cli 0.174.0`, and `agy 1.5.30`.*

## Headless Claude (`scripts/dispatch_claude.py`)

### Preflight & Antigravity sandbox rule
- **PATH & auth:** `dispatch_claude.py` checks `PATH` then falls back to `~/.local/bin/claude`. Headless `claude -p` uses local OAuth/keychain auth — **never pass `--bare`**. Verify once per session if uncertain: `claude --version` and `claude auth status` (local JSON check, ~60ms, zero credentials printed).
- **Antigravity sandbox:** when `run_command` exposes `BypassSandbox`, set `BypassSandbox: true` **only** on the single literal `dispatch_claude.py <run.json>` (or `dispatch_wave.py ...`) call and auth preflight; keep worktree prep, `--parse`, `--check-worktree`, and tests sandboxed (`BypassSandbox: false`). Never chain `&&`, `;`, or `&` with the launcher.

### Run JSON patterns
Write fresh records under `<scratchpad>/<task>.g<gen>.run.json` (never reuse a generation; exclusive `"x"` creation prevents overwrites).

**1. Read-only (Opus review or Fable thought partner / plan review):**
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
For Fable thought-partnering or pre-execution multi-PR plan review, set `"model": "claude-fable-5-2"`, `"effort": "medium"` (or `"high"` for entangled plans). For a **read-only multi-angle audit sub-orchestrator** (1 wake-up), add `"allow_subagents": true, "subagent_model": "claude-opus-5-5"` and instruct Fable to spawn `Explore` leaves only (mechanically non-recursive).

**2. Linked-worktree write (Opus React/UI or scoped edits):**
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

**Key optional fields** (validated strictly by `prepare()`):
- `additional_dirs`: extra read-only paths (`--add-dir`; on write legs, refused if overlapping `artifact_dir` or main checkout — never pass `threads/` on write legs).
- `allow_local_binding`: `true` when Seatbelt Bash tests bind localhost ports (HTTP/MCP/CLI servers).
- `allowed_domains`: explicit domain allowlist when sandboxed Bash genuinely needs network access (default `[]`).
- `max_budget_usd`: positive spend cap (recommended on Fable sub-orchestrators).
- `user_approved_max`: `true` required whenever `effort: "max"`.
- `allow_extra_review_round`: `true` required on `read-only` legs when `generation >= 3` (only after explicit user ruling).
- `require_worktree`: default `true` on `workspace-write`; set `false` only for explicitly non-git targets.

### macOS Seatbelt toolchain matrix
Pick `allow_bash` and `allow_local_binding` before dispatch so workers do not burn turns on unfixable Seatbelt blocks:

| Target toolchain | Claude config | Who runs build/tests |
|---|---|---|
| **SwiftPM, Xcode, iOS Simulator, VideoToolbox / HEVC** | `allow_bash: false` | **Lead on host** (`swift test --scratch-path "$TMPDIR/..."`, `xcodebuild`) — macOS Seatbelt blocks nested SwiftPM `sandbox-exec`, Darwin `/var/folders/.../T`, and hardware encoders |
| **Rust / Node / Python with localhost HTTP, MCP, or CLI tests** | `write_mode: "auto"`, `allow_bash: true`, `allow_local_binding: true` | Worker runs unit + loopback tests inside Seatbelt; Lead runs integration checks |
| **Rust / Node / Python pure unit tests or UI static checks** | `write_mode: "auto"`, `allow_bash: true`, `allow_local_binding: false` | Worker writes scratch scripts to `$GRAVITY_SCRATCH_DIR` (auto `--add-dir`) and runs offline checks |

### What `dispatch_claude.py` enforces & `--parse` audit
- **Hardened flags:** `--safe-mode --restricted --strict-mcp-config --disable-slash-commands --permission-prompts none --output-format stream-json --verbose`, scrubs secret-named & `ANTIGRAVITY_*` env vars, strips `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE`, and on `workspace-write` + `allow_bash: true` generates a strict Seatbelt `--settings` file (`sandbox.enabled: true`, `allowUnsandboxedCommands: false`, private per-gen `TMPDIR` mounted via `--add-dir` and exported as `$GRAVITY_SCRATCH_DIR`, private package caches, `denyRead` on `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.netrc`, `~/.config/gh`, `~/.kube`, `~/.docker/config.json`). Keep `write_mode: "auto"` (strict default; `Bash` is never blindly pre-allowed).
- **Local OAuth preflight & 429 cooldown:** checks active cross-session 429 cooldown and runs `claude auth status --json` before launch (`--ignore-cooldown` overrides cooldown).
- **Sub-orchestrator pinning:** `allow_subagents: true` pins `CLAUDE_CODE_SUBAGENT_MODEL` + `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`. Always instruct Fable NEVER to pass `model:` on `Agent` calls and to fan out parallel leaves in one foreground tool turn.
- **Drain & cleanup in one sandboxed call:**
  ```bash
  python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py --parse --write-last --cleanup-temps \
    /abs/scratch/artifacts/task1.g1.events.jsonl
  ```
  - Verifies `complete: true` (recovers final non-empty success text across trailing 0-turn async-subagent housekeeping results), `audit_ok: true` (pinned models, zero `Agent(model=...)` overrides, `observed_sandbox_enabled: true` on Bash write legs, matched/completed subagent tasks separate from `local_bash`, `max_spawn_depth <= 1`), and surfaces `audit_warnings` (e.g. `0` spawned leaves).
  - On 429 (`rate_limited: true`), writes the shared cross-session cooldown marker automatically. On OAuth failure (`auth_error: true`), flags `audit_ok: false` + `audit_issues` so the Lead halts Claude and asks the user to run `claude auth login`.
  - Clean stop: `manage_task("send_input", TaskId=..., Input="\u0003")` (`kill` only if SIGINT fails and task is `RUNNING`). Start follow-ups fresh with inlined summary; never resume poisoned context.
  - Note: Claude Code leaves an untracked `.claude/.cc-writes` dir in write worktrees — delete/exclude before staging.

## Headless Codex (`scripts/dispatch_codex.py`)

### Role, preflight, & sandbox rule
- **Strictly read-only OpenAI engine** (`gpt-6.2-astra` for code review; `gpt-6.2-sol` or `gpt-6.2-astra` for live-web sweeps). Never edits files, mutates git state, or spawns agents.
- **PATH & preflight:** checks `PATH` then `/opt/homebrew/bin/codex`. Verify once if uncertain: `codex --version` (sandboxed) and `codex login status` (`BypassSandbox: true`). Launch with `BypassSandbox: true` (when exposed) on the single literal `dispatch_codex.py <run.json>` command; keep `--parse` sandboxed.
- **Why `--ignore-rules --ignore-user-config` are mandatory:** Codex's `~/.codex/rules/default.rules` can contain broad `allow` entries that execute commands outside `sandbox_mode="read-only"`, and `~/.codex/config.toml` triggers desktop `notify` hooks and local memories. `dispatch_codex.py` forces `--ignore-rules`, defaults `ignore_user_config: true`, and scrubs secret & `ANTIGRAVITY_*` env vars.

### Run JSON & operational caveats
```json
{
  "task": "ui-diff-astra-review",
  "generation": 1,
  "brief_revision": 1,
  "action": "start",
  "workspace": "/abs/path/to/repo",
  "brief": "/abs/scratch/ui-diff-astra-review.g1.brief.txt",
  "artifact_dir": "/abs/scratch/artifacts",
  "model": "gpt-6.2-astra",
  "effort": "high",
  "permission_mode": "read-only"
}
```
- **Live-web sweep:** add `"purpose": "frontier-sweep"`, `"web_search": "live"`, and `"model": "gpt-6.2-sol"` (workhorse) or `"gpt-6.2-astra"` (hard judgment). **Always instruct sweep legs: use native live web search only; do NOT run `gh` or `curl` inside the network-blocked `read-only` shell.**
- **Hard 2-round review cap:** on `purpose: "review"`, `generation >= 3` is refused unless `"allow_extra_review_round": true` is set after an explicit user ruling.
- **Read-only heredoc caveat:** under `sandbox_mode="read-only"`, shell heredocs (`<<EOF`) fail with `can't create temp file`. Do not put heredocs in Codex briefs.
- **Optional fields:** `images` (list of absolute screenshot paths passed via `-i`), `skip_git_repo_check` (outside git repos), `user_approved_max` (for `effort: "max"`).
- **Drain (sandboxed):**
  ```bash
  python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py --parse \
    /abs/scratch/artifacts/ui-diff-astra-review.g1.events.jsonl
  ```
  Requires `complete: true` (`turn.completed` emitted, no `turn.failed`, and non-empty `.last.md` — SIGINT leaves a 0-byte `.last.md`). Benign exit-`1` search/diff misses (`rg`, `grep`, `diff`, `git grep`) are tracked in `search_misses` separately from genuine `command_failures`; `web_search_count` verifies live queries ran on sweeps. `observed_model`/`observed_effort` stay `unknown` unless inspected in rollout.

## Deterministic Quiet Waves (`scripts/dispatch_wave.py`)

Runs 1–6 `.run.json` records (Claude, Codex, or mixed) at `--max-concurrency` ≤3 behind **one wake-up** and one JSON summary:
```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_wave.py --cleanup-temps \
  /abs/scratch/leg1.g1.run.json /abs/scratch/leg2.g1.run.json
```
- **Fail-closed preflight:** validates every record, checks for duplicate artifact targets, checks active Claude 429 cooldown, and runs `claude auth status --json` once before launching any leg (exits `2` with zero launches on failure).
- **Runtime auth abort:** if any Claude leg finishes with `auth_error: true`, queued Claude legs skip launch automatically (`claude_auth_error: true` in the wave report) while Codex legs finish undisturbed.
- Forwards SIGINT/SIGTERM cleanly to active children and runs `--parse --write-last --cleanup-temps` (Claude) / `--parse` (Codex) on every leg.

## Native Antigravity Subagents (`invoke_subagent`, `define_subagent`)

- **Always set `TypeName`, `Role`, `Model`, `Workspace`, and self-contained `Prompt`:**
  - `research` (`Workspace: "inherit"`): read-only offline recon (`flash_lite` for bulk extraction, `flash` for bounded surveys).
  - `self`: mechanical edits (`flash`, only when passing the latitude test below), bounded native builds (`pro`), hard isolated legs (`inherit` — tracks active lead).
  - `define_subagent`: custom roles (e.g., `EnableMCPTools: true` or Claude-429 failover writer with `EnableWriteTools: true`). Keep `EnableSubagentTools: false` on all leaves.
- **Workspace rules:**
  - Use `Workspace: "share"` for new concurrent native writes. Instruct `"share"` writers: ***"Commit ONLY to your isolated worktree's current HEAD — do NOT create custom branches — and return the exact commit SHA."*** Always `git show`/`git cherry-pick` needed commits **before** `manage_subagents("kill")` (killing deletes branched workspaces), then kill to clean up.
  - Use `Workspace: "inherit"` for read-only legs AND for **Claude-429 failover writers** targeting pre-created linked git worktrees (`../<repo>-wt-<task>`), confining edits strictly to that absolute path in the prompt.
- **Mechanical latitude test (all 3 must be yes to use `flash`/`flash_lite` for writes):** (1) deterministic compiler/linter/test catches failure, (2) brief leaves zero design choices, (3) failures are loud (not persistence/concurrency/security/finality). Otherwise start at `pro` or headless Opus.

### Starting rung by failure catcher

| Failure catcher | Starting rung | Retry rung |
|---|---|---|
| Cheap mechanical check + passes latitude test | Native `flash` (`flash_lite` read-only) | Native `pro` |
| Tests / build catch failure, needs judgment | Native `pro` or Opus `medium` | Native `inherit` or Opus `xhigh` |
| React / UI / interaction taste | Headless `claude-opus-5-5` `xhigh` | One Opus `xhigh` retry after premise fix, then Lead decides |
| Silent-failure domain (persistence, concurrency, security, finality, live writes) | Strong builder + mandatory cross-family review (`claude-opus-5-5` `medium` or `gpt-6.2-astra` `high`) | Retry rung (`xhigh`); Lead owns contract & final ruling |
| Architecture framing, tradeoffs, multi-PR plans | Headless `claude-fable-5-2` `medium` (or `high`) | Lead synthesizes and decides |

### Scratchpad layout (full orchestration)
Store state in `<appDataDir>/brain/<conversation-id>/scratch/gravity-orchestrator/`:
- `manifest.json` / `manifest.md` — updated via `scripts/manifest.py` at wave boundaries only (never overwrite by hand).
- `threads/<project>--<topic>.md` — Lead-owned workstream memory for multi-session handoffs (inlined into briefs; never `--add-dir` on write legs).
- `<task>.g<gen>.{brief.txt,run.json}` and `artifacts/<task>.g<gen>.{dispatch.json,settings.json,events.jsonl,stderr,last.md,review.md}`.
