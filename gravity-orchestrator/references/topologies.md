# Topologies, quiet sub-orchestrators, workstream threads, and delegation ceilings

Read before choosing a multi-worker topology, launching a quiet sub-orchestrator (3-level `Lead → Fable 5.2 → Opus 5.5` or Plan-then-Wave), running Fork-and-Flush search, organizing persistent `project/topic` threads, or setting the Needs-You gate at intake.

## Topology selector

Match topology to noise profile, confinement requirements, and uncertainty:

| Problem shape | Topology | Engine(s) | Wake-ups to Lead |
|---|---|---|---|
| Short closed job, single review, single thought-partner / plan-review check | **Flat (2-level)** | Single headless Opus/Fable/Codex or native `invoke_subagent` | 1 per leg |
| Multi-angle codebase audit or deep research needing internal fan-out | **Quiet Sub-Orchestrator (read-only)** | Headless **Fable 5.2** (`read-only`, `allow_subagents: true`, `subagent_model: "claude-opus-5-5"`) spawning `Explore` leaves, or `run_workflow` | **1** |
| Multi-file build requiring **strict per-leg mechanical confinement** (React Opus `xhigh`, separate worktrees, cross-family review wave, or mixed Anthropic/OpenAI/native quota balance) — **default multi-worker build topology** | **Plan-then-Wave** | Fable 5.2 `read-only` emits contract + ownership + leaf briefs → `dispatch_wave.py` runs pinned `dispatch_claude.py` / `dispatch_codex.py` legs in parallel (≤3 concurrent) and parses all once (or parallel native `share` legs) | 1 plan + **1 wave wake-up** |
| Tightly coupled multi-file build where Wave 1 compiler/runtime errors must dynamically reshape Wave 2 inside one worktree | **Quiet Sub-Orchestrator (adaptive build)** | Headless **Fable 5.2 → Opus 5.5** in one linked worktree (`write_mode: "auto"`, `max_budget_usd`, `NotificationTimeoutSeconds: 2400`), or native `define_subagent` (`EnableSubagentTools: true`) when live `send_message` Q&A is needed | **1** (or `CHECKPOINT`) |
| Heavy native recon, crawling, or 8+ target fan-out keeping Main context small | **Fork-Join Waves** | `run_workflow` (`phase` + `parallel` + `schema`) or Fable read-only waves | 1 per workflow |
| Ambiguous architecture, hard optimization, competing strategies, or stalled repair loop | **Fork-and-Flush** (walled isolated search) | 2–3 isolated workspaces (`git worktree add` + Seatbelt `deny_read` on siblings) run via `dispatch_wave.py` or `run_workflow`, objective scoring, promote winner, **flush contexts** for Round 2 | **1 per round** |

Never wrap a 1-worker job in a sub-orchestrator ("offload is not fan-out"). Native `/swarm` stays user-invoked only.

## Quiet sub-orchestrator (one wake-up)

Flat orchestration breaks down as worker count grows: when the Lead directly supervises many concurrent workers while talking to the user, subagent completions interrupt Main mid-conversation, bloat Main's context, and cause pending user questions to be dropped. External question-queue apps also break conversational flow.

**Decouple the user-facing Main session from noisy execution:**

1. **Main session (Level 1 — active Antigravity lead) stays clean, conversational, and interruptible.** The Lead owns the user conversation, translates terse user taste/intent into crisp briefs, answers unrelated user questions while builds run, inspects any sub-session/artifact on demand, and owns final diff verification and integration.
2. **One Quiet Sub-Orchestrator (Level 2) absorbs intermediate churn.** It holds its turn open across internal build, check, internal review, and bounded fix passes so leaf completions stop at Level 2.
3. **One wake-up back to Main.** The sub-orchestrator reports once on completion (`DONE`). For a non-blocking mid-build taste/design question, a headless sub-orchestrator **parks that item**, finishes all independent files, and ends `CHECKPOINT` with exact finished vs remaining inventory (instead of exiting early over a half-dirty tree). Native AGY sub-orchestrators can additionally receive live answers via `send_message`.
4. **Bounded depth (≤3 levels) and authority floor.** Level 3 leaves never recurse (`dispatch_claude.py --parse` mechanically flags `max_spawn_depth > 1` as `audit_ok: false`). Sub-orchestrators never talk directly to the user, never push/merge to `main`/mutate PRs, and never bypass the Lead's diff review or cross-family review gate.

## Three-level stack, Plan-then-Wave, and depth cap

### Why three levels is the hard ceiling

Production telemetry across 12 headless Fable runs (Dec 3–6, 2026) settled the depth question empirically:
- **2-level Fable Thought Partner / Plan Reviewer (`read-only`):** 4/4 clean (`$1.80–$4.45`, 3–5.5 min), high architectural leverage.
- **3-level Fable→Opus Read-Only Audit (`Explore` leaves):** 2/2 clean (`$4.10–$7.47`, ~3.5 min wall-clock, 0 denials, mechanically non-recursive).
- **3-level Fable→Opus Write-Mode Build:** 0/5 clean on first shot (hitting 36–68 min runtimes, `$13–$24.40` single-dispatch Claude 5-hour quota burn, `model="sonnet"` leaf overrides, `run_in_background` kills, or 0-leaf solo coding).

**Do NOT add a 4th LLM layer (`Lead → Fable → Sub-Orch → Leaves`, `spawn_depth >= 2`).** Another vertical LLM layer multiplies 5-hour quota burn, wall-clock latency, telephone-game premise loss, and confinement opacity without adding capability. When you need scale beyond a single leg, add **horizontal mechanical coordination** (`dispatch_wave.py` or `run_workflow`) rather than deeper LLM nesting.

### Pattern B: Plan-then-Wave via `dispatch_wave.py` (default for multi-file builds)
Use by default whenever a multi-file build benefits from **explicit per-leg effort** (e.g., React Opus `xhigh` vs `medium` docs), **separate worktrees per builder**, **cross-family review waves (Opus + Astra)**, or **cross-pool quota spreading** (mixing headless Opus with native Antigravity `share` writers):
1. Dispatch **Fable 5.2 `read-only`** (`medium`/`high`, optionally with `json_schema`) to emit the settled contract, disjoint ownership map, and per-leaf briefs — and **always route synthesized multi-PR / architectural plans through Fable plan review** (or Codex Astra if Claude is in cooldown) *before* requesting execution approval (auditing a codebase ≠ reviewing the resulting plan).
2. Launch the wave behind **one wake-up** via `scripts/dispatch_wave.py --cleanup-temps <leg1.run.json> <leg2.run.json> [...]` (enforces ≤3 concurrent headless processes, fails closed before launch on bad records or active 429 cooldown, forwards SIGINT cleanly, and parses all legs into one JSON report), or dispatch parallel native AGY `share` legs alongside headless legs.
3. The Lead verifies `--check-worktree` and diffs, integrates serially, and commissions cross-family review.

### Pattern A: Three-level Quiet Sub-Orchestrator (`Lead → Fable 5.2 → Opus 5.5`)
- **Read-only audit sub-orchestrator (preferred 3-level use):** `permission_mode: "read-only"` confines Fable and all spawned Opus `Explore` leaves to `Read,Grep,Glob,Agent` (zero shell/writes/network; `Explore` mechanically cannot use `Agent`).
- **Write-mode build sub-orchestrator (narrow adaptive use only):** Reserve for tightly coupled sequential waves inside one linked worktree where Wave 1 compiler/runtime feedback must dynamically rewrite Wave 2 briefs. Never use for SwiftPM/Xcode targets, React `xhigh` builds, or 1–2 file jobs. Requirements:
  1. Pin `write_mode: "auto"`, `subagent_model: "claude-opus-5-5"`, explicit `max_budget_usd`, `NotificationTimeoutSeconds: 2400`, and `allow_local_binding: true` when tests bind localhost.
  2. Instruct Fable explicitly: **never pass `model` in `Agent` calls** (omit `model` so `CLAUDE_CODE_SUBAGENT_MODEL` holds — `--parse` flags overrides as `audit_ok: false`), launch parallel leaves in **one foreground tool turn** (never `run_in_background: true` + holding reply; `dispatch_claude.py` also sets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` as safety net), assign **disjoint file ownership** (≤4 concurrent leaves), and run test/build commands sequentially after builders join.
  3. Internal Opus "reviewer" leaves inherit write/Bash tools (*same-family draft critique*, not a read-only gate); leaf effort is process-wide (`observed_effort: "unknown"`).
  4. After wake-up, the Lead checks `--parse` `audit_ok: true` AND `audit_warnings` (flags if Fable spawned 0 leaves and coded solo), runs `--check-worktree`, inspects the actual diff, and commissions **Codex Astra `high`** when risk or silent-failure domains warrant cross-family review.

For pure conceptual sparring or plan review without subagents, keep Fable in **Thought Partner mode** (`read-only`, `allow_subagents: false`).

## Fork-join waves and context isolation

Treat the Lead's context window as a finite budget. Heavy reading, log/ticket clustering, broad codebase surveys, and multi-angle verification should run in **parallel forked branches** that burn *their own* context windows and join (`N/N`) back into the lead as distilled results:

```text
Plan (lead stays lean)
  ├─► Branch 1 (own full context) ─┐
  ├─► Branch 2 (own full context) ─┼─► Join (N/N): compact summaries / schemas / paths
  └─► Branch 3 (own full context) ─┘
Synthesize / Build / Integrate (lead context stays small)
  ├─► Verify: correctness / invariants ─┐
  ├─► Verify: contract / fact-check    ─┼─► Join (M/M): adjudicated findings
  └─► Verify: style / docs sync        ─┘
Final edit & report
```

- **Separate the verification wave from authoring:** fork a dedicated parallel verification wave after a build/draft wave joins rather than asking the authoring context to self-certify.
- **Pass large branch outputs by file path or structured JSON `schema`** — never copy bulky raw dumps through Main.
- **Native AGY realization:** `run_workflow` (`phase()` + `parallel()` + JSON `schema` join barriers) gives deterministic fork-join waves with one wake-up back to the Lead.

## Fork-and-flush (walled search)

Use **Fork-and-Flush** instead of grinding a single repair trajectory when an architecture is ambiguous, optimization approaches compete, or a bug resists repair:

1. **Fork walled branches:** launch 2 branches by default for headless Claude (leaving 1 slot inside the ≤3 headless cap for review/other lanes; up to 3 when idle or via `run_workflow` `share`/`branch`), each in its own worktree (`<task>-r<R>-b<N>`) with a genuinely distinct mandated strategy.
2. **Mechanical zero cross-talk:** branches never read sibling worktrees or outputs (`--restricted` confines file tools to `workspace`; pass sibling worktree paths in `deny_read` so Seatbelt blocks Bash sibling reads too).
3. **Score objectively at the checkpoint:** evaluate every branch against the **same** contract checks, benchmark, or blind cross-family rubric.
4. **Promote the winner & flush all contexts (`fresh=True`):** promote the winning branch onto the integration base and discard losers. For Round 2, start **fresh sessions** (`action: "start"` / new subagents) from the promoted winning SHA + crisp checkpoint artifact (`<task>.r<R>.checkpoint.md`) naming the winning baseline and eliminated dead ends.
5. **Counter composition (no cap laundering):** branch worktrees are sub-legs of the parent task record, never fresh zero-counter tasks. Switching a stalled task to Fork-and-Flush **never resets** `repair_count`; each Fork-and-Flush round counts as **1** corrective round on the parent task, capped at **max 2 Fork-and-Flush rounds** before the Lead stops/escalates.

*Outcome: keep winning code, wipe stale context, explore fresh.*

## Persistent workstream threads and triage queue

The Lead manages named workstreams automatically (`<project>/<topic>`, e.g., `auth/token-refresh`, `ui/settings-panel`) so the user never juggles sessions manually.

- **Memory-file-first persistence:** the Lead owns one durable **Workstream Memory file** per thread at `<scratchpad>/threads/<project>--<topic>.md` (settled decisions, invariants, file map, ruled-out dead ends, open picks).
  - For **native AGY threads**, keep the thread's `conversationId` alive via `send_message` for coherent follow-ups, backed by the memory file.
  - For **headless Claude/Codex threads**, **inline** the relevant memory section directly into fresh generation briefs — **never** pass `<scratchpad>/threads/` via `--add-dir` on write legs (which would let a writer mutate Lead memory). Reserve warm headless `--resume` for runway shortfalls inside the same phase rather than reusing bloated 20-minute sub-orchestrator transcripts. (`session_name` is optional for readable `/resume` history.)
  - Always start **fresh** (never reuse author context) for independent code reviews, Fork-and-Flush rounds, hypothesis refutation, or poisoned trajectories.
- **Attention triage queue:** track every active thread in `manifest.md` / `manifest.json` as `working`, `needs-you`, `done`, or `archived`. Lead multi-thread summaries with a compact status line (`5 threads · 1 needs you · 1 done · 3 working`) and surface `needs-you` items first.
- **Decision budgets & stop-with-feedback:** cap each escalated decision at **≤3 concrete options** (with brief tradeoffs and one definite recommendation) and cap batched non-blocking checkpoint reports at **≤3 decisions per report**. Include an explicit **"stop & leave feedback"** option on every permission or direction escalation so the user can pause and redirect with a comment.
- **Direct artifact callouts & plain-text cross-session handoff:** reference exact diffs, screenshots, reports, and workstream memory files with clickable `file://` links. Because CLI/terminal copy-paste strips Markdown URLs when a user continues a paused workstream in a fresh conversation, **always materialize `<scratchpad>/threads/<project>--<topic>.md` and include the plain-text `Resume pointers:` block from `manifest.py show`** (`scratchpad`, `manifest_json`, `manifest_md`, `threads`, `worktrees`) on every `Needs-You` checkpoint and end-of-session handoff.

## Decision delegation and scaling ceilings

Parallel execution hits two ceilings beyond worker concurrency:

1. **Main session saturation:** when parallel workstreams span multiple unrelated projects or overwhelm one Main context, recommend splitting into **project-scoped Main sessions** (one per project/domain — e.g., via separate chats or AGY's `conversations` skill).
2. **Human decision bottleneck:** resolve the **Needs-You Gate** at intake (recorded as `delegation_policy` in `manifest.json` alongside `review_policy`) so the Lead operates safely near the highest authorized autonomy ceiling without micro-interrupting the user:
   - **Hard `needs-you` gate (default — pause that thread & surface to user):** silent-failure contract ambiguities, product/taste direction changes, scope expansion, `effort: "max"`, pushes, PR mutations, merges to `main`, deploys, destructive ops, and the 2nd rejected review checkpoint (plus any narrower restriction or minus any wider pre-authorized lane the user sets at intake, e.g. "auto-merge low-LOC non-critical fixes").
   - **Everything outside the gate (autonomous + audited):** execute, verify, and integrate onto the integration branch without interrupting the user; append a 1-line audit entry to `decisions[]` in `manifest.json`, and digest non-blocking choices (≤3 per report) at the natural join/checkpoint. Record every active `needs-you` item in `pending_decisions[]` so nothing is dropped across wakes or compaction.
