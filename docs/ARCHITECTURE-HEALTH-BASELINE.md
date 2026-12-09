# Evo Architecture Health Baseline

**Baseline revision:** `af793bc18d7f67c20a700e0f5559bbcfce6e0e46`
**Review date:** 2026-12-04
**Purpose:** Record an evidence-based architecture baseline for the development-hardening initiative. This is an assessment and prioritized follow-up plan, not authorization for a broad refactor.

## Executive assessment

Evo has meaningful architectural separation already: the HTTP application is in `evo_core.api`; persistence, workspace policy, task workspaces, dispatch admission, coding-agent behavior, experiment scheduling, managed execution, and managed-runtime lifecycle have distinct modules. The process-control and workspace boundaries have substantial focused tests. The immediate problem is not that the codebase lacks architecture. It is that several important boundaries are concentrated in large orchestration modules and are not yet mechanically protected against future dependency drift.

The strongest opportunities are:

1. Make the API composition layer easier to navigate by separating route groups without changing behavior.
2. Reduce the persistence facade's responsibility concentration while preserving its public contract and data.
3. Make the scheduler/lifecycle dependency explicit rather than importing a private lifecycle helper.
4. Add a small, intentional architecture-boundary check once allowed dependency directions are documented.
5. Keep execution and lifecycle code stable; improve observability and invariant tests before considering internal decomposition.

No broad refactor is recommended as part of this baseline.

## Inventory and observed concentration

The repository tree at the baseline revision contains 209 tracked files, including 66 Python source files and 81 Python test files. The independently validated test suite contains 1,549 unittest cases.

Largest source modules by line count:

| Module | Lines | Observed responsibility |
|---|---:|---|
| `evo_core/api.py` | 2,634 | FastAPI application composition, 66 route declarations, request models, cross-subsystem wiring |
| `evo_experiments/execution.py` | 1,622 | Managed command execution, validation, process containment, cancellation, recovery, artifacts |
| `evo_experiments/runtime_lifecycle.py` | 1,450 | Managed long-running runtime lifecycle, guardian identity, health, recovery, stop |
| `evo_core/task_workspaces.py` | 1,209 | Task workspace provisioning, Git operations, file-change/fingerprint/review operations |
| `evo_core/store.py` | 1,203 | SQLite schema and persistence for conversations, messages, memories, tasks, research, agent runs/events/feedback |
| `evo_core/coding_agent.py` | 1,023 | Coding-agent execution, workspace binding, tool policy, verification and instruction loading |
| `evo_core/dispatch_admission.py` | 1,052 | Invocation contracts, resource admission, dispatch lifecycle and provider budgets |
| `evo_experiments/scheduler.py` | 807 | Workload scheduling, resource reservations, job lifecycle and decision history |

These numbers are navigation signals, not quality scores. A large file is not automatically a defect; a small file is not automatically well-factored.

Test concentration also exists: `test_desktop_navigation_contract.py` is about 122 KB, `test_execution_recovery.py` about 72 KB, `test_milestone3_api_integration.py` about 58 KB, and `test_hardware_runtime_lifecycle.py` about 51 KB. Their size warrants attention to test organization and fixture clarity only if maintenance pain or poor isolation is demonstrated. No test splitting is proposed solely because of size.

### Test isolation and fidelity sample

A focused source sample found good database/temp-directory isolation in several suites, but the subsequent independent audit identified one process-cleanup risk:
- `test_execution_recovery.py` (56 test methods) uses per-test in-memory SQLite setup/teardown and mocks `subprocess.Popen` in recovery-focused tests.
- `test_milestone3_api_integration.py` (48 methods) uses per-test temporary roots and explicit shutdown/close/cleanup teardown.
- `test_workspace_execution_boundary.py` (35 methods) uses temporary workspaces and short-lived process sleeps.
- `test_hardware_runtime_lifecycle.py` (43 methods) uses real `subprocess.Popen` children with 30–60 second sleep commands around lines 109–110, 142–143, and 167–168. These are intentional integration tests for procfs/pidfd/session/seccomp behavior and should not be replaced with mocks. Each direct child is wrapped in `try/finally` cleanup that kills the process (or process group) and waits. The fixture stops runtime-owned processes, and `close_health_monitors()` drains observers across all lifecycle-service instances sharing the test database connection. Normal assertion/exception paths therefore have explicit cleanup, including locally constructed service instances. Residual risk is limited to hard process termination (for example SIGKILL) before Python can execute `finally`; no actual orphan or ordinary-path cleanup defect was demonstrated.

This is a sample, not proof that all 81 test files are isolated. Keep the distinction between intentional real-process lifecycle integration coverage and process cleanup that remains safe under assertion failure, timeout, and interruption.

One fidelity limitation is visible: `test_desktop_navigation_contract.py` is 1,639 lines with 16 test methods that inspect source text in TSX/API/CSS files using string assertions. These are useful fast structural contracts, but they do not exercise rendered UI behavior, keyboard/mouse interaction, or end-to-end navigation. The desktop production build proves compilation, not interaction correctness. Add focused component/browser interaction tests when the relevant UI workflows are changed or when a demonstrated defect warrants them; do not introduce a broad browser-test framework solely to inflate coverage.

## Boundary findings

### 1. HTTP composition is highly concentrated

`evo_core.api.create_app` contains 66 route declarations spanning task workspaces, workspace/runtime bindings and participants, hardware/runtime profiles, scheduler and execution, experiments, health/capabilities, memory, agent plans/runs/approvals, conversations, and chat/streaming.

The API layer imports and coordinates both `evo_core` and `evo_experiments` services. This is understandable for an application composition root, but request handling, serialization, authorization/scope checks, background orchestration, and subsystem wiring all live in one large function/module.

**Risk:** Changes to one API domain are harder to review in isolation and can accidentally affect unrelated routes or shared setup. This is a maintainability and change-risk concern, not evidence of a current runtime defect.

**Recommendation:** Incrementally extract domain routers (for example hardware/runtime, workspaces, agents, memory, conversations/chat) while retaining `create_app` as the composition root. Preserve route paths, dependencies, middleware order, response contracts, and startup/shutdown behavior. Require focused API contract tests for each extraction. Do not perform a one-shot rewrite.

### 2. Persistence is concentrated behind a broad store facade

`evo_core.store.EvoStore` is approximately 1,203 lines and exposes methods for conversations/messages, memories and relations, tasks, memory candidates, lessons, research documents, agent runs, tool events, and feedback. Schema initialization and domain persistence are also colocated.

**Risk:** The facade has multiple change domains and is a likely hotspot for merge conflicts and broad regression impact. Scope validation appears throughout persistence operations, so splitting it carelessly could weaken isolation guarantees.

**Recommendation:** Keep the current `EvoStore` public facade initially. Over time, move cohesive persistence implementations behind domain-specific repositories or internal modules, with the facade delegating to them. Preserve transaction boundaries, scope checks, schema compatibility, and backup behavior. Avoid data migrations or storage-format changes as part of a structural extraction.

### 3. Scheduler depends on a private lifecycle implementation detail

`evo_experiments.scheduler` imports `_verify_guardian` from `runtime_lifecycle` (scheduler line 16) and calls it in reservation/accounting paths (around lines 320 and 391). The helper is private by naming convention and is implemented in the lifecycle module.

**Risk:** Resource scheduling now knows about a lifecycle module's private process-identity implementation. A future lifecycle refactor can break scheduling, and ownership verification is harder to treat as a stable contract.

**Recommendation:** Define a small explicit process-ownership verification contract at the appropriate lower-level boundary, or inject a lifecycle/identity verifier into scheduling. Keep the fail-closed semantics and tests intact. Do not duplicate process identity logic in the scheduler.

### 4. Execution and managed-runtime lifecycle are safety-critical and already distinct

`evo_experiments.execution` manages bounded command executions, process groups, keeper identity, cancellation, output/artifact collection, and interrupted-execution recovery. `runtime_lifecycle.ManagedRuntimeLifecycle` manages persistent long-running runtimes, guardian identity, health/readiness, measurements, and recovery. These are related but different lifecycles and should not be collapsed into one generic process manager without a compelling design.

The execution module calls scheduler job-transition functions; the scheduler in turn verifies managed-runtime ownership. This is an acyclic dependency in the inspected paths, but it couples execution outcomes to scheduler job persistence.

**Risk:** Process containment and recovery are high-consequence boundaries. Broad restructuring could introduce orphan processes, incorrect ownership attribution, leaked reservations, or unsafe recovery.

**Recommendation:** Preserve the current separation. Prefer narrow contract improvements and additional invariant tests. Any future decomposition should be driven by a concrete change or defect and must retain isolated-process validation and independent review.

### 5. Architecture rules are not yet mechanically enforced

The current CI workflow validates the Python suite, compiles source/tests, and builds the desktop application. The repository has focused tests for API contracts, workspace isolation, process recovery, and runtime lifecycle. The inspected workflow does not currently enforce an explicit module dependency policy, import-cycle check, static type/lint policy, or coverage threshold.

**Risk:** Architectural boundaries can drift without a failing check, even when behavior tests remain green.

**Recommendation:** First document a small dependency-direction policy (including justified exceptions), then add a deterministic AST-based check for forbidden imports and cycles. Keep it narrowly scoped. Do not add a large lint/type-checking migration to the hardening detour without demonstrated benefit.

## Independent dependency-graph audit (2026-12-04)

Kilo independently parsed all Python modules under `src/` using the standard-library AST at exact `main` revision `af793bc18d7f67c20a700e0f5559bbcfce6e0e46`. Its initial report was 66 modules, 35 unique internal import edges, and 48 local import statements, with no reverse package dependencies.

The scope-aware guard proposed in PR #32 currently reports, on the same application revision:
- 66 modules, 121 eager module edges, 162 total module edges, and 213 local import statements (118 eager, 95 lazy).
- 392 resolved import references, including 124 lazy references.
- Zero eager import-time cycles, zero reverse `evo_experiments` → `evo_core` dependencies, zero unapproved private/wildcard cross-package imports, and zero local/relative/unverifiable dynamic imports.

**The count discrepancy is resolved by exact-head reproduction.** Independent review reproduced the original 35-edge/48-statement methodology on PR #32's exact head. The original audit used narrower relative-import resolution and a different edge/name aggregation scope; the new guard includes lazy imports for package-boundary analysis and counts resolved imported names. Both methods agree on zero eager import-time cycles and zero reverse package dependencies. See the final reconciliation section below for the complete comparison and review evidence.

The scope-aware pass also identified intentional lazy function imports that form static dependency cycles when all scopes are collapsed: `store` ↔ `scope_validation`/workspace modules, and `task_workspaces` ↔ `task_workspace_files`. These imports execute only when the relevant functions are called, so they do not create module-initialization cycles. They remain visible dependencies and are still subject to package-direction/private-import checks.
- Four private-name imports from `evo_experiments.execution` into `evo_core.coding_agent`, and two from `evo_experiments.runtime_lifecycle` into `evo_core.managed_runtime_api`, are the six existing cross-package private-import exceptions.
- Fourteen `__import__()` calls were found; all target standard-library modules. No local Evo module is dynamically imported.

**Correction to finding 3 above:** `scheduler` imports `_verify_guardian` from `runtime_lifecycle` within the same `evo_experiments` package. This is a private intra-package coupling, not a cross-package violation and not one of the six exceptions. It remains a candidate for a small internal contract improvement, but does not undermine the one-way package boundary.

The eager import-time graph is already a DAG with a clear package direction. The broader static dependency graph includes lazy function-level cycles that currently defer imports to runtime. The appropriate response is to preserve the import-time DAG and make lazy dependencies explicit in the guard, not to refactor modules merely to eliminate safe deferred imports. PR #32 proposes that guard, including the exact six-name allowlist, cycle detection, reverse-dependency prohibition, and static local dynamic-import detection. It is stacked on PR #30 and is not integrated at the time of this baseline update. Update (post-baseline): the guard landed as `scripts/check_architecture.py` and runs inside `scripts/evo-validate.sh`.
PR #31 now also targets PR #30's validation branch so its CI uses the verified OpenTelemetry compatibility constraint rather than the unpinned main-branch dependency set.

## Strengths to preserve

- Distinct modules exist for project/workspace registry, task workspaces, dispatch admission, coding-agent behavior, execution, scheduler, runtime lifecycle, telemetry/resource measurement, and model/runtime intelligence.
- Workspace and project scope is explicitly represented and tested rather than inferred from UI state.
- Managed execution and managed-runtime lifecycle have explicit process ownership, bounded cleanup, recovery, and fail-closed behavior.
- The test suite has focused coverage for sensitive boundaries, including workspace execution, dispatch admission, execution recovery, runtime guardian/lifecycle, and project/workspace isolation.
- The project architecture documentation explicitly distinguishes implemented capability from intended and long-term capability. Preserve that distinction.

## Prioritized follow-up

| Priority | Follow-up | Why / acceptance evidence |
|---|---|---|
| P0 | Configure and verify main-branch protection | The GitHub branch metadata currently reports `protected: false`; the rulesets endpoint returns an empty list. Require PR integration and successful CI checks before main changes; block force-push/deletion. Verify through owner-visible settings after configuration. |
| P1 | Add a documented module dependency policy and a lightweight architecture test | Prevent new cycles and prevent scheduling/policy layers from reaching into private lifecycle implementation details. Test must be deterministic and explain violations. |
| P1 | Extract API route groups incrementally | Reduce the 66-route composition hotspot without changing route behavior; each extraction has contract tests and unchanged startup/middleware behavior. |
| P2 | Reduce `EvoStore` responsibility concentration behind its existing facade | Improve domain isolation while preserving database schema, transactions, scope checks, backup, and compatibility. |
| P2 | Replace scheduler's private guardian-helper dependency with an explicit contract | Keep process ownership verification fail-closed and independently testable. |
| Defer | Split execution and runtime lifecycle modules further | Do not restructure safety-critical process control without a concrete need and stronger targeted evidence. |

Priorities are sequencing recommendations, not a commitment to execute every item during the current hardening detour. The first two P0/P1 items should be addressed before broad capability development resumes; API/store decomposition can be scheduled as incremental maintenance when it reduces actual change risk.

## Scope and limitations

This is a static source and repository-structure review at the stated baseline revision, informed by existing tests and the independent PR #30 validation. It is not a formal security audit, dynamic performance profile, complete import graph proof, or line-by-line review of every module. No production behavior was changed and no refactor is authorized by this document.

The GitHub branch metadata response for `main` reports `protected: false`, `protection.enabled: false`, and required status-check enforcement off. The rulesets endpoint returned an empty list. The dedicated branch-protection endpoint itself is not readable by the current GitHub integration (HTTP 403), so the branch metadata and empty ruleset response are the available evidence. Treat main as currently unprotected until owner-level configuration is applied and independently verified.


## Independent reconciliation and final verification (2026-12-04)

The count discrepancy recorded above is resolved by a second, read-only review of PR #32 at exact head `582eb02809e186d06d2ba5708a04b7fc99016ce2`. The reviewer reproduced the original audit methodology on that exact commit and obtained the original 35 unique module edges / 48 local import statements. The original and scope-aware results therefore describe different counting scopes, not contradictory graph outcomes:

| Measure | Original audit method | Scope-aware guard |
|---|---:|---:|
| Python modules | 66 | 66 |
| Unique module edges | 35 | 162 total (121 eager) |
| Local import statements | 48 | 213 (118 eager, 95 lazy) |
| Resolved imported-name references | not counted | 392 |
| Eager import-time cycles | 0 | 0 |
| Reverse `evo_experiments` → `evo_core` dependencies | 0 | 0 |

The original resolver used a narrower import-resolution/counting method, missing some relative imports and collapsing multiple imports from a module into one edge. The new checker resolves relative imports robustly, counts lazy/function-local and `TYPE_CHECKING` imports for package-boundary enforcement, separates eager from lazy edges for cycle detection, and counts individual imported names. Reproduction of the original method on the exact PR #32 commit confirms 35/48. Both methods agree on the relevant architectural result: an acyclic eager import graph and one-way package direction. The broader graph also exposes deferred function-level cycles; these are not import-time cycles and remain visible to boundary checks.

The independent exact-SHA review verified the checker implementation, relative import resolution, eager/lazy and `TYPE_CHECKING` handling, package-root symbol treatment, Tarjan SCC cycle detection, exact six-entry private-name allowlist, dynamic-import detection/alias handling, and fail-closed treatment of unverifiable targets. No simplification or correction was recommended.

Validation at the exact PR #32 head: 10 focused architecture tests passed; canonical `scripts/evo-validate.sh` passed with 1,559 tests, compileall, three shell syntax checks, desktop production build, and clean `git diff --check`. GitHub Actions run `47402749449` independently passed Python 3.11 and 3.14 matrices (1,559 tests each) and the desktop build. The checker reported 66 modules, 121 eager edges / 162 total edges, 213 statements, 392 references, zero eager cycles, zero reverse dependencies, zero unapproved private/wildcard imports, and zero local/relative/unverifiable dynamic imports.

The direct-process cleanup sample in `test_hardware_runtime_lifecycle.py` was rechecked: all three direct `Popen` tests use `try/finally` kill-and-wait cleanup, including process-group cleanup where needed; service-created processes are stopped in teardown. Abrupt SIGKILL of the test runner can bypass Python cleanup, an inherent OS limitation; no normal-path cleanup defect was found.

**Disposition:** The count discrepancy is closed. PR #32's independent verification is PASS at the exact head above. This remains a static architecture guard and source review, not a formal security audit. No application refactor is authorized or required by these findings.
