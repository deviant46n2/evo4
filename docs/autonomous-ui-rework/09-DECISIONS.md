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

## D-007 — Isolated runtime harness instead of the running instance

**Date:** 2026-12-08  
**Decision:** Validate against an isolated harness: worktree-source backend on `127.0.0.1:8766` with the worktree's gitignored `results/` store, Vite dev frontend on `:5173` pointed at it via `VITE_EVO_API_BASE`, demo data seeded through the public API. The user's running instance (`:8765`/`:4173`) is never bound or modified.  
**Rationale:** The mission requires exercising the real application, but the running instance holds user data and must stay untouched; port 5173/4174 origins are already inside the API's CSRF/CORS allowlist, so no guard is weakened.

## D-008 — Consolidate the stylesheet generation-by-generation, not big-bang

**Date:** 2026-12-08  
**Decision:** Treat `style.css` as two stacked generations (original ~441 lines + appended override layer lines 442-1054 with a partial `--evo-*` token set). Each batch folds its screens' rules into one canonical token-based generation and deletes the superseded duplicates, instead of appending a third layer.  
**Rationale:** The audit (F-01, F-02) showed equal-specificity later-wins collisions between generations cause the critical 621-850px defect; stacking another layer would repeat the failure.

## D-009 — Three explicit responsive modes

**Date:** 2026-12-08  
**Decision:** Desktop full sidebar ≥900px; compact icon rail 761-899px with a visible expand toggle and rendered scope selects; off-canvas drawer ≤760px. The dead `.mobile-scope-controls` CSS becomes real JSX (or is deleted) — the band must not promise targeting it cannot deliver.  
**Rationale:** The current overlapping media queries leave 621-850px with a wide unlabeled icon column and no expand affordance (F-01); one rule per mode removes the overlap.
