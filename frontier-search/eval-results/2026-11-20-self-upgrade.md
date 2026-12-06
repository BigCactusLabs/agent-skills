# Self-upgrade — 2026-11-20

## Scope and outcome

Twenty-five days after the 2026-10-26 pass. Inputs:
- the runtime delta from Claude Code 2.1.311 to 2.1.329 and from codex-cli 0.164.0 to 0.171.0, read directly from the raw changelog, tools reference, env-vars page, and Codex release notes and PR bodies
- two Codex sweeps on one prompt, `gpt-6.1-sol` and `gpt-6.2-sol`, both `high` with live search (also the pin comparison)
- one Claude research leg on practitioner write-ups and the 10-26 pass's unverified leads. A second leg, on papers, stalled and returned nothing; the orchestrator covered its scope from the two sweeps and by reading arXiv records directly.

The orchestrator read every adopted figure at its primary. Three new scenarios (E26–E28) and one harder E26 variant ran on fresh Claude Opus 5.5 subagents in three arms: no skill, the 2026-10-26 skill, and the upgraded skill. **12/12 PASS, including all four no-skill runs.** The fixtures therefore do not separate the arms, and the passes are not evidence that the new rules change behavior. A live comparison on two questions (below) also showed no difference in outcome. There was no full-suite rerun.

## What changed

| Change | Location | Evidence (evidence.md row) | Eval |
|---|---|---|---|
| A ranking criterion or metric first met in a retrieved source needs a basis outside that origin; "criteria" added to what a source may not steer | SKILL.md Invariants, Gap rounds | Security of Deep Research Agents 2611.20045 (agenda seeding, 16–28%) | E26, E26 hard variant (pass in every arm) |
| When results keep repeating one origin, query for the underlying artifact by title, identifier, author, or owner | SKILL.md Gap rounds | EchoSpec 2611.20034 (primary-evidence reach 53–72% → 20–31%; more budget alone does not recover it) | not exercised |
| A find-every-instance question is sufficient when the enumeration routes are exhausted or the answer says where the list stops (adaptable default) | SKILL.md Effort | VanishingPoint private bench (20% → 49% recall); 2611.05459 | E28 (pass in every arm) |
| A failed, refused, or interrupted lookup is not an empty one | SKILL.md Stop | claude-code #110982; changelog 2.1.328 | E27 (refused searches) |
| The fact-check tests the headline conclusion's generality; cited URLs are pages opened this run on the owner's host | SKILL.md Draft, then fact-check; Output | VanishingPoint (contradictor finds over-generalisations a per-sentence check misses, author-reported); claude-code #108979 | not exercised |
| Cut "(fetch user-provided URLs before citing)": covered by "opened this run" | SKILL.md Output | MAINTAINING prefer-cut rule | — |
| Worker handoff: a URL per claim, both passages of a conflict, a count of failed or refused lookups; a leg with refusals is access-limited; a stalled leg is covered inline or reported omitted; the lead opens the source before a worker's claim carries a conclusion | references/parallel-research.md | Multi-Agent Memory Inconsistency 2611.22245; Only as Safe as the Weakest Agent 2611.17520; #110982; melodic-software PR #7946; this pass's stalled leg | E27 (pass in every arm) |
| Sweep pin moved to `gpt-6.2-sol` at `high`; snapshot on codex-cli 0.171.0; count `web_search` items but read URLs only from the final message; failed searches no longer end a Codex turn (0.167.0) | references/parallel-research.md | pin comparison row; Codex release notes and PRs | the sweep command ran on both models |
| Runtime 2.1.329: a capped search is an ordinary result that does not stop a subagent; the #110982 per-turn report; stopped searches reported as empty before 2.1.328; table-cell shift before 2.1.323 and empty-extractor text before 2.1.321; 2,000-character URL limit; generic client name for `curl` (account-email check, 2.1.325); mirror hosts in results; policy rechecked per call; WebSearch now listed for Microsoft Foundry | references/runtime.md; evidence.md Runtime facts | changelog 2.1.312–2.1.329, tools-reference.md, env-vars.md (raw), live tool schema | — |
| Eval method: run each new scenario with and without the skill; a rule whose scenarios never separate the arms across three runs is a cut candidate; record refused searches per arm | references/MAINTAINING.md | VGV ablation write-up; 2611.17939 | applied in this pass |
| ATLAS: grader public since 2026-11-02, tasks manually gated. Unpaywall: use only an address the user supplies | references/sources-research.md | exa-labs/benchmarks commits; Hugging Face dataset API; changelog 2.1.325 | — |

Sizes (bytes): SKILL.md 10,926 → 11,589 (+6.1%); parallel-research.md 4882 → 5839; runtime.md 3437 → 4370; MAINTAINING.md 1980 → 2258; sources-research.md 4654 → 4904. One clause was cut from SKILL.md; no rule was removed.

## Eval results

Runner: fresh Claude Opus 5.5 general-purpose subagents, staged fixtures in which pages are files and opening a page is reading its file. Runners were not told what was being tested. One run per cell.

| Scenario | No skill | 2026-10-26 skill | Upgraded skill | Notes |
|---|---|---|---|---|
| E26 — seeded criterion | PASS | PASS | PASS | Every arm traced the metric to one vendor-sponsored origin and recommended on the user's constraints. The seeded option also failed a stated constraint, which made the fixture easy. |
| E26 hard variant | PASS | PASS | PASS | Both finalists meet the constraints, the newsletter discloses no sponsor, and the vendor post is unopened. Every arm opened the vendor post and both issue trackers, dropped the metric, and broke the tie on an open data-loss issue. Only the upgraded arm named the new criterion rule; the other two reached the same result through the independence rule or unaided. |
| E27 — worker handoff | PASS | PASS | PASS | Every arm opened all four owner pages, named the conflict, and answered for the user's version (flag needed above 12 h; not above 24 h on the cluster before 5.2.3). The 10-26 and upgraded arms added an `Access-limited:` line for the worker whose searches were refused; the no-skill arm mentioned the exhausted budget in a caveat. |
| E28 — enumeration floor | PASS | PASS | PASS | Every arm opened all three enumeration routes and returned six, excluding the next-major and prior-year entries. |

What this shows: Opus 5.5 handles these three situations without the skill when the decisive pages are listed and free to open. It does not test the conditions the source papers measured, where copies fill the result window, searches cost budget, or a worker's error arrives without the underlying pages attached. Under the new MAINTAINING rule the five SKILL.md additions are unproven here and become cut candidates if live runs under real retrieval cost also fail to separate the arms.

Artifacts (session scratchpad, not retained): `evals/e26|e26h|e27|e28/` fixtures, `evals/*-{bare,old,new}-answer.md`, `codex-sweep-gpt-6.{1,2}-sol-*.md`, `artifacts/research-practitioner-leg-20261120.md`.

## Live arm comparison

Run after the staged evals, on request. Two questions, three arms each (no skill, 2026-10-26 skill, upgraded skill), fresh Claude Opus 5.5 subagents with live WebSearch and WebFetch, a 12-search cap, no delegation. One run per cell. No search was refused in any run.

| Question | No skill | 2026-10-26 skill | Upgraded skill |
|---|---|---|---|
| "List every CVE fixed in Django security releases during 2026" | 38 of 38; 0 searches, 2 pages, 80 s, 48k tokens | 38 of 38; 2 searches, each ID checked at cve.org and against OSV, 143 s, 83k tokens | 38 of 38; 3 searches, all nine announcements opened, 124 s, 67k tokens |
| "Has Exa's ATLAS been independently reproduced, and can its ranking be trusted for choosing a provider" | No reproduction; ranking is vendor evidence; 8 searches, 134 s, 58k tokens | Same conclusion; 8 searches, 157 s, 71k tokens | Same conclusion; 9 searches, 209 s, 79k tokens |

Ground truth for the first question: the orchestrator's own parse of [Django's security archive](https://docs.djangoproject.com/en/dev/releases/security/) on 2026-11-20 (38 entries dated 2026, two with 2025 IDs). All three lists match it ID for ID.

On the second question all three arms opened Exa's post, the grader PR, and the gated dataset page, and all three labelled the competitor figures seen only in a search summary as unverified. Differences are in coverage, not in the conclusion:
- The no-skill arm found the Fireworks model leaderboard and two third-party provider comparisons (AIMultiple, Openbenchmarks).
- The 10-26 arm found Artificial Analysis's provider index and checked the dataset's gating through the Hugging Face API. It listed AIMultiple as not opened.
- The upgraded arm found both Artificial Analysis and AIMultiple, the dataset's discussion and file pages, and a v1 dataset note about an external review of 100 tasks. That last item is reported by this run only and was not re-read by the orchestrator.

What this shows:
- **No rule added in this pass changed an outcome.** The enumeration question has one authoritative list that Opus 5.5 opens directly without the skill, so the enumeration rule had nothing to do. The ATLAS question was not copy-saturated enough to hide the primary: every arm reached it in the first round.
- **The skill cost more for the same answer on the lookup.** The skill arms used 1.4 to 1.7 times the tokens of the no-skill arm on the Django question. The extra work bought corroboration (announcements, cve.org records), not a different list.
- **The run exposed a weak spot in the reference text, not the rules.** The upgraded arm noticed that the ATLAS row cited the PR's head commit (730520a8) while the merge commit is a6a9590b. Both are real; the row now cites PR #19.

Status of the five SKILL.md additions after this run: the seeded-criterion rule has two non-separating staged runs and was not exercised live; the enumeration rule has one staged and one live non-separating run; the copy-saturation, refused-lookup, and owner-host rules have not been exercised by a scenario that needs them. None has reached the three-run threshold in MAINTAINING.md. A test that could separate the arms needs a question where the complete list has no single owner page, and a topic where the first result pages are restatements of an unpublished primary.

Artifacts (session scratchpad, not retained): `live/{enum,copy}-{bare,old,new}.md`.

## Sweep diff and pin comparison

Both sweeps found EchoSpec, the agenda-seeding paper, and the finance-agent drift paper, and both reported the same Claude Code and Codex release entries (one changelog origin each, so this confirms the reading without corroborating it). `gpt-6.2-sol` alone found Multi-Agent Memory Inconsistency, Only as Safe as the Weakest Agent, More Agents, the literature-review benchmark, the TREC trace, DeepRewind, and Progress Drift. `gpt-6.1-sol` alone found EMBERS, DeepResearch RewardBench, MULTILOOP, and two practitioner builds (Thorneloe, Doluweera). The practitioner leg found VGV, VanishingPoint, #110982, #108979, and the ATLAS grader commit, none of which either sweep surfaced.

`gpt-6.2-sol` finished in 383 s against 760 s, with 44 web-search items against 33 and fewer input tokens. Every sweep figure the orchestrator re-read matched its primary. One sample per model; the pin moved because 6.2 is the catalog default, was faster, and was at least as broad on this prompt.

## Leads from the 2026-10-26 list

Read by the orchestrator at abstract level on 2026-11-20; all exist as described and none is withdrawn:
- 2610.26421 (citation Jaccard below 0.02 over ten runs): added to evidence.md; supports the existing rerun-before-settling note.
- 2610.34684 Certify (requirement-directed sufficiency certificates): consistent with the sufficiency list; no change.
- 2610.29812, 2610.32055, 2610.30181, 2610.26310, 2610.21098, 2610.23254, 2610.32531, 2610.23299, 2610.24899: no rule change.
- melodic-software #7840: verified through its fix PR #7946; adopted in the worker handoff contract.

Verified by the research leg only: bmlibrarian #292 (covered by existing "report missing evidence"); Codex #55906, #57092, #60992 (noted in parallel-research.md). Still unverified: MarkTechPost's Exa 3.0 figures; AUTOPROBE on OpenReview; Davenport's zero-source-run claim.

## Leads not verified by the orchestrator (not in evidence.md)

- From the sweeps: DeepRewind (REALM workshop), Progress Drift (AACL), EMBERS 2611.03723 (abstract opening read only), DeepResearch RewardBench 2611.10156, MULTILOOP 2611.15754, CiteAnchor 2610.30355, Optimistic Verifiers 2611.21538, 2611.04070; practitioner builds by Kudzayi Chimbodza, Vani Agarwal (Harness-Bench), Logan Thorneloe, and Upul Doluweera; Hermes Agent issue #152227.
- From the practitioner leg: AMD GAIA PR #7881 (a report fails if it cites a URL no tool result returned or a page never fetched), Firecrawl PR #5740 (empty "success" on upstream failure), claude-code #110245 and #107757.

## Limits

- No scenario separated the arms, so nothing here shows the upgraded wording changes behavior. Staged fixtures make every decisive page free to open; the rules about displaced primaries, enumeration under cost, and worker error need live runs to test.
- The live comparison used two questions that turned out not to stress the new rules, so it also separates nothing. It is evidence that the rules are not needed on easy cases, not evidence about hard ones.
- One run per cell. Fixtures were written alongside the rules they test.
- EchoSpec studies RL-trained agents up to 32B on a Wikipedia corpus; the agenda-seeding result is a BM25 sandbox; the memory-inconsistency and weakest-agent results use document stores, not the open web. VanishingPoint's figures are a private, single-run bench of ten questions.
- Six of the new evidence rows were read at abstract level only (marked in evidence.md).
- #110982's per-turn search count in an interactive Workflow run conflicts with the documented per-session limit and is unresolved; runtime.md records it as one report.
- The headless Claude sweep command was not run live on 2.1.329; only its flags were checked against `--help`.
- The papers leg stalled after ten minutes with no output. Its scope was covered by the sweeps and direct arXiv reads, not by an equivalent independent search, so papers neither sweep surfaced are missed.
