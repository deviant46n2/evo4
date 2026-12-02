# Ideas Scratchpad

**Status:** Informal discussion space — not an approved plan  
**Purpose:** Capture and explore possible Evo product, architecture, UX, and research ideas without interrupting or silently changing the active development roadmap.

## How to use this document

This scratchpad is a place to think out loud. Ideas may be incomplete, speculative, overlapping, impractical, or eventually rejected. Recording an idea here does not mean Evo has committed to building it.

The scratchpad is deliberately separate from:

- **ROADMAP.md:** the current development direction, priorities, sequencing, and committed work.
- **Architecture and subsystem specifications:** decisions and contracts that have been reviewed and accepted.
- **Implementation tasks:** work that has been explicitly authorized and scoped.

### Discussion principles

1. Capture ideas before trying to turn them into implementation plans.
2. Explore the problem, intended value, alternatives, dependencies, risks, and open questions.
3. Challenge assumptions, including the user's and the technical lead's. Do not treat enthusiasm or repetition as evidence.
4. Prefer combining, refining, deferring, or rejecting ideas over accumulating features for their own sake.
5. Do not change the roadmap, specifications, or implementation scope merely because an idea is discussed here.
6. Keep entries concise enough to scan, but preserve the reasoning and unresolved questions that matter.
7. Ideas can be promoted only after an explicit discussion and decision. Promotion should include the appropriate roadmap/specification update; this scratchpad entry alone grants no implementation authorization.

## Idea lifecycle

Use lightweight labels rather than formal phase numbers:

- **Exploring** — actively discussing the problem and possible approaches.
- **Promising** — appears worth further investigation, but is not approved.
- **Deferred** — potentially useful, but timing, dependencies, or evidence are not right.
- **Rejected** — considered and intentionally not pursued; retain a short rationale.
- **Promoted** — explicitly accepted and transferred into the appropriate roadmap or specification.

These labels describe discussion status only. They do not represent implementation status.

---

## Ideas

### 1. Hierarchical, editable instruction documents for AI orchestration nodes

**Status:** Exploring  
**Origin:** Conversation, 2026-12-02  
**Area:** Orchestration, agent configuration, visual workflow editor

**Initial concept**

In Evo's visual orchestration layout, AI nodes could each have an inline-editable, Markdown-based instruction document in the style of `AGENTS.md` / `agent.md`. The document would define the node's role and how it should perform its work, and could be opened and edited directly from the node rather than through a separate configuration workflow.

The broader possibility is a hierarchy of instruction scopes:

- **Global instructions:** user-wide operating preferences and constraints.
- **Project instructions:** project goals, context, conventions, and constraints.
- **Node instructions:** the particular AI node's identity, purpose, behavior, and expected contribution.

A node could receive applicable global and project instructions plus its own instructions, without copying all inherited text into every node.

**Potential value**

- Makes each AI node's purpose and behavior visible and understandable.
- Makes workflows easier to inspect, configure, reproduce, and discuss.
- Allows specialized roles without hard-coding every behavior into application logic.
- Creates a natural foundation for conversational configuration, where Evo can propose an instruction change for user review.
- Markdown files are human-readable, editable, diffable, and potentially portable beyond Evo.

**Important design questions and risks**

- How should instruction inheritance, precedence, and explicit overrides work?
- How can the UI show the effective instructions and their provenance?
- How are instruction versions pinned to a workflow execution so edits cannot silently alter an in-flight run?
- How are instructions kept separate from enforceable permissions? Instructions must never grant tools, access, or authority by themselves.
- Which concerns belong in natural-language instructions versus typed configuration, schemas, or deterministic policy?
- Should instructions be stored as ordinary repository/project files, in Evo's database, or through a hybrid model?
- How should secrets, untrusted input, prompt injection, and conflicting instructions be handled?
- Should non-AI nodes have related configuration contracts, or is this specifically an AI-node concept?
- How should templates, duplication, inheritance across subflows, and version history work?

**Current assessment**

This is a promising direction for making orchestration inspectable and user-governed, but the right data model and execution semantics are not established. It should be evaluated against Evo's existing node, workflow, configuration, and execution contracts before any implementation is proposed.

**Decision:** No implementation or roadmap change authorized. Continue discussion here.
