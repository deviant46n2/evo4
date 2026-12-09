# Managed Runtime: pidfd Guardian Ownership Protocol

Status: pidfd guardian ownership protocol implemented and validated as part of accepted Phase 5 (2026-12-04). Adversarial/runtime validation evidence is recorded in the Phase 5 block of ROADMAP.md and in the guardian/lifecycle test modules (`tests/test_hardware_runtime_guardian.py`, `tests/test_hardware_runtime_lifecycle.py`).

This document records the lifecycle architecture as implemented: it is deliberately narrower than a general supervisor framework: one Evo API supervisor, one isolated guardian, and one managed workload process tree.

## Goals and invariants

1. Evo persists an authorized `starting` record and reserves resources before any workload can launch.
2. The guardian is the session leader: `PID == PGID == SID`. It launches the workload itself; Evo never joins the guardian's process group.
3. Workloads and descendants inherit the guardian's process group/session. The existing seccomp containment wrapper continues to deny `setsid(2)` and `setpgid(2)`.
4. The guardian detects Evo supervisor death through a pidfd transferred with `SCM_RIGHTS`. It then kills its whole process group using its own pidfd and `signal.pidfd_send_signal(fd, SIGKILL, None, PIDFD_SIGNAL_PROCESS_GROUP)` (flag value 4).
5. Evo uses a pidfd bound to the guardian identity for normal stop and for cleanup after unexpected guardian death while Evo is still alive. No `killpg()`, numeric-PID signal fallback, or best-effort alternative is permitted.
6. Resource reservations are released only after a successful, independent scan proves that the owned process group has no live members. Unknown or unreadable process state means retain the reservation.
7. Approval provenance and the approved argv/cwd remain the source of launch authority. The guardian receives only the already-approved launch payload.
8. No automatic relaunch occurs during recovery.

## Process and descriptor topology

- Evo creates a Unix `SOCK_SEQPACKET` socketpair. The guardian endpoint is inherited explicitly with `pass_fds`; all other descriptors are closed.
- Evo opens a pidfd for itself before spawning the guardian.
- Guardian starts with `start_new_session=True`, opens a pidfd for itself, and waits for the supervisor pidfd over the control socket using `recvmsg()` / `SCM_RIGHTS`.
- Evo records guardian PID, start ticks, executable device/inode, and `process_group_id=guardian_pid` in SQLite and commits.
- Only after that commit does Evo send the bounded START message containing approved argv, working directory, and readiness configuration.
- Guardian launches the existing `runtime_containment.py` wrapper as a child in its own session/process group (no new session or process group). It reports child PID and start ticks to Evo.
- Evo persists child identity, then performs readiness probing and transitions `starting -> running`.
- Guardian continuously polls the transferred supervisor pidfd and monitors its control socket. Supervisor pidfd readability or control-channel EOF is supervisor loss; guardian immediately group-kills itself and all descendants using its self pidfd with flag 4.
- The guardian installs a caught no-op SIGTERM handler, not SIG_IGN. The caught handler keeps the guardian alive as the group anchor, while exec resets that handler to the default disposition for the containment wrapper and workload. Evo sends SIGTERM to the group through the verified guardian pidfd, waits the grace interval, then sends SIGKILL through the same pidfd to remove the guardian and any stragglers.
- On initial descriptor transfer, the guardian checks /proc/self/fdinfo/<fd> and requires the received pidfd target to match its parent PID. A pipe or unrelated process pidfd is rejected before READY.

## Required identity checks

For every pidfd acquired after an Evo restart:

1. Validate all persisted identity fields are present and well-typed.
2. Call `os.pidfd_open(guardian_pid, 0)`; do not signal by PID.
3. With that pidfd held, read `/proc/<pid>/stat` and `/proc/<pid>/exe`.
4. Require non-zombie state, `pgrp == pid`, `session == pid`, matching persisted start ticks, and matching executable device/inode.
5. Keep the pidfd open for the entire operation. A pidfd pins process identity across PID reuse; it does not make an unverified numeric PGID safe.
6. Signal only through `signal.pidfd_send_signal(pidfd, sig, None, 4)`. Missing Python API, unsupported kernel flag, or any unexpected error is a hard failure; never fall back to `os.killpg`.

The session-leader boundary is important: unrelated processes in Evo's original session cannot join the guardian's separate session/process group. The seccomp wrapper prevents managed descendants from escaping it.

## State and crash ordering

- `starting` row + no persisted guardian identity: no START message could have been sent; mark failed and release the reservation only under the existing startup ordering guarantee.
- `starting` row + persisted guardian identity: acquire/verify guardian pidfd and stop the group. Do not infer that no workload exists merely because the child PID has not yet been persisted; the guardian may have launched it immediately before Evo died.
- `running` after API restart: change to `recovery_required`, reacquire and verify guardian pidfd, then verify workload identity. If both are valid, restore observation; if workload identity is absent/invalid but guardian is valid, retain recovery state and allow explicit stop.
- Guardian exits unexpectedly while Evo remains alive: the already-held guardian pidfd remains the authority for a group signal even after the guardian exits/reaps. Send SIGKILL through that pidfd, scan the group, and release only on verified emptiness.
- Supervisor exits: guardian detects pidfd death and group-kills itself plus descendants. This protects the case where Evo disappears without executing shutdown hooks.
- Concurrent stop/recovery: use the existing DB compare-and-swap state transitions so only one caller owns the stop operation. Do not hold SQLite locks while waiting for processes.
- Failed signal, inconclusive procfs scan, or remaining live members: persist `recovery_required`; keep reservation.

## Fail-closed behavior when group signaling fails

If the guardian's self-pidfd group signal fails after supervisor loss, it reports
the error when the control channel is still usable, closes the dead supervisor
channel, and remains alive as the process-group anchor. It does not fall back to
signaling only the direct workload child: descendants could survive that action
and become unowned when the guardian exits. This state intentionally requires
intervention; it is not reported as successful cleanup and no reservation may
be released on its basis.

## Explicit limitation (not solved by this design)

If the guardian dies while Evo is also unavailable, and no separate keeper retains the guardian pidfd, a later Evo restart cannot safely obtain a pidfd for the already-dead guardian. Persisted PID/PGID values are not authority to signal. Evo must fail closed, retain the reservation, and require intervention. Do not add a keeper in this implementation unless later evidence justifies the extra lifecycle.

## Implementation sequence (as built)

1. Added a standalone guardian entrypoint and bounded socket/SCM_RIGHTS protocol with focused unit and real-process tests, before lifecycle integration.
2. Integrated guardian launch and child-start reporting into `ManagedRuntimeLifecycle.create()`; removed the Evo-side workload Popen.
3. Added pidfd acquisition/verification and pidfd-only group signaling to stop, startup-failure cleanup, and recovery; removed all `killpg()` use from this lifecycle.
4. Updated health monitoring to retain/open pidfds and clean up guardian-loss groups while Evo is alive.
5. Added integrated failure-injection tests: supervisor death, guardian death while supervisor alive, API restart with live guardian, crash between each durable transition, concurrent stop, and reservation reconciliation.
6. Ran focused tests, full unittest suite, compileall, frontend build, and diff checks; merging and service changes were excluded from this work.

## Non-goals

- No cgroup dependency.
- No persistent keeper process.
- No general sandbox claim; process-tree containment is not filesystem/network isolation.
- No automatic recovery relaunch.
- No numeric-PID or `killpg()` fallback.
