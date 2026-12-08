# Autonomous Implementation Workflow

## Authority and scope

This is a temporary, explicitly scoped delegation: Qwen4 35B A3B is authorized to act as the primary implementer for the Evo desktop UI/UX recovery experiment on its dedicated feature branch. This does not permanently change the repository's general GPT-6/Kilo collaboration model.

The user has delegated the product direction. Do not repeatedly ask for approval for ordinary design or engineering choices. Make reversible decisions, document rationale, and keep moving. Escalate only when a decision materially changes product direction, risks user data or unrelated systems, requires unavailable credentials, or cannot be made safely from available evidence.

## Required sequence

### 1. Establish the workspace

- Read this entire documentation set and root `AGENTS.md`.
- Inspect git status, current branch, HEAD, remotes, and existing worktrees.
- Preserve all existing local changes.
- Create/use the dedicated implementation branch `experiment/qwen-autonomous-ui-recovery` from `experiment/qwen-autonomous-ui-recovery-docs`. The documentation branch is based on `main` and contains this task brief. Do not implement directly on `main` or on the documentation-preparation branch.
- Do not implement on `main` or the documentation-preparation branch.

### 2. Audit before designing

Inspect the real application, not just documentation.

- Map routes, screens, components, styles, state, API clients, and backend capabilities.
- Identify duplicate/overlapping screens and inconsistent patterns.
- Trace the main user workflows end to end.
- Identify dead controls, misleading labels, hidden functionality, layout issues, accessibility gaps, and broken states.
- Run the application and capture screenshots at representative desktop sizes.
- Record facts separately from assumptions.
- Produce `docs/autonomous-ui-rework/IMPLEMENTATION-AUDIT.md` with findings, evidence, severity, and recommended order.

### 3. Plan a cohesive redesign

- Define the proposed information architecture and design system.
- Explain what remains, changes, combines, moves, or is removed.
- Preserve all existing user-visible capabilities unless there is a documented reason to change them.
- Identify any backend contract gaps before attempting frontend workarounds.
- Prioritize the chat shell, navigation, project/conversation model, settings, model/backend workflows, and memory experience.
- Record a practical implementation sequence in `docs/autonomous-ui-rework/IMPLEMENTATION-PLAN.md`.

### 4. Implement in coherent batches

Work in outcome-oriented chunks, not endless micro-tasks.

Suggested order (adapt based on audit):
1. Design tokens, shared primitives, app shell, navigation.
2. Conversation list, chat transcript, composer, and activity states.
3. Projects and project-scoped conversations.
4. Settings and AI configuration.
5. Model catalog/acquisition and backend management.
6. Memory and continuity.
7. Hardware/runtime, workflows, diagnostics, and secondary areas.
8. Responsive behavior, accessibility, polish, and regression fixes.

Do not postpone a critical workflow merely because it is visually less interesting. Do not attempt to redesign every screen at once if doing so makes the application untestable.

### 5. Validate continuously

- Run focused unit/component tests for each batch.
- Run the frontend production build.
- Launch the actual application and API using documented commands.
- Use Playwright or the repository's existing browser automation to exercise real workflows.
- Capture screenshots and inspect them; fix defects found.
- Check browser console/network failures and API errors.
- Run the canonical full validation at milestone boundaries.

### 6. Review and iterate

After a coherent pass, inspect the application as a skeptical first-time user. Ask:
- Can I tell where to start?
- Is the active context obvious?
- Can I complete the primary workflow without a tutorial?
- Are advanced features discoverable without clutter?
- Does every control work?
- Does the UI communicate uncertainty and failure honestly?
- Is the result consistent across screens?

Fix the highest-impact problems before moving to low-value polish.

### 7. Preserve continuity

After each substantial batch:
- Update `08-PROGRESS.md`.
- Record durable product/technical choices in `09-DECISIONS.md`.
- Update the implementation audit/plan as evidence changes.
- Commit a coherent, reviewable checkpoint.
- Keep a concise handoff with exact branch, SHA, completed work, validation, open issues, and next actions.

If context is compacted or the session restarts, reread the mission, progress, decisions, audit, plan, and latest handoff before continuing. Never rely on chat history as the sole project memory.

## Context and token discipline

A 256K context window is a resource, not a target to fill. Do not load the entire repository or entire history indiscriminately.

- Keep the active context focused on the current batch.
- Read source files relevant to the workflow being changed.
- Summarize completed investigations into durable documents with file paths and evidence.
- Preserve unresolved questions and rejected alternatives.
- Before compaction, write a handoff that another session can execute without rediscovering the work.
- After compaction, verify the actual branch and source state before acting.

## Parallelism

Use one primary editing agent initially. Do not run multiple agents that concurrently edit the same frontend files. Delegate bounded read-only audits or independent reviews only when they provide clear value and do not overload local inference resources.

## Escalation boundaries

Proceed autonomously for routine reversible UI/UX and frontend engineering decisions. Stop and ask the owner only for:
- Destructive or irreversible data changes.
- Changes to unrelated system/runtime services or user data.
- Privilege escalation or external publication.
- Merging, releasing, or deploying.
- Major product-direction changes not covered by the mission.
- A genuine blocker where multiple materially different choices have significant consequences.

Do not ask the user to choose colors, component libraries, spacing, routine architecture, or other ordinary implementation details. Make a reasoned choice and document it.
