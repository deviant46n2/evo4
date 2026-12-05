# Phase 6 deployment planner — evidence contract

The read-only deployment planner is the decision layer between model/backend
discovery and any acquisition or runtime action.

## Inputs
- Pinned model repository revision and filename-grouped GGUF quantization sets.
- Destination filesystem free-space observation and configured reserve result.
- Hardware telemetry captured by the existing hardware sampler.
- Local backend executable identity, adjacent-library inventory, and static
  capability evidence.

## Outputs
- Selects a quantization group only when exactly one matching group exists.
- Identifies backend candidates whose static evidence includes Qwen4
  architecture, PLE, and MoE graph tokens; these are not runtime validated.
- Reports observed GPU/RAM/disk telemetry and derived free VRAM only when both
  total and used VRAM are valid observations.
- Separates storage feasibility from unknown memory/runtime dimensions.
- Lists exact evidence still required before execution can be proposed.

## Deliberate non-inferences
The planner does not calculate or choose GPU layer count, KV-cache type,
context length, batch size, expert placement, PLE placement, resident VRAM/RAM,
throughput, or stability. Static strings/symbols and GGUF file sizes cannot
justify those values. Active MoE parameters are not treated as resident memory.

## Authorization boundary
This is a read-only report. It does not download model/backend artifacts,
compile, install, register, activate, launch, alter profiles/databases, create
the destination directory, or touch existing services. A future execution
proposal must separately identify exact artifacts, backend build and
dependencies, destination, resource/time limits, launch arguments, and rollback
plan. Approval of a plan is not implicit authorization to execute it.

## API
GET /api/v1/hardware/model-deployment-plan?destination=...&quantization=Q4_K_M

The existing model-discovery endpoint remains the underlying discovery report.
The planner endpoint reuses that report and returns the evidence-graded proposal.
