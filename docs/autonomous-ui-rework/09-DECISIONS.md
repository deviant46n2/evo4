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

## D-010 — Band boundaries settled at 850/620, overlay reuses the drawer contract

**Date:** 2026-12-08

**Decision:** D-009's mode names stand, but the numeric boundaries are settled at the values where the existing rules and contract assertions already live: full sidebar ≥851px, icon rail 621-850px, off-canvas drawer ≤620px. In the band, the hamburger toggle expands the rail to `min(310px,88vw)` as a fixed overlay reusing the drawer's exact contract (backdrop, Escape, focus return, restored labels), instead of inventing a second expansion mechanism or re-rendering scope selects. One canonical responsive media block in `style.css` owns every `.sidebar` width/state rule.

**Rationale:** Moving the boundaries would have required rewriting the ≤620 drawer mechanics and their contract tests for no user-visible gain; reusing the drawer contract keeps one overlay behavior to test and review. The audit defect was the cascade collision and missing affordance, not the exact pixel thresholds.

## D-011 — Rail hides text-only sections; the overlay restores them

**Date:** 2026-12-08

**Decision:** In the 621-850 icon rail, sections whose content is text and lists (conversations toolbar/history, More tools) are hidden rather than crushed into 44px; projects remain as icon affordances (pre-existing rail design). The overlay restoration rules un-hide exactly those selectors against the live DOM (`.conversation-history-toolbar`, `.projects-navigation-heading`, project names/chevrons, `.sidebar-more-tools`). The earlier orphaned band blocks named DOM classes that no longer exist (`.project-context`, `.new-chat`), which is why the band rendered empty gaps and crushed glyphs; they are deleted and folded into the canonical block.

**Rationale:** A 68px column cannot represent a searchable list honestly; hiding plus overlay keeps every capability reachable (B1 check B1-B6) while removing the dead-hybrid artifacts visible in the baseline.

## D-012 — Navigation truthfulness: honest eyebrows, derived counts, scoped breadcrumbs

**Date:** 2026-12-08

**Decision:** The empty SYSTEM nav eyebrow is deleted (LOCAL AI is the single honest group header for local-model views); the positional `nth-of-type` label hiding is deleted with it. The "More tools" badge is derived from `SIDEBAR_MORE_TOOLS.length` instead of a hardcoded "3". Breadcrumb project/workspace scope is rendered only for the scope-aware views (chat, agents, memory); other views show an unscoped crumb.

**Rationale:** Audit F-0x: an eyebrow that renders nothing while CSS hides siblings trains users to ignore eyebrows; a hardcoded count silently drifts; breadcrumbs that claim a project scope on views which do not consume it misrepresent state (check A1-A7).

## D-013 — B2: one semantic banner pair, accent send affordance, type floors where they earn their keep

**Date:** 2026-12-08
**Decision:** Interruption surfaces (turn recovery, error banner, completion warnings, approval cards) share two semantic token pairs (`--evo-warning-*`, `--evo-danger-*`, border/bg/text) instead of per-rule amber/red hex values; the approval card adopts the warning pair, accepting a slight hue shift (#92784b→#8c7048, #29251d→#211d18) so one amber identity covers all approval/interruption surfaces. The send button moves from leftover blue to the accent token with dark ink and an explicit disabled state. Type floors: composer footer 9→10px, completion metadata 10→11px; message body stays 14px desktop / 13.5px mobile (already above floor post-B1, so the shadowed generations in the minified base line are left for the B8 fold rather than edited blind). `.workspace-error` keeps its own green-era tint — it is a workspace-panel variant, not a duplicate danger banner.
**Rationale:** Four surfaces hand-rolled the same two semantics with four hex pairs; tokenizing makes future restyles one-line changes. Floors were set where real text sits below the readable scale, not uniformly — blanket bumps would have enlarged metadata that is deliberately secondary. The mobile turn-status fix targets a defect the B2 check caught: `display:none` on a live region also removes it from the accessibility tree, so hiding the footer's last span at mobile width silently disabled turn announcements.

## D-014 — B3: dead `ProjectsWorkspace.tsx` recorded, deletion deferred to B8; checkout-management gap reported, not built

**Date:** 2026-12-08

**Decision:** `desktop/src/ProjectsWorkspace.tsx` (1404 lines) has no importers in any live file and is tree-shaken out of the production bundle; it is a dead parallel implementation of a projects view, including the only checkout-management UI (edit metadata, unregister, refresh availability). Deleting the file plus its CSS block (`.projects-page`, `.project-checkout*`, `.checkout-availability*`, `.project-overview-*`, `.project-list-*`, `.project-task-readiness` — note `.project-fields` and `.checkout-search*` are LIVE via the workspace registry and must survive the fold) is deferred to the B8 dead-generation sweep with owner visibility, because removing an entire view implementation is a product-visible decision, not a routine cleanup. The live gap it exposes — checkout registration exists (project wizard, project `···` menu) but management does not — is recorded here and in 08-PROGRESS; B3 does not build new management UI, since a recovery batch restores and unifies existing surfaces rather than adding features. B3 instead fixed the truthful-disclosure defect in the live registry surface (see 08-PROGRESS B3 entry).

**Rationale:** The scoped mandate is UI/UX recovery under preserved functionality; inventing a checkout-management view would expand scope into product design that belongs to the owner. Deleting dead code mid-recovery would also mix a large irreversible removal into a visual batch; B8 already owns "delete leftover duplicate CSS generations", and the file deletion rides with it.

## D-015 — B3: quiet buttons win inside inline actions; base blue generation excluded from that slot

**Date:** 2026-12-08

**Decision:** The base-generation rule `.memory-add button,.agent-launch button,.inline-actions button,.approval-card button{…background:#345678…}` now reads `.inline-actions button:not(.quiet-button)` for the inline-actions slot, so quiet buttons inside inline-actions containers fall through to the canonical quiet-button token language (green `#1b2922` surface) instead of being painted dead blue by a higher-specificity base rule. The canonical `.quiet-button` rule (specificity 0,1,0) could never win against the base `.inline-actions button` (0,1,1), and the canonical inline-actions green rule excludes quiet buttons by design — the exclusion in the base rule is the minimal fix that makes both intents true at once.

**Rationale:** Found by the B3 workspace-registry capture (screenshot showed steel-blue submit/cancel beside green sibling quiet buttons; computed-style probe confirmed `rgb(52,86,120)` vs `rgb(27,41,34)` for the same class in the same view). The collision is in the shared button layer and affects every view with quiet buttons inside inline actions, so it is fixed once here rather than re-discovered per batch; the cross-view impact is acknowledged and pinned by `test_desktop_projects_contract.py`. Red/green was demonstrated against the pre-fix revision (the shadowing selector exists at HEAD, absent after the fix).

## D-016 — B4: one owner per settings rule; dirty state as single source; notice banner kept as-is

**Date:** 2026-12-08
**Decision:** The B1-era canonical block carried partial settings colour overrides (`.settings-group/.settings-history/.settings-chat-hint` borders, hint label, row borders, copy colours) layered on top of the still-blue base generation. B4 rebases the base settings generation onto the unified language directly and folds those canonical overrides into it, so every settings rule has exactly one owner; the same rebasing applies to the configurations generation, which the canonical block never covered. Input border/surface/focus ownership stays with the canonical workspace-input rule for both views; base rules keep geometry only, with a fold comment naming the owner. Dirty-state clarity is a single derived `dirty` value in `SettingsWorkspace` driving both the new "Unsaved" chip and the Save button's disabled state; the quiet-button layer gained its missing `:disabled` state. `.configuration-notice` keeps its live green hex pair instead of gaining a `--evo-success-*` token: it is one live rule shared by three live views, already inside the green family, and creating a token pair for a single rule is speculative — revisit if a third semantic banner ever needs it. Type floors (D-013) extend to both surfaces: 8px/9px metadata → 10px.
**Rationale:** The canonical block was written as a consolidation point, but B1-B3 shipped feature generations that re-derived the same colours; two owners per rule is how the approval-card token collision (D-013/B3) happened. One owner per rule makes future restyles single-line changes and keeps fold comments honest. The dirty chip exists because a disabled Save button with no disabled styling left clean and dirty states visually identical — the check's A3 measured opacity 1.0 on a disabled button before the fix. The notice-banner decision records a deliberate YAGNI boundary rather than an oversight.

## D-017 — B5: primary reserved for approval gates; stage structure where none existed

**Date:** 2026-12-08
**Decision:** On the model workflow, `primary-button` is reserved for the three approval gates (approve-and-install, approve-and-download, approve-launch); the four side-effect-free "Prepare …" steps and the two stage-nav shortcuts move to `quiet-button`, and `.primary-button` gains a `:disabled` state it never had. The green primary therefore always denotes the action that demands explicit user approval — the plan's "destructive/approval gates visually unmistakable" — reinforced by the existing preview-gated rendering (approve buttons only exist after a preview) and the native confirm dialogs that carry the manifest payload (size, SHA-256, destination, fingerprint). Scope boundary: B5 covers the workflow shell, the Basalt approval chain, and the backend-tab chrome; the runtime sub-panels and hardware telemetry stay B7 as the plan assigns them. The acquisition stage sections (`.model-library-*`) had no CSS rules at all and are structured on tokens in this batch. The stage intro leaves the workspace-panel gradient selector list — it is a header, not a panel — and the canonical block's duplicate workflow/runtime-nav colour rules fold into the base generation (one owner per rule, as B4 established). `policy-note` and its task-prerequisite variant move to `var(--evo-muted)`.
**Rationale:** Before this batch a stage carried up to two primary buttons (prepare + approve), so the green affordance did not distinguish "safe review" from "commit"; after the split exactly one primary per stage is always the gate. The acquisition sections rendered as unstyled divs between styled panels — visible evidence the page was half-recovered. The 409 status the server returns for ineligible-host previews is pinned as observed in the check rather than changed: an API status-code change is a contract change, not UI recovery.

## D-018 — B6: lineage exposed additively; category constrained in the UI, not the server

**Date:** 2026-12-08
**Decision:** The plan requires supersession history to be *presented*, but `GET /memories` dropped the lineage the store already preserves (`metadata_json.supersedes_memory_id`, `supersession_reason`, and the `memory_relations` rows). B6 exposes the first two as additive keys on each row — a read-side projection, not a contract change: existing fields keep their meaning, old clients ignore unknown keys, and no write path changes. Red/green was proven by stashing the backend change (both lineage tests error without it). The add form's category becomes a constrained `<select>` whose options mirror the form's own placeholder wording ("A fact, preference, project decision, or correction…") plus the categories in real use (demo seed + observed records); the server deliberately stays permissive (`max_length=80`), because inventing a server-side enum would be a backend contract change beyond UI recovery, and legacy records with arbitrary categories must keep rendering verbatim. Non-active records carry a status chip; superseded takes the warning family because supersession interrupts trust in a record. The shared metadata type-floor bump (9→10px) also touches run-row/event-card small text — accepted as one metadata family rather than special-casing the memory view.
**Rationale:** Presenting supersession history without exposing it would mean rendering a story the data cannot tell; exposing it additively is the smallest change that makes the plan's acceptance criterion true without touching write paths. The category constraint is placed where F-09 put it — the control — so the fix is visible in the UI while the API contract (and any future taxonomy migration) stays untouched. The harness-backend restart lesson (Python does not hot-reload; a check run can silently exercise stale server code) is recorded in 08-PROGRESS so future batches restart :8766 after Python changes.

## D-019 — B7: card-surface family grows; type owners stay single; dead-surface CSS rebased but not deleted

**Date:** 2026-12-08
**Decision:** B7 rebased the secondary generations (hardware telemetry, scheduler, experiments, workspace registry, task workspace browser) onto the unified language with three structural choices. (1) The canonical card-surface rule grew: `.history-chart`, `.aggregate-card`, and `.reconciliation-card` joined `.workspace-panel/.metric-card/.record-card/.event-card` so every card family shares one surface, border, radius, and shadow owner; the base generations keep geometry only. The canonical `.metric-card`/`.metric-track` partial overrides folded into the base generation (one owner per rule, as B4/B5 established). (2) Semantic families replace ad-hoc hex: pressure warnings take warning/danger/neutral-info tokens, healthy state and the LIVE chip take the accent family, failed experiment notes and command errors take danger, task-review warnings and unavailable states take warning, and the task-review focus outline takes the canonical accent instead of its leftover blue. (3) Type ownership stays single: the task-review "evidence-dense" readability block remains the sole owner of summary/small/body sizes, so the dead 9px declarations it superseded were folded out of the base generation rather than duplicated; every other rebased generation gets the 10px floor in place. Scheduler and registry inputs/focus now come from the canonical workspace-input rule with geometry kept in the base generation. Two scheduler classes that had no rules at all (`.execution-measurements`, `.scheduler-decision-history`) are structured on tokens, as B5 did for the acquisition stages. Scope boundaries: chat-shell chrome (activity container, dialogs, task launcher, project context) is deferred to B8's cross-cutting sweep; the `.project-checkout`/`.checkout-availability` row and chip classes belong to the dead `ProjectsWorkspace` surface (D-014) — their CSS is rebased and contract-pinned now, and deletion of the dead component plus its now-orphan rules lands with B8.
**Rationale:** Rebasing the generations in place keeps every surface honest about one language without inventing a parallel stylesheet; growing the shared card rule avoids seven copies of the same gradient. Folding the evidence-dense type block's superseded declarations prevents two owners arguing over the same rule. Leaving the dead surface's CSS rebased (rather than deleting mid-batch) keeps the stylesheet coherent until B8 removes the component and its rules together, and the contract tests pin its token state so B8's deletion is a reviewable diff rather than a guess. The check script's two races (response waits registered after the fetch already landed; a crashed run's stale checkout registration) were fixed in the test harness, not the product, and the pre-clean makes repeat runs idempotent.

## D-020 — B8: dead surface deleted end to end; type floor enforced at runtime; duplicate generations folded; remaining hex scoped out

**Date:** 2026-12-08
**Decision:** B8 closed the recovery with four structural choices. (1) The dead `ProjectsWorkspace` surface was deleted end to end in one commit — component, the 22 contract methods pinning its source strings (21 navigation + 1 secondary), and its orphan CSS generations — realizing the deferral recorded in D-014; live shared classes (`.checkout-search`, `.project-fields`, `.search-clear`, configuration-family rules) were computed from a dead-only vs live-only class diff before deleting, so only exclusively-dead rules went. (2) The 10px type floor is now enforced at RUNTIME, not just in the stylesheet: `check-b8-final.mjs` scans every visible element owning a direct text node at 1440/800/620 and fails on any computed size in (0,10)px; `font-size:0` icon-only states (rail nav-items, collapsed sidebar chrome — accessible names carried by aria-label/title) are excluded as intentional hiding rather than violations. The last 35 sub-10px declarations were bumped in place first. (3) Leftover duplicate generations were folded per the D-008 pattern: the chat-first sidebar/topbar generation's declarations fully shadowed by the conversation-first generation were deleted in place (sole owners kept: search margin, row hover, nav-icon size, `.main`), the chat generation's activity-card colour overrides folded (geometry stays), and the run-status chip's shadowed running/completed states folded out with failed→danger and cancelled→muted kept on the semantic families. Chat-shell chrome (activity card, launcher, dialog, danger button) rebased on tokens; the danger button's `!important` was removed once no competing generation remained. (4) Scope boundary: the remaining raw hex values are approximate token-family colours in older generations (sidebar/nav chrome, base button/input generations, wizard); a full token rebase of those is outside B8's plan scope and is recorded as the natural follow-up batch rather than squeezed into the closing milestone.
**Rationale:** Deleting the dead surface in one commit keeps the removal reviewable as a single diff (component + its pins + its rules), and the class-diff computation is what makes "only exclusively-dead rules went" verifiable rather than hopeful. Runtime floor enforcement converts the D-013 promise from a stylesheet convention into a checkable property; the 0px exclusion mirrors the established icon-rail pattern rather than weakening the floor. Folding shadowed duplicates removes the two-language ambiguity without any rendering change (the later rule already won), and every fold was validated by re-running all seven batch check scripts plus the B8 capture scan. The accessibility sweep found no gaps to fix: the dialog trap was already complete, focus-visible is global, and the token-pair contrast audit clears WCAG AA for normal text with margin (lowest pair 6.1).

## D-021 — Review corrections: lineage must name the record, evidence must show the result

**Date:** 2026-12-08
**Decision:** GPT-6's review of head `1809ad8a` produced four corrections, applied without touching API contracts, safety gates, or lifecycle semantics. (1) Supersession lineage now identifies the specific prior record: `GET /memories` gained one strictly additive field, `supersedes_memory: {id, content, status} | null`, resolved inside the same scope filter as the listing (an out-of-scope reference resolves to null and the UI keeps its reason-only narrative fallback — a lineage reference never leaks a record across scopes). The card shows the prior content as a 140-char snippet and a "View prior record" control that switches the status view to the prior record's status, clears the search, highlights the card on the accent family, and scrolls it into view; the highlight clears when the operator changes the view manually. (2) The B5 backends capture waits for the discovery responses (registered before the stage click — the B7 race lesson), then asserts the settled outcome: a real release catalog and installed section on success, an explicit UI error on failure, and never the busy state; the screenshot is full-page so the catalog result is visible. (3) The B6 lineage screenshot is taken on the active view before any filter switch, and the superseded-view chip evidence moved to its own capture reached through the lineage navigation itself — the check now exercises the new control instead of switching filters by hand. (4) The plan's responsive bands were restated at the settled D-010 boundaries and the type-scale entry notes the D-013 refinement, so the documents match the implementation and the decision record.
**Rationale:** A lineage that names only "a prior record" forces the operator to remember which record was corrected; naming it and navigating to it is what makes continuity traceable, and resolving in-scope keeps the additive field scope-safe. Waiting for the responses and branching on success/error is the honest way to capture a discovery result — a loading-state screenshot proves nothing. Capturing before the filter switch keeps each screenshot to one claim.

*D-022 through D-025 were drafted on the documentation handoff branch as D-007 through D-010 against the older documentation base; they are renumbered here so the decision identifiers stay unique.*

## D-022 — The deliverable is a working interactive application

**Date:** 2026-12-08

**Decision:** The UI/UX recovery must produce a runnable, interactive redesign in Evo's existing React/Vite desktop application. Static Figma designs, screenshots, and nonfunctional mockups are supporting references only and do not satisfy the mission.

**Rationale:** The user wants to explore and nitpick the design by actually using the application—navigating, opening details, editing, configuring, and testing workflows.

## D-023 — Preserve chat; redesign supporting workspaces

**Date:** 2026-12-08

**Decision:** Preserve the existing conversation interface and sidebar as the baseline. Concentrate the substantial redesign on non-conversation workspaces, making them coherent parts of the same product.

**Rationale:** The conversational simplicity is already close to the intended experience; the supporting pages are the areas that need to become understandable and useful.

## D-024 — Memory uses a three-level explorer

**Date:** 2026-12-08

**Decision:** Memory navigation has three levels: (1) a compact memory universe of collections/topics and counts, (2) topic exploration with subtopics and grouped records, and (3) individual memory inspection/editing with provenance, scope, confidence, freshness, and relationships. Do not render all records as graph nodes.

**Rationale:** The user approved this structure as the scalable way to organize a large, automatically maintained shared memory system.

## D-025 — Figma and MagicPath are optional references, not blockers

**Date:** 2026-12-08

**Decision:** Continue design refinement in the running Evo application. Figma may support visual exploration; the current Figma file is an early Memory-screen study, not a full prototype. MagicPath availability is not a prerequisite for Qwen to begin.

**Rationale:** The user wants to continue design work and start implementation without being blocked by prototype-tool rendering failures.


## D-026 — Memory tags are writable through the API and lineage-stable

**Date:** 2026-12-08

**Decision:** `POST /api/v1/memories` accepts an optional bounded tags list (at most 12 tags, 80 characters each; whitespace-only entries dropped, duplicates folded). Supersession inherits the prior record's tags unless the caller explicitly supplies a replacement list. The store and lexical search already persisted and matched tags; only the HTTP layer dropped them.

**Rationale:** The approved three-level Memory experience (D-024) organizes records into topics via tags. Without a writable tags field, user-added records could never carry topics and the collection level's grouping would be vacuous — a demonstrated workflow gap under D-006. Inheritance on supersession keeps a correction from silently erasing a record's topics. Additive only: clients that omit tags keep the previous behaviour, and the store contract for CLI/other callers is unchanged.

## D-027 — Client-authored sequential plans persist through the existing plan API

**Date:** 2026-12-08

**Decision:** `POST /api/v1/agents/plans` gains an additive authoring path: when `steps` (1–12 authored steps with title/description/expected_outcome/verification/verification_commands) are supplied together with a `title` and `summary`, the endpoint builds the same proposal shape the LLM path produces and persists it via `orchestration.create_plan` — no new endpoint, no second validation source. Every `create_plan` bound and the workspace command allowlist apply identically. Because creating an authored plan dispatches no provider work, the workspace dispatch gate does not apply at creation; the LLM proposal path keeps its gate unchanged, and approve/execute gating is untouched. Proposed plans remain immutable: changing steps means authoring a new plan.

**Rationale:** The approved Orchestration direction (10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md §4) requires a workflow editor whose save persists through a real supported API. Plan creation was LLM-proposal-only, so a user-authored workflow could not be stored — a demonstrated gap under D-006 (audit gap G2). Reusing `create_plan` keeps policy enforcement single-sourced; skipping only the dispatch gate is sound because no provider/execution work happens at creation. The backend execution model stays a bounded sequential plan, and the UI states that limitation explicitly instead of implying graph execution.

## D-028 — Coherence labeling uses only API-reported states; the Models hex rebase is deferred, not skipped

**Date:** 2026-12-08

**Decision:** F3 (Models + Hardware coherence) labels only what the backend actually reports. Hardware freshness is derived from the age of the sample on screen (LIVE/RECENT/STALE) with its sampled timestamp and per-metric source (nvidia-smi, /proc/meminfo, /proc/vmstat, PSI, /proc/stat, sysfs, /proc/loadavg); derived rates are labelled estimated and headroom is framed as a point-in-time estimate with no guarantee. The acquisition stage strip maps only the six job-API states (previewed/acquiring/completed/failed/cancelled/interrupted) and states that configure-activate-validate are separate workflows. The read-only hardware boundary is unchanged. The Models-page hardcoded-hex → `--evo-*` token rebase is deferred: accepted check `check-b5-models.mjs` pins `.model-workflow-step.active` to `#1d3023` (A7) and `.model-library-selection` to `--evo-surface-deep` (A9), so rebasing that block requires a coordinated update to an accepted color assertion. It is recorded as a follow-up, not silently dropped and not done by weakening the pin.

**Rationale:** Audit gap G6 asks for stage-honesty and live/cached/stale/estimated labeling "using only states the APIs actually report." Fabricating a richer stage machine (discovered/installed/configured/active/validated) the acquisition API does not track would misrepresent capability; mapping the real states and naming the uncovered ones is the honest reading. The functional coherence slice is additive and verifiable against live telemetry; the color rebase is a separate visual change that collides with an accepted assertion and deserves its own coordinated pass.

## D-029 — Settings coherence labels only real registry data; orientation stays the chat home (G5)

**Date:** 2026-12-08

**Decision:** F4 settings coherence is frontend-only over the real settings registry. The Basic/Advanced split is a presentation curation (everyday controls vs context/memory internals) in which every setting stays reachable in its view — no setting is hidden behind a mode that removes it and none is fabricated. The per-row origin chip is derived from the real `revision` field (Default at revision 0, Changed above it); the restart note is derived from the real `requires_restart` field (currently always false → "no restart"). Search filters the real registry by label/description/category/key. No UI-only controls are added — every control maps to a stored setting. Orientation honors G5: no metrics dashboard is built and the chat home remains the orientation surface; the heavily-tested chat surface is not cosmetically altered without a specific valuable gap.

**Rationale:** Audit gap G4 asks for search, purpose grouping, a basic/advanced split, inherited-vs-override display where data exists, restart flags, and honest unavailable states. The registry exposes `revision`, `updated_at`, `default`, `value`, `category`, and `requires_restart`, so origin and restart honesty are grounded in real data; the API does not expose config-file-vs-hardcoded provenance, so the UI says "Default"/"Changed" rather than implying a scope inheritance that does not exist. The accepted b4 journey and the settings contract pins (single-source dirty state, `Revision {item.revision}`, expected_revision flows, history disclosure, 10px type floor, no dead hex) are preserved exactly.

## D-030 — Accent family rebased green → soft violet by user direction; semantic green preserved

**Date:** 2026-12-08

**Decision:** The user (product owner) reviewed the F1–F4 handoff and directed a visual change: keep the dark theme, remove the green accent, use purple. A soft violet family (hue 255, lightness preserved, saturation scaled to keep the calm character; primary accent `#9681d7`) replaces the green accent ramp across all 99 hardcoded green hex values in `style.css` plus the `--evo-accent*`/`--evo-border-strong`/`--evo-muted`/`--evo-text` tint tokens. Semantic green is deliberately preserved where it means "operational/success" rather than brand accent: the online status dot (`#62b994`), the privacy dot (`#65b18e`), the completed-run family (`#a9d0b5`/`#3e6950`/`#1b2b23`… per D-016), and the `.configuration-notice` success banner (reverted to its original greens after the bulk rotation). This supersedes the D-028 deferral concern about coordinated pin updates: the accepted-check pins that encode the old accent (b2 A6, b3 A7/A7b/A8/C3, b4 A6/C4, b5 A7/A8/C3, b7 process-header/search-label/budget-strong) and the projects/secondary contract hexes were updated in the same pass, each replacement count-verified, and the dead-hex guard lists were checked for collisions (none). The chat base palette (blue-grey) is untouched — it is the preservation baseline.

**Rationale:** The user is the visual authority and gave a direct, specific instruction; the mission's "no cosmetic polishing" rule targets shallow restyling instead of substance, not user-directed visual changes. Rotating hue while preserving lightness/saturation relationships keeps every accepted structural assertion (borders, surfaces, type floors) intact, so the rebase is verifiable by re-running the full check suite rather than by re-accepting new layouts. Semantic green survives because success/operational states must stay distinguishable from the brand accent (design principle: no critical information by color alone; green=OK is a universal convention).

**Validation note (harness flake, stated not hidden):** during the post-rebase suite pass, `check-f2` failed twice with Chromium `ERR_FAILED`-flavored CORS noise on `/agents` fetches; instrumented re-runs showed every request reaching the server with 200 + `Access-Control-Allow-Origin`, and four subsequent clean runs passed. Root cause attributed to transient connection-level flakiness under sequential suite load in the harness, not the app; `Z1` was not weakened. One genuine latent race was fixed: C2 counted the plan-list row before the async list re-render after the view toggle; it now waits for the row first (count assertion unchanged).

## D-031 — Project delete is an honest hard delete with a conversation gate; confirmation carries the real count

**Date:** 2026-12-08

**Decision:** The user directed a "Delete project…" option in the project "..." menu. A hard `DELETE /api/v1/projects/{project_id}` was added (`expected_version` optimistic concurrency, consistent with archive/reactivate) with data-preservation semantics: conversations are user data and are never deleted implicitly — with conversations present the endpoint answers 409 naming the count and the move/delete guidance unless the caller explicitly passes `delete_conversations: true`; checkout rows are path registrations, so they are removed with the project while the folders on disk are never touched (asserted against the real FS in `tests/test_projects_delete_api.py`); workspace bindings cascade-delete (meaningless without the project) while configurations and revisions survive; task-workspace state RESTRICTs at the FK level and surfaces as an honest 409 instead of a 500. The UI confirmation dialog reuses the conversation-delete language, states the irreversibility, shows the real conversation count (best-effort fetch; the server is the source of truth), and offers an "also delete these conversations" checkbox; server guidance surfaces verbatim on conflict. The accepted b3 menu pin (3 items → 4) was updated in the same pass — a coordinated pin change justified by this user directive, same pattern as D-030. Archive was NOT repurposed as "delete": labeling a reversible lifecycle action as delete would misrepresent it.

**Rationale:** The mission requires redesigned controls to perform real supported actions while preserving user data; a destructive option without a gate would either destroy chat history silently or strand project-scoped conversations into unreachable views (project-scoped conversations are invisible in the global list by the scope-visibility contract). The gate makes the destructive path explicit and reversible-free only when the user confirms with eyes open.

**Validation notes (stated, not hidden):** (1) The mobile journey initially failed because Playwright's click auto-scroll races the menu's by-design scroll dismissal (capture-phase `scroll` closes the fixed-positioned menu; real taps do not produce that burst). The check now settles the drawer scroll before opening; app behavior is unchanged. (2) `Z1` filters the browser's generic console line for the deliberately-triggered 409, following the f2 check's expected-422 convention; the 409 content is still asserted verbatim (A6).

## D-032 — Provenance-tied project deletes tombstone via archive; task-workspace state cascades; blocker messages diagnose honestly

**Date:** 2026-12-08

**Decision:** The user hit the delete dead end immediately: a project whose workspaces carry `runtime_invocation_snapshots` rows (append-only provenance, delete-protected by architectural trigger) could not be deleted, and the generic IntegrityError message mislabeled the blocker as "task workspace state". `delete_project` now has two honest paths. **Hard path** (clean projects): confirmed conversations, then `task_workspaces` and `task_workspace_file_changes` cascade (no triggers protect them), workspace bindings, checkout registrations, and the project row. **Tombstone path** (provenance-tied): when invocation snapshots or binding history reference the project's workspaces, confirmed conversations are still removed and the project is archived through the existing lifecycle — it leaves the active list (the sidebar already filters `status=active`) while its record, workspaces, and every provenance row survive. The immutability triggers are never fought. The delete confirmation dialog states the caveat before confirmation ("Preserved runtime history is never deleted — if this project has any, it is removed from your list with its record kept instead"), and the IntegrityError safety net now says "dependent records" instead of misnaming task-workspace state. Response fields: `deleted` vs `archived` plus per-table counts.

**Rationale:** The append-only guarantees on snapshots/binding history are architectural invariants (RAISE(ABORT) triggers exist precisely so no code path deletes provenance); a delete feature that drops triggers internally would violate them from inside. Tombstoning achieves the user-visible goal (project gone from the workspace, conversations handled per the confirmed choice) without touching the invariants, and the dialog caveat makes the outcome honest before consent. The misleading message was a real defect: diagnosing the actual dependency is part of the contract.

**Validation:** `tests/test_projects_delete_api.py` extended 8 → 12 tests (tombstone via snapshots, tombstone via binding history, gate+flag interaction on the tombstone path, task-workspace/file-change cascade with lazy table init) — red first, then green. `check-v2-project-delete.mjs` re-run ALL GREEN with the new dialog copy; 192 desktop contract tests OK; harness backend restarted; `scripts/evo-validate.sh` exit 0.

## D-033 — Memory becomes a plotted three-level graph; the list explorer survives behind a toggle

**Date:** 2026-12-08

**Decision:** The user directed a Memory tab redesign: a plotted graph of circles with three levels (bottom = individual memories, middle = subjects, top = broad groupings like "projects, hardware, general info"), zoom in/out between levels, and a side panel revealing information on click. Four design questions were put to the user before implementation; their answers fixed the contract: (1) levels map to real stored fields — categories → tags → records (the user noted memories are created automatically rather than user-assigned, so tagless records group under an honest **Unsorted** bubble and topics are never fabricated); (2) **continuous semantic zoom** — one canvas, levels emerge from zoom depth (ratios of the fit scale: 1.0 categories, ≥1.5 subjects, ≥2.4 records); (3) **nested bubbles + relation lines**; (4) **graph as the primary surface with a Graph/List toggle** keeping the accepted B6/F1 list explorer and every management feature intact. The layout is hand-rolled SVG with deterministic radial containment — the desktop dependency set is unchanged and pinned by contract (adoption ladder: nothing installed solves nested-bubble semantic zoom; a graph library for one view is rejected). Lineage edges plot **supersedes only** — the memories API exposes that lineage per record; the schema's other relation types are not exposed and will not be faked. Priors outside the plotted status set render as faded ghosts labeled honestly. Interactions: wheel zoom (cursor-anchored, native non-passive listener), drag pan, +/−/reset buttons, double-click drills the camera into a bubble, click reveals the floating side panel (record detail with full provenance, category/tag aggregates).

**Real defects found and fixed during validation (app behavior, not check workarounds):** pointer capture on pointerdown retargeted compatibility clicks and swallowed node selection (capture now defers until a real drag); the panel as a flex child resized the canvas under the cursor and broke double-click drill (panel is now an overlay — zero layout shift); the overlay covered the zoom controls (height cap); the camera refit on every resize and reset user zoom when a panel opened (refit now only on data change or while untouched).

**Coordinated check updates (justified by the directive, same pattern as D-030/D-031):** b6/f1 gained a List-toggle click after entering Memory (the list explorer is no longer the default view); f1's C9 matcher tightened to an exact category name (substring "general" legitimately matches other checks' archived fixture categories); the new `check-m1-memory-graph.mjs` uses fixture-unique categories and superset assertions so it stays honest against any residue. Harness sample data was wiped per the user's same-day directive (backup preserved under /tmp/opencode); b1's pre-existing "seed first" guard stands, and b6 residue fixtures were archived.

**Validation:** `tests/test_desktop_memory_graph_contract.py` (dependency-set-in-variation pin, zoom constants, data-attribute contract, honest-copy pins, type floor, dead-hex scoped to M1 surface); `check-m1-memory-graph.mjs` 14 assertions ALL GREEN with 6 screenshots (far/mid/near zoom, record panel, category panel, list toggle); b6, f1, b8 re-run ALL GREEN; 128 contract tests OK; `scripts/evo-validate.sh` exit 0.

## D-034 — The Models page becomes a plotted browser; the approval chain survives inside entity cards

**Date:** 2026-12-08

**Decision:** The user directed an entire redesign of the Models page: "the specific area talking about qwen seems silly... a visually striking model browser and same with backends, with model icons and several bits of information on each model... i dont really wanna keep any part of the models page as is." Four design calls fixed the shape: (1) the Qwen-branded standalone deployment panel (four-step wizard) is deleted as a surface, but its approval-gated chain is NOT deleted as a capability — approval gates are binding product safety, so the chain lives inside entity cards: the Basalt backend card owns compatibility + install, the native Qwen4 card owns download + launch, and each card's step rail references the other's status honestly; (2) the browser plots only what discovery honestly finds — the Qwen4-35B-A3B family in two formats (native .basalt pack, GGUF) — with a visible note that additional model wiring appears as it is added; no fabricated catalog entries; (3) quantization options now come from the discovered quantization sets instead of a static list, fixing a real honesty bug: the old form offered Q3_K_M and Q5_K_M, which the repository does not ship; (4) icons are hand-rolled stroke SVG marks (ringed core for the Qwen family, faceted hex for Basalt, bolt-in-circle for llama.cpp, cylinder for discovered local binaries) — the desktop dependency set stays unchanged, pinned by contract. Discovered local backend binaries are listed as compatibility candidates labelled "not Evo-managed"; they are never presented as installable. The Runtime tab keeps its functional panels behind the new chrome (scope decision, disclosed to the user).

**Coordinated updates (same pattern as D-030/D-031/D-033):** `check-b5-models.mjs` DOM sections rewritten for the tabbar/card surface with a fresh context for the catalog section (the A section's unmounted llama.cpp card left an in-flight response that would have satisfied C's waits with stale data — the B7 race lesson, remount edition); `check-b7-surfaces.mjs` and `check-f3-models-hardware.mjs` selectors moved from `.model-workflow-step` to `.models-tab`; `test_desktop_navigation_contract.py` backend-install pins follow the moved code into `ModelsBrowser.tsx`; the disclosure sentence "Listing a backend does not execute or activate it." was restored verbatim in the llama.cpp card (it had been dropped in the move and the pin caught it).

**Validation:** `tests/test_desktop_models_contract.py` rewritten (15 tests: browser surface, hand-rolled marks, honest API-sourced info fields, honest copy, token-based dead-hex scope, dependency discipline) plus the surviving B5 safety pins (gates are the only primary buttons, preview-before-approve, confirm payloads, disabled preconditions) now reading the moved JSX; `check-m2-models-browser.mjs` 29 assertions ALL GREEN with 5 screenshots (models browser, native detail, backends, runtime, mobile); b5/b7/f3/m1 re-run green; 206 desktop contract tests and 1782 total tests OK; tsc + production build clean; `scripts/evo-validate.sh` exit 0.

## D-035 — The Models page becomes machine-first: installed inventory, HF browser, running control

**Date:** 2026-12-08

**Decision:** The user directed: "show all of my installed models in different locations... the browser to just be a list of models my hardware i can load from huggingface... see when a model is running and be able to start and stop it." Three capabilities fixed the shape, each with an explicit user ruling:

1. **Installed inventory** — read-only scan of known locations (Evo acquisition destination, Hugging Face cache, Ollama store) plus runtime-profile record paths. Detection covers Basalt packs, GGUF sets, safetensors repos, and Ollama manifests; empty cache shells are never reported as installed; symlinked directories are never traversed; the scan ledger and policy string are part of the response so the UI can disclose exactly what was covered. The user chose "known locations + records" over an editable-roots UI; a manually-placed model directory outside those roots is therefore invisible to the inventory (the running server that uses it is still visible via probe).
2. **HuggingFace browser** — backend proxy of the public models API with relevance ordering (download-order sorting buries official repositories under high-traffic GGUF mirrors that publish no parameter counts, blinding the fit estimate). Per-result fit estimates are weights-only (Q4 ≈ 0.6 B/param, BF16 = 2 B/param) against sampled free VRAM + available RAM, always labeled estimates; GGUF repositories without published counts say "unknown" honestly; network failure is an explicit 502, never a silent empty list. The user chose "browse + fit estimate": Evo does not download arbitrary HuggingFace models — rows link out.
3. **Running control with the ownership split** — the user first asked for "start and stop all my models on my machine," which collides with the binding boundary that Evo may supervise only its own child process groups. After the collision was surfaced, the user accepted the split: Evo starts models under its own management (profile policy + per-launch confirmation) and keeps full start/stop control; servers Evo did not start (this host's manual Basalt server on :8000) are probed read-only and shown with identity, endpoint, and the note that Evo will not signal them. No boundary change.

**Load gate policy:** a Load gate opens only when a saved runtime profile's `model_file` covers the scanned model path; otherwise the button is disabled with "No runtime profile launches this model". Launch keeps the approval chain: proposal preview (command, arguments, working directory, limitations) → confirm. The check never confirms a real launch.

**Folded, not deleted:** the two M2 acquisition chains (Basalt pack, GGUF) move into one collapsed "Evo-managed acquisition" disclosure; every gate string, confirm payload, and disabled precondition survived byte-identical. The gate family for the primary-button invariant gains `confirmLaunch` (the runtime-load confirm) — the invariant itself is unchanged.

**Grounded disclosure:** `model_deployment_api.py` is dead code on this branch (imports two modules that do not exist here; nothing imports it; the frontend never calls it). It was left untouched; cleanup is a separate decision.

**Coordinated updates:** `check-m2-models-browser.mjs` and `check-b5-models.mjs` open the disclosure before visibility-dependent card assertions (the cards moved, the assertions did not); new `check-m3-machine-models.mjs` branches every host-dependent assertion on live API truth; `test_desktop_models_contract.py` grows to 22 tests (machine sections, ownership copy, scan-scope disclosure, HF copy honesty, token discipline for the new families).

**Validation:** `check-m3-machine-models.mjs` 24 assertions ALL GREEN (4 screenshots); m2/b5/b7/f3/m1 re-run green; new `tests/test_model_browser_api.py` 15 tests (real tmpdir filesystem, real local HTTP servers for probes, mocked HF opener, real sqlite for profile records) red-first then green; 213 desktop contract tests and 1804 total tests OK; tsc + production build clean; harness restarted and all three endpoints smoke-tested against the real host (4 installed models, 1 probed foreign server, live HF search with a too_large verdict); `scripts/evo-validate.sh` exit 0.

## D-036 — The Models page is a console; Evo may stop a model server it did not start

**Date:** 2026-12-08

**Decision:** The user directed, twice in one message: "there is way too much information for models backends and runtimes. i want to just select a model i have on my select a backend and run them. with all the settings hidden. i want a start and stop for whatever model is running whether evo started it or not. i want to use evo as my software to manage my models... i want you to get qwen4 35b going with 256k context using basalt." Four calls fixed the shape:

1. **One screen, minimal information.** The Models tab is now a console: a large hero showing the selected model/backend/status, two picker rows (installed models; available backends), one prominent RUN/STOP action, and a compact running strip. The M3 detail sections (scan ledger, HF browser, runtime panels, per-row Load gates) are gone from the primary surface — the data still exists behind the APIs and the M2 acquisition chains still live in one collapsed "Evo-managed acquisition" disclosure with every gate byte-identical. Settings are hidden. 256k context is a pinned decision for the Basalt/Qwen4 profile, not a visible form field (llama.cpp gets a conservative 8192).
2. **Explicit reversal of the ownership boundary.** In M3 the user accepted a split: Evo could see foreign model servers but not signal them. This directive reverses that: Evo must be able to start and stop whichever model is running. Recorded as an explicit product-owner permission decision, **with my dissent noted**: "stop whatever is running" is exactly the class of request that can misfire if implemented as pattern matching against process names. The implemented boundary is deliberately narrow — resolve the exact PID that owns the verified listening port through read-only `/proc/net/tcp` + fd-inode ownership; require an HTTP model identity on that port; require a recognized model-server command line on that PID; require explicit per-action confirmation; send SIGTERM to that one PID only; never signal a process group for a foreign server, never `pkill`, never attach/ptrace. Evo-owned processes keep the existing verified process-group stop. No general remote-executor capability was added.
3. **Launch path.** The managed-runtime lifecycle could not serve Basalt: its seccomp process-group filter blocks the Python wrapper's engine child (diagnosed on the live host — API reported `unloaded`, no child process and no engine log, while the same argv run without containment loaded 19.6 GiB and placed 11.6 GiB on CUDA0). The console therefore starts the approval-pinned argv as a directly supervised Evo child process group (`start_new_session=True`, safe environment, durable log in `results/model-console-<port>.log`), with preview → fingerprint → `approved:true`, and stops it through the same exact-PID path. This is a bounded mechanism for the selected model/backend pair, not a generic shell.
4. **Live launch (user-requested, done).** Previewed fingerprint `7b666e0a…`; approved launch started pid 4035335 on :8000 with `--max-context 262144` and the pinned 34.4 GB `.basalt` pack. Verified: `/v1/models` reports `Qwen4-35B-A3B`, `status=loaded`, `n_ctx=262144`; GPU attribution 13,696 MiB; chat smoke `EVO_READY` (221 tok/s). The model was left running. **Update (2026-12-09, verified):** the :8000 listener is still this launch (pid 4035335, started Dec 8 16:53) but is orphaned (PPID 1) — no Evo backend supervises it, so the model-connections probe discloses that the current session did not start it. This remains the console's directly-supervised launch path, not a managed-runtime lifecycle launch; the Phase 6 acceptance gate is undemonstrated.

**Coordinated updates:** the 22-test models contract follows the moved code (`ModelConsole.tsx` + `ModelsBrowser.tsx`: the console surface, approval-gated run, narrow stop, token discipline; all six M2 gate strings and the primary-button invariant stay byte-identical); new 7-test `test_model_console_api.py` (red-first: real child process + real socket for stop, mocked Popen for approval gating); `check-m3-machine-models.mjs` converted from obsolete M3 DOM assertions to the machine-API contract; new `check-m4-console.mjs` is read-only and never clicks RUN/STOP on the live model.

**Validation:** `check-m4-console.mjs` 14 assertions ALL GREEN (3 screenshots) with the live server visible as RUNNING and STOP-enabled; m3/m2/b5/f3/b7 re-run green; 1810 tests OK; tsc + production build clean; harness restarted twice with headsup during implementation; `evo-validate.sh` exit 0. Final observed state: `Qwen4-35B-A3B` loaded, `n_ctx=262144`, 13,696 MiB GPU — not merely "launched".

## D-037 — Running model servers become selectable connections in the top-right dropdown

**Date:** 2026-12-08

**Decision:** The user asked: "now evo can see the running model i want it to connect to it aswell. can we make any running model available to the dropdown in the top right?" The top-right pill was a read-only health panel ("This panel reports the active connection; it does not change model or provider settings"). It is now a connection selector: opening it fetches `GET /hardware/model-connections` (read-only loopback probe filtered to OpenAI-compatible servers), and each running model gets a Connect button. Connecting requires explicit confirmation, then `POST /hardware/model-connections/connect` with `{endpoint, model_id, confirmed:true}`.

**Boundaries:** only loopback `/v1` endpoints are accepted (no arbitrary URLs — SSRF guard); the server's own `/v1/models` must confirm the requested model id; the pill, health record, and the live assistant provider all update together, so Evo chat genuinely routes to the selected server. The change is **session-scoped**: `EvoConfig` is frozen, so the endpoint applies an explicit in-place override and never writes config.toml; a backend restart restores the configured provider. The running server's ownership is shown next to each candidate ("not started by Evo"). The production instance on :8765 was not touched — only the local harness backend.

**Bugs found and fixed during implementation:** (1) assigning to the frozen config raised `FrozenInstanceError` → HTTP 500, which bypassed CORS and looked like a browser CORS failure; resolved with a documented `object.__setattr__` session override and a frozen-dataclass test. (2) The legacy provider appends `/v1/chat/completions` itself, so storing the `/v1` URL produced a double-`/v1` 404; the stored base is now the server root while the candidate display keeps the `/v1` URL. (3) The chat smoke test had to concatenate streamed token events (`"E"`, `"VO"`, `"_READY"`) rather than expect one contiguous string. (4) The acceptance check was made idempotent for an already-connected session; final verification restarted the harness so the real Connect click path was exercised. Seven test conversations created by chat smokes were deleted from the harness afterwards; no user data was removed.

**Validation:** `check-m5-connections.mjs` 7 assertions ALL GREEN (2 screenshots) — candidate listing, ownership disclosure, Connect click, health/pill update, active marker, and a real `EVO_READY` completion through Evo's own `/api/v1/chat`; m4/m3/m2/b5/b7/f3/m1 re-run green; `test_model_console_api.py` 8 tests (frozen config boundary included); 1811 total tests OK; tsc + production build clean; `evo-validate.sh` exit 0. Qwen4-35B-A3B remains loaded at 262144 context throughout.

## D-038 — Chat is the coding surface; the Activity tab and agent-run UI are removed

**Date:** 2026-12-09

**Decision:** Product directive: "chat is the coding surface; the Activity tab should not exist." Removed in `ac3b7cf1` (branch `feat/remove-activity-tab-ui`, −1451/+6): the Activity nav item (CAPABILITIES group), the agents view/route/breadcrumb, the in-chat conversation-activity panel, run polling, cancellation/approval handlers, `AgentsWorkspace`, `ConversationTaskReview`, `ConversationTaskLauncher` (dead code — never rendered), `PlanWorkflowView`, and `AuthorWorkflowForm`. The backend coding-agent, task-workspace, and plans APIs are unchanged; the bounded coding agent remains available through the CLI and backend contracts.

**Rationale:** Work-in-progress belongs in the conversation as tool results, not a parallel activity surface. The F2 orchestration editor (D-027) and the task-launcher chrome predate this directive and are superseded by it. The user wants Evo to be the one AI tool used for everything, including coding, inside chat.

**Companion capability (separate branch):** chat coding tools (`list_files`/`read_file`/`write_file`/`run_command`, scoped to the active project's checkout via the existing `Workspace` primitives) land on `feat/chat-coding-tools` @ `7cd4da54`, stacked on `fix/path-near-miss-tolerance`. There, `run_command` auto-approves argv matching `workspace.allowed_commands` (default python/python3/pytest/node/npm/npx/git; never shells) as a logged product decision overriding the per-command user-confirmation wording; per-command interactive approval is the named upgrade path, not built. A project without a directory auto-provisions `<name>-<8hex>` under the default parent (absolute config `workspace.root`, else `~/Projects`) with mandatory disclosure that the model must relay.

**Known residue:** inert `AgentPlan`/`TaskWorkspaceReview` type definitions and asserter chains in `Workspaces.tsx` (interleaved with live types) — separate hygiene pass. `check-f2-orchestration.mjs` targets the removed surface and cannot pass against HEAD.

**Validation:** `tsc -b && vite build` clean; HMR-served code verified free of dead references. The companion coding-tools branch and the test integration carry their own validation records (1773 / 1840 tests OK; `evo-validate.sh` green).

## D-039 — In-app start/stop of model servers and AI configurations; deployment-UX requirement adopted; orphan branch retired

**Date:** 2026-12-09

**Decision (user directive):** The user does not want to depend on a third-party app to start or stop Qwen4 with Basalt: Evo must be able to start and stop AI configurations / model servers in-app. The M4 model console (approval-pinned launch; confirmed exact-PID stop) is the baseline capability and lands on main with the ui-recovery lineage. The next hardening targets, in order: (1) supervised console launches that survive or honestly report a backend restart instead of silently orphaning (the live :8000 process, pid 4035335, launched 2026-12-08, is currently PPID 1); (2) a start/stop surface tied to AI configurations, so a configuration backed by a launchable local runtime can be started and stopped from its own view rather than only from the Models console.

**Adopted requirement (was orphan-branch-only):** The user-approved 2026-12-05 deployment-experience requirement now lives in `ROADMAP.md` (Phase 6): the normal workflow is one model selection plus one approval; users must never be required to fill backend selectors, executable paths, launch arguments, GPU-layer counts, KV-cache types, or context fields in the ordinary path; advanced controls are optional; a model is never reported ready merely because files downloaded or a process started.

**Orphan branch disposition:** `fix/model-identity-verification-closure` @ `959f0d74` (2026-12-05, unmerged, +3512 lines: model identity verification with /proc evidence plus the automated model-library deployment orchestrator) is retired without merge. Its approved requirement is preserved above and in the ROADMAP; its model-identity-verification work is a cherry-pick/review candidate if the Phase 6 Evo-managed gate resumes. The main-repo worktree carrying that branch holds another session's uncommitted change and was left untouched.

**Implementation status (2026-12-09, engineering progress — not acceptance):** Both hardening targets are implemented, validated, and merged to main. Target (1): durable `model_server_launches` tracking plus a read-only honest reconciliation endpoint (`GET /api/v1/hardware/model-console/launches`) reporting supervised / orphaned / stopped with pid-reuse and zombie safety — merge `5abe69bd` (branch `feat/supervised-model-launch`). Target (2): a read-only configuration-runtime resolver (`GET /api/v1/configurations/{id}/runtime`: schema-2 loopback model components only; honest status precedence launch-record > unrecorded-listener > nothing; launch plan only on unambiguous model match) plus a Backing-runtime start/stop strip in the AI Configurations view reusing the console's approval-pinned launch and confirmed exact-PID stop — merge `8ef1e01b` (branch `feat/configuration-runtime-controls`). Validated on both branches: focused real-boundary suites, full 1820-test suite, `evo-validate.sh` green, architecture guard clean, startup wiring covered by integration tests (`tests/test_model_runtime_startup_wiring.py`). The pre-existing :8000 orphan (pid 4035335) predates tracking: no Evo record exists for it, it remains probe-visible, and it can only be stopped via the explicit foreign-server override. Independent Kilo review of both revisions is pending (pre-merge gate waived by the user, solo-dev); formal product acceptance remains with the Vision Officer.
