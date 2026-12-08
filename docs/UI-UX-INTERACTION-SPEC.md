# Evo — UI/UX Interaction Specification

**Status:** Approved interaction specification; implementation and verification are in progress
**Depends on:** \`docs/PRODUCT-REDESIGN-PLAN.md\`
**Authority:** \`ROADMAP.md\` controls implementation order and acceptance. This document makes the approved vision concrete; it does not authorize implementation or change phase gates.

This specification defines the intended desktop experience at the level needed to begin frontend design and implementation planning. It deliberately avoids prescribing pixel values or a visual theme system before the interaction model is settled.

---

## 1. Experience model

Evo is one assistant, not a set of separate tools that happen to share a window.

The user should be able to:
1. Open or create a conversation.
2. Optionally select a project.
3. Describe what they want in ordinary language.
4. Let Evo reason and perform authorized work.
5. Continue chatting while work happens.
6. Inspect details, answer questions, and approve consequential actions when needed.
7. Receive a result in the same conversation, with evidence and artifacts available there.

The chat is the primary surface. Projects, memory, activity, hardware, experiments, and configuration support that experience; they should not compete with it.

### Navigation hierarchy

**Primary**
- Conversations.
- Projects / active project context.
- New conversation.
- Search.

**Secondary**
- Activity and agents.
- Memory.
- Hardware and runtime.
- Experiments.
- AI configuration and workflows.
- Settings.

Secondary areas should be reachable consistently but should not occupy the same visual priority as the conversation list. A compact navigation rail, a clearly grouped sidebar section, or a secondary menu can provide access. The final visual treatment is a design decision; the hierarchy is not.

## 2. Global application shell

### Desktop layout

The default desktop shell has three conceptual regions:

- **Conversation sidebar:** brand, new conversation, project selector/list, conversation search, conversation history, and secondary navigation.
- **Main surface:** current conversation or the selected secondary workspace.
- **Context header:** current conversation title and scope, with relevant actions and connection/model status kept quiet.

The conversation sidebar remains visible during normal chat use. It may be collapsible to give the conversation more room. Its state should persist locally.

The main surface should use available width sensibly: readable message measure, with room for code, diffs, tables, and expandable evidence. Avoid stretching ordinary prose across an ultrawide display.

### Global header

When a conversation is open, the header should identify:
- Conversation title.
- Global or project context.
- Project name when scoped.
- Optional workspace/checkout context when it materially affects execution.

Model/provider status belongs in a subtle status area or details popover. Raw build hashes and developer diagnostics should not dominate the normal product header; they belong in a diagnostics view.

### Responsive behavior

On narrower windows, the sidebar becomes a compact icon rail. On mobile, project and workspace destination selectors remain available in the top bar. The active conversation remains the focus. Navigation, composer controls, approval actions, and status indicators must remain keyboard-accessible and usable without hover.

## 3. Conversation sidebar

### Top area

- Evo identity.
- Prominent **New chat** action.
- Project selector or project list entry point.
- Conversation search.

New chat should be available from anywhere. Its default behavior is to create a conversation in the currently selected scope; the scope must be visible before the first message is sent.

### Project selection

The project selector should make the current context obvious:
- **Global** means the conversation is not attached to a project.
- A named project means new conversations and work are scoped to that project.
- If a project has multiple execution workspaces, those are a more technical execution detail and should not be confused with project selection.
- Workspace choices must belong to the currently selected project. Keep the workspace selector unavailable until that project's workspace list has loaded; never expose a previous project's workspace options during a switch.

Changing the selected project affects new conversations. It must not silently move the currently open conversation or rewrite its history. If a conversation is open in a different scope, retain its actual scope in the header and make the distinction clear. The chat header identifies the open conversation's actual scope, including Global or the exact execution workspace when applicable; it must not imply that changing the new-conversation destination changes the open conversation. The displayed workspace name must remain accurate when the user changes the destination selector to another project; active-conversation context must not depend on the currently selected project's workspace list. If a selected project or workspace is archived, removed from the active destination list, or otherwise unavailable, reset only the new-conversation destination as appropriate; do not discard an already-open conversation or change its owning scope.

The user can open a project to see its overview and conversations, or start a new conversation directly in that project. Recent task activity in the project overview provides an Inspect action that opens the corresponding run in Agents, scoped to the project and focused on that run. The transition clears the open conversation from the active view while preserving its draft, so the inspection is not presented as belonging to an unrelated conversation.

### Conversation list

The list should:
- Show recent conversations in the active scope.
- Display useful titles and a restrained recency indicator.
- Clearly mark the active conversation.
- Keep the currently open conversation visible and clearly marked even when the new-conversation destination or search results change; distinguish it from the selected destination's history without changing its scope.
- Support search across conversation titles and content.
- Offer rename, archive, and delete through a contextual menu.
- Keep destructive actions visually distinct and confirm irreversible deletion.
- Show a useful empty state with a clear new-chat action.

Conversation list items should not be cluttered with message counts or technical IDs. Project conversations should be discoverable from the project view as well as the main sidebar.

### Conversation actions

- **Rename:** inline or small dialog; no browser prompt.
- **Archive:** removes it from the active list without destroying history. The currently open conversation also exposes an explicit Archive chat action in the header; archiving it closes the active transcript and returns the composer to the selected new-conversation destination. When an archived conversation is opened from the archive list, the header exposes Restore chat; restoring returns it to the active list and makes it writable again.
- **Delete:** explicit confirmation that explains what is removed.
- **Move to project:** explicit action that preserves the conversation and reconciles its relevant knowledge with the destination project.
- **Search:** results identify the conversation and matching context; opening a result restores the original conversation and scope.

Conversation rename and delete dialogs must expose an accessible dialog name and contextual description, move focus into the dialog when opened, contain keyboard focus while open, close on Escape when no mutation is in progress, and restore focus to the control that opened them. If a successful destructive action removes that opener, move focus to the persistent New conversation control instead. Destructive confirmation must remain explicit; keyboard dismissal must never trigger deletion.

## 4. Chat screen

### Empty conversation

The empty state should be welcoming but restrained:
- A short prompt such as “What are we working on?”
- A one-sentence explanation of what Evo can help with.
- The active scope shown near the composer or in the header.
- Optional example prompts only if they are useful and not distracting.

The empty state should not present a dashboard of subsystem metrics.

### Message history

Messages form one continuous chronological transcript.

The transcript can contain:
- User and assistant messages.
- Compact activity summaries.
- Approval requests and clarifying questions.
- File and artifact attachments.
- Inline previews.
- Task completion summaries.
- Links to detailed evidence.

Assistant output should support readable Markdown, code blocks, tables, links, and copy actions. Long technical output should be collapsible or summarized with a way to inspect the full content.

Messages and task events must remain associated with the conversation that initiated them.

### Composer

The composer remains at the bottom of the conversation and is the primary interaction control.

Initial requirements:
- Multiline text input.
- Enter to send; Shift+Enter for newline.
- Clear send and disabled/loading states.
- File attachment affordance when supported by the current input path.
- Keyboard focus after creating a conversation.
- Preserve a draft when navigating away where feasible.
- Keep the draft intact until the chat endpoint accepts the request; a rejected or failed request must not silently discard unsent text.
- Show active project context without requiring the user to repeat it.

Future input types (images, documents, audio, video, structured data) should extend the same composer rather than introduce separate task-launch screens. Unsupported input types must be clearly identified before submission.

### Sending and generation states

The interface distinguishes:
- Ready.
- Sending.
- Waiting for model response.
- Receiving a streamed response.
- Tool/task work in progress.
- Waiting for user input or approval.
- Completed.
- Failed or interrupted.
- Backend unavailable.

Do not use one generic spinner for every state. The user should understand whether Evo is thinking, executing, waiting, or unable to proceed.

A stop/cancel control should be present only when the backend exposes a real, safe cancellation path. Never display a control that cannot actually stop the work.

## 5. Activity inside the conversation

Activity is part of the conversation, not a separate destination the user must visit to understand a task.

### Default presentation

When Evo performs work, show a compact activity row/card in the transcript. The current task-activity disclosure is part of the transcript's scrollable region after the conversation messages, rather than a detached panel below it, so task state remains in the same conversational surface. It should include:
- Short task description.
- Current status.
- A concise progress message when available.
- Elapsed time or last update when useful.
- An expand/collapse affordance.

The compact state should remain unobtrusive while its summary still distinguishes approval required, work in progress, and recent completed/terminal activity. It auto-expands when an approval is pending, but otherwise preserves the user's native disclosure choice across activity refreshes rather than forcing the panel closed. The user can continue sending messages if the active workflow permits it.

### Expanded activity

Expanded details may include:
- Task plan or current step.
- Model/provider/agent roles.
- Tools invoked.
- Files inspected or changed.
- Commands and working directory.
- Approval decisions.
- Test/build checks and results.
- Logs and errors.
- Artifacts and evidence references.
- Cancellation and recovery state.

Show meaningful details progressively. Do not stream raw internal reasoning or expose hidden chain-of-thought. Present observable actions, concise explanations, status, and evidence.

### Questions and approvals

A required question or approval appears inline at the point it becomes relevant.

An approval request must identify:
- The action Evo wants to perform.
- The target files, workspace, or command.
- Why the action is needed.
- The effective scope/policy where relevant.
- What approving or rejecting means.

Actions must be explicit and distinguish approval from denial. If the user rejects an action, the assistant should explain the consequence and offer a safe alternative when possible.

Approval UI must reflect the backend's actual permission boundary; the frontend must never create an illusion of authorization.

### Completion

When a task finishes, the activity card collapses to a concise result:
- Completed, partially completed, failed, or cancelled.
- What changed.
- What checks ran and their actual outcomes.
- What remains unverified or unresolved.
- Links to diff, files, logs, and detailed evidence.

Do not claim a task is verified merely because execution completed.

## 6. Project experience

Projects are persistent contexts and local working environments. The project experience should make starting work easy, not require users to understand internal Registry objects.

### Project list

The project list should show:
- Project name.
- Short description when available.
- Local availability/readiness.
- Recent activity.
- A clear open-project action.
- Create and import actions.

Avoid exposing internal IDs and configuration revision identifiers in ordinary project cards.

### Project overview

Opening a project displays:
- Project identity and description.
- Local repository/path and Git status at an appropriate level.
- A prominent **New conversation** action.
- Recent project conversations.
- Recent tasks and their outcomes.
- Useful project files or living documents.
- A concise project readiness/health state.
- Links to project instructions, memory, and configuration.

The overview should prioritize continuing or starting work. Technical details can be progressively disclosed.

### Project conversations

Project conversations appear in the main conversation list when that project is selected and in the project's own conversation history.

Starting a conversation from a project binds it to that project from creation. The scope is visible in the header and remains consistent throughout the conversation.

A global conversation can be explicitly moved into a project. The user should see the destination and understand that the conversation history is preserved while future context is enriched with project instructions and knowledge.

### Project creation and import

Offer a simple choice:
- Create a new local project.
- Import an existing repository.

Ask only for information needed to proceed. Advanced Git, checkout, configuration, and workspace settings should be available under an advanced section rather than required for the basic flow.

Before import or provisioning, explain what Evo will inspect or create. Preserve existing repository history and data. Never silently reset, replace, or delete a repository.

### Workspace and checkout details

A project may have multiple checkouts or execution workspaces. These are implementation/runtime details, not separate user-facing projects.

Expose them when the user needs to choose or inspect where a task will run. Clearly label the selected checkout/workspace and source revision before consequential work. Keep the default flow simple when there is only one safe, available choice.

## 7. Secondary workspaces

Secondary screens should feel like parts of the same application and retain the same shell, typography, navigation, and context cues.

### Activity / Agents

Purpose: inspect running and historical tasks, plans, approvals, and execution evidence.

Primary actions:
- Open the originating conversation.
- Inspect task details.
- Cancel when supported.
- Resolve pending approvals.
- Inspect diffs, logs, and verification.
- Start a task from a project context, returning the user to chat as the task's primary surface.

This is a supporting view, not the required starting point for ordinary work.

### Memory

Purpose: inspect the knowledge Evo has accumulated and where it came from.

Show global and project scopes distinctly. Present source/provenance, confidence/verification, current/superseded status, and relationships in readable language.

Routine memory synthesis should be automatic. Manual review is for inspection, correction, or genuinely ambiguous conflicts—not a required accept/reject queue for every memory update.

### Hardware and runtime

Purpose: understand available local resources and model/runtime health.

Show current/stale/unavailable states clearly. Explain resource pressure and relevant recommendations. Avoid presenting sample/demo telemetry as live measurements.

### Experiments

Purpose: inspect measured experiments, comparisons, outcomes, and history.

Separate real measurements from sample data and estimates. Connect conclusions to reproducible runs and configurations.

### AI configuration and workflows

Purpose: inspect and change model/provider choices, workflow roles, tool availability, and autonomy/approval settings.

Provide both an understandable summary and an advanced view. Explain the impact of changes. A temporary chat instruction must not silently mutate persistent configuration.

### Settings

Purpose: global preferences, user profile, hardware profile, appearance, privacy, notifications, and application behavior.

Project-specific instructions and overrides should be managed in the project context and clearly distinguished from global defaults.

## 8. Context and scope rules

Scope is a core correctness property and must be visible without becoming a constant technical burden.

- Global conversations have no project association.
- Project conversations retain their project association.
- Selecting another project changes the destination for new conversations, not the scope of an already-open conversation.
- Workspaces/checkouts are selected only when needed to determine where execution happens.
- The active execution target and source revision are visible before consequential operations.
- Conversation history, task records, files, and memory must not leak across project boundaries.
- Moving a conversation is explicit and preserves history.
- Switching scope must not silently discard a draft or alter an existing task.

## 9. Notifications and interruption policy

Default behavior should be quiet:
- Progress is visible in the conversation.
- Completion is available in the originating conversation.
- Only approvals, required questions, serious failures, or user-configured events should interrupt.
- Background notifications and mobile delivery are future capabilities.

The user should be able to continue other conversations while work proceeds, subject to real provider and hardware concurrency limits.

## 10. Visual and interaction language

The approved direction is a polished, calm, professional desktop interface.

- ChatGPT-like familiarity rather than novelty for its own sake.
- Clear hierarchy between conversation, project context, and supporting tools.
- Restrained status colors used consistently for running, waiting, success, warning, and failure.
- Readable prose and code.
- Dense technical evidence hidden until requested.
- Consistent buttons, menus, dialogs, panels, and empty states.
- Keyboard access and visible focus.
- No critical action available only through hover.
- On narrow screens, the navigation drawer must expose the same conversation history, project/workspace destination controls, and secondary destinations as the desktop sidebar. It must have a labelled navigation landmark, an accessible toggle, an accessible dismissal path, and must not permanently hide unselected navigation destinations. Keep the toggle reachable while open and respect reduced-motion preferences.
- Responsive behavior without sacrificing the desktop-first workflow.

The exact palette, typography, icon set, spacing scale, and animation rules belong in a later visual design system and should be decided together rather than scattered through feature implementation.

## 11. Current implementation observations

The current desktop frontend already contains a chat view, conversation history, project/workspace scope controls, project management, and separate Memory, Agents, Hardware, Experiments, Configurations, and Workspaces screens.

The current interaction flow still differs from the approved target in several important ways:

- Projects and conversations are separate destinations rather than a unified project-aware conversation experience.
- Project/workspace scope is selected in the sidebar above conversation history; the main header identifies the active project context.
- The Projects screen's primary action creates a project-scoped conversation and opens it in Chat.
- Direct coding-agent runs can now receive the active conversation ID. The backend validates that the conversation belongs to the selected project and parent workspace scope, persists the association in run metadata, and revalidates it in the worker before reusing the conversation. This keeps task messages in the originating conversation, including when execution uses an isolated child workspace.
- A project-scoped active conversation exposes a Start coding task action in the composer footer; it opens Agents without losing the active conversation.
- The Agents launch screen passes the active conversation to direct coding runs and plan-first proposals. Approved plan executions retain that association through the run.
- Chat now shows a compact, collapsible task-activity section for direct and plan-execution runs associated with the active conversation. It refreshes periodically while that conversation is open and links to the detailed Agents view. Pending tool approvals for those linked runs are now shown inline with the requested tool and arguments, and require an explicit Approve or Deny action. The activity section automatically opens and changes its summary while an approval is pending. The existing scope-validated approval endpoint remains authoritative; after a decision, the inline prompt is dismissed while the worker resolves it. Recent task lifecycle events and recorded tool actions are available in separate compact, per-run disclosures. Lifecycle rows show a concise human-readable summary first, with raw event payloads available only when expanded; full event inputs, plan events, and task review remain in Agents rather than being duplicated in Chat. The Inspect action opens the exact run in Agents, including isolated child-workspace runs, while keeping the run's parent project scope visible.
- The sidebar now prioritizes New conversation, project/workspace context, and conversation history; secondary tools sit below the history, while project management is reachable from the project selector. Chat and Projects are no longer duplicated as tool-navigation entries. On narrow screens, this same navigation is exposed through a dismissible drawer with focus transfer and Escape support.
- The project overview summarizes registered checkout-directory availability (available, missing, unavailable, or unknown) without claiming that a checkout is executable. The registered-checkout inventory can be searched by path, branch/ref, or known commit; filters separate all, available, and attention-needed entries; results sort by path; and each row offers copy-path, edit, refresh, and unregister actions with item-specific accessible names. Unknown availability remains in the attention-needed filter. The overview also aggregates recent conversations and task activity across the project and its registered workspace scopes, with a direct Continue action that restores the conversation’s exact scope. When project-wide queries also return workspace-scoped records, the record’s own workspace ID takes precedence over the query scope; deduplication must not relabel a workspace record as project-wide. Workspace names are resolved from the project’s workspace registry, with an explicit workspace-scoped fallback when a name is unavailable. Conversation rows identify their owning project/workspace scope. Task rows identify the parent project/workspace scope associated with the run; this is not presented as the isolated child execution directory when a task uses one. If a workspace name is unavailable, the row still identifies itself as workspace-scoped rather than incorrectly calling it project-wide. The activity panel exposes an explicit refresh action and announces its loading state. Continue and Inspect actions have item-specific accessible names. Conversation history remains available even if task-activity retrieval fails. Continuing a listed conversation restores its project scope and opens the existing transcript in Chat; starting a new conversation remains a separate explicit action.
- The project registry list can be searched by project name, description, or type; matching projects are shown in stable alphabetical order without changing their active/archived status. The registered-checkout inventory has its own search and availability filters. The sidebar project/workspace selector sets the destination for the next conversation. Changing it does not discard or re-scope the conversation currently open; an open conversation retains its owning project/workspace scope for transcript loading, chat turns, task activity, and approvals. Conversation list entries and creation responses expose their owning scope so the client can restore it exactly when opened.
- The active conversation keeps a readable project name in its scope label even if that project later disappears from the active-project selector (for example, after archival). Opening a conversation from the archived-project overview also supplies its project name to the chat shell; cached names are retained for the lifetime of the frontend session.
- Agents and Memory inspection follow the open conversation’s actual project/workspace scope while a conversation is active. The selected destination for new conversations is used when no conversation is open, preventing a destination change from silently redirecting project memory inspection.
- Conversation rename/delete now use an in-app dialog with explicit destructive-action language; the remaining sidebar/project unification and visual hierarchy work is still pending.
- Composer drafts are retained per conversation while navigating between conversations and secondary workspaces, and persist locally across desktop restarts. Unsent drafts in an empty chat are scoped to the selected new-conversation destination; changing that destination restores its own draft without disturbing an open conversation's draft. Storage is bounded by age, entry count, and text size, remains local to the desktop browser profile, and is not separately encrypted or synchronized.
- The composer currently reports that generation cannot be stopped from the desktop client.
- Conversation rows show relative update recency without cluttering the list with message counts or technical IDs. Rename, delete, archive, and restore controls have explicit accessible names; the rename affordance uses a pencil icon, and row actions remain visible with usable touch targets on devices without hover. The currently open conversation is exposed with `aria-current="page"`, and empty-history states are announced as status messages.
- Conversation archive and restore are implemented as reversible, scope-aware actions. Permanent deletion remains separately confirmed and destructive.
- On narrow screens, the sidebar becomes an accessible navigation drawer. The top-bar toggle opens the full conversation history, project/workspace destination controls, and every secondary workspace; selecting a destination or conversation closes it, and Escape or the backdrop dismisses it. Compact scope selectors remain available in the top bar.
- Build metadata is omitted from normal chat chrome and remains available in the connection-status tooltip.
- The chat header identifies the actual open conversation by title (or “New conversation” before one exists), independently of the selected destination for future conversations. Secondary workspace navigation exposes its current destination with `aria-current="page"` semantics; the visible CURRENT marker remains a visual supplement rather than the only selected-state signal.

These are observations of the current frontend, not criticism of the underlying backend. Existing APIs and safety boundaries should be reused where sound.

## 12. Recommended design and implementation order

This is a proposed decomposition of the UX milestone, not a replacement roadmap or new phase sequence.

1. **Application shell and navigation:** establish the sidebar hierarchy, project selector, conversation list, responsive behavior, and consistent header.
2. **Conversation-first project flow:** create/open global and project conversations; make project context clear; ensure project task launch opens or creates a conversation.
3. **Conversation activity model:** represent task progress, approvals, questions, cancellation, completion, and evidence in the transcript using real backend state.
4. **Project overview and onboarding:** make create/import simple; show readiness, recent conversations, and clear next actions.
5. **Secondary workspace integration:** unify Agents/Activity, Memory, Hardware, Experiments, Configurations, and Workspaces under the shared shell.
6. **Interaction polish and validation:** keyboard/accessibility, empty/loading/error/offline states, responsive behavior, visual consistency, frontend/integration tests, and user review.

Do not begin by rewriting all secondary screens. The highest-value vertical slice is: select project → create/open conversation → send request → observe task activity → approve/reject when needed → inspect result and evidence in that same conversation.

## 13. Open design decisions intentionally deferred

These are not blockers to the interaction model and should not trigger additional discovery before a first implementation proposal:

- Exact sidebar collapse behavior and visual proportions.
- Exact theme palette, typography, iconography, and motion.
- Whether project overview opens as a full page or a contextual panel.
- Fine-grained sorting/grouping controls for conversations.
- Exact presentation of multiple simultaneous task cards.
- Drag-and-drop editing of the Cyberdeck visualization.
- Voice and mobile interaction details.

Choose sensible, accessible defaults during visual design. Revisit only when implementation evidence shows a real usability issue.


## Long conversation transcript pagination

Opening a conversation initially loads its newest 100 user and assistant messages. When older messages exist, a **Load earlier messages** control retrieves the preceding page and prepends it to the transcript. The existing transcript remains in place and automatic scrolling to the newest message is suppressed for that prepend. Message pagination is scoped to the conversation's owning project/workspace, counts only user-visible user/assistant messages (not hidden system or tool records), is ordered chronologically for display, and is bounded by the API. New conversations and scope changes reset the older-message state. The transcript must never silently imply that the initially loaded page is the complete history.

## Conversation history pagination

Global and project-scoped conversation creation share one single-flight guard, preventing overlapping create requests. Starting creation invalidates pending transcript loads; if the user navigates to another conversation or destination before the create request completes, the late response cannot steal the active view. The new record remains in its original destination history, and composer/send controls stay unavailable while creation is pending.

Active and archived conversation history load the newest 100 matching records first. A **Load older conversations** control retrieves the next page without replacing the visible list. Search, archive mode, or destination-scope changes start a fresh first page. In-flight pagination is invalidated immediately when search, archive mode, or destination scope changes, so late responses cannot append records from the previous view or clear the loading state of a newer request. Stale pagination failures are ignored rather than surfacing errors in a different conversation or filter. The history container exposes a named region and busy state, and pagination status changes are announced politely to assistive technology. Pagination applies after scope, archive-state, and search filters, and the API clamps offsets to a safe non-negative range. The open conversation remains pinned separately when it is outside the loaded page, so pagination does not change which conversation is active.

## Conversation search responsiveness

Conversation-history search waits briefly after typing before requesting results, avoiding a request for every keystroke. Search splits input into terms and returns conversations containing every term across the title or message history, rather than requiring the full input to appear as one exact phrase. A changed search or destination immediately invalidates older in-flight list requests so stale results cannot replace the new scope's results during the debounce interval. The history region exposes its loading state, retains existing results while refreshing, and offers a direct clear-search action. Health polling is independent of conversation search; returning to the application refreshes both health and the current conversation list.

## Project registry search

The project registry supports case-insensitive, multi-term search across project names, descriptions, and project types. Checkout search covers canonical paths, branches/refs, and known commit identifiers; every entered term must match somewhere in the searchable record, so users can combine terms without needing an exact phrase. These are local in-memory filters, so results update immediately rather than adding network-style debounce latency. Search can be cleared directly, and project/checkout filters expose their selected state to assistive technology. Both lists announce visible-versus-total result counts. Loading, genuinely empty registries, and filtered no-match states are distinct status announcements; checkout messaging also distinguishes a search miss from a filter with no matching records. Search inputs identify the result region they control.

## Workspace registry search

The workspace registry supports immediate, case-insensitive multi-term search across workspace names, descriptions, project and configuration names/IDs, pinned revision IDs, and checkout IDs. Every term must match somewhere in the same workspace record. Active and archived filters expose their selected state to assistive technology; the search field identifies its result region, and clearing the query is a direct action. Loading, genuinely empty registries, and filtered no-match states are announced distinctly, with visible-versus-total counts.

## Draft persistence

Unsent composer drafts persist locally across desktop restarts. Drafts are separated by conversation or by the selected new-conversation destination, restored when that context is reopened, and removed when sent or when their conversation is permanently deleted. Archived conversations retain their drafts so they can be restored with the conversation. Storage is local to the desktop browser profile and is not synchronized; it is not encrypted separately from the application profile. To limit stale or excessive data, drafts expire after 30 days without an update, with limits of 100 entries, 100,000 characters per draft, and 1 MB of aggregate draft text. If local storage is unavailable or full, drafts continue to work in memory for the current session.

## Conversation export

An open conversation can be exported as a Markdown file from the chat header. Export retrieves the full user/assistant transcript in bounded pages, preserves chronological order and message timestamps, and includes the conversation title, scope, export time, and message count. The export is read-only and does not change or archive the source conversation. If the conversation changes while export is in progress, the client stops requesting further pages and refuses to download a potentially inconsistent snapshot. Invalid or missing message timestamps are labelled as unavailable rather than breaking the export. Exports beyond the API's bounded offset range fail explicitly rather than silently truncating.

## Conversation archive lifecycle

Conversation history has separate active and archived views. Archiving removes a conversation from the normal history list without deleting its record, messages, or associated provenance. The archived view is scoped to the same global, project, or execution-workspace destination as active history and supports restoring a conversation to active history. Search applies within the selected view. Archive and restore are explicit, reversible actions; permanent deletion remains a separate destructive action with its existing confirmation dialog. A conversation currently open in the chat is not offered for archiving, preventing the visible working context from disappearing underneath the user. Defensive client cleanup also keeps active conversation references, transcript loading, and the composer destination coherent if an open conversation is archived through another path. The backend rejects archive requests while a conversation has an active turn and enforces the conversation's owning scope.

## Conversation-native coding task launch

A project detail view offers a direct New coding task action for active projects. It creates a project conversation and opens the task launcher there, so the task has a durable conversational home from the outset. An existing project conversation can also launch a coding task without navigating away from the transcript. The inline launcher resolves executable workspaces from the active project registry, requiring an active project, active workspace, active configuration whose current revision matches the workspace association, and available registered checkout. A workspace tied to a stale configuration revision is not offered as executable and receives a specific corrective explanation. A conversation already scoped to an execution workspace is restricted to that workspace; a project-wide conversation can select among the project's eligible workspaces. Each selectable workspace identifies its associated configuration by name alongside the checkout path, making the execution context visible before launch. The launch request is attached to the current conversation and uses the existing agent API, dispatch authorization, isolated-worktree option, and per-action approval boundaries. After launch, the launcher closes and the conversation's task activity refreshes so progress, approvals, and cancellation remain available in the same conversation. Runs backed by isolated task workspaces also load a validated review summary inline, including changed files, source/current revision identity, write-history counts, verification summary, and an expandable bounded patch; detailed lifecycle inspection remains available separately. Verification evidence can be expanded to inspect command invocations, exit codes, elapsed time, working directory and source revision, captured stdout/stderr with truncation markers, execution errors, recorded artifacts, and bounded file-write history with before/after content hashes and recorded failure codes. All command invocations across task review, plan verification, and execution-detail views display the recorded argv as a JSON array so argument boundaries and empty arguments remain unambiguous; a space-joined display must not be presented as the exact invocation. Coverage distinguishes recorded checks from unrecorded configured commands, unmatched/invalid checks, denied/error/timed-out checks, and stable versus changed or unavailable workspace snapshots; omitted execution records are disclosed. This is evidence display, not a claim that an unrecorded check passed. When only some execution records include verification summaries, the collapsed review summary identifies records whose check outcomes are unavailable rather than silently treating missing evidence as zero. Task activity displays the run's completion summary and start/finish timestamps. Review presentation waits for the isolated workspace operation to complete and polls its lifecycle rather than treating an expected in-progress response as a permanent review failure. Lifecycle polling pauses while a status or review refresh is in flight, preventing a slow request from overlapping subsequent timer requests. Failed or recovery-required workspace operations remain explicit. Polling stops once the workspace operation reaches a terminal state; if the completed operation's review artifact cannot be retrieved, the user can retry explicitly instead of leaving an indefinite background polling loop. Recovery-required operations surface their recorded recovery guidance, whether the destination currently exists as a directory or symbolic link, and whether an error was recorded. These are read-only filesystem observations; the interface does not attempt cleanup or recovery. If an operation is recorded completed but its review artifact cannot be loaded, the panel distinguishes successful workspace creation from unavailable review evidence and shows the same read-only destination observations with an explicit refresh action. Failed operations also expose the recorded destination observation and whether an error was recorded, advising inspection before retry without inferring that cleanup or retry is safe. Review disclosures use readable text sizing, visible keyboard focus, and full-width refresh controls on narrow screens; refresh controls disable while a request is in flight to avoid duplicate manual requests; if a manual refresh fails after evidence was previously loaded, the earlier snapshot remains visible but is explicitly labeled stale in both the collapsed summary and expanded review; long file paths and evidence details wrap rather than forcing horizontal overflow. Review presentation surfaces unstable snapshots, excluded or unreadable paths, incomplete/truncated patches, and verification evidence gaps; it must never imply that a bounded or incomplete patch is a complete review. The compact changed-file list shows the first twelve paths and offers an explicit disclosure for any additional paths present in the response; server-omitted paths are reported separately. Changed-file, file-write, command-execution, and artifact collections expose labelled list semantics to assistive technology; each verification record is identified by its execution kind. If no eligible workspace exists, the launcher explains the prerequisite and links directly to workspace management rather than offering an unsafe path-based fallback. If registry loading fails, it distinguishes unknown readiness from an empty registry, clears any stale workspace choices, and offers a retry action.


## Conversation task progress history

The conversation activity panel presents the latest eight background lifecycle events and recorded tool actions in chronological order, sorting each stream by event timestamp and using the event ID as a deterministic tie-breaker. The backend supplies the newest bounded window of up to 300 lifecycle events rather than the oldest page, and reports how many earlier events fall outside that response limit. When older events or actions exist, each disclosure explicitly states how many older entries are available and provides a nested expansion to inspect them; the latest eight remain visible by default. Event summaries prioritize concise human-readable message, title, step, stage, description, and outcome fields, with a bounded summary length; the complete payload remains available in the per-event disclosure. Event timestamps retain machine-readable date-time values for assistive technology and browser tooling. The activity panel labels any events omitted by the 300-event detail response limit separately from the locally collapsed older entries. This is a bounded presentation of the backend event history, not a change to event retention or execution state.


## Project coding-task readiness

The active project overview explains the known prerequisites before a user launches a coding task and politely announces asynchronous readiness updates to assistive technology. A project with no registered checkout offers a direct Register existing checkout action and clarifies that registration does not create or modify the directory. If registered checkouts exist but none is confirmed available, the overview recommends refreshing availability or registering another directory. When at least one checkout is confirmed available, it still states that an active workspace and configuration are also required and that the task launcher validates the complete prerequisite set. Archived projects do not show active task-readiness guidance. These messages report only facts known to the project overview; checkout availability alone is not presented as proof that task launch is ready. The overview also reports active registered execution workspaces, active configurations, and confirmed workspace/configuration links, counting a link only when both the configuration identity and its current revision match the workspace association. It provides direct Manage workspaces and Manage configurations actions when prerequisites are absent, distinguishing a missing active-configuration association from a workspace associated with an active configuration's stale revision. If either inventory could not be loaded, the overview says readiness is unknown rather than presenting a failed lookup as zero records. It explicitly notes that the task launcher remains authoritative for checkout availability and full scope readiness.


## Terminal task outcomes in conversation activity

Conversation activity distinguishes the four terminal background-task outcomes: completed, failed, cancelled, and interrupted. The status label remains the authoritative recorded state. A concise outcome explanation accompanies recognized terminal states; failed outcomes direct the user to execution evidence, while interrupted outcomes advise reviewing lifecycle and execution evidence before retrying. The UI does not infer a cause for failure or interruption and does not promise automatic resumption. Unknown or non-terminal statuses retain their raw status presentation without a fabricated outcome explanation. The status label is also exposed with an explicit accessible name.


## Returning from project task activity to conversation

When a recent project task is linked to a conversation that is also present in the project activity list, its primary navigation action returns directly to that conversation instead of diverting the user into the Agents workspace. Tasks without a currently available matching conversation retain the Inspect action as a fallback. Project task rows show the recorded start and finish timestamps when available and expose the recorded run summary without inferring a result from timestamps or status alone. Their lifecycle status uses the same human-readable labels as chat and Agents, with an accessible name that identifies it as task status. The Agents execution-detail view also provides an explicit Open originating conversation action when the selected run carries a project-scoped conversation association. The client resolves the conversation, including archived conversations, across the project's registered workspace scopes and opens it using its actual project/workspace identity; it must not guess a scope or open a similarly named conversation. If the associated conversation cannot be found, the user remains in task inspection and receives an actionable error rather than being redirected to an unrelated chat.


## Specific task-launch prerequisite guidance

When no executable workspace is available, the conversation task launcher identifies the first actionable blocker from the registry evidence it loaded: inactive project, no active project workspace, no active configuration, no workspace linked to an active configuration's current revision (distinguishing a stale revision association), conversation/workspace scope mismatch, missing checkout association, or checkout availability not confirmed. It retains a direct route to workspace management. It does not imply that a workspace is executable merely because its registry record is active, and it does not bypass existing project/workspace/configuration/checkout admission checks.


Conversation activity uses concise human-readable labels for queued, running, approval-waiting, cancellation-requested, and terminal states. Unknown backend statuses remain visible as their raw underscore-separated value rather than being mapped to an invented state. The Agents run list and execution-detail view use the same human-readable lifecycle language and expose the effective task status with an accessible label. A collapsed task-workspace review summary includes recorded passed and failed counts, additional denied/invalid/error/timeout evidence flags, and not-run/unrecorded outcomes when available; these are presented as separate evidence signals rather than a deduplicated total. If execution or check outcomes are absent, it says so explicitly rather than implying that verification passed.


## Safe editing of bounded task-file previews

Task-workspace file inspection is bounded by the API response limit. When a file response is marked truncated, the displayed text is an incomplete preview, not the complete file. The editor must present an explicit warning, remain read-only, and disable the apply action. The save handler independently rejects truncated content even if invoked outside the visible control. This prevents a partial preview from replacing the full file. Compare-and-swap content hashes continue to protect writes against concurrent changes for complete previews. Supporting larger-file editing requires a separate chunked or streaming design; it must not be approximated by silently increasing the current response limit. The response validator accepts both complete and explicitly truncated payloads, checks their UTF-8 byte lengths against the reported file size and preview limit, and requires complete payloads to contain the entire file. Navigating to another directory or file, or reopening the browser, asks for confirmation before discarding an unsaved draft. Creating a new file also asks before replacing the current editor context, so an unsaved draft cannot be discarded by that action. The editor is temporarily disabled while an apply request is in flight, preventing late keystrokes from being silently discarded when the refreshed file is loaded. The write-busy state is owned by the active write request and invalidated when the inspected operation changes, so a delayed completion from an older workspace cannot unlock or overwrite the state of a newer one. File creation, directory/file navigation, and the new-path control are also held while a write or listing request is active, preventing competing actions from producing stale browser state.


## 12. Interactive implementation and Memory information architecture (2026-12-08)

### Implementation medium

This specification is to be implemented in the existing React/Vite desktop application as a working product. Figma and screenshots may be used as visual references, but a static design or nonfunctional mockup does not satisfy the mission. Primary navigation, controls, editors, dialogs, search, and save actions must have meaningful behavior connected to real supported API contracts. Unsupported backend behavior must be identified honestly rather than simulated as successful. Browser-level interaction is required for validation.

Preserve the existing conversation interface and sidebar as the starting point. Redesign the non-conversation workspaces cohesively; do not replace the conversation-first operating model with a dashboard-first layout.

### Memory's three-level navigation

The Memory workspace uses the user-approved hierarchy:

1. **Memory universe:** compact collections/topic clusters, counts, scope, and high-level signals. Never render the entire memory database as individual graph nodes.
2. **Topic exploration:** open a collection to inspect its subtopics and grouped memories, with search/filter and clear navigation back to the universe.
3. **Individual memory:** inspect and edit a record, including content, global/project scope, source conversation or artifact, timestamps, provenance, confidence/verification, freshness/current status, and relationships. Expose only mutations supported by the backend, and make their effects clear.

The experience must scale to hundreds or thousands of records using aggregation, progressive disclosure, pagination/virtualization where appropriate, and search. A graph may supplement navigation or show selected relationships, but it is not the source of truth or primary database view. Preserve SQLite ownership and existing provenance/supersession/contradiction history. Automatic extraction and organization are desired product behavior, but do not claim unimplemented semantic clustering, consolidation, or conflict resolution is already available.

For complete workspace requirements and functional acceptance criteria, see `docs/autonomous-ui-rework/10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md`.
