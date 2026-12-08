# Autonomous UI/UX Recovery — Progress

**Status:** Audit complete; baseline captured; batches B1–B3 implemented and validated; B4 next.
**Implementation branch:** `experiment/qwen-autonomous-ui-recovery` @ `317114b9` (from `experiment/qwen-autonomous-ui-recovery-docs`).
**Last updated:** 2026-12-08

## Mission

Deliver a substantial, cohesive recovery of Evo's desktop UI/UX. See `00-MISSION.md` and `01-PRODUCT-VISION.md`.

## Completed

- Workspace established: isolated worktree at `/home/deviant/Projects/evo4-ui-recovery`, branch created from the docs branch; main checkout and all pre-existing worktrees untouched (main checkout carries unrelated uncommitted WIP that was preserved).
- Full brief read (`00`–`09`, scoped `AGENTS.md`) plus `docs/UI-UX-INTERACTION-SPEC.md`.
- Isolated runtime harness stood up without touching the running instance: worktree-source backend on `127.0.0.1:8766` (gitignored `results/` store), Vite dev frontend on `:5173` pointed at it via `VITE_EVO_API_BASE` (origin inside the API's existing allowlist). Harness script: `/tmp/opencode/evo-ui-harness/serve.py`.
- Demo data seeded and representative projects/conversations created through the public API.
- Source audit of the whole frontend (7 TSX files, ~9.8k lines; `style.css` 1054 lines) and API surface (~60 endpoints) mapped.
- Baseline captured with Playwright at 1440×900, 1280×800, 1024×768, 820×1180: 16 screenshots + machine-readable results, **0 console/page/network errors**. Evidence committed at `docs/autonomous-ui-rework/evidence/baseline/`; capture script at `docs/autonomous-ui-rework/tools/capture-ui-baseline.js`.
- `IMPLEMENTATION-AUDIT.md` written: findings F-01…F-10 with severity, evidence, facts vs assumptions, workflow traces, recommended order. Headline findings: critical dead responsive band 621–850px (cascade collision + dead scope-control CSS + no expand affordance); stylesheet is two stacked generations with a partial token set; breadcrumb scope leakage onto global views; empty SYSTEM nav group; no frontend tests.
- `IMPLEMENTATION-PLAN.md` written: consolidated token design system, three responsive modes, eight outcome batches (B1 shell/tokens/nav → B8 polish), per-batch validation loop, risk register.
- **Batch B1 implemented and validated** (shell, responsive recovery, navigation truthfulness, first stylesheet fold):
  - Responsive modes settled at the existing band boundaries (≥851 full sidebar, 621–850 icon rail with overlay expansion, ≤620 drawer) — D-010. One canonical responsive block in `style.css` now owns all `.sidebar` width/state rules; four scattered competing generations' rules deleted or folded in place (D-008 applied).
  - The 621–850 band is no longer a dead hybrid: 68px icon rail plus a visible hamburger toggle whose overlay reuses the drawer contract (backdrop, Escape, focus return, labels restored). Rail hides text-only sections (conversations list, More tools) and restores them in the overlay — D-011.
  - Navigation truthfulness: empty SYSTEM eyebrow deleted (it rendered no content and was hidden by positional CSS); "More tools" badge derived from the real item list; breadcrumb project/workspace scope shown only for the scope-aware views (chat, agents, memory) — D-012.
  - First token fold: dead chat-first `:root` deleted; shell chrome (sidebar, topbar, brand, selected rows, drawer shadow, backdrop) references the unified `:root` tokens; nav item/label type bumped to the conversation-first scale.
  - Contract tests updated where they asserted dead CSS or removed DOM (`.mobile-scope-controls`, SYSTEM eyebrow, band rail selectors) — assertions rewritten to the shipped contract, not weakened.
  - Evidence: `docs/autonomous-ui-rework/tools/check-b1-shell.mjs` (Playwright, real browser, fixture conversation via public API) — 19/19 checks PASS at 1440/820/600; `tests/test_desktop_navigation_contract.py` 129/129 OK; `cd desktop && npm run build` succeeded; capture run at 1440/1280/1024/820 produced 17 screenshots with 0 console/page/network errors; 820 rail, 820 overlay and 1440 desktop shots visually reviewed.
- **Batch B2 implemented and validated** (chat, transcript, composer):
  - Semantic banner tokens: one warning/danger border/bg/text pair in `:root` shared by turn recovery, the error banner, completion warnings, and approval cards; the approval card shifts slightly toward the unified amber so all interruption surfaces share one identity — D-013.
  - Composer hierarchy: send affordance on the accent token with dark ink and an explicit disabled state (was leftover blue, no disabled styling); composer footer type 9→10px; completion metadata 10→11px; message-body floor re-confirmed live (14px desktop, 13.5px mobile).
  - Live-region fix: the dead ≤620 generation hid the last composer-footer span — the turn-status live region when idle — with `display:none`, which also drops it from the accessibility tree; an equal-specificity later rule in the canonical block restores it. Verified by source contract plus a live cascade probe at 620px (content-bearing span computes `display:block`).
  - Check-script honesty fix: the first A4/A6 color assertions `parseFloat`-ed rgb strings, making A4 a false green (`NaN !== NaN`); replaced with raw computed-style reads before shipping any claim.
  - Evidence: `docs/autonomous-ui-rework/tools/check-b2-chat.mjs` + `tools/seed-b2-transcript.py` — 19/19 runtime checks PASS at 1440/620 (100→120 pagination, clipboard copy, focus ring, send disabled/enabled bounds, honest transport-failure banner + dismiss, markdown export download with file-content assertion); `tests/test_desktop_chat_contract.py` 5/5 OK; 7 screenshots at `docs/autonomous-ui-rework/evidence/b2/` with 0 console/page errors; desktop transcript, error banner, and mobile pair visually reviewed.
  - Milestone validation at B2 closure: `bash scripts/evo-validate.sh` completed successfully (Python 1698/1698 under the canonical `PYTHONPATH=src` invocation, compilation, shell syntax, desktop production build, git whitespace).
  - Limitations: the harness backend rejects sends in <200ms, so React batches the sending render with the error render and a non-empty turn status never paints at any width; the cascade fix is therefore proven by probe + contract, not by a sending-state screenshot. Welcome starters (plan: optional, non-blocking) deliberately skipped. Shadowed `.message-content` generations inside the minified base line left in place (full line-1 fold is a B8 polish candidate).
- **Batch B3 implemented and validated** (projects, project-scoped conversations, workspace registry checkout disclosure):
  - Project surfaces on the unified token language: the create/connect wizard dialog (surface, inputs, focus ring on the shipped composer green, source cards, accent submit with dark ink, danger-token validation errors), the floating project/conversation action menu (raised token surface; menu items now keep the global accent focus outline instead of `outline:none` + a blue inset ring), and sidebar project rows (nav type scale 12px, nav hover/selected conventions, accent selection dot geometry left to the B1 canonical rule).
  - Dead generations folded in place (D-008): the `.project-context` selector family, the details/summary project-menu variant, the in-sidebar conversation generation (`.project-conversations-*`, `.project-conversation-*`, `.project-archive-toggle`, `.project-search-wrap`), `.project-navigation-manage`, the shadowed blue composer-focus and settings-focus declarations, and the base selected-row/dot declarations superseded by B1. Production CSS bundle 101.19 kB → 98.09 kB.
  - Cascade-collision fix with cross-view impact: the base-generation `.inline-actions button` blue beat the canonical `.quiet-button` language on specificity (0,1,1 over 0,1,0), so every quiet button inside an inline-actions container rendered dead blue; the base rule now excludes quiet buttons. Found by the B3 registry capture, fixed in the shared button layer, pinned by contract — D-015.
  - Approval-card token collision resolved: the canonical-block hex override (`#8b7549`/`#29251c`) cancelled the D-013 warning tokens on a later same-specificity rule; the override is deleted so the token rule is the last word.
  - Checkout availability truthfulness: the workspace registry previously filtered checkouts to `available` at load and hid the rest silently. It now keeps every loaded checkout, offers only available ones in the form, and states the withheld count ("1 registered checkout is not offered because it is not currently available."); submit-time availability validation is unchanged.
  - Evidence: `docs/autonomous-ui-rework/tools/check-b3-projects.mjs` — 25/25 runtime checks PASS at 1440/620 (wizard validation states incl. whitespace-triggered errors, create→expand→chat-in-project flow, project menu, real-FS checkout disclosure via register→vanish→refresh, drawer label restoration, mobile wizard fit); 8 screenshots at `docs/autonomous-ui-rework/evidence/b3/` with 0 console/page errors; wizard, scoped sidebar, menu, disclosure, and mobile shots visually reviewed. `tests/test_desktop_projects_contract.py` 11/11; combined frontend contracts 145/145; `cd desktop && npm run build` succeeded. Fixture handling is idempotent (previous B3 fixture projects archived, checkout rows unregistered, fixture directories reset) and was proven by a second consecutive green run.
  - Limitations and deferred findings: `desktop/src/ProjectsWorkspace.tsx` (1404 lines) has no importers and is tree-shaken out of the bundle — a dead parallel implementation whose checkout-management UI (edit metadata, unregister, refresh availability) is not reachable in the live app; deleting it plus its CSS block is deferred to B8 with owner visibility (D-014). The live checkout gap (registration exists via the wizard/project menu; management does not) is recorded, not newly built. Menu keyboard navigation (focus management, arrow keys) is not implemented — B8 accessibility sweep. The `.new-chat` dead-CSS generation is sidebar chrome and folds with the B8 sweep. Configuration filter chips and the remaining registry form chrome stay blue-generation until B4/B7.

## Not yet done

- Batches B4–B8.
- Independent review pass.

## Current blockers

None. Local runtime and browser automation availability are resolved (isolated harness + Playwright in `/tmp/opencode/evo-ui-harness`).

## Handoff

1. Read root `AGENTS.md`, this directory's `AGENTS.md`, `IMPLEMENTATION-AUDIT.md`, `IMPLEMENTATION-PLAN.md`, `09-DECISIONS.md`.
2. Harness for runtime work (recreate if `/tmp` was cleared): backend `python /tmp/opencode/evo-ui-harness/serve.py` (worktree source, port 8766, cwd = worktree root); frontend `cd desktop && VITE_EVO_API_BASE=http://127.0.0.1:8766/api/v1 npm run dev -- --port 5173 --strictPort`. Never bind 8765/4173 (running instance).
3. Capture/compare with `docs/autonomous-ui-rework/tools/capture-ui-baseline.js` (Playwright installed at `/tmp/opencode/evo-ui-harness`).
4. Next action: implement batch B4 per `IMPLEMENTATION-PLAN.md` §4, validate per §5, update this file and `09-DECISIONS.md`, commit. Acceptance scripts (expect the harness on :8766/:5173): B1 `docs/autonomous-ui-rework/tools/check-b1-shell.mjs`, B2 `check-b2-chat.mjs` (seeds its own fixture), B3 `check-b3-projects.mjs` (seeds/resets its own fixtures; all `NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules node …`).

Do not treat documentation or audit as implementation or acceptance.