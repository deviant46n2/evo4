# Evo development continuity

Last reconciled: 2026-12-03. This is a concise handoff, not a second roadmap or a permanent source of phase status. Always read the current branch head and ROADMAP.md before acting.

## Product direction

Evo is a local-first, model-agnostic personal AI workbench. The near-term goal is practical usefulness on the user's existing hardware: supervised local repository work, dependable execution and recovery, and evidence-backed hardware/runtime management. Local operation must remain useful without paid cloud services.

The product should progressively take over local inspection, editing, command execution, testing, builds, and evidence gathering currently performed with Kilo. GPT-6 is the technical lead and primary reasoning/architecture partner; Kilo remains a useful local hands-on partner and independent challenger when local environment access or validation is needed. Evo does not directly control either external session.

The long-term ambition is increasingly capable, user-controlled AI systems and controlled self-development research, potentially including superintelligence. This is a distant direction, not a current capability claim or a near-term acceptance criterion.

## Document authority

- ROADMAP.md is the sole authority for priorities, sequence, phase status, dependencies, and acceptance gates.
- docs/ARCHITECTURE.md defines durable architecture, entities, and platform boundaries.
- README.md describes the current product and its limitations.
- docs/README.md indexes the documentation and explains document roles.
- AGENTS.md defines development, collaboration, safety, and validation rules.
- This file is only a short-lived handoff. It must not create new roadmap decisions.

If documents conflict, follow the authority above and reconcile the dependent document. A design or review record does not prove implementation or acceptance.

## Current phase position

- **Phases 2 and 3:** accepted. See ROADMAP.md for their exact accepted scope and evidence.
- **Phase 4 — Local execution bridge:** accepted as recorded in ROADMAP.md. Continued improvements to the product do not silently reopen or expand its accepted scope.
- **Phase 5 — Hardware and model-runtime management:** active development/operational validation; not accepted. Current work includes managed-runtime process ownership, guardian-loss behavior, stop/recovery races, reservation safety, and target-hardware preflight.
- **Phase 5 acceptance remains dependent on three outcomes:** adversarial/operational closure of material lifecycle and scheduler risks; approved target-hardware estimate-versus-observed measurements; and a complete Personal Alpha workflow that includes a real project operation plus safe interruption/recovery.
- **Phase 6 — Model deployment discovery and configuration optimization:** next major capability after Phase 5 acceptance. It will inspect supported model artifacts and backend builds, derive candidate configurations, and validate them through controlled experiments. It is not part of Phase 5 acceptance.

Do not describe Phase 5 as accepted based on unit tests, a small-model inference run, or a read-only hardware preflight alone. Do not claim Evo can derive a working KV/context/offload configuration for an unfamiliar model or the user's custom 27B runtime until Phase 6 demonstrates it.

## Repository handoff

At the latest source check for this documentation pass on 2026-12-03, the active source branch was feature/managed-runtime-pidfd-guardian-v1 at 732c363d6119edbf6dbd4ed3594575bce2bd3068. This is a dated observation, not a guarantee of the current head; the branch may advance while work continues. Verify GitHub and the local worktree before every implementation or validation handoff. Never infer the user's local checkout from a remote branch.

Preserve all existing worktrees, uncommitted changes, local configuration, model weights, and running services. Never use destructive reset/clean operations. Work in an isolated branch/worktree. Do not deploy or alter the running Evo instance during ordinary development.

## Engineering workflow

1. GPT-6 checks the actual source branch/head, reads the roadmap and relevant subsystem contracts, and defines a coherent outcome-oriented batch.
2. Inspect implementation and tests before changing behavior; prefer focused changes over speculative redesign.
3. Keep execution scoped, least-privilege, explicitly authorized, and evidence-producing. A managed process controller may act only on processes Evo starts and can identify safely.
4. Run focused checks during implementation and broad regression/build checks at meaningful integration boundaries.
5. Use Kilo for local execution, target-machine validation, or independent adversarial review when those capabilities materially help; provide a complete bounded prompt when a handoff is needed.
6. Report exact branch/commit, observed checks and results, known limitations, and the next useful deliverable. Never infer that a test or build passed.

## Evidence and product constraints

- Distinguish designed, implemented, tested, independently reviewed, and accepted.
- Keep optional cloud providers optional; do not introduce a paid cloud dependency into the core product.
- Hardware telemetry and resource estimates must preserve stale/unknown states and must not be presented as guarantees of fit or isolation.
- No automatic replay of interrupted work, autonomous merge/deployment, destructive cleanup, or self-modification without separate authorization and validated safeguards.
- Keep the desktop chat-first. Broader redesign is frozen; make targeted UX changes in response to demonstrated workflow problems.
- Prefer a strong reasoning model plus deterministic local execution over adding model/agent complexity without measured benefit.
