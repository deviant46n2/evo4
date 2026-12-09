# Open-Source Adoption Register

This register records external software considered for Evo, why it is being considered, the evidence reviewed, and the current decision. It is an engineering decision log, not an endorsement list.

**Authority:** `ROADMAP.md` remains the sole authority for development sequence, dependencies, phase status, and acceptance gates. This register records component-level adoption decisions and evidence. `docs/ARCHITECTURE.md` defines the architectural ownership boundaries that every integration must preserve.

**Last reviewed:** 2026-12-09 (sequence framing and scope note refreshed; candidate audits remain the 2026-11-30 screening)

**Review status:** Initial source-level screening plus a focused OpenHands SDK source audit. No external candidate is approved as a production dependency.

**Scope note (2026-12-09):** This register tracks imported code dependencies. User-directed external runtimes are a separate category: per D-036 (`docs/autonomous-ui-rework/09-DECISIONS.md`) the user directed the Basalt server stack as the model console's launch backend for the Qwen4-35B-A3B profile. Evo owns the processes it launches; the stack is not an Evo Python dependency.

## Adopt-before-build policy

Evo should investigate mature open-source software before implementing substantial infrastructure itself. Reuse is preferred when it materially reduces total engineering effort or improves capability, reliability, security, or maintainability.

Open source is necessary but not sufficient. Before adoption, review:

- License and transitive dependency/license compatibility.
- Maintenance activity, release history, project maturity, issue quality, and test coverage.
- Security model, trust boundaries, permissions, process ownership, and failure behavior.
- Local/offline operation, provider flexibility, platform compatibility, and hardware fit.
- Runtime and operational footprint, dependency conflicts, upgrade burden, and exit/replacement cost.
- Integration fit with Evo's existing contracts and whether it creates duplicate sources of truth.
- A measurable acceptance test demonstrating a real advantage over the existing Evo implementation.

Prefer a bounded adapter or independently managed optional component over importing an entire application or surrendering Evo's authority to an external framework.

## Non-negotiable ownership boundaries

Evo remains authoritative for its identity and user controls, projects, AI configurations, workspace authorization, execution permissions and approvals, task identity and durable history, memory ownership and correction/forgetting semantics, evidence provenance, and resource policy.

An adopted component may implement a capability, but it must not silently become Evo's system of record or gain broader authority than the user granted. Components must be replaceable without rebuilding Evo's core product model.

Local-first/free-first remains a product constraint. No mandatory paid service, remote compute, or hosted account may become a hidden dependency.

## Candidate decisions

| Candidate | Capability considered | Initial assessment | Current disposition |
|---|---|---|---|
| [OpenHands SDK](https://github.com/OpenHands/software-agent-sdk) | Coding-agent loop, tools, event/runtime abstractions | MIT-licensed, actively released SDK with a substantial agent/event/tool/workspace implementation. The current SDK package requires Python >=3.12 (Evo's current baseline is Python 3.11); it brings a sizeable dependency surface including LiteLLM, FastMCP, Tree-sitter, and telemetry-related packages. `LocalWorkspace` executes commands on the host; the SDK's risk analysis and confirmation policies are not an OS sandbox. Docker/remote workspace options exist but would add a separate execution service and lifecycle. Evo already has its own tool loop, workspace binding checks, task-isolated Git worktrees, approval-gated writes/commands, managed process supervision, cancellation/recovery, and review artifacts. Importing the SDK would duplicate these control-plane responsibilities while forcing a runtime/dependency migration. | **Do not adopt the SDK for Phase 4.** Keep Evo's existing agent and execution architecture; borrow specific ideas only where a demonstrated gap exists. Reconsider only if a separately benchmarked agent engine offers material capability gains and can run behind Evo's workspace/authorization/execution contracts.
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Standardized external tool/resource/prompt integration | Current SDK declares MIT, Python >=3.11, and a production/stable classifier; it supports client and server roles over stdio, Streamable HTTP, and legacy SSE. Evo already has an internal function-tool schema/provider path, but the reviewed Phase 4 code does not establish a concrete external MCP interoperability requirement. MCP is a protocol/transport boundary, not an authorization or sandbox boundary; stdio servers run with the host process's privileges, and remote/local HTTP deployments require careful authentication, origin validation, and token handling. Pin the SDK/API version and treat server tool definitions/results as untrusted. | **Defer production integration; retain as the preferred interoperability standard.** Build a narrow client/server adapter only when a concrete tool/server integration is selected, with Evo-owned per-tool approval, scope, provenance, and execution policy.
| [llama-swap](https://github.com/mostlygeek/llama-swap) | Local inference-server lifecycle and model switching | MIT-licensed Go binary with no external runtime dependencies; supports many OpenAI/Anthropic-compatible servers, configuration-driven process launch/swap, profiles, TTL, health checks, metrics, and management APIs. Its configured commands can launch/stop local processes. API keys are equivalent rather than role-scoped; documentation says the default is allow-all unless access controls are configured, and warns that bearer keys are not a firewall. Management endpoints can unload/pause models, so exposing them or allowing an adapter to invoke them expands operational authority. | **Promising isolated Phase 5 prototype candidate, not yet accepted.** Evaluate only with disposable test servers and loopback-bound access; Evo must explicitly own the child processes and policy. Never point a prototype at, stop, reconfigure, or proxy-control the user's existing inference server without explicit authorization.
| [llama.cpp server router mode](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) | Native GGUF model routing, loading/unloading, memory-aware model residency | The upstream server has a router mode that spawns model-server children, routes OpenAI-compatible requests by model ID, supports configurable model autoload and concurrent residency limits, and can unload least-recently-used models to preserve a configured per-device memory margin. This is directly relevant to Evo's existing OpenAI-compatible provider and GGUF-oriented local inference path. It is engine-specific and does not manage unrelated runtimes. Its memory admission has important limits: host RAM is assumed unlimited, multimodal projector memory is not included, failed metadata measurements fall back to loading without memory checks, and if no unloadable model can make the minimum fit it still attempts loading and relies on the child `--fit` behavior. | **First Phase 5 prototype candidate for llama.cpp.** Prefer the native router over adding a separate proxy when managing llama.cpp-only workloads. Test only with a disposable router and models; Evo must launch and own the router process, pin its configuration, enforce its own resource/approval policy, and retain a direct-server fallback. |
| [Mem0](https://github.com/mem0ai/mem0) | Memory extraction, retrieval, entity linking | Apache-2.0 license and Python >=3.10 support confirmed. It brings vector-store and model/provider dependencies; hosted benchmark claims do not establish equivalent OSS/local performance. Must be compared against Evo's existing memory semantics and evaluated on identical tasks. | **Benchmark candidate.** No adoption decision until local quality, provenance, correction, deletion, and operational cost are tested. |
| [Letta Code](https://github.com/letta-ai/letta-code) | Persistent agent context and memory techniques | Useful design ideas, but a complete agent harness; cloud backend is the default and local backend is described as experimental. License and dependency details need further verification. | **Borrow ideas; defer integration.** Not Evo's memory or identity authority. |
| [Playwright](https://github.com/microsoft/playwright) | Browser automation and end-to-end UI regression | Mature browser automation/testing capability that may cover a gap in desktop/web UI verification. Need compare existing test infrastructure and browser/runtime cost. | **Evaluate for UI regression tests.** |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Stateful agent/workflow orchestration | MIT license and Python >=3.10 support confirmed. Evo already owns task orchestration and durable task records; adopting it wholesale risks duplicate workflow authority and unnecessary framework coupling. | **Defer.** Revisit only if a demonstrated orchestration gap justifies it. |
| [Graphiti](https://github.com/getzep/graphiti) | Temporal knowledge graph and provenance-aware retrieval | Apache-2.0 license and Python >=3.10 support confirmed. Requires graph database infrastructure and a service layer for tenancy, access control, and operations. No demonstrated need for graph storage yet. | **Defer.** Revisit if evaluations prove relational/semantic memory insufficient. |
| [Temporal](https://github.com/temporalio/temporal) | Durable distributed workflow execution | Powerful, but likely disproportionate operational complexity for Evo's current single-user desktop deployment. | **Defer.** Compare against existing managed execution/task persistence only when a concrete durability gap appears. |
| [XOPC](https://github.com/xopcai/xopc) | Potential whole-product foundation or source of patterns | User raised a valid maturity concern: the project appears young and lacks demonstrated operational history for the role of Evo's foundation. A whole-product fork would also transfer too much architectural authority. | **Do not adopt as Evo's base.** Individual patterns/components may be reconsidered only after source-level evidence. |

## Focused source audit: OpenHands SDK (2026-11-30)

The review compared the current upstream SDK package metadata and workspace/security/agent implementation with Evo's Phase 4 implementation and task-workspace contract.

- Upstream identifies the repository as MIT-licensed and publishes a modular SDK, tools, workspace backends, and Agent Server. Its release history and repository activity show an actively maintained project; this is a positive maturity signal, not proof of suitability.
- The current `openhands-sdk` package declares `requires-python = ">=3.12"`. Its direct dependencies include LiteLLM, FastMCP, Tree-sitter, Pydantic, HTTPX, and telemetry-related packages. Adding it to Evo is not a small dependency reuse; it implies Python baseline and dependency-resolution consequences.
- Upstream `LocalWorkspace` directly invokes local command execution. The documented production/sandboxed path uses Docker/remote workspace implementations and Agent Server. The SDK's security analyzer and confirmation policy assess or gate agent actions; they do not themselves provide kernel/container isolation.
- Evo already owns a bounded coding-agent tool loop; registered-workspace binding and invalidation checks; revision-pinned task worktrees; explicit approvals for writes and commands; managed process groups, timeout/output/resource contracts, cancellation and recovery; and reviewable diff/evidence artifacts. Those are precisely the responsibilities that must remain under Evo authority.
- Adopting OpenHands as the Phase 4 executor would therefore duplicate substantial Evo code and lifecycle state, introduce a Python-version mismatch and a large dependency surface, and still require Evo to retain its own authorization and managed-execution boundary. A thin adapter is possible in principle, but there is no demonstrated advantage yet to justify the integration cost.

**Decision:** do not integrate OpenHands SDK into Phase 4. Treat it as a reference implementation and revisit only against a specific measured gap. This is not a judgment that OpenHands is immature or poor software; it is a fit/duplication decision based on Evo's current architecture.

Primary evidence: [upstream repository and license](https://github.com/OpenHands/software-agent-sdk), [SDK package metadata](https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/pyproject.toml), [LocalWorkspace implementation](https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/openhands/sdk/workspace/local.py), [workspace/security architecture](https://docs.openhands.dev/sdk/arch/overview).

## Focused source audit: MCP Python SDK (2026-11-30)

The current SDK repository identifies the package as MIT-licensed, requires Python >=3.11, and declares a production/stable classifier. The README documents both client and server APIs and stdio, Streamable HTTP, and SSE transports. The current `pyproject.toml` exposes the SDK's dependencies dynamically and includes HTTP, schema-validation, OAuth/JWT, ASGI, and observability-related components; use the core package without optional CLI extras unless the CLI is specifically needed, and pin a reviewed version.

Evo already has a native function-tool schema and OpenAI-compatible provider path. The Phase 4 code reviewed here does not establish a concrete external MCP server integration gap. Adding MCP now would therefore create a new integration surface without advancing the local execution bridge. The protocol also does not confer safety: stdio servers share the host client's privileges, tool definitions are untrusted model context, and Streamable HTTP requires proper origin/authentication/token handling. Tool approval, workspace scoping, execution authority, and provenance must remain Evo responsibilities.

**Decision:** retain MCP as Evo's preferred interoperability standard, but defer production integration until a concrete server/tool use case justifies it. At that point, prototype a narrow adapter with pinned tool definitions, explicit per-tool authorization, scoped credentials, bounded inputs/outputs, and OS isolation appropriate to the server's privileges.

Primary evidence: [MCP Python SDK repository](https://github.com/modelcontextprotocol/python-sdk), [SDK package metadata](https://github.com/modelcontextprotocol/python-sdk/blob/main/pyproject.toml), [official local-server security guidance](https://modelcontextprotocol.io/docs/tutorials/security/local-server-security), [official security best practices](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices).

## Focused source audit: llama.cpp router mode and llama-swap (2026-11-30)

The upstream llama.cpp server now includes a router mode: one router process can discover configured/cached GGUF models, spawn per-model server children, route requests by model ID, constrain simultaneously loaded models, and unload least-recently-used models when needed to preserve a configured device-memory margin. It supports disabling automatic model loading and choosing memory-aware residency behavior. Its reported memory includes device-level min/max/effective estimates, but host RAM is assumed unlimited, multimodal projectors are not included in memory estimates, failed measurements can bypass memory checks, and it may still attempt a load when its minimum estimate does not fit. This is directly aligned with Evo's existing OpenAI-compatible provider and avoids a separate proxy for llama.cpp-only workloads. It is not a universal runtime manager and remains specific to llama.cpp.

**Preferred order:** evaluate the native llama.cpp router first for llama.cpp workloads. Evo should own the router process and its configuration as one managed runtime, while the router owns its own child processes; Evo must never independently signal those children. Use Evo's measured telemetry and resource policy to select router settings, and keep the direct single-model server path as a fallback.

llama-swap remains a capable cross-runtime alternative. It is MIT-licensed and distributed as a Go binary with no external runtime dependencies. It can launch configured inference-server commands, route requests to model-specific processes, manage TTL and health checks, expose metrics/logs, and provide model unload/pause/resume and profile APIs.

The operational boundary is consequential: a configured `cmd`/`cmdStop` is process-execution authority, and management APIs can stop or pause inference services. Upstream documentation states that API keys are not role-based and are not a firewall; default access is permissive unless security is configured. Any deployment must bind to loopback unless network exposure is deliberately designed, set authentication, restrict who can reach management endpoints, and run only processes Evo explicitly owns. A proxy can be configured, but that does not authorize Evo to take control of an already-running unmanaged server.

**Decision:** defer llama-swap as the first manager. Test native llama.cpp router mode first against a disposable local model-server fixture and measure startup/switch latency, VRAM margin behavior, process recovery, telemetry accuracy, and compatibility with Evo's resource policy. Only prototype llama-swap if cross-runtime support is a demonstrated near-term requirement. Do not connect either prototype to or alter the user's current llama-server without explicit permission.

**Installed-binary compatibility audit (2026-11-30):** A read-only local audit found `/usr/lib/ollama/llama-server`, reported as `0.9.0-dev` (build 1, commit `6c01da627`), supplied by Arch package `ollama 0.40.16-1.1`. Its `--help` explicitly lists `--models-dir`, `--models-preset`, `--models-max`, `--models-memory-margin`, and `--models-autoload` / `--no-models-autoload`. No local llama.cpp source checkout was found in the searched standard locations. This establishes CLI-surface compatibility only; it does not establish functional behavior or prove that the Ollama-packaged binary is equivalent to a standalone upstream llama.cpp release. Do not conflate the package version with the embedded llama.cpp build version. No server was started, no request was sent, and no model file was inspected. Functional testing remains outstanding and must use a separately launched disposable fixture, never the user's current inference server.

Primary evidence: [llama.cpp server router documentation](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [llama.cpp server architecture notes](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README-dev.md), [llama-swap repository and README](https://github.com/mostlygeek/llama-swap), [llama-swap configuration reference](https://llama-swap.ai/docs/reference/config), [llama-swap API-key/security guidance](https://github.com/mostlygeek/llama-swap/blob/main/docs/kb/guides/api-integration/api-keys-and-auth.md).

## Adoption workflow and decision states

Use these states consistently:

1. **Discovered** — potentially relevant; no meaningful review yet.
2. **Screened** — repository, license, architecture, and broad fit reviewed.
3. **Investigating** — source-level review or isolated prototype underway.
4. **Benchmarking** — compared with Evo's current implementation using defined tasks.
5. **Accepted** — evidence supports integration; adapter, ownership, security, and upgrade plan documented.
6. **Deferred / Rejected** — reason recorded; reconsider only when the stated condition changes.
7. **Integrated** — implementation landed and validated; record exact Evo commit, upstream version/commit, tests, and rollback/removal path.

No candidate becomes an adopted dependency merely by appearing in this register. A prototype is not production adoption. Any accepted integration must have an explicit owner boundary, failure/recovery behavior, security review, license review, and measurable acceptance criteria.

## Next evaluation sequence

The initial technical sequence, as framed at the 2026-11-30 review (historical ordering; `ROADMAP.md` remains the sole authority):

1. Phase 5 hardware/runtime management is accepted (2026-12-04); Phase 6 model acquisition/deployment is the current focus. The llama.cpp router-mode and llama-swap prototypes remain unstarted; if evaluated, keep them in a disposable environment with every user-owned inference service untouched.
2. Keep MCP as the interoperability standard; defer implementation until a real external tool/server integration is selected.
3. After profile and admission validation, prototype native llama.cpp router mode in a disposable environment; evaluate llama-swap only if a cross-runtime manager is justified. Never attach either to unmanaged runtimes.
4. Map Evo's existing memory implementation before comparing Mem0 on a shared, locally runnable evaluation set.
5. Add Playwright only if current UI tests do not already provide equivalent end-to-end coverage.

This sequence is provisional engineering work ordering, not a replacement for the authoritative roadmap. Update `ROADMAP.md` if it changes phase dependencies or priorities.
