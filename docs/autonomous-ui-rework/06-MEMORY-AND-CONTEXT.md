# Memory and Context Experience

## Product objective

Make Evo feel continuous across conversations and projects without requiring the model to reread enormous transcripts. Use the context window for current reasoning; use durable memory and retrieval to bring the right prior knowledge into that window.

A 256K context window should be treated as ample working space, not as the memory architecture. Larger context alone does not solve relevance, stale information, contradictions, project boundaries, or continuity after long breaks.

## Memory layers

The long-term product design should distinguish:

1. **Stable user memory:** durable preferences, working style, constraints, and recurring goals relevant across conversations.
2. **Project knowledge:** architecture, goals, requirements, decisions, conventions, current state, and known risks for one project.
3. **Conversation/task working state:** current objective, recent actions, open questions, next steps, and temporary details.
4. **Reference knowledge:** durable research, files, code maps, and external sources with provenance.
5. **Operational/evidence records:** tool actions, test results, deployments, model/backend identities, and measured outcomes.

Do not collapse these into one undifferentiated vector store or one giant system prompt.

## Capture and reconciliation

- Automatically identify potentially useful durable knowledge.
- Separate tentative observations from trusted records.
- Preserve source, timestamp, confidence, scope, and evidence.
- Merge duplicates carefully; do not erase meaningful distinctions.
- Represent supersession and contradiction explicitly.
- Prefer updating a canonical project state over repeatedly appending stale summaries.
- Allow explicit user corrections to take precedence over inferred observations.
- Avoid capturing secrets or sensitive data unnecessarily.

## Retrieval

Use complementary retrieval methods appropriate to the query:
- Exact identifiers and lexical search.
- Semantic retrieval.
- Structured filters for project, time, type, confidence, and status.
- Relationship/graph traversal where useful.
- Recency and task relevance.
- Source expansion when a summary is insufficient.

Retrieval should be query-aware and scope-aware. A project conversation must not accidentally retrieve another project's private working context. Global memory may be used when appropriate, but project-specific information remains scoped.

## Context assembly

Before a turn, assemble a compact, relevant context packet containing:
- Current task and conversation state.
- Relevant stable user preferences.
- Relevant project instructions and canonical project state.
- Decisions and constraints connected to the task.
- Relevant memories and source references.
- Recent conversation turns needed for local coherence.
- Unresolved contradictions or uncertainty.

Use token budgeting and priority tiers. Prefer concise canonical summaries with links to source records over transcript stuffing. Retain enough source detail to expand a claim when needed.

## User experience

The memory interface should not force routine manual curation. It should let users:
- Understand what Evo remembers at global and project scope.
- Search and inspect records.
- See sources and why an item was retrieved.
- Correct, supersede, archive, or remove records through supported operations.
- Inspect project state and decisions.
- Understand when memory retrieval failed or returned uncertain results.

In chat, memory activity should be unobtrusive. Provide an explanation or inspection affordance when it materially affects an answer.

## Reliability requirements

- Never present a retrieved memory as verified fact solely because it was retrieved.
- Keep confidence and verification status distinct.
- Detect stale or conflicting records and avoid silently choosing one when ambiguity matters.
- Measure retrieval precision, recall, contradiction handling, stale-fact behavior, and cross-project isolation.
- Evaluate at increasing archive sizes and on realistic held-out queries.
- Do not claim that memory eliminates context limits or achieves near-perfect recall without evidence.
- Preserve SQLite and the existing memory subsystem as the current durable source of truth unless a reviewed architecture decision changes that.
