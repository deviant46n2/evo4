# Evo 4 development instructions

## Permanent build-after-change policy

Every code-changing development pass must rebuild every affected runnable application artifact and run the relevant automated checks before it is considered complete.

Canonical local validation entry point:
- Run the complete local validation pass from any directory: `bash scripts/evo-validate.sh`.
- The script runs the Python unittest suite, Python compilation, syntax checks for shell scripts in `scripts/`, the desktop production build, and Git whitespace checks.
- It prefers `.venv/bin/python`, falling back to `python3`; set `EVO_PYTHON` to select another interpreter.
- Desktop dependencies must already exist in `desktop/node_modules`. Install/update them with `(cd desktop && npm ci --ignore-scripts --no-audit --no-fund)`; the validation script never silently installs or removes dependencies.
- CI calls the same script with `EVO_SKIP_DESKTOP=1` in each Python matrix job and `EVO_SKIP_PYTHON=1` in the desktop job. `EVO_DIFF_BASE` enables checking the committed PR/push diff against a known base revision.

A code change is not complete merely because tests pass. Rebuild the affected runnable application. Never claim a build succeeded unless the exact command completed successfully. Fix build failures before declaring completion; otherwise report the failure clearly. Documentation-only changes do not require unnecessary rebuilds.

## Development safety

- Preserve user data, local configuration, uncommitted changes, and existing worktrees.
- Never use destructive Git commands such as reset --hard or clean -fd.
- Do not deploy or modify the currently running Evo instance during an ordinary code pass.
- Implement and validate changes in an isolated feature branch/worktree. Merges to `main` never touch the running instance; build delivery happens only at the predictable update point documented in `docs/DEVELOPMENT-WORKFLOW.md` (`scripts/evo-update-build.sh`), never by silently replacing an active session.
- Kilo validation must independently verify branch/HEAD, tests, compilation, production build, and changed behavior.
- Never claim tests, builds, live-model checks, or browser checks were run unless output was observed.
- Never weaken tests or assertions to obtain a green result.

## Adopt-before-build and decision records

- Before implementing a substantial capability, investigate mature open-source projects and existing libraries/services. Evaluate source, license and transitive dependencies, maintenance, maturity, security, local/offline behavior, platform compatibility, operational/dependency cost, integration boundaries, and replacement cost.
- Evo remains authoritative for its product model, projects, configurations, permissions, approvals, tasks/history, memory ownership, provenance, and resource policy. External components must integrate through bounded, replaceable contracts.
- Record candidate assessments and decisions in `docs/OPEN-SOURCE-ADOPTION-REGISTER.md`; keep `ROADMAP.md` as the sole authority for implementation sequence and phase acceptance.
- Do not add a production dependency solely because a prototype works. Require source/security/license review, measurable comparison, failure/recovery behavior, and a removal path.

## Architecture boundaries

- The eager module/class-body import graph under `src/evo_core` and `src/evo_experiments` must remain acyclic. Imports inside functions and `TYPE_CHECKING` blocks are non-eager: keep them visible to package-direction/private-import checks, but do not mistake them for import-time cycles.
- Preserve the one-way package dependency: `evo_core` may consume `evo_experiments`; `evo_experiments` must not import `evo_core`.
- Do not import private names, private submodules, or use wildcard imports across the package boundary. The exact temporary symbol exceptions are documented in `scripts/check_architecture.py`; remove each exception when its consumer moves to a public contract.
- Do not dynamically import local `evo_core` or `evo_experiments` modules. Keep local dependencies statically inspectable; relative and non-literal dynamic import targets are rejected by the guard.
- Run `bash scripts/evo-validate.sh`; its architecture dependency check enforces these rules.
- Keep the scheduler/runtime-lifecycle internal ownership relationship explicit. The current scheduler use of `_verify_guardian` is an intra-package coupling, not a cross-package exception; do not broaden the allowlist to cover it.

- SQLite remains the durable source of truth.
- Preserve provenance, confidence, timestamps, and supersession/contradiction history.
- Tentative candidates are not trusted memories until user approval.
- Optional cloud providers remain optional; local operation must remain supported.
- Hardware observation is read-only. The separate managed worker may launch only an explicitly user-confirmed argv command matching workspace.allowed_commands; it may supervise only its own child process group and must never attach to or signal unrelated processes. Two logged exceptions: (1) 2026-12-09 product decision (`feat/chat-coding-tools`, D-038): the chat `run_command` coding tool auto-approves argv matching `workspace.allowed_commands` without per-command confirmation; per-command interactive approval is the named upgrade path. (2) 2026-12-08 model-console decision (D-036): Evo may stop a model server it did not start only through the narrow exact-PID path (verified socket ownership + HTTP model identity + recognized server command line + explicit confirmation + SIGTERM to that one PID only); it never signals a foreign server's process group.
- Autonomous self-modification and live self-deployment remain out of scope until isolated workspaces, verification, rollback, and explicit approval exist.

## Collaboration workflow

This repository follows a human-directed, GPT-6-authored development workflow. The user is the Vision Officer, GPT-6 is the technical lead and primary code author, and Kilo is a local validation and independent-review partner. GitHub is the shared engineering source of truth.

### Roles

**User — Vision Officer**
- Sets product direction, objectives, and priorities.
- Makes consequential product, risk, autonomy, and permission decisions.
- Retains ultimate authority and formal phase acceptance. Routine push/merge/build-delivery authority is delegated per `docs/DEVELOPMENT-WORKFLOW.md`; escalation authority (product direction, safety, data) is retained.

**GPT-6 — Technical Lead and Primary Code Author**
- Owns technical coherence, architecture, sequencing, implementation strategy, and engineering acceptance.
- Investigates the current source, roadmap, dependencies, and branch state before changing code.
- Authors and integrates production code, tests, and necessary documentation directly whenever repository access permits.
- Organizes work into coherent, outcome-oriented implementation batches rather than fragmented micro-tasks.
- Reviews actual source and evidence, makes engineering decisions, and proactively advances useful work without requiring repeated user prompting.
- Does not delegate implementation to Kilo merely for convenience or habit.

**Kilo — Local Validation and Independent Review Partner**
- Does not serve as the default or delegated production-code implementer.
- Provides local environment access, executes requested tests/builds/runtime checks, and returns exact evidence.
- Independently reviews substantial changes, challenges assumptions, identifies defects, and proposes corrections with source references or reproducible evidence.
- May investigate or prototype an alternative only when GPT-6 explicitly requests it for comparison; GPT-6 remains responsible for integrating any accepted implementation.
- Does not commit or push implementation changes as part of ordinary workflow unless the user explicitly changes this policy.

### Outcome-oriented implementation

For each substantial batch, GPT-6 must:
1. Identify the user-visible or platform capability being completed and tie it to the authoritative `ROADMAP.md`.
2. Inspect the actual source and existing tests before deciding the implementation.
3. Define a cohesive scope, acceptance criteria, relevant failure cases, and risk-appropriate verification.
4. Implement the complete useful slice, including tests and documentation where appropriate. Prefer a few coherent commits over a stream of micro-commits.
5. Avoid expanding scope into unrelated cleanup, speculative architecture, or deferred roadmap work.
6. Leave the branch in a reviewable state with a clear summary of what capability advanced and what remains.

A batch should optimize for accepted capability and reduced user-visible limitations, not commit count, lines changed, or test count.

### Validation discipline

Validation must protect quality without becoming the main development activity.

- During implementation, use focused tests and checks for the changed behavior and its immediate integration points.
- Do not repeatedly run the full backend suite after every small correction when focused checks provide adequate feedback.
- At coherent integration/milestone boundaries, run the full relevant regression suite, compilation, affected application production builds, and diff checks.
- Use independent Kilo review or validation when the risk, complexity, or value of a second perspective justifies the handoff; do not require Kilo for every trivial change.
- Security, persistence, migrations, workspace isolation, process lifecycle, cancellation, recovery, and authorization changes warrant stronger adversarial review and broader validation.
- Never weaken tests or assertions to obtain a green result. If a failure reveals a real defect, fix the implementation rather than masking it.
- Never claim tests, builds, runtime checks, or browser checks were run unless the exact result was observed.
- Documentation-only changes do not require unnecessary application rebuilds.

The permanent build-after-change policy above remains in force: every code-changing development pass must rebuild every affected runnable application artifact and run relevant automated checks before it is considered complete. The validation schedule determines when broad regression is warranted; it does not waive affected-artifact builds or relevant checks.

### Progress and reporting

After each substantial batch, GPT-6 reports concisely:
- The capability advanced and why it matters.
- The exact branch and commit SHA.
- Tests, builds, reviews, and other checks actually completed, with counts/results where available.
- Known limitations, unresolved defects, and the next coherent deliverable.

Track development velocity primarily through accepted capabilities, time from design to working behavior, rework, validation overhead, and user-visible improvements. Commit volume and test count are supporting evidence, not measures of product completion.

### GPT-6 accountability and evidence standard

These requirements apply to GPT-6 as technical lead and primary author, not only to local agents. Repository instructions do not automatically govern ChatGPT outside a session in which this repository context is available; when working on Evo, GPT-6 must load and follow this contract and must not imply that a repository file provides universal enforcement across unrelated conversations.

For every substantial change, GPT-6 must:
- State the intended outcome, bounded scope, acceptance criteria, and risk before implementation.
- Inspect the exact base revision and relevant source before editing; work from an isolated, named branch.
- Report the exact branch, commit SHA, changed paths, and whether the revision is ahead of or based on the expected target.
- Distinguish **implemented**, **validated**, **independently reviewed**, **integrated**, and **accepted**. Never use one status as a substitute for another.
- Attach or link observable evidence for every claimed test, build, review, or repository operation. Report failures, skips, unavailable checks, and unverified behavior explicitly.
- Never describe its own review as independent review. A separate reviewer or automated control must examine the exact revision; if unavailable, state that the independent-review gate remains open.
- Reconcile relevant roadmap, architecture, continuity, and decision records before declaring the batch complete.
- Disclose when repository or tool access prevents verification. Do not infer local machine state, successful commands, or runtime behavior from GitHub source alone.

Before each substantial completion report, GPT-6 must perform a claim audit: for every past-tense success claim, identify the observed evidence supporting it; downgrade or remove claims without evidence. A missing check is a visible limitation, not an implied pass.

### Completion-state vocabulary

Use these states consistently:
- **Implemented:** the change exists in a specific revision.
- **Validated:** the required checks for the stated scope completed successfully; list the checks and results.
- **Independently reviewed:** a reviewer other than the author examined that exact revision and recorded findings or approval.
- **Integrated:** the revision was merged into the intended target branch; identify the merge commit.
- **Accepted:** the authorized owner accepted the stated capability or milestone.

A pull request being open, CI being green, or code being merged does not by itself establish formal product acceptance.

### Independent challenge and acceptance

- Kilo must challenge GPT-6's designs and patches rather than treating them as unquestionable. Substantive objections should cite source, behavior, or reproducible evidence.
- GPT-6 must inspect independent findings, resolve disagreements, and correct defects before accepting consequential work.
- The author cannot use its own unverified claims as evidence. Acceptance is based on actual source review and appropriate observed verification.
- Distinguish implemented, tested, independently reviewed, and accepted. GPT-6 makes engineering acceptance decisions; the user retains formal product and phase acceptance.

### Safety and escalation

- Preserve user data, local configuration, uncommitted changes, and every pre-existing worktree.
- Never use destructive Git commands such as reset --hard or clean -fd.
- Work on the explicitly active feature branch or an isolated branch/worktree; verify branch and HEAD before changes.
- Do not deploy or modify the currently running Evo instance during ordinary development.
- Kilo receives complete, copy-paste-ready prompts for local validation/review, including exact branch/SHA, scope, commands, preservation requirements, and expected evidence.
- GPT-6 must not claim local tests or runtime checks that it has not executed or independently observed.
- Escalate to the Vision Officer for genuine product-direction decisions, consequential risk/permission tradeoffs, or changes to agreed objectives—not routine engineering details.
- This operating model is binding for current collaboration and may be changed only through an explicit user decision.


## Scoped Qwen UI/UX recovery delegation (2026-12-08)

For the isolated UI/UX recovery experiment documented in `docs/autonomous-ui-rework/`, the user has explicitly delegated primary implementation authority to Qwen4 35B A3B through OpenCode + Basalt. This is a temporary task-specific exception to the general GPT-6-primary-author workflow above; it does not change permanent collaboration roles or authorize unrelated implementation.

For this task, Qwen is responsible for auditing, designing, implementing, testing, and documenting the UI/UX work on a dedicated feature branch. The user remains product owner and retains formal acceptance, merge, release, and deployment authority. Kilo and/or GPT-6 may independently review the exact implementation revision.

All existing safety, architecture, data-preservation, build, validation, and evidence requirements in this file remain binding. Read `docs/autonomous-ui-rework/AGENTS.md` and the complete documentation set before beginning. Do not modify the running Evo instance or unrelated model/backend services.
