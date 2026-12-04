# Documentation guide

Evo's documentation is intentionally split by authority. A document may explain a design or preserve a review without authorizing implementation or proving that a capability is complete.

## Sources of truth

| Document | Authority |
|---|---|
| [Roadmap](../ROADMAP.md) | The only authority for product priorities, implementation order, phase status, dependencies, and acceptance gates |
| [Architecture](ARCHITECTURE.md) | Durable architecture, entities, trust boundaries, and platform-wide engineering contracts |
| [README](../README.md) | User-facing description of the current product, setup, capabilities, and limitations |
| [Development continuity](DEVELOPMENT-CONTINUITY.md) | Short-lived development handoff snapshot; verify its branch and commit references before acting |
| [Development instructions](../AGENTS.md) | Binding development, collaboration, safety, and validation instructions |

If two documents disagree, follow the authority listed above and correct the dependent document. A design, proposal, test, or review record does not supersede the roadmap's acceptance status.

## Active subsystem references

- **Product and interface:** [Product redesign plan](PRODUCT-REDESIGN-PLAN.md), [UI/UX interaction specification](UI-UX-INTERACTION-SPEC.md). Detailed historical implementation notes are archived.
- **Projects, workspaces, and isolation:** [Platform Registry specification](PLATFORM-REGISTRY-V1-SPEC.md), [isolated workspaces](TASK-ISOLATED-WORKSPACES-V1.md). The original Registry implementation design and plan are historical records.
- **Execution and agents:** [Background agent execution](BACKGROUND-AGENT-EXECUTION.md), [agent orchestration](AGENT-ORCHESTRATION.md), [development control plane](DEVELOPMENT-CONTROL-PLANE.md).
- **Hardware and runtimes:** [Hardware intelligence](HARDWARE-INTELLIGENCE.md), [managed runtime lifecycle](MANAGED-RUNTIME-LIFECYCLE.md), [pidfd guardian ownership](MANAGED-RUNTIME-PIDFD-OWNERSHIP.md). The version-by-version hardware implementation log is archived.
- **Memory and experiments:** [Learning and memory](LEARNING-AND-MEMORY.md), [experiment protocol](EXPERIMENT-PROTOCOL.md), [experimental integrity](EXPERIMENTAL-INTEGRITY.md).
- **External software evaluation:** [Open-source adoption register](OPEN-SOURCE-ADOPTION-REGISTER.md).

Subsystem references explain contracts and implementation details. Check the source and the roadmap before treating a described behavior as currently implemented or accepted.

## Historical plans and review records

The following documents preserve bounded assessments, approved design decisions, or implementation history. They are useful for provenance but are not live task lists or evergreen product specifications:

- ARCHITECTURE-READINESS-REVIEW.md
- PHASE-3-TECHNICAL-PLAN.md
- PHASE-3-TECHNICAL-REVIEW.md
- PHASE-3.1-CONTRACT-PROPOSAL.md
- PHASE-4-COOPERATIVE-EXPERIMENT-DESIGN.md
- PLATFORM-REGISTRY-V1-IMPLEMENTATION-PLAN.md
- PLATFORM-REGISTRY-V1-IMPLEMENTATION-DESIGN.md
- LOCAL-HANDOFF.md
- HARDENING-CONTEXT-VALIDATION.md
- GEMINI-AUDIT-LEDGER.md
- [Archived implementation records](archive/README.md)

The OPEN-SOURCE-ADOPTION-REGISTER is an active decision register; individual entries may be historical.

When relying on a review, preserve its date, exact commit/baseline, tested scope, and limitations. Do not copy an old test count or branch name into current status without revalidation.

## Documentation maintenance rules

1. Put current product claims in the README; keep it concise and avoid duplicating subsystem specifications.
2. Put phase sequence and acceptance status only in the roadmap.
3. Keep continuity notes short, dated, and replace stale snapshots instead of appending another history.
4. Keep architecture focused on durable boundaries and contracts, not a second roadmap.
5. Keep implementation logs and one-off diagnostics out of canonical product documents. Retain useful historical evidence, but label its scope and baseline.
6. Prefer updating an existing authoritative document over creating another overlapping plan.
7. Never claim a capability is implemented, validated, or accepted without source-level and/or reproducible evidence appropriate to the claim.
