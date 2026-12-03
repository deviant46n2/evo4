# Hardware Intelligence

**Role:** Local hardware telemetry, resource estimation, runtime inventory, admission, and managed workload foundations.

**Authority:** `ROADMAP.md` is the only authority for phase order and acceptance. This document describes subsystem responsibilities and safety boundaries; the version-by-version implementation history is preserved in [the archive](archive/HARDWARE-INTELLIGENCE-HISTORY.md).

## Capability map

The subsystem brings together several related but distinct capabilities:

- **Hardware telemetry:** Linux host memory, swap, CPU and NVIDIA GPU observations, including supported operating-state and memory-pressure signals. Unsupported or unavailable measurements remain unknown rather than being fabricated as zero.
- **Runtime inventory and profiles:** records discovered runtime endpoints/process observations and user-managed runtime profiles. A profile is descriptive input; saving or estimating a profile does not silently change a running service.
- **Model artifact inspection:** bounded, read-only GGUF metadata and tensor inventory, including architecture, quantization/storage information, and structural validation. Artifact facts are kept distinct from inferred or missing values.
- **Resource projections:** KV-cache/context and combined memory projections based on explicit model/runtime inputs. Quantization-aware projections are planning estimates, not proof that a backend will load or sustain a configuration.
- **Admission and scheduling:** resource-aware workload reservations and queue decisions using available telemetry, protected reserves, declared demand, priority, and freshness. These decisions are bounded by the scheduler's own accounting and are not OS-level resource isolation.
- **Managed workload execution:** lifecycle management for workloads explicitly launched by Evo, with process ownership, output capture, timeout/cancellation, recovery, and resource attribution. The managed-runtime lifecycle is specified separately in [Managed Runtime Lifecycle](MANAGED-RUNTIME-LIFECYCLE.md).

These capabilities do not constitute automatic deployment discovery or a universal model-configuration optimizer. The next major model-deployment discovery capability is governed by the roadmap and must be validated against supported model formats and backend builds before being described as generally available.

## Safety and authority boundaries

1. **Observation is not ownership.** Discovering a process, endpoint, PID, or runtime profile does not grant authority to control it.
2. **Evo controls only what it launches and can identify safely.** Managed lifecycle operations must fail closed when process identity or ownership is uncertain. Existing user-managed model servers are not implicitly adopted, stopped, or reconfigured.
3. **Estimates are not guarantees.** Model-file size, tensor metadata, KV-cache projections, and reported free memory omit some backend buffers, allocations, fragmentation, driver behavior, offload details, and competing workloads.
4. **Admission is not isolation.** Reservations serialize the scheduler's own work; they do not prevent unrelated processes or external applications from consuming resources.
5. **Unknown stays unknown.** Missing, stale, unsupported, or contradictory telemetry and artifact fields must not be converted into reassuring defaults.
6. **No implicit system tuning.** Telemetry and planning do not change clocks, power limits, fan curves, swap configuration, driver settings, or user runtime launch arguments.
7. **Execution is separately authorized.** Candidate generation, a fit assessment, or an admission result is not permission to launch a workload. Execution uses the managed-runtime boundary and applicable user approval.

## Known scope and limitations

- The implementation is Linux-oriented; some telemetry is NVIDIA- and driver-specific.
- GGUF inspection is read-only and bounded. It does not establish backend compatibility by itself.
- Runtime fit assessments depend on supplied or observed estimates and preserve uncertainty where inputs are incomplete.
- Scheduler reservations cover Evo-managed jobs only and cannot guarantee capacity against external workloads.
- Process-level resource attribution is best-effort and must retain unknown or partial states where the operating system or driver does not provide sufficient evidence.
- Phase 5 remains subject to the operational and target-hardware acceptance gates in `ROADMAP.md`. Historical test counts in the archive are tied to their original commits and are not current validation claims.

## Related contracts

- [Managed Runtime Lifecycle](MANAGED-RUNTIME-LIFECYCLE.md) — ownership, process lifecycle, timeout, cancellation, and recovery.
- [PIDFD Guardian Ownership](MANAGED-RUNTIME-PIDFD-OWNERSHIP.md) — Linux process identity and guardian-loss protocol.
- [Experiment Protocol](EXPERIMENT-PROTOCOL.md) and [Experimental Integrity](EXPERIMENTAL-INTEGRITY.md) — measurement methodology and result classification.
- [Roadmap](../ROADMAP.md) — current priorities, phase status, and acceptance evidence.
