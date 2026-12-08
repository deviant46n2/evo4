# Scoped instructions: Qwen autonomous UI/UX recovery

These instructions apply to work under `docs/autonomous-ui-rework/` and to the explicitly authorized UI/UX recovery task described here. Read the repository-root `AGENTS.md` first; its safety, architecture, validation, and evidence requirements continue to apply.

## Temporary role delegation

For this isolated task only, the user has authorized Qwen4 35B A3B through OpenCode + Basalt to be the primary implementation agent. This scoped delegation supersedes the root collaboration section only regarding who implements this task. It does not alter permanent repository roles or authorize unrelated work.

The user is the product owner. Qwen owns routine design and implementation decisions within the mission. Kilo and/or GPT-6 provide independent review. The user retains product acceptance, merge, release, and deployment authority.

## Required reading

Read:
- `00-MISSION.md`
- `01-PRODUCT-VISION.md`
- `02-USER-WORKFLOWS.md`
- `03-DESIGN-PRINCIPLES.md`
- `04-TECHNICAL-GUARDRAILS.md`
- `05-AUTONOMOUS-WORKFLOW.md`
- `06-MEMORY-AND-CONTEXT.md`
- `07-VALIDATION.md`
- `08-PROGRESS.md`
- `09-DECISIONS.md`
- `10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md`

## Operating rule

Do not ask the user to supervise ordinary engineering details. Inspect, decide, implement, validate, record, and continue. Ask only when the escalation boundaries in `05-AUTONOMOUS-WORKFLOW.md` are reached.

Never claim work or validation that was not actually performed. Preserve user data, existing runtime services, and all unrelated work.
