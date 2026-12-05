# Phase 6 bounded runtime context-pressure sweeps

The managed runtime API exposes an approval-bound context-pressure sweep for an
already-running, readiness-verified Evo-owned loopback runtime.

## Request contract

`POST /api/v1/hardware/managed-runtimes/{runtime_id}/context-sweep`

The request binds to the exact saved profile fingerprint and includes
`approved=true`, a prompt seed, one to four ascending prompt-character
targets (256–20,000 characters), one or two repetitions, at most 128 generated
tokens per request, and a timeout no greater than 120 seconds. This caps one
sweep at eight inference requests.

## Runtime boundary

The route verifies:
- The profile fingerprint still matches the saved SQLite profile.
- The runtime has an active resource reservation owned by that profile.
- The managed runtime's recorded argv exactly matches the saved profile.
- The runtime is ready through the profile's configured loopback HTTP probe.
- The model identifier is the exact configured API identifier; no guess is made.

The sweep reuses the currently running runtime. It does not start or stop a
process, alter a profile, change context configuration, install artifacts, or
modify a model/backend. Host-wide benchmark serialization prevents overlap
with another smoke benchmark or sweep.

## Evidence

Each request records a normal experiment row, actual backend-reported prompt
token count, finish reason, elapsed time, TTFT, generation throughput, and
system/verified-process-group resource peaks where available. The complete
sweep is stored as an immutable deployment evidence snapshot with the approved
targets and a digest of the exact approval subject.

Prompt character counts are load levels, not exact context/token counts. The
backend's returned token count is authoritative. These sweeps measure context
pressure and short-run stability on the current profile; they do not optimize
argv settings or prove long-duration stability. Configuration candidates still
require separate reviewed profile changes and managed-runtime approvals.
