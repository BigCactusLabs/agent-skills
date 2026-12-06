# Native Antigravity execution surfaces

Read before dispatching native Antigravity subagents (`invoke_subagent`, `define_subagent`) or Python workflows (`run_workflow`), and again after any compaction.

## Choosing a native surface

| Tool | Use when | Isolation & limits |
|---|---|---|
| `invoke_subagent` (`TypeName: "research"`) | Bounded codebase exploration, broad file/symbol surveys, log extraction, hypothesis checks spanning >5 files | Built-in read-only sandbox, no network access; `Workspace: "inherit"` |
| `invoke_subagent` (`TypeName: "self"`) | Bounded native implementation, mechanical edits, docs sync, or persistent single-thread workstream | Inherits the Lead's tools; set `Model` explicitly (`flash_lite`, `flash`, `pro`, `inherit`) and `Workspace: "share"` (or `"branch"`) for any write leg |
| `define_subagent` + `invoke_subagent` | Specialized native role (MCP-enabled inspector, verifier, implementer) OR a **native Quiet Sub-Orchestrator** (Level 2) supporting live `send_message` Q&A behind 1 wake-up | Set `EnableWriteTools`, `EnableMCPTools` strictly to what the role needs; keep `EnableSubagentTools: false` for all **leaf** roles, and set `EnableSubagentTools: true` **only** on a scoped Level-2 Quiet Sub-Orchestrator whose Level-3 children remain leaves |
| `run_workflow` | Deterministic orchestration expressed as code: **Fork-Join Waves** (`phase` + `parallel` + `schema` keeping Main context lean), **Fork-and-Flush** rounds (walled `share`/`branch` search + context flush), or fan-out across 8+ targets | Read `~/.gemini/antigravity-cli/builtin/skills/run-workflow/SKILL.md` first; `call_tool` denies calls needing unapproved user prompts (keep it to native `agent()` calls and sandboxed tools) |
| `swarm` | **Never invoke unprompted.** Only if the user explicitly invoked `/swarm` or this conversation already has an active swarm | User-invoked only |

## Subagent dispatch parameters

Every `invoke_subagent` call should specify:
- `TypeName`: `"research"`, `"self"`, or a custom type registered via `define_subagent`.
- `Role`: short 2–5 word title distinguishing siblings (e.g. `"Auth Callsite Scout"`, `"API Docs Sync"`).
- `Model`: explicit Antigravity tier — never rely on an accidental default when a cheaper tier suffices:
  - `"flash_lite"`: high-volume mechanical extraction, file lists, trivial sweeps.
  - `"flash"`: bounded `research` recon, mechanical edits and docs sync passing the [latitude test](routing.md#mechanical-latitude-test).
  - `"pro"`: bounded native implementation, test authoring, or cross-checking a Claude diff.
  - `"inherit"`: inherits whatever model is currently active as the Antigravity lead (e.g., Gemini 4 Neon, Carbon, Hydrogen, or future models) for an isolated hard leg; never a second orchestrator.
- `Workspace`:
  - `"inherit"` for read-only legs (`research` or non-writing checks), **AND when failing over write legs onto pre-created linked git worktrees** (`../<repo>-wt-<task>`, e.g., after a Claude 429 cooldown — `"share"` would fork the main checkout instead of reusing the linked worktree; confine the subagent strictly to the absolute worktree path in its prompt).
  - `"share"` (preferred for new concurrent native write legs without a pre-existing linked worktree: shares the underlying repo directory like `git worktree`). **Instruct `"share"` writers: *"Commit ONLY to your isolated worktree's current HEAD — do NOT create custom branch names — and return the exact commit SHA."*** That lets the Lead run `git show <SHA>` and `git cherry-pick <SHA>` cleanly with zero orphaned branch clutter.
  - `"branch"` (isolated clone when full repo separation is needed).
- `Prompt`: self-contained brief following [worker brief](briefs-and-repairs.md#worker-brief) (stable standing clauses first, exact task/ownership/acceptance last).

Record the returned `conversationId`, `Role`, `Model`, `Workspace`, and `started_at` via `manifest.py upsert`.

## Quick `run_workflow` parallel-recon template

When launching 3+ parallel read-only native scouts (e.g., multi-angle docs/codebase audit), use `run_workflow` instead of loose `invoke_subagent` calls so Main gets **1 wake-up** and compact structured joins:

```python
from agy_workflow import agent, parallel, phase

with phase("recon"):
    results = parallel([
        agent("Audit <area 1>; return <=10 bullets with file:line.", role="Scout A", model="flash", type="research"),
        agent("Audit <area 2>; return <=10 bullets with file:line.", role="Scout B", model="flash", type="research"),
        agent("Audit <area 3>; return <=10 bullets with file:line.", role="Scout C", model="flash", type="research"),
    ])
output = {"scouts": results}
```

(Read `~/.gemini/antigravity-cli/builtin/skills/run-workflow/SKILL.md` before first use.)

## Lifecycle, steering, and workspace safety

- **Reactive wakeup:** subagents run asynchronously in the background and message the Lead when they finish or need guidance. After dispatching a batch and completing any useful independent lead work, **end your turn** without calling polling tools or `schedule` timers for status checks.
- **Continue vs respawn (persistent workstream threads):** for coherent multi-turn workstreams (`<project>/<topic>`), keep the thread's `conversationId` alive and follow up via `send_message(Recipient=conversationId, Message=...)` rather than launching an amnesiac duplicate. Label substantive messages with `Task`, `Revision`, and `Generation`, and state what is unchanged. For independent reviews, Fork-and-Flush rounds, or poisoned trajectories, always spawn fresh.
- **Native Quiet Sub-Orchestrator & `run_workflow` waves:** when a native multi-worker job would spam Main with intermediate wake-ups or blow up Main's context window, encapsulate it in either (a) a `run_workflow` script using `phase()` + `parallel()` + compact `schema` join barriers (single wake-up to Lead; ideal for Fork-Join Waves and Fork-and-Flush rounds), or (b) a scoped `define_subagent(..., EnableSubagentTools=True)` sub-orchestrator using the [sub-orchestrator brief](briefs-and-repairs.md#sub-orchestrator-brief).
- **Project-scoped Main sessions:** if parallelization across unrelated projects saturates a single Main conversation, recommend splitting into one Main session per project (e.g., via separate chats or AGY's `conversations` skill) rather than overloading one lead context ([scaling ceilings](topologies.md#decision-delegation-and-scaling-ceilings)).
- **Drain, then act:** when multiple subagent messages and background task completions arrive together, read `manifest.md` once, adjudicate all of them in priority order (blockers first), and send follow-ups in one turn.
- **CRITICAL — `manage_subagents(Action="kill")` deletes branched workspaces:** killing a subagent terminates its descendants and **deletes its `share`/`branch` workspace**. Always inspect, cherry-pick, merge, or copy out needed diffs/commits **before** calling `manage_subagents(Action="kill")` — and **do call `manage_subagents(Action="kill")` after extraction** at closeout (plus `git branch -d` if any custom branch ref was created) so temporary subagents and branches do not linger.
- **Completion vs acceptance:** a subagent's reply proves its turn ended, not that acceptance passed. Inspect actual diffs/files and run owned checks before marking a task accepted.

## Scratchpad and compaction recovery

Store orchestration state in Antigravity's persisted conversation scratch directory (outside every git repository, writable inside the standard sandbox):

```text
<appDataDir>/brain/<conversation-id>/scratch/gravity-orchestrator/
├── manifest.md                    # Human-readable thread triage queue, task table & policy rulings
├── manifest.json                  # Machine-readable source of truth (updated via manifest.py)
├── threads/
│   └── <project>--<topic>.md      # Durable workstream memory (decisions, file map, dead ends, picks)
├── <task>.g<gen>.brief.txt        # Immutable generation brief
├── <task>.g<gen>.run.json         # Headless Claude/Codex dispatch record
└── artifacts/
    ├── <task>.g<gen>.dispatch.json
    ├── <task>.g<gen>.settings.json  # Generated for workspace-write + Bash legs
    ├── <task>.g<gen>.events.jsonl
    ├── <task>.g<gen>.stderr
    ├── <task>.g<gen>.last.md        # Extracted by `dispatch_claude.py --parse --write-last`
    ├── <task>.g<gen>.review.md      # Saved stamped review report
    └── <task>.g<gen>.checkpoint.md  # Semantic checkpoint / Fork-and-Flush round ledger
```

**After ANY compaction — including every user `/compact` (hard reset):**
1. Re-read `SKILL.md` and the reference file for your next step (`claude-workers.md`, `briefs-and-repairs.md`, etc.) whole before *any* new design, feature, or dispatch — never drift into solo-building multi-file features after `/compact`, and never guess repo/backlog filenames (use `glob` or CLI queries).
2. Run `python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/manifest.py show <scratchpad>` (and read the current brief for every active or pending task). Never overwrite `manifest.json` by hand after compaction.
3. Run `manage_task(Action="list")` and `manage_subagents(Action="list")` once to reconcile live handles against `manifest.json` before dispatching, steering, or ruling.
