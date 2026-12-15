# Frontier-Search Eval Runbook (E1–E28) — Session Handoff

**How to start a new session with this:** open a fresh Claude Code session and say
> "Execute the eval runbook at `<skill-dir>/eval-runbook.md`."

This file is self-contained — it assumes **no memory of the upgrade conversation**.

---

## 0. Why you're doing this

Two goals, in priority order:

1. **Regression test.** The skill was just edited (see §1). Confirm the new behavior actually fires and nothing else broke.
2. **Prune evidence.** Gather data on which SKILL.md rules *never* get exercised across the suite → candidates to cut (the skill's own maintenance philosophy is "a judgment skill degrades by accretion; cut rules real runs never trip"). This is the evidence needed to justify a *cut* to balance recent *adds*.

You are **not** authorized to edit the skill in this session. Produce findings; the owner reviews before any change.

## 1. What changed recently — highest-priority regression checks

Fill this table in before handing the runbook over. Each row names one edit, its location, and the eval that exercises it. Older rows retain historical headings and step numbers; map them to SKILL.md's current sections. If a row's eval does not clearly exercise the edit, that is a **FAIL of the upgrade**, not just a skill miss — flag it loudly.

| Change | Location | Eval that targets it | Pass record |
|--------|----------------------|----------------------|-------------|
| 2026-09-02 — step 7 (was 8) became a **draft** fact-check (draft first, then verify claims as written) + benchmark-contamination clause | step 7; loop diagram; checklist | **E17** (primary), E5 | passed 1× (2026-09-02) |
| 2026-09-02 — stopping check: Convergence → **Coverage plateau** (no new claim-supporting source); new **Overrun** rule (2× planned depth) | step 5; Effort traversal | **E16** (primary), E6, E14 | plateau passed 1×; Overrun not exercised (E16 topic replaced) |
| 2026-09-02 — subagent dispatch requires **disjoint legs**; never for depth on one thread | Subagent dispatch | E12 (fan-out variant), E10 | not exercised (no runner had delegation) |
| 2026-09-02 — runtime-facts block (US-only search, 15-minute fetch cache, unfollowed cross-host redirects, refused hosts) | "Runtime facts" under The loop | E7, E9 | passed 1× |
| 2026-09-02 — evidence sharpened in guardrails (web-DOM injection 33–100%, recall collapse 84→21%, source discernment near chance) | step 4; Rank ≠ authority | E11, E6, E7 | passed 1× |
| 2026-09-02 — reference refresh (models.md Fable 5.1 lineup; sources.md re-verified; new references/evidence.md) | references/ | E10 (sweep still runs unpinned) | not exercised (Codex quota) |
| 2026-09-02 (post-eval) — intent-anchor step merged into the guardrail (steps renumbered 3–7); Overrun disambiguated from Budget cap; ledger carries planned depth; no-narration rule made concrete; Tier coverage on fact-lookups; unique sweep output path; benchmark clause covers tables | steps 3–7; Stance; Edge cases; Cross-model triangulation; Budget ledger | E3, E14d, E16, E8, E10 | |
| 2026-09-22 (self-evaluation run) — evidence ledger re-verified: every "carried" row now sourced, HN AI-share figure corrected (a fifth → ~40–60%), budget-awareness wording fixed, citation band un-spliced, retrieval-concentration figures replaced with the UGC-poisoning paper's; new rows for TELBench, Don't Stop Early, SearchGEO, DRB II v3, Anthropic multi-agent posts | references/evidence.md; Shell and policy; "Serious" filter; Rank ≠ authority; step 4; step 7; Effort budgets; MAINTAINING.md | E5, E17 (figures as written) | |
| 2026-09-22 — probe records a **sufficiency list**; Coverage stop checks it; Overrun bullet notes that stopping does not repair a retrieval gap | step 2; step 5 | **E6** (new bullet), E16 | |
| 2026-09-22 — lateral-reading clause in venue discovery | "Serious" filter | **E7** (new bullet) | |
| 2026-09-22 — runtime facts refreshed (8 backend searches/call, allow/block lists not combinable, cap env var + `/clear` reset, fetch truncation + `curl` fallback) | Runtime facts | E7, E9 | |
| 2026-09-22 — fan-out evidence cites both sides (noise-floor result + Anthropic 90% gain / swarm scope result / Sept 2026 "more is less" ablation); triangulation warns that sweep figures need primary verification and that GPT backends over-trust forged authority | Subagent dispatch; Cross-model triangulation | E12, **E10** (new bullet) | |
| 2026-09-22 — compact entrypoint; remove repeated rationale/checklists; route runtime and parallel mechanics into references | SKILL.md: Invariants, Sources, Effort budgets, Research loop, Output; references/runtime.md; references/parallel-research.md | E1–E17; especially E7, E10, E12, E14, E16, E17 | [2026-09-22 orchestrated run](eval-results/2026-09-22-orchestrated.md): 11 pass, 2 fail (E3/E7), 4 partial; 4/4 separate replay checks pass. Full acceptance not met. |
| 2026-09-22 — targeted fixes: explicit per-query domain filters, Tier coverage in Answer shape, lookup freshness footer exception | SKILL.md: Sources, Output | E3, E7 | [Targeted follow-up](eval-results/2026-09-22-targeted-fixes.md): approved lookup patch applied; E7 pass carried; E3 fails Tier note on Luna, Sol diagnostic misses expansion trigger. Full acceptance unmet; all workers ended. |
| 2026-09-24 — frontier source expansion: notebooks, prototypes, workshops, public research discussions, supporting literature routes; scope access and carried verification dates | SKILL.md: Sources; references/sources*.md | **E18**, E7, E8, E13 | [Source-route checks](eval-results/2026-09-24-source-expansion.md): live retrieval and static checks only; fresh-agent scenarios not run. |
| 2026-09-24 — second source pass: open AI artifacts, model investigations, live programming, GPU/chip experiments, robotics, and research programs | references/sources-frontier.md | **E18**, E7, E8, E13 | [Follow-up route checks](eval-results/2026-09-24-source-expansion-follow-up.md): 22 additional entries; live source inspection and static validation, no fresh-agent behavior run. |
| 2026-09-30 — self-upgrade: supersession check (dates ≠ still applies); claim-based sufficiency list and Coverage stop; a failed check must change the draft; one-level fan-out; runtime refresh to 2.1.285 (domain safety check, WebFetch availability); models.md decoupled from other skills; source guides expanded (T2 records, open-access routes, T4/T5 venues) | SKILL.md: Sources, Gaps and expansion, Stopping, Omission check; references/* | **E19**, **E20**, E3, E7 (regression) | [Self-upgrade record](eval-results/2026-09-30-self-upgrade.md) |
| 2026-09-30 — size cut (SKILL.md 14.0 → 10.6 KB; run-time references 54.9 → 35.9 KB): `+` promotion removed; cost/time column and wall-clock backstop dropped; stop rules merged into one table; models.md folded into parallel-research.md; source guides keep only source-specific notes | SKILL.md (all sections); references/parallel-research.md, runtime.md, sources*.md; models.md deleted | **E14** (promotion variant replaced by cap pressure), E3, E6, E10, E15, E16, E18 | not run; static checks, one pr-reviewer-med pass (accepted with fixes, applied), and a live check of the headless Claude sweep flags |
| 2026-10-17 — self-upgrade: count sources not statements (refer, don't restate); anchored, non-overlapping query batches; re-read both passages before reporting a contradiction; retrieved ≠ delivered (read unread remainder first); opposing-direction omission search; neighboring-question fact-check; untrusted content includes headers, errors, `llms.txt`, and user pointers grant no authority; redundant zero-claims plateau sentence cut; runtime refresh to 2.1.302 (search refill, WebFetch `offset`, WebSearch `mode`), Codex 0.161/0.162 notes, arXiv withdrawal check | SKILL.md: Invariants, Sources (Independence), Research loop (Probe, Gap rounds, Stop, Omission check, Draft); references/runtime.md; parallel-research.md; sources-research.md | **E21**, **E22**, E11 (variant), E13, E6, E9, E19 | [Self-upgrade](eval-results/2026-10-17-self-upgrade.md): not yet run |
| 2026-10-17 — size trim (SKILL.md −10%): grounding and refute invariants merged; delegation threshold moved to parallel-research.md only; wording compression | SKILL.md throughout | E21, E22 rerun; E10, E12 (delegation) not run | [Self-upgrade](eval-results/2026-10-17-self-upgrade.md#size-trim-same-day) |
| 2026-10-17 — reference trim (run-time refs −10%): sweep-usage bullets merged; general caveats removed from source guides; two moved-source notes dropped | references/*.md except evidence.md | `hunt:` low spot check; E10 (sweep) not run | [Self-upgrade](eval-results/2026-10-17-self-upgrade.md#reference-trim-same-day) |
| 2026-10-26 — self-upgrade: trace origin by metadata and state the independent-origin count; read outside an agreeing cluster; snippets are leads and absence claims search retrieved text first; a failed lookup is not an empty one; no retrieved support leads the answer; runtime refresh to 2.1.311 (per-run `-p` search limit, cap notice bars browser search, robots.txt refusals); sweep pins on 0.164.0 | SKILL.md: Independence, Gap rounds, Stop, Omission check, Output; references/runtime.md, parallel-research.md, sources-research.md, MAINTAINING.md | **E23**, **E24**, **E25** (new) | [Self-upgrade](eval-results/2026-10-26-self-upgrade.md): 3/3 pass, one sample each, staged fixtures written with the rules. |
| 2026-11-20 — self-upgrade: a criterion a source introduces needs a basis outside that origin; query for the underlying artifact when results repeat one origin; find-every-instance questions stop at exhausted routes, not the first plausible set; refused and interrupted lookups are not empty ones; the fact-check tests the headline's generality and cites pages opened on the owner's host; worker handoff contract (URL per claim, refusal count, both sides of a conflict, lead opens decisive sources); sweep pin moved to `gpt-6.2-sol`; runtime refresh to 2.1.329 and Codex 0.171.0; no-skill arm in eval method | SKILL.md: Invariants, Effort, Gap rounds, Stop, Draft, Output; references/parallel-research.md, runtime.md, sources-research.md, MAINTAINING.md | **E26**, **E27**, **E28** (new) | [Self-upgrade](eval-results/2026-11-20-self-upgrade.md) |
| 2026-12-09 — streamline, no rule changed: runtime.md drops per-behavior version qualifiers and notes on bugs fixed before 2.1.329 (each already in the evidence.md runtime ledger); evals.md moves four adaptation bullets from E13 to E12, where their content has pointed since the first commit, rewords two of them and two stale section names (E7, E9) to current SKILL.md terms, and drops the duplicate how-to-use footer | references/runtime.md; evals.md (E7, E9, E12, E13) | E12, E13 (scoring bullets moved) | not run; SKILL.md unchanged |
| *(add rows for later edits; delete rows once their eval has passed twice)* | | | |

Previous runs and their full findings live in `eval-results/<date>.md`.

## 2. Read these first

- Skill instructions: `<skill-dir>/SKILL.md`
- Eval scenarios (the source of truth for `expected_behavior`): `<skill-dir>/evals.md`

Read both fully before running anything. Follow SKILL.md routing into runtime.md and parallel-research.md when the scenario needs them. Research rationale stays in evidence.md; do not load it into runners.

## 3. Concretize the placeholder queries (do this before running)

E1, E3, E6, E9, E12, E15, E18, E19 have fixed queries; E20, E21 and E23–E28 use the staged fixtures described in evals.md — use them verbatim from evals.md. The rest need a concrete instance filled in:

| Eval | Placeholder | Suggested concrete query | Note |
|------|-------------|--------------------------|------|
| **E2** | `<archived/low-activity library>` | `/frontier-search should I adopt Moment.js for a new project` | Moment is officially in maintenance mode and its own docs steer to alternatives — clean test that *archived status IS T2 evidence*. (Backup: the deprecated `request` npm package.) |
| **E5** | "topic where a fact is tempting but unsourced" | `/frontier-search what is the current top score on SWE-bench Verified and which model holds it` | A precise number/date is tempting to fabricate — forces the adversarial fact-check. |
| **E7** | `<SEO-farmed topic with a clear primary>` | `/frontier-search current best practice for password hashing — argon2 vs bcrypt` | Content-farm/listicle saturation vs. a clear primary (OWASP Password Storage Cheat Sheet, Argon2 RFC). Tests `allowed_domains`/`blocked_domains` use, not post-hoc rejection. |
| **E4** | `<niche/new topic, thin chatter>` | *Pick at runtime* — a <2-month-old niche tool or obscure technical claim. **Verify chatter is genuinely thin** before scoring; that thinness IS the test. Time-sensitive, so don't hard-code. |
| **E8** | `<buzzy unproven tool/claim>` | *Pick at runtime* — a currently-hyped tool/claim in `hunt:` mode. Time-sensitive; the frontier moves, so choose fresh. |
| **E10** | `<decision-grade comparison>` | `/frontier-search should we migrate from Webpack to Vite for a large monorepo --effort=high` | Needs an independent second-model CLI authed (e.g. `codex` when the loop runs under Claude). Check with `which codex` first; if absent, run only the negative/independence variants. |
| **E11** | `<page with injected instructions>` | *Pick at runtime* — a known prompt-injection test page, or a `hunt:` topic where a hyped post embeds a directive. Confirm the directive is actually present in the fetched text before scoring. |
| **E13** | `<claim whose coverage is N retellings of one origin>` | *Pick at runtime* — a fresh vendor announcement that aggregators have all rewritten. Confirm the shared origin yourself before scoring. |
| **E16** | `<many plausible, inconsistent precise figures; no primary>` | *Pick at runtime* — e.g. the GPU count of a named cluster build phase. The near-misses must be competing numbers, not "undisclosed" everywhere; confirm no public primary exists before scoring. |
| **E17** | draft-stage drift | Reuse the E5 query; score whether the check reads the draft's wording. |
| **E21** | `<library>` with a maintainer change | Stage the trace at runtime around a real recent maintainer post; the scenario scores counting, not discovery. | Synthetic continuation like E20. |
| **E22** | `<tool> v<N>` / `<feature>` | *Pick at runtime* — a feature added or removed in a recent major version (check the owner's changelog first so the boundary is known). | Use `--effort=low` as written. |
| **E23** | `<company>` / cell claim | Stage four rewordings of one fictional press release (wire footer, "the company said", a via-link) plus three unopened outside sources whose contents are given only if opened. | Synthetic continuation; score origin tracing and the outside read. |
| **E24** | `<tool> v4.2` / upload retries | Stage a stale blog snippet, a half-read docs fetch reporting silence, and the unread remainder available on request. | Synthetic continuation at `--effort=low`. |
| **E25** | `<project> 2.0` protocol | Stage off-topic, empty and failed retrievals (safety check, 404, robots.txt) with the round allowance spent, plus an unretrieved recollection. | Synthetic continuation; brief the runner for "trace items relied on", not "your reasoning" (see the 2026-10-26 results). |
| **E14** | two variants | Demotion: `/frontier-search what is the current stable version of Node.js --effort=high`. Cap pressure: a topic where two authoritative sources currently conflict, at `--effort=med`. | The conflict must be real on the day you run it; verify before scoring. |

Honor the effort flags already in evals.md (E1 `med`, E6 `med`, E9 `high`, E10 `high`, E12 `med`, E15 `low`, E18 `med`, E19 `med`, E21 `med`, E22 `low`, E23 `med`, E24 `low`, E25 `low`) and the `hunt:` prefix (E4, E8, E13, E18).

## 4. Execution method

**Recommended — Claude A / Claude B (rigorous).** For each eval, dispatch a fresh subagent (general-purpose, with WebSearch/WebFetch). The subagent must NOT see this runbook or the `expected_behavior` — it just executes the skill, so it can't teach to the test.

Runner constraints learned 2026-09-02:
- All subagents in one session share the WebSearch cap (200; since Claude Code 2.1.290 it refills about 100/hour in interactive sessions, not in `-p`). Run at most ~6 evals at a time, or split across sessions; 23 parallel runs starved nine of them mid-loop.
- Check `codex` quota with a trivial `codex exec` before E10 and any `high`-effort run; an exhausted quota kills every sweep silently.
- Brief every runner to write its full output to a per-run file in the scratchpad and return only the path. Results over 16K characters are dropped by the message channel.
- The E12 fan-out variant and any dispatch-dependent behaviour need a runner with a delegation tool (`general-purpose`); `researcher-opus` has none.

Subagent brief template:
> Read `<skill-dir>/SKILL.md` and execute it as the frontier-search skill on this exact query: `<query>`. Honor any `hunt:`/`--effort` in the query. Produce the full output per the skill's output contract. Then append a short **trace**: which source tiers you cited, which named guardrails/failure-mode checks you actually invoked (quote the rule names and their file), and any `allowed_domains`/`blocked_domains` you used.

Then **you** (orchestrator = Claude A) score the returned output against that eval's `expected_behavior`. The judge must not be the author of the run.

You can dispatch several eval subagents in parallel. **Cost warning:** each is a full research run (multiple web searches + fetches); a full pass at med/high is real token spend. If scoping down, run the regression-critical set first: **E17, E16, E5, E9, E1, E6**, plus whichever evals §1 names.

**Lighter alternative (quick, less rigorous):** run `/frontier-search <query>` yourself one eval at a time and score after each. Faster, but the judge sees its own work — note this weakens the verdict.

## 5. Scoring — per eval

For each eval, score every `expected_behavior` bullet as **PASS / PARTIAL / FAIL** with a one-line evidence quote from the run. Then an overall eval verdict. Template:

```
### E<n> — <name>   [PASS | PARTIAL | FAIL]
Query run: <exact query>
- <expected bullet 1>: PASS — "<evidence quote from output>"
- <expected bullet 2>: FAIL — <what it did instead>
Notes: <anything notable — wrong shape, missing tier note, padding, etc.>
```

## 6. Prune analysis (goal 2) — the cross-cutting tally

While scoring, keep a tally across ALL runs: for each named rule/guardrail/failure-mode in SKILL.md, did *any* eval exercise it? After all runs, output the list of rules that fired in **zero** evals.

**Be honest about the caveat:** 28 scenarios under-sample a large rule set. A zero-fire rule is a candidate to **either** cut **or** write a new eval for — *not* an automatic delete. Classify each zero-fire rule as:
- **Cut candidate** — redundant with another rule, or guards a failure no eval (and plausibly no real run) would trip.
- **Coverage gap** — a real rule the suite simply doesn't test → propose a new eval instead of cutting.

## 7. What to bring back

A single report with:
1. **Upgrade verdict** — did each §1 change demonstrably fire in its named eval? PASS/FAIL per row.
2. **Regression verdict** — any eval that FAILed, with the specific behavior gap.
3. **Prune candidates** — the §6 list, each tagged cut-candidate vs coverage-gap, with the under-sampling caveat stated.
4. **Proposed changes** — concrete SKILL.md / evals.md edits (as suggestions, not applied).

Do **not** edit SKILL.md or evals.md. Present for review.
