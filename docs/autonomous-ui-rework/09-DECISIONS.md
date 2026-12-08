# Autonomous UI/UX Recovery — Decision Log

This log records decisions specific to this redesign. General product priorities and implementation acceptance remain governed by `ROADMAP.md`.

## D-001 — ChatGPT simplicity is the primary UX reference

**Date:** 2026-12-08  
**Decision:** Use ChatGPT's clean conversational interface and simplicity as the main quality reference. Do not clone its exact appearance or limit Evo to its feature set.  
**Rationale:** Familiarity and low friction matter, but Evo's differentiating value is local model/backend management, configurable AI infrastructure, and persistent memory.

## D-002 — Power features must remain available through progressive disclosure

**Date:** 2026-12-08  
**Decision:** Every meaningful supported setting should be tweakable, but advanced settings must not overwhelm the default experience.  
**Rationale:** The product must serve both everyday use and deep technical control.

## D-003 — Local model acquisition and backend lifecycle are first-class product capabilities

**Date:** 2026-12-08  
**Decision:** Model discovery/acquisition and backend discovery/compatibility/installation/configuration/validation must be treated as core Evo workflows, not hidden developer utilities.  
**Rationale:** These are key ways Evo should exceed ChatGPT.

## D-004 — Memory is a core continuity system

**Date:** 2026-12-08  
**Decision:** Design memory as layered, scope-aware, provenance-preserving knowledge retrieval and working-state reconstruction. Do not equate memory with transcript history or a vector database alone.  
**Rationale:** The user wants continuity that reduces repeated explanations and makes large context windows more effective.

## D-005 — Qwen receives scoped autonomous implementation authority

**Date:** 2026-12-08  
**Decision:** Qwen4 35B A3B through OpenCode + Basalt is authorized as the primary implementer for this isolated UI/UX recovery experiment. This is a task-specific delegation and does not permanently replace the repository's general collaboration roles.  
**Rationale:** The user wants a substantial autonomous implementation pass with minimal supervision, followed by evidence-based review.

## D-006 — Preserve backend and runtime behavior

**Date:** 2026-12-08  
**Decision:** Keep the experiment frontend-focused. Change backend/API contracts only where a demonstrated gap blocks a critical user workflow, with appropriate tests and review.  
**Rationale:** The objective is UI/UX recovery, not an unbounded rewrite of Evo's runtime and safety architecture.


## D-007 — The deliverable is a working interactive application

**Date:** 2026-12-08  
**Decision:** The UI/UX recovery must produce a runnable, interactive redesign in Evo's existing React/Vite desktop application. Static Figma designs, screenshots, and nonfunctional mockups are supporting references only and do not satisfy the mission.  
**Rationale:** The user wants to explore and nitpick the design by actually using the application—navigating, opening details, editing, configuring, and testing workflows.

## D-008 — Preserve chat; redesign supporting workspaces

**Date:** 2026-12-08  
**Decision:** Preserve the existing conversation interface and sidebar as the baseline. Concentrate the substantial redesign on non-conversation workspaces, making them coherent parts of the same product.  
**Rationale:** The conversational simplicity is already close to the intended experience; the supporting pages are the areas that need to become understandable and useful.

## D-009 — Memory uses a three-level explorer

**Date:** 2026-12-08  
**Decision:** Memory navigation has three levels: (1) a compact memory universe of collections/topics and counts, (2) topic exploration with subtopics and grouped records, and (3) individual memory inspection/editing with provenance, scope, confidence, freshness, and relationships. Do not render all records as graph nodes.  
**Rationale:** The user approved this structure as the scalable way to organize a large, automatically maintained shared memory system.

## D-010 — Figma and MagicPath are optional references, not blockers

**Date:** 2026-12-08  
**Decision:** Continue design refinement in the running Evo application. Figma may support visual exploration; the current Figma file is an early Memory-screen study, not a full prototype. MagicPath availability is not a prerequisite for Qwen to begin.  
**Rationale:** The user wants to continue design work and start implementation without being blocked by prototype-tool rendering failures.
