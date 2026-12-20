# Worktree Safety, Verification, Integration, & Skill Tests

Read before preparing linked worktrees, running long verification commands, integrating worker branches, merging PRs, or validating edits to this skill.

## Worktree prep & test ownership

1. **Inspect before branching:** check current branch, HEAD SHA, and dirty state in the lead checkout. Never stash, reset, or discard uncommitted user edits (`git worktree add` branches from a commit, so uncommitted edits are not copied).
2. **One linked worktree per headless Claude writer (sandboxed):**
   ```bash
   git worktree add ../<repo>-wt-<task> -b <task> <base-sha>
   ```
   Record `<base-sha>`, `main` SHA, and integration-branch SHA before launch.
3. **Readiness once per worktree:** run the smallest existing bootstrap/doctor/test-discovery check (never the full suite as a readiness probe) and pass exact verified commands in the brief.
   - **SwiftPM / Xcode / macOS-media:** run host `swift test --scratch-path "$TMPDIR/..."` and dispatch Claude writers with `allow_bash: false`.
   - **Offline builds (`allowed_domains: []`):** fetch and attach real external API/protocol schemas or fixtures *before* launch so workers never guess external formats.
4. **Ownership & hygiene:**
   - Lead defines contract-derived acceptance cases; implementers add regressions reusing established repo fixtures; expensive e2e/simulator suites get one integration owner (never run competing heavy suites across parallel workers).
   - Use `rg` (respects `.gitignore`), never `grep -rn` across `.build/` or `node_modules/`.
   - Never call `manage_task("kill")` on an already-finished task — confirm `RUNNING` first.
5. **Preserve scope, logs, and true exit status:** inspect dry-run/selection before slow suites; capture logs and real exit codes without pipeline masking (`set -o pipefail` or an explicit `.exit` file); record `tested_sha` + dirty state alongside results (never relabel an earlier check onto a later code SHA without verifying an intervening docs-only diff, and never rerun solely to re-read output).

## Worktree git safety & serial integration

A write worker with `Bash` (especially `allow_git_commit: true`) can plant a nested `.git` repo or tamper with worktree gitdir pointers (`commondir`, `gitdir`, `config`, `config.worktree`), causing a later lead `git` command to load untrusted hooks or `core.fsmonitor`.

1. **Verify SHAs first:** confirm `main` and the integration branch are still at their pre-dispatch SHAs.
2. **Run `--check-worktree` BEFORE host builds or ANY `git` command inside a worker worktree** (`git status`, `git diff`, and `git worktree remove` all count):
   ```bash
   python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py --check-worktree --clean-cc-writes /abs/path/to/worktree-root
   ```
   - **Exit `0`:** clean (`--clean-cc-writes` safely removes root and nested untracked `.claude/.cc-writes` residue and empty parent `.claude/` dirs when no issues exist; without it, stderr notes any residue).
   - **Exit `1`:** `tampered:` (scope breach), `inspect (build-checkout):` (nested `.git` in `.build*/checkouts` or `SourcePackages/checkouts`), or `inspect:` (nested repo/submodule/active `config.worktree`). Re-run with `--ignore-build-checkouts` *only* when the sole findings are verified host SwiftPM/Xcode build checkouts. For any `tampered:` or other `inspect:` finding, run **no `git`** in that tree: copy only verified source edits and remove with authorized `git worktree remove --force <path>` from the lead checkout.
   - **Exit `2`:** usage error (passed a subdirectory instead of the worktree root).
3. **Read the diff before running worker-modified code:** `--check-worktree` checks git metadata only — always read changed tests, build scripts, and hook scripts before executing them.
4. **Serial integration & combined checks:** integrate one branch/worktree at a time onto an integration branch (for native `share`/`branch` subagents, cherry-pick/extract commits **before** `manage_subagents("kill")`). Run targeted checks per merge and combined checks on the integrated tree.
5. **3-channel GitHub PR check & user-authorized closeout:** before merging any PR or declaring it clean of reviewer/bot comments (e.g., `chatgpt-codex-connector`), inspect **all three channels**: `pulls/<n>/reviews`, `pulls/<n>/comments`, AND `issues/<n>/comments` (+ GraphQL `reviewThreads`). Keep pushes, PR mutations, merges to `main`, and branch/worktree removals user-authorized.

## Skill regression tests & live probes

Run automated unit tests (sandboxed, zero API calls) after any edit to scripts or docs in this skill:

```bash
cd ~/.gemini/config/skills/gravity-orchestrator && \
python3 -m unittest scripts.test_dispatch_claude scripts.test_dispatch_codex scripts.test_manifest scripts.test_dispatch_wave scripts.test_skill_docs
```

What the suite verifies:
- **`test_dispatch_claude`:** JSON validation, alias/Haiku/bypass refusals, `user_approved_max`, read-only `generation >= 3` cap (`allow_extra_review_round`), `read-only` & Seatbelt `workspace-write` argv/settings (`allow_local_binding`, `allow_local_ports`, `no_session_persistence`), `$GRAVITY_SCRATCH_DIR`, main-checkout brief leak warnings, secret env scrubbing, sub-orchestrator pinning & `--parse` audit (`audit_ok`, `max_spawn_depth <= 1`, `local_bash` separation), quota visibility (`seven_day`, `usage_scopes_at_limit`), model-scoped & global 429 cooldowns, `network_error`, OAuth `auth_error` detection & preflight, `--cleanup-temps`, race safety, and `--check-worktree` (`--clean-cc-writes` on root + nested residue) against real linked worktrees.
- **`test_dispatch_codex`:** strict `-s read-only`, `-c approval_policy="never"`, `--no-subagents` (on `start` only), `--ignore-rules --ignore-user-config`, `ephemeral`, `purpose` (`review`/`plan-critique`/`frontier-sweep` + `gpt-6.3-astra` / `gpt-6.2-sol`), `user_approved_max`, review `generation >= 3` cap (`allow_extra_review_round`), `images`, race/stdin safety, and `--parse` (`complete`, `audit_ok`, `subagent_calls`, `warnings` vs `errors`, `web_search_count`, `search_misses` vs `command_failures`).
- **`test_manifest`:** atomic `init`/`upsert`/`upsert-batch`/`sync-wave`/`decision`/`pending`/`render`/`show`, monotonic counters, and plain-text `Resume pointers:`.
- **`test_dispatch_wave`:** mixed Claude+Codex waves, concurrency cap ≤3, fail-closed prevalidation (invalid records, duplicate targets, model-scoped cooldown, expired Claude auth), and runtime Claude `auth_error` / scoped `rate_limited` wave abort (skipping matching queued Claude legs without disturbing Codex).
- **`test_skill_docs`:** frontmatter, **`SKILL.md` `< 12,000` chars**, **`references/*.md` `<= 3` files**, zero hardcoded `/Users/` or `/home/` paths, and all local links + `#heading` anchors resolve.

### Bounded live probes (CLI / transport changes only)
Never spin up live paid worker turns for prose edits. Run bounded live probes on a scratch fixture outside production repos *only* when CLI flags, Seatbelt sandbox keys, or stream-json/JSONL transport change, verifying:
1. `claude --version` / `claude auth status` and `codex --version` / `codex login status`.
2. Read-only Opus `medium`, Fable `medium`, and Fable→Opus `Explore` audit (`complete: true`, `audit_ok: true`, `max_spawn_depth: 1`).
3. Linked-worktree Opus `workspace-write` (`auto`, Seatbelt `observed_sandbox_enabled: true`, `$GRAVITY_SCRATCH_DIR` write, `--check-worktree --clean-cc-writes` exit `0`, main checkout untouched).
4. Read-only Codex `gpt-6.3-astra` `medium` review (`stderr` clean of approval warnings, `audit_ok: true`, `subagent_calls: 0`) + `gpt-6.2-sol` `medium`/`high` `frontier-sweep` (`complete: true`, `web_search_count >= 1`, `command_failures: 0`), plus mixed `dispatch_wave.py --cleanup-temps`.
5. Clean SIGINT stop (`complete: false`, partial artifacts preserved) and native `research` (`Gemini Helium (Medium)`).

Record date, CLI versions, and requested vs observed outputs honestly; never claim live coverage from stub tests alone.
