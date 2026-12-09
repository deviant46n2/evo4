# Technical Guardrails

## Source of truth

Before changing code, inspect the current branch and exact source. Existing repository documentation is authoritative for current behavior and architecture. In particular:

- `AGENTS.md`
- `ROADMAP.md`
- `docs/ARCHITECTURE.md`
- `docs/PRODUCT-REDESIGN-PLAN.md`
- `docs/UI-UX-INTERACTION-SPEC.md`
- Relevant subsystem specifications and tests.

The README is a capability overview, not proof that every described feature works in the current checkout. Verify source and tests.

## Preserve working systems

The UI is the target of this experiment. Keep changes frontend-focused unless a real backend gap prevents a critical workflow.

- Preserve Python/SQLite ownership of durable state and business logic.
- Preserve API contracts and validate them rather than duplicating backend logic in React.
- Preserve project/workspace isolation, authorization, approval, and managed-runtime boundaries.
- Do not bypass backend safety controls for UI convenience.
- Do not modify existing model files, running inference services, user configuration, or everyday data.
- Do not deploy to the user's active Evo instance.
- Do not remove a feature merely because it is difficult to present. Propose a better interaction or record the genuine blocker.

## Architectural quality

- Inspect before refactoring.
- Prefer existing supported API contracts.
- Keep components cohesive and reusable.
- Avoid giant components and duplicated state.
- Keep API access and domain transformations out of presentational components where practical.
- Handle loading, empty, error, stale, and partial responses explicitly.
- Avoid fake data in production paths.
- Do not create a second source of truth in browser storage for data owned by SQLite.
- Do not introduce a new state-management or UI framework without a concrete reason and a comparison.
- Do not add dependencies without reviewing maintenance, license, security, bundle impact, and removal cost.
- Keep existing architecture/import guards and validation policy intact.

## Functional truth

A control is not complete because it looks interactive. It must perform the advertised action against a real backend capability.

- No dead buttons, decorative toggles, fabricated progress, fake success, or placeholder data presented as live.
- If an operation is not supported, explain that clearly and avoid implying it works.
- Display provenance and evidence states accurately.
- Do not claim context length, memory recall, model compatibility, backend support, or hardware fit without evidence.

## Data and safety

- Never run destructive Git commands such as `reset --hard` or `clean -fd`.
- Preserve uncommitted changes and existing worktrees.
- Work only on the designated isolated implementation branch/worktree.
- Do not change database schemas unless the redesign genuinely requires it; migrations require focused tests and a rollback story.
- Never silently delete or rewrite persisted user data.
- Do not modify system packages, drivers, GPU clocks, or unrelated processes.
- Installation, activation, and execution are separate operations.
- Keep secrets out of logs, screenshots, browser state, and commits.
- User approval remains required for destructive/irreversible operations, privilege escalation, external publication, merging, deployment, and changes to unrelated runtime services.
  - Exception (2026-12-09 product decision, logged on `feat/chat-coding-tools`; D-038): the chat `run_command` coding tool auto-approves argv matching `workspace.allowed_commands` without per-command confirmation; per-command interactive approval is the named upgrade path (not built).

## Quality

- Use the canonical validation command documented in root `AGENTS.md`.
- Run focused checks during implementation and full relevant validation at coherent milestones.
- Build every affected runnable application.
- Use browser automation and inspect screenshots at desktop sizes.
- Fix console errors, broken navigation, overflow, focus traps, and obvious interaction defects.
- Do not weaken tests to obtain a pass.
- Report exact commands and observed outcomes. Unknown is not success.
