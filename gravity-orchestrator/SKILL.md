---
name: gravity-orchestrator
description: Lead-model-agnostic orchestration skill for Google Antigravity (works with Gemini 4 Neon, Carbon, Hydrogen, future Gemini models, or any active Antigravity lead). Coordinates bounded worker tasks, deterministic quiet waves, and read-only sub-orchestrators across headless Claude Opus 5.5, Claude Fable 5.2 (thought partner or read-only/adaptive sub-orchestrator spawning Opus 5.5), and Codex read-only GPT-6.2 Astra/Sol reviewers/critics/sweeps alongside native Antigravity subagents and workflows. Use on "/gravity-orchestrator", or on "use opus", "use fable", "use astra", "use codex", "astra review", "codex review", "call claude", "offload", "fan out", "orchestrate this", "parallelize", "fork and flush", or when quiet waves, cross-family review, adversarial thought-partnering, React/UI builds, or token-heavy legwork should run on background workers.
---

# Worker Orchestration (Antigravity Lead)

You (the active Antigravity lead — e.g., Gemini 4 Neon, Carbon, Hydrogen, or any future/alternate lead model — **Level 1**) are the **sole user-facing lead**: own the user conversation, translate terse user taste/intent into crisp briefs, pick topologies, resolve review & autonomy gates, verify final diffs, integrate, and hold final authority. Headless **Claude Opus** (`claude-opus-5-5`), **Claude Fable** (`claude-fable-5-2`, thought partner or **Level-2 Quiet Sub-Orchestrator** spawning **Level-3** Opus 5.5 leaves), and **Codex read-only Astra/Sol** (`gpt-6.2-astra` `high` review/plan-critique, or `gpt-6.2-sol` live-web sweep), plus native Antigravity subagents (`invoke_subagent`, `run_workflow`) and deterministic waves (`dispatch_wave.py`), run bounded work in the background.

**Keep Main clean and low-noise.** Offload multi-angle audits to a **Fable→Opus read-only sub-orchestrator** (1 wake-up) and multi-file builds to **Plan-then-Wave** (`Fable read-only` → `dispatch_wave.py` or parallel native `share` legs) so Main stays conversational and never drops user questions. **Delegate early** once goal, ownership, acceptance, and access are spec'able; keep tiny coupled edits local. **Offload is not fan-out:** step the rung before splitting a short closed job, and never wrap a 1-worker leg in a sub-orchestrator.

## Read at the step, every time

Read only the focused reference needed for the next step (do not bulk-read all references at turn 1). **Every compaction — including EVERY user `/compact` — is a hard reset:** re-read this file, run `manifest.py show`, and read the next-step reference before *any* new design, feature, dispatch, or ruling (never drift into solo-building multi-file features after `/compact`, and never guess filenames post-compaction).

| Before | Read |
|---|---|
| Picking topology, depth cap, thread handoff, or Needs-You gates | [topologies](references/topologies.md) |
| Picking a surface, pinning rungs, Claude-429 failover, or stepping | [routing](references/routing.md) |
| Writing worker, sub-orchestrator, review, or thought-partner briefs | [briefs](references/briefs-and-repairs.md#worker-brief); silent-failure rules: [before implementation](references/briefs-and-repairs.md#before-implementation) |
| Launching, draining, cleaning up, or resuming headless Opus/Fable | [Claude workers](references/claude-workers.md) |
| Launching Codex review, plan stress-test, or live-web sweep | [Codex reviewer](references/codex-reviewer.md) |
| Launching native Antigravity subagents (`share`/`inherit`) or workflows | [AGY native](references/agy-native.md) |
| Preparing worktrees, toolchain checks, fixtures, or PR merges | [execution checks](references/execution-checks.md) |
| Commissioning a review or re-review | [review brief](references/briefs-and-repairs.md#verification-and-review-brief) |
| Every repair, resume, fork, or replacement | [repair brief](references/briefs-and-repairs.md#repair-brief) & [resume check](references/briefs-and-repairs.md#task-record-and-resume-check) |
| Validating edits to this skill or its helpers | [smoke checks](references/smoke-checks.md) |

## Engine routing

| Surface | Reach for it when | Boundary / pool |
|---|---|---|
| **Headless Opus** (`dispatch_claude.py`, `claude-opus-5-5`) | **Cross-family code review** (default for non-Claude diffs, incl. silent-failure domains); **React/UI** (`xhigh`); scoped edits (`write_mode: "auto"`, `allow_bash: false` on SwiftPM/Xcode) | Claude plan; `read-only` default, Seatbelt `workspace-write` (`--add-dir <tmpdir>`, optional `allow_local_binding`) |
| **Headless Fable** (`dispatch_claude.py`, `claude-fable-5-2`) | **Thought partner & plan reviewer** (`read-only`, `allow_subagents: false`): framing, counterexamples, **pre-execution multi-PR plan review**; OR **Read-Only Audit Sub-Orchestrator** (`allow_subagents: true`, `Explore` leaves → `claude-opus-5-5`, 1 wake-up); write-mode only for coupled adaptive waves | Claude plan; `read-only` (`Read,Grep,Glob[,Agent]`) or linked-worktree Seatbelt `workspace-write` (default to **Plan-then-Wave** for builds) |
| **Wave Runner** (`dispatch_wave.py`) | **Plan-then-Wave** builds, parallel cross-family reviews (Opus + Astra), or walled search behind **1 wake-up** with zero coordinator LLM cost and strict per-leg confinement | Runs 1–6 `.run.json` records (≤3 concurrent), parses all in one JSON report |
| **Headless Codex** (`dispatch_codex.py`, `gpt-6.2-astra` `high`) | **Cross-family OpenAI review** (Claude/Opus/Fable diffs, silent-failure second opinion, Claude-429 failover); **plan critique** (`purpose: "plan-critique"`); **live-web sweeps** (`purpose: "frontier-sweep"`, `web_search: "live"`, Astra or `gpt-6.2-sol`); UI screenshot review (`images`) | ChatGPT/Codex pool; strict `read-only`, `--ignore-rules --ignore-user-config` default, env-scrubbed |
| **Native AGY subagent** (`invoke_subagent`) | Fast recon (`research`), bounded native builds (`pro`/`inherit` in `Workspace: "share"`), **Claude-429 failover** onto pre-created linked worktrees (`define_subagent`, `Workspace: "inherit"`), MCP tools, or live `send_message` Q&A | Native Antigravity; `research` read-only/offline; `inherit` tracks active lead; leaf roles keep `EnableSubagentTools: false` |
| **Native AGY workflow** (`run_workflow`) | Deterministic native **Fork-Join Waves** (`phase` + `parallel` + `schema`) or 8+ target fan-out keeping Main lean | Native Antigravity Python runner; single wake-up to Lead |
| **Native `/swarm`** | **Never invoke unprompted.** User-invoked `/swarm` only | — |

In priority order:

1. **Topology & depth cap.** Flat 2-level for single legs; **Fable→Opus read-only sub-orchestrator** (`Explore` leaves) for multi-angle audits; **Plan-then-Wave** (`Fable read-only` → `dispatch_wave.py` or parallel native `share` legs) for multi-file builds; live Fable→Opus write-mode only when Wave 1 compiler feedback must reshape Wave 2 inside one worktree. **Hard 3-level cap (`max_spawn_depth <= 1`) — never add a 4th LLM layer** ([why](references/topologies.md#why-three-levels-is-the-hard-ceiling)).
2. **Tool access & Claude-429 failover.** Session MCP tools → native AGY (`define_subagent`, `EnableMCPTools: true`) or Lead. On Claude 5-hour quota (`429`), halt Claude immediately (shared cooldown fails fast across sessions) and fail over writers to native AGY (`Workspace: "inherit"` on pre-created linked worktrees) + **Codex Astra `high`** review.
3. **Cross-family review & plan gate.** Reviewer must be from a *different* model family than the author (adapts automatically to whatever model is active as the Antigravity lead): Gemini-family diffs → **Opus** (`medium` → `xhigh`, no `high`) and/or **Astra** (`high` → `xhigh`); Claude-family diffs (Opus, **Fable→Opus**, or a Claude-hosted lead) → **non-Claude Lead** and/or **Astra `high`** (internal Opus leaves inside a Fable build are never cross-family approval); OpenAI-family diffs → **Opus** (`medium` → `xhigh`) or fresh native Gemini `research`/`pro`. **Silent-failure domains** (persistence, concurrency/ownership, security, finality, temporal resolution, live writes) always qualify regardless of diff size. Route **multi-PR / architectural plans** through **Fable thought-partner review** (or Astra if Claude is in cooldown) *before* requesting execution approval (auditing a repo ≠ reviewing the resulting plan). Re-review a repair only for new behavior, changed shared invariants, or unresolved accepted findings.
4. **Cost & pins.** Cheapest *adequate* rung. Haiku, `ultra`/`ultracode`, `minimal`, `persistent`, and bypass modes are banned. Always pin full model IDs (never `opus`, `fable`, `sonnet`, `astra`).

**Rungs** ([routing](references/routing.md)): Opus review `medium` → `xhigh` (React starts `xhigh`); Fable `medium` → `high` (sub-orchestrator pins `subagent_model: "claude-opus-5-5"`); Codex Astra `high` → `xhigh`; native Antigravity `flash_lite` → `flash` → `pro` → `inherit` (active lead); `max` is **user-gated per dispatch** (`"user_approved_max": true`). Starting rung follows who catches failure ([verifier table](references/routing.md#starting-rung-by-verifier)); classify brief/env/runway defects before stepping.

## Orchestration playbook

1. **Decompose & set gates (you).** State next usable outcome, acceptance checks, deferred work, and **topology**. Resolve `review_policy` and the **Needs-You Gate** at intake ([delegation](references/topologies.md#decision-delegation-and-scaling-ceilings)): default `needs-you` gates pause for silent-failure ambiguity, product/taste changes, scope expansion, `max`, push/PR/main merge, deploy, destructive ops, and 2nd rejected review. Everything outside runs autonomously via `manifest.py decision` (digest ≤3/checkpoint); track gates via `manifest.py pending`. Back workstreams (`<project>/<topic>`) with Lead-owned `<scratchpad>/threads/<slug>.md` (inlined into briefs, never `--add-dir` on write legs). Assign single owners for shared files and docs sync.

2. **Brief & state.** Use the matching template ([worker](references/briefs-and-repairs.md#worker-brief), [sub-orchestrator](references/briefs-and-repairs.md#sub-orchestrator-brief), [review](references/briefs-and-repairs.md#code-review-brief), [thought-partner](references/briefs-and-repairs.md#fable-thought-partner-brief)). Never strip:
   - **Status contract:** final line `DONE`, `BLOCKED: <what's missing>`, `ESCALATE: <reason>`, or `CHECKPOINT: <what remains>`.
   - **Destructive-command floor:** no force-push, history rewrite, `reset --hard`, branch deletion, out-of-worktree `rm -rf`, external messages, or PR mutation; `ESCALATE` if needed.
   - **Report bound:** compact summary (≤150 lines), long material by path, unavailable metadata reported `unknown`.

   Verify worktree readiness and external API/protocol fixtures before offline builds ([readiness](references/execution-checks.md#prepare-the-worktree-once)). Maintain `<scratchpad>/manifest.json` + `manifest.md` atomically via `scripts/manifest.py` (`init` / `upsert` / `decision` / `pending` / `show`) — never overwrite `manifest.json` by hand after compaction. A dead worker without a report is *unavailable*, never dropped.

3. **Dispatch (background).**
   - **Headless Claude, Codex, & Waves:** launch from fresh `<task>.g<gen>.run.json` records (strict `write_mode: "auto"` default; `allow_bash: false` on SwiftPM/Xcode; `allow_local_binding: true` for localhost test suites; `max_budget_usd` on Fable builds). Keep prep/parse/check/manifest calls sandboxed (`BypassSandbox: false`) and pass `BypassSandbox: true` ONLY on the single literal launcher call when exposed (no `&&`, `$VAR`, `&`). Use `WaitMsBeforeAsync: 5000` and `NotificationTimeoutSeconds`: **`600`** read-only Opus/Astra/Fable, **`1500`** Opus `xhigh` builds, **`2400`** Fable/wave builds:

     ```bash
     python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py /abs/scratch/TASK.g1.run.json
     python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py /abs/scratch/REVIEW.g1.run.json
     python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_wave.py --cleanup-temps /abs/scratch/A.g1.run.json /abs/scratch/B.g1.run.json
     ```

     Invalid records or active Claude 429 cooldowns exit `2` synchronously without creating artifacts. Record `TaskId` via `manifest.py upsert`.
   - **Native AGY:** `invoke_subagent` with explicit `TypeName`, `Role`, `Model`, `Workspace` (`"share"` for new isolated writes committing to HEAD; `"inherit"` for pre-created linked worktrees), and self-contained `Prompt`; leaf roles keep `EnableSubagentTools: false`. Use `run_workflow` for deterministic native fan-outs.
   - **Hygiene:** both helpers scrub secret-named & `ANTIGRAVITY_*` env vars before `execve`; Claude auto-mounts private `$GRAVITY_SCRATCH_DIR` via `--add-dir` under Seatbelt (`allow_git_commit: false`); Codex enforces `--ignore-rules --ignore-user-config` by default.

4. **Supervise (live).** Use Antigravity's **reactive wakeup**: finish useful independent work (never duplicate an active worker/sweep), then **end your turn** — never poll `manage_task("status")` in a loop or kill finished commands.
   - **Drain, then act:** drain finished runs in one sandboxed call per family (`dispatch_claude.py --parse --write-last --cleanup-temps <events...>` / `dispatch_codex.py --parse <events...>`), run `manifest.py show`, rule blockers first, and dispatch follow-ups in one move.
   - **Exit 0 is not done:** require `--parse` `complete: true` + `audit_ok: true` (pinned models, zero `Agent(model=...)` overrides, sandbox active, zero failed agent leaves, `max_spawn_depth <= 1`), non-empty `.last.md`, check `audit_warnings` (e.g. `0 subagents spawned`), and review actual diffs.

5. **Direct.** Pick the move from the [directing table](#directing-patterns).

6. **Verify & integrate (you).** Read `.last.md`/report and **review the actual diff at a named SHA**. Confirm `main` and integration branch stayed at recorded SHAs, run sandboxed `dispatch_claude.py --check-worktree <worktree>` *before* host builds or ANY `git` command inside a write worktree (`--ignore-build-checkouts` only for verified host SwiftPM/Xcode `.build/checkouts`; delete untracked `.claude/.cc-writes`). Integrate serially with targeted checks per merge and combined checks on the result. Before merging any PR, inspect all three GitHub channels (`reviews`, `pulls/<n>/comments`, `issues/<n>/comments` + GraphQL `reviewThreads`). Keep pushes, PRs, `main` merges, and cleanups user-authorized. Pass author risks to reviewers strictly as *unverified leads*.

7. **Report.** Run a **join check** and update `manifest.py` first. Open multi-thread summaries with the triage line (`N threads · X need you · Y done · Z working`), surface `needs-you` first (≤3 options + recommendation + **stop & leave feedback**; ≤3 autonomous decisions/checkpoint), link files via `file://`, and on every `Needs-You` / end-of-session checkpoint materialize `<scratchpad>/threads/<slug>.md` and paste the plain-text **`Resume pointers:`** block from `manifest.py show`.

## Directing patterns

**Before every resume, fork, replacement, or steer, run `manifest.py show` + read the current brief** and run the [resume check](references/briefs-and-repairs.md#task-record-and-resume-check).

| Situation | Move |
|---|---|
| Dependent stages | **Phase-gate:** verify phase 1 diff/output, then continue (`send_message` on native; fresh generation + inlined memory on headless) |
| Worker drifting but salvageable | **Steer:** `send_message` (native). Headless: send `"\u0003"` via `manage_task("send_input")`, inspect partial state, then `resume` or fresh `start` |
| Worker ends `BLOCKED:` / `ESCALATE:` | **Rule first:** decide non-gated rulings via `manifest.py decision`; surface gated items via `manifest.py pending` (≤3 options + rec + stop-with-feedback) |
| Diff close but flawed | **Repair brief** naming the **replaced premise** (same premise reproduces fault — change premise, step rung, or Fork-and-Flush). **Cap: 3 repairs/task** |
| Review returns findings | **Rule, don't relay:** classify (`repair`, `contract-decision`, `integration-owned`, `advisory`); pick smallest adequate closure |
| 2nd rejected review (default policy) | **Checkpoint with user** (`attention: needs-you`, `next_action: await_user`); report snapshots, findings, likely cause, and `Resume pointers:` |
| Approach polluted (looping, wrong files) | **Busy is not progress.** Stop, inspect once, **re-dispatch fresh** naming the dead end. Never resume/fork poisoned context |
| `CHECKPOINT:` or context growing | Same-phase runway shortfall → resume warm; phase change, new task, Fork-and-Flush, or review → start fresh with inlined memory |
| Scout shallow / `flash_lite` struggling | Fix brief/tool defects first; else step `flash` → `pro`. Contested judgment goes to **Fable** or Lead |
| Claude 429 / auth / quota error | **Halt Claude immediately.** `--parse` writes shared cooldown; fail over writers to native AGY (`Workspace: "inherit"` on linked worktrees) + **Codex Astra `high`** |
| User message arrives while workers run | **Triage cheaply:** answer directly, queue amendment, or run one read-only probe — never duplicate a running worker |
| Unclear root cause, 2+ hypotheses | **Split by hypothesis:** parallel read-only legs, then refutation round ([diagnosis legs](references/routing.md#diagnosis-legs)) |
| Parallelism across projects saturates Main | **Split Main:** recommend one project-scoped Main session per project ([scaling ceilings](references/topologies.md#decision-delegation-and-scaling-ceilings)) |

## Fleet control & worker pools

- **Headless Claude, Codex, & Waves:** inspect via `manage_task("list"|"status")`; stop via `manage_task("send_input", ..., Input="\u0003")` (`kill` only if SIGINT fails and task is `RUNNING`); drain sandboxed via `--parse --write-last --cleanup-temps` / `dispatch_codex.py --parse`.
- **Native AGY subagents:** steer via `send_message`; **extract/cherry-pick commits from `share`/`branch` workspaces BEFORE `manage_subagents("kill")`** (killing deletes branched workspaces; always close out with `kill` after extraction and prune custom branches).
- **Isolation & concurrency:** linked git worktree per headless Claude writer; `Workspace: "share"` (commit to HEAD, no custom branches) for new native AGY writers; cap concurrent headless CLIs at ≤3 (`dispatch_wave.py` enforces this). Decommission after `--check-worktree` exits `0` via authorized `git worktree remove` + `git branch -d`.

*Pins: claude-code 2.1.337 · codex-cli 0.173.0 · agy 1.5.25 · lead: active Antigravity model (lead-agnostic: Neon, Carbon, Hydrogen, future/alternate models) · headless `claude-opus-5-5`, `claude-fable-5-2` (thought partner & sub-orchestrator → `claude-opus-5-5`), `gpt-6.2-astra` (`high` review / plan critique / live sweep; `gpt-6.2-sol` live sweep only) · native `flash_lite`, `flash`, `pro`, `inherit`.*
