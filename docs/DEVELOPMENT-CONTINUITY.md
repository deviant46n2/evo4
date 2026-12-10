# Evo4 Development Continuity

This is the concise handoff record for future development conversations. The authoritative roadmap and subsystem specifications contain the durable detail.

## Vision and operating priority

Evo4's immediate purpose is to become a dependable local-first AI workbench and development system that makes the user's existing hardware more useful. The near-term sequence is safe local execution, operationally accepted hardware/model-runtime management using known validated profiles, and then model deployment discovery: inspecting unfamiliar model artifacts and backend builds, deriving candidate KV/context/offload settings, and validating them through controlled experiments. Evo should progressively take over the local repository work currently performed by Kilo.

The long-term ambition is a user-controlled substrate for increasingly capable AI systems, potentially including superintelligence, through software engineering, memory, context, tools, orchestration, evaluation, and controlled research. This is a distant ambition, not a current capability claim.

Current collaboration:
- The user is the Vision Officer and retains authority over goals, priorities, consequential risk, permissions, and acceptance.
- GPT-6 is the technical lead and primary production-code author: it owns architecture, sequencing, implementation, source review, and engineering decisions.
- Kilo provides local repository/environment access, test/build/runtime execution, and independent adversarial review. It is not the default production-code implementer; GPT-6 integrates accepted corrections.
- Evo's goal is to progressively take over the local-hands work currently supplied by Kilo. Kilo remains a valuable fallback and independent reviewer even after Evo can perform that work.
- GitHub is the current shared engineering source of truth and handoff mechanism. Evo does not currently directly control external GPT-6 or Kilo sessions.

## Approved product direction

The chat-first UI/UX vision has been reviewed and approved, and the initial working baseline is accepted by the user. `docs/PRODUCT-REDESIGN-PLAN.md` remains the product design brief: one continuous assistant identity, chat as the primary interaction surface, project-centered conversations and knowledge, unobtrusive activity, automatic memory synthesis, replaceable models/workflows, and local execution under user control. Broad redesign is frozen; make targeted UX changes only when real workflows expose a problem. Future capabilities such as voice, mobile control, extensive background autonomy, multi-user collaboration, and self-development must not be pulled into the initial redesign scope.

## Document authority

- `ROADMAP.md`: sole authority for priorities, sequence, phase status, dependencies, and acceptance gates.
- `docs/ARCHITECTURE.md`: durable system architecture, entities, and boundaries.
- `docs/OPEN-SOURCE-ADOPTION-REGISTER.md`: external software candidates, evidence, adoption decisions, and reasons for deferral/rejection; it does not supersede the roadmap.
- `docs/PRODUCT-REDESIGN-PLAN.md`: UX requirements only; no competing phase sequence.
- `docs/DEVELOPMENT-CONTROL-PLANE.md`: proposed cooperative development-control semantics, not an implementation schedule.
- `README.md`: user-facing implemented capabilities and limitations.
- `AGENTS.md`: engineering, safety, and collaboration rules.

If documents conflict, follow this hierarchy and reconcile dependent documents in the same documentation pass.

## Current repository state

- Repository: `deviant46n2/evo4`.
- Phase 5 was integrated into `main` through PR #25; the merge commit is `01d7350a2cdef69dfb27c5055e6ca7f0d8920729`. The accepted Phase 5 baseline and integration PR are historical context, not pending integration work. PR #29's accountability and CI-gate changes were subsequently integrated at merge commit `af793bc18d7f67c20a700e0f5559bbcfce6e0e46`.
- Original local checkout preservation invariant: branch `local-demo-ready-v1`, HEAD `a8ab59324caceab5b6fb2e5c674276c5ba96d072`; do not modify or clean it unless explicitly authorized.
- Preserve all existing worktrees and uncommitted changes. Never use destructive Git cleanup/reset operations.
- Phase 2 isolation was accepted 2026-11-24.
- Phase 3 participant contracts/runtime integration was accepted 2026-11-25.
- The Phase 4 experiment-accounting correction at `591126548d08b40e1112690443a9b2688158eb05` passed Kilo validation: 58/58 focused tests, 978/978 full tests, compileall, desktop production build, and diff-check. This does not accept the entire former cooperative-experiment phase or demonstrate live multi-participant execution.
- Project Provisioning v1 was accepted and closed at `d0b56afee86b208aab738994cee8a13c63bff107`.
- Existing hardware telemetry, advisory resource admission/scheduling, managed workload execution, background agent tasks, memory, experiments, and runtime integration are foundations with documented limits, not a complete local execution or hardware-management system.

## Current priority

`ROADMAP.md` remains the sole authority for product phase order and acceptance. The active capability priority is Phase 6, using Qwen4-35B-A3B as the first end-to-end model acquisition and deployment benchmark. The development-hardening stack has been integrated; remaining CI/release-governance and steering follow-ups are tracked separately and should not block this capability work.

Phase 4 — Local execution bridge is formally accepted at `056b199bb3642730df0691982f0de903c38c980f`. The initial chat-first UX baseline has also been reviewed and accepted; broad redesign is frozen. The scoped ui-recovery experiment (delegated 2026-12-08 per `AGENTS.md`, documented in `docs/autonomous-ui-rework/`) is an authorized task-specific exception; the 2026-12-09 directive made chat the coding surface and removed the Activity tab and agent-run UI.

**Phase 5 — Hardware and model-runtime management** is accepted (2026-12-04). Independent validation on the accepted baseline: Python 3.11 and Python 3.14 CI passed; full Python test suite passed (1,544 tests, 0 failures, matching the `ROADMAP.md` Phase 5 acceptance record); compileall clean; git diff --check clean; desktop production build passed. Target-hardware validation: a real CUDA-backed Qwen2.5-1.5B GGUF run passed through the managed path (propose, approve, launch, readiness, inference, stop, process/port cleanup) with GPU process/VRAM evidence on RTX 5070 Ti (GPU PASS); a Qwen3.8-27B IQ4_XS GGUF run completed via CPU offload with documented memory-pressure and readiness limitations (no GPU-acceleration or universal-compatibility claim for 27B).

Operational acceptance evidence is recorded in `ROADMAP.md` Phase 5. Phase 5 is closed; do not reopen its acceptance gate for deferred work. Follow-up work outside acceptance includes the complete Personal Alpha E2E (real project operation with safe interruption/recovery) and automatic model/backend/KV discovery in Phase 6. The existing 1.5B run validates known-profile managed execution; it does not validate the user's 27B custom fork or derive its specialized KV configuration. Do not launch or alter the 27B runtime without explicit approval of the exact candidate configuration and resource budget.

**Active next capability:** Phase 6 — Model deployment discovery and configuration optimization, with Qwen4-35B-A3B as the first end-to-end target. Evo should research and verify release artifacts, inspect local storage/hardware/runtime support, recommend an appropriate quantization, acquire the exact user-approved artifact into an Evo-managed location, integrity-check it, derive candidate backend/context/KV/offload configurations, run bounded approved experiments, measure results, and save a reproducible deployment profile. Preserve the existing Qwen3.8-27B weights, custom backend, running service, and known-good settings. The user's Qwen4 request authorizes this target-specific acquisition workflow, not unrelated downloads or destructive storage changes.

The GPT-6-to-Evo local development loop, useful local intelligence, memory/context, evaluation, and later cooperative orchestration follow this new phase sequence. Do not resume the live multi-participant cooperative benchmark merely because its design and accounting infrastructure exist; it is deferred to Phase 11 unless the user explicitly changes priority.

## Active development-hardening work

Issue #27 tracks the time-bounded engineering-hardening initiative. PR #29 is integrated at `af793bc18d7f67c20a700e0f5559bbcfce6e0e46`; its accountability requirements and CI gates are active on `main`.

PR #30 establishes `bash scripts/evo-validate.sh` as the canonical local/CI validation entry point. Its implementation passed independent CachyOS validation at `8ac330bed1285e7cf4118d6080d886a3e7cc29e8` (1,549 tests, compileall, shell syntax, desktop production build, diff check); all pre-existing worktrees were preserved. The latest documentation-only head `de3a4e2cfadd371bbf1d98700b2ca9709609e384` passed GitHub Actions run `47412621060`: Python 3.11 and 3.14, compileall/repository checks, and desktop build. The workflow runs full validation on pull requests and only on pushes to `main`, avoiding duplicate feature-branch push/PR suites. The optional desktop dependency set temporarily constrains `opentelemetry-api<1.46` because 1.46.0 caused a FastAPI 0.165.1 request-telemetry TypeError; 1.45.3 is verified green.

PR #31 records the architecture-health baseline and incorporates the AST dependency audit, exact-head count reconciliation, and test-risk findings. Its current documentation revision records the final independent verification; its latest CI run is tracked on the PR head.

PR #32 adds the AST-based import-boundary guard and its unit tests. Exact head `582eb02809e186d06d2ba5708a04b7fc99016ce2` passed independent read-only review and GitHub Actions run `47402749449` (1,559 tests on Python 3.11 and 3.14, plus desktop build). The guard reports zero eager cycles, reverse package dependencies, unapproved private/wildcard imports, or local/relative/unverifiable dynamic imports. The original 35-edge/48-statement audit methodology was reproduced on that exact head; its narrower counting scope is reconciled with the guard's 121 eager / 162 total edges, 213 statements, and 392 imported-name references. No independent-review blocker was found.

PR #26 (steering meeting notes) and PR #28 (roadmap hardening sequence) also target PR #30's validation branch. PRs #26, #28, #30, #31, and #32 were all integrated into `main` on 2026-12-04 (see `ROADMAP.md`); the hardening stack is fully merged.

GitHub reports `main` as currently unprotected (`protected: false`, protection disabled, required checks off); the rulesets endpoint is empty. Owner-level branch protection configuration and verification remain outstanding.


## Development operating policy

The binding collaboration rules live in `AGENTS.md`. The current operating agreement is:
- The user is the Vision Officer and retains product direction, consequential decisions, and formal phase acceptance.
- GPT-6 is technical lead and primary production-code author. It investigates, designs, implements, tests, documents, integrates, reviews, and commits directly through the repository whenever source access permits.
- Kilo is used for local validation, runtime/environment access, and independent adversarial review—not as the default implementation author. GPT-6 integrates any accepted corrections.
- Work is organized around complete, outcome-oriented capabilities and coherent implementation batches, not streams of micro-commits.
- Focused checks are used during implementation. Full regression, compilation, affected application builds, and broader independent review happen at meaningful integration/milestone boundaries, with stronger scrutiny for security, persistence, isolation, lifecycle, recovery, and authorization changes.
- Every substantial batch reports the capability advanced, exact branch/SHA, observed validation evidence, remaining limitations, and next deliverable.
- Optimize for accepted capabilities, shorter design-to-working-feature time, reduced rework, proportionate validation overhead, and user-visible progress—not commit volume or test count.

This policy supersedes older descriptions in this document that imply Kilo is a routine production-code implementer. It remains in force unless the user explicitly changes it.

## Engineering workflow

1. GPT-6 verifies the active branch/HEAD and investigates source, architecture, constraints, and roadmap dependencies.
2. GPT-6 defines a bounded, coherent capability batch with acceptance criteria and risk-appropriate verification.
3. GPT-6 authors and integrates production code, tests, and documentation directly.
4. GPT-6 uses focused checks while implementing; it avoids unnecessary full-suite repetition.
5. At a meaningful integration boundary, GPT-6 runs the relevant broad checks and requests Kilo's independent local validation/review when justified.
6. GPT-6 examines the exact resulting source, commit, and evidence; resolves findings and makes engineering acceptance decisions.
7. The user makes product-direction, consequential-risk, permission, and formal phase-acceptance decisions.

## Safety and evidence invariants

- Preserve user data, local configuration, uncommitted changes, and every pre-existing worktree.
- Do not deploy or modify the running Evo instance during ordinary development.
- Use isolated feature branches/worktrees for code changes.
- Local execution is workspace-bound, least-privilege, and explicitly authorized. Commands use argv arrays, not generated shell strings.
- A managed worker may supervise only processes it starts and owns. It must not attach to, signal, kill, or reconfigure unrelated processes or an existing inference server.
- Hardware telemetry is read-only unless a separate, explicit control contract authorizes an operation.
- Optional cloud providers must remain optional; paid cloud access is never a core dependency.
- Do not claim tests, builds, runtime checks, or live-model calls were run unless their exact output was observed.
- Distinguish implemented, tested, independently reviewed, and accepted.
- Do not autonomously merge, deploy, delete, or expand privileges.
- GPT-6 should advance routine engineering work without requiring the user to manage handoffs; escalate only genuine product decisions and consequential tradeoffs.


## Development-hardening status (2026-12-04)

The hardening implementation stack is integrated; post-merge CI and owner-side branch-protection/steering follow-ups remain. PR #32's exact-head independent verification passed at `582eb02809e186d06d2ba5708a04b7fc99016ce2`: 10 focused architecture tests and the canonical validation workflow passed; the full suite reported 1,559 tests, compileall and shell checks passed, the desktop production build passed, and `git diff --check` was clean. GitHub Actions run `47402749449` passed Python 3.11 and 3.14 (1,559 tests each) and desktop build.

The initial architecture-audit count discrepancy is resolved: the original 35-edge/48-statement method was reproduced on the exact PR #32 commit; the scope-aware checker reports 121 eager edges, 162 total edges, 213 statements (118 eager/95 lazy), and 392 imported-name references because it resolves more relative imports and includes lazy imports for boundary analysis. Both methods agree on zero eager cycles and zero reverse package dependencies. See `docs/ARCHITECTURE-HEALTH-BASELINE.md` on the architecture-baseline branch for the detailed reconciliation and review scope.

PRs #26, #28, #30, #31, and #32 were integrated into `main` on 2026-12-04. The post-integration CI run `47416587737` passed all three jobs (Python 3.11, Python 3.14, and desktop build). Main-branch protection remains an owner-side action and must not be reported as active until repository settings visibly confirm PR-required integration, required CI checks, and force-push/deletion safeguards. The remaining hardening governance follow-ups are the owner decision on branch protection and the steering meeting; neither blocks the active Qwen4 Phase 6 capability work.

## CI whitespace regression at the experiment merge (2026-12-08)

Merging `experiment/qwen-autonomous-ui-recovery` (merge a235c628) turned CI red
on `main`: `docs/autonomous-ui-rework/00-MISSION.md` and `09-DECISIONS.md`
carried Markdown hard-break trailing whitespace. The base-anchored
`git diff --check` gate only sees this in CI (`EVO_DIFF_BASE` is set for push
events; a local run on a clean tree checks nothing). The Python suite (1744
tests) and the desktop build passed in CI; only the whitespace gate failed.
Fixed forward by converting hard breaks to paragraph breaks and stripping
trailing whitespace in both files; no application code changed, so the running
build is unaffected. Lesson: for documentation-heavy branches, reproduce the
CI gate locally before merging (`EVO_DIFF_BASE=<target> bash scripts/evo-validate.sh`).

## Delegated overnight Phase 6 software pass (2026-12-09 → 2026-12-10)

The Vision Officer directed an overnight (~12 h) autonomous batch pass on the
Phase 6 software side in the 2026-12-09 session, with the full delegated loop
(branch → tests → `evo-validate.sh` → `evo-sync-main.sh` merge → build
staging without `--restart`) executed by Qwen4-35B-A3B (Basalt) via OpenCode
in the dedicated worktree `/home/deviant/Projects/evo4-night-phase6`.
Software-only boundary: no model downloads, no GPU workloads, no signalling
or attaching to the orphaned `:8000` inference server, no restart of the
running instance, no destructive git, no user-data/config changes. Hardware
steps were prepared as approval-ready plans only.

Landed on `main` (each merge gated by the canonical validation): B0 night
plan + roadmap reconciliation (`cfbeb42c`); B1 Basalt launch-chain behavioral
tests (14, real-OS-boundary happy path) + identity audit (`a7f7f5be`); B2
deployment-snapshot DB-level immutability + read-only comparison endpoint
(13 tests, red→green) (`a0eb1041`); B3 four installer interruption scenarios
including two real-subprocess `os._exit` crash tests (file 25/25)
(`e70eaffd`); B5 Qwen4 managed-deployment approval plan (`18abeef`).
Longer-duration stability validation and the second-model generalization
check were deliberately skipped as hardware-gated (recorded with evidence in
the night report rather than built unverifiable). Build staged after every
merge into `/home/deviant/Projects/evo4` via the `EVO_DELIVERY_WORKTREE`
override; the running instance was never touched.

Pending owner decisions recorded in `docs/NIGHT-REPORT-2026-12-09.md`:
the orphaned `:8000` server (gates the Qwen4 benchmark), the orphaned GGUF
launch router (retire / rewire / keep dormant), Basalt installer recovery
weaknesses, the desktop snapshot-comparison UI slice, and the stale
`EVO_DELIVERY_WORKTREE` default in `scripts/evo-update-build.sh`.
Independent review (GPT-6/Kilo) of `cfbeb42c`..`18abeef` has not occurred;
CI runs for the B2/B3/B5 merges were in progress at their merge outputs.
