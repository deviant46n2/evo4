# Managed Inference Runtime Lifecycle

Status: backend process-ownership slice implemented and independently validated; integration is in progress.

## Purpose

Evo may launch and control only long-running processes that it explicitly created and can continue to identify safely. This capability is separate from finite managed executions and from read-only discovery of externally started runtimes.

The first supported target is a user-configured local inference runtime. This feature must not attach to, adopt, restart, or stop an existing runtime merely because its executable name or endpoint matches a known server.

## Ownership and lifecycle invariants

- A managed runtime receives a dedicated process group with a guardian whose PID, process start time, and executable device/inode are persisted before any child is launched.
- The guardian uses a startup pipe handshake: it exits on EOF until its identity is durably recorded, then remains alive without a fixed timeout. This prevents an Evo crash in the spawn-to-persist window from leaving an untracked guardian.
- Child PID/start-time identity is persisted immediately after spawn, before startup grace or other blocking work; each startup state transition is compare-and-set and checks its affected-row count.
- Startup cancellation, including `KeyboardInterrupt` and `SystemExit`, enters cleanup rather than bypassing it.
- Every signal is preceded by verification of the guardian identity and process-group relationship.
- Recovery never replays a launch and never signals a process whose ownership cannot be proven.
- A runtime is marked stopped only after a procfs scan confirms that no non-zombie process remains in its managed group.
- If verification or cleanup is inconclusive, the durable state remains `recovery_required`; Evo must not imply that resources were released.
- Full argv and environment values are not exposed through status APIs. Credentials must not be placed in argv, and the managed environment is allowlisted.
- Process survival during a bounded startup grace period is not application readiness. Until a bounded health probe exists, the status is `running`, not `ready`.

## Resource accounting contract

Persistent runtimes cannot use the scheduler's five-minute reservation lease. Their reservations must be durable and non-expiring:

1. Validate a complete resource estimate and fresh telemetry before launch.
2. Atomically reserve estimated VRAM, RAM, and CPU capacity before creating the process group.
3. Include active and recovery-required runtime reservations in every subsequent scheduler capacity calculation.
4. Host-wide GPU telemetry already includes resident managed processes. Subtract only NVIDIA-reported GPU memory attributed to PIDs verified in the runtime's persisted process group; add the remaining unconsumed estimate. If process telemetry or ownership attribution is unavailable, count the full reservation.
5. Keep the reservation through `starting`, `running`, `stopping`, and `recovery_required`.
6. Release it only after verified process-group termination, or after an explicit operator resolution backed by fresh ownership evidence.
7. Missing estimates or stale/invalid telemetry fail closed for GPU-heavy runtime admission. A profile is evidence for an estimate, not a guarantee of fit.
8. Keep RAM reservations fully conservative until Evo has reliable per-runtime accounting (for example, cgroup memory accounting); procfs RSS can double-count shared pages and must not be used to create optimistic host-RAM headroom.
9. The reservation records the resolved numeric estimates and source profile revision/evidence at admission time. Later profile edits must not rewrite the active reservation.

The scheduler remains advisory and does not control processes. Its capacity calculations must account for both expiring finite-job reservations and durable runtime reservations.

## Approval and API contract

The internal lifecycle service's `authorized=True` parameter is not an authorization mechanism for an HTTP client.

The API must expose a proposal/confirmation flow:
- Proposal validates the launch specification, working directory, resource profile, and current admission evidence without launching anything.
- The response contains a short-lived opaque proposal ID, a bounded human-readable command summary, resource estimates, admission decision/reasons, and the exact configuration fingerprint being approved. It never returns secrets or a reusable arbitrary authorization token.
- Confirmation consumes the proposal once, verifies expiry and fingerprint, rechecks telemetry/admission, and records explicit user approval before launch.
- Stop and recovery are separate explicit user actions. GET/list operations are read-only.
- Unknown, stale, or changed proposals are rejected; there is no public boolean that bypasses approval.

The API is loopback-only today, but that is not a reason to omit approval or request validation.

## Hardware UI contract

The Hardware area should distinguish:
- externally discovered runtimes (read-only, ownership unverified);
- Evo-managed runtimes (owned lifecycle state and available actions);
- configured runtime profiles (estimates/configuration, not proof of a running process).

Managed runtime rows should show name, configured runtime/model label, lifecycle status, bounded resource estimate, last update, and recovery warnings. Start requires reviewing and confirming a proposal. Stop requires a separate confirmation. Recovery is explicit and must explain when identity cannot be verified. The UI must never offer a stop action for externally discovered processes.

## Readiness and diagnostics

Readiness is a separate bounded phase after process creation:
- A configured probe type and target must be validated against the launch configuration.
- Probe attempts have a strict overall deadline, per-attempt timeout, bounded response size, and bounded retry interval.
- A failed probe triggers verified process-group cleanup; inconclusive cleanup leaves `recovery_required` and retains resource reservations.
- Diagnostics are bounded, redacted, and never include full environment values or credential-shaped arguments.
- No arbitrary shell command is permitted as a health check.

## Delivery sequence

1. Process ownership and fail-closed stop/recovery — implemented; focused and full backend validation passed at the feature-branch baseline.
2. Durable runtime reservations integrated into scheduler accounting.
3. Proposal/approval API and lifecycle API wiring.
4. Bounded readiness and diagnostic capture.
5. Hardware UI integration.
6. End-to-end validation, independent review, then merge/deployment decision.

## Explicit non-goals

- Managing, adopting, or stopping the user's already-running inference server.
- Automatic model downloads or model-file mutation.
- GPU clock, power, driver, kernel, or OS scheduling changes.
- Arbitrary shell execution.
- Automatic restart loops or autonomous runtime replacement.
- Treating process-name discovery or endpoint reachability as proof of process ownership.
