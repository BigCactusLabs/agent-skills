# Headless Codex reviewer, plan critic, & live-web sweep (`codex exec`)

Read before the first Codex dispatch in a session, and again after any compaction. Every headless Codex review, plan critique, or frontier sweep runs through `scripts/dispatch_codex.py` — never run bare `codex exec` (which loads `~/.codex/rules/default.rules` and `~/.codex/config.toml` memories/notify hooks and can escape `read-only`) or bare `codex review --base` (which rejects a custom brief/contract).

## Role and boundary

- **Cross-family OpenAI read-only engine** (`gpt-6.2-astra` for review & plan critique, `gpt-6.2-sol` for live-web sweeps — independent of both the active Antigravity lead and Anthropic Claude Opus/Fable).
- **Strictly read-only, config-isolated, & env-scrubbed:** `dispatch_codex.py` refuses any `permission_mode` other than `"read-only"`, scrubs secret-named & `ANTIGRAVITY_*` env vars before `execve`, passes `--ignore-rules` AND `--ignore-user-config` by default (preventing `~/.codex/config.toml` memory lookups and desktop `notify` hooks while preserving `$CODEX_HOME` auth), and enforces `-c sandbox_mode="read-only"` on `start`, `resume`, and `fork`. It never edits files, mutates git state, spawns agents, or posts external PR reviews.
- **When to reach for `dispatch_codex.py`:**
  - **Code review (`purpose: "review"`, default):** reviewing Claude/Opus/Fable-authored diffs alongside a non-Claude Lead, high-stakes / silent-failure milestones, visual UI review (attaching screenshots via `"images": [...]`), or Claude-429 failover.
  - **Plan & architecture stress-test (`purpose: "plan-critique"`):** adversarial review of a multi-PR plan, migration spec, or docs reorganization (especially paired with Fable or when Claude is in 429 cooldown).
  - **Live-web frontier sweep (`purpose: "frontier-sweep"`, requires `"web_search": "live"`):** independent cross-model web sweep for `/frontier-search` (permits pinned `gpt-6.2-astra` for hard judgment or pinned `gpt-6.2-sol` for workhorse sweeps; never duplicate an active sweep's queries inline while it runs).
- **Rungs:** `gpt-6.2-astra` at **`high`** (default rung); **`xhigh`** as a retry if `high` fell short; **`max`** is user-gated per dispatch (`"user_approved_max": true`). Lower efforts (`low`, `medium`) and Luna/Terra models are always refused; `gpt-6.2-sol` is refused unless `"purpose": "frontier-sweep"` and `"web_search": "live"` are explicitly set.

## Preflight and Antigravity sandbox rule

- **PATH:** `codex` is commonly installed at `/opt/homebrew/bin/codex` on macOS; `dispatch_codex.py` checks `PATH` first and falls back there.
- **Preflight (once per session if unverified):** `codex --version` (sandboxed) and `codex login status` (`BypassSandbox: true`; never print credentials).
- **Antigravity sandbox boundary (CRITICAL):**
  - When your AGY session has Terminal Sandbox enabled (`run_command` exposes `BypassSandbox`), set `BypassSandbox: true` **only** on the single `dispatch_codex.py <run.json>` call (needs `~/.codex` auth state and OpenAI/ChatGPT API network access), and keep all prep, diff capture, and `--parse` calls sandboxed (`BypassSandbox: false`). When Terminal Sandbox is disabled (`BypassSandbox` is absent from `run_command`'s schema), omit the parameter.
  - Never chain prep commands with `dispatch_codex.py` (`&&`, `;`, `&`). Keep the launch command literal and prefix-matchable:

```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py /abs/scratch/TASK.g1.run.json
```

Checked locally on **`codex-cli 0.173.0`** (2026-12-06 `--help` check on `exec`, `exec resume`, and `exec fork`, plus live bounded smoke probes through `dispatch_codex.py` and `dispatch_wave.py`): `exec`, `exec resume`, and `exec fork` all accept `--ignore-rules`, `--ignore-user-config`, `-m`, `-c`, `--json`, `--output-last-message`, `--output-schema`, and `--skip-git-repo-check`. Live probes verified:
- Read-only `gpt-6.2-astra` `high` review (`--ignore-rules --ignore-user-config`): exit `0`, `turn_completed: true`, `turn_failed: false`, `thread_id` captured, non-empty `.last.md`, `status_line: "DONE"`, `command_failures: 0`, `errors: []`.
- Read-only `gpt-6.2-sol` `high` `purpose: "frontier-sweep"` with `web_search: "live"` (`--ignore-rules --ignore-user-config`): exit `0`, `web_search_count: 1`, `turn_completed: true`, `turn_failed: false`, non-empty `.last.md`, `status_line: "DONE"`, `command_failures: 0`, `errors: []`, zero desktop notify errors.
Recheck flags after major CLI upgrades.

## Why `--ignore-rules` is mandatory

Codex's execpolicy `.rules` files (such as `~/.codex/rules/default.rules`) can contain broad `allow` prefix rules (`rm`, `cp`, `mv`, `touch`, `git`, `python3`, etc.) that run matching simple commands **outside the sandbox** — even under `sandbox_mode="read-only"`. Passing `--ignore-rules` on every action guarantees read-only commands stay inside Codex's OS sandbox.

## Run JSON contract

Write one fresh generation record under `<scratchpad>/<task>.g<gen>.run.json`:

```json
{
  "task": "ui-diff-codex-review",
  "generation": 1,
  "brief_revision": 1,
  "action": "start",
  "workspace": "/abs/path/to/repo",
  "brief": "/abs/scratch/ui-diff-codex-review.g1.brief.txt",
  "artifact_dir": "/abs/scratch/artifacts",
  "model": "gpt-6.2-astra",
  "effort": "high",
  "permission_mode": "read-only"
}
```

| Field | Required | Rules |
|---|---|---|
| `task` | Yes | `[A-Za-z0-9][A-Za-z0-9._-]*` (no `/`) |
| `generation` | Yes | Positive integer (`>= 1`); exclusive `"x"` marker prevents overwrites |
| `brief_revision` | Yes | Positive integer (`>= 1`) |
| `action` | Yes | `"start"`, `"resume"`, or `"fork"` |
| `workspace` | Yes | Absolute existing directory (checkout/worktree at the reviewed revision) |
| `brief` | Yes | Absolute existing non-empty file (refuses `*.run.json` typos); fed literally on stdin |
| `artifact_dir` | Yes | Absolute path; receives `<task>.g<gen>.{dispatch.json,events.jsonl,stderr,last.md}` |
| `model` | Yes | Pinned full Astra ID (`gpt-6.2-astra`); pinned `gpt-6.2-sol` permitted ONLY when `purpose: "frontier-sweep"` + `web_search: "live"` |
| `effort` | Yes | `"high"` (default), `"xhigh"` (retry), or `"max"` (requires `user_approved_max: true`) |
| `permission_mode` | Yes | Strictly `"read-only"` (writes and bypass modes refused) |
| `purpose` | Optional | `"review"` (default), `"plan-critique"`, or `"frontier-sweep"` (requires `web_search: "live"`) |
| `thread_id` | On `resume`/`fork` | Exact UUID from `thread.started`; forbidden on `start` |
| `user_approved_max` | When `effort: "max"` | Boolean `true` required for `"max"` |
| `web_search` | Optional | `"disabled"` (default), `"cached"`, or `"live"` |
| `images` | Optional | List of absolute existing image file paths passed via `-i` (e.g., UI screenshots for visual review) |
| `output_schema` | Optional | Absolute path to JSON Schema file (`--output-schema`) |
| `skip_git_repo_check` | Optional | Boolean (default `false`; set `true` only outside git repositories) |
| `ignore_user_config` | Optional | Boolean (**default `true`**; passes `--ignore-user-config` so `~/.codex/config.toml` memories and desktop `notify` hooks stay disabled while `$CODEX_HOME` auth still works) |

## Launch, supervision, and draining

1. **Launch** via `run_command` with `BypassSandbox: true` (when exposed), `WaitMsBeforeAsync: 5000`, `NotificationTimeoutSeconds: 600` (or `900` for `xhigh`/large diffs).
   - Refused records exit `2` synchronously; live launches print one JSON receipt (`dispatch`, `pid`, `events`, `last_message`, `stderr`) and background under an AGY `TaskId`. Record `TaskId` via `manifest.py upsert`.
2. **Wait reactively:** finish any useful independent lead work (never duplicate an active sweep's queries inline), then end your turn. Never poll `manage_task(Action="status")` in a loop.
3. **Drain in one sandboxed call** (`BypassSandbox: false`):

```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py --parse \
  /abs/scratch/artifacts/ui-diff-codex-review.g1.events.jsonl
```

`--parse` returns compact JSON with `thread_id`, `turn_completed`, `turn_failed`, `last_message`, `last_message_chars`, `complete`, `status_line`, `command_failures`, `web_search_count` (confirms live web queries actually ran on `frontier-sweep` legs), `usage`, and `errors`, exiting `0` only if every parsed stream is complete.

**Completion criteria:** process exit `0` + `--parse` `complete: true` (`turn.completed` emitted, no `turn.failed`, and `.last.md` has non-empty content) + Lead adjudication of `.last.md`. Remember `codex-cli 0.172.0+` writes a **zero-byte** `.last.md` when stopped by SIGINT, so file existence alone is never completion. `codex exec` JSONL does not expose applied model/effort; keep `observed_model` / `observed_effort` as `unknown` unless inspected in the local rollout.

## Stopping, resuming, forking, and read-only caveats

- **Clean stop (SIGINT):** `manage_task(Action="send_input", TaskId=..., Input="\u0003")`. Codex exits `1` with no `turn.completed` and a zero-byte `.last.md` — record as stopped, not a failed review. Use `manage_task(Action="kill")` only if SIGINT fails to exit.
- **Resume / fork:** wait for the prior run to stop, bump `generation`, set `action: "resume"` or `"fork"` with the exact `thread_id` UUID, and re-pin `model`, `effort`, and `permission_mode: "read-only"`. Note: since `codex-cli 0.172.0`, `exec resume` runs in the thread's saved working directory regardless of `workspace`, while `exec fork` runs in `workspace` (so resume in the same tree, or fork to inspect a different checkout). For a new independent review round on a changed snapshot, start a fresh thread (`action: "start"`).
- **`read-only` heredoc caveat (`0.172.0+`):** under `sandbox_mode="read-only"`, shell heredocs (`<<EOF`) fail with `can't create temp file for here document` in zsh, `/bin/sh`, and `/bin/bash`. Do not put heredocs in the reviewer brief's verification commands; Codex can run read-only `git diff`, `git show`, `rg`, `sed`, and file reads directly without heredocs.
- **No `codex review` replacement:** if you specifically need an unbriefed `codex review --base main`, know that it rejects custom prompts and writes a large transcript; default to `dispatch_codex.py` (`codex exec` read-only) so every review carries the contract, snapshot, prior finding IDs, and status clause.
