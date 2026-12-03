# Evo

Evo is a local-first, model-agnostic AI workbench for personal assistance, software development, and controlled local AI experimentation. Its immediate purpose is to make an existing computer more useful through dependable local tools, supervised repository work, and resource-aware use of local models.

The project is ambitious, but the current product is an early, single-user system—not an autonomous general-purpose agent or a finished model-management platform. This README describes the working product at a high level; the roadmap and subsystem documents carry the detailed engineering contracts.

## What exists today

- **Assistant:** conversations with an OpenAI-compatible model endpoint, SQLite persistence, resumable conversations, lexical memory/lesson/research retrieval, user-managed tasks, and an approval-gated coding agent.
- **Projects and workspaces:** a Registry for projects, checkouts, AI configurations/revisions, and workspaces, with scoped runtime construction and project/workspace isolation.
- **Supervised development workflow:** background agent tasks, plans requiring approval, bounded tool access, cooperative cancellation, durable lifecycle history, isolated task worktrees, and bounded review/edit operations within completed task workspaces.
- **Evo Lab:** repeatable JSONL inference experiments, deterministic evaluation, runtime metadata capture where supported, hardware telemetry, and JSONL/CSV reports.
- **Hardware and execution foundations:** runtime profiles and conservative resource estimates, advisory admission/reservation scheduling, bounded managed command execution, and a managed lifecycle for runtimes Evo explicitly launches.

These capabilities have different maturity levels. In particular, hardware/runtime management is the active Phase 5 development and validation focus; its presence in the application does not mean Phase 5 has been accepted.

## What is not yet delivered

- Semantic or embedding-based memory retrieval; current retrieval is lexical.
- Automatic discovery of unfamiliar model/backend compatibility or reliable derivation of working KV-cache, context, and offload settings. This is the planned Phase 6 capability.
- Universal model/runtime compatibility or hard resource isolation. Scheduling and estimates remain advisory where documented.
- Unrestricted autonomous coding, automatic merge/deployment, autonomous self-modification, or automatic replay of interrupted work.
- Direct control of external ChatGPT/GPT-6 or Kilo sessions.
- Multi-user or network-hosted operation.

The long-term ambition includes increasingly capable, user-controlled AI systems and potentially advanced self-development research. That is a research direction, not a description of current capability.

## Architecture and operating boundaries

- Local operation must remain useful without a paid cloud service. External providers are optional and replaceable.
- The core Python package uses the standard library at runtime. FastAPI/Uvicorn are optional desktop/API dependencies.
- SQLite is the initial durable store; the current product is designed for one local user.
- The desktop API binds to loopback. It is not a network-facing multi-user service.
- Evo may execute only explicitly authorized work within its defined workspace and command boundaries. Managed process control applies only to processes Evo launches and can identify safely.
- A successful test or build is evidence for that check, not proof of overall correctness or target-machine compatibility.

## Requirements

- Linux is the recommended development/runtime platform.
- Python 3.11 or newer.
- A running local server exposing OpenAI-compatible `/v1/models` and `/v1/chat/completions` for model-backed chat and experiments.
- Node.js/npm for the desktop frontend.
- NVIDIA `nvidia-smi` is optional; system telemetry remains available without NVIDIA hardware.

## Install and run

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[desktop]'
cp config.example.toml config.toml
```

Configure the model endpoint and exact model ID in `config.toml`. Keep provider credentials in environment variables; do not commit secrets.

Start the local API:

```bash
evo serve
```

In another terminal, install and run the desktop:

```bash
cd desktop
npm install
npm run dev
```

For a local CLI session, use `evo doctor` and the commands shown by `evo --help`. The CLI's direct local-only modes have different scope guarantees from Registry-bound desktop/API execution; see the architecture documentation before using them on project data.

## Validation

The repository's standard checks are:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
.venv/bin/python -m compileall -q src tests
cd desktop && npm run build
```

Run the relevant checks against the exact commit being reviewed. This README intentionally does not publish a floating test count or imply that an old green run validates later commits. Target-hardware, live-model, and failure-recovery claims require separate evidence.

## Documentation

- [Roadmap](ROADMAP.md) — sole authority for priorities, sequence, phase status, dependencies, and acceptance gates.
- [Documentation index](docs/README.md) — document roles, subsystem references, and historical records.
- [Development continuity](docs/DEVELOPMENT-CONTINUITY.md) — concise handoff snapshot; refresh branch/commit facts before acting.
- [Architecture](docs/ARCHITECTURE.md) — durable entities, boundaries, and platform-wide engineering contracts.
- [Development instructions](AGENTS.md) — collaboration, safety, implementation, and validation rules.
- [Product redesign plan](docs/PRODUCT-REDESIGN-PLAN.md) — approved chat-first product direction.
- [Hardware intelligence](docs/HARDWARE-INTELLIGENCE.md) — telemetry, profiles, estimates, admission, and scheduling.
- [Managed runtime lifecycle](docs/MANAGED-RUNTIME-LIFECYCLE.md) — owned runtime lifecycle and operational boundaries.
- [Agent orchestration](docs/AGENT-ORCHESTRATION.md) and [background execution](docs/BACKGROUND-AGENT-EXECUTION.md) — supervised task and plan behavior.
- [Experiment protocol](docs/EXPERIMENT-PROTOCOL.md) — reproducible Evo Lab experiments.

## Licensing

No `LICENSE` file is currently present. Public visibility does not by itself grant permission to use, modify, or redistribute this repository. Choose and add a license before inviting outside contributions or reuse.
