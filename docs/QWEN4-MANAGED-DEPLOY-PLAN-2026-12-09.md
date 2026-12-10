# Qwen4-35B-A3B Managed Deployment Plan — Morning Approval (prepared 2026-12-09)

**Purpose:** one-decision approval plan for the Phase 6 managed-deployment
benchmark on this machine (RTX 5070 Ti 16 GB, 30 GiB RAM, Ryzen 7 9800X3D).
Prepared read-only overnight; **nothing was downloaded, launched, stopped, or
modified tonight.** Execution waits for explicit morning approval
(D-039: one model selection plus one approval; no field-filling in the
ordinary path).

## Current state (verified read-only, 2026-12-09)

### Model artifact — already on disk, nothing to acquire

- Pinned artifact: `jesdga/Qwen4-35B-A3B-Basalt` @ revision `6c7102b3`
  (directory `6c7102b35b5ab96076652f771ad25fb6df8d5062`), file
  `Qwen4-35B-A3B-NVFP4.basalt`.
- On disk at `/mnt/evo-ssd/evo/models/jesdga--Qwen4-35B-A3B-Basalt/6c7102b35b5ab96076652f771ad25fb6df8d5062/Qwen4-35B-A3B-NVFP4.basalt`,
  dated Dec 6 13:07, size **34,384,266,479 bytes — exactly the pinned
  `_MODEL_SIZE`**.
- Pinned SHA-256 (code constant): `bf3508be2b110236fe6142182821ef774a7dce3fa18f0c5dc94cd7c49d2531fb`.
  Not re-hashed tonight (a 34 GB read was out of scope for the software-only
  pass). The launch flow re-verifies size + full SHA-256 + `BASALTMF` v2
  header before any execution. Optional pre-verification command:
  `sha256sum /mnt/evo-ssd/evo/models/jesdga--Qwen4-35B-A3B-Basalt/6c7102b35b5ab96076652f771ad25fb6df8d5062/Qwen4-35B-A3B-NVFP4.basalt`
- Provenance (Hugging Face API, fetched 2026-12-09): public repo,
  license **Apache-2.0**, base model `Qwen/Qwen4-35B-A3B`, library
  `basalt`, tags qwen4/moe. Repo HEAD has moved since acquisition
  (`4fb875b2...`, lastModified 2026-12-09T03:27Z; the repo now also lists an
  `MXFP8` variant). The code pins the acquisition revision, and the on-disk
  revision directory matches it, so the managed run deploys the reviewed
  artifact, not a moving target.

### Backend — Evo-managed install complete, never executed

- `/mnt/evo-ssd/evo/backends/basalt/0.7.0/.evo-basalt-install.json`:
  archive SHA-256 `a07e227d...fed00c80` (matches the pinned
  `_BACKEND_SHA256`), binary
  `/mnt/evo-ssd/evo/backends/basalt/0.7.0/basalt-v0.7.0-linux-x64/bin/basalt`,
  expert profile `.../data/profiles/qwen4exp-40x256.prof`,
  `binary_executed: false`, `runtime_activated: false`, installed
  2026-12-06T18:42:51Z.
- The user's custom backend (`/home/deviant/basalt/basalt-v0.7.1-linux-x64`,
  serving the orphaned `:8000` process) is **separate** and untouched; the
  managed line uses only the Evo-managed v0.7.0 installation.

### Storage

- `/mnt/evo-ssd`: 916 G total, 273 G used, **597 G free** — ample margin;
  no download is required for any option below.

### The blocking resource decision: the orphaned `:8000` server

- Identified read-only tonight: PID 28603/28636, basalt **v0.7.1** serving
  the same Qwen4 NVFP4 model from `/home/deviant/basalt` at 256k context,
  `--max-running 1`, started 2026-12-08, **no Evo backend supervision**
  (predates durable launch tracking; the roadmap records it as handled
  "until it is stopped or restarted").
- Point-in-time measurements tonight: **MemAvailable 4.1 GiB of 30.7 GiB**;
  GPU **15,068 / 16,303 MiB used**. The live deployment host gate requires
  **≥ 18,500 MiB available RAM** at launch, and GPU attribution needs the
  workload to actually land on the GPU.
- **Therefore the managed benchmark cannot pass its host gate while the
  orphaned server holds ~26 GiB RAM and ~15 GiB VRAM.** Decision options
  (your call; nothing is signalled tonight):
  1. **Stop the orphaned server yourself** (recommended): frees the RAM and
     VRAM the managed run needs. It is your process; the roadmap anticipated
     this stop-or-restart decision.
  2. Use the D-036 narrow exact-PID console path (verified socket ownership +
     HTTP model identity + recognized command line + explicit confirmation +
     SIGTERM to that one PID only), if you prefer the in-product route.
  3. Defer the benchmark; the software-side Phase 6 work proceeds regardless.

## Approved-run book (after the decision + your approval)

1. **Preview (read-only):** `POST /api/v1/hardware/basalt/deployment/preview`
   re-checks the host gate, model-file identity (size + full SHA-256 +
   `BASALTMF` v2 header), backend binary + expert profile presence, and
   returns a fingerprinted proposal with a 5-minute expiry. No download, no
   execution.
2. **One approval:** you approve the exact fingerprint shown. Per D-039 you
   fill nothing: the configuration is pinned (conservative first target per
   the roadmap — `--max-context 8192`, `--kv int8`, `--max-running 1`,
   `--ram-reserve-mib 2048`, `--ple-io direct`, `--vision dynamic`, expert
   profile).
3. **Managed launch:** digests re-verified, host gate re-checked, runtime
   launched on an isolated ephemeral port through the managed lifecycle. The
   launch flow then enforces the full identity chain — live process +
   guardian verification (start-ticks defeat PID reuse), approved model path
   in the live `/proc` cmdline, per-iteration readiness re-verification,
   `/v1/models` read only from the verified loopback runtime, bounded
   `EVO_READY` smoke, the Qwen4 `TAIL-MARK-777` long-prompt tail-integrity
   test, GPU memory attribution to the verified process group, and a final
   pre-activation identity re-check. **Batch B1 tonight adds the behavioral
   test coverage for every one of these gates** (real workload process
   verified through real `/proc`; landed as `a7f7f5be`).
4. **Evidence + measurement:** activation is evidence-bound
   (`active_model_runtime` carries the evidence JSON + proposal id);
   bounded smoke/tail results and GPU/RAM attribution are recorded.
5. **Stop** through the managed lifecycle; results are compared against the
   roadmap's baseline notes (the 27B CPU-offload run and the prior Qwen4
   1.5B GPU run) with measurement-quality caveats.

## Explicitly out of scope for the morning run

- Context expansion beyond 8192 (bounded follow-on experiments; the
  managed-runtime proposal/confirm, benchmark, and context-sweep surfaces
  are already live — see `docs/PHASE6_CONFIGURATION_CANDIDATE_WORKFLOW.md`).
- GGUF deployment of any repository (the GGUF launch router is orphaned —
  see `docs/PHASE6-IDENTITY-AUDIT-2026-12-09.md`, Finding 2; your decision
  gates any revival).
- The `MXFP8` variant or re-acquisition at the moved repo HEAD.
- The second-model/backend demonstration (separate approval; B6 prepares
  software side only).
- Anything touching the user's custom v0.7.1 backend or its `serve.sh`.

## Limitations of this plan

- SHA-256 of the 34 GB pack was not re-verified tonight (size + revision +
  code pins verified instead); the launch flow re-hashes before execution.
- RAM/VRAM figures are point-in-time readings from tonight; re-measure at
  approval time.
- No launch was executed or attempted tonight; the runbook above reflects
  source review of the live `basalt_deployment_api.py` implementation at
  `main` `95e4e689`, not an observed run.
- Desktop UI path confirmed by source read tonight:
  `desktop/src/ModelsBrowser.tsx` calls Basalt preflight (line 196), Basalt
  model-acquisitions listing (line 202), deployment preview (line 276), and
  approve+launch (line 289). The morning run can be driven from the Models
  browser UI or directly against the API. No browser runtime check was
  performed tonight.

