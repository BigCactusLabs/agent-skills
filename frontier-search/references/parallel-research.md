# Parallel research and cross-model checks

Read when considering a probe-time sweep or disjoint research legs. Runtime policy and user authorization govern subagents and external research CLIs; when either is restricted, work inline without a warning or degraded-status footer. `low` disables both.

## Disjoint research legs

At `med`/`high`, dispatch only when a gap needs >2 fetches and >1 search **and** separates into non-overlapping players, sub-questions, or source classes. Fan-out buys breadth, not depth on one thread. At `high`, legs may run in parallel.

Brief each worker with the exact gap, boundaries, source tiers, frontier posture, and expected output. Require structured findings with a URL per claim (a bare source name is not a citation), uncertainty, open gaps, both passages of any conflict it met, and its count of failed, refused, or capped lookups; carry those into synthesis. Workers share any session-wide search cap, and a refused search does not stop a worker from writing: a leg that reports refusals, or no count, is `Access-limited:` for what it could not search. A leg that stalls or fails returns nothing; cover its scope inline or report it under `Omitted:`. A worker's report is a lead to its sources, not a reading of them: open the source before a worker's claim carries a conclusion, and reopen both sides of a conflict that arrived from different workers. The primary researcher decides what to chase next and how to weigh evidence. Fan-out stays one level deep: workers do not re-delegate, because each handoff drops findings.

A permitted cross-model worker may also take a closed-ended leg, such as version checks or a known list of contested claims, under the same scope, citation, budget, and authorization rules.

## Independent cross-model sweep

At `high`, or `med` for a decision the user will act on, launch a background sweep of the full question **at probe time**, when permitted, on an installed, authenticated engine from a **different model family** (Claude primary → Codex/GPT; Codex/GPT primary → Claude). A same-family rerun is not triangulation. Skip silently for pure lookups, `low`, or no independent engine; never install or authenticate one to force a sweep.

Claude primary (or an Antigravity lead with `gravity-orchestrator`) → Codex (pin moved 2026-11-20 after a same-prompt run against `gpt-6.1-sol`, recorded in [evidence.md](evidence.md)):

When `gravity-orchestrator` is available, dispatch via `~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_codex.py` with `"purpose": "frontier-sweep"`, `"web_search": "live"`, `"model": "gpt-6.2-sol"` (or `"gpt-6.2-astra"` for hard judgment), `"effort": "high"`, and `"permission_mode": "read-only"` — this adds env scrubbing, `--ignore-rules`, `--ignore-user-config`, exclusive generation markers, and `--parse` (`web_search_count`). Otherwise, pass `--ignore-rules --ignore-user-config` explicitly on standalone `codex exec`:

```sh
codex exec --ignore-rules --ignore-user-config -s read-only -c 'web_search="live"' \
  -m gpt-6.2-sol -c model_reasoning_effort=high --skip-git-repo-check --json \
  --output-last-message <scratchpad>/codex-sweep-$(date +%s).md \
  "<question + frontier signal posture>" </dev/null
```

Codex primary → Claude (web tools must be allowed explicitly; run live on Claude Code 2.1.311, flags re-checked on 2.1.329):

```sh
claude -p "<question + frontier signal posture>" --model opus \
  --allowedTools "WebSearch,WebFetch" </dev/null > <scratchpad>/claude-sweep-$(date +%s).md
```

Keep the prompt before `--allowedTools`, which takes a variable-length list. In `-p` the 200-call limit counts per run and does not refill by default (v2.1.290+), so it is hard for one sweep. The `opus` alias tracks the current Opus; Bedrock, Vertex, and Foundry may map it to an older build, and WebSearch is unavailable on Bedrock.

Use a unique output path and reject a sweep file older than its launch. Headless runs of either CLI can bill without a consent prompt; use only existing authorization.

### Choosing or replacing the pin

Lineups change monthly; confirm an ID is live first (Codex: `~/.codex/models_cache.json`; Claude: the installed CLI's model list). Snapshot 2026-11-20 (codex-cli 0.171.0, Claude Code 2.1.329):

- **Always pin model and effort.** Unpinned, `codex exec` runs the catalog's top model at its default effort, listed locally as `low` for `gpt-6.2-sol` and `gpt-6.1-sol`.
- **Codex:** `gpt-6.2-sol` is the workhorse and the catalog default since 0.171.0, `gpt-6.1-sol` the previous generation; the Astra tier (`gpt-6.2-astra`; `gpt-6-astra` was ~5× cost) is for a hard judgment; `gpt-6-luna` and `gpt-5.6-*` (no bare `gpt-5.6`) fit enumerable lookups, not a sweep. Never pin `gpt-5.5` (legacy), `gpt-reserve` (hidden), or the Terra tiers (user decision 2026-10-26); skip `ultra` effort (auto-delegates).
- **Claude:** prefer `opus`. Fable-tier silently bills usage credits in `-p`; use it only when the question demands it. Haiku is too weak for a sweep.
- **Codex flags:** `web_search` accepts `disabled`, `cached`, `indexed`, `live`; only `live` reflects current state. `--search` is a top-level flag, not an `exec` flag. Pass `web_search` explicitly: since 0.161.0 implicit client settings no longer override server or saved-thread settings. Since 0.162.0 a custom provider with `external_web_access = false` keeps hosted search off the live web whatever the prompt says, so confirm a sweep searched live before treating it as a freshness check. Since 0.167.0 a failed search returns to the model as an unsuccessful tool output instead of ending the turn, so a finished sweep may have searched less than it appears: count completed `web_search` items in the `--json` stream, but read findings and URLs only from the final message (web-search items can lose their URL or repeat `id` keys: codex #55906, #57092, #60992). `literature_search_query` (0.166.0) exists only for models that advertise it.

## Using the sweep

Run the main loop while the sweep works; it uses no rounds, but shared tool caps apply. At synthesis, the sweep is a check, not a second author: its agreement adds confidence only through independent evidence; its new leads are unverified until fetched; a disagreement gets primary-source priority in the fact-check and, if unresolved within budget, is reported with both sources. Models can share errors, and neither model's output substitutes for reading the source.
