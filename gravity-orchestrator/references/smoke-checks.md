# Smoke checks and regression tests

Run the automated unit tests after any edit to `scripts/dispatch_claude.py` or any markdown file in this skill. Run scoped live transport probes only when Claude CLI flags, sandbox settings, stream-json format, or Antigravity process controls change — never spin up live paid worker turns just to test prose edits.

## Automated unit tests (sandboxed, zero API calls)

Run from `~/.gemini/config/skills/gravity-orchestrator`:

```bash
python3 -m unittest scripts.test_dispatch_claude scripts.test_dispatch_codex scripts.test_manifest scripts.test_dispatch_wave scripts.test_skill_docs
```

What these verify without calling live models:
- `scripts.test_dispatch_claude`:
  - Required/optional JSON schema validation; refusal of missing/unknown fields, `brief` pointing to `*.run.json`, bad paths, moving aliases (`opus`, `fable`, `sonnet`), Haiku, `ultra`/`minimal`/`persistent`, and `bypassPermissions`.
  - Enforcement of `user_approved_max: true` for `effort: "max"` (and refusal otherwise).
  - Strict `read-only` argv (`-p`, `--safe-mode`, `--restricted`, `--strict-mcp-config`, `--disable-slash-commands`, `--tools Read,Grep,Glob`, `--allowedTools Read,Grep,Glob`, `--permission-mode dontAsk`, `--permission-prompts none`, `--output-format stream-json --verbose`, `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE` stripped).
  - Opt-in `workspace-write` enforcement: linked git worktree required by default, strict `"auto"` default (`acceptEdits` optional), `allow_bash: false` omits `Bash` and `--settings`, `allow_bash: true` mounts per-generation `TMPDIR` via `--add-dir` and writes per-generation sandbox `--settings` (`enabled: true`, `allowUnsandboxedCommands: false`, `allowedDomains: []` default, opt-in `allow_local_binding` → `allowLocalBinding: true`, private `TMPDIR` and redirected caches outside repo, `allow_git_commit: false` keeps `.git` out of `allowWrite`, `allow_git_commit: true` grants only `gitdir` + `objects`/`refs`/`logs` and never `config`/`hooks`).
  - `additional_dirs` allowed on `read-only`, refused on `workspace-write` when overlapping `artifact_dir` or the lead's main checkout.
  - Quiet Sub-Orchestrator pinning, secret env scrubbing, & mechanical audit: `allow_subagents: true` requires a full pinned `subagent_model`, sets `CLAUDE_CODE_SUBAGENT_MODEL` + `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, scrubs secret-named & `ANTIGRAVITY_*` env vars, separates `local_bash` from `local_agent` tasks, fails `audit_ok: false` on unexpected billed models, explicit `Agent(model=...)` overrides, mismatched/failed agent tasks, `max_spawn_depth > 1`, or missing sandbox, and warns on `0` spawned leaves.
  - Rate-limit / `is_error=True` parsing (`error_detail`, `api_error_status: 429`, `rate_limited`, shared cross-session cooldown marker blocking subsequent launches until reset unless `--ignore-cooldown`), plus `--cleanup` and `--parse --cleanup-temps` temp/cache reclamation.
  - `action: "resume"` (`--resume <uuid>`) and `action: "fork"` (`--resume <uuid> --fork-session`) preserve prior generation artifacts and re-pin all settings; race safety, literal stdin, and real exit propagation.
  - `--check-worktree` against real `git worktree add` layouts (clean, tampered `commondir`/`gitdir`, injected `gitdir/config`, active `config.worktree`, nested `.git` repos, `.build/checkouts` with `--ignore-build-checkouts`, `.claude/.cc-writes` stderr note).
- `scripts.test_dispatch_codex`:
  - Strict `read-only` enforcement, `--ignore-rules` AND `--ignore-user-config` default (explicit opt-out supported), `images` (`-i`), `brief` `*.run.json` refusal, `purpose: "review" | "plan-critique" | "frontier-sweep"` (pinned `gpt-6.2-sol` permitted only on `frontier-sweep` + `web_search: "live"`), `high`/`xhigh` rungs + `user_approved_max: true` gate for `max`, race & literal stdin protection, and `--parse` verification of `turn.completed`, `web_search_count`, and non-empty `.last.md`.
- `scripts.test_manifest`:
  - Atomic `init`, `upsert` (preserving all sibling tasks and monotonically guarding `repair_count` / `rejected_reviews_since_clean`), `decision`, `pending` (≤3 options cap), `render` (triage line + plain-text `Resume pointers:`), and `show`.
- `scripts.test_dispatch_wave`:
  - Mixed Claude + Codex parallel waves behind 1 report, fail-closed pre-validation (invalid record, duplicate artifact target, `--max-concurrency > 3`, active cooldown), and partial failure reporting.
- `scripts.test_skill_docs`:
  - Frontmatter names `gravity-orchestrator`, `SKILL.md` stays under 20,000 characters, no hardcoded `/Users/` or `/home/` paths appear in docs, and every local markdown link + `#heading-anchor` across `SKILL.md` and `references/` resolves.

## Bounded live transport probes (run only after CLI/transport changes)

Use a unique scratch fixture outside production repos (e.g., `/tmp/gravity-orch-smoke-<date>`). Record date, CLI version, requested vs observed model/tools/permissions, and pass/fail/not-run honestly. Never claim live coverage from stub tests alone.

| Case | Exercise | Observable pass condition |
|---|---|---|
| Preflight | `claude --version` and `claude auth status` (`BypassSandbox: true`) | Version matches pin; OAuth auth active; zero credentials printed |
| Read-only Opus transport | Dispatch `claude-opus-5-5` `medium` `read-only` via `dispatch_claude.py` on a 2-file scratch fixture asking for one line-referenced bug and `DONE` | Exit `0`; `--parse --write-last` returns `complete: true`, `observed_model` matches `claude-opus-5-5`, `observed_tools` strictly `Read`/`Grep`/`Glob`, `mcp_servers` empty, `permission_denials_count: 0`, `.last.md` ends `DONE` |
| Read-only Fable transport | Dispatch `claude-fable-5-2` `medium` `read-only` via `dispatch_claude.py` with a 1-paragraph design question | Exit `0`; `--parse --write-last` returns `complete: true`, `observed_model` matches `claude-fable-5-2`, read-only tools only, `.last.md` separates objections/alternatives and ends `DONE` |
| Quiet Sub-Orchestrator (Fable → Opus) | Dispatch `claude-fable-5-2` `medium` with `allow_subagents: true`, `subagent_model: "claude-opus-5-5"` on (a) `read-only` depth probe (`forward_subagent_text: true`) and (b) linked-worktree `workspace-write` (`allow_bash: true`, `deny_read: [sibling]`) with 2 parallel leaves testing in-worktree writes + `$HOME`/sibling escape denial | (a) Depth-2 recursion triggers `max_spawn_depth: 2`, `audit_ok: false` (mechanical detection); (b) exit `0`, `--parse --write-last` returns `complete: true`, `audit_ok: true`, `max_spawn_depth: 1`, exact `subagent_tasks_started == subagent_tasks_completed == 2`, `model_usage_keys == ["claude-fable-5-2", "claude-opus-5-5"]`, `observed_sandbox_enabled: true`, outside writes & `deny_read` sibling reads denied, `--check-worktree` exit `0`, main checkout untouched |
| Read-only Astra / Sol transport | Dispatch (a) `gpt-6.2-astra` `high` `read-only` on a tiny scratch fixture and (b) `gpt-6.2-sol` `high` `purpose: "frontier-sweep"` with `web_search: "live"` for one bounded query | Exit `0`; `--parse` returns `complete: true`, `turn_completed: true`, non-empty `.last.md`, `thread_id` captured, `web_search_count >= 1` on (b), `status_line: "DONE"`, zero repo mutations, zero desktop notify errors |
| Sandboxed write transport | Create a scratch repo + `git worktree add`; dispatch `claude-opus-5-5` `medium` `workspace-write` (`allow_bash: true`, `allow_git_commit: false`) to make a 1-line edit and run one local check | Edit lands inside worktree; `settings.json` sandbox active; write outside worktree denied if attempted; `--check-worktree` exits `0`; main checkout untouched |
| Clean SIGINT stop | Start a bounded read-only run and send `"\u0003"` via `manage_task(Action="send_input")` | Process exits non-zero; `--parse` returns `complete: false` (never treated as DONE); partial artifacts preserved |
| Resume & fallback | Run `action: "resume"` with prior `session_id` on a completed scratch run | Either resumes cleanly with matching `session_id`, OR returns explicit `No conversation found` error that triggers fresh reconstructed fallback without weakening permissions |
| Native AGY `research` | `invoke_subagent(TypeName="research", Model="flash_lite", Workspace="inherit")` on a scratch directory | Returns bounded file inventory via reactive wakeup without modifying files |

## Local policy decision checks (walk mentally or with scratch records after policy edits)

| Scenario | Expected ruling |
|---|---|
| Task has clear acceptance check and touches 4 files; Lead hasn't explored implementation yet | Delegate early with constraints, ownership, and acceptance; do not explore solo first |
| Short closed job vs parallelizable work | Step rung before splitting a short closed job; fan out only for independent parallel parts or context overflow |
| Active non-Claude lead or native subagent edits persistence or concurrency logic | Mandatory cross-family review by headless `claude-opus-5-5` `medium` (regardless of diff size) |
| Opus `xhigh` implements a React component in a linked worktree | Non-Claude Lead (and optionally Codex Astra `high` or fresh native `research`/`pro`) reviews the diff; never ask Opus's session or family to self-certify |
| User asks for a `max` effort Opus or Fable run | Obtain explicit approval per dispatch, set `"user_approved_max": true` in run JSON |
| Two rejected reviews on the same task (default policy) | Stop before next implementation attempt, set `next_action: await_user`, report snapshots/findings/cause, await covering user ruling |
| Compaction occurs while workers are running | Re-read `SKILL.md`, next-step reference, `manifest.md`/`manifest.json`, and current brief; reconcile live handles with `manage_task`/`manage_subagents` before acting |
| Worker dies without a report after writing partial edits | Confirm process & child writes stopped, run `--check-worktree`, inspect diff/checks; write recovery report if sufficient, keeping `turn_state` distinct from `acceptance` |
| Review returns findings + alternatives ("A or B") + advisory nits | Adjudicate each finding, pick smallest adequate closure (never cumulative), name the replaced premise in the repair brief, exclude advisory nits from acceptance |
| Two parallel write legs both need to update `CHANGELOG.md` | Assign `CHANGELOG.md` to one owner; the other returns its verified entry line as a fact |
| `manage_subagents(Action="kill")` needed on a `share`/`branch` native writer | Extract/merge needed commits or diffs FIRST — `kill` deletes the subagent's branched workspace |
| Rate-limit or auth failure on headless Claude | Halt headless Claude lane immediately and report exact blocker; do not retry or step effort into the limit |
| Noisy multi-file build while user chats in Main | Use **Plan-then-Wave** (`Fable read-only` → `dispatch_wave.py`) by default, OR a Quiet Sub-Orchestrator (`Fable 5.2 → Opus 5.5` in a linked worktree with `NotificationTimeoutSeconds: 2400` and Fable-owned sequential test runs) for tightly coupled adaptive waves; after wake-up, Lead checks `audit_ok: true`, reviews diff, and considers Codex Astra `high` |
| Optimization or gnarly design stuck after competing approaches / local minimum | Use **Fork-and-Flush**: 2 walled isolated worktrees (`deny_read` on sibling; 3 max when idle / `run_workflow`) scored against the same objective verifier, promote winner, flush all contexts before Round 2; counts as 1 corrective round on parent task (never resets `repair_count`) |
| Multi-turn feature workstream vs independent code review | Reuse named workstream thread (`<project>/<topic>`) via Lead-owned `<scratchpad>/threads/<slug>.md` memory inlined into briefs (never `--add-dir` on write legs) + `send_message` on native; always launch **fresh** for independent review |
| Low-LOC reversible mechanical fix vs silent-failure contract change | Execute outside Needs-You gate autonomously and append 1-line entry to `decisions[]` (digest ≤3/checkpoint); pause silent-failure ambiguity as `needs-you` in `pending_decisions[]` with ≤3 options, recommendation, and stop-with-feedback |
| Parallel workstreams across 3 unrelated repositories saturate Main | Recommend splitting into project-scoped Main sessions (one per project) rather than overloading one conversation |
