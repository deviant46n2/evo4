# Implementation Plan — Evo Desktop UI/UX Recovery

**Date:** 2026-12-08
**Branch:** `experiment/qwen-autonomous-ui-recovery` (branched from `experiment/qwen-autonomous-ui-recovery-docs` @ `317114b9`). The head moves with each batch; `08-PROGRESS.md` records the exact batch heads. Batches B1–B8 are implemented and validated; the B8 review corrections follow the B8 closing head.
**Inputs:** `IMPLEMENTATION-AUDIT.md` (findings F-01…F-10), `01-PRODUCT-VISION.md`, `03-DESIGN-PRINCIPLES.md`, `docs/UI-UX-INTERACTION-SPEC.md`, `docs/PRODUCT-REDESIGN-PLAN.md`.
**Constraints:** frontend-focused per decision D-006; every API contract, safety gate (CSRF, origin allowlist, approval flows, compare-and-swap revisions), and truthful-state pattern preserved; no merge/deploy; running instance untouched.
**Postscript (2026-12-09):** frozen historical record. Partially superseded by D-038 / `ac3b7cf1`: the Activity nav item (§1), the task-launcher chrome, and the F2 orchestration surface (below) were removed from the desktop; the plan APIs remain.

---

## 1. Target experience

Chat-first shell, ChatGPT-simple at the surface, Evo-deep underneath:

- **Chat is home.** Opening the app lands on the conversation list/chat with a calm composer. Workspaces are rooms, not competing destinations.
- **Two navigation groups stay:** PROJECTS (scope + its conversations) and CONVERSATIONS (global). Power surfaces (Activity, Memory, Models, Hardware, Experiments, AI workflows, Workspaces registry) live behind clear group labels and a derived-count "More tools"; Settings stays anchored at the bottom.
- **Truthful context:** breadcrumbs name only scopes that actually apply to the view; no dead labels; no hardcoded counts; demo data always labelled and clearable.
- **One visual language:** a single token layer drives color, type, space, radius, elevation on every screen; the appended override generation is folded in and deleted, not stacked upon.

## 2. Design system (consolidated, token-first)

Canonical tokens declared once at the top of `style.css` (extending the existing partial set at `style.css:443-453`):

- **Color primitives → semantic:** `--evo-bg`, `--evo-surface`, `--evo-surface-raised`, `--evo-surface-sunken`, `--evo-border`, `--evo-border-strong`, `--evo-text`, `--evo-text-muted`, `--evo-text-faint`, `--evo-accent`, `--evo-accent-strong`, `--evo-success`, `--evo-warning`, `--evo-danger` (+ soft variants for banners/cards). All component rules consume semantics; raw hexes removed screen-by-screen.
- **Type scale:** 11 (meta only), 12, 13 (body/UI default), 14, 16, 18, 22, 28, 34. Functional labels floor at 12px; 8-10px reserved for decorative eyebrows/badges that are never the sole carrier of meaning. Weights: 400/500/600/700. *(Implementation refinement, D-013: a single 10px floor was adopted for all rendered type — eyebrows included — and is enforced at runtime by `check-b8-final.mjs`; the decorative carve-out was not kept.)*
- **Space scale:** 4/8/12/16/20/24/32. **Radius:** 6/8/12/16/pill. **Elevation:** two shadows (rest, overlay). **Motion:** 120-180ms, disabled under `prefers-reduced-motion` (existing rule preserved).
- **Contrast target:** body text and all interactive labels ≥ 4.5:1 on their surface; muted meta ≥ 3:1 for ≥16px or bold, otherwise raised to body contrast.

## 3. Responsive strategy (fixes F-01)

Three explicit modes, one rule per mode, no overlapping generations. The audit proposed 900/760 boundaries; implementation settled the numbers at the boundaries where the existing rules and contract assertions actually live (decision D-010 supersedes D-009's proposed values):

- **≥851px — desktop:** full sidebar (292px canonical generation), collapse toggle in topbar.
- **621–850px — compact rail:** icon rail (68px) that **wins the cascade** (single generation), with a visible expand toggle whose overlay reuses the drawer contract; text-only sections (conversations toolbar/history, More tools) stay hidden per D-012, and scope targeting lives in the projects navigation.
- **≤620px — drawer:** off-canvas sidebar + hamburger + backdrop.

## 4. Batch sequence (outcome-oriented, each independently verifiable)

**B1 — Shell, tokens, navigation truthfulness (F-01…F-05).**
Token layer canonical; append-generation duplicates for shell/sidebar/topbar/nav folded in and deleted; responsive modes per §3; scope-aware breadcrumbs (global views never show project scope; Memory/Agents keep intentional scope); remove empty SYSTEM label; derive More-tools badge.
*Acceptance:* captures at 1440/1280/1024/820/620 show coherent shells; rail band expandable; breadcrumbs honest on all 9 views; 0 console errors.

**B2 — Chat, transcript, composer.**
Readable type floor in messages/composer; composer hierarchy (focus ring, send affordance); welcome starters (optional, non-blocking); activity/approval cards restyled on tokens; turn-recovery and error banners on semantic warning/danger tokens; preserve SSE, recovery, drafts, pagination, live regions exactly.
*Acceptance:* runtime send against harness (provider unreachable → honest error/turn-recovery capture); copy/export/pagination still work; live regions intact.

**B3 — Projects and project-scoped conversations.**
Project rows/wizard/menus on tokens; project conversation scoping in sidebar clear at a glance; checkout availability states truthful.
*Acceptance:* create→expand→chat-in-project flow captured; wizard validation states captured.

**B4 — Settings and AI configurations.**
Settings rows on tokens with clear dirty/save states and revision honesty; history disclosure; configurations revisions/restore untouched contractually.
*Acceptance:* PATCH save captured with revision bump; restore captured.

**B5 — Model catalog and backend management.**
Staged model workflow and hardware install/acquire approval chains restyled; preview→approve→evidence ordering kept; destructive/approval gates visually unmistakable.
*Acceptance:* approval-chain captures with preview payloads; no gate bypassed.

**B6 — Memory and continuity.**
Recall preview, candidates review, add form (constrained category control per F-09), provenance and supersession history presented as a continuity story, not a table dump.
*Acceptance:* add→list→review→supersede captured; provenance visible.

**B7 — Hardware, workflows, diagnostics, secondary areas.**
Metric cards, scheduler, managed runtimes, experiments, workspaces registry, task-workspace browser on the unified language; progressive disclosure for secondary tuning.
*Acceptance:* each secondary view captured at desktop + drawer widths.

**B8 — Cross-cutting polish and regression.**
Accessibility sweep (focus order, dialog traps already present, aria-live correctness, contrast audit of token pairs); typography floor enforcement; responsive sweep; delete leftover duplicate CSS generations; final capture set + full validation.
*Acceptance:* `bash scripts/evo-validate.sh` green; contrast spot-checks; 0 console errors at all widths.

## 5. Validation loop (every batch)

1. Focused checks for changed behavior (repo conventions; frontend gains its first executable checks in B1 where the refactor touches shared shell markup — e.g. a small Node/DOM assertion script or the repo's existing harness style, kept proportionate).
2. `cd desktop && npm run build` (type-check + prod bundle).
3. Runtime capture with the committed Playwright script (parameterized: baseline vs current) at 1440/1280/1024/820; inspect screenshots; fix defects before commit.
4. Console/network error budget: zero.
5. Milestone boundaries (after B2, B4, B6, B8): full `bash scripts/evo-validate.sh`.

## 6. Risks and mitigations

- **Cascade regression during consolidation:** fold generation-by-generation per batch, re-capture all views each time; keep `style.css` sections ordered tokens → base → shell → chat → workspaces → dialogs → responsive.
- **A11y regression:** aria attributes are load-bearing (audit F-10); refactor preserves every aria/role/live attribute; B8 verifies.
- **Scope-leak fix overcorrection:** Memory/Agents intentionally scope; breadcrumb logic keys off view identity, not scope presence.
- **Contract drift:** no endpoint, header, revision field, or approval gate changes; D-006 gate respected.

## 7. Contract gaps

None blocking found. `/system/select-directory` exists (`api.py:334`); demo seed/clear exist; all six duplicated API clients hit the same documented base URL pattern. If B2-B7 surface a genuine gap, it is recorded here with evidence before any backend touch (D-006).
---

# Functional-phase plan (F batches, 2026-12-08)

Authority: `10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md`, D-022..D-025, audit §C above. The B1–B8 sequence above is complete and merged; this plan replaces the "Recommended order" for the functional phase. Every batch keeps the app runnable on the harness and validates **real browser interactions** (Playwright journeys + committed `check-f*.mjs` scripts), not screenshots alone.

## F1 — Memory three-level explorer (first, explicitly approved)

- L1 universe: collection cards (category × high-level signals: counts, recent activity, confidence, retrieval volume; archived/superseded counts; pending candidates), scope shown as page-level context. No graph rendering.
- L2 topic exploration: open a collection → records grouped by tag (+ untagged), search/filter, status views, honest "latest 200" cap note.
- L3 inspector: full content, provenance (source, category, tags, timestamps, access), confidence, freshness signals, lineage card (keep B6 "View prior record"), supported operations only: Correct/replace (supersede — history preserved), Archive. Explicit note that direct in-place editing is not supported by the backend.
- Keep recall preview + duplicate scan + add form + candidates review as secondary panels ( journeys still work).
- Keyboard/ARIA: level navigation is button-driven, focus moves with level changes, back path always visible.
- Validation: `check-f1-memory.mjs` — seed → L1 counts → drill into collection → tag groups → open record → supersede via UI → lineage card → search filters results → back navigation. No backend change expected.

## F2 — Orchestration visual workflow editor (two slices)

- F2a (frontend): plan surfaces become a workflow view — linear node canvas (plan → ordered steps), node inspector (title, description, expected outcome, verification commands, status/verification state), global (plan) vs per-node (step) values distinguished, execution/runtime state honest, linear list mode + keyboard access, approve/execute flows unchanged. Explicit limitation banner: sequential execution model; canvas is not arbitrary graph execution.
- F2b (backend, D-006 justified by G2): additive client-authored plan creation — `POST /agents/plans` accepts an optional bounded `steps` array (same fields as proposals, validated: count cap, required fields, no shell beyond policy); proposal path unchanged when steps absent. Tests: validation boundaries, persistence, approve/execute unaffected, security (command policy still enforced at execution). Then the editor's "author new workflow" persists through the real API.

## F3 — Models + Hardware coherence

- Stage-honesty labeling for acquisition (discovered/previewed/approved/downloading/installed/configured/active/validated) using only states the APIs actually report.
- Hardware: live/cached/stale/estimated labels at point of use, timestamps + source, headroom framing without guarantees; read-only boundary untouched.
- Shared design-system pass on both pages (tokens, surfaces, type owners from the B batches).

## F4 — Settings coherence + orientation

- Settings: search, purpose groups, basic/advanced views, inherited-vs-override display where data exists, restart/revalidation flags, honest unavailable states. No UI-only controls.
- Orientation (G5 decision): chat home stays the primary surface; light polish only, no metrics dashboard.

## Cross-cutting

- Chat + sidebar untouched (D-023). Backend changes only per D-006 with tests. `bash scripts/evo-validate.sh` at each integration boundary. Delivery to the user's running instance only at authorized update points.
