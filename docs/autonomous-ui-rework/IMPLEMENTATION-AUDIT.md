# Implementation Audit — Evo Desktop UI/UX Recovery

**Date:** 2026-12-08
**Branch:** `experiment/qwen-autonomous-ui-recovery` @ `317114b9`
**Author:** Qwen4 35B A3B (scoped delegation, `AGENTS.md`)
**Method:** source inspection of `desktop/src` + `src/evo_core/api.py`, plus runtime capture of the real application against an isolated harness. Facts cite file:line or screenshot names; assumptions are listed separately in §6.

---

## 1. Environment and evidence

Isolated validation harness (the user's running instance on `:8765`/`:4173` from `evo4-basalt-qwen4-recovery-integrate` was not touched):

- Backend: `evo_core.api.create_app("config.toml")` from **worktree source**, bound to `127.0.0.1:8766`; cwd = worktree root so the durable store is the gitignored `results/experiments.sqlite3`. Harness script: `/tmp/opencode/evo-ui-harness/serve.py`.
- Frontend: worktree Vite dev server on `:5173` with `VITE_EVO_API_BASE=http://127.0.0.1:8766/api/v1`. Origin `http://127.0.0.1:5173` is inside the API allowlist `_LOCAL_UI_ORIGINS` (`src/evo_core/api.py:73-80`), so CSRF/CORS guards pass without weakening anything.
- Seeded state: `POST /api/v1/demo/seed` (5 memories, 2 candidates, 3 agent runs, 6 tool events, 3 experiments, 12 resource samples), two projects (`evo4`, `modcanvas`) and four conversations (3 project-scoped, 1 global) created through the public API.
- Browser: Playwright Chromium (headless). Capture script committed at `docs/autonomous-ui-rework/tools/capture-ui-baseline.js`. 16 screenshots at 1440×900, 1280×800, 1024×768, 820×1180 in `docs/autonomous-ui-rework/evidence/baseline/`; machine-readable results in `capture-results.json`.
- Runtime health at capture: **0 console errors, 0 page errors, 0 failed requests** across all views and viewports.

Source inventory: `App.tsx` 2520 lines, `Workspaces.tsx` 3143, `ProjectsWorkspace.tsx` 1404, `WorkspaceRegistryWorkspace.tsx` 1022, `ConfigurationsWorkspace.tsx` 698, `SettingsWorkspace.tsx` 290, `style.css` 1054.

---

## 2. Current information architecture (facts)

- One React root component `App()` (`App.tsx:435`) owns all global state: `view` (9 values: chat, agents, memory, models, hardware, experiments, configurations, workspaces, settings), scope (`scopeProjectId`/`scopeWorkspaceId`), conversation list, messages, per-conversation drafts, dialogs, health, streaming state.
- Sidebar order: brand → PROJECTS (expandable rows; per-project `···` menu: connect folder / connect GitHub / create GitHub repo) → CONVERSATIONS (search, archive toggle, count, history rows with per-row menu: archive/restore, rename, move to project, delete) → CAPABILITIES (Activity, Memory) → `SYSTEM` label (empty, see F-04) → LOCAL AI (Models, Hardware) → `More tools` `<details>` (Experiments, AI workflows, Workspaces) with hardcoded badge `3` → Settings → connection footer (provider/model, build revision tooltip).
- Topbar: desktop sidebar toggle, mobile hamburger (≤620px only), breadcrumbs `Workspace / <view> [/ conversation title] [/ project] [/ workspace]`, chat-only Archive/Export buttons, `LOCAL API` privacy label, model pill `<details>` disclosure that explicitly states it does not change model/provider settings (`App.tsx:2307-2319`).
- Chat area: error banner, interrupted-turn recovery banner, welcome hero, message list (markdown via react-markdown, copy button, completion-metrics `<details>`, conversation activity panel with approval cards and task event streams), jump-to-latest, composer (textarea, Enter-to-send, live-region turn status, honest note "This response cannot be stopped yet" while busy).
- Six duplicated `api()`/`request()` fetch wrappers, one per file (`App.tsx:266-280`, `Workspaces.tsx:~15`, `ConfigurationsWorkspace.tsx:~40`, `ProjectsWorkspace.tsx:~50`, `SettingsWorkspace.tsx:34-49`, `WorkspaceRegistryWorkspace.tsx:~88`); all set the `X-Evo-Request` CSRF header.
- API surface (~60 endpoints) grouped: health; chat (SSE); conversations (list/create/messages/turn-status/move/archive/restore/rename/delete/export); agents (runs, cancel, approval, plans propose/approve/execute); task-workspaces (list/files/file/changes/review); projects (+provision, archive/reactivate); checkouts (+refresh-availability, unregister); workspaces (+participants, availability); configurations (+revisions, restore); memories (+search, review, archive, supersede) and memory-candidates (+review); settings (+history, restore); demo (status/seed/clear); hardware (current, history, scheduler, executions, profiles, managed-runtimes, backend-installations, model-acquisitions, model-discovery, deployment-plan/profiles, basalt preflight/deployment/launch); experiments; system/select-directory (`api.py:334`).

---

## 3. Findings

Severity: **critical** blocks a whole class of use; **high** undermines trust or consistency broadly; **medium** degrades a workflow or accessibility; **low** polish/maintainability.

### F-01 — CRITICAL: dead responsive band 621–850px (navigation effectively stuck)

Evidence: screenshot `16-welcome-820.png`; `style.css:403-420`, `style.css:456`, `style.css:404`.

- The intermediate-width block (`@media(min-width:621px) and (max-width:850px)`) intends a 68px icon rail and hides all labels (`.sidebar{width:68px}`, label-hiding descendant rules at `style.css:405-412`).
- The appended override layer later in the file re-declares `.sidebar{width:286px}` at equal specificity (`style.css:456`), so the rail width loses while the rail's label-hiding rules still win → a **286px-wide column of unlabeled icons** (screenshot 16).
- In the same band `.desktop-sidebar-toggle{display:none}` (`style.css:404`) and the mobile hamburger only exists ≤620px → **no affordance to expand, collapse, or open a drawer**. Navigation cannot escape rail mode.
- `.mobile-scope-controls` (project/scope selects the band is supposed to offer) is styled at `style.css:414-415` but **never rendered in any TSX** (grep across `desktop/src/*.tsx`: 0 references) → dead CSS; project targeting is lost in the band.
- 1024px and 1280px render correctly (`15-welcome-1024.png`, `14-conversation-1280.png`); the defect is band-specific, which is why it survived review.

### F-02 — HIGH: stylesheet is two stacked generations with cascade collisions

Evidence: `style.css` structure; `capture-results.json` n/a.

- Lines ~1-441 are the original minified-era CSS; lines 442-1054 are an appended "visual system" layer (comment at `style.css:442`) with its own media queries (`:529`, `:554`, `:627`, `:654`, …) and a **partial token set** (`--evo-bg`, `--evo-surface`, `--evo-surface-raised`, `--evo-border`, `--evo-border-strong`, `--evo-text`, `--evo-muted`, `--evo-accent`, `style.css:443-453`) that is applied only to a handful of selectors.
- Same selectors declared in both generations with different values (`.sidebar` width at `:1`, `:456`, and inside media blocks; nav item sizing; topbar padding). Equal-specificity later-wins ordering produces F-01 and makes per-screen drift unpredictable.
- 610 unique hex colors; 289 `font-size` declarations below 12px; no spacing/radius/elevation scale tokens.

### F-03 — MEDIUM: breadcrumb leaks project scope onto global views

Evidence: `App.tsx:2064-2066`; screenshots `09-hardware-1440.png`, `13-settings-1440.png`, `07-memory-1440.png`.

`headerProjectId` falls back to `scopeProjectId` for every non-chat view. Hardware, Models, Experiments, Settings and Configurations components take **no scope props** (`Workspaces.tsx:2798`, `:2835`, `:2889`; `SettingsWorkspace.tsx:85`; `ConfigurationsWorkspace.tsx`) yet the breadcrumb renders `Hardware / modcanvas`, implying per-project telemetry or settings that do not exist. Memory/Agents are genuinely scope-aware (they receive `projectId`/`workspaceId` props), so the fix must distinguish intentional scoping from leakage.

### F-04 — MEDIUM: empty `SYSTEM` navigation group

Evidence: `App.tsx:2259-2260`; visible as an unexplained vertical gap between Memory and LOCAL AI in `01-welcome-global-1440.png`. A `<div className="nav-label">SYSTEM</div>` is immediately followed by another label with no items between; likely a leftover from a removed section. Dead chrome in the primary navigation.

### F-05 — LOW: hardcoded `More tools` badge

Evidence: `App.tsx:2264` renders a static `3`. If the group's contents change the badge lies. Count should derive from the rendered items.

### F-06 — MEDIUM: typography floor and contrast on functional labels

Evidence: `style.css` counts; screenshots 01/02/07/13.

Nav items 12px, history metadata 9px, composer footer 9px, privacy label 8px, eyebrow 9px; 86 declarations at 10px and 83 at 9px. Several muted-on-dark pairs (`#718094` on `#171d25`, `#68788c` on `#171d25`) sit near or below comfortable contrast for small text. Readable on a 1440px desktop but dense; on the 820px band it compounds F-01.

### F-07 — MEDIUM: no frontend tests at all

Evidence: `desktop/package.json` scripts are only `dev`, `build`, `preview`. Zero component or unit tests exist. Any recovery refactor currently has no executable regression net; the plan adds focused checks per batch plus the repo's canonical validation.

### F-08 — LOW: monolithic components and duplicated API clients

Evidence: `App.tsx` single component 2520 lines; `Workspaces.tsx` exports six workspaces in 3143 lines; six near-identical fetch wrappers (§2). Maintainability risk for the recovery pass, not user-visible.

### F-09 — LOW: memory add-form details

Evidence: screenshot `07-memory-1440.png`; `Workspaces.tsx` MemoryWorkspace. Category is a free-text input showing the raw value `general` rather than a constrained control; the recall-test input placeholder truncates at panel width. Functional but unpolished for a core continuity surface.

### F-10 — INFO: strengths to preserve (do not regress)

- 0 console/page/network errors across 16 captures and 9 views.
- Truthful-state patterns already present: demo banner labelled `SAMPLE DATA` with an explicit clear control; model pill disclosure stating it does not change settings; interrupted-turn recovery banner with "check before resending"; truncated-file editor warnings; `aria-live` turn status; disabled reasons ("This response cannot be stopped yet").
- Broad ARIA coverage: 92 `aria-label`, plus `aria-current/pressed/expanded/haspopup`, `role=dialog`/`aria-modal`, `aria-busy`, focus refs on dialogs and menus.
- Honest pagination/load-more with busy states; compare-and-swap revisions on settings and configuration writes.

---

## 4. Workflow traces (source + runtime)

1. **Chat loop:** create conversation (`POST /conversations`) → load messages (`GET …/messages`, paged) → send (`POST /chat`, SSE, `App.tsx:1658`) → stream append → persisted re-fetch (`App.tsx:1760`) → turn-status polling for recovery (`App.tsx:1801`). Runtime: composer disabled while disconnected/busy; welcome hero for empty conversations. *Not exercised at runtime in the baseline* (no message sent; harness provider endpoint intentionally unreachable) — source-traced only.
2. **Project → conversation:** create project (`POST /projects`, optional checkout) → sidebar expand → scope switch → project-scoped new chat. Runtime-verified in capture (sidebar expand, project conversations count, wizard dialog screenshot 05).
3. **Settings:** `GET /settings` + `/settings/history` → per-row PATCH with `expected_revision` + `change_summary` → history restore creates a new revision. Runtime-verified rendering (screenshot 13); mutation not exercised.
4. **Memory:** list, candidates review, recall preview, add, archive, supersede. Runtime-verified rendering with demo data (screenshot 07); mutations not exercised.
5. **Model/backend hardware:** staged model workflow; hardware scheduler/managed runtimes/basalt deployment all behind preview → approve → fingerprint/manifest-sha gates. Source-traced; approvals not exercised (would touch process lifecycle).
6. **Task workspaces:** conversation activity panel links to operation review (files, changes, review) with truncated-file read-only warnings per `docs/UI-UX-INTERACTION-SPEC.md`. Source-traced.

---

## 5. Recommended order

1. **F-01 + F-02** — responsive band + stylesheet consolidation (tokens, canonical cascade). Everything visual depends on a trustworthy cascade.
2. **F-03 + F-04 + F-05** — navigation truthfulness (scope-aware breadcrumbs, remove dead label, derived badge).
3. Chat/composer and transcript polish (batch 2 of the plan).
4. Area batches: projects → settings/config → model/backend → memory → hardware/workflows/diagnostics.
5. Cross-cutting: accessibility pass, typography floor, responsive sweep at 4+ widths, regression captures.

## 6. Assumptions (not facts)

- The 621–850px defect exists identically in the production build (same stylesheet; dev and prod serve the same CSS). *Likely, unverified against a prod bundle.*
- The provider-unreachable chat error path behaves as the source suggests (error banner + turn recovery). *Source-traced, not runtime-exercised.*
- The harness cannot affect the user's running instance (different ports, different SQLite file, loopback-only API). *Structural argument; observed ports confirm separation at capture time.*
- The 610-color count overstates inconsistency (some repeats are legitimate state colors); the structural finding (F-02) stands on the duplicate declarations, not the count alone.
---

# Functional-phase audit (2026-12-08)

**Branch:** `experiment/qwen-autonomous-ui-recovery` @ `91fce29b` (handoff docs merged, `main` @ `4ace6a6c` merged in).
**Trigger:** `10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md` + decisions D-022..D-025. The B-phase audit above (§1–§6) remains the historical record; findings F-01..F-09 were fixed in batches B1–B8 and merged. This section audits the codebase against the new interactive-product requirements.
**Note (2026-12-09):** §B describes the IA at `91fce29b`. `ac3b7cf1` (D-038) subsequently removed the Activity view, `AgentsWorkspace`, the task launcher, and the plan/workflow surfaces; the backend API facts below remain accurate. Superseded: see D-038.

## A. Runtime state (observed)

- Isolated harness UP: backend `:8766` (worktree source, `results/experiments.sqlite3`), Vite `:5173`, demo seed active (5 memories, 2 candidates, 3 agent runs, 3 experiments — `GET /demo/status`).
- Playwright available at `/tmp/opencode/evo-ui-harness/node_modules`.
- User's running instance (`:8765`/`:4173`) serves `main` @ `a235c628`+docs; untouched by this phase.

## B. Current information architecture (facts)

- Views (`App.tsx` nav): Activity (agents/runs/plans), Memory, Models, Hardware, Experiments, AI workflows (Configurations), Workspaces, Settings; chat is home. **No "Overview" view exists** — the chat welcome/home is the orientation surface (see gap G5).
- `MemoryWorkspace` (`Workspaces.tsx:446-621`): flat record list + recall preview + duplicate scan + add form + candidates. B6 lineage card with "View prior record" present.
- `AgentsWorkspace` (`Workspaces.tsx:978+`): runs list, plan list/detail, propose → approve → execute.
- Memory API (`api.py:1577-1749`): list (q/status/limit≤200/project/workspace scope), search (recall preview w/ scores), review (lexical duplicate scan), add, candidates+review, supersede, archive. Response rows expose `tags` and lineage; **not** `last_accessed_at`, **not** per-row scope columns (`api.py:1629-1639`). `memory_relations` table exists (`store.py:61-68`, types supersedes/contradicts/supports) but **no API exposes relations other than supersession lineage**.
- Orchestration (`orchestration.py`): approval-first **sequential** plans (`PLAN_STATES`, steps with position/verification commands/events). `POST /agents/plans` (`api.py:1845-1888`) accepts only `{request, workspace_id, conversation_id}` — steps are **LLM-generated only** (`orchestration.propose_with_model`). No endpoint edits or reorders plan steps; approve/execute/cancel exist.
- Models/Hardware: rich existing panels — `ModelAcquisitionPanel` (`Workspaces.tsx:2221`), `BackendInstallPanel` (`:2326`), `DeploymentPlanPanel` (`:2477`), `RuntimeBenchmarkPanel` (`:2517`), `BasaltQwen4Panel` (`:2651`), `HardwareWorkspace` (`:2853`) w/ history, scheduler, profiles, managed runtimes. APIs: hardware (current/history/runtimes/profiles/discovery/deployment-plan/acquisitions preview→approve→cancel), backend-installations, platform registry, managed runtimes, basalt preflight/deployment/launch.
- Settings: `SettingsWorkspace.tsx` (294 lines), 4 routes + history/restore, compare-and-swap revisions.
- `ConfigurationsWorkspace` = named AI configurations with revisions — a distinct concept from agent plans; not the orchestration surface.

## C. Gaps against `10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md`

- **G1 (Memory, high):** flat list only; no three-level explorer (approved D-024). All L1/L2 data already exposed (category, tags, counts, timestamps, confidence, access_count, lineage) → **frontend-only build, no backend gap**. Per-row scope and `last_accessed_at` are not exposed; the UI must present scope as page-level context and freshness as updated/access signals, not fabricate per-row scope.
- **G2 (Orchestration, high):** a visual workflow editor cannot persist user-authored nodes/edges: plan creation is LLM-proposal-only and there is no step-edit endpoint. Doc §4 requires save to persist through a real supported API and forbids UI-only controls → a **bounded additive backend change** is required (client-authored sequential plan with the same step schema, validated + tested) per D-006's demonstrated-gap clause. Arbitrary graph execution remains out of scope: the backend model is sequential; the editor must say so.
- **G3 (Memory relations, low):** contradicts/supports relations not exposed by any endpoint. Supersession lineage is. L3 presents lineage now; a relations endpoint is a later additive candidate, not a blocker.
- **G4 (Settings, medium):** no search, no purpose grouping, no basic/advanced split. Frontend-only.
- **G5 (Overview, decision):** no Overview view exists and doc §3 forbids turning home into a metrics dashboard. Decision: treat the chat home/welcome as the orientation surface; keep it calm; no new dashboard page. Recorded here so the omission is deliberate, not an oversight.
- **G6 (Models/Hardware, medium):** functionality is broad but presentation predates the token/design system unification and lacks the stage-honesty labeling doc §4 asks for (download/verify/install/configure/activate/launch/readiness/validated; live/cached/stale/estimated). Coherence pass, mostly frontend.

## D. Preservation constraints (carried)

Chat + sidebar preserved (D-023). Read-only hardware observation, approval gates, workspace command policy, CSRF/scope guards untouched. SQLite remains source of truth; provenance/lineage guarantees (B6) must survive the Memory rework. Harness never binds 8765/4173.
