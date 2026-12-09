# Evo — UI/UX Design Brief

**Status:** Approved product vision. The ui-recovery line (2026-12-08/09) implemented and user-reviewed violet accents, project delete, the three-level Memory explorer, Models browser/console, and the model-connections dropdown; the 2026-12-09 directive established chat as the coding surface and removed the Activity tab.
**Purpose:** Define Evo's intended user experience, interaction model, and product behavior.
**Detailed interaction design:** See `docs/UI-UX-INTERACTION-SPEC.md` for screen-by-screen behavior and the recommended UX implementation slice.

**Authority:** ROADMAP.md remains the sole authority for implementation sequence, priorities, dependencies, and acceptance gates. docs/ARCHITECTURE.md remains authoritative for system architecture and technical boundaries.

This document records the approved product direction. It distinguishes the intended experience from capabilities that exist today and from future ambitions. Approval of this vision does not imply that the redesign has been implemented or accepted.

---

## 1. Product vision

Evo should feel like one capable, continuous AI assistant with access to the user's local computer, projects, tools, models, and persistent knowledge.

The primary experience is conversational, familiar, and approachable: a conversation sidebar, a central chat window, and clear project selection. The user should be able to work naturally with Evo without needing to understand its internal subsystems.

The deeper product idea is that Evo becomes an environment in which capable AI models can reason, while Evo provides the infrastructure and local capabilities needed to act.

### The central operating model

Initially, a capable reasoning model directs the work:

- The model understands the user's intent, reasons about the problem, plans, writes code, researches, and makes technical decisions.
- Evo provides local execution: repository access, files, terminal, Git, tests, builds, hardware information, and other tools.
- Evo carries out authorized operations and returns results, observations, and evidence to the reasoning model.
- The user remains in control of goals, permissions, important decisions, and acceptance.

Over time, Evo should become an intelligent coordinator in its own right: understanding tasks, selecting models and tools, assigning work, managing execution, evaluating results, and learning which approaches work best.

These are two stages of one product direction, not competing architectures.

**Models, providers, tools, workflows, memory, projects, and the interface must remain replaceable and independent.** Evo must not become permanently dependent on one model, provider, agent framework, or execution arrangement.

The immediate objective is a useful personal assistant and development environment, not autonomous self-modification or an elaborate multi-agent research platform.

## 2. Core product principles

1. **Conversation first.** Chat is the primary way to interact with Evo.
2. **Automatic by default.** Evo should handle routine context, memory, organization, and workflow decisions without requiring manual administration.
3. **Transparent but unobtrusive.** Users can see what Evo is doing without being forced to watch every operation.
4. **Local-first.** Core usefulness must not depend on paid cloud services.
5. **Model-agnostic.** Models and providers are capabilities that Evo can use, not the foundation of the product.
6. **User control.** Permissions, autonomy, consequential actions, and project boundaries remain under user control.
7. **Evidence over claims.** Evo distinguishes what it knows, what it assumes, what it has done, and what it has verified.
8. **Progressive disclosure.** Simple interactions remain simple; deeper system details are available when wanted.
9. **Continuity.** Conversations, projects, memory, tasks, and artifacts build on previous work.
10. **Incremental capability.** The design accommodates future capabilities without requiring them in the initial product.

## 3. Main interface and navigation

Evo opens directly into a chat-oriented interface.

### Main layout

- A persistent sidebar for conversations, projects, and navigation.
- A central conversation area.
- A unified message composer.
- A clear indication of the current project or global conversation context.
- A compact activity/progress presentation when work is underway.

The interface should feel familiar to someone who has used ChatGPT. Avoid inventing interaction patterns without a meaningful reason.

### Sidebar

The sidebar provides access to:

- Global conversations.
- Projects and their conversations.
- New conversations.
- Search.
- Memory.
- Models.
- Hardware and runtime information.
- Experiments.
- Workspaces.
- Settings and AI configuration.

These sections are windows into Evo's capabilities, not unrelated applications. The conversation remains the primary interaction surface.

### Project navigation

Selecting a project reveals its conversations and project context. Selecting a conversation opens it with the appropriate context.

Switching projects changes the active context for new work; it must not silently move or alter existing conversations.

The user can always start a global conversation independently of a project.

## 4. Conversations and interaction

Conversations are persistent and should behave much like ChatGPT conversations.

Expected capabilities:

- Create new conversations easily.
- Automatically title conversations.
- Search conversation history.
- Rename, archive, and delete conversations.
- Organize conversations by project.
- Move an existing global conversation into a project.
- Return to a previous conversation with its history and context intact.
- Maintain multiple independent active conversations.

A conversation is the continuous record of the work initiated there.

Discussion, task creation, execution, progress, questions, approvals, artifacts, test results, failures, and final outcomes should all remain associated with that conversation.

A task should not force the user into a separate application or disconnected workflow.

### Multiple conversations and concurrent work

Conversations should not block one another. Multiple tasks may proceed concurrently when provider limits, hardware capacity, and execution resources permit.

Each conversation maintains its own immediate context and execution state. Conversations can share appropriate global and project knowledge, but should not automatically delegate work to one another.

Actual concurrency is governed by resource availability and configured limits.

## 5. Activity, progress, and transparency

Evo should make work visible without making it noisy.

The normal experience should be:

- Evo acknowledges the request and begins working.
- A compact activity indicator shows that work is underway.
- The user can continue the conversation or ignore the activity.
- Expanding the activity reveals useful details.
- Questions and required approvals appear inline.
- Completion produces a concise summary with access to detailed evidence.

Since 2026-12-09 this activity is the chat tool transcript itself: Evo's file and command operations appear inline in the conversation as they run.

Expandable activity can show:

- Current task and status.
- Which model, agent, or tool is working.
- Actions being performed.
- Commands executed.
- Files inspected or changed.
- Test and build results.
- Decisions and handoffs.
- Errors and recovery attempts.
- Artifacts and final outputs.

The user should be able to inspect the work without having to supervise every step.

Only genuinely necessary questions, approvals, or important interruptions should demand attention.

## 6. Unified composer and multimodal interaction

The composer should be the common entry point for interacting with Evo.

It should progressively support:

- Text.
- Documents and other files.
- Images and screenshots.
- Code and project artifacts.
- Audio and voice.
- Video.
- Structured data and other supported formats.

The interface should adapt to the capabilities of the selected model or workflow. Evo must never pretend a model can interpret an input format it does not support.

Inputs should be understood in their active context. For example, a screenshot shared in a project conversation should be interpreted with relevant project knowledge when appropriate.

Full multimodal capability can be developed incrementally.

## 7. Projects

Projects are persistent working environments, not merely conversation folders.

A project has:

- A local filesystem directory.
- Its own Git repository.
- Project instructions.
- Project memory and knowledge.
- Conversations.
- Project configuration and workflows.
- Relevant tasks, artifacts, and history.

### Project creation

Project creation should be simple and familiar.

The user can create a new project or import an existing repository. A new project can receive a dedicated directory and Git repository. An imported repository should retain its existing history and structure.

Evo must never silently reset, replace, or delete an existing repository.

### Existing project import

When importing a repository, Evo should inspect available evidence to establish an initial understanding:

- Directory and module structure.
- Languages, frameworks, dependencies, and entry points.
- Documentation, architecture, requirements, and roadmap.
- Git history, branches, commits, and development patterns.
- Tests, CI, build systems, and validation processes.
- Existing conventions, constraints, decisions, and known limitations.
- Unfinished work and potential areas requiring attention.

Evo should synthesize this into useful project knowledge and documentation.

Verified facts must be distinguished from assumptions and unresolved questions. Important conclusions should retain references to their source locations.

Project understanding should continue to evolve as work proceeds.

### Project documentation

Each project should have a useful standard set of design and engineering documents.

Evo should maintain these documents as part of normal work, keeping them aligned with decisions, architecture, requirements, and implementation.

Documentation maintenance should not become a separate chore for the user.

### Adding existing conversations to projects

A conversation can begin globally and later be added to a project.

When this happens, Evo should:

- Preserve the original conversation.
- Associate it with the project.
- Incorporate relevant history into project knowledge.
- Apply project instructions and context going forward.
- Reconcile new knowledge with existing records rather than duplicating everything.

Moving a conversation between projects should similarly update its association and reconcile relevant knowledge with the destination project.

## 8. Instructions, profiles, and workflows

These are separate concepts and should remain understandable.

### Global instructions

Define how Evo should behave across the application.

### Project instructions

Define project-specific goals, conventions, requirements, and behavior. They supplement global instructions.

### User profile

Contains stable information about the user's preferences, goals, and working style.

### Hardware profile

Describes the local machine and its capabilities: CPU, GPU, RAM, storage, operating system, available runtimes, models, and relevant resource constraints.

Both profiles should be inspectable and editable.

### AI workflows

Define how tasks are handled and which models, agents, tools, and execution strategies are used for different responsibilities.

For example, a workflow could use a capable reasoning model for architecture and planning, a local model for routine analysis, a coding agent for implementation, and an independent reviewer for verification.

Workflows should be configurable through conversation and a visual configuration interface. Over time, Evo should be able to select appropriate capabilities based on measured performance and task requirements.

A temporary conversational instruction should not silently rewrite the permanent workflow.

### Autonomy and permissions

Autonomy should be configurable rather than hard-coded into individual workflows.

Settings should eventually cover such things as:

- What Evo may do independently.
- Which operations require approval.
- Git branch, commit, push, and merge permissions.
- Resource and concurrency limits.
- Background execution.
- Interruption and notification preferences.
- Project-specific overrides.

Global defaults should apply unless a project explicitly overrides them. The interface should make inherited and overridden settings clear.

## 9. Memory and persistent knowledge

Memory should make Evo feel continuous and reduce the need for repeated explanations.

The user should not have to manage memory as a separate administrative workflow.

### Automatic memory

Evo should identify and synthesize useful information as conversations happen.

Memory updates should happen naturally, with small, unobtrusive activity events when useful. The user should be able to ignore them or inspect what changed.

### Memory scopes

**Global memory** contains information relevant across the user's work and conversations.

**Project memory** contains the accumulated knowledge of a particular project, synthesized from relevant conversations, tasks, research, and artifacts.

**Conversation context** contains the immediate discussion and working state.

Project memory should be available to other conversations in that project without requiring every historical transcript to be loaded in full.

Relevant general knowledge may inform global memory, while project-specific and sensitive information remains appropriately scoped.

### Memory evolution and provenance

Memory should evolve rather than accumulate contradictory copies.

Records should preserve:

- Source conversation or artifact.
- Timestamp.
- Confidence or verification status.
- Relevant evidence.
- Relationships to other records.
- Whether a record is current, superseded, or contradicted.

When knowledge changes, the previous record should be retained as superseded rather than silently discarded.

Evo should resolve straightforward updates automatically and ask only when an ambiguity materially affects correctness.

### Research and project knowledge

Research should produce persistent, useful documents rather than disappearing into conversation history.

A research task can investigate relevant software, technologies, documentation, implementations, and approaches; compare tradeoffs; and produce recommendations or a plan.

Research documents should distinguish:

- Verified facts.
- Sourced findings.
- Inferences.
- Recommendations.
- Unresolved questions.

Important findings should be incorporated into project memory with provenance.

Automatic research monitoring is a future capability, not an initial requirement.

## 10. Files, documents, and artifacts

Files and artifacts should be accessible directly from conversations.

Examples:

- Documents can have readable previews.
- Code changes can show diffs and summaries.
- Images and media can appear inline.
- Generated files link to their actual project locations.
- Research reports can be opened and revisited.
- Test results and logs can be inspected when needed.

The user should be able to ask Evo to revise an artifact conversationally.

Git history and project records should help preserve and recover earlier versions.

## 11. Failure handling and recovery

Failures should be communicated clearly and honestly.

When something goes wrong, Evo should:

1. Explain what happened in plain language.
2. Distinguish observed facts from hypotheses.
3. Identify the likely cause when evidence supports one.
4. Explain what was and was not changed.
5. Offer practical recovery options.
6. Consider alternative tools, models, or execution strategies.
7. Avoid repeating an unsuccessful approach without learning from it.
8. Preserve useful diagnostic information for inspection.

Failures should be treated as useful evidence, not hidden or disguised.

## 12. Visual configuration and system inspection

The existing Cyberdeck concept can provide a visual representation of Evo's underlying components and relationships.

The interface should make it possible to inspect models, agents, memory systems, tools, workflows, and processes, and understand how they relate.

The visualization must reflect actual configuration and runtime state rather than being a decorative diagram.

The exact interaction model—such as whether users can rearrange components directly through drag-and-drop—can be decided during implementation.

## 13. Future capabilities

The initial desktop product should not be burdened with every long-term ambition. However, its architecture and interaction model should leave room for:

- Voice input and output.
- Secure Android companion application.
- Remote monitoring and control of desktop Evo.
- Notifications and approval handling while away.
- Configurable background tasks and experiments.
- Automatic monitoring and research.
- More advanced model selection and orchestration.
- Multi-user collaboration.
- Backup, restoration, and disaster recovery.
- Greater autonomy and controlled self-development.

These are future capabilities, not prerequisites for the initial redesign.

## 14. Design and quality expectations

The initial interface should be polished, consistent, accessible, and responsive on desktop.

Priorities:

- Clear visual hierarchy.
- Readable typography and code.
- Consistent navigation and interaction patterns.
- Useful loading, empty, error, and offline states.
- Keyboard accessibility.
- Responsive layout.
- Clear project and task context.
- Minimal unnecessary visual noise.

A polished default theme is more important initially than extensive customization.

The interface should feel like a coherent product, not a collection of administrative dashboards.

## 15. Initial product experience: what success looks like

A user opens Evo and sees their conversations and projects.

They open a project and start a conversation. Evo already has access to the project files, instructions, and accumulated knowledge.

The user describes a task naturally.

Evo uses the configured workflow and available models to reason about the task, then carries out authorized local work. Progress is visible but unobtrusive. The user can inspect the activity or ignore it and continue chatting.

Approvals and questions appear in the conversation. Files, diffs, test results, and other artifacts are available inline.

When work finishes, Evo provides a concise summary and links to the evidence.

Relevant decisions and discoveries are incorporated into project memory and documentation automatically.

The user can return later, open the same conversation, and continue without reconstructing the history.

**The defining experience is simple: talk to Evo, let it do the work, and retain the ability to understand and control what happens.**


## 16. Interactive implementation target (2026-12-08)

The approved redesign is to be delivered as a **working, interactive version of the existing Evo React/Vite desktop application**. A static Figma file, screenshot set, or nonfunctional mockup is not an acceptable implementation outcome. The user expects to navigate and use the screens, test controls, inspect and edit memory, and refine the design through hands-on browser feedback.

Preserve the existing conversation interface and sidebar as the baseline. Focus the substantial redesign on the supporting workspaces, making Overview, Memory, Orchestration, Models, Hardware, and Settings feel like one coherent application. Conversation remains the primary control surface; do not turn Evo into a dashboard collection or introduce a separate task-launch product surface without a demonstrated need.

The user explicitly approved a three-level Memory explorer: **memory universe → topic exploration → individual memory inspection/editing**. Collections and topic aggregation are the scalable overview; do not render every memory as a graph node. Individual records must expose scope, content, provenance/source, timestamps, confidence/verification, freshness/status, and relationships, with supported correction/edit/archive/supersession actions.

Figma may be used for optional visual exploration. The current Figma file is only an early reconstruction of one Memory screen, not the canonical design, complete prototype, or implementation target. MagicPath availability is not a prerequisite. The running Evo application is the primary design-review surface.

See `docs/autonomous-ui-rework/10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md` for the screen-level product requirements, interaction expectations, and functional acceptance criteria.
