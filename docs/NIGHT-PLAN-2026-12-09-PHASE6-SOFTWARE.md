# Night Execution Plan — Phase 6 Software-Side (2026-12-09)

**Status:** in progress. This document is tonight's execution plan. `ROADMAP.md` remains the sole authority for development sequence, priorities, and phase acceptance; this plan is subordinate to it. Branch/merge/validation practice follows `docs/DEVELOPMENT-WORKFLOW.md`.

**Direction (Vision Officer, 2026-12-09):** advance Phase 6 software-side remaining work overnight under the full delegated loop. Hardware-side steps are prepared as approval-ready plans only, never executed.

**Executor:** Qwen4-35B-A3B (Basalt) via OpenCode, working in the dedicated worktree `/home/deviant/Projects/evo4-night-phase6`. Per batch: branch → focused tests (red first) → `bash scripts/evo-validate.sh` → `scripts/evo-sync-main.sh` merge → build staging via `EVO_DELIVERY_WORKTREE=/home/deviant/Projects/evo4 scripts/evo-update-build.sh` **without `--restart`** (the running instance is never interrupted).

## Baseline facts (verified 2026-12-09, read-only)

- `main` at `95e4e689`, synced with `origin/main`; working tree clean.
- `experiment/qwen-autonomous-ui-recovery` (tip `33aebf8d`) and `feat/chat-coding-tools` (tip `7cd4da54`) are fully contained in `main` (`git merge-base --is-ancestor` verified). The prior "pending merge / being delivered" roadmap notes were stale; corrected in batch B0.
- Retired lineage `fix/model-identity-verification-{closure,v1,v2,v3,final}` exists locally and on `origin`; B1's audit resolves its status (superseded — see below).
- Delivery checkout: the running Evo instance (`evo serve` on :8765, `vite preview` on :4173) launches from `/home/deviant/Projects/evo4`. The `scripts/evo-update-build.sh` default `EVO_DELIVERY_WORKTREE` (`$HOME/Projects/evo4-basalt-qwen4-recovery-integrate`) does not exist on this machine; tonight's staging uses the environment override. The stale default is reported in the morning report, not changed unattended.
- Orphaned inference process identified (read-only, not touched): PID 28603/28636 serves `Qwen4-35B-A3B-NVFP4.basalt` from `/home/deviant/basalt` (custom **v0.7.1** backend, separate from the Evo-managed v0.7.0 install) on `:8000` at 256k context, with no Evo backend supervision. Point-in-time resources tonight: MemAvailable 4.1 GiB of 30.7 GiB; GPU 15,068/16,303 MiB used — the live deployment host gate (≥18,500 MiB free RAM) cannot pass while it runs. Owner decision recorded in the B5 plan.
- Night-worktree validation environment: dedicated `.venv` (Python 3.14.10, `.[desktop]` extras, matching CI's install shape) plus `desktop/node_modules` via `npm ci --ignore-scripts --no-audit --no-fund`. Tests run with `PYTHONPATH=src`; no editable-install path leakage.

## Hard boundaries (tonight, no exceptions)

- No model-weight or large-artifact downloads; no GPU workloads or inference runs.
- No attaching to, signalling, stopping, or restarting the `:8000` basalt process or any inference server; no `--restart` of the running Evo instance.
- No destructive Git operations (`reset --hard`, `clean -fd`, force-push, shared-history rewrite); no touching user data, local configuration, or other worktrees.
- No system-level software, driver, or package-manager changes outside the night worktree.
- Hardware-side Phase 6 steps (Qwen4 deployment benchmark, second-model execution) are prepared as exact plans for morning approval.

## Batch queue

Each batch records its merge SHA and validation result here as it completes. Author validation is **not** independent review; the independent-review gate (GPT-6/Kilo) remains open for every revision landed tonight.

### B0 — Night plan + roadmap reconciliation — MERGED
- Branch: `docs/night-plan-2026-12-09` (`da9e85d7`)
- Scope: this plan document; correct the stale merge-status notes in `ROADMAP.md`.
- Result: full `evo-validate.sh` green (unittest suite, compileall, architecture guard, 6 shell scripts, desktop production build, whitespace) — establishes the night-worktree pipeline baseline. Merged at `cfbeb42c`; CI run `48435227292` Python-tests success (2m24s). Build staged into `/home/deviant/Projects/evo4` (build-info `cfbeb42c`); running instance untouched, restart pending at the predictable point.

### B1 — Deployment identity-line audit + Basalt launch-chain tests (re-scoped from evidence)
- Branch: `test/basalt-launch-verification`
- Scope change: reconnaissance found the retired `fix/model-identity-verification-*` lineage is **superseded** — the live `basalt_deployment_api.py` launch flow already implements (and exceeds) its identity design — and the GGUF launch router (`model_deployment_api.py`) is **orphaned** (not mounted in `api.py`, no importers, no tests). B1 therefore delivers: (1) `docs/PHASE6-IDENTITY-AUDIT-2026-12-09.md` recording supersession evidence, the orphaned-router finding (owner decision pending: retire / rewire to the live identity standard / keep dormant with marker), the console-line conformance note, and the no-allowlist-expansion path (public `verify_runtime_process_identity` / `verify_guardian_identity` wrappers exist); (2) `tests/test_basalt_deployment_launch.py` — behavioral coverage of the launch gates that previously had only a route-registration assertion.
- Test design: the happy path exercises the real OS boundary (real workload process verified through real `/proc`; real provider SSE streaming against a loopback fixture). Failure paths cover identity drift at the gate, live-cmdline model-path mismatch, process death during startup, pre-final-activation re-check, smoke failure, tail-integrity failure, GPU-attribution gate, post-preview hash change, host-gate regression, and approval/expiry/fingerprint/claim guards.
- Note: the first full-file run showed one flake (transient spawn/cmdline anomaly surfacing as a misleading model-path mismatch). The fake runtime service now enforces a deterministic-spawn contract (bounded `/proc` cmdline readback with `poll()` diagnostics). Evidence: 20/20 consecutive full-file runs green after hardening (runs pre-hardening: 1 fail, 1 pass).
- Merge: `a7f7f5be` (full `evo-validate.sh` green in-sync; CI run `48438289627` Python-tests success 2m48s). Build staged into `/home/deviant/Projects/evo4` at `a7f7f5be`; running instance untouched.

### B2 — Deployment-snapshot integrity + comparison (re-scoped from mapping)
- Branch: `feat/deployment-snapshot-integrity`
- Scope change: surface mapping found the candidate→draft→save-as→expiring-proposal→launch→benchmark→stop chain is **already live** (candidates: `GET /api/v1/hardware/profiles/{id}/experiment-candidates` at `api.py:1355-1391` via `deployment_experiments.py`; proposals/confirm/benchmark/stop: `managed_runtime_api.py`; client-side candidate load: `Workspaces.tsx:1188-1202`). The real gaps are: (1) `deployment_profile_snapshots` immutability is convention-only — no DB triggers, unlike `runtime_invocation_snapshots.py` which has no-update/no-delete triggers; (2) no snapshot comparison surface exists (roadmap: "compare immutable deployment snapshots"); the desktop shows only recent snapshots and raw JSON.
- Acceptance: snapshot immutability enforced (triggers) with tests proving update/delete are refused; a read-only comparison endpoint over two snapshots with a deterministic diff of config + measurements; tests green; no unattended launch introduced; `evo-validate.sh` green.
- Progress: tests-first confirmed red (`ImportError: _compare_snapshot_rows`), then green after implementation — 13/13 focused tests; adjacent managed-runtime set (sweep API, benchmark guard) 18/18. Route surface: `/api/v1/hardware/deployment-profiles/compare` registered before `{profile_id}` (shadowing guard asserted); comparison is top-level config diff + completed-run aggregate stats (min/max/avg of tok/s, TTFT, elapsed) — nested evidence blobs intentionally not diffed. Desktop UI exposure of the compare surface is NOT in tonight's scope (frontend change needs browser verification); recorded for the morning.
- Merge: `a0eb1041` (full `evo-validate.sh` green in-sync; CI run `48440420911` was in-progress at merge time — confirm in morning report). Build staged into `/home/deviant/Projects/evo4` at `a0eb1041`; running instance untouched.

### B3 — Backend-installer interruption test gaps (re-scoped from mapping)
- Branch: `test/installer-crash-reconciliation`
- Scope change: mapping confirmed the curated llama.cpp installer (`backend_install_api.py`, mounted) already has real-subprocess crash tests (download, post-promotion) and corrupted/unexpected-file fail-closed coverage. Missing scenarios to add: forced real-process interruption **during extraction**; crash in the **marker-write → `os.replace`** window; **cancellation during extraction** (implemented, untested); **cancellation before promotion** (implemented, untested). The Basalt installer's weaker recovery (staging path not persisted, no post-promotion verification) is recorded for the audit trail, not changed tonight without an owner decision.
- Acceptance: new tests exercise real failure modes (real subprocess `os._exit` where the roadmap mandates forced interruption); existing tests unweakened; `evo-validate.sh` green.
- Progress: 4 tests added to `tests/test_backend_install_api.py` — (1) cancellation observed during extraction (real per-member cancel path in `_extract_archive`); (2) cancellation at the pre-promotion gate (destination never appears); (3) real-subprocess `os._exit(75)` mid-extraction → startup reconciliation marks interrupted + cleans recorded stage; (4) real-subprocess `os._exit(76)` between marker write and `os.replace` → fail-closed: the un-promoted marker/result pair is never adopted, stage cleaned, job stays recoverable as interrupted. Behavior already implemented — tests validate + regression-lock it (green by design; red would mean a defect). Full file 25/25 (21 pre-existing untouched + 4 new). Reconciliation expectations for scenario 4 verified against `initialize_backend_install_store` source before writing (`_verify_promoted_installation` returns None on absent marker → no adoption path).
- Merge: `e70eaffd` (full `evo-validate.sh` green in-sync; CI run `48441955159` in-progress at merge time). Build staged at `e70eaffd`; running instance untouched.

### B4 — Stability-validation harness (software contract) — SKIPPED (ruling recorded)
- Decision: not built tonight. ROADMAP line 227 lists longer-duration stability validation as outstanding, but it is exercised through the hardware benchmark path, which is gated on the owner decision about the orphaned `:8000` server (host gate cannot pass while it holds ~26 GiB RAM / ~15 GiB VRAM). The software surface (benchmark, context sweep, immutable snapshots, B2 comparison endpoint) is complete; a harness that cannot be exercised against a real runtime tonight would be unverifiable (repo DoD). Revisit after the morning deployment decision.

### B5 — Qwen4-35B-A3B managed-deployment approval plan (documentation)
- Branch: `docs/qwen4-deploy-plan`
- Status: facts pre-collected read-only tonight — pinned pack already on disk (exact size match, revision-pinned, Apache-2.0 provenance via HF API), Evo-managed v0.7.0 backend installed and never executed, 597 G free, orphaned `:8000` server blocks the RAM host gate (owner decision: stop it yourself / D-036 exact-PID console path / defer). Document: `docs/QWEN4-MANAGED-DEPLOY-PLAN-2026-12-09.md`.
- Acceptance: every fact sourced (URL or command output); no download executed; documentation-only merge.
- Merge: `18abeef` (documentation-only; full validation green in-sync; CI run `48443454404` in-progress at merge time). Build staged at `18abeef`.

### B6 — Second-model/backend software preparation — SKIPPED (ruling recorded)
- Decision: no speculative code tonight. The generalization check (ROADMAP: a second supported model/backend combination after the first target passes) is hardware-gated and needs a model decision; the GGUF line is additionally blocked on the audit Finding-2 decision (orphaned router: retire / rewire / keep dormant). The decision gates are mapped in `docs/PHASE6-IDENTITY-AUDIT-2026-12-09.md` and the deployment plan's scope exclusions.
- Merge: n/a (skipped)

### B7 — Evidence reconciliation + morning report
- Branch: `docs/night-report-2026-12-09`
- Scope: reconcile `ROADMAP.md` (dated night-pass update note; acceptance-gate language untouched) and `docs/DEVELOPMENT-CONTINUITY.md` (session record) with observed outcomes; `docs/NIGHT-REPORT-2026-12-09.md` carries the full ledger: per-batch SHAs, CI runs, test counts, staging status, B4/B6 rulings, pending decisions, limitations. Architecture counts measured at `18abeef`: 79 modules, 150 eager / 200 total edges, zero cycles/violations — recorded as a third observation; the 123/164 vs 134/178 discrepancy stays open per the roadmap's own instruction.
- Merge: pending (final batch)

## Blocker protocol

If a batch hits a genuine decision or design blocker: record it here and in `docs/DEVELOPMENT-CONTINUITY.md`, proceed to the next batch, and list it under "Pending decisions" in the morning report. A failing check is never silently skipped or weakened.

## Morning report

Completed at B7: `docs/NIGHT-REPORT-2026-12-09.md` (batch ledger, evidence,
B4/B6 rulings, pending decisions, limitations, next deliverables).
