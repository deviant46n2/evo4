# Evo 4

Evo4 is a local-first, model-agnostic AI workbench and development system. Its immediate purpose is to make the user's existing hardware more useful through dependable local execution, resource-aware model/runtime management, and a practical assistant and coding workflow. Evo should progressively take over local repository inspection, editing, command execution, testing, builds, and evidence-gathering work currently performed with Kilo, while keeping Kilo available as a local validation and independent-review partner.

Local operation must remain useful without paid cloud services. Optional cloud providers and free tiers may extend capability, but no paid provider is a core dependency. GPT-6 is the current external reasoning partner, technical lead, and primary production-code author. Kilo provides local environment access, validation, and independent challenge; it is not the default implementation author. Evo does not yet directly control those external sessions.

The long-term ambition is a user-controlled substrate for increasingly capable AI systems, potentially including superintelligence, through software engineering, memory, context, tools, orchestration, evaluation, and controlled research. This is a distant ambition, not a claim about current capabilities.

The repository contains two independently usable applications:

- **Evo assistant** (`evo`): local conversations, persistent memory, and task tracking.
- **Evo Lab** (`evo-exp`): reproducible inference experiments, deterministic evaluation, and hardware telemetry. The lab is a permanent subsystem, not disposable scaffolding.


## Platform capabilities and ambitions

Evo should provide the environment to connect and manage different models, providers, and agent frameworks; experiment with memory, context, retrieval, and orchestration; evaluate individual and cooperative approaches; preserve reusable capabilities; and adopt new models without redesigning the platform around each release.

The long-term ambition is to support increasingly capable software-engineering systems through memory, context management, orchestration, tools, collaboration, evaluation, and controlled self-improvement. This is a research and product direction, not a claim about current autonomy or capability.

## Autonomous UI/UX recovery

The current scoped redesign mission, product vision, interactive implementation target, user workflows, technical guardrails, autonomous implementation process, memory/context requirements, and validation criteria are documented in [`docs/autonomous-ui-rework/`](docs/autonomous-ui-rework/00-MISSION.md). The explicit working-application requirements are in [`10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md`](docs/autonomous-ui-rework/10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md). This is a task-specific implementation brief; `ROADMAP.md` remains authoritative for overall sequencing and acceptance.

## Development philosophy

- Models and external frameworks are replaceable components, not architectural foundations.
- Evo4 owns its interfaces, integration contracts, experiment records, evaluation criteria, and orchestration.
- Substantial portions of Evo4 can be developed using deterministic mocks, fixtures, simulations, and conventional software testing without connecting real models.
- Real models are integration targets and experimental subjects, not prerequisites for development.
- Every major milestone should deliver reusable capability, experimentally validated improvement, or measurable expansion of what Evo4 can support.
- Prefer existing research and software rather than reinventing infrastructure without a demonstrated reason.
- Prioritize useful local execution and hardware efficiency now; the immediate next capability is model deployment discovery, using Qwen4-35B-A3B as the first end-to-end acquisition/configuration/validation target. Preserve existing user-managed models and runtimes. Pursue advanced cooperation and system-level research only when earlier capabilities are reliable and measured.

## Long-term self-development ambition

After the local execution, resource-management, memory, and evaluation foundations are reliable, the long-term design should support Evo4:

- Understanding its own architecture and development history.
- Identifying weaknesses and opportunities.
- Researching potential improvements.
- Designing and running isolated experiments.
- Implementing changes in controlled environments.
- Validating changes with independent evidence.
- Proposing or integrating approved improvements.
- Improving its own research, development, experimentation, and validation processes.

Autonomy should increase as reliability is demonstrated. Routine, reversible, authorized work should eventually be autonomous. Consequential actions require appropriate safeguards and authorization.

Safety, authorization, demonstrated reliability, and available resources are the constraints, not an arbitrary prohibition on self-development. Evo4 must not be allowed to declare its own improvements successful without independent validation and measurable evidence.

## Development continuity

See [`docs/DEVELOPMENT-CONTINUITY.md`](docs/DEVELOPMENT-CONTINUITY.md) for the current development state, accepted decisions, proposed decisions, and next recommended work. See [`docs/PRODUCT-REDESIGN-PLAN.md`](docs/PRODUCT-REDESIGN-PLAN.md) for the approved chat-first UI/UX vision and [`docs/UI-UX-INTERACTION-SPEC.md`](docs/UI-UX-INTERACTION-SPEC.md) for the screen-by-screen interaction specification.

## Current assistant capabilities

- Streams conversations through an OpenAI-compatible endpoint (initial target: llama.cpp); optional named endpoint/model profiles can be selected with `--provider NAME`, with API keys loaded from environment variables.
- Applies a configurable context-window budget, prioritizing persistent context and the current request over older chat history.
- Persists conversations and messages in SQLite; resume a conversation by ID.
- Retrieves relevant persistent memories, user lessons, and saved research notes into the model context.
- Stores memories with category, tags, source, confidence, timestamps, and access counts.
- Uses SQLite FTS5 when available, with a LIKE-based fallback.
- Includes a deterministic synthetic memory-retrieval benchmark reporting hit rate, recall@k, and mean reciprocal rank without touching the live database. It can compare SQLite FTS5 against the relevance-ranked LIKE fallback.
- Supports explicit memory creation, search, listing, and archival. User-directed supersession preserves replaced records and links; explicit supports/contradicts relationships are surfaced when related memories are retrieved.
- Stores user corrections and lessons with trigger phrases, provenance, category, and confidence; relevant lessons are retrieved into future conversations.
- Heuristically captures a small set of explicit first-person preferences, goals, project facts, and environment statements as tentative candidates. Candidates are not injected into model context until accepted; explicit "remember that ..." requests are saved directly with provenance.
- Persists lightweight tasks with priority and status.
- Uses only the Python standard library at runtime.
- Uses SQLite WAL with a 30-second busy timeout to tolerate short-lived contention between assistant and lab processes.
- Includes an approval-gated coding-agent loop with streamed tool calls for project inspection, file listing, reading, searching, writing, and running explicitly allowlisted commands. The agent receives a bounded, secret-filtered project overview and explicit instructions to inspect before editing, verify changes with tests, and report only observed results. After successful file writes, Evo independently reports whether a recognized test/check/build command exited successfully after the latest edit; otherwise the run is explicitly marked unverified or failed.
- Records agent runs and tool-call inputs/outcomes in SQLite for later review.
- Adds an explicit experiential-feedback loop: inspect prior agent runs, record success/partial/failure and user feedback, and optionally turn a verified correction into a reusable lesson linked to that run.

## Current Evo Lab capabilities

- Calls an OpenAI-compatible local chat-completions endpoint.
- `evo-exp doctor` checks server model discovery.
- Runs repeatable JSONL task suites.
- Records prompts, responses, model/server identity, runtime manifest, termination reason, status, timing, token usage, and deterministic evaluation.
- Captures optional model-file SHA-256 and allowlisted live llama.cpp /props metadata when the endpoint supports it; manually entered launch/KV settings remain explicitly labeled user-supplied.
- Sends a configurable sampling seed (when set), incremented deterministically per repetition.
- Classifies token-limit responses as truncated and unknown/non-success finish reasons separately; only explicit stop completions are scored as completed.
- Reports mean, median, and sample standard deviation for elapsed time, TTFT, and generation speed; incomplete runs are excluded from those performance aggregates.
- Samples NVIDIA GPU utilization, VRAM, temperature, power, compute-process identity/VRAM, CPU utilization, CPU load averages, and system RAM. Telemetry works without NVIDIA hardware for system metrics.
- Stores experiments and timestamped resource samples in SQLite.
- Produces per-run and aggregate reports as JSONL or CSV.
- Preserves failed and incomplete runs for diagnosis; legacy completions without a recorded finish reason are reclassified as unknown during migration.


## Requirements and installation

- Linux recommended; RAM telemetry reads `/proc/meminfo`.
- Python 3.11 or newer.
- NVIDIA `nvidia-smi` is optional for GPU telemetry.
- A running local server exposing OpenAI-compatible `/v1/models` and `/v1/chat/completions`.

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
cp config.example.toml config.toml
```

Edit `config.toml`; set `[server].model` to the exact model ID exposed by your server, or define named `[providers.NAME]` profiles and select one with `evo chat --provider NAME`, `evo code --provider NAME`, or `evo doctor --provider NAME`. Set `api_key_env` to the name of an environment variable rather than storing cloud credentials in the TOML file. Set `[assistant].context_window_tokens` to the configured model context size; this is a conservative estimate, not tokenizer-exact accounting. Evo Lab automatically snapshots an allowlisted subset of live llama.cpp /props metadata when available; launch arguments and KV-cache settings that the server does not expose remain manually supplied and are not inferred.

## Desktop interface (0.1 development milestone)

The desktop client is a React/Vite application backed by Evo's local Python API. The CLI remains fully supported. This milestone provides:

- Persistent conversations with automatic first-message titles.
- Search across conversation titles and message bodies.
- Conversation rename and deletion (including message cleanup).
- Streaming chat with Markdown, GitHub-flavored tables/lists, and readable code blocks.
- Copy-response controls, keyboard send behavior, a new-chat shortcut, loading/error states, and a responsive narrow-window layout.
- Provider/model identity and API connection status.

The desktop includes functional Memory, Models, Hardware, Experiments, Projects, Configurations (AI workflows), and Workspaces areas, with projects and conversations as the primary navigation scope:
- Coding-agent work happens in chat per the 2026-12-09 product directive; the desktop Agents view (task launcher, run approvals, lifecycle records) has been removed. The bounded coding agent remains available through the backend APIs, and chat coding tools (`list_files`/`read_file`/`write_file`/`run_command` scoped to the active project's checkout) are being delivered on `feat/chat-coding-tools`. Backend agent-run approvals still expire after ten minutes and are denied by default; API execution still requires a registered workspace ID.
- Memory can search active, archived, and superseded records; add user-sourced memories; archive active records; replace incorrect memories while preserving supersession provenance; and accept or reject automatically proposed candidates. Candidate records are not injected as trusted memory until accepted.
- Hardware shows live CPU/RAM/GPU metrics, NVIDIA compute processes, pressure warnings, and recorded resource history. Process command-line arguments are deliberately not exposed because they can contain credentials.
- Experiments displays Evo Lab run history and configuration aggregates, including tokens/sec, time-to-first-token, evaluation outcomes, and sampled VRAM/RAM peaks.
- Models is a run console: installed-model and backend pickers with one approval-gated RUN/STOP action (the M2–M5 lineage), plus the top-right model-connections dropdown that connects a running local model server — session-scoped, with ownership disclosed.
- Chat turns reserve their conversation before executor submission. Conversation deletion and turn reservation are synchronized, so queued work cannot lose its conversation. Chat now validates conversation IDs with a direct indexed lookup rather than scanning a capped history list, and reconciles the completed stream with the persisted transcript.
- Hardware resource management includes a persistent reservation-based workload queue. Queue admission/reservation does not itself launch work; a separate managed worker can launch explicitly approved argv commands and supervise only its own child process group. Managed executions retain bounded host-wide peak resource measurements (GPU memory/utilization, RAM, CPU utilization, temperature, and power) with sample-quality classification, successful-probe rate, per-metric coverage counts, and explicit non-attribution caveats; sparse or incomplete sampling is labelled, and these observations do not automatically rewrite saved profile estimates. Scheduler admission decisions are also retained in an append-only audit history with resolved demand, profile revision evidence, reasons, and dispatch-time capacity snapshots; expired reservations are recorded when discovered. These are historical observations, not guarantees about current capacity. Evo does not attach to or control existing services, change GPU clocks/power limits, or modify runtime settings. Pause/resume, live plan streaming, and automatic runtime provider switching are not implemented or simulated. Background-agent cancellation is implemented as cooperative cancellation at safe boundaries; an in-flight provider request cannot be interrupted. Closing the desktop client stops event delivery but does not interrupt an in-flight provider request.

Install the optional API dependencies and frontend packages:

```bash
python -m pip install -e '.[desktop]'
cd desktop
npm install
```

In one terminal, from the repository root, start the API:

```bash
evo serve
```

In another terminal:

```bash
cd desktop
npm run dev
```

Open the local Vite address shown in the terminal (normally `http://127.0.0.1:5173`). The API binds only to `127.0.0.1:8765`, restricts Host headers to loopback names, and allows only the local development/preview origins. Provider credentials remain in the Python process and are never sent to the browser.

### Desktop API

The API is versioned under `/api/v1`. Current routes:

- `GET /health` and `GET /capabilities`
- `GET /conversations?limit=100&q=...`
- `POST /conversations`
- `GET /conversations/{id}/messages`
- `PATCH /conversations/{id}` with a `title`
- `DELETE /conversations/{id}` (returns conflict while that conversation is active)
- `POST /chat` as a server-sent event stream
- `GET/POST /memories`, `POST /memories/{id}/archive`, `POST /memories/{id}/supersede`, `GET /memory-candidates`, and `POST /memory-candidates/{id}/review`
- `GET /agents`, `GET /agents/{run_id}`, `POST /agents`, and `POST /agents/{run_id}/approval`
- `GET /api/v1/task-workspaces?project_id=...&status=...&limit=...` to list isolated task-workspace operation records; `GET /api/v1/task-workspaces/{operation_id}` to inspect one operation and its conservative filesystem observations; and `GET /api/v1/task-workspaces/{operation_id}/review` for bounded review artifacts from completed isolated task workspaces. `GET /api/v1/task-workspaces/{operation_id}/files?path=...&limit=...` lists one directory level, and `GET /api/v1/task-workspaces/{operation_id}/file?path=...&max_bytes=...` reads a bounded UTF-8 text file. File inspection is read-only, limited to completed isolated workspaces, rejects traversal and symlink traversal, omits `.git` and excluded paths, and returns the pinned source revision with each response. A user-confirmed file-write endpoint exists at `POST /api/v1/task-workspaces/{operation_id}/file` to create or replace one bounded UTF-8 file in the isolated task worktree (the desktop Agents file browser that consumed it was removed with the 2026-12-09 directive; the endpoint remains). Existing files require the SHA-256 observed when opened, preventing stale edits from silently overwriting newer contents; writes reject symlinks, hard links, traversal, `.git`, excluded paths, and binary/NUL content. Each file write first records a durable pending intent, then finalizes its audit status after the filesystem operation. If Evo stops between those steps, a history read reconciles pending records older than a short 30-second grace period against the current file hash and reports applied, failed, or indeterminate rather than silently losing the audit trail. The grace period prevents a concurrent history request from misclassifying a write that is still in progress. History includes before/after hashes and is available from `GET /api/v1/task-workspaces/{operation_id}/changes` with bounded history metadata. This does not execute commands, commit changes, or modify the registered source checkout. Lifecycle inspection is read-only: it does not infer that a provisioning record is abandoned, mutate operation status, invoke Git, or remove worktrees. Provisioning/recovery-required records include guidance to inspect the recorded destination and Git metadata manually.

The capabilities endpoint is the source of truth for which future workspace areas the running backend actually supports. The browser is a presentation/client layer; conversation persistence, prompts, memory retrieval, provider calls, and assistant orchestration remain in Python/SQLite.


Additional desktop endpoints:

The desktop API exposes:
- `GET /api/v1/settings`, `PATCH /api/v1/settings/{setting_key}`, and settings-history/restore endpoints. The same validated registry backs the dedicated Settings workspace and chat tools, so supported assistant settings can be inspected or changed in ordinary conversation. Changes persist in the local SQLite database, apply to subsequent turns, use optimistic revision checks in the UI, and retain an auditable history. The initial registry covers response length/temperature, memory retrieval count, conversation-history limits, context budgeting, and trusted assistant instructions. Context budgeting does not resize or reconfigure the inference server.
- `GET/POST/PATCH /api/v1/configurations...` and revision endpoints for AI configuration management.
- `GET/POST/PATCH /api/v1/projects...` and `/api/v1/projects/{id}/checkouts` for project and checkout registration.
- `GET/POST/PATCH /api/v1/workspaces...` for registered workspaces.
- `GET /api/v1/hardware/current` — live CPU, RAM, NVIDIA GPU, GPU process, active provider/model, resource headroom, and advisory pressure status.
- `GET /api/v1/hardware/history` — recent persisted samples from Evo Lab runs.
- `GET /api/v1/hardware/runtimes` — heuristic local inference-process discovery without exposing arguments or environment variables.
- `GET/POST /api/v1/hardware/profiles` — save and list named runtime configurations.
- `POST /api/v1/hardware/estimate` — conservative model-file and architecture-derived KV-cache estimates; fit remains unknown without full runtime allocation data.
- `POST /api/v1/hardware/admission` — advisory allow/defer/unknown resource check with protected VRAM/RAM reserves.
- `GET/POST /api/v1/hardware/scheduler` — inspect the persistent workload queue and create workload entries.
- `POST /api/v1/hardware/scheduler/dispatch` — evaluate queued work and reserve capacity without launching it.
- `POST /api/v1/hardware/scheduler/jobs/{id}/start|finish|cancel` — explicitly confirm externally started work, record completion, or cancel queued/reserved work.
- `GET /api/v1/experiments` — recent experiment runs and grouped performance aggregates.

The desktop API initializes/migrates the Evo Lab tables in the same SQLite database used by the assistant. Older experiment databases gain the expanded telemetry columns in place; existing samples are preserved. Hardware polling is read-only. The dashboard deliberately does not expose process command-line arguments, which can contain credentials.


## Evo assistant commands

The direct `chat` and `code` CLI commands are privileged local-only modes. They use global TOML settings and do not enforce Registry workspace scope; the explicit acknowledgement flag is required. Use the desktop API for Registry-bound workspace execution.

```bash
evo doctor
evo doctor --test-tools
evo chat --i-understand-local-only
evo chat --conversation CONVERSATION_ID --i-understand-local-only
evo code --workspace /path/to/project --i-understand-local-only
evo conversations
evo backup backups/evo.sqlite3
evo memory add "The user prefers concise, evidence-based explanations" --category preferences --source user
evo memory search "explanation preferences"
evo memory list
evo memory candidates
evo memory accept CANDIDATE_ID
evo memory reject CANDIDATE_ID
evo memory archive MEMORY_ID
evo memory supersede OLD_ID "Replacement fact" --reason "User corrected the previous fact."
evo memory relate MEMORY_ID OTHER_ID --relation contradicts --evidence "Conflicting user-provided records."
evo memory relations MEMORY_ID
evo memory evaluate --cases tasks/memory-retrieval.json --top-k 5 --backend auto
# Compare the LIKE fallback independently:
evo memory evaluate --cases tasks/memory-retrieval.json --top-k 5 --backend fallback
evo learn add "Run tests before claiming success" --trigger "coding tests" --category coding
evo learn search "coding tests"
evo runs list --limit 20
evo runs summary
evo runs show RUN_ID
evo runs review RUN_ID --outcome failure --feedback "A targeted test passed but the full suite found a regression." --lesson "Run the full existing test suite after targeted checks." --trigger "coding regression tests"
evo research add "Paper notes" --url "https://example.org/paper" --content "Sourced notes go here."
evo research search "retrieval performance"
evo task add "Investigate llama.cpp context performance" --priority 2
evo task list
evo task status TASK_ID in_progress
```

The chat interface accepts `/new` and `/exit`. Conversation IDs are printed when exiting and can be used to resume later. The coding interface uses model tool calls; `evo doctor --test-tools` runs a harmless compatibility probe. Read-only tools run automatically, while every file write and command requires explicit approval. Commands must also match a prefix in `[workspace].allowed_commands`. Tool calls and outcomes are recorded for audit. A successful verification signal means a recognized check command exited zero after the latest file write; it is not proof that the change is correct.

## Evo Lab commands

```bash
evo-exp hardware
evo-exp doctor
evo-exp init-db
evo-exp run --tasks tasks/smoke.jsonl --repetitions 3
evo-exp report --limit 20
evo-exp summary --csv > summary.csv
```

See [the experiment protocol](docs/EXPERIMENT-PROTOCOL.md) and [the learning/memory implementation notes](docs/LEARNING-AND-MEMORY.md).

## Architecture and boundaries

- `evo_core`: assistant orchestration, provider adapter, configuration, and persistent application state.
- `evo_experiments`: independent experiment runner, evaluation, telemetry, and result aggregation.
- SQLite is the initial durable store. Conversation state, user memories and their explicit relations, task state, research captures, agent runs, tool events, and user run feedback have distinct tables.
- Provider access is behind an OpenAI-compatible adapter; model/runtime changes should not require replacing the assistant.
- The lab remains usable to evaluate Evo components from the outside.
- No unapproved code execution or self-modification is enabled in this version. Bounded background agent tasks can run only through the approval-gated application workflow; this does not constitute unrestricted autonomous operation.

## Important limitations

This is a substantial early foundation, not a validated finished assistant. It does not yet have a web research agent, semantic memory retrieval, robust automatic memory consolidation or contradiction resolution, or general autonomous task execution. Phase 6 now implements the first integrated model-deployment workflow foundations: model/backend discovery, approval-gated acquisition and side-by-side backend installation, configuration candidates, managed runtime proposals, bounded benchmarks, and immutable evidence. These foundations have passed independent source-level validation. Qwen4-35B-A3B does run at 256k context on the target machine, but through the ui-recovery line's model console, which launched the server on 2026-12-08; that process is now orphaned (no Evo backend supervises it) and the launch used the console's directly-supervised path, not the managed-runtime lifecycle. Evo's own end-to-end workflow has not yet acquired, configured, or launched Qwen4-35B-A3B on an Evo-managed runtime. Evo-driven model loading, CUDA execution, PLE/MoE behavior, memory fit, candidate comparison, and stable reproducible inference remain unverified; Phase 6 is not accepted. See `ROADMAP.md` for the acceptance gate and approval boundaries. Bounded background agent tasks, cancellation, event history, and restart recovery are implemented; this is not a general autonomous task engine, and background-agent resume is not implemented. The workload scheduler is a persistent reservation ledger, not an execution engine. Memory and research retrieval are lexical. Supersession and contradiction links are user-directed; Evo does not automatically decide which conflicting fact is true. Automatic memory capture is a small heuristic that creates tentative candidates; it is not general language understanding. The current assistant sends recent conversation history and selected memories/lessons/research; history and retrieved records have conservative character limits, not exact tokenizer-based token budgeting.

Experiential learning is deliberately user-grounded at this stage: Evo does not decide on its own that a task succeeded or promote its own speculation into trusted lessons. A user can review an agent run and record its outcome; an optional lesson is stored with `user-run-feedback` provenance and linked to the feedback record. This creates a traceable correction loop, not autonomous self-training.

The coding agent depends on OpenAI-compatible streamed tool-call support. Some llama.cpp builds/models may not support the expected tool-call format; this must be tested on the actual endpoint. The agent is bounded by a tool-round limit; reaching that limit is recorded as a failed/incomplete run rather than success. It is not a background autonomous worker. The streaming client targets common OpenAI-compatible SSE behavior; server-specific quirks must be tested on the actual endpoint. A successful CI run cannot validate the target machine, model, CUDA stack, or real-world response quality.

## Validation status

**At revision `20a3991`, the base branch was independently exercised against the user's Qwen3.8-27B llama.cpp server; later additions have not been re-validated against that live model.** Automated tests and CI are intended to catch basic regressions, not certify compatibility with your exact runtime. The first local validation should cover installation, `evo doctor`, a multi-turn chat, conversation resume, memory retrieval, task persistence, and the experiment smoke suite.

The memory benchmark is intentionally synthetic and isolated: it is a regression fixture for comparing retrieval implementations, not a claim about recall over a real user memory collection. The next step is to add user-curated held-out queries and measure retrieval against actual Evo memory records with consent.

The research and design rationale is maintained in the [research archive](https://github.com/deviant46n2/airesearchandtesting).


## Sample workspace data

Fresh installations can load reversible, clearly labeled sample memories, agent history, experiment results, and historical telemetry from the Memory, Agents, Hardware, and Experiments workspaces. Sample records are persisted in the configured SQLite database with explicit demo provenance; they are not real user activity or live hardware measurements. Use the workspace banner to load or remove them. See [the sample-data guide](docs/DEMO-DATA.md).

## Memory retrieval v2

Memory retrieval now combines FTS5 and parameterized LIKE candidate generation instead of treating them as mutually exclusive. A deterministic ranker weighs query-term coverage, content matches, tags/categories, exact phrase evidence, and a small FTS rank contribution. Results carry an inspectable score, matched terms, coverage, and a human-readable reason. The desktop Memory workspace includes a recall preview so users can test what Evo would retrieve before relying on it. This remains lexical retrieval: it does not claim semantic understanding or embedding-based recall.

Evaluation reports precision@k and zero-result rate alongside hit rate, recall@k, and reciprocal rank. Synthetic evaluation remains isolated from the live database and does not establish recall over personal memories.


## Hardware Intelligence v1

Hardware intelligence adds runtime discovery, persistent runtime profiles, architecture-aware KV-cache estimates, advisory workload admission, and a persistent reservation-based queue. The scheduler evaluates priority-ordered jobs against telemetry and outstanding reservations. Reserved jobs can be launched through a separate user-confirmed managed worker when their argv matches workspace.allowed_commands; the worker captures bounded output, enforces a timeout, and supervises only its own child process group. It does not attach to or control existing services such as llama-server, apply runtime profiles, or change GPU/runtime settings. Reservations are advisory rather than hard resource isolation. See [the hardware intelligence notes](docs/HARDWARE-INTELLIGENCE.md) for formulas, scheduler behavior, safety boundaries and limitations. Managed-runtime lifecycle now separately supports Evo-owned runtime proposal/approval, launch, readiness, health, measurement, stop, and fail-closed startup recovery. A real CUDA-backed 1.5B GGUF inference run has exercised this path, with GPU process/VRAM evidence on RTX 5070 Ti; a 27B GGUF run completed via CPU offload with documented memory-pressure and readiness limitations (no GPU-acceleration or universal-compatibility claim for 27B). Phase 5 is accepted; see [the roadmap](ROADMAP.md) for acceptance evidence and remaining scope.


## Managed workload execution

Reserved scheduler jobs can now run explicitly approved commands through Evo's managed worker. Commands are argv arrays (never shell strings), must match workspace.allowed_commands, run in the configured workspace, and have bounded captured output plus a configurable timeout. Evo records execution state and marks unfinished runs interrupted after restart without signalling potentially orphaned processes. This does not attach to or control an existing llama-server. See the hardware intelligence notes in docs/HARDWARE-INTELLIGENCE.md.


## Background agent execution

The desktop includes Projects, Configurations, and Workspaces areas backed by Registry APIs. Configuration records support immutable revisions and archive/reactivation. The accepted Phase 3 runtime factory binds workspace execution to the exact immutable configuration revision for chat, plan proposal, and coding-agent execution; archive/reactivation changes Registry status, not a running provider. Runtime switching is not automatic. The backend runs the approval-gated coding agent as a persistent background task; the desktop Agents workspace that exposed it was removed with the 2026-12-09 directive, and coding now happens in chat. Task lifecycle events are durable, worker claims are atomic, and cancellation remains cooperative at safe boundaries via the backend API. A provider request already in flight cannot be interrupted; Evo stops at the next safe boundary. On restart, unfinished tasks are marked interrupted and are not automatically replayed. See [Background Agent Execution v1](docs/BACKGROUND-AGENT-EXECUTION.md) for lifecycle, shutdown, API, and safety details. When enabled for a direct agent run or approved plan, task isolation creates a detached worktree pinned to the parent checkout revision; provisioning requires a clean source checkout and leaves the registered source checkout untouched. The run details provide a bounded, read-only review artifact with changed-file metadata, excluded/unreadable-file reporting, patch limits, and snapshot-stability status. Review is not an approval to merge, and task worktrees are not automatically deleted. Agents can also browse bounded UTF-8 files and apply explicitly confirmed, SHA-256-guarded edits inside completed task worktrees; successful writes are recorded in a per-operation audit history. This file-edit path does not run commands, commit changes, or alter the registered source checkout. The review endpoint is `GET /api/v1/task-workspaces/{operation_id}/review`.


## Agent Intelligence & Orchestration v1

Evo can ask the configured model to produce a bounded JSON task plan, save it for review, and execute it only after explicit user approval. Plans contain ordered steps with descriptions, expected outcomes, and verification instructions. The user can inspect the complete proposal before approving it. The desktop plan authoring/review views were removed with the 2026-12-09 directive; the plan API remains and is the inspection/approval surface today (the ui-recovery line's Orchestration workflow editor, unmerged, is the intended replacement surface). Each step is delegated sequentially to the existing coding agent; file writes and allowlisted commands still require their own per-action approval. Step results, plan lifecycle events, and terminal outcomes are persisted. A failed step stops later steps. Restart recovery marks approved or executing plans interrupted and never replays them.

This is supervised orchestration, not autonomous execution. Step completion currently means the coding-agent loop completed its step request; the recorded verification instruction is not yet an independent test oracle. There are no automatic retries, pause/resume checkpoints, durable approval restoration, or reliable per-plan resource estimates. Hardware admission is therefore explicitly not claimed by this milestone. See [Agent Orchestration v1](docs/AGENT-ORCHESTRATION.md) for API, lifecycle, and limitations.

## Roadmap and proposed development control plane

Evo4's agreed roadmap is recorded in [`ROADMAP.md`](ROADMAP.md). The proposed development control plane architecture is recorded in [`docs/DEVELOPMENT-CONTROL-PLANE.md`](docs/DEVELOPMENT-CONTROL-PLANE.md).

The approved chat-first product direction is recorded in [`docs/PRODUCT-REDESIGN-PLAN.md`](docs/PRODUCT-REDESIGN-PLAN.md). The initial chat-first working baseline has been reviewed and accepted; broad redesign is frozen, with targeted UX changes driven by demonstrated workflow needs. The scoped ui-recovery experiment delegated per `AGENTS.md` (2026-12-08) and documented in `docs/autonomous-ui-rework/` is an authorized task-specific exception; the 2026-12-09 directive made chat the coding surface and removed the Activity tab and agent-run UI. Project Provisioning v1 has been implemented and accepted.

The conceptual architecture is recorded in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). These documents record planning decisions and proposed architecture. They do not imply that the development control plane, lifecycle supervisor, or other proposed capabilities are implemented. Current implementation status remains described in `README.md` and `docs/AGENT-ORCHESTRATION.md`.
## Build policy

Every code-changing development pass must rebuild all affected runnable application artifacts before completion. The canonical local gate is `bash scripts/evo-validate.sh` (unittest suite, compilation, shell-script syntax checks, desktop production build, and Git whitespace checks). The underlying steps are:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
.venv/bin/python -m compileall -q src tests
cd desktop && npm run build
```

Expected artifacts include `desktop/dist/index.html`, `desktop/dist/assets/index-*.css`, and `desktop/dist/assets/index-*.js`. Documentation-only changes do not require binary rebuilds.

## One-click launcher

Evo includes `scripts/evo-launch.sh` for desktop use. It resolves the repository root from the script location, discovers `npm` from `PATH`, starts `.venv/bin/evo serve` if port 8765 is not already active, serves the production frontend build on `http://127.0.0.1:4173`, avoids duplicate backend/frontend instances, opens the browser, and logs to `~/.local/share/evo/launcher.log`. Its `--stop` action only signals processes recorded by this launcher after checking their PID start time, per-launch token, working directory, and command through a pidfd; it does not use broad process-name matching.

```bash
scripts/evo-launch.sh
scripts/evo-launch.sh --status
scripts/evo-launch.sh --stop
```

Generate and install a machine-local desktop entry and icon with `scripts/install-desktop-entry.sh`. The installer resolves the current checkout path, so moving or cloning the repository does not require editing a hard-coded home-directory path. The launcher can then be pinned to the nwg-dock-hyprland dock through `~/.cache/nwg-dock-pinned`.
