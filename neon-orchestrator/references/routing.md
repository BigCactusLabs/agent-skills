# Routing, model pins, and stepping

Read before choosing a surface, pinning model/effort for a leg, escalating after a failure, or splitting a root-cause investigation.

## Full routing matrix

| Work | Surface | Model | Effort / Tier | Access |
|---|---|---|---|---|
| Enumerated recon, file/symbol sweeps, log extraction, bulk mechanical checks | Native AGY `invoke_subagent` (`research`) | Gemini | `flash_lite` → `flash` | Read-only offline sandbox |
| Mechanical edits and exact docs sync passing the **latitude test** | Native AGY `invoke_subagent` (`self`) | Gemini | `flash` | `Workspace: "share"` |
| Bounded Gemini implementation / synthesis where tests or build catch failure | Native AGY `invoke_subagent` (`self`) | Gemini | `pro` (retry `inherit`) | `Workspace: "share"` |
| Native Quiet Sub-Orchestrator (adaptive multi-worker Gemini leg, live `send_message` Q&A, or MCP sub-loop; Level 2) | Native AGY `define_subagent` (`EnableSubagentTools: true`) | Gemini | `pro` / `inherit` | `Workspace: "share"` (or `"inherit"` read-only) |
| Deterministic fork-join waves, Fork-and-Flush rounds, or scripted fan-out (8+ items) | Native AGY `run_workflow` | Gemini | `flash_lite` / `flash` / `pro` | Per-item `inherit`, `share`, or `branch` |
| **React, UI, and component implementation** (single leg, or Plan-then-Wave builder) | **Headless Claude Opus** (`dispatch_claude.py`) | `claude-opus-5-5` | `xhigh` | Linked git worktree (`workspace-write`) |
| **Scoped / taste-sensitive / cross-family implementation** where Opus is selected | **Headless Claude Opus** (`dispatch_claude.py`) | `claude-opus-5-5` | `medium` → `xhigh` (no `high` rung) | Linked git worktree (`workspace-write`) |
| **Quiet Sub-Orchestrator: multi-angle codebase audit / deep research** (3-level, 1 wake-up, mechanically read-only) | **Headless Claude Fable** (`dispatch_claude.py`, `allow_subagents: true`, `subagent_model: "claude-opus-5-5"`) | `claude-fable-5-2` → `claude-opus-5-5` (`Explore` leaves) | `medium` → `high` | Strict `read-only` (`Read,Grep,Glob,Agent`) |
| **Quiet Sub-Orchestrator: multi-file build** (adaptive coupled waves only; prefer **Plan-then-Wave** via `dispatch_wave.py` for most builds) | **Headless Claude Fable** (`dispatch_claude.py`, `allow_subagents: true`, `subagent_model: "claude-opus-5-5"`) | `claude-fable-5-2` → `claude-opus-5-5` | `medium` → `high` (process-wide) | Linked git worktree (`workspace-write`, `write_mode: "auto"`, Seatbelt sandbox) |
| **Plan-then-Wave / parallel review / Fork-and-Flush wave** (1 wake-up, strict per-leg confinement) | **Deterministic Wave Runner** (`dispatch_wave.py`) | Pinned `claude-*` and/or `gpt-6.2-astra` legs (≤3 concurrent) | Per-leg pinned effort | Per-leg isolated worktree or `read-only` |
| **Independent code review** (default for Neon/Gemini diffs, including broad diffs & silent-failure domains) | **Headless Claude Opus** (`dispatch_claude.py`) | `claude-opus-5-5` | `medium`; retry `xhigh` (no `high` rung) | Strict `read-only` (`Read,Grep,Glob`) |
| **Third-family code review, plan stress-test, or UI screenshot review** (Opus/Fable diffs, silent-failure second opinion, Claude-429 failover) | **Headless GPT-6.2 Astra** (`dispatch_astra.py`, `purpose: "review"` or `"plan-critique"`, optional `images`) | `gpt-6.2-astra` | `high`; retry `xhigh` | Strict `read-only` (`--ignore-rules --ignore-user-config`, never writes) |
| **Live-web frontier sweep** (`/frontier-search` cross-model sweep) | **Headless Codex sweep** (`dispatch_astra.py`, `purpose: "frontier-sweep"`, `web_search: "live"`) | `gpt-6.2-astra` (hard judgment) or `gpt-6.2-sol` (workhorse sweep) | `high` | Strict `read-only` (`--ignore-rules --ignore-user-config`, env-scrubbed) |
| **Adversarial & creative design / multi-PR plan review** (thought partner) | **Headless Claude Fable** (`dispatch_claude.py`) | `claude-fable-5-2` | `medium` (or `high` selectively for complex plans/framing) | Strict `read-only` (`Read,Grep,Glob`) |
| **Claude-429 quota failover writer** (when Claude hits 5-hour limit) | **Native AGY `define_subagent`** (`EnableWriteTools: true, EnableSubagentTools: false`) + **Astra `high`** review | Gemini | `pro` / `inherit` | `Workspace: "inherit"` targeting pre-created linked git worktrees |
| Maximum-depth review, visual-refinement review, or user-requested `max` | Headless Opus, Fable, or Astra | `claude-opus-5-5`, `claude-fable-5-2`, or `gpt-6.2-astra` | `max` (**user-gated per dispatch**: `user_approved_max: true`) | `read-only` (or scoped worktree for Opus/Fable if explicitly authorized) |
| Cross-family review of an **Opus- or Fable-authored diff** | **Neon lead** + optional **Astra `high`** (or fresh native `research`/`pro`) | Gemini / `gpt-6.2-astra` | Active lead + `high` | Read-only (never the authoring Claude session) |
| User conversation, decomposition across workstreams, intent/taste translation, decision policy, merge/PR, final review | **Gemini 4 Neon lead** | Active session | Session default | Sole user-facing lead |

## Model pins and policy bans

- **Always pin explicit full model IDs**: `claude-opus-5-5`, `claude-fable-5-2`, and `gpt-6.2-astra`. Moving aliases (`opus`, `fable`, `sonnet`, `astra`) silently shift versions and effort calibration across CLI updates; the dispatch helpers refuse them before launch.
- **No `high` rung on Opus**: `claude-opus-5-5` runs `medium` → `xhigh`. (Prior user evals showed `high` matched `medium` recall at ~1.5× cost, while `medium` → `xhigh` on short reviews matched flat `xhigh` recall at lower cost.)
- **Astra & sweep rungs**: `gpt-6.2-astra` runs strictly read-only at `high` by default, with `xhigh` as retry (`purpose: "review"` or `"plan-critique"`). `dispatch_astra.py` refuses writes and refuses non-Astra models by default; only explicit `"purpose": "frontier-sweep"` with `"web_search": "live"` additionally permits pinned `gpt-6.2-sol` (Luna and Terra remain refused).
- **Fable dual modes & plan-review gate:**
  - *Thought partner & plan reviewer* (default: `read-only`, `allow_subagents: false`): `claude-fable-5-2` runs `medium` by default and `high` selectively when framing is stuck, competing constraints clash, or a multi-PR architectural plan needs pre-execution stress-testing. **Always route synthesized multi-PR / architectural plans through Fable plan review (or Astra if Claude is in 429 cooldown) before requesting execution approval** — having Fable audit the repo beforehand does not substitute for critiquing the resulting plan.
  - *Quiet Sub-Orchestrator* (opt-in: `allow_subagents: true`, `subagent_model: "claude-opus-5-5"`): preferred for multi-angle read-only audits (`Explore` leaves); for multi-file builds, default to **Plan-then-Wave** (`Fable read-only` → `dispatch_wave.py`) and reserve live Fable→Opus write-mode for tightly coupled adaptive waves ([topologies](topologies.md#three-level-stack-plan-then-wave-and-depth-cap)).
- **Claude-429 cross-pool failover:** when Claude hits its 5-hour quota (`api_error_status: 429`), `dispatch_claude.py --parse` records a shared cooldown file so parallel sessions fail fast without burning generations. Halt Claude immediately, keep any already-created linked git worktrees, fail over write legs to native AGY (`define_subagent` with `EnableWriteTools: true`, `EnableSubagentTools: false`, `Workspace: "inherit"` confined by prompt to the linked worktree path), and use **Astra `high`** for independent cross-family review and plan stress-tests.
- **User permission per dispatch for `max`**: `effort: "max"` on Opus, Fable, or Astra is off the default ladder. Obtain explicit user approval for that dispatch and record `"user_approved_max": true` in the run JSON (both helpers refuse `max` without it).
- **Banned everywhere**: Haiku (any `claude-haiku-*` or `haiku`), `ultra` / `ultracode` (unbounded Claude-led orchestration), `minimal`, `persistent`, and `bypassPermissions` / `--dangerously-skip-permissions`.
- **Bounded hierarchy (≤3 levels):** Level 1 (Neon) remains the sole user-facing lead. Level 2 (a Quiet Sub-Orchestrator) may spawn Level 3 **leaf** workers (`dispatch_claude.py --parse` audits `max_spawn_depth <= 1`); Level 3 leaves never recurse, and Level 2 never talks directly to the user or bypasses Neon's integration/review gate.

## Mechanical latitude test

Use `flash_lite` / `flash` for write tasks (mechanical edits, enumerated renames, exact docs sync) **only when all three answers are yes**:

1. **Cheap mechanical verifier:** can a deterministic test, linter, compiler, or diff check catch failure without relying on Neon's deep review?
2. **Fully determined spec:** does the brief determine the output with zero new design choices?
3. **Loud failures only:** are failures obvious, rather than subtle bugs in persistence, ownership/concurrency, security, finality, temporal resolution, or cross-file invariants?

If any answer is no, start at native `pro` (for Gemini implementation) or headless Opus `medium`/`xhigh` (for React/UI or scoped Opus work).

## Starting rung by verifier

The starting rung is determined by **who catches a failure**, not vague task "difficulty":

| Failure catcher | Default starting rung | Retry rung |
|---|---|---|
| Cheap mechanical check + passes latitude test | Native `flash` (or `flash_lite` for pure read/extract) | Native `pro` |
| Tests / build catch failure, needs implementation judgment | Native `pro` (Gemini) or Opus `medium` (when Opus lane selected) | Native `inherit` or Opus `xhigh` |
| React / UI / component work (taste + interaction) | Headless `claude-opus-5-5` `xhigh` | One Opus `xhigh` retry after premise fix, then Neon decides |
| Lead review catches failure (outside silent-failure domains) | Native `pro` or Opus `medium` | Opus `xhigh` / Neon |
| Silent-failure domain (persistence, concurrency, security, finality, live writes) | Strong implementation rung + mandatory independent cross-family review (`claude-opus-5-5` `medium`) | Opus `xhigh` review if `medium` fell short; Neon owns contract & final ruling |
| Conceptual framing, architecture tradeoffs, counterexamples | Headless `claude-fable-5-2` `medium` (or `high` if unusually entangled) | Neon synthesizes and decides |

## Ladders and stepping

Before changing any model or effort rung, **classify the failure first** ([failure classification](briefs-and-repairs.md#failure-classification)):

1. **Harness or brief defect** (missing tool/file, contradictory spec, bad verifier, context too wide) → fix the brief or split inputs; **stay on the same rung**.
2. **Environment or resource failure** (missing dep, port contention, OOM kill) → fix readiness or lower concurrency; **stay on the same rung**.
3. **Runway shortfall** (sound approach, checks improving, ran out of turns/budget) → resume the same worker; **stay on the same rung**.
4. **Depth failure** (right strategy, missed subtle edge case or unfinished hard piece) → **step effort up** (`medium` → `xhigh` on Opus; `medium` → `high` on Fable).
5. **Conceptual failure** (wrong mental model, repeated bad scope, missed invariant) → stop, discard poisoned context, write a sharper brief naming the dead end, and **step model tier up** (or bring Fable in to challenge premises / pull back to Neon).

Ladders:
- **Native Gemini:** `flash_lite` → `flash` → `pro` → `inherit` → Neon lead directly.
- **Headless Opus review:** `claude-opus-5-5` `medium` → `xhigh` → Neon lead directly (`max` only with user permission).
- **Headless Astra review:** `gpt-6.2-astra` `high` → `xhigh` → Neon lead directly (`max` only with user permission).
- **Headless Opus implementation:** `claude-opus-5-5` `medium` → `xhigh` (React starts at `xhigh`, max one `xhigh` retry before Neon decides).
- **Headless Fable thought partner:** `claude-fable-5-2` `medium` → `high` (`max` only with user permission).

## When to call Fable vs Opus vs Astra

- Call **Fable (`claude-fable-5-2`)** in **Thought Partner mode** (`read-only`, `allow_subagents: false`) when the risk is *framing the wrong problem* — competing architectures, subtle product/API tradeoffs, questioning assumptions, finding concrete counterexamples, or untangling a gnarly problem before writing code.
- Call **Fable (`claude-fable-5-2`)** in **Quiet Sub-Orchestrator mode** (`allow_subagents: true`, `subagent_model: "claude-opus-5-5"`) for multi-angle read-only audits (`Explore` leaves); for multi-file builds, prefer **Plan-then-Wave** (`Fable read-only` → `dispatch_wave.py`) unless tightly coupled adaptive waves inside one worktree are required ([topologies](topologies.md#three-level-stack-plan-then-wave-and-depth-cap)).
- Call **Opus (`claude-opus-5-5`)** directly (flat 2-tier) when the job is a *single bounded leg* — default cross-family code review of Gemini diffs, auditing silent-failure invariants, single-component React/UI implementation (`xhigh`), or bounded scoped edits in a linked worktree.
- Call **Astra (`gpt-6.2-astra` `high`)** for **independent OpenAI-family code review** (Opus/Fable diffs, silent-failure second opinions, Claude-429 failover), **plan stress-testing** (`purpose: "plan-critique"`), **visual UI review** (`images`), or **live-web frontier sweeps** (`purpose: "frontier-sweep"`, `web_search: "live"` — never duplicate an active sweep's queries inline). Astra is strictly read-only here and never implements.
- Do not pile all three reviewers onto a routine diff, and do not wrap a single-worker job in a sub-orchestrator. Pick one cross-family reviewer by default (Opus for Gemini diffs; Neon + Astra `high` for non-trivial Opus/Fable diffs), and add a second family only when changed risk and uncertainty genuinely justify it.

## Diagnosis legs

When a root cause is unclear and **2+ plausible hypotheses** exist, do not send one worker to wander or guess fixes:

1. **Split by hypothesis:** dispatch one read-only worker per hypothesis (native `research` `flash`/`pro`, or headless Opus `medium` for deep code-path forensics; optionally Fable `medium` if hypotheses themselves seem incomplete). Give each leg the exact symptoms, logs, and a falsifiable check.
2. **Collect and compare:** require each leg to state *supporting evidence*, *contradicting evidence*, and *the single cheapest test/probe that refutes its hypothesis*.
3. **Refutation round:** run the discriminating probe locally (or via one bounded worker) to eliminate competing causes before dispatching any implementation fix.
