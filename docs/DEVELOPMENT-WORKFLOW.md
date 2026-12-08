# Development Workflow — Continuous Main, Validated Batches, Recoverable Delivery

**Adopted:** 2026-12-08, by direction of the CEO (product owner). This document is the
authority for branch, merge, validation, and build-delivery practice. Where an older
document or agent instruction conflicts with it on merge authority or build delivery,
this document wins; safety boundaries in the repository `AGENTS.md` remain binding.

## 1. `main` is the continuously updated development baseline

The objective: the CEO always has access to the newest *working* version of Evo.

- Completed work does not accumulate on long-lived feature branches.
- After each logical implementation batch: commit, push, and merge into `main` as soon
  as its required validation passes.
- Routine push/merge/main-update needs no per-change permission ask.
- Batches stay small enough that a regression can be traced and reverted quickly.
- A merge is reversible. `main` is not an untouchable production release.

## 2. Required workflow for every implementation batch

1. Inspect repository state; synchronize with `origin/main`.
2. Implement the change on a dedicated branch (isolated worktree when convenient).
3. Run focused tests for the changed behavior.
4. Run the canonical validation: `bash scripts/evo-validate.sh`.
5. Fix failures caused by the change.
6. Commit and push the completed work.
7. Merge into `main` once validation passes — `scripts/evo-sync-main.sh [branch]`.
8. Verify `main` contains the intended commit (the script does and prints this).
9. Make the newest build available — `scripts/evo-update-build.sh` (see §5).
10. Report commit, merge SHA, validation results, and how to reach the build.

`scripts/evo-sync-main.sh` implements steps 1, 4, 6–8 mechanically: clean-tree and
synchronization guards, canonical validation, branch push, `--no-ff` merge into
`origin/main` through a temporary worktree (the caller's worktree is never switched),
push, and ancestry verification. `--dry-run` runs every guard and the validation
without pushing or merging.

## 3. Independent review (GPT-6)

- GPT-6 is Head of Development and the independent reviewer; the CEO retains product
  direction and escalation authority.
- Commits and diffs are pushed for GPT-6 to review; the author's own review is never
  presented as independent approval.
- Review is not a promotion bottleneck for routine, low-risk changes: merge after
  validation and let review proceed in parallel on the pushed branch.
- **Pause rule:** if GPT-6 identifies a serious safety, security, data-integrity, or
  architectural problem, promotion of the affected change is paused until resolved
  (fix forward or revert via §4). Substantive findings are incorporated; genuine
  defects are fixed before the next batch builds on them.
- Changes to authorization, security boundaries, persistence, or process lifecycle
  warrant review before or immediately after merge — the pause rule protects the
  baseline, not the merge speed.

## 4. Recovery instead of merge avoidance

- Never rewrite shared `main` history; never force-push `main`.
- If a regression reaches `main`: identify the offending commit; fix forward, or
  revert with `scripts/evo-rollback-main.sh <merge-sha>` (revert `-m 1` of the merge
  commit, validated, pushed; conflicts abort and the script advises fix-forward).
- The ability to return to the last known-good build is preserved:
  - `git -C <delivery-worktree> log` records every merged state;
  - `scripts/evo-update-build.sh` keeps one previous frontend generation
    (`~/.local/share/evo/dist.prev`) for a quick frontend rollback;
  - significant regressions and their resolutions are recorded in
    `docs/DEVELOPMENT-CONTINUITY.md` (or a dedicated incident note).
- A failed change is never concealed or silently discarded.

## 5. Build availability

The user tests the newest merged build without manual Git or build steps.

- **Delivery worktree:** a dedicated checkout tracks `origin/main` and serves the
  desktop build (backend + production frontend via `scripts/evo-launch.sh`). Override
  with `EVO_DELIVERY_WORKTREE`; the established default is the checkout the desktop
  entry launches.
- `scripts/evo-update-build.sh`:
  - checks out `origin/main` in the delivery worktree (refuses a dirty worktree),
  - refreshes the Python environment when `pyproject.toml` changed and npm deps when
    `package-lock.json` changed,
  - builds the frontend into a staged directory and swaps it in without a 404 window,
  - records the served/staged commit in `~/.local/share/evo/build-info`
    (instance state lives outside the worktree, keeping the checkout clean),
  - `--restart` stops the delivery instance's own processes with identity
    verification (port discovery + cwd/command checks), then relaunches
    through the launcher; without it, a running instance is
    never interrupted — the script reports that a restart is pending,
  - `--status` reports running vs staged commits and whether the running build
    predates the latest staged update.
- The launcher itself is unchanged: it still builds only when `dist` is missing,
  still refuses to signal unverified processes, and still leaves a running instance
  untouched on a plain launch.
- **Predictable update point:** run `evo-update-build.sh` (with or without
  `--restart`) after merges; the desktop icon then serves the merged `main`.
- The commit corresponding to the running build is answerable via
  `evo-update-build.sh --status` (process start time vs staged update time) and
  the build-info record.

## 6. Safety boundaries (never automatic)

Automatic merging does not authorize destructive operations. Never automatically:

- delete or overwrite user data;
- migrate or reset the everyday database without a safe migration and recovery plan;
- modify the everyday checkout unexpectedly (the workflow runs in isolated worktrees;
  the delivery worktree is updated only by `evo-update-build.sh`, never as a side
  effect of a merge);
- restart, reconfigure, or replace the user's inference servers;
- perform irreversible system-level changes;
- bypass repository security protections or required CI checks.

CI (`.github/workflows/tests.yml`) validates every push to `main` and every pull
request with the canonical script on the Python matrix plus the desktop build job.
A red CI run on `main` triggers §4 (fix forward or revert), not silence.

## 7. Escalation

Stop and ask the CEO or GPT-6 when:

- a product-direction decision is necessary;
- a significant architectural tradeoff has no established answer;
- a change could destroy or corrupt user data;
- required validation cannot be completed;
- a serious security or safety concern is discovered;
- GitHub permissions or branch protections block the intended workflow.

Routine implementation decisions already covered by this document are not asked about.
