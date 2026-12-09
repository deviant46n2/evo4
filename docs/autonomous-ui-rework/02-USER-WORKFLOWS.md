# Core User Workflows

This document supplements the approved `docs/UI-UX-INTERACTION-SPEC.md`. Where details conflict, preserve its explicit behavioral guarantees unless a better design is proposed and recorded without weakening correctness.

## 1. First launch and everyday chat

- Open directly into a useful conversational experience.
- Make New chat obvious.
- Show global/project scope clearly.
- Keep the composer prominent and reliable.
- Explain connection/model availability in plain language.
- Provide useful empty, loading, offline, error, and first-run states.
- Never present placeholder functionality as operational.

## 2. Projects and conversations

Retain the approved navigation direction:

- Two clear sidebar groups: **PROJECTS** and **CONVERSATIONS**, each with a clear add action.
- Global conversations remain distinct from project conversations.
- Selecting a project shows its own conversations; do not mix global conversations into that list.
- Global search can search across all conversations and projects.
- A project can be created by naming it and importing a Git repository or selecting a local folder.
- Project instructions, project memory, files, and activity belong to the project.
- Conversation actions include rename, archive, delete, and move to project.
- Project actions include browsing/connecting a folder and connecting/creating a GitHub repository.
- Preserve drafts and conversation scope when navigating.
- No separate "start coding task" button: users should be able to describe work in chat.

## 3. Model acquisition

The model workflow should make these stages understandable:

- Discover/search.
- Inspect model details and source.
- Compare variants and quantizations.
- Review format, license, size, context claims, and provenance.
- Check available storage and hardware fit.
- Select destination and download.
- Verify integrity.
- Register the acquired artifact.
- Configure and validate it through a supported backend.
- Make it available for selection.

Show progress and recoverable failures. Preserve partial downloads only when their state is explicit and safely resumable. Do not conflate a catalog result with a locally installed model.

## 4. Backend management

Treat backends as first-class managed components:

- Discover installed and available backends.
- Inspect exact version/build and detected features.
- Compare compatibility with the selected model, format, quantization, OS, drivers, and hardware.
- Explain recommendation rationale and alternatives.
- Present installation plan, source, version, dependencies, disk requirements, permissions, and rollback.
- Install side-by-side into Evo-managed storage.
- Verify the installed build.
- Configure for the selected model.
- Run a bounded inference validation.
- Save a reproducible profile.
- Support deliberate update, revalidation, rollback, and retirement.

Never imply an upstream claim is proof that the installed build supports a feature. Keep unknowns visible.

## 5. Settings and configuration

- Make Settings the control center for Evo, not an isolated technical afterthought.
- Organize settings by user goal and subsystem, not by internal source-file structure.
- Provide search and clear categories.
- Distinguish basic and advanced controls.
- Display effective values and where they came from (global default, project override, profile, workflow).
- Explain whether a change is immediate, applies next turn, requires restart, or triggers revalidation.
- Preserve current value, validation errors, and unsaved changes clearly.
- Never offer a control that is not wired to a real backend capability.

## 6. Memory and continuity

The user should not need to manually curate memory after every conversation.

- Capture useful durable information automatically when confidence and policy permit.
- Keep tentative or ambiguous observations separate from trusted facts.
- Search and retrieve across appropriate global/project/conversation scopes.
- Show why a memory was retrieved and where it came from.
- Allow correction, supersession, archival, and deletion through explicit user controls supported by the data model.
- Keep project-specific knowledge isolated.
- Provide an at-a-glance explanation of what Evo currently understands about a project.
- Reconstruct task/project state when returning after a long break.

## 7. Coding work in chat (2026-12-09 directive; replaces "Activity and background work")

- Chat is the coding surface. File and command work happens through chat tool calls (list/read/write files, run commands), and results, files, and command output return to the conversation with disclosure of what was done.
- There is no Activity tab, in-chat activity panel, or task launcher (removed by `ac3b7cf1`, D-038).
- Commands matching the workspace allowlist (`workspace.allowed_commands`) are auto-approved; per-command interactive approval is the named upgrade path and is not built.
- Interrupt only for a genuine blocker, required approval, or material decision.
- Show honest status: what ran, its real exit code and output, and what failed.

## 8. Hardware and runtime

- Present understandable summaries first: available hardware, current usage, active runtime, and relevant headroom.
- Expose detailed telemetry and estimates on demand.
- Label live observations, stale observations, estimates, and unknown values distinctly.
- Explain resource implications before starting expensive operations.
- Never let a decorative dashboard imply that Evo controls unrelated processes.

## 9. Workflow and orchestration configuration

- Make the current workflow understandable as a sequence/relationship of actual components.
- Allow global and project-specific instructions and configuration.
- Where node-level configuration exists, expose it through an understandable inspector.
- Distinguish configured, available, running, and verified components.
- Prefer an understandable visual representation with a textual/structured alternative.
- Do not build a decorative graph that does not reflect actual execution.

## 10. Global interaction rules

- Prefer inline actions and contextual menus over modal-heavy flows.
- Use dialogs for consequential confirmations and focused multi-step tasks.
- Preserve keyboard accessibility and visible focus.
- Maintain predictable navigation and back behavior.
- Every asynchronous workflow needs progress, completion, and failure states.
- Destructive actions must be explicit and recoverable where possible.
- Never silently change the scope of a conversation or operation.
