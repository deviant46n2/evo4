# Autonomous UI/UX Recovery — Progress

**Status:** Audit complete; baseline captured; implementation batch 1 (shell/tokens/navigation) not yet started.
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

## Not yet done

- Batch B1 (shell, tokens, navigation truthfulness, responsive fix) and all subsequent batches B2–B8.
- Frontend executable checks (currently none exist; plan adds them proportionately from B1).
- Full `scripts/evo-validate.sh` milestone runs (first at end of B2).
- Independent review pass.

## Current blockers

None. Local runtime and browser automation availability are resolved (isolated harness + Playwright in `/tmp/opencode/evo-ui-harness`).

## Handoff

1. Read root `AGENTS.md`, this directory's `AGENTS.md`, `IMPLEMENTATION-AUDIT.md`, `IMPLEMENTATION-PLAN.md`, `09-DECISIONS.md`.
2. Harness for runtime work (recreate if `/tmp` was cleared): backend `python /tmp/opencode/evo-ui-harness/serve.py` (worktree source, port 8766, cwd = worktree root); frontend `cd desktop && VITE_EVO_API_BASE=http://127.0.0.1:8766/api/v1 npm run dev -- --port 5173 --strictPort`. Never bind 8765/4173 (running instance).
3. Capture/compare with `docs/autonomous-ui-rework/tools/capture-ui-baseline.js` (Playwright installed at `/tmp/opencode/evo-ui-harness`).
4. Next action: implement batch B1 per `IMPLEMENTATION-PLAN.md` §4, validate per §5, update this file and `09-DECISIONS.md`, commit.

Do not treat documentation or audit as implementation or acceptance.