# Night Report — Phase 6 Software-Side Pass (2026-12-09 → 2026-12-10)

**Authorization:** Vision Officer directive in the 2026-12-09 session — overnight
(~12 h) autonomous batch work on Phase 6 software-side, full delegated loop
(branch → tests → validate → merge to main → build staging without
`--restart`), software-only (no hardware execution; approval-ready plans only).
**Executor:** Qwen4-35B-A3B (Basalt) via OpenCode in the dedicated worktree
`/home/deviant/Projects/evo4-night-phase6`.

Every merge below passed the canonical `scripts/evo-validate.sh` (full
unittest suite, compileall, shell syntax, desktop production build, git
whitespace) as the `scripts/evo-sync-main.sh` gate. Author validation is
**not** independent review; the GPT-6/Kilo review gate remains open for
every revision landed tonight.

## Batch ledger

| Batch | Branch | Commit(s) | Merge | CI run | Outcome |
|---|---|---|---|---|---|
| B0 plan+reconciliation | `docs/night-plan-2026-12-09` | `da9e85d7` | `cfbeb42c` | 48435227292 ✅ success (2m24s) | Night plan; ROADMAP stale merge-status notes corrected (ui-recovery tip `33aebf8d`, chat-coding-tools tip `7cd4da54` verified contained in main) |
| B1 launch-chain tests + identity audit | `test/basalt-launch-verification` | `942f4d86` | `a7f7f5be` | 48438289627 ✅ success (2m48s) | 14 behavioral tests for the live Basalt launch verification chain (happy path through real OS boundary: real workload process via real `/proc`, real provider SSE vs loopback fixture); `docs/PHASE6-IDENTITY-AUDIT-2026-12-09.md` |
| B2 snapshot integrity + comparison | `feat/deployment-snapshot-integrity` | `fd30adb5`, `0db101b1` | `a0eb1041` | 48440420911 ✅ success (2m9s) | DB-level immutability triggers on `deployment_profile_snapshots` (incl. legacy-DB upgrade); `GET /deployment-profiles/compare` deterministic diff; 13 tests |
| B3 installer interruption tests | `test/installer-crash-reconciliation` | `fba1b533` | `e70eaffd` | 48441955159 ✅ success (2m27s) | 4 previously uncovered interruption scenarios (2 real-subprocess `os._exit` crash tests); full installer test file 25/25 |
| B5 Qwen4 deployment approval plan | `docs/qwen4-deploy-plan` | `6cc20747` | `18abeef` | 48443454404 ❌ failure — blank line at EOF (fixed below) | `docs/QWEN4-MANAGED-DEPLOY-PLAN-2026-12-09.md` — one-decision morning plan |
| B7 report + reconciliation | `docs/night-report-2026-12-09` | `e74653df` | `79e4cd50` | 48444967608 ✅ success (2m27s) | This report; ROADMAP night-pass note; continuity session record |
| B5 CI fix | `fix/deploy-plan-eof-blank-line` | `3a527f7e` | `68cffe71` | 48447022226 (in-progress at addendum) | Remove the EOF blank line the base-anchored whitespace gate flagged; base-anchored validation reproduced locally before merge |

Build staging after each merge: `EVO_DELIVERY_WORKTREE=/home/deviant/Projects/evo4
scripts/evo-update-build.sh` (no `--restart`); the running instance
(`evo serve` :8765, `vite preview` :4173) was never touched. Staged through
the B7 merge at `79e4cd50`; the EOF-fix merge `68cffe71` and this addendum
are documentation-only (a trailing newline and this file), and their staging
outcome is recorded in the final session report rather than here.

## Evidence highlights

- **B1 red/green:** first full-file run exposed one transient flake
  (spawn/cmdline race surfacing as a misleading model-path mismatch); the
  fake runtime service gained a deterministic-spawn contract
  (bounded `/proc` cmdline readback + `poll()` diagnostics). Production
  code untouched. 20/20 consecutive full-file runs green after hardening.
- **B2 red/green:** tests-first red confirmed (`ImportError:
  _compare_snapshot_rows`), then 13/13 green; adjacent managed-runtime
  set (sweep API, benchmark guard) 18/18. No code path updates or deletes
  snapshot rows (repo-wide grep verified), so triggers cannot break writers.
- **B3:** the marker→`os.replace` crash-window expectation was verified
  against `initialize_backend_install_store` / `_verify_promoted_installation`
  source before writing the test (absent marker → `None` → no adoption
  path); all 4 new tests green on first run against the live implementation
  (coverage addition, not behavior change).
- **Architecture contract** (measured at tonight's revision): 79 modules,
  150 eager / 200 total module edges, 147 eager import statements, 0 import
  cycles, 0 reverse package dependencies, 0 unapproved private
  cross-package imports, 0 dynamic local imports. Counts are
  revision/method-dependent (see the 2026-12-04 reconciliation in
  `docs/DEVELOPMENT-CONTINUITY.md`); the invariant (zero cycles/violations)
  holds.

## Decisions taken tonight (with evidence, recorded in the night plan)

- **B1 rescoped:** the retired `fix/model-identity-verification-*` lineage
  is superseded by the live `basalt_deployment_api.py` launch chain
  (audit doc); the orphaned GGUF launch router is flagged, not deleted —
  owner decision gates any change.
- **B2/B3 rescoped:** surface mapping found the candidate→draft→save-as →
  expiring-proposal → launch → benchmark → stop chain already live; the
  real gaps were snapshot immutability enforcement, the missing comparison
  surface, and four installer interruption scenarios.
- **B4 skipped (YAGNI + gating):** longer-duration stability validation is
  roadmap-outstanding (ROADMAP line 227) but is exercised through the
  hardware benchmark path, which is gated on the morning decision below.
  The software surface (benchmark, context sweep, immutable snapshots,
  comparison) is complete; building an unverifiable harness tonight would
  violate the repo's evidence standards. Revisit after the deployment
  decision.
- **B6 skipped (gating):** the generalization check (ROADMAP: another
  supported model/backend after the first target passes) is hardware-gated
  and needs a model decision; the GGUF line is additionally blocked on the
  Finding-2 decision. No speculative second-pipeline code tonight.

## Pending decisions for the Vision Officer

1. **Orphaned `:8000` basalt server (gates the Qwen4 benchmark).** PID
   28603/28636, v0.7.1 from `/home/deviant/basalt`, ~26 GiB RAM / ~15 GiB
   VRAM held; the managed launch host gate needs ≥18,500 MiB free RAM
   (measured tonight: MemAvailable 4.1 GiB of 30.7 GiB). Options: stop it
   yourself (recommended) / D-036 exact-PID console path / defer. Details
   and the full runbook: `docs/QWEN4-MANAGED-DEPLOY-PLAN-2026-12-09.md`.
2. **Orphaned GGUF launch router** (`src/evo_core/model_deployment_api.py`:
   not mounted, no importers, no tests). Retire / rewire to the live
   identity standard (public `verify_runtime_process_identity` /
   `verify_guardian_identity` wrappers exist; no allowlist expansion
   needed) / keep dormant with marker. Audit:
   `docs/PHASE6-IDENTITY-AUDIT-2026-12-09.md` Finding 2.
3. **Basalt installer recovery weaknesses** (recorded, not changed without
   your decision): staging path not persisted in DB, no post-promotion
   verification reconciliation, no cancel check during extraction —
   weaker than the curated llama.cpp installer's stack.
4. **Desktop UI for snapshot comparison:** API live since B2; the Models
   browser / Workspaces UI has no compare surface yet (frontend slice with
   browser verification — not attempted unattended tonight).
5. **Stale build-staging default:** `scripts/evo-update-build.sh` defaults
   `EVO_DELIVERY_WORKTREE` to `$HOME/Projects/evo4-basalt-qwen4-recovery-integrate`,
   which does not exist on this machine; tonight used the env override to
   the everyday checkout. Change the default or keep the override.
6. ~~**CI confirmation**~~ — resolved in the addendum below: B2/B3/B7 green;
   B5 failed on an EOF blank line and was fixed at `68cffe71`; confirm the
   fix-merge run `48447022226` finished green.

## Limitations

- No hardware execution, no browser checks, no frontend changes tonight.
- The 34 GB model SHA-256 was not re-verified (size + pinned revision +
  code pins verified; the launch flow re-hashes before execution).
- CI outcomes for the B2/B3/B5 merges were in-progress when the merge outputs
  were captured; see the addendum for the confirmed results.
- GitHub connectivity was intermittently unstable tonight: three `git
  fetch`/`pull` HTTPS stalls occurred (two killed and retried; one after a
  successful merge push, where ancestry was verified from the local
  tracking ref). No push or merge was lost; the instability is an observed
  environment condition, not a repository defect.
- B1's flake hardening lives in the test fake, not production code.
- Independent review (GPT-6/Kilo) of tonight's revisions has not occurred.

## Addendum — CI reconciliation (2026-12-10, post-report)

The three in-progress CI runs were confirmed after the report merged:
B2 `48440420911` ✅, B3 `48441955159` ✅, B5 `48443454404` ❌. The B5
failure was the base-anchored whitespace gate (`EVO_DIFF_BASE` push-diff
check): `docs/QWEN4-MANAGED-DEPLOY-PLAN-2026-12-09.md:131: new blank line
at EOF`. This is the exact trap recorded in `docs/DEVELOPMENT-CONTINUITY.md`
(2026-12-08): a local clean-tree `git diff --check` checks nothing, so
doc-heavy branches must reproduce the gate with
`EVO_DIFF_BASE=<target> bash scripts/evo-validate.sh` before merging. The
B5 branch had been merged before the confirmation was checked, so the fix
landed forward (never amended): `fix/deploy-plan-eof-blank-line`
(`3a527f7e`, merged `68cffe71`) removes the EOF blank line, content
unchanged, and was validated with the base-anchored gate reproduced locally
before its merge. Fix-merge run `48447022226` was in-progress when this
addendum was written — confirm it green in the morning. Process lesson
already encoded in the continuity doc; tonight it recurred once more on a
branch whose author checked trailing whitespace but not the EOF-blank-line
rule.

## Next coherent deliverables (morning onward)

1. Your decision on the orphaned `:8000` server → run the approved Qwen4
   managed deployment per the plan doc (single fingerprint approval).
2. Confirm the three in-progress CI runs; independent review of
   `cfbeb42c`..`18abeef` (Kilo/GPT-6).
3. Frontend slice: snapshot comparison surface (consumes B2's endpoint).
4. Your decisions on the GGUF router and Basalt installer recovery.