---
name: gravity-orchestrator
description: Lead-model-agnostic orchestration skill for Google Antigravity (Gemini 4 Neon, Helium, Carbon, Hydrogen, or any active Antigravity lead). Coordinates bounded worker tasks, deterministic quiet waves, and read-only audit sub-orchestrators across headless Claude Opus 5.5, Claude Fable 5.2 (thought partner / plan reviewer / read-only audit sub-orchestrator spawning Opus 5.5), and Codex read-only GPT-6.3 Astra / GPT-6.2 Sol reviewers and live-web sweeps alongside native Antigravity subagents. Use on "/gravity-orchestrator", or on "use opus", "use fable", "use astra", "use codex", "astra review", "codex review", "call claude", "offload", "fan out", "orchestrate this", "parallelize", or when quiet waves, cross-family review, adversarial thought-partnering, React/UI builds, or token-heavy legwork should run on background workers.
---

# Worker Orchestration (Antigravity Lead)

You (the active Antigravity lead — **Level 1**) are the **sole user-facing lead**: own the user conversation, translate terse taste/intent into crisp briefs, pick topologies, adjudicate findings, verify final diffs, integrate, and hold final authority. Headless **Claude Opus** (`claude-opus-5-5`), **Claude Fable** (`claude-fable-5-2`), **Codex read-only Astra/Sol** (`gpt-6.3-astra`, `gpt-6.2-sol`), deterministic waves (`dispatch_wave.py`), and native Antigravity subagents (`invoke_subagent`) execute bounded work in the background.

## Fast-path vs. full orchestration

- **Scope before fanning out:** keep tiny coupled edits local. Never launch `>1` live-web sweep or a `$5+` Fable audit wave before confirming scope. Offload is not fan-out: step the rung before splitting a short closed job, and never wrap a 1-worker leg in a sub-orchestrator.
- **Fast-path (1–2 legs, single review, Fable check, or single frontier sweep):** write brief + `.run.json`, launch via `dispatch_claude.py` / `dispatch_codex.py` (or `invoke_subagent`), and drain with `--parse`. **Skip `manifest.py` and `threads/*.md`.**
- **Full orchestration (`≥3` concurrent legs, `≥2` workstreams, or multi-session handoff):** track state via `scripts/manifest.py` (`init`, `upsert-batch`, `sync-wave`, `show`) at **wave boundaries only** (~3–5 calls/session, never per-task upserts). Materialize `<scratchpad>/threads/<project>--<topic>.md` and paste the plain-text `Resume pointers:` block from `manifest.py show` on `Needs-You` checkpoints and end-of-session handoffs.
- **After `/compact`:** re-read this file, run `manifest.py show` (if a manifest exists), and run `manage_task("list")` / `manage_subagents("list")` before acting; never guess filenames or drift into solo-building multi-file features.

**Focused references (read only the one needed):**
- [runners.md](references/runners.md) — Claude/Codex/wave launch, Seatbelt toolchain matrix, `--parse` audit, failover, and native AGY tiers.
- [briefs.md](references/briefs.md) — Standing brief clauses, review/sweep/Fable/audit templates, silent-failure table, failure classification, and repairs.
- [checks.md](references/checks.md) — Worktree prep, `--check-worktree`, serial integration, 3-channel PR checks, and skill unit tests.

## Engine routing & rungs

| Surface | Reach for it when | Model / rung | Boundary |
|---|---|---|---|
| **Headless Opus** (`dispatch_claude.py`) | Default cross-family review of non-Claude diffs; React/UI (`xhigh`); scoped edits (`write_mode: "auto"`, `allow_bash: false` on SwiftPM/Xcode) | `claude-opus-5-5`: `medium` → `high` → `xhigh` (`high` for bugfixes/edge cases; React starts `xhigh`) | Claude plan; `read-only` or linked-worktree Seatbelt `workspace-write` |
| **Headless Fable** (`dispatch_claude.py`) | Thought partner & pre-execution multi-PR plan review (`read-only`); OR multi-angle **read-only audit** sub-orchestrator (`allow_subagents: true`, `Explore` leaves → `claude-opus-5-5`, 1 wake-up) | `claude-fable-5-2`: `medium` → `high` | Claude plan; strictly `read-only` (use **Plan-then-Wave** for builds) |
| **Wave Runner** (`dispatch_wave.py`) | **Plan-then-Wave** multi-file builds or parallel reviews behind **1 wake-up** (zero coordinator LLM cost, strict per-leg confinement) | 1–6 pinned Claude/Codex `.run.json` legs (≤3 concurrent) | Fails closed on bad records, active 429 cooldown, or expired Claude auth |
| **Headless Codex** (`dispatch_codex.py`) | Cross-family OpenAI review (Claude/Opus/Fable diffs, Claude-429 failover); live-web sweeps (`purpose: "frontier-sweep"`, `web_search: "live"`) | `gpt-6.3-astra`: `medium` → `high` (`gpt-6.2-sol` `medium`/`high` for live sweeps) | ChatGPT pool; strict `-s read-only`, `approval_policy="never"`, `--no-subagents`, `--ignore-rules --ignore-user-config` |
| **Native AGY** (`invoke_subagent`) | Fast recon (`research`); bounded writes (`self` in `Workspace: "share"`); MCP tools (`define_subagent`); **Claude-429 failover** writers (`Workspace: "inherit"` on linked worktrees) | `Gemini Helium (Medium)` → `(High)` → `(XHigh)` → `Gemini Neon (High)` → `inherit` | Built-in sandbox; explicit model pins; `EnableSubagentTools: false` on leaves |

*(Never invoke `/swarm` unprompted. Use the built-in `run-workflow` skill only for 8+ target native fan-outs.)*

## Hard invariants

1. **Topology & depth cap (`max_spawn_depth <= 1`):** flat 2-level for single legs; Fable→Opus `read-only` (`Explore` leaves) for multi-angle audits; **Plan-then-Wave** (`Fable read-only` → `dispatch_wave.py` or parallel native `share` legs) for multi-file builds. Never add a 4th LLM layer or use write-mode Fable sub-orchestrators.
2. **Cross-family review & hard 2-round review cap:** reviewer must be from a different model family than the author (Gemini diffs → Opus `medium`; Claude diffs → non-Claude Lead + Codex Astra `medium`; OpenAI diffs → Opus `medium` or native Gemini). **Default to ONE cross-family reviewer per diff** — add a second family only on high-stakes silent-failure milestones (persistence, concurrency, security, finality, temporal resolution, live writes). Route multi-PR/architectural plans through Fable (or Astra on 429) *before* requesting execution approval. **2-round review cap (mechanically enforced):** `g1` full review, `g2` delta check only when repairs touch shared invariants or new behavior; `g3+` is refused by `dispatch_codex.py` and `dispatch_claude.py` without `"allow_extra_review_round": true` after an explicit user ruling — ground remaining fixes in reproducible tests and Lead diff inspection rather than chasing a reviewer to approve.
3. **Pins, bans, & user gates:** always pin explicit full model IDs (never aliases like `opus`, `fable`, `sonnet`, `astra`). Banned everywhere: Haiku, `ultra`/`ultracode`, `minimal`, `persistent`, and bypass modes. `effort: "max"` is **user-gated per dispatch** (`"user_approved_max": true`).
4. **Needs-You gate & autonomy:** pause for silent-failure contract ambiguity, product/taste direction changes, scope expansion, `max`, pushes, PR mutations, `main` merges, deploys, destructive ops, and a 2nd rejected review (`≤3` options + recommendation + **stop & leave feedback**). Decide routine contract-consistent choices autonomously (log via `manifest.py decision` when full orchestration is active).
5. **Claude-429 & OAuth failover:** on rate limit (`rate_limited: true`) or OAuth expiry (`auth_error: true`), halt the affected Claude lane immediately — `--parse` records a shared cooldown (model-scoped for Fable-only caps, global for `five_hour`/`seven_day`) and `dispatch_wave.py` aborts matching queued Claude legs without disturbing Codex legs. On OAuth expiry ask the user to run `claude auth login`; on global 429 fail over writers to native AGY (`Workspace: "inherit"` on linked worktrees) + Codex Astra `medium`/`high` review.

## Execution loop

1. **Prepare & brief:** create one linked git worktree (`git worktree add ../<repo>-wt-<task> -b <task> <base-sha>`) per headless Claude writer; run readiness once; attach real external schemas/fixtures before offline builds. Write a self-contained brief using [briefs.md](references/briefs.md) (start fresh with inlined summary; never resume poisoned context; use worktree-relative paths, never main-checkout paths). Assign single owners for shared files and set `max_budget_usd` on `xhigh` builds and Fable audits.
2. **Dispatch (background):** run each launcher as a single literal command (never chain `&&`, `;`, `&`) with `WaitMsBeforeAsync: 5000` and `NotificationTimeoutSeconds`: **`600`** read-only, **`1500`** Opus `high`/`xhigh` builds, **`2400`** waves:

```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py /abs/scratch/TASK.g1.run.json
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py /abs/scratch/REVIEW.g1.run.json
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_wave.py --cleanup-temps /abs/scratch/A.g1.run.json /abs/scratch/B.g1.run.json
```

3. **Wait reactively & drain:** finish useful non-duplicate work, then end your turn — never poll `manage_task("status")` in a loop. Drain finished legs in one call per family (`dispatch_claude.py --parse --write-last --cleanup-temps <events...>` / `dispatch_codex.py --parse <events...>`). **Exit 0 is not done:** require `complete: true`, `audit_ok: true` (no unexpected billed models, no `Agent(model=...)` overrides, zero Codex subagent calls, sandbox active, `max_spawn_depth <= 1`), non-empty `.last.md`, and diff review. Check `five_hour`/`seven_day` utilization warnings before dispatching another heavy wave.
4. **Direct & adjudicate:**
   - **Review findings:** rule every item (`repair`, `local-fix`, `contract-decision`, `integration-owned`, `advisory`); pick the smallest adequate closure (never treat "A or B" as cumulative).
   - **Repairs (cap: 3/task):** classify brief/env/runway/network defects before stepping rungs ([briefs.md](references/briefs.md#failure-classification)); name the **replaced premise** in every repair brief.
   - **Unclear root cause (2+ hypotheses):** split parallel read-only diagnosis legs asking for supporting/contradicting evidence + cheapest refutation probe, then run the discriminating probe before fixing.
   - **Drifting worker:** native → `send_message`; headless → SIGINT via `manage_task("send_input", ..., Input="\u0003")` (`kill` only if SIGINT fails and status is `RUNNING`), inspect partial state, then re-dispatch fresh.
5. **Verify & integrate (you):** confirm `main` and integration branch SHAs stayed unchanged. Run `dispatch_claude.py --check-worktree --clean-cc-writes <worktree>` *before* host builds or ANY `git` command inside a Claude write worktree (`--ignore-build-checkouts` only for verified host SwiftPM/Xcode `.build*/checkouts`). Read the actual diff at a named SHA before running worker-modified scripts. Integrate serially with targeted checks per merge and combined checks on the result. For native `share`/`branch` subagents, cherry-pick/extract commits **before** `manage_subagents("kill")` (killing deletes branched workspaces). Inspect all **3 GitHub PR channels** (`pulls/<n>/reviews`, `pulls/<n>/comments`, `issues/<n>/comments` + GraphQL `reviewThreads`) before merging any PR.
6. **Report & handoff:** link referenced files with `file://`. On multi-thread summaries lead with the triage line (`N threads · X need you · Y done · Z working`), surface `needs-you` first, and on every `Needs-You` / end-of-session handoff write `threads/<slug>.md` and paste the plain-text `Resume pointers:` block from `manifest.py show`.

*Pins: claude-code 2.1.353 · codex-cli 0.179.0 · agy 1.6.1 · lead: active Antigravity model · headless `claude-opus-5-5`, `claude-fable-5-2` (thought partner & read-only audit → `claude-opus-5-5`), `gpt-6.3-astra` (`medium` → `high`), `gpt-6.2-sol` (`medium`/`high` live sweep) · native `Gemini Helium (Medium|High|XHigh)`, `Gemini Neon (High)`, `inherit`.*
