# Phase 6 Identity & Deployment-Line Audit (2026-12-09)

**Method:** read-only source review of `main` at `95e4e689` plus the retired
`fix/model-identity-verification-*` lineage, performed during the 2026-12-09
overnight software-side pass (`docs/NIGHT-PLAN-2026-12-09-PHASE6-SOFTWARE.md`,
batch B1). No hardware, download, or running-instance interaction.

## Finding 1 — The retired closure lineage is superseded, not missing

The roadmap records the retired `fix/model-identity-verification-closure`
branch's work as a "cherry-pick/review candidate if this gate resumes." This
audit resolves that candidate: the lineage's model-identity design
(commits `7fb7909f`..`ac4016cb`, 2026-12-05) was **independently
reimplemented and extended on the live product path** in
`src/evo_core/basalt_deployment_api.py` (launch endpoint). The live Basalt
launch flow already enforces, in order:

1. explicit approval, fingerprint match, proposal expiry, and an atomic
   single-claim (`UPDATE ... WHERE status='previewed' AND fingerprint=?`);
2. re-verification of the model and backend SHA-256 digests after approval;
3. host resource-gate re-check at launch;
4. live process identity through the public `verify_runtime_process_identity`
   and `verify_guardian_identity` contracts (start-ticks defeat PID reuse;
   process-group/session must match the approved launch);
5. the approved model path must appear in the live `/proc/<pid>/cmdline`;
6. a readiness loop that re-verifies process and guardian identity every
   iteration, and reads `/v1/models` only from the verified live loopback
   runtime (the identifier source, never a guess);
7. bounded inference smoke (`EVO_READY`) and the Qwen4 long-prompt
   tail-integrity test (`TAIL-MARK-777`);
8. post-inference and pre-final-activation identity re-checks;
9. GPU memory attribution to the verified Evo-owned process group, with
   attribution failure refusing activation;
10. evidence-bound activation (`active_model_runtime` carries the evidence
    JSON and proposal id), and fail-stop with runtime teardown on any
    verification failure.

**Recommendation:** retire the five-branch lineage without merge (the
roadmap already records retirement; this audit supplies the supersession
evidence). Do not cherry-pick it.

## Finding 2 — The GGUF deployment launch router is orphaned

`src/evo_core/model_deployment_api.py` (`build_model_deployment_router`:
fit-preview + launch for the GGUF/llama.cpp path) is **not mounted** in
`src/evo_core/api.py`, has no importers anywhere in `src/`, `tests/`, or
`desktop/`, and no test file. Live adjacent surfaces:

- GGUF acquisition endpoints are mounted directly in `api.py`
  (`/api/v1/hardware/model-acquisitions*`) and are reachable;
- the read-only planning endpoint `/api/v1/hardware/model-deployment-plan`
  is mounted in `api.py`;
- the live deployment/launch path is the pinned Qwen4 Basalt line
  (`basalt_deployment_api.py`);
- the model-console connection line (`model_console_api.py`) provides
  session-scoped connections to any confirmed loopback server (D-037).

**Product reality:** GGUF discovery/acquisition works end-to-end; GGUF
deployment launch is unreachable; Basalt pinned-pack deployment is the live
launch path. The orphaned router also predates the identity design above —
if the GGUF deployment line resumes, its launch flow must be reworked to the
live line's verification standard before mounting.

**Decision needed (Vision Officer):** (a) retire `model_deployment_api.py`,
(b) rewire and bring it to the live identity standard when the GGUF
deployment line resumes, or (c) keep it dormant with an explicit marker.
Not acted on unilaterally tonight.

## Finding 3 — No allowlist expansion is needed

The closure lineage added private cross-package import allowlist entries
(`model_deployment_api` → `runtime_lifecycle._verify_runtime_process` /
`_verify_guardian`). Current `main` exposes the public wrappers
`verify_runtime_process_identity` / `verify_guardian_identity`, which the
live Basalt line uses. Any resurrection of the GGUF launch router must use
the public contracts; the allowlist stays at its current size
(per `AGENTS.md`: exceptions are removed when consumers move to a public
contract).

## Finding 4 — Console line conforms to the identity requirement

`build_connection_router` validates loopback-only `/v1` endpoints, requires
explicit confirmation, confirms the model identifier against the server's
own `/v1/models` before rebinding, and is session-scoped: nothing is written
to `config.toml` or runtime profiles. This is consistent with D-037 and the
roadmap requirement that identifiers are never guessed or written into
profiles.

## Finding 5 — Test gap closed tonight (B1)

The Basalt launch verification chain had **zero behavioral tests** — only a
route-registration assertion in `tests/test_basalt_deployment_api.py`.
B1 adds `tests/test_basalt_deployment_launch.py`: activation with full
evidence through the real OS boundary (real workload process verified
through real `/proc`), identity drift at the gate, live-cmdline model-path
mismatch, process death during startup, pre-final-activation re-check,
smoke failure, tail-integrity failure, GPU-attribution gate, post-preview
hash change, host-gate regression, and the approval/expiry/fingerprint/
claim guards.

## Unchanged remaining work

Hardware-side Phase 6 items are unchanged and remain pending morning
approval: the Qwen4-35B-A3B acquisition/deployment benchmark on the RTX
5070 Ti (B5 prepares the exact plan, including the pre-existing local
`.basalt` artifact facts recorded read-only tonight) and the second
model/backend demonstration.
