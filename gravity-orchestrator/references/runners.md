# Runners: Headless Claude, Codex, Waves, & Native AGY

Read before the first headless dispatch or native subagent wave in a session. Every headless Claude or Codex run goes through `scripts/dispatch_claude.py`, `scripts/dispatch_codex.py`, or `scripts/dispatch_wave.py` — never bare `claude -p` or `codex exec`. Run `--help` on any script for full CLI flags; invalid records exit `2` synchronously with exact field errors before creating artifacts.

*Verified locally on `claude-code 2.1.353`, `codex-cli 0.179.0`, and `agy 1.6.1`.*

## Headless Claude (`scripts/dispatch_claude.py`)

### Preflight & launch hygiene
- **PATH & auth:** `dispatch_claude.py` checks `PATH` then falls back to `~/.local/bin/claude`. Headless `claude -p` uses local OAuth/keychain auth — **never pass `--bare`**. Verify once per session if uncertain: `claude --version` and `claude auth status` (local JSON check, ~60ms, zero credentials printed).
- **Single literal launcher:** run each `dispatch_claude.py <run.json>` (or `dispatch_wave.py ...`) as its own single command — never chain `&&`, `;`, or `&` with the launcher. Keep worktree prep, `--parse`, `--check-worktree`, and tests separate.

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
- `allow_local_binding`: `true` when Seatbelt Bash tests bind localhost ports (HTTP/upload/MCP/CLI servers); inspect assigned test files for socket listeners *before* launch so runs do not end `BLOCKED`.
- `allow_local_ports`: list of integer localhost ports (`1..65535`, `sandbox.network.allowLocalPorts`, Claude Code `2.1.352+`) when tests only need to connect to specific localhost ports without full `allowLocalBinding`.
- `allowed_domains`: explicit domain allowlist when sandboxed Bash genuinely needs network access (default `[]`).
- `max_budget_usd`: positive spend cap (recommended on **all** `xhigh` builds — e.g. `12`–`15` — and Fable sub-orchestrators; client-side estimate, so leave headroom).
- `no_session_persistence`: passes `--no-session-persistence` (defaults `true` on fresh single-leg `read-only` starts since `artifact_dir` already records `events.jsonl`; defaults `false` on `workspace-write`, `allow_subagents`, named sessions, and `resume`/`fork` — set `false` explicitly if you plan to resume a read-only thread).
- `user_approved_max`: `true` required whenever `effort: "max"`.
- `allow_extra_review_round`: `true` required on `read-only` legs when `generation >= 3` (only after explicit user ruling).
- `require_worktree`: default `true` on `workspace-write`; set `false` only for explicitly non-git targets.

### macOS Seatbelt toolchain matrix
Pick `allow_bash`, `allow_local_binding`, and host-verified splits before dispatch so workers do not burn turns on unfixable Seatbelt blocks:

| Target toolchain | Claude config | Who runs build/tests |
|---|---|---|
| **SwiftPM, Xcode, iOS Simulator, VideoToolbox / HEVC** | `allow_bash: false` | **Lead on host** (`swift test --scratch-path "$TMPDIR/..."`, `xcodebuild`) — macOS Seatbelt blocks nested SwiftPM `sandbox-exec`, Darwin `/var/folders/.../T`, and hardware encoders |
| **macOS native FSEvents watchers or setuid tools (`/bin/ps`)** | Run pure unit tests in Seatbelt; move native watcher / `/bin/ps` tests out of assigned worker checks | **Lead on host** — Seatbelt denies native FSEvents delivery and setuid process-inspection exec |
| **Rust / Node / Python with localhost HTTP, upload, MCP, or CLI tests** | `write_mode: "auto"`, `allow_bash: true`, `allow_local_binding: true` (or `allow_local_ports: [...]`) | Worker runs unit + loopback tests inside Seatbelt; Lead runs integration checks |
| **Rust / Node / Python pure unit tests or UI static checks** | `write_mode: "auto"`, `allow_bash: true`, `allow_local_binding: false` | Worker writes scratch scripts to `$GRAVITY_SCRATCH_DIR` (auto `--add-dir`) and runs offline checks |

### What `dispatch_claude.py` enforces & `--parse` audit
- **Hardened flags:** `--safe-mode --restricted --strict-mcp-config --disable-slash-commands --permission-prompts none --output-format stream-json --verbose`, scrubs secret-named & `ANTIGRAVITY_*` env vars, strips `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE`, and on `workspace-write` + `allow_bash: true` generates a strict Seatbelt `--settings` file (`sandbox.enabled: true`, `allowUnsandboxedCommands: false`, private per-gen `TMPDIR` mounted via `--add-dir` and exported as `$GRAVITY_SCRATCH_DIR`, private package caches, `denyRead` on `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.netrc`, `~/.config/gh`, `~/.kube`, `~/.docker/config.json`). Keep `write_mode: "auto"` (strict default; `Bash` is never blindly pre-allowed). Do **not** pass `--exclude-dynamic-system-prompt-sections` on linked worktrees (measured to *increase* cache writes on worktrees).
- **Local OAuth preflight, scoped 429 cooldown, & brief leak check:** checks active cross-session 429 cooldown for the requested model family (Fable-only weekly caps block Fable without blocking Opus; `five_hour`/`seven_day` caps block all Claude), runs `claude auth status --json` before launch (`--ignore-cooldown` overrides cooldown), and warns in the launch receipt if a linked-worktree write brief references the lead's main checkout path.
- **Sub-orchestrator pinning:** `allow_subagents: true` pins `CLAUDE_CODE_SUBAGENT_MODEL` + `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`. Always instruct Fable NEVER to pass `model:` on `Agent` calls and to fan out parallel leaves in one foreground tool turn.
- **Drain & cleanup in one call:**
  ```bash
  python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py --parse --write-last --cleanup-temps \
    /abs/scratch/artifacts/task1.g1.events.jsonl
  ```
  - Verifies `complete: true` (recovers final non-empty success text across trailing 0-turn async-subagent housekeeping results), `audit_ok: true` (pinned models, zero `Agent(model=...)` overrides, `observed_sandbox_enabled: true` on Bash write legs, matched/completed subagent tasks separate from `local_bash`, `max_spawn_depth <= 1`), surfaces quota telemetry (`five_hour_utilization`, `seven_day_utilization`, `rate_limit_status`, `usage_scopes_at_limit`) + `audit_warnings` (including ≥85% quota pressure or `0` spawned leaves), and classifies transient `network_error: true` (`ENOTFOUND`/`ECONNRESET`).
  - On 429 (`rate_limited: true`), writes a scoped cooldown (`rate_limit_scope`: model family or `all`). On OAuth failure (`auth_error: true`), flags `audit_ok: false` + `audit_issues` so the Lead halts Claude and asks the user to run `claude auth login`.
  - Clean stop: `manage_task("send_input", TaskId=..., Input="\u0003")` (`kill` only if SIGINT fails and task is `RUNNING`). Start follow-ups fresh with inlined summary; never resume poisoned context.
  - Note: Claude Code leaves untracked `.claude/.cc-writes` dirs (sometimes nested in subdirs) — remove via `--check-worktree --clean-cc-writes`.

## Headless Codex (`scripts/dispatch_codex.py`)

### Role, preflight, & flags
- **Strictly read-only OpenAI engine** (`gpt-6.3-astra` for code review; `gpt-6.2-sol` or `gpt-6.3-astra` for live-web sweeps). Never edits files, mutates git state, or spawns agents. Keep single-turn prompts compact (`gpt-6.3-astra` applies 2× input / 1.5× output tiered pricing above 272K input tokens) and enforce `CONFIRMED` vs `PLAUSIBLE` grounding.
- **PATH & preflight:** checks `PATH` then `/opt/homebrew/bin/codex`. Verify once if uncertain: `codex --version` and `codex login status`. Launch each `dispatch_codex.py <run.json>` as a single literal command.
- **Hardened flags (`codex-cli 0.179.0`):** `dispatch_codex.py` invokes `codex exec` with `-c approval_policy="never"` (silences non-interactive approval warnings/rejections — top-level `-a never` does not propagate to `exec` in `0.179.0`), passes `-s read-only --no-subagents` on fresh `start` runs (`multi_agent` is otherwise on by default; `0.179.0` rejects `--no-subagents` on `resume`/`fork`, which fall back to `-c sandbox_mode="read-only"`), forces `--ignore-rules`, defaults `ignore_user_config: true` (blocks `~/.codex/rules/default.rules` escapes and `~/.codex/config.toml` notify hooks/memories), and scrubs secret & `ANTIGRAVITY_*` env vars.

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
  "model": "gpt-6.3-astra",
  "effort": "medium",
  "permission_mode": "read-only"
}
```
- **Effort ladder (mirrors Fable):** start standard Claude-diff reviews and `g2` deltas at `gpt-6.3-astra` `medium`; step up to `high` for silent-failure domain reviews, multi-PR plan critiques, or hard judgment sweeps (`xhigh` stays allowed for rare explicit escalations but is off the default ladder).
- **Live-web sweep:** add `"purpose": "frontier-sweep"`, `"web_search": "live"`, and `"model": "gpt-6.2-sol"` (`medium` routine / `high` thorough — 4× cheaper per token, 500K context) or `"gpt-6.3-astra"` (`medium`/`high` for hard judgment). **Always instruct ALL Codex legs (reviews and sweeps): do NOT run `gh` or `curl` inside the network-blocked `read-only` shell.**
- **Hard 2-round review cap:** on `purpose: "review"`, `generation >= 3` is refused unless `"allow_extra_review_round": true` is set after an explicit user ruling.
- **Read-only heredoc caveat:** under `read-only`, shell heredocs (`<<EOF`) fail with `can't create temp file`. Do not put heredocs in Codex briefs.
- **Optional fields:** `images` (list of absolute screenshot paths passed via `-i`), `ephemeral` (passes `--ephemeral` to skip `~/.codex/sessions/` rollout files; defaults `true` on fresh `start` runs since `artifact_dir` already captures `events.jsonl` and `last.md`, and `false` on `resume`/`fork` — set `false` explicitly to keep a resumable rollout), `skip_git_repo_check` (outside git repos), `user_approved_max` (for `effort: "max"`).
- **Drain:**
  ```bash
  python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py --parse \
    /abs/scratch/artifacts/ui-diff-astra-review.g1.events.jsonl
  ```
  Requires `complete: true` (`turn.completed` emitted, no `turn.failed`, and non-empty `.last.md` — SIGINT leaves a 0-byte `.last.md`) AND `audit_ok: true` (`subagent_calls: 0`). Separates JSONL `severity: "warning"` items into `warnings` vs `errors`, tracks benign exit-`1` search/diff misses in `search_misses` separately from `command_failures`, and reports `web_search_count`. `observed_model`/`observed_effort` stay `unknown` unless inspected in rollout.

## Deterministic Quiet Waves (`scripts/dispatch_wave.py`)

Runs 1–6 `.run.json` records (Claude, Codex, or mixed) at `--max-concurrency` ≤3 behind **one wake-up** and one JSON summary:
```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_wave.py --cleanup-temps \
  /abs/scratch/leg1.g1.run.json /abs/scratch/leg2.g1.run.json
```
- **Fail-closed preflight:** validates every record, checks for duplicate artifact targets, checks active Claude cooldown per leg model family, and runs `claude auth status --json` once before launching any leg (exits `2` with zero launches on failure).
- **Runtime auth & rate-limit abort:** if any Claude leg finishes with `auth_error: true`, queued Claude legs skip launch (`claude_auth_error: true`); if any Claude leg finishes with `rate_limited: true`, queued Claude legs in the affected scope (`all` or model family) skip launch (`claude_rate_limited: true`) while Codex legs (and unaffected model families) finish undisturbed.
- Forwards SIGINT/SIGTERM cleanly to active children and runs `--parse --write-last --cleanup-temps` (Claude) / `--parse` (Codex) on every leg. Ingest the JSON report directly with `manifest.py sync-wave`.

## Native Antigravity Subagents (`invoke_subagent`, `define_subagent`)

- **Use explicit model pins (never opaque `flash_lite` / `flash` / `pro` aliases, which silently resolved to Hydrogen); skip Carbon and Hydrogen:**
  - `research` (`Workspace: "inherit"`): read-only offline recon — **`Gemini Helium (Medium)`** (floor: fast recon, file mapping, bulk extraction) → **`Gemini Helium (High)`** (thorough bounded repo surveys).
  - `self`: mechanical edits passing the latitude test → **`Gemini Helium (High)`**; standard bounded native builds & **Claude-429 failover** writers → **`Gemini Helium (XHigh)`**; hard multi-invariant native legs → **`Gemini Neon (High)`**; peak / match active lead → **`inherit`** (or `Gemini Neon (XHigh)` only when `Neon (High)` isn't enough).
  - `define_subagent`: custom roles (e.g., `EnableMCPTools: true` or Claude-429 failover writer with `EnableWriteTools: true`). Keep `EnableSubagentTools: false` on all leaves.
- **Workspace rules:**
  - Use `Workspace: "share"` for new concurrent native writes. Instruct `"share"` writers: ***"Commit ONLY to your isolated worktree's current HEAD — do NOT create custom branches — and return the exact commit SHA."*** Always `git show`/`git cherry-pick` needed commits **before** `manage_subagents("kill")` (killing deletes branched workspaces), then kill to clean up.
  - Use `Workspace: "inherit"` for read-only legs AND for **Claude-429 failover writers** targeting pre-created linked git worktrees (`../<repo>-wt-<task>`), confining edits strictly to that absolute path in the prompt.
- **Mechanical latitude test (all 3 must be yes to use `Gemini Helium (High)` for writes):** (1) deterministic compiler/linter/test catches failure, (2) brief leaves zero design choices, (3) failures are loud (not persistence/concurrency/security/finality). Otherwise start at `Gemini Helium (XHigh)` or headless Opus.

### Starting rung by failure catcher

| Failure catcher | Starting rung | Retry rung |
|---|---|---|
| Cheap mechanical check + passes latitude test | `Gemini Helium (High)` (`Gemini Helium (Medium)` for read-only recon) | `Gemini Helium (XHigh)` |
| Clear-scope build with tests / build catcher | `Gemini Helium (XHigh)` or Opus `medium` | `Gemini Neon (High)` or Opus `high` |
| Bugfix, edge-case verification, or deep review | Opus `high`, `Gemini Neon (High)`, or `gpt-6.3-astra` `medium` → `high` (Claude diffs) | Opus `xhigh`, `inherit` (`Neon XHigh`), or Lead adjudication past Astra `high` |
| React / UI / interaction taste | Headless `claude-opus-5-5` `xhigh` | One Opus `xhigh` retry after premise fix, then Lead decides |
| Silent-failure domain (persistence, concurrency, security, finality, live writes) | Strong builder (`Opus high`/`xhigh` or `Gemini Neon (High)`) + mandatory cross-family review (`claude-opus-5-5` `medium`/`high` or `gpt-6.3-astra` `high`) | Step up rung (`Opus xhigh` / `inherit`); Lead owns contract & final ruling |
| Architecture framing, tradeoffs, multi-PR plans | Headless `claude-fable-5-2` `medium` (or `high`); `gpt-6.3-astra` `high` on Claude 429 | Lead synthesizes and decides |

### Scratchpad layout (full orchestration)
Store state in `<appDataDir>/brain/<conversation-id>/scratch/gravity-orchestrator/`:
- `manifest.json` / `manifest.md` — updated via `scripts/manifest.py` at wave boundaries only (never overwrite by hand).
- `threads/<project>--<topic>.md` — Lead-owned workstream memory for multi-session handoffs (inlined into briefs; never `--add-dir` on write legs).
- `<task>.g<gen>.{brief.txt,run.json}` and `artifacts/<task>.g<gen>.{dispatch.json,settings.json,events.jsonl,stderr,last.md,review.md}`.
