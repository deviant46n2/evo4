# Managed Inference Runtime Lifecycle

Status: Phase 5 accepted (2026-12-04). Managed-runtime ownership, fail-closed lifecycle, scheduler reservation accounting, proposal/approval paths, and opt-in bounded application-readiness probes are implemented and operationally validated. Independent validation: Python 3.11 and Python 3.14 CI passed; full Python test suite passed (1,544 tests, 0 failures); compileall, `git diff --check`, and worktree cleanliness passed; desktop production build passed. Target-hardware validation: a real CUDA-backed Qwen2.5-1.5B GGUF run passed through the managed path (GPU PASS on RTX 5070 Ti); a Qwen3.8-27B IQ4_XS GGUF run completed via CPU offload with documented memory-pressure and readiness limitations (no GPU-acceleration or universal-compatibility claim for 27B). Personal Alpha end-to-end workflow and target-hardware estimate-versus-observed measurements under every candidate workload remain outside Phase 5 acceptance.

## Purpose

Evo may launch and control only long-running processes that it explicitly created and can continue to identify safely. This capability is separate from finite managed executions and from read-only discovery of externally started runtimes.

The first supported target is a user-configured local inference runtime. This feature must not attach to, adopt, restart, or stop an existing runtime merely because its executable name or endpoint matches a known server.

**Model console launch path (D-036).** The model console deliberately does not launch through this lifecycle service. The lifecycle's seccomp filter blocks the Basalt wrapper's engine child, so console launches run as directly supervised Evo child process groups (`start_new_session=True`, no seccomp containment, no scheduler reservation, durable log in `results/model-console-<port>.log`) with preview → fingerprint → approval, and console stops use the confirmed exact-PID path. The invariants below therefore do not cover console launches. See `docs/autonomous-ui-rework/09-DECISIONS.md` (D-036). The live :8000 Qwen4-35B-A3B server is such a console launch (2026-12-08, pid 4035335); it is now orphaned (PPID 1) with no Evo backend supervising it, and it is not a managed-runtime lifecycle launch.

## Ownership and lifecycle invariants

- A managed runtime receives a dedicated process group with a guardian whose PID, process start time, and executable device/inode are persisted before any child is launched. The workload is exec'd through `runtime_containment.py`, which installs Linux seccomp with `no_new_privs` and denies `setsid(2)` and `setpgid(2)` (including supported compatibility ABIs) before untrusted workload code runs. The filter is inherited by forked descendants and across exec.
- The guardian uses a startup pipe handshake: it exits on EOF until its identity is durably recorded, then remains alive without a fixed timeout. This prevents an Evo crash in the spawn-to-persist window from leaving an untracked guardian.
- Child PID/start-time identity is persisted immediately after spawn, before startup grace or other blocking work; each startup state transition is compare-and-set and checks its affected-row count.
- While a runtime is marked `running`, a bounded-interval observer re-verifies the persisted guardian and child identities. An exited or unverifiable process moves the record to `recovery_required`; observation never signals, adopts, or releases resources. A recovered runtime receives the same observer after identity verification. API shutdown stops and drains all observer threads before the shared database connection closes; it does not stop managed children or guardians, which remain recoverable by the next API process. Explicit stop remains responsible for cleanup and verified reservation release.
- Startup cancellation, including `KeyboardInterrupt` and `SystemExit`, enters cleanup rather than bypassing it.
- Every process-group signal is preceded by verification of the guardian identity and process-group relationship. The seccomp filter is a narrow process-tree containment control, not a general sandbox: it does not restrict filesystem access, network access, resource consumption, or arbitrary same-user actions.
- Recovery never replays a launch and never signals a process whose ownership cannot be proven.
- Legacy finite-execution keeper inspection is read-only: it distinguishes missing/unverified identity, a verified keeper with live workload members, a verified idle keeper, and an incomplete procfs scan. It never adopts or signals a process; an incomplete or mismatched observation is not evidence that the group is gone.
- A runtime is marked stopped only after a procfs scan confirms that no non-zombie process remains in its managed group. The seccomp restriction is what makes process-group membership a meaningful descendant boundary for newly launched workloads; if filter installation fails, the workload is not exec'd. A PID that disappears between directory enumeration and its stat read is a normal exit race; permission failures, malformed stat data, or other unreadable entries make the scan inconclusive and retain `recovery_required` plus the resource reservation.
- If verification or cleanup is inconclusive, the durable state remains `recovery_required`; Evo must not imply that resources were released.
- Full argv and environment values are not exposed through status APIs. Credentials must not be placed in argv, and the managed environment is allowlisted.
- Process survival during a bounded startup grace period is not application readiness. When a profile configures the supported bounded llama.cpp probe, successful startup records readiness separately from lifecycle state; when no probe is configured, the runtime retains process-only startup semantics and must not be described as application-ready.

## Resource accounting contract

Persistent runtimes cannot use the scheduler's five-minute reservation lease. Their reservations must be durable and non-expiring:

1. Validate a complete resource estimate and fresh telemetry before launch.
2. Atomically reserve estimated VRAM, RAM, and CPU capacity before creating the process group.
3. Include active and recovery-required runtime reservations in every subsequent scheduler capacity calculation.
4. Keep the reservation through `starting`, `running`, `stopping`, and `recovery_required`.
5. Release it only after verified process-group termination, or after an explicit operator resolution backed by fresh ownership evidence.
6. Missing estimates or stale/invalid telemetry fail closed for GPU-heavy runtime admission. A profile is evidence for an estimate, not a guarantee of fit.
7. The reservation records the resolved numeric estimates and source profile revision/evidence at admission time. Later profile edits must not rewrite the active reservation.

The scheduler remains advisory and does not control processes. Its capacity calculations must account for both expiring finite-job reservations and durable runtime reservations.

### Measured reservation accounting

- GPU reservation accounting discounts only NVIDIA process memory that can be attributed to the persisted process group while the guardian identity is verified. Missing telemetry, unknown PIDs, or failed identity checks retain the full estimate.
- RAM accounting uses aggregate process-group PSS from `/proc/<pid>/smaps_rollup`, not summed RSS, so shared pages are proportionally apportioned instead of double-counted. The guardian identity must verify and every relevant procfs read must succeed before any reservation is discounted.
- Host available-RAM telemetry already reflects resident process memory. The scheduler subtracts only the unconsumed part of the durable runtime estimate, then adds finite-job reservations. PSS is credited only when the host RAM snapshot is at most one second old and the procfs scan completes within that alignment window. If telemetry is stale, `smaps_rollup` is unavailable/incomplete/unreadable, or identity cannot be verified, the full runtime RAM estimate remains reserved.
- CPU reservations remain fully conservative. PSS is an accounting estimate, not a cgroup hard limit or a guarantee against memory pressure; scheduler admission remains advisory and does not control the workload.

### Crash reconciliation

At API startup, Evo reconciles active runtime reservations using durable ordering evidence:
- Runtime creation commits the `managed_runtimes` row before it spawns the guardian or any workload process. An active reservation with no matching runtime row therefore proves the crash occurred before process launch; that reservation may be released and the evidence is persisted in `reconciliation_json`.
- A `stopped` or `failed` runtime with a non-null `stopped_at` was written only after the owned process group was verified empty. If its reservation is still active, startup reconciliation may release it and records that basis.
- Every other active reservation remains held. In particular, `starting`, `running`, `stopping`, `recovery_required`, terminal rows without stop evidence, and unavailable reconciliation tables never create headroom.
- Reconciliation performs no process inspection, signalling, adoption, or relaunch. It is a database-only recovery for the two states whose existing write ordering already proves safe release.

## Approval and API contract

The internal lifecycle service's `authorized=True` parameter is not an authorization mechanism for an HTTP client.

The API must expose a proposal/confirmation flow:
- Proposal validates the working directory, resource profile, and current admission evidence without launching anything. The executable path and exact argv items come only from that saved profile; the proposal API accepts no caller-supplied executable or argv override. Profile arguments are literal argv entries, not shell text or templates.
- The response contains a short-lived opaque proposal ID, the exact executable and argument list for human review, resource estimates, admission decision/reasons, and the exact configuration fingerprint being approved. It never returns secrets or a reusable arbitrary authorization token. Pending proposals are held in a bounded in-memory store (maximum 100); expired entries are pruned on proposal/confirmation requests, and a full store rejects new proposals rather than growing without limit.
- Confirmation consumes the proposal once, verifies expiry and the exact fingerprint, rechecks the profile revision and fresh telemetry/admission, and records approval before launch.
- The runtime row persists the one-time proposal ID, approved operation fingerprint, timezone-aware approval timestamp, and bounded provenance JSON in the same durable insert that precedes guardian/workload spawn. The fingerprint binds the name, exact argv, resolved working directory, profile ID/revision, and resource estimates.
- The provenance records that confirmation came through the loopback proposal-confirmation path protected by the CSRF marker/origin policy. This is durable application evidence of the accepted confirmation flow, not cryptographic proof of a human identity and not authentication against another process already running as the same local user.
- Stop and recovery are separate explicit user actions. GET/list operations are read-only.
- Unknown, stale, or changed proposals are rejected; there is no public boolean that bypasses approval.

The API is loopback-only today, but that is not a reason to omit approval or request validation.

### Browser request integrity

Every unsafe HTTP method requires `X-Evo-Request: 1` when browser request metadata is present. If an `Origin` header is present, it must match the explicit local Evo UI origin allowlist. A `Sec-Fetch-Site: cross-site` request is rejected even if `Origin` is absent, and any request carrying `Origin` or `Sec-Fetch-Site` must carry the marker. CORS preflight permits the custom header only for approved UI origins. Origin-less local clients without Fetch Metadata remain compatible. The marker is a CSRF control, not a secret or authentication token, and does not defend against another process running as the same local user.

## Interrupted execution reconciliation

The read-only endpoint `GET /api/v1/hardware/executions/reconciliation` provides a bounded operator view of finite executions in `interrupted` or `launch_uncertain` state. It reports the keeper ownership observation, non-zombie process-group members when verifiable, and scheduler capacity evidence. Jobs in `running` and unexpired `reserved` states are identified as holding capacity; queued and terminal jobs are not. An expired reserved lease is reported as `reservation_expired_pending_reap` and is not counted as held, matching scheduler admission semantics without triggering the scheduler's lazy-reap mutation. For held jobs, bounded safe metadata includes the scheduler's VRAM, RAM, and CPU estimates. The view also distinguishes an interrupted previously-running execution from a launch whose outcome was uncertain, and includes both the recovery-recorded timestamp and the timestamp of the current read-only ownership observation. Missing associated jobs are reported distinctly. Each ownership classification includes conservative operator guidance; in particular, an idle snapshot explicitly does not authorize termination or capacity release. It deliberately omits argv and environment details.

This endpoint is evidence gathering only. It does not update execution or job records, signal or adopt processes, or release scheduler capacity. Missing identity, PID reuse, incomplete procfs scans, or any other inconclusive observation must remain unresolved. A future resolution action must perform a fresh ownership check at the action boundary, explain the exact evidence and consequence, and require explicit operator approval; an earlier `verified_keeper_idle` observation is not sufficient authorization.

## Hardware UI contract

The Hardware area should distinguish:
- externally discovered runtimes (read-only, ownership unverified);
- Evo-managed runtimes (owned lifecycle state and available actions);
- configured runtime profiles (estimates/configuration, not proof of a running process).

Managed runtime rows should show name, configured runtime/model label, lifecycle status, bounded resource estimate, last update, and recovery warnings. Start requires reviewing and confirming a proposal. Stop requires a separate confirmation. Recovery is explicit and must explain when identity cannot be verified. The Hardware runtime area must never offer a stop action for externally discovered processes. The model console is the one exception, under D-036 (`docs/autonomous-ui-rework/09-DECISIONS.md`): it may stop a server Evo did not start only through the exact-PID override (verified port ownership + HTTP model identity + recognized model-server command line + explicit confirmation + SIGTERM to that single PID; no process-group or pattern signalling).

## Readiness and diagnostics

Readiness is a separate bounded startup phase after process creation. The currently implemented opt-in probe is deliberately narrow:
- Runtime profiles may configure a readiness port. A probe is accepted only for the approved `llama-server` executable when the approved argv explicitly binds `127.0.0.1` and the exact configured port; arbitrary hosts, paths, and probe commands are not accepted.
- The probe performs a fixed HTTP GET to `http://127.0.0.1:<port>/health`. It uses a literal loopback address (no DNS or proxy environment), does not follow redirects, and caps the response at 4 KiB.
- Startup polling has a 60-second overall deadline, a one-second per-request timeout, and a 250 ms retry interval. Guardian and workload identity are checked before each probe and again after a successful response.
- A successful probe records readiness separately from lifecycle state and timestamps the check. Profiles without a configured probe retain process-only startup behavior; process survival alone must not be described as application readiness.
- A failed probe triggers the existing verified process-group cleanup. Inconclusive cleanup leaves `recovery_required` and retains resource reservations.
- This is a startup readiness check, not continuous health monitoring or a general-purpose health-check framework. Diagnostics remain bounded and redacted; no arbitrary shell command is permitted as a health check.

## Delivery sequence

1. Process ownership and fail-closed stop/recovery — process-group escape prevention and lifecycle regression coverage are implemented; code commit `da501f0d32ecfde971b5b1d1d7fa5c932d2b2d6c` passed Kilo-reported independent validation (31 focused lifecycle tests; 1,473 full-suite tests; compileall and diff-check clean). Operational/adversarial acceptance remains open.
2. Durable runtime reservations integrated into scheduler accounting.
3. Proposal/approval API and lifecycle API wiring.
4. Bounded readiness — opt-in, fixed loopback llama.cpp `/health` startup probe implemented and independently validated at `5615e4047543bf65e54f51d856998fea974f39d2` as part of the 1,478-test full-suite pass. It is not continuous health monitoring; profiles without a probe retain process-only startup behavior.
5. Hardware UI integration.
6. End-to-end validation, independent review, then merge/deployment decision.

## Explicit non-goals

- Managing, adopting, or restarting the user's already-running inference server through this lifecycle service. The model console (D-036, `docs/autonomous-ui-rework/09-DECISIONS.md`) provides the single bounded exception: an approval-pinned launch as a directly supervised Evo child (no seccomp containment, no scheduler reservation, durable log in `results/model-console-<port>.log`) and an exact-PID confirmed stop that may also target a server Evo did not start. The lifecycle service itself never adopts, restarts, or stops foreign runtimes.
- Automatic model downloads or model-file mutation.
- GPU clock, power, driver, kernel, or OS scheduling changes.
- Arbitrary shell execution.
- Automatic restart loops or autonomous runtime replacement.
- Treating process-name discovery or endpoint reachability as proof of process ownership.
