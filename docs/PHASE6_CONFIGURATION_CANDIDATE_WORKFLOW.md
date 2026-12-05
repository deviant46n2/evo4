# Phase 6 controlled configuration-candidate experiments

Evo deliberately separates candidate generation from runtime execution. Candidate
generation is read-only; candidate application creates an unsaved profile draft.
There is no autonomous optimizer that changes a live runtime or launches a
Cartesian sweep without user review.

## Controlled candidate workflow

1. Select a saved llama.cpp profile and request its bounded experiment candidates.
   The planner emits at most twelve deterministic one-factor/pairwise hypotheses.
   It records the baseline estimate, assumptions, unknowns, and candidate
   estimates. It does not edit a saved profile or execute a candidate.
2. Expand **Review exact argv tokens** on the candidate row. Review the exact
   argument vector as separate tokens, not as a shell command. Check that model
   path, executable, port, and all unrelated flags remain correct. Capability
   hints from a backend help probe are not proof of model compatibility.
3. Choose **Load into new profile**. This fills an unsaved draft and clears the
   selected saved profile identity. Save it as a separate profile; do not
   overwrite the baseline profile. Review the saved profile and its estimate.
4. Use the normal managed-runtime proposal flow for that candidate profile.
   Evo fingerprints the exact profile, executable argv, working directory,
   resource estimates, and readiness probe. Review the proposal and explicitly
   confirm it before Evo starts the runtime.
5. Verify that the runtime reaches the profile's configured readiness state.
   If it fails to start or readiness fails, do not count it as a successful
   candidate. Preserve the error and recovery evidence.
6. Run the explicitly approved smoke benchmark against that exact profile and
   its actively reserved runtime. Keep prompt, repetitions, output-token cap,
   and timeout comparable across baseline and candidates. The benchmark stores
   TTFT, backend-reported prompt/completion tokens, throughput, and resource
   samples in Evo Lab and writes a deployment evidence snapshot.
7. Stop the candidate runtime through the managed-runtime controls and verify
   its terminal state and reservation release before moving to another profile.
   Smoke benchmarks and context sweeps share a host-wide measurement lock with
   this Stop action. A stop request during measurement is rejected with HTTP
   409; stop/release happens after the evidence run finishes.
   Do not stop or reconfigure a runtime that Evo does not own.
8. Repeat with the baseline profile and each selected candidate. Compare
   deployment snapshots, including the exact profile/argv and hardware
   environment evidence. Treat missing or unattributed resource readings as
   unknown, not zero.

## Safety and interpretation

- Keep the original profile as the baseline. Each candidate should be a separate
  saved profile so its configuration and benchmark evidence remain identifiable.
- Each launch and benchmark requires a separate explicit approval. The proposal
  binds the exact saved profile and expires; edits require a new proposal.
- The workflow is sequential. Do not run multiple candidate runtimes or
  benchmarks concurrently on the same host.
- Candidate estimates are admission/planning hints, not measured VRAM/RAM use
  and not a guarantee of fit. The benchmark records what the runtime reports.
- A smoke benchmark is not a long-duration stability test. A candidate that
  completes a short request is not thereby proven stable at long context.
- The current context-pressure sweep measures prompt-load pressure on an already
  ready runtime; it does not apply configuration candidates or change argv.
- This workflow is user-mediated rather than an automated optimizer. Phase 6
  acceptance still requires an actual measured comparison on the target RTX
  5070 Ti, including Qwen4 model load, CUDA execution, PLE/MoE behavior,
  resource use, throughput, context, and stability.

## Relevant interfaces

- Candidate planning: `GET /api/v1/hardware/profiles/{profile_id}/experiment-candidates`
- Managed-runtime proposal: `POST /api/v1/hardware/managed-runtimes/proposals`
- Proposal confirmation: `POST /api/v1/hardware/managed-runtimes/confirm`
- Managed-runtime benchmark: `POST /api/v1/hardware/managed-runtimes/{runtime_id}/benchmark`
- Deployment evidence: `GET /api/v1/hardware/deployment-profiles`
- Runtime stop: `POST /api/v1/hardware/managed-runtimes/{runtime_id}/stop`

The desktop exposes these operations in Hardware workspaces. The API paths
above are for implementation and validation reference; users should use the
desktop approval controls rather than constructing requests manually.
