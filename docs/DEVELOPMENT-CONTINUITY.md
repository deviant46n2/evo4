# Evo4 Development Continuity

This is the concise handoff record for future development conversations. The authoritative roadmap and subsystem specifications contain the durable detail.

## Vision and operating priority

Evo4's immediate purpose is to become a dependable local-first AI workbench and development system that makes the user's existing hardware more useful. The first product objective is reliable local execution, resource-aware model/runtime management, and a development workflow that can progressively take over the local repository work currently performed by Kilo.

The long-term ambition is a user-controlled substrate for increasingly capable AI systems, potentially including superintelligence, through software engineering, memory, context, tools, orchestration, evaluation, and controlled research. This is a distant ambition, not a current capability claim.

Current collaboration:
- The user is the Vision Officer and retains authority over goals, priorities, consequential risk, permissions, and acceptance.
- GPT-6 is the technical lead: it owns architectural coherence, sequencing, implementation strategy, source review, and engineering decisions.
- Kilo is the local engineering partner: it provides local repository/environment access, implementation, independent challenge, tests, builds, and runtime evidence. Keep it useful; do not disable or remove it.
- Evo's goal is to progressively take over Kilo's local-hands work. Kilo remains a valuable fallback and independent reviewer even after Evo can perform that work.
- GitHub is the current shared engineering source of truth and handoff mechanism. Evo does not currently directly control external GPT-6 or Kilo sessions.

## Approved product direction

The chat-first UI/UX vision has been reviewed and approved. `docs/PRODUCT-REDESIGN-PLAN.md` is the product design brief: one continuous assistant identity, chat as the primary interaction surface, project-centered conversations and knowledge, unobtrusive activity, automatic memory synthesis, replaceable models/workflows, and local execution under user control. The first visual/interaction consolidation pass is implemented on the accepted Phase 4 baseline in branch `feat/chat-first-ui-phase4-integration-v1`; local build, full regression, interaction checks, and independent Kilo review remain pending. Future capabilities such as voice, mobile control, extensive background autonomy, multi-user collaboration, and self-development must not be pulled into the initial redesign scope.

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
- GitHub default branch is `main`; the latest observed HEAD during the 2026-11-30 documentation pass was `b7e025c5bfddc07e60d2f60324bbd7d269055d53`. Multiple independent work branches exist. Do not infer the active local implementation branch from this document; verify the actual checkout, branch, HEAD, and worktree state before every implementation handoff.
- Original local checkout preservation invariant: branch `local-demo-ready-v1`, HEAD `a8ab59324caceab5b6fb2e5c674276c5ba96d072`; do not modify or clean it unless explicitly authorized.
- Preserve all existing worktrees and uncommitted changes. Never use destructive Git cleanup/reset operations.
- Phase 2 isolation was accepted 2026-11-24.
- Phase 3 participant contracts/runtime integration was accepted 2026-11-25.
- The Phase 4 experiment-accounting correction at `591126548d08b40e1112690443a9b2688158eb05` passed Kilo validation: 58/58 focused tests, 978/978 full tests, compileall, desktop production build, and diff-check. This does not accept the entire former cooperative-experiment phase or demonstrate live multi-participant execution.
- Project Provisioning v1 was accepted and closed at `d0b56afee86b208aab738994cee8a13c63bff107`.
- Existing hardware telemetry, advisory resource admission/scheduling, managed workload execution, background agent tasks, memory, experiments, and runtime integration are foundations with documented limits, not a complete local execution or hardware-management system.

## Current priority

Follow `ROADMAP.md`. Phase 4 — Local execution bridge is formally accepted at `056b199bb3642730df0691982f0de903c38c980f`. The immediate product priority is verification and acceptance of the **chat-first UX milestone** on `feat/chat-first-ui-phase4-integration-v1`. Its exit benchmark is the ability to take a GPT-6-authored bounded task and safely inspect, edit, execute, verify, and report work in an explicitly selected local workspace, returning a reviewable diff and reproducible evidence.

The next phases are hardware/model-runtime management, the GPT-6-to-Evo local development loop, measured local intelligence, stronger memory/context, evaluation, and only later advanced cooperative orchestration and controlled autonomy.

Do not resume the live multi-participant cooperative benchmark merely because its design and accounting infrastructure exist. It is deferred to Phase 10 unless the user explicitly changes priority.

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
