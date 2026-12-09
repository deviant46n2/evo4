# Night Execution Plan — Phase 6 Software-Side (2026-12-09)

**Status:** in progress. This document is tonight's execution plan. `ROADMAP.md` remains the sole authority for development sequence, priorities, and phase acceptance; this plan is subordinate to it. Branch/merge/validation practice follows `docs/DEVELOPMENT-WORKFLOW.md`.

**Direction (Vision Officer, 2026-12-09):** advance Phase 6 software-side remaining work overnight under the full delegated loop. Hardware-side steps are prepared as approval-ready plans only, never executed.

**Executor:** Qwen4-35B-A3B (Basalt) via OpenCode, working in the dedicated worktree `/home/deviant/Projects/evo4-night-phase6`. Per batch: branch → focused tests (red first) → `bash scripts/evo-validate.sh` → `scripts/evo-sync-main.sh` merge → build staging via `EVO_DELIVERY_WORKTREE=/home/deviant/Projects/evo4 scripts/evo-update-build.sh` **without `--restart`** (the running instance is never interrupted).

## Baseline facts (verified 2026-12-09, read-only)

- `main` at `95e4e689`, synced with `origin/main`; working tree clean.
- `experiment/qwen-autonomous-ui-recovery` (tip `33aebf8d`) and `feat/chat-coding-tools` (tip `7cd4da54`) are fully contained in `main` (`git merge-base --is-ancestor` verified). The prior "pending merge / being delivered" roadmap notes were stale; corrected in batch B0.
- Retired lineage `fix/model-identity-verification-{closure,v1,v2,v3,final}` exists locally and on `origin`; the roadmap names its model-identity-verification work a cherry-pick/review candidate.
- Delivery checkout: the running Evo instance (`evo serve` on :8765, `vite preview` on :4173) launches from `/home/deviant/Projects/evo4`. The `scripts/evo-update-build.sh` default `EVO_DELIVERY_WORKTREE` (`$HOME/Projects/evo4-basalt-qwen4-recovery-integrate`) does not exist on this machine; tonight's staging uses the environment override. The stale default is reported in the morning report, not changed unattended.
- Orphaned inference process identified (read-only, not touched): PID 28603/28636 serves `Qwen4-35B-A3B-NVFP4.basalt` from `/mnt/evo-ssd/evo/models/jesdga--Qwen4-35B-A3B-Basalt/...` via basalt-v0.7.1 on `:8000` at 256k context, with no Evo backend supervision. The pre-existing local artifact is recorded for the B5 acquisition plan.
- Night-worktree validation environment: dedicated `.venv` (Python 3.14.10, `.[desktop]` extras) plus `desktop/node_modules` via `npm ci --ignore-scripts --no-audit --no-fund`. Tests run with `PYTHONPATH=src`; no editable-install path leakage.

## Hard boundaries (tonight, no exceptions)

- No model-weight or large-artifact downloads; no GPU workloads or inference runs.
- No attaching to, signalling, stopping, or restarting the `:8000` basalt process or any inference server; no `--restart` of the running Evo instance.
- No destructive Git operations (`reset --hard`, `clean -fd`, force-push, shared-history rewrite); no touching user data, local configuration, or other worktrees.
- No system-level software, driver, or package-manager changes outside the night worktree.
- Hardware-side Phase 6 steps (Qwen4 acquisition/deployment, second-model execution) are prepared as exact plans for morning approval.

## Batch queue

Each batch records its merge SHA and validation result here as it completes. Author validation is **not** independent review; the independent-review gate (GPT-6/Kilo) remains open for every revision landed tonight.

### B0 — Night plan + roadmap reconciliation
- Branch: `docs/night-plan-2026-12-09`
- Scope: this plan document; correct the stale merge-status notes in `ROADMAP.md`.
- Acceptance: documentation-only diff; full `evo-validate.sh` green — establishes the night-worktree validation pipeline baseline including the desktop build.
- Merge: pending

### B1 — Model/API identity verification closure
- Branch: `fix/model-identity-verification-night` (name finalized after review)
- Scope: review the retired `fix/model-identity-verification-closure` lineage against current `main`; land whatever is missing so model/API identity is read from `/v1/models` only from a verified ready Evo-owned loopback runtime, and identifiers are never guessed or written into profiles (ROADMAP Phase 6 remaining work).
- Acceptance: focused regression tests red-first; no identity write without verified ready-runtime evidence; `evo-validate.sh` green; flagged for GPT-6 adversarial review (security/persistence-adjacent).
- Merge: pending

### B2 — Candidate-execution workflow (software side)
- Branch: `feat/candidate-execution-workflow`
- Scope: complete the documented user-mediated chain up to the approval boundary: reviewed candidate → separate profile draft → save without overwriting the baseline → launch through the expiring exact-profile managed-runtime proposal → bounded benchmark → stop → immutable deployment-snapshot comparison. The implementation snapshot records "configuration-candidate execution and longer-duration stability validation remain outstanding".
- Acceptance: chain implemented with tests for baseline non-overwrite, proposal expiry, and snapshot immutability; no unattended launch; desktop exposure only where existing patterns allow; `evo-validate.sh` green.
- Merge: pending

### B3 — Installer crash-reconciliation test gaps
- Branch: `test/installer-crash-reconciliation`
- Scope: forced-interruption coverage per the roadmap, including corrupted and unexpected files and cancellation at safe boundaries; recovery must remain fail-closed. Post-promotion interruption plus staging cleanup already has a Linux subprocess test; extend, do not weaken it.
- Acceptance: new tests red-first against real failure modes; existing tests unweakened; `evo-validate.sh` green.
- Merge: pending

### B4 — Stability-validation harness (software contract)
- Branch: `feat/stability-validation-harness`
- Scope: bounded longer-duration stability-validation contract (budgets, terminal states, evidence records) complementing the context-pressure sweep; hardware execution deferred. Fold into B2 if the designs substantially overlap.
- Merge: pending

### B5 — Qwen4-35B-A3B acquisition plan (documentation, read-only research)
- Branch: `docs/qwen4-acquisition-plan`
- Scope: exact approval-ready plan — official release and community GGUF quantizations (provenance, sizes, checksums, licenses), comparison against the machine budget (RTX 5070 Ti 16 GB VRAM, 30 GiB system RAM, protected desktop headroom), read-only local disk/artifact state including the pre-existing `.basalt` NVFP4 artifact, exact destination and disk margin, MoE expert-placement notes. Morning approval should be one decision.
- Acceptance: every fact sourced (URL or command output); no download executed; documentation-only merge.
- Merge: pending

### B6 — Second-model/backend software preparation
- Branch: TBD after B1–B5 findings (candidates: catalog generality, repo-scoped acquisition-card validation for a non-Qwen4 repository, compatibility-assessment plumbing).
- Merge: pending

### B7 — Evidence reconciliation + morning report
- Branch: `docs/night-report-2026-12-09`
- Scope: reconcile `ROADMAP.md` and `docs/DEVELOPMENT-CONTINUITY.md` with observed outcomes; record architecture-guard counts if cheap (open note: Kilo's 123 eager/164 total vs the PR's 134/178 — retain both until reproducible reconciliation); morning report with per-batch SHAs, merge commits, test counts, staging status, limitations, and pending decisions.
- Merge: pending

## Blocker protocol

If a batch hits a genuine decision or design blocker: record it here and in `docs/DEVELOPMENT-CONTINUITY.md`, proceed to the next batch, and list it under "Pending decisions" in the morning report. A failing check is never silently skipped or weakened.

## Morning report

(to be completed at B7)