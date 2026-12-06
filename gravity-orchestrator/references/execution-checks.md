# Worktree readiness, checks, and integration safety

Read before preparing linked worktrees, assigning test ownership, running long verification commands, or integrating worker commits.

## Test ownership and reuse

- **The Lead defines acceptance cases** derived from the authoritative contract.
- **Implementers author and run routine regressions** inside their owned paths, reusing the repo's established fixtures and test harnesses. Do not rebuild duplicate harnesses per increment; assign one owner for shared harness changes.
- **One owner for expensive checks:** full builds, end-to-end suites, or simulator runs get a single integration owner. Avoid launching competing memory- or CPU-heavy test suites across parallel workers.
- **Independent inspection:** the Lead reads the actual diff and test assertions at integration (and runs targeted probes for named uncovered risks). Passing worker tests alone do not prove the assertions match the contract.
- **Combined checks for parallel changes:** separate passing suites and a clean merge do not prove combined correctness when parallel legs touch the same interface or invariant. Name and run the combined acceptance case at integration.

## Prepare the worktree once

1. **Inspect before branching:** check current branch, HEAD SHA, and dirty state in the lead checkout. Never stash, reset, or discard uncommitted user edits to create a worktree. (Remember `git worktree add` branches from a commit, so uncommitted edits do not appear in a new worktree — handle uncommitted dependencies explicitly.)
2. **Create one linked worktree per write worker:**

```bash
git worktree add ../<repo>-wt-<task> -b <task> <base-sha>
```

   Keep this sandboxed (`BypassSandbox: false`). Record `<base-sha>`, `main` SHA, and integration-branch SHA in `manifest.json` before launch.
3. **Run readiness once per worktree:** execute the repo's existing bootstrap/doctor/setup command (or smallest dependency & test-discovery probe) in the new worktree using the pinned toolchain. Never run the full test suite as a readiness probe. For SwiftPM/Xcode targets, run host `swift test --scratch-path "$TMPDIR/..."` and dispatch Claude write legs with `allow_bash: false`.
4. **Share verified commands & offline protocol fixtures:** put exact verified test/lint/build commands and required environment variables into the worker brief. When dispatching an **offline** build (`allowed_domains: []`) that integrates with an external tool, extension, or wire protocol, fetch and attach the real schema/fixture *before* launch so workers never guess external formats. If you discover an environment fix, propagate it to every affected worker; missing prerequisites are a readiness fix, never a reason to step up model/effort.
5. **Search & process hygiene:** use `rg` (respects `.gitignore`), never `grep -rn` across `.build/` or `node_modules/`. Never call `manage_task(Action="kill")` on an already-finished task — confirm `RUNNING` first.

## Preserve check scope, logs, and process handles

- **Inspect selection first:** before running a slow check, inspect its dry-run/selection output when supported (`fast` aliases sometimes select the full suite). Retain required repo gates; never silently drop failing suites to get a fast green.
- **Save logs and true exit status:** for long local checks run via `run_command`, redirect output to a fresh scratch log and record the real exit code (remember shell pipelines like `cmd | tail` mask failures unless `set -o pipefail` or an explicit exit file is used):

```bash
set -C
log="/abs/scratch/artifacts/TASK-ID.g1.check-name.log"
exitfile="/abs/scratch/artifacts/TASK-ID.g1.check-name.exit"
exec 3>"$exitfile" || exit 2
exec 4>"$log" || exit 2
rc=0
npm test >&4 2>&1 || rc=$?
printf '%s\n' "$rc" >&3
tail -n 40 "$log"
exit "$rc"
```

- **Snapshot provenance:** record the exact `tested_sha` **and** any dirty/untracked files alongside the check result. A later docs-only commit may carry forward a check only after the Lead reads the intervening diff and confirms it cannot affect the checked behavior (record `tested_sha`, `accepted_sha`, and the carry-forward reason separately; never relabel an earlier check onto a later SHA or rerun solely for a fresh label).
- **Never rerun for output:** read the saved `.log` file instead of re-executing a completed check. Never start a duplicate check while an earlier run may still be active.

## Focused evidence and bookkeeping

- Before reading a large log or diff, state the concrete question it must answer. Read `.last.md` summaries and targeted file ranges first; keep raw `.events.jsonl` and full build logs on disk for diagnostics.
- For large structured payloads, inspect keys/types and extract needed values with exact source paths rather than dumping whole payloads into context.
- Never sacrifice necessary diff verification to save tokens: reviewing the actual diff at a named snapshot is mandatory before acceptance.

## Worktree git safety

Any write worker granted `Bash` — and especially one granted `allow_git_commit: true` — can plant a nested `.git` repository inside its worktree or (with `allow_git_commit: true`) write to its worktree `gitdir` (`commondir`, `gitdir`, `config`, `config.worktree`) and shared `refs/heads/*`. A tampered `commondir` or planted nested `.git` can cause a later lead `git` command executed inside that tree to load attacker-controlled hooks or `core.fsmonitor`.

Follow these four rules every time:

1. **Inspect and integrate from the lead checkout by SHA:**
   - First confirm `main` and the integration branch are still at the SHAs recorded before dispatch.
   - For committed work, inspect with `git -C <lead-checkout> diff <base>..<sha>` and integrate by SHA (`cherry-pick` / `merge`).
   - For uncommitted worktree edits (`allow_git_commit: false`, the default), verify the tree with `--check-worktree` first, inspect `git -C <worktree> status` and `git -C <worktree> diff`, and exclude/remove any untracked `.claude/.cc-writes` runtime directory that Claude Code created before staging or committing.
2. **Run `--check-worktree` BEFORE running host builds or ANY `git` command inside a worker's worktree** (`git status`, `git diff`, and `git worktree remove` all count, because `git worktree remove` runs `git status` inside the tree):

```bash
python3 ~/.gemini/config/skills/gravity-orchestrator/scripts/dispatch_claude.py --check-worktree /abs/path/to/worktree-root
```

   - **Exit `0`:** no tampered pointers, gitdir configs, or nested repositories found (note: if untracked `.claude/.cc-writes` exists, `--check-worktree` prints a non-failing note to stderr — exclude or delete `.claude/.cc-writes` before staging).
   - **Exit `1`:** prints `tampered:` (scope breach — layouts git never writes), `inspect (build-checkout):` (nested `.git` inside SwiftPM/Xcode `.build*/checkouts` or `SourcePackages/checkouts`), and/or `inspect:` (nested repo, submodule, active `config.worktree`, unlistable dir). If the *only* findings are `inspect (build-checkout):` directories created by your own verified host SwiftPM/Xcode build, re-run with `--ignore-build-checkouts` (or run host builds with `--scratch-path "$TMPDIR/..."`). For any `tampered:` or non-build `inspect:` finding, **run NO git inside that tree**: copy out only verified source edits you need, then remove the tree from the lead checkout with `git worktree remove --force <path>` (under user authorization).
   - **Exit `2`:** usage error (e.g., passed a subdirectory instead of the worktree root).
3. **Read the diff before running worker-modified code:** `--check-worktree` checks git metadata only — build scripts, tests, package scripts, and git hooks directories inside the repo are worker-written code and must be read before executing.
4. **Serial pool integration & 3-channel PR closeout:** integrate one worker branch/worktree at a time onto an integration branch (not `main` directly unless authorized for a small single task), re-running targeted checks after each step and the combined suite on the final integrated tree. Keep pushes, PR mutations, and branch/worktree removals under user authorization. Before merging any PR and reporting it clean of bot/reviewer comments (e.g. `chatgpt-codex-connector`), inspect **all three GitHub channels** (`pulls/<n>/reviews`, `pulls/<n>/comments` inline comments, AND `issues/<n>/comments` top-level PR comments + GraphQL `reviewThreads`), and delete merged batch/worker branches during authorized cleanup.
