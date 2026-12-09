# Hardware Intelligence v1

This milestone adds an advisory resource-intelligence layer, not a process manager.

- Runtime discovery: `GET /api/v1/hardware/runtimes` recognizes selected inference process names without reading arguments or environment variables. The configured endpoint is reported separately; ownership is not inferred.
- Runtime profiles: `GET/POST /api/v1/hardware/profiles` persists named runtime settings in the experiment database. Saving never launches or changes a runtime.
- Resource estimate: `POST /api/v1/hardware/estimate` reports model-file size and KV cache only when architecture dimensions are supplied. KV cache is context × layers × KV heads × head dimension × (K bytes + V bytes), with a 15% margin. Runtime buffers, CUDA allocations, fragmentation, offload and overhead are excluded. Fit remains unknown rather than guessed.
- Workload admission: `POST /api/v1/hardware/admission` returns allow/defer/unknown advice using live telemetry, a 1 GiB VRAM reserve and 2 GiB RAM reserve. Background work requires an explicit RAM estimate and available-RAM telemetry; GPU-heavy work (the default unless explicitly declared CPU-only) also requires a VRAM estimate and GPU telemetry. Missing requirements return unknown rather than allow. Background work is also deferred when GPU temperature reaches 85 °C, host RAM use reaches 90%, or the 10-second full PSI stall average reaches 1% (v20). Interactive work has higher advisory priority; nothing is preempted. Unknown GPU capacity or demand fails closed for GPU-heavy work.

## Safety

Runtime discovery and resource estimates are read-only. Runtime profiles and scheduler queue/lifecycle records are persisted in SQLite. Evo does not signal PIDs, kill processes, start/stop services, alter GPU clocks/power, or edit runtime launch settings by default. The one bounded exception is the model console (D-036, `docs/autonomous-ui-rework/09-DECISIONS.md`): an approval-pinned launch creates an Evo-owned child process group that Evo may stop, and an explicitly confirmed stop may SIGTERM exactly one verified PID that owns a listening model-server port even when the current Evo session did not start it — never a process group, never pattern-matched, never without confirmation. Discovered servers outside that confirmed path are probed read-only only, and the model-connections probe discloses when the current session did not start a server. The standalone admission endpoint is advisory and does not reserve capacity; the scheduler serializes its own unstarted reservations, but estimates can still differ from actual consumption. A workload marked CPU-only is trusted as declared; Evo does not inspect its code to verify that it avoids GPU use.

## Limitations

Discovery and telemetry are Linux/NVIDIA-oriented. Architecture values must be accurate. GGUF inspection reads bounded header metadata and tensor descriptors only. Model-file size is not equivalent to VRAM residency. Profiles are records, not automatically applied configurations. Experiment aggregates remain the source of measured throughput, TTFT and resource comparisons.


## Hardware Intelligence v2: persistent workload scheduler

The scheduler adds a durable queue and explicit resource reservations:

- Jobs are stored in `workload_jobs` in the shared Evo Lab SQLite database.
- Queue order is priority descending, then creation time ascending.
- Dispatch evaluates queued jobs against fresh hardware telemetry and currently outstanding unstarted reservations. It reserves only jobs whose RAM/VRAM estimates and telemetry satisfy the existing protected reserves.
- Missing estimates or telemetry leave a job queued with an explicit `unknown` decision. Insufficient headroom leaves it queued with `defer`.
- Reservations expire after five minutes if the user does not confirm an external start. Expired reservations return to the queue.
- A user confirms that a reserved workload has been started externally. Running jobs remain durable across Evo restarts and must be explicitly marked completed or failed when the external process ends.
- Queued and reserved jobs can be cancelled. A running job cannot be cancelled through Evo because that would imply stopping an external process; the scheduler never signals or terminates PIDs.
- CPU-only declarations are trusted input. Evo does not inspect workload code to verify that it avoids GPU use.

API routes:
- `GET /api/v1/hardware/scheduler`
- `POST /api/v1/hardware/scheduler/jobs`
- `POST /api/v1/hardware/scheduler/dispatch?limit=5`
- `POST /api/v1/hardware/scheduler/jobs/{id}/start`
- `POST /api/v1/hardware/scheduler/jobs/{id}/finish`
- `POST /api/v1/hardware/scheduler/jobs/{id}/cancel`

This is a reservation ledger, not an execution engine or hard real-time scheduler. Reservations are advisory estimates; actual consumption can differ. Running jobs are not subtracted from telemetry again because their resource use should already appear in live system measurements. The scheduler does not launch commands, inspect process arguments, manage model servers, interrupt workloads, or guarantee resource isolation. It also does not automatically reconcile an externally terminated process after a crash; the user must update the persisted job state.


## Hardware Intelligence v3: managed workload execution

Reserved jobs can now be launched as Evo-managed child processes through an explicit user action.

- POST /api/v1/hardware/scheduler/jobs/{id}/execute accepts an argv array and timeout. The argv must match a prefix in workspace.allowed_commands; no shell is involved.
- The process runs with the configured workspace as its working directory, stdin disconnected, and obvious credential-bearing environment variables filtered.
- Evo captures the last 20,000 characters of stdout and stderr, records PID, start/finish timestamps, elapsed time, exit code, and timeout/error state.
- Two managed workload workers can run concurrently. Each command has a 1–900 second timeout; timeout handling signals only the dedicated process group created for that Evo-owned child.
- The Hardware workspace displays execution history and output. The existing external-start path remains available for jobs that users launch themselves.
- At startup, unfinished managed execution records are marked interrupted. Evo preserves the recorded PID and explicitly does not signal it; after an abrupt crash the child may still be running and must be inspected manually before retrying.

Managed execution records can also have these recovery states:

- `launching`: Evo requested a subprocess but had not yet recorded its PID.
- `launch_uncertain`: Evo restarted after requesting the subprocess but before recording its PID. The process may or may not be running. Evo does not terminate, signal, retry, or relaunch it; inspect it manually before retrying.

These states are terminal for automatic handling. A `launch_uncertain` record cannot be dispatched, retried, or externally marked completed.
- Managed executions are not resumable and are not hard resource-isolated. Scheduler admission is advisory; child CPU, RAM, and VRAM use can differ from estimates. The worker does not inspect or attach to the user's existing model server.

This is controlled command execution, not autonomous coding-agent orchestration. The coding agent still uses its separate per-action approval workflow. Commands must be deliberately added to the user's allowlist, and each launch requires a separate confirmation in the UI. This is not an OS sandbox: child commands run with Evo's user permissions and may access resources available to that account. The allowlist and confirmation reduce accidental execution; they do not provide privilege isolation.


## Hardware Intelligence v4: managed GPU process attribution

Managed execution telemetry now keeps two distinct measurement scopes:

- Host-wide peaks remain available for VRAM allocation, RAM, CPU/GPU utilization, temperature, and power. These can include unrelated concurrent workloads and are not process-attributed.
- GPU memory can additionally be attributed to an Evo-managed execution when an NVIDIA-reported GPU PID is verified through procfs to share the process group created and owned by that execution.
- The summary reports attributed GPU-memory peak, peak count of matching NVIDIA processes, sample coverage, and explicit attribution status counts. Raw process lists are not persisted.
- A missing execution PID, unavailable process group, or absence of a matching GPU process is represented distinctly; unknown attribution is never presented as zero usage.

Attribution is intentionally narrow. It covers only NVIDIA-reported GPU processes still visible in the same owned process group. A child that detaches into another process group may be missed. The keeper process group is an execution ownership boundary, not proof that every descendant remains attached. Host RAM and CPU are still system-wide; no process-level RAM/CPU accounting is claimed.

This remains observational only: telemetry attribution never attaches to, signals, terminates, or reconfigures processes. The model console's confirmed exact-PID stop (D-036) is a separate, explicitly confirmed exception outside attribution. The scheduler and runtime profiles are unchanged.


## Hardware Intelligence v5: managed process-group RAM attribution

Managed execution telemetry now also samples resident memory for processes verified to belong to the execution's persisted process group:

- The summary reports the peak process count and peak aggregate resident set size (RSS), plus complete-sample coverage and procfs attribution statuses.
- The process-group RSS measurement is separate from host-wide RAM usage and is never substituted for it.
- A procfs scan with unreadable or disappearing process records is marked partial and its memory total remains unknown; Evo does not present a partial sum as a complete measurement.
- RSS is the sum of each process's resident pages. Shared pages can therefore be counted more than once; this is not proportional set size (PSS) or unique physical memory.
- Processes that detach into a different process group are not included. Very short-lived processes between samples can be missed.

This remains observational only. Evo reads Linux procfs metadata for process-group membership and resident pages; it does not inspect command arguments or environments, signal processes, or change runtime settings. GPU process memory remains separately attributed using NVIDIA process telemetry. CPU utilization, GPU utilization, temperature, and power remain host-wide.


## Hardware Intelligence v6: managed process-group CPU attribution

Managed execution telemetry now estimates CPU consumed by processes verified in the Evo-owned process group:

- Per-process user and system CPU tick counters are sampled from Linux procfs. Deltas are divided by elapsed monotonic wall time to estimate consumed CPU cores; the percentage is normalized against the host's logical CPU count.
- The first complete sample establishes a baseline and is not counted as a CPU measurement. Partial procfs reads reset the baseline and remain unknown.
- Process-group CPU is reported separately from host-wide CPU utilization. It is not inferred from host load or total CPU usage.
- Newly observed processes are measured from the next sample onward. Processes that exit between samples may have final CPU time omitted; short-lived children and detached process groups can therefore be undercounted.
- This is observational only. Evo does not inspect process arguments, signal processes, change scheduling priority, or enforce CPU limits.


## Hardware Intelligence v7: CPU-aware workload admission

Scheduler jobs may declare expected CPU demand in core equivalents. For jobs with a CPU estimate, admission uses the latest host logical-core count and CPU utilization, subtracts CPU already reserved by other queued reservations, and preserves one logical core of headroom for the desktop and interactive work. Missing or invalid CPU telemetry leaves CPU-budgeted work queued as unknown; insufficient headroom defers it.

CPU demand is optional for backward compatibility. Jobs without a declared estimate continue to use existing RAM/VRAM admission and are explicitly not CPU-budgeted. This is advisory capacity accounting, not CPU affinity, quotas, preemption, or hard isolation. Estimates are user-supplied and actual CPU consumption can differ.


## Hardware Intelligence v8: telemetry freshness gate

Scheduler dispatch now requires a timezone-aware host telemetry timestamp no more than 15 seconds old (with at most five seconds of clock skew into the future). Missing, malformed, timezone-free, stale, or implausibly future-dated snapshots produce an explicit `unknown` decision and leave jobs queued. The decision records the freshness result and observed age for audit. This prevents a previously valid but obsolete capacity snapshot from authorizing a new reservation; refresh telemetry and dispatch again. The gate is conservative and does not change the advisory nature of resource estimates or create process isolation.


## Hardware Intelligence v9: CPU-aware runtime profiles

Runtime profiles may now store an optional expected CPU demand in core equivalents. A scheduler job linked to a profile inherits that CPU estimate when the job does not provide its own; an explicit job estimate always takes precedence. The resolved demand is persisted with the reservation and included in the decision evidence, so later profile edits do not silently rewrite an existing job's resource budget. Older profiles migrate additively with an unknown CPU estimate and remain backward-compatible. This remains advisory accounting: profile values are user-supplied, no CPU limits or affinity are applied, and missing CPU telemetry still fails closed for CPU-budgeted jobs.


## Hardware Intelligence v10: read-only GGUF architecture inspection

Saved runtime profiles can inspect a user-specified local GGUF file. The inspector reads a bounded header only (maximum 16 MiB), validates the GGUF magic/version and metadata structure, and extracts architecture, layer count, KV-head count, and head dimension when present or safely derivable. It does not read tensor payloads, modify the file, or persist profile changes. The Hardware UI presents results for explicit review; applying them changes only the unsaved editor fields, and the user must save the profile separately.

The GGUF trained context length is displayed as reference metadata and is never substituted for the runtime's active context setting. KV cache element types, resident VRAM, host RAM, CPU demand, offload distribution, and actual fit are not inferred. Missing architecture values remain unknown. Inspection is read-only and does not start, stop, attach to, or reconfigure any inference process.


## Hardware Intelligence v11: GGUF tensor inventory

GGUF inspection now includes a bounded read of the tensor directory (not tensor payloads). It reports the model file size, exact parameter count derived from tensor shapes, and per-tensor-type counts and parameter shares for the largest 16 type groups. Known GGML type identifiers are given readable names; unknown identifiers remain explicit numeric labels.

The tensor inventory is descriptive, not a weight-memory or VRAM estimator. It does not decode quantized blocks, calculate packed tensor byte sizes, infer GPU offload, or claim a runtime memory footprint. Tensor names and offsets are parsed only as structural fields and are not returned. The existing 16 MiB header limit and 100,000-tensor limit bound inspection work. Inspection remains read-only and requires explicit user review before any profile editor fields are applied.


## Hardware Intelligence v12: KV cache context planner

The Runtime Profiles workspace now projects KV-cache requirements across common context lengths using the profile's current layer count, KV-head count, head dimension, and K/V element sizes. The current custom context length is included when it differs from the preset values. Each projection uses the same 15% safety margin as the single-context estimate. K/V bytes per element come from the profile; free-form KV type labels are not decoded for quantization-block overhead, so the configured sizes must account for any such overhead.

These are KV-cache-only projections. They do not include model weights, runtime buffers, CUDA allocations, fragmentation, offload distribution, or other runtime overhead; they are not fit or VRAM-residency claims. Context lengths beyond a model's trained context may not be usable. The planner is local presentation logic and does not save profile changes or contact an inference runtime.


## Hardware Intelligence v13: combined VRAM context projections

The Runtime Profiles context planner now optionally combines each KV-cache projection with the profile's user-entered resident model VRAM estimate (which is explicitly defined as excluding KV cache). The resulting planning sum is shown only when that base estimate is present and valid. It is not a measured allocation, a fit decision, or a VRAM-residency guarantee. The KV portion retains the existing 15% margin; the model-residency input is used as entered. Runtime buffers, CUDA allocations, fragmentation, offload effects, and quantization-block overhead not represented by the configured K/V bytes per element remain outside the estimate.


## Hardware Intelligence v14: GGUF tensor payload accounting

GGUF inspection now calculates packed tensor payload bytes for tensor encodings with explicitly supported GGML block layouts. The calculation uses tensor shapes and the encoding's elements-per-block and bytes-per-block; it reads no tensor payload data. The result includes parameter coverage and names any tensor types or shapes whose storage layout is not supported. Unknown/new encodings and shapes that do not fit complete blocks are left unestimated rather than guessed.

The payload total excludes inter-tensor alignment padding, metadata, runtime buffers, allocator overhead, and offload effects. It describes model tensor storage in the GGUF representation, not actual resident VRAM or host RAM. It must not be copied into the profile's resident-VRAM field as though it were a measured runtime allocation.


## Hardware Intelligence v15: GGUF tensor storage breakdown

The GGUF inspection panel can expand a per-encoding breakdown for the 16 largest tensor-type groups. Each row shows tensor count, parameter count/share, and calculated packed payload bytes where the entire group is supported. A group remains unestimated if any tensor in it has an unknown encoding or an invalid block-aligned shape. This breakdown is explanatory and does not change runtime profiles or convert file payload size into resident memory.


## Hardware Intelligence v16: current GGML type-table correction

The supported GGML block-layout table was cross-checked against the upstream GGML type definitions and GGUF specification. This corrects Q8_1 from 40 to 36 bytes per 32-element block, adds Q2_0 (64 elements / 18 bytes) and F8_E4M3 (1 element / 1 byte), and marks legacy Q4_2/Q4_3 identifiers as removed rather than assigning them a storage layout. New or unknown identifiers remain unestimated until their upstream block size and type size are explicitly supported.

Reference: [GGML type definitions](https://github.com/ggml-org/ggml/blob/master/include/ggml.h), [GGML block structures](https://github.com/ggml-org/llama.cpp/blob/master/ggml/src/ggml-common.h), and [GGUF specification](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md). The upstream type enum is explicitly expected to evolve; this table therefore remains a deliberately bounded snapshot, not automatic compatibility with every future GGML type.

## Hardware Intelligence v17: GGUF tensor-data alignment validation

GGUF inspection now reads the optional UINT32 general.alignment metadata (default 32 bytes), validates that configured alignment is a power of two and a multiple of 8, and rejects tensor offsets that are not aligned to that boundary. The result reports the effective alignment, calculated absolute start, and on-disk byte span remaining from the tensor-data section start to end-of-file. The byte span includes inter-tensor padding and is not a decoded tensor-payload sum. This improves structural validation without reading tensor payloads or claiming that payload bytes are resident in RAM or VRAM. Zero-tensor metadata-only GGUF files remain valid.

Reference: [GGUF file structure and alignment rules](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md) and [llama.cpp GGUF reader](https://github.com/ggml-org/llama.cpp/blob/master/gguf-py/gguf/gguf_reader.py).

## Hardware Intelligence v18: quantization-aware KV cache planning

Runtime profile estimates and the context planner now account for the storage overhead of recognized llama.cpp KV cache types: F32, F16, BF16, F8_E4M3, Q8_0, Q4_0, Q4_1, Q5_0, Q5_1, and IQ4_NL. Quantized layouts are calculated per head using their actual GGML block element and byte counts; a head dimension that cannot form whole blocks remains unknown. Unrecognized labels retain the backward-compatible user-configured bytes-per-element fallback.

This is storage arithmetic only. Runtime/backend support varies by build, device, flash-attention path, and K/V pairing; a calculated memory requirement does not establish that a selected combination will execute efficiently or at all. The estimate retains the existing 15% safety margin.

References: [llama.cpp server cache-type options](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) and [GGML block layouts](https://github.com/ggml-org/llama.cpp/blob/master/ggml/src/ggml-common.h).

## Hardware Intelligence v19: swap telemetry

Live hardware telemetry now reports Linux swap total, available, used, and utilization percentage from /proc/meminfo. The Hardware workspace displays swap use separately from physical RAM. Swap is observational only: it is not counted as available RAM for workload admission and does not trigger automatic process or scheduling actions.


## Hardware Intelligence v20: Linux memory pressure stall telemetry

The live Hardware workspace now reads Linux Pressure Stall Information (PSI) from `/proc/pressure/memory`. It reports the `some` and `full` memory-stall percentages over 10-, 60-, and 300-second windows, plus cumulative stall time when available. This complements RAM and swap occupancy: PSI measures time tasks are actually stalled waiting on memory resources, rather than treating swap usage alone as proof of active pressure.

PSI is optional and kernel-dependent. Missing or unreadable telemetry remains unknown; Evo does not infer zero pressure or alter swap configuration. Both the Hardware advisory budget and workload admission defer background work when the 10-second `full` stall average reaches 1%, while swap occupancy alone never triggers that decision. Evo does not automatically throttle processes.


Historical PSI samples are now persisted with experiment resource measurements and exposed through the Hardware history endpoint. The Hardware workspace adds separate historical lines for `some` and `full` 10-second memory stalls, plus swap occupancy for comparison. Existing ResultsDB files gain nullable columns in place; existing experiment and resource rows are retained, and older samples remain unknown rather than being backfilled as zero.


## Hardware Intelligence v21: GPU operating-state telemetry

When supported by the installed NVIDIA driver, the Hardware workspace now reports current graphics and memory clocks, configured power limit, and active clock-event reason. NVIDIA returns this reason as a bitmask; Evo decodes known event flags and preserves unknown bits explicitly. It tries the current `clocks_event_reasons.active` field first and falls back to the legacy `clocks_throttle_reasons.active` spelling for older drivers. These fields use a separate optional `nvidia-smi` query: unsupported driver fields remain unknown and cannot suppress the primary GPU utilization, memory, temperature, or process readings. The data is observational; Evo does not change clocks, power limits, or fan settings. Reference: [NVIDIA DCGM clock-event masks](https://github.com/NVIDIA/DCGM/blob/master/dcgmlib/dcgm_fields.h) and [NVML clock-event reasons](https://docs.nvidia.com/deploy/nvml-api/620/api/group__nvmlClocksEventReasons.html).

GPU graphics, SM, and memory clocks and the configured GPU power limit are also retained in experiment resource samples, with nullable migrations for existing ResultsDB files. Hardware history charts expose all three clock series so experiment performance can be compared against operating frequency over time.

NVIDIA's `utilization.memory` signal is also sampled as GPU memory activity: the percentage of the sample interval during which global device memory was being read or written. It is shown live and retained in experiment history to help distinguish compute saturation from memory-activity saturation. It is not a direct measurement of bandwidth in GB/s. Reference: [NVIDIA queryable GPU utilization fields](https://nvidia.custhelp.com/app/answers/detail/a_id/3751/kw/platform).

Where the GPU exposes it, Evo also reports fan duty cycle as a separate optional probe and retains it in experiment history. Unsupported or passively cooled devices remain unknown; fan telemetry failure cannot suppress other GPU readings. This is observational only: Evo does not change fan curves or thermal controls.

Linux CPU frequency telemetry reads the kernel cpufreq policy's current frequency, reporting the mean and maximum across exposed policies. Policy-level values avoid counting a shared policy once for every logical CPU. Kernels or drivers that do not expose cpufreq policy readings remain unknown; this is not a measurement of guaranteed sustained all-core frequency. Both values are retained in experiment history to help diagnose CPU-offload performance alongside utilization and load.

Linux swap activity is measured from /proc/vmstat page counters (pswpin and pswpout) as MiB/s between successive samples. The first sample establishes a baseline; missing counters, non-positive elapsed time, or counter resets remain unknown rather than being reported as zero. Swap-in and swap-out rates are displayed separately and retained in experiment history. These rates describe paging activity, not disk-device throughput.

## Hardware Intelligence v22: explicit runtime fit assessment

Saved runtime profiles now receive a three-state memory fit assessment when sufficient inputs exist. Evo combines the user-supplied resident VRAM estimate with the architecture-derived KV-cache projection, compares that demand with observed free VRAM, and compares the user-supplied RAM estimate with observed available RAM. The assessment preserves 1,024 MiB of VRAM and 2,048 MiB of RAM as protected reserves. It reports either fits configured estimates, insufficient headroom, or unknown when any required estimate or telemetry is missing. This is a planning aid, not a guarantee of successful loading: actual runtime buffers, allocations, fragmentation, and offload behavior remain outside the model, and Evo never launches or changes a runtime as part of this check.


## Model surface (M2–M5, Phase 6)

The Hardware API also serves the model surface: `model-inventory`, `hf-search`, and `local-model-servers` (M3); `model-console/backends|preview|launch|stop` (M4); `model-connections` and `model-connections/connect` (M5); and the Phase 6 `model-discovery` and `model-acquisitions` endpoints (see `PHASE6_ARTIFACT_ACQUISITION.md` and `docs/autonomous-ui-rework/09-DECISIONS.md`).

Three boundaries hold across it:
- Loopback probes disclose ownership honestly: a server the current Evo session did not start is reported with `owned:false` and the note that Evo did not start it. The only signalling exception is the D-036 console stop (verified exact PID + HTTP model identity + explicit confirmation).
- M5 connections are session-scoped: they re-point the session's provider and never write `config.toml`.
- The console launch path is a directly supervised Evo child process group (no seccomp containment, no scheduler reservation; see `MANAGED-RUNTIME-LIFECYCLE.md`), not a managed-runtime lifecycle launch.

Current reality (verified 2026-12-09): the live Qwen4-35B-A3B server on :8000 (n_ctx 262144) is the process the M4 console launched on 2026-12-08 (pid 4035335). It is now orphaned (PPID 1) — no Evo backend supervises it — so the model-connections probe discloses that the current session did not start it. "Qwen4 35B live at 256k" is that console launch, not an Evo-managed runtime launch; the Phase 6 acceptance gate (Evo-driven discovery → acquisition → deployment → benchmark on an Evo-managed runtime) remains undemonstrated.
