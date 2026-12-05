# Phase 6 backend capability verification

Installing a backend and inspecting its ELF header does not establish that it
can start, that its dynamic dependencies resolve, or that a requested feature
is available. The capability probe is a separate, explicitly approved action.

## Approval and identity binding

`POST /api/v1/hardware/backend-installations/{job_id}/capability-probe`

The caller must send `approved=true`. The service accepts only a
completed Evo-managed installation, re-verifies its SQLite-bound promotion
marker and complete file inventory, and checks that the executable path still
matches the durable install result. A changed, missing, or unexpected file
causes a fail-closed refusal.

## Probe behavior

The probe invokes only the verified `llama-server` executable, first
with `--version` and then with `--help`. It uses a minimal
environment, a temporary working directory, no stdin, an eight-second timeout,
and POSIX child resource limits for CPU time, output file size, open files, and
core dumps. Each invocation starts a new process group. If the timeout expires,
Evo sends SIGKILL to that entire group and waits for the direct child, preventing
ordinary forked descendants from continuing after the probe has timed out. The result is stored durably in SQLite and can be read through the
corresponding `capability-probes` GET route.

Flags such as `--cpu-moe`, `--n-cpu-moe`, `--no-kv-offload`,
`--cache-type-k/v`, context, batch, and GPU-layer options are reported
only when observed in the actual binary's help output.

## Evidence semantics and limits

- A successful `--version` invocation is evidence that the dynamic
  loader resolved dependencies for that invocation.
- Help-text matches are capability hints, not proof that the feature works.
- Neither probe proves CUDA execution, Qwen4 architecture support, PLE/MoE
  correctness, model loading, memory fit, context stability, or throughput.
- A failed or timed-out probe is retained as incomplete evidence; it does not
  mark the backend as compatible.
- The probe is not a network sandbox. The executable is run only after explicit
  user approval and exact integrity re-verification.

Actual model/backend compatibility still requires a managed, approved model
load and controlled runtime experiments on the target machine.
