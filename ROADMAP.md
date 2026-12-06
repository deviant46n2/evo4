# Evo4 Roadmap


## Phase 6 target correction — Basalt first for Qwen4-35B-A3B (2026-12-06)

**Decision:** Basalt v0.7.0 is the primary backend candidate to evaluate and integrate for the immediate Qwen4-35B-A3B deployment on the RTX 5070 Ti. Strata remains a preserved alternative/comparator; llama.cpp remains a general-purpose comparator. This is a priority change based on exact-model upstream evidence, not a claim that Basalt has already run successfully on the user's machine.

Basalt is a Blackwell-specialized runtime and uses its own native `.basalt` package. The official v0.7.0 release explicitly supports Qwen4-35B-A3B and describes operation on a 16 GB card with experts placed in system RAM using the shipped `qwen4exp-40x256.prof`. The published pack is approximately 34.4 GB; that file size must not be treated as resident RAM, because the large n-gram table can be read from SSD. The 16 GB-card example is upstream evidence, not a performance or stability guarantee for this host.

Implementation requirements:
- Add Basalt as a first-class backend adapter with exact release/build identity, Blackwell `sm_120`, CUDA 13, Linux x86-64, AVX2, glibc >=2.38, `GLIBCXX_3.4.32`, Python >=3.12, and required CUDA runtime-library checks. Do not infer compatibility from the GPU marketing name alone.
- Treat `.basalt` as a distinct native model format and Qwen4's `qwen4exp` architecture. Do not route this package through GGUF inspection, GGUF acquisition, or Strata's GGUF preparation path.
- Pin and verify the official Basalt release archive and the official `jesdga/Qwen4-35B-A3B-Basalt` model package independently. Record publisher-provided digests/signatures where available; never relabel a locally computed checksum as publisher verification.
- Inspect the actual v0.7.0 CLI/configuration and server lifecycle. Install side-by-side, create an isolated Python 3.12+ environment for the bundled serving requirements, and manage only the Basalt process Evo starts. No vendor install scripts, system-wide runtime replacement, or provider activation before exact-model inference verification.
- Preflight physical RAM, VRAM, disk, current desktop headroom, and expert-profile availability. Do not count swap as usable inference RAM. Start with conservative context and `--kv int8`; do not assume the published 16 GB example proves this host's memory fit.
- Keep Strata's validated signed-bundle/acquisition work intact. Revisit its relative ranking only after exact artifact/build evidence and comparable measurements.

**Acceptance remains unchanged:** Basalt is not accepted merely because its adapter is registered, its package downloads, or its process starts. Phase 6 still requires verified model identity, bounded real inference, GPU/process attribution, measured RAM/VRAM/context/throughput/stability, and a reproducible deployment record on the RTX 5070 Ti, without disturbing existing Qwen3.8 services.

## Mission and priorities

Evo4 is a local-first, model-agnostic AI workbench and development system. Its immediate job is to make the user's existing computer more useful: run and manage local AI workloads efficiently, provide dependable local tools and execution, and let the user work with capable models without requiring paid cloud services.

The near-term product is a reliable personal assistant and coding/development environment that can use local models, local tools, and optional external providers. It should progressively take over local inspection, editing, command execution, testing, builds, and evidence-gathering work currently performed with Kilo. GPT-6 is the current technical lead and primary production-code author; Kilo remains available for local execution, validation, independent challenge, and fallback, but is not the default implementation author. These are current operating roles, not permanent architectural dependencies.

The long-term ambition is broader: a user-controlled substrate for increasingly capable AI systems, potentially including superintelligence, developed through software engineering, memory, context, orchestration, tools, evaluation, and controlled research. That ambition is distant and is not a claim about current capability. Evo must earn each expansion through measured usefulness and reliability.

**Priority order:** establish dependable local execution → effective hardware/runtime management → evidence-backed model deployment discovery → a dependable GPT-6-to-Evo development loop → measured local intelligence → stronger memory and evaluation → advanced cooperation and controlled self-improvement. The initial chat-first UX consolidation is now the working baseline; further UI changes follow demonstrated capability and usability needs rather than a separate redesign campaign.

## Binding principles

- Local usefulness must not depend on a paid cloud subscription, paid model API, or a particular provider. Optional cloud providers and free tiers may extend capability but cannot be required for core operation.
- Optimize for the user's actual machine and workload first. Preserve desktop responsiveness and reserve enough CPU, RAM, VRAM, and I/O for the operating system and interactive use.
- Reuse existing implementations and data. Extend the current Registry, workspaces, managed worker, hardware telemetry, scheduler, agent, memory, and experiment foundations rather than replacing them without evidence.
- **Adopt before building:** before implementing a substantial capability, investigate mature open-source software and existing libraries/services. Prefer adoption when it materially reduces total engineering effort or improves capability, reliability, security, or maintainability. Open source is necessary but not sufficient: assess license compatibility, maturity, maintenance, security, local operation, dependency/operational cost, platform fit, and replaceability.
- Keep Evo authoritative. External software supplies bounded capabilities behind Evo-owned contracts; it must not take ownership of Evo's projects, configurations, permissions, task history, memory, provenance, or resource policy. Prefer optional components and adapters over wholesale application forks.
- Record candidate assessments, evidence, and adoption decisions in `docs/OPEN-SOURCE-ADOPTION-REGISTER.md`. A candidate is not approved merely because it is listed or prototyped; production adoption requires an isolated integration, security/license review, measurable comparison, explicit ownership/failure boundaries, and a removal path.
- Deterministic software and tools should do deterministic work. Use models where reasoning, language understanding, code synthesis, diagnosis, or other measured capabilities add value.
- Select the least expensive reliable capability for each task. A larger or more numerous model/agent configuration is not automatically better.
- Keep local and external model/provider integrations interchangeable. No single model family, agent framework, or runtime is a permanent architectural foundation.
- Preserve user control, project isolation, least privilege, provider compliance, and explicit authorization at execution boundaries.
- GPT-6 owns technical leadership, architectural coherence, and primary production-code authorship in the current development workflow. Kilo provides local environment access, validation, and independent review; do not disable or remove this useful capability.
- A capability is not complete because it is designed or because an agent reports success. Record reproducible evidence and distinguish implemented, tested, reviewed, and accepted.
- Do not make autonomous self-modification, self-deployment, or open-ended background research a prerequisite for the useful local product.

## Document authority and phase status

This file is the sole authority for development sequence, priorities, dependencies, phase status, and acceptance gates. `docs/ARCHITECTURE.md` defines durable architecture and boundaries. `docs/OPEN-SOURCE-ADOPTION-REGISTER.md` records external software candidates, evaluation evidence, and component-level adoption decisions; it does not establish a competing roadmap. `docs/PRODUCT-REDESIGN-PLAN.md` defines UX requirements. `docs/DEVELOPMENT-CONTROL-PLANE.md` defines proposed cooperative-development semantics. None of those documents may create a competing implementation sequence.

Phase status is evidence-based. Designed is not implemented; implemented is not tested; tested is not independently reviewed; and none of these alone means accepted.

## Cross-cutting priority — Development hardening and architectural health

**Status: implementation stack integrated; governance follow-up remains. This cross-cutting quality initiative is no longer the active capability-development priority and does not block the Qwen4 Phase 6 benchmark.**

### Current hardening evidence (2026-12-04)

- **Development workflow and validation:** PR #29 is integrated at `af793bc18d7f67c20a700e0f5559bbcfce6e0e46`. PR #30 establishes `bash scripts/evo-validate.sh` as the canonical local/CI entry point. Kilo independently validated the implementation on CachyOS at `8ac330bed1285e7cf4118d6080d886a3e7cc29e8`: 1,549 tests, compileall, shell syntax, desktop production build, and diff check passed; existing worktrees were preserved. The latest documentation-only head `de3a4e2cfadd371bbf1d98700b2ca9709609e384` passed all three CI jobs in run `47412621060`. The workflow runs full validation on pull requests and only on pushes to `main`, avoiding duplicate feature-branch push/PR suites. A newly released OpenTelemetry API version caused a reproducible FastAPI telemetry failure; PR #30 temporarily constrains `opentelemetry-api<1.46`, with 1.45.3 verified green.
- **Architecture review:** The original Kilo AST audit of exact main revision `af793bc18d7f67c20a700e0f5559bbcfce6e0e46` found 66 Python modules, 35 unique internal module edges, 48 local import statements, an acyclic eager import-time graph, and a one-way package boundary (`evo_core` → `evo_experiments`). Independent review reproduced the original 35/48 counting method on PR #32's exact head and reconciled it with the scope-aware guard's 121 eager / 162 total edges, 213 statements (118 eager / 95 lazy), and 392 imported-name references. Both methods agree on zero eager cycles and zero reverse package dependencies. PR #31 records the full baseline and reconciliation; current head `1626b2015809c975a0f3a1a87c4228495ed59986`.
- **Architecture enforcement:** PR #32 adds a standard-library AST guard for eager import-time cycles, reverse package imports, exact private/wildcard import rules, and dynamic/unverifiable import targets. Exact head `582eb02809e186d06d2ba5708a04b7fc99016ce2` passed independent review and all three CI jobs, including 1,559 tests on Python 3.11 and 3.14. The count discrepancy with the initial audit is resolved by reproducing the original method on that exact commit; the broader guard's counts are documented separately. No application modules have been refactored.
- **Test risk and fidelity:** Independent review of `test_hardware_runtime_lifecycle.py` found that all three direct `Popen` tests use `try/finally` kill-and-wait cleanup, including process-group cleanup where required; service-owned processes are stopped in teardown. Hard SIGKILL of the test runner can bypass Python cleanup, an inherent OS limitation, but no ordinary-path cleanup defect was found. `test_desktop_navigation_contract.py` has 16 source-string contract tests, not browser interaction tests.
- **Integration checkpoint:** PRs #26, #28, #30, #31, and #32 are merged into `main`; the release checkpoint is `f1883a2482a6b5323ac4d6ab2009a67193f20f85`. The post-merge push workflow run `47416587737` completed successfully: `tests (3.11)`, `tests (3.14)`, and `desktop-build` all passed. PR #24 remains an unrelated draft and was not included.
- **Main-branch protection:** GitHub reports `main` as unprotected, required status checks off, and no rulesets. Owner-side configuration and verification remain outstanding; the available integration cannot change those settings.
- **Follow-up meeting:** not yet held. Schedule after the hardening PRs are reviewed/integrated and the owner-side protection action is resolved or explicitly accepted as a limitation.

The CEO has authorized the Head of Development to lead a deliberate development-hardening pass because development practices and enforcement have fallen behind the complexity of the codebase. Nonessential new capability work may pause while this work is completed. Essential fixes and work directly supporting hardening remain in scope.

This initiative supports Evo's long-term requirement to be understandable, testable, and safely maintainable by both human developers and AI systems. It must strengthen conventional engineering standards, not replace them or create process overhead for its own sake.

### Required sequence and review milestones

1. **Development process review**
   - Audit the actual development loop from task definition through implementation, local validation, independent review, integration, and handoff.
   - Compare repository instructions, agent guidance, scripts, CI workflows, GitHub settings, branch/worktree practices, and recent evidence of how work was actually performed.
   - Identify stale, contradictory, duplicated, merely advisory, and unenforced requirements.
   - Establish one authoritative workflow and clear responsibilities for the GPT-6 technical lead and Kilo local execution/review role.
   - Define measurable acceptance criteria for each meaningful change and require exact revision and validation evidence.

2. **Development hardening implementation**
   - Establish a canonical local validation entry point and align CI with the required tests, compilation/static checks, desktop production build, and relevant repository safety checks.
   - Remove avoidable duplicate CI work without weakening pull-request or main-branch validation.
   - Verify the effective `main` branch protection / ruleset posture and enforce required checks and review gates where available. Explicitly record any owner-only settings or tooling limitations.
   - Consolidate overlapping instructions instead of adding competing sources of truth.
   - Trial the revised workflow on a real change and correct gaps revealed by practice.

3. **Architecture review**
   - Establish an evidence-based baseline of subsystem boundaries, dependency directions, import cycles, high-coupling modules, multi-responsibility ("god") files, test isolation, and change risk.
   - Evaluate architectural comprehensibility for both human contributors and AI-assisted inspection/modification.
   - Prioritize findings by maintenance risk, coupling, change frequency, defect potential, and extraction value—not file length alone.
   - Produce a ranked set of recommendations, distinguishing immediate corrective work from longer-term architectural improvements.
   - Do not begin a broad refactor campaign merely because files are large; each refactor must have a defined boundary, behavior-preserving tests, and a measurable reason.

4. **CEO / Head of Development follow-up meeting**
   - Hold a dedicated steering meeting after the development process review, hardening implementation, and architecture review have produced findings.
   - Present what changed, what is now automatically enforced, what remains dependent on agent discipline or owner action, and evidence from the operational trial.
   - Present the architecture baseline, prioritized risks, recommended remediation, and any tradeoffs that materially affect product direction, security, privacy, user control, cost, or scope.
   - Reconcile the roadmap and development records with the actual outcomes. Agree on the next engineering priorities before returning to the normal capability sequence.

### Exit criteria

This detour is complete only when:
- The authoritative development workflow is clear and contradictory instructions have been reconciled.
- A canonical local validation process exists and has been exercised in the local environment.
- CI enforces the agreed quality gates without avoidable duplicate full-suite work.
- The effective merge-protection posture for `main` is verified and appropriate controls are active, or remaining owner/tooling limitations are explicitly documented.
- A real development task has successfully exercised the improved workflow, with review and validation evidence.
- An architecture review has produced a documented, evidence-based baseline and prioritized recommendations.
- The follow-up steering meeting has occurred and its decisions are recorded.
- Roadmap and continuity documents accurately reflect the resulting state.

**Ownership:** The Head of Development leads the reviews, makes routine technical decisions, implements and validates the improvements, and prepares the follow-up meeting. Kilo supplies local execution and independent review when required. The CEO retains authority over consequential product-direction and risk decisions.

**Sequencing:** The hardening stack has been integrated into `main`; remaining governance/meeting follow-up is tracked separately and must not silently block useful capability work. Phase 6 is now the active next capability priority, beginning with the Qwen4-35B-A3B deployment benchmark. This does not change the accepted status of Phases 1–5 or renumber any existing phase.

## Unified roadmap

### Phase 1 — Governance, baseline, and architecture reconciliation
**Status: in progress.**

Reconcile the canonical documents with the user's current priorities, actual source state, security boundaries, and accepted decisions. This roadmap revision is a substantial correction of direction, not Phase 1 acceptance.

**Exit gate**
- Mission, near-term product, and long-term ambition are clearly distinguished.
- Document authority is unambiguous and dependent documents agree.
- Current, partial, proposed, and long-term capabilities are accurately separated.
- Security, recovery, authorization, and local/cloud dependency boundaries are explicit.
- Independent review finds no unresolved critical/high factual or architectural contradiction; user accepts closure.

### Phase 2 — Project, workspace, instruction, and context isolation
**Status: accepted (2026-11-24).**

Formal acceptance covers project/workspace scope, checkout isolation, command-policy intersection, context retrieval boundaries, and task/plan scope continuity through interruption and restart recovery. Automatic replay/resumption remains disabled; continuation requires a new task with fresh scope validation. Project deletion and durable pause/resume remain deferred.

### Phase 3 — Participant contracts and runtime integration
**Status: accepted (2026-11-25).**

P3.1–P3.7 are formally accepted. The cumulative independent P3.7 review passed at exact target `e65e69afa8e074e52d73b7949b8702eaecd653b5`. Registry-bound runtime construction, participant adapters, deterministic verification, dispatch admission, and participant inspection are established foundations. Dispatch remains disabled by default; acceptance did not enable live dispatch or establish that every provider/model can complete work.

### Phase 4 — Local execution bridge
**Status: accepted (2026-11-30) at `056b199bb3642730df0691982f0de903c38c980f`.**

Phase 4 backend execution work continues toward its existing exit benchmark. The chat-first UX milestone may proceed in parallel and must consume the established safety/approval contracts rather than wait for unrelated UI completion. UX work does not imply Phase 4 acceptance.

Turn Evo's existing workspace, managed-worker, coding-agent, approval, and task foundations into a dependable local execution capability. The objective is not merely to launch an allowlisted command: Evo must become able to take a bounded task from intent through local repository inspection, proposed edits, execution, verification, and a reviewable result.

**Scope**
- Workspace-bound local filesystem inspection and safe file operations, with explicit scope and provenance.
- Isolated task workspaces/worktrees for code changes; never silently operate in a dirty or unrelated checkout.
- A structured execution contract for commands, working directory, environment, timeout, output limits, resource budget, and expected artifacts.
- User-visible approval for consequential writes and commands; argv-based execution rather than shell-string construction.
- Managed process lifecycle for processes Evo starts: start, observe, bounded logs, timeout, cooperative cancellation, terminal-state recording, and safe recovery.
- Reliable test/build invocation, exit-code capture, artifact collection, and truthful reporting.
- Background execution while the user continues chatting; clear task state and safe interruption boundaries.
- A local CLI/API path for diagnosis and recovery that does not depend on the desktop or an AI provider.

**Exit benchmark**
Given a GPT-6-authored, bounded repository task and an explicitly selected workspace, Evo can inspect the correct source revision, prepare and apply an authorized change, run the specified checks, collect a diff and bounded logs/artifacts, and return an accurate result. A reviewer can reproduce the result. No unrelated checkout, process, or user data is modified.

**Boundaries**
- Kilo remains available throughout this phase and afterward.
- Evo may supervise only processes it starts and owns. It must not attach to, signal, kill, or reconfigure unrelated processes or an existing inference server.
- No autonomous merge, deployment, destructive cleanup, or privilege expansion.
- The existing Phase 4 cooperative-experiment ledger/accounting work is retained as reusable evaluation infrastructure. The live multi-participant benchmark is deferred; it is not a prerequisite for local execution.

### Product UX milestone — Chat-first redesign
**Status: initial working baseline reviewed and accepted by the user (2026-11-30); broader redesign is frozen.**

The approved product vision and requirements are defined in `docs/PRODUCT-REDESIGN-PLAN.md`; the screen-by-screen interaction specification is in `docs/UI-UX-INTERACTION-SPEC.md`. The initial consolidation established a usable chat-first baseline: Chat is the primary interaction surface; projects provide persistent working context; activity, approvals, artifacts, and results remain connected to the initiating conversation. The user has reviewed the current experience and reports that no UI/UX issue is presently blocking everyday use. Do not continue broad redesign or speculative tab planning. Existing tabs and settings may later be removed, combined, or relocated as real capabilities clarify their purpose. Preserve the backend, Registry, execution, approval, and evidence foundations; make targeted interface changes when actual workflows expose a usability problem.

**Scope**
- Chat is the primary home and task-launch surface. A user working in a project can start a task in that project without hunting through the Agents area or manually understanding Registry internals.
- Agent/task activity appears inline in chat with status, progress, approvals, cancellation, and links to detailed evidence.
- Projects provide clear project context, instructions, workspace readiness, and a direct “new task” action. Missing prerequisites must be explained with a clear next step.
- Memory, hardware/runtime, configurations/Cyberdeck, experiments, and supporting capabilities become coherent views accessible from a minimal, consistent navigation structure.
- Visual hierarchy, responsive layout, accessibility, empty/error/loading states, and interaction consistency receive a deliberate pass.
- Preserve project/workspace isolation, explicit approvals, least privilege, and truthful capability status. The redesign must not bypass backend safety controls.
- Reuse current APIs and components where sound; redesign is not permission for an unnecessary backend rewrite.



**Implementation progress:** The desktop now supports launching a project-scoped coding task from the project detail view or directly from an existing conversation; project launch creates the conversation and opens the task launcher there. The launcher resolves only active registered workspaces whose active configuration's current revision matches the workspace association and whose registered checkouts are available; selectable workspaces display their configuration name with the checkout path and now reports the specific missing admission prerequisite when no executable workspace is eligible, distinguishes registry failure from an empty registry, clears stale workspace selections on reload, and offers a readiness retry, attaches the run to the conversation, and reuses the existing dispatch and approval boundaries. Conversation activity already exposes run status, approvals, cooperative cancellation, chronologically ordered recent lifecycle updates with expandable earlier entries, explicit disclosure of detail-response truncation, and distinct terminal outcome explanations; activity labels distinguish approval waits and cancellation requests without obscuring the backend status, and inline review summaries for isolated task workspaces, with expandable changed-file inventories and patch evidence, completion summaries, and explicit warnings for unstable snapshots, excluded or unreadable paths, and truncated review output; verification evidence now expands into command-level records with exact argv-array rendering across task, plan, and run detail views that preserves argument boundaries, exit status, duration, bounded stdout/stderr, execution errors, artifacts, and explicit coverage/snapshot gaps; task review also exposes bounded write-history provenance, including before/after content hashes and recorded write failures; changed-file inventories beyond the compact first twelve are explicitly expandable, server-omitted paths remain separately disclosed, and review evidence collections use labelled list semantics for assistive technology; review loading follows task-workspace lifecycle and waits for completion instead of surfacing expected in-progress responses as failures; detailed lifecycle inspection remains available separately. This is a first vertical slice, not completion of the redesign. Recent project task rows now return directly to their originating conversation when that conversation is in the project activity window; task inspection also exposes an explicit return action that resolves the associated conversation across the project's registered workspace scopes and restores its actual scope rather than guessing. Agents run lists/detail views and project task rows now use human-readable task lifecycle labels, and collapsed task review summaries surface recorded verification counts while explicitly identifying missing outcomes. The project overview now reports active execution workspaces, active configurations, and confirmed workspace/configuration links, with direct management actions for missing or unlinked prerequisites and explicit unknown states when inventory cannot be loaded; checkout availability and final scope admission remain the task launcher's responsibility. Task activity now lives inside the conversation transcript's scrollable region rather than as a detached panel below it, keeping progress, approvals, and review evidence within the primary conversation surface. Its collapsed summary distinguishes pending approval, active work, and recent task activity, and includes the latest concise recorded lifecycle update when available so users can understand current state without expanding it. The disclosure opens automatically for pending approvals but otherwise respects the user's expanded/collapsed choice across activity refreshes. Recent and older event/action lists are disjoint, avoiding duplicate history entries. Task review polling now stops at terminal workspace states; unavailable completed review artifacts require an explicit user retry rather than indefinite background polling. Recovery-required task workspaces expose read-only destination filesystem observations and recorded recovery guidance in chat, without attempting automatic cleanup. Completed workspace operations whose review artifacts are unavailable also distinguish workspace creation from review retrieval failure and expose the recorded destination state. Failed workspace operations expose the same destination observation and recorded-error state so users can inspect before retrying. Lifecycle polling pauses while refresh requests are in flight to avoid overlapping slow requests. If a manual refresh fails after a review was loaded, the prior evidence remains visible but is explicitly marked as an earlier snapshot. The review panel also has larger readable details text, visible keyboard focus, wrapping for long evidence paths, and full-width refresh controls on narrow screens. Task-workspace file previews that exceed the bounded read limit are explicitly marked incomplete and made read-only; both the visible apply control and save handler reject truncated content to prevent partial-file overwrite. Unsaved editor drafts are also protected when creating files, the editor locks during apply, and file creation/navigation controls are mutually excluded while writes or listing requests are active. Write-busy ownership is request-scoped and invalidated when the inspected operation changes, preventing stale completions from unlocking a newer operation's editor. Collapsed verification summaries distinguish execution records with unavailable check outcomes from recorded zero counts. The desktop navigation now supports a persistent user-controlled collapsed rail, preserving access to primary tool destinations with labelled icon controls while giving the conversation more room. The first chat-first consolidation pass now groups sidebar destinations into Capabilities and System, improves the shared visual hierarchy and reading/composer ergonomics, and allows users to browse existing conversations or change the destination for future conversations while an existing response is generating. The active turn retains its original conversation/project/workspace scope; sending another message remains serialized until the current response completes, and a first turn without a durable conversation keeps its destination fixed. Intermediate-width layouts automatically use a compact rail while keeping project/workspace destination selectors in the header; the mobile navigation drawer remains independently usable regardless of the saved desktop preference. Remaining work includes the broader visual/accessibility/responsive pass and final review of the end-to-end result experience. Chat responses now retain the provider's completion event in the live transcript and expose reported output/prompt token counts, throughput, time-to-first-token, total duration, and finish reason on demand; output-limit truncation is called out directly instead of silently discarding the backend's completion evidence. Interrupted chat streams now explain that accepted generation may continue in the backend, query a scope-checked server endpoint to distinguish active work from an idle conversation, and reconcile the durable transcript before the user resends, reducing accidental duplicate turns.

**Baseline acceptance**
- The user has reviewed the current interface and accepted it as a usable working baseline.
- Chat, project/conversation navigation, Settings UI/API, and conversational settings inspection/change/restore have passed the reported local validation cycle.
- Project/workspace/task scope and execution approvals remain enforced by backend contracts.
- This is acceptance of the current baseline, not a claim that every future capability or screen is complete. Continue focused accessibility, responsive, and workflow fixes when evidence warrants them.

### Phase 5 — Hardware and model-runtime management
**Status: accepted (2026-12-04). Automated model/backend discovery is explicitly deferred to Phase 6.**

Make local compute use observable, predictable, and efficient without making the desktop unusable. This phase establishes safe execution and resource management for known, explicitly configured runtime profiles. It does not require Evo to infer a complete working deployment for an unfamiliar model.

**Scope**
- Accurate CPU, RAM, GPU, VRAM, temperature, power, process, and runtime telemetry with explicit unknown/stale states.
- Persistent editable model/runtime profiles with architecture metadata and reproducible context/KV-cache estimates. Estimates must distinguish known inputs, user-supplied values, derived values, and unknowns.
- Resource admission and scheduling that account for interactive desktop reserves, competing workloads, provider limits, and uncertainty.
- Managed lifecycle for runtimes Evo explicitly launches: start, readiness checks, health, bounded logs, stop, timeout, measurement, and fail-closed recovery.
- Safe context/concurrency selection and graceful defer/reject behavior when capacity is insufficient.
- User-visible recommendations and reversible controls before any setting is applied.
- Representative measurements that compare estimates with observed resource use and document measurement quality and attribution limits.

**Current implementation and evidence (Phase 5 accepted 2026-12-04)**
- Runtime profiles support architecture metadata, explicit resident VRAM/host-RAM estimates, and GPU-versus-host KV-cache placement. Architecture-derived estimates preserve unknowns rather than inventing missing model or host-memory facts.
- Scheduler admission uses reservations, protected desktop headroom, persisted demand snapshots, and append-only decision history. Admission remains advisory; it is not hard resource isolation.
- Managed workload measurements retain bounded host telemetry with explicit sample-quality and system-wide attribution caveats. Separate managed-runtime measurement records can attribute observations to an owned process group when identity is verified.
- Evo-owned managed runtimes support proposal/approval, launch, readiness, health monitoring, stop, and startup recovery. Ownership and recovery are fail-closed; Evo does not attach to or reconfigure unrelated services.
- A real CUDA-backed Qwen2.5-1.5B GGUF run passed through the managed path: propose, approve, launch, readiness, inference (40 tokens), stop, and process/port cleanup, with GPU process/VRAM evidence on RTX 5070 Ti (GPU PASS). This proves the basic known-profile GPU execution path, not automatic configuration discovery or 27B compatibility.
- A Qwen3.8-27B IQ4_XS GGUF run (13 GiB) completed through the managed path via CPU offload, with documented memory-pressure and readiness limitations; the 27B model was not GPU-accelerated, and no universal model compatibility or GPU-acceleration claim is made for it.
- Independent validation: Python 3.11 and Python 3.14 CI passed; full Python test suite passed (1,544 tests, 0 failures); compileall clean; git diff --check clean; desktop production build passed.

**Remaining scope / known limitations (not acceptance blockers)**
- Telemetry and recommendations are not proof of hard resource isolation; estimates remain advisory.
- Automated model/backend discovery and novel KV/context/offload derivation are deferred to Phase 6.
- The 27B model was validated only via CPU offload under observed memory pressure; GPU acceleration for 27B is not claimed.
- The complete Personal Alpha workflow (a real project operation with interruption/recovery) remains outside Phase 5 acceptance.

**Exit benchmark**
Using known, explicitly validated runtime profiles, Evo can recommend and execute an authorized representative workload, explain expected and observed resource use with measurement-quality caveats, preserve an agreed desktop-responsiveness reserve, and safely recover from interruption. The complete Personal Alpha demonstration includes a project operation, not merely model inference. Results are measured against a documented baseline.

**Boundaries**
- Telemetry and recommendations are not proof of hard resource isolation.
- Runtime control applies only to processes Evo owns or to integrations with an explicit supported control contract and user authorization.
- No GPU clock/power modification, driver changes, or arbitrary process termination.
- Automatic discovery of backend compatibility or novel model/KV configurations is not an acceptance requirement here. Existing known configurations—including the user's custom 27B setup—may be preserved and used when explicitly approved, but Evo is not yet expected to derive or optimize them.
- No universal model/backend compatibility claim.

### Phase 6 — Model deployment discovery and configuration optimization
**Status: implementation in progress; not accepted. Phase 6 is one integrated product capability with one end-to-end acceptance gate, not a sequence of separately accepted sub-phases. First end-to-end target: acquire and deploy Qwen4-35B-A3B on the user's RTX 5070 Ti system.**

**User-facing deployment experience requirement (approved 2026-12-05):** The normal workflow is a searchable model library followed by one model selection and one clear deployment approval. Evo owns artifact/quantization assessment, storage planning, backend discovery or installation, compatibility checks, runtime configuration, launch, readiness verification, and reproducibility records. Users must not be required to fill in backend release/archive selectors, executable paths, launch arguments, GPU-layer counts, KV-cache types, context sizes, or memory estimates for ordinary deployment. These controls belong in an optional advanced inspection/editing surface. Approval must summarize the exact model/version/variant, any backend installation or build, expected storage and resource impact, and the isolated runtime action. Evo may automate the approved bounded workflow, but it must stop and explain a blocker whenever evidence is insufficient; it must never report a model as ready merely because files downloaded or a process started.

Teach Evo to inspect model artifacts and the available machine/runtime environment, derive plausible deployment configurations, acquire an explicitly selected artifact, and discover which configurations actually work through controlled, measurable experiments. This is a model-deployment engineering capability, not merely a larger static KV-cache calculator. The first practical benchmark is the newly released Qwen4-35B-A3B: Evo should do the deployment work, rather than having Kilo or the user manually install and configure the model and then hand Evo a finished setup.

**Implementation snapshot — 2026-12-05 (engineering progress, not acceptance evidence)**

- Read-only Qwen4 repository/quantization discovery, GGUF metadata inspection, local backend inventory, hardware/disk assessment, and conservative evidence-graded deployment planning are implemented.
- Model artifact acquisition has a durable SQLite preview/approval workflow, exact manifest/destination binding, checksum verification, progress, cooperative cancellation, resumable partial artifacts, retry, and crash reconciliation. Preview fails closed unless discovery confirms the artifact set fits while preserving the configured disk reserve; execution rechecks free space for the remaining artifacts and reserve immediately before downloading.
- Curated llama.cpp release discovery and side-by-side x86-64 Linux archive installation are implemented. Installation is approval-gated, runs in a background worker, reports durable transfer progress, supports cooperative cancellation at safe download/extraction boundaries, records verified installations, and reconciles a promoted directory after a crash using a SQLite-bound file-inventory marker. The worker records its temporary staging path before creating it; startup recovery removes only safe, recorded Evo staging directories after pre-promotion interruption or verified promotion, while preserving staging evidence when a promoted destination fails integrity verification. A Linux subprocess test now exits the worker immediately after atomic promotion and verifies restart reconciliation and staging cleanup. The desktop exposes progress, cancellation, and the installed inventory. Installation does not execute or activate the binary.
- Backend capability probing is now a distinct approval-gated operation. It re-verifies the exact installed file inventory and runs bounded `--version` and `--help` probes in a constrained child process, recording dynamic-loader success and flags actually observed in the binary's help output. Each probe runs in its own process group; timeout kills the group so a misbehaving executable cannot leave descendants running. The desktop exposes the probe. These observations are hints only; they do not establish CUDA execution, Qwen4/PLE/MoE correctness, or model compatibility.
- Runtime profiles, managed-runtime proposal/approval/launch/stop/recovery, a bounded inference smoke benchmark, and immutable deployment-evidence snapshots are implemented. Snapshots capture host platform/architecture, Python version, GPU identity, NVIDIA driver version when queryable, model acquisition provenance, backend executable identity, exact profile/argv, and per-experiment measurements. Resource samples combine host telemetry with GPU-memory and proportional-set-size readings attributed only to a verified Evo-owned process group; unavailable or unverifiable attribution remains unknown.
- A read-only bounded configuration candidate planner varies context (bounded by GGUF trained-context metadata when available), K/V type and placement, batch/ubatch, numeric GPU-layer offload, and metadata-gated CPU-MoE expert placement. It returns at most twelve candidates and labels backend support unverified until the installed build is probed. Candidates carry advisory estimates and exact argv edits, and can only be loaded into an unsaved profile draft.
- An explicitly approved context-pressure sweep now runs against an already-ready Evo-owned runtime. It is capped at four ascending prompt-character targets and two repetitions (eight inference requests maximum), serializes host-wide with smoke benchmarks, and records actual backend-reported prompt tokens, finish reason, TTFT, throughput, and resource samples. The desktop exposes the sweep and its evidence.
- The context-pressure sweep does not reconfigure/relaunch the runtime and does not optimize argv settings. It measures prompt-load pressure on the current profile; configuration-candidate execution and longer-duration stability validation remain outstanding.
- **Automated model-library deployment integration (PR #54; implementation in progress, not accepted):** the desktop now presents searchable model discovery, automatically selects a storage-safe default GGUF variant, preflights its model and recommended backend as soon as the user selects it, and keeps alternate quantizations/storage/source controls in Advanced details. One explicit approval covers the exact pinned model download, side-by-side recommended backend installation, bounded backend capability probe, generated runtime profile, managed launch, and verification. If one approval API call succeeds and the next is interrupted, the UI reconciles job state and resumes the already-approved steps without asking again. No backend selector, executable path, launch arguments, GPU-layer count, KV-cache type, or context field is required in the normal path.
- The deployment orchestrator rechecks the completed model acquisition and backend installation identities, verifies every artifact checksum, and aggregates every GGUF shard only after checking split numbering, metadata consistency, unique tensor names, and complete per-layer payloads. It derives a bounded fit from live VRAM/RAM headroom and observed backend capabilities. Qwen4 MoE fitting requires static Qwen4/PLE/MoE/CPU-expert/lazy-cache evidence, verified cache units, free NVIDIA GPU headroom, and a nonzero GPU-layer placement; it does not silently accept a CPU-only fallback for the Qwen4 target.
- After the single approval, Evo launches through the managed-runtime lifecycle on loopback, verifies health and model identity, runs a bounded real inference request, and attributes NVIDIA VRAM use to the managed process group whenever GPU offload was requested. Only then does Evo bind the active model to Evo chat. The configured provider remains intact and can be restored from the model-library surface. A runtime that cannot pass identity, inference, or requested GPU-attribution checks is stopped when possible and is never marked active.
- The integrated software path still requires final full CI, Kilo's independent review, cancellation/restart/disk-failure testing across the combined workflow, and a controlled RTX 5070 Ti Qwen4 hardware run. This snapshot is implementation progress only; no Qwen4 load, CUDA execution, PLE/MoE behavior, or performance result is claimed.

**Independent source validation — 2026-12-05 (exact implementation head `18b48c1609846a0a0213c2782d6d8c074d639050`; source review only, not Phase 6 acceptance)**

Kilo independently checked out the exact branch head in a clean, separate worktree and reported the user's ordinary checkout and seven existing worktrees preserved. It made no repository changes. The review ran `scripts/evo-validate.sh`: 1,675 tests passed with zero failures; Python compilation, three shell-script syntax checks, desktop production build, and `git diff --check` passed. Focused acquisition tests (17) and acquisition-workflow tests (10) also passed. Kilo's separate architecture audit reported 74 modules, 123 eager edges, 164 total edges, 215 statements (120 eager / 95 lazy), 394 resolved references, zero cycles, zero reverse dependencies, zero unapproved private imports, and zero dynamic local imports.

The PR CI run for this head also passed all three jobs. Its PR description records the architecture guard as 74 modules, 134 eager edges, and 178 total edges. These architecture edge counts do not currently reconcile with Kilo's independently reported 123 / 164; retain both as separate observations pending a reproducible explanation. Do not present either count as a reconciled baseline.

Kilo reported no Critical or High findings. Its Low findings were a theoretical destination-path TOCTOU concern in backend promotion and a concern about recursive symlink traversal; the latter's stated rationale should not be treated as proven. Informational findings correctly distinguish loader/version/help evidence from actual accelerator/model compatibility. These findings are not a claim that the filesystem race is impossible; the residual risk remains subject to future hardening.

**Interpretation:** source-level validation passed and the implementation may proceed to controlled hardware testing. This review does not prove Qwen4 model loading, CUDA execution, PLE/MoE behavior, memory fit, inference quality, or deployment stability. It does not make Phase 6 accepted or production-certified.

**Remaining Phase 6 work before the single acceptance gate**
- Perform the exact Qwen4 backend/model load test on the target hardware, including observed CUDA/GPU execution, architecture/PLE/MoE behavior, actual expert placement, and dependency resolution under the real model workload. Version/help probing is not sufficient.
- Validate exact model/API identity discovery against actual backend builds and authentication configurations. Evo reads `/v1/models` only from a verified ready Evo-owned loopback runtime and never guesses or writes an identifier into the profile.
- Validate the documented, user-mediated candidate workflow end to end: load a reviewed candidate into a separate profile, save it without overwriting the baseline, launch it through the expiring exact-profile managed-runtime proposal, benchmark it, stop it, and compare immutable deployment snapshots. This is intentionally sequential and user-approved rather than an autonomous optimizer. The context-pressure sweep remains a separate measurement of prompt load on the current configuration.
- Validate installer cancellation and post-promotion crash reconciliation under forced interruption on Linux, including corrupted and unexpected files; recovery must remain fail-closed.
- Complete the controlled RTX 5070 Ti hardware validation and end-to-end deployment benchmark described below. Independent source/security review of the implementation snapshot has been completed by Kilo; this does not substitute for hardware acceptance.
- Perform the actual Qwen4-35B-A3B acquisition, deployment, measured optimization, and reproducibility run on the RTX 5070 Ti without disturbing Qwen3.8.
- Demonstrate the same complete workflow on a second supported model/backend combination before making general compatibility claims.

No Qwen4 model acquisition, backend activation, or Qwen4 runtime launch is claimed by this implementation snapshot.

**First target: Qwen4-35B-A3B**
- Treat the official model release and its supported community conversion/quantization artifacts as research inputs. Verify provenance, architecture, format, licensing/usage terms, quantization method, file size, and runtime compatibility before selecting an artifact.
- Compare viable GGUF quantizations against the actual machine budget (RTX 5070 Ti 16 GB VRAM, 30 GiB system RAM, Ryzen 7 9800X3D, and protected desktop headroom). Do not assume that active MoE parameter count equals total model storage or runtime memory.
- Select a practical first candidate based on measured/credible artifact facts and resource estimates. Q4-family and smaller alternatives may be compared; do not hard-code Q4_K_M as the answer before checking the actual release artifacts and memory requirements.
- Acquire the chosen model into a clearly identified Evo-managed model location after presenting the exact artifact, source, expected download size, destination, and required disk-space margin. The user's request to make Qwen4-35B-A3B the first deployment target authorizes this target-specific acquisition workflow; it does not authorize unrelated downloads or destructive storage changes.
- Keep model weights read-only after acquisition. Verify completed downloads with available upstream checksums or equivalent integrity evidence; retain source URL, revision, quantization, hash, and license/provenance metadata.
- Check the installed llama.cpp/runtime build for Qwen4 architecture support. If a compatible build is absent, propose a separate Evo-managed runtime/build path and its resource/dependency implications; do not overwrite the user's custom backend or silently compile/install system-wide software.
- Launch the candidate through Evo's managed execution lifecycle on an isolated port and configuration. Preserve the running Qwen3.8-27B service, its custom backend, weights, saved settings, and known-good profile; do not attach to, stop, signal, or reconfigure it.
- Start with a conservative context and bounded test workload. Measure load/readiness, generation throughput, VRAM/RAM use, context behavior, stability, and process attribution. Expand context or tune offload/cache/batch settings only through bounded experiments and explicit approval of consequential candidates.
- Save a reproducible deployment profile tied to the exact model hash, quantization, runtime build, driver/environment, launch arguments, context/KV settings, and observed results.

**General scope**

- **Backend catalog and discovery:** maintain a searchable catalog of supported inference backends and relevant build/distribution channels. Prefer official upstream releases, source repositories, and trusted package metadata. Record source identity, release/version, supported platforms, license, maintenance/security signals, release provenance, and known limitations. Catalog entries are candidates, not endorsements or proof of compatibility.
- **Backend compatibility assessment:** compare a specific backend version/build against the local OS, CPU, GPU architecture, driver and accelerator runtime, required libraries, model architecture, artifact format, quantization, and required runtime features. Distinguish upstream capability, features present in the locally installed binary, and capabilities actually demonstrated by tests. Never infer support from a backend name or a broad "supports model X" claim.
- **Backend acquisition and installation:** when no suitable installed backend exists, present an exact install plan covering source, pinned version/commit, release artifact or build recipe, license, dependencies, expected download/build size, destination, required permissions, and rollback path. After explicit approval, acquire and verify the selected release/source, install or build it in an Evo-managed, side-by-side location, and register its exact identity and provenance. Prefer verified prebuilt releases when suitable; use isolated, reproducible builds when necessary. Do not silently use system package managers with elevated privileges, run opaque remote install scripts, replace system runtimes, overwrite existing backends, or change the active backend/profile.
- **Installed backend inventory and lifecycle:** track installed versions, executable/library identities, build flags/features, dependencies, provenance, validation status, and the profiles/tasks that reference each installation. Support deliberate version selection, update planning, revalidation, rollback to a retained known-good version, and safe retirement. Installation, registration, authorization, activation, and execution are distinct operations.
- **Backend verification:** verify executable integrity and version, linked/runtime dependencies, accelerator availability, declared feature flags, and model-specific behavior. Use static inspection first; run bounded smoke/inference tests only through the managed-runtime lifecycle and with separate approval where they consume material resources or start a service. Record unverified capabilities as unknown.
- **Model artifact inspection:** identify supported formats and extract architecture, tensor types/quantization, layer structure, attention/KV-head dimensions, context metadata, and other deployment-relevant facts. Preserve the model fingerprint and distinguish metadata facts from estimates.
- **Backend capability discovery:** inventory installed runtime binaries/builds and their declared or probed capabilities, versions, architecture support, KV-cache types, offload/streaming features, and relevant constraints. Compatibility must be evidence-backed and version-specific.
- **Configuration planning:** calculate memory budgets and propose candidate backend, context, GPU-layer/offload, K/V-cache type, batch, and runtime settings from model metadata, hardware telemetry, backend capabilities, and protected desktop reserves. Produce alternatives with explicit assumptions, confidence, and unknowns rather than one unsupported answer.
- **Controlled configuration experiments:** run only user-approved candidates through the managed-runtime boundary, with strict time/resource budgets, isolated ports/workspaces where applicable, bounded output, and safe stop/recovery. Never modify an existing user-managed runtime or its saved configuration.
- **Measurement and calibration:** compare predicted and observed VRAM, host RAM, load time, throughput, context behavior, stability, and quality where measurable. Use sample quality and process attribution to decide which observations are suitable for calibration.
- **Reproducible deployment records:** persist model hash/metadata, source/provenance, backend binary/build identity, driver/runtime environment, exact argv and relevant environment, KV/context/offload settings, resource observations, test outcomes, and known limitations. Successful profiles must be reproducible and version-pinned.
- **Progressive compatibility:** begin with GGUF and llama.cpp-family runtimes relevant to the user's hardware, then add other formats/backends only through explicit adapters and measured support.

**Internal execution sequence (not separate phases or acceptance gates)**
The steps below describe a practical order for building and exercising the integrated capability. They may be implemented incrementally, but partial steps do not constitute Phase 6 acceptance and must converge on the single end-to-end benchmark below. The complete capability includes model and backend discovery, compatibility and hardware planning, approved acquisition/installation, configuration, managed execution, controlled experimentation, measurement, and reproducible profile management.

1. Inspect the official release and candidate artifacts; verify provenance, supported formats, quantization metadata, checksums, file sizes, and licensing without downloading large weights yet.
2. Inspect local storage, hardware headroom, installed runtime builds, and Qwen4 architecture support without changing the existing Qwen3.8 service.
3. Discover suitable backend releases/builds and compare exact versions against the target model and machine. If a suitable backend is absent, present a separate installation plan with source, pinned revision, dependencies, build features, destination, disk requirements, and rollback; obtain explicit approval before acquiring or building it.
4. Present a small model-artifact candidate set with exact artifact sizes, download destination, resource estimates, assumptions, and safety margins; obtain approval for the selected artifact and download.
5. Acquire and verify the model in an Evo-managed location.
6. Generate launch candidates and execute a small, explicitly approved configuration matrix through the managed lifecycle.
7. Compare estimates with observations; retain failures and narrow the viable configuration space.
8. Save and revalidate a reproducible, evidence-backed deployment profile.

**Single Phase 6 acceptance gate**
Phase 6 is accepted only when the complete integrated workflow passes the following end-to-end benchmark; there are no independent sub-phase acceptance gates.
For Qwen4-35B-A3B on the user's actual machine, Evo can independently discover and verify a supported model artifact and compatible backend build, obtain separate approval for model acquisition and any required backend installation/build, acquire and integrity-check both into Evo-managed locations, inspect and verify the installed backend's actual features, propose justified deployment candidates, execute an explicitly approved bounded test without disturbing the existing Qwen3.8 service, identify a working configuration from observed evidence, and save enough provenance to reproduce it. The deployment report must include throughput, memory observations, context tested, stability, limitations, and exact model/runtime identity. A model that merely downloads or starts does not pass.

After the first target passes, demonstrate that the same complete discovery/acquisition/deployment workflow generalizes to at least one other supported model/backend combination before claiming a general capability. This generalization check is part of the Phase 6 acceptance evidence, not a separate phase.

**Boundaries**
- Model weights are read-only inputs; this phase does not train, quantize, or rewrite weights. Downloading a separately published quantization is acquisition, not in-place model modification.
- No automatic driver installation, GPU clock/power change, system-wide runtime replacement, or modification of an existing running service.
- Runtime compilation/building, if needed, must be isolated and separately approved; no silent system-wide installation.
- Unknown backend behavior, unsupported metadata, incomplete telemetry, insufficient disk/RAM/VRAM headroom, and uncertain process ownership fail closed.
- Candidate generation is not permission to execute. Consequential experiments require approval of the exact candidate and resource/time budget and remain subject to Phase 5 ownership, resource, and recovery controls.
- The Qwen4 acquisition authorization is target-specific; future model downloads and unrelated storage changes require their own user authorization.
- A successful configuration is scoped to its exact model fingerprint, backend/build, environment, and tested settings; it is not generalized to all models or hardware.

### Phase 7 — GPT-6 ↔ Evo local development loop
**Status: planned; depends on Phases 4 and 5.**

Make Evo the dependable local execution partner for the current GPT-6-led engineering workflow. Direct integration with an external ChatGPT session is not assumed; begin with explicit, inspectable task and artifact handoffs.

**Scope**
- A task package containing objective, source revision, workspace, scope, acceptance criteria, permitted actions, resource/time budgets, and expected outputs.
- Evo inspects the local repository and reports relevant source/context before acting.
- GPT-6 can provide a plan, patch, or bounded implementation instructions; Evo applies or implements only within the approved task scope.
- Evo runs tests/builds, gathers logs and artifacts, and returns exact revisions, diffs, and evidence.
- User can inspect, interrupt, redirect, approve, or reject work without losing task history.
- Kilo can independently inspect, challenge assumptions, and reproduce validation. It may prototype an alternative only when GPT-6 explicitly requests a comparison; GPT-6 remains responsible for integrating accepted production changes.
- Handoffs are durable and provider-agnostic; Git remains a supported bridge.

**Exit benchmark**
Across a representative task suite, Evo reliably completes the local-hands portion of tasks that currently require Kilo: repository discovery, scoped editing, command/test/build execution, artifact capture, and accurate reporting. Measure completion rate, defects, rework, time, resource cost, and human intervention. Do not claim parity based on a single successful task.

### Phase 8 — Useful local intelligence
**Status: planned; depends on reliable execution and hardware management.**

Use local models where they provide measurable value, without forcing every operation through an LLM.

**Scope**
- Local model routing by task class and measured capability.
- Repository exploration, code understanding, bounded implementation, log analysis, test-failure diagnosis, summarization, and memory retrieval.
- Model/runtime profiles that record context limits, quality, speed, memory footprint, failure modes, and uncertainty.
- Tool-first workflows with model assistance at explicit reasoning boundaries.
- Optional free/cloud providers as replaceable fallbacks or additional capability; paid cloud access remains optional.
- Evaluation against deterministic baselines and human-reviewed task outcomes.

**Exit benchmark**
Local-model-assisted workflows improve a declared task class over deterministic/tool-only or existing baselines without unacceptable correctness, latency, resource, or safety regressions. Neutral or negative results are retained and do not justify more complexity.

### Phase 9 — Persistent memory and context effectiveness
**Status: planned; existing memory foundations are reusable.**

Build reliable continuity and retrieval across long-running work without depending on stuffing entire histories into a context window.

**Scope**
- User-controlled, provenance-preserving records with timestamps, source, confidence/epistemic status, and correction/supersession history.
- Retrieval across large archives through multiple complementary passes, with explicit scope and access controls.
- Project/task context reconstruction and compact, updateable working-state summaries.
- Retrieval evaluation on representative held-out queries, including exact recall, contradiction, stale facts, and cross-project leakage.
- Inspectable retrieval evidence and user correction; uncertain retrieval must remain uncertain.

**Exit benchmark**
A defined recall/evaluation suite demonstrates reliable retrieval and correct scope handling at increasing archive sizes. Do not claim near-perfect recall without measured evidence.

### Phase 10 — Evaluation and reusable capability library
**Status: planned; evaluation foundations exist.**

Make improvements measurable and preserve what works.

**Scope**
- Reproducible experiment/task records pinned to code, configuration, model/runtime, environment, inputs, and policies.
- Quality/correctness, latency, throughput, tokens/compute, RAM/VRAM, energy/power where measurable, cost, failures, and human intervention.
- Task-class reliability profiles with sample counts and uncertainty.
- Reusable, versioned workflows, tools, prompts, adapters, runtime profiles, and evaluation suites.
- Explicit policy for using reliability evidence in recommendations; scores never silently grant permissions.

**Exit benchmark**
A third party can reproduce a reported improvement from retained artifacts and compare it against a declared baseline. Negative and inconclusive results remain accessible.

### Phase 11 — Cooperative intelligence and advanced orchestration
**Status: deferred until earlier phases establish practical value and safety.**

Resume the proposed cooperative vertical slice only when it answers a concrete need that cannot be met more simply by one model plus tools. Reuse the existing experiment design and accounting work.

**Scope**
- Specialist decomposition, independent attempts, or implementer/challenger patterns through Evo's own runtime contracts.
- Distinct participant identities and revision-pinned configurations.
- Durable assignments, handoffs, provenance, synthesis, bounded disagreement, cancellation, recovery, and permission/resource attenuation.
- Isolated workspaces for concurrent code changes.
- A matched, predeclared comparison against a single-participant baseline, accounting for compute, latency, cost, and human intervention.

**Exit benchmark**
A reproducible task suite shows net benefit for a declared task class without material correctness or safety regression. A tie or loss is a valid finding and does not justify expanding coordination.

### Phase 12 — Progressive autonomy and controlled system research
**Status: long-term; no present authorization for autonomous self-modification or deployment.**

Only after execution, recovery, evaluation, memory, and authorization are demonstrated may Evo progressively conduct bounded research, design isolated experiments, propose changes, and validate improvements. Each action class requires explicit scope, budget, rollback, independent evidence, and user-governed authorization. Self-assessment alone never promotes a change.

## Cross-cutting product and UX work

The desktop remains chat-first, but broad UX redesign is no longer the immediate development priority. Evolve navigation and views alongside real capabilities: remove, combine, or relocate tabs and settings when their actual purpose becomes clear. Projects, memory, runtime state, tasks, approvals, execution evidence, and experiments should remain coherent views into real backend capabilities. Frontend and end-to-end test coverage should grow with workflow complexity.

## Dependency rules

- Phase 1 document reconciliation does not authorize unsafe implementation or close itself.
- Phase 2 isolation and Phase 3 runtime contracts are accepted prerequisites for scoped local and model execution.
- Phase 4 establishes safe local filesystem/command/process execution. Chat-first UX work can proceed in parallel but must respect the existing Phase 4 authorization and execution boundaries. Phase 5 builds resource/runtime management on that lifecycle and still depends on Phase 4 acceptance.
- Phase 7 integrates GPT-6-authored work with Evo's local execution; it does not require direct access to a ChatGPT session.
- Phase 8 uses the execution and resource controls from Phases 4–6; local model use must be measured.
- Phase 9 improves continuity and retrieval but cannot weaken Phase 2 scope isolation.
- Phase 10 evaluates capabilities introduced by all earlier phases.
- Phase 11 reuses the experiment ledger and design but is not a gate for local usefulness.
- Phase 12 depends on all preceding safety, recovery, evaluation, memory, and authorization foundations.

## Current disposition of earlier cooperative roadmap work

The Phase 4 cooperative-experiment design, participant/handoff contracts, and experiment accounting implementation are retained. The latest accounting correction at `591126548d08b40e1112690443a9b2688158eb05` passed independent Kilo validation: focused tests 58/58, full tests 978/978, compileall, desktop production build, and diff-check. This validates that accounting change only; it does not accept Phase 4 as a whole or demonstrate live cooperative execution. The cooperative benchmark is deliberately resequenced to Phase 11.

## Current accepted foundation

- Phase 2 project/workspace/context isolation: accepted 2026-11-24.
- Phase 3 participant contracts and runtime integration: accepted 2026-11-25.
- Project Provisioning v1: implemented, reviewed, accepted, and closed at `d0b56afee86b208aab738994cee8a13c63bff107`.
- Existing managed workload execution, hardware telemetry/advisory admission, background agent tasks, plans/approvals/cancellation, memory retrieval, experiment records, and Registry/runtime integration are partial foundations. Consult `README.md` and subsystem specifications for exact current behavior; none should be overstated as a complete local execution or hardware management system.
- Dispatch remains disabled by default unless separately configured and authorized.


**Hardware management increment:** Runtime profiles now accept an optional CPU-core estimate. Profile-linked scheduler jobs inherit that estimate unless a job-level CPU demand explicitly overrides it. The profile migration is additive and preserves existing profile IDs and values; legacy profiles remain CPU-unbudgeted until configured.


## Development-hardening evidence update — 2026-12-04

PR #32 has completed exact-HEAD independent verification at `582eb02809e186d06d2ba5708a04b7fc99016ce2`. The review passed 10 focused architecture tests and the canonical validation workflow (1,559 tests, compileall, shell syntax, desktop production build, and diff check). GitHub Actions run `47402749449` passed Python 3.11 and 3.14 (1,559 tests each) plus desktop build.

The architecture count discrepancy is resolved, not pending: the original 35-edge/48-statement audit methodology was reproduced on the exact PR #32 commit. Its narrower resolver/counting scope differs from the new guard, which reports 121 eager edges, 162 total edges, 213 import statements (118 eager / 95 lazy), and 392 imported-name references. Both report zero eager cycles and zero reverse package dependencies. The detailed reconciliation and exact-SHA review findings are recorded in the architecture-baseline PR.

The hardening PR stack (#26, #28, #30, #31, #32) was integrated into `main` on 2026-12-04. The post-integration CI run and owner-side branch-protection configuration/verification remain separate release-governance follow-ups; do not describe branch protection as active until settings are independently verified.
