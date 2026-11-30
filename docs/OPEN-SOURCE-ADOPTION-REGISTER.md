# Open-Source Adoption Register

This register records external software considered for Evo, why it is being considered, the evidence reviewed, and the current decision. It is an engineering decision log, not an endorsement list.

**Authority:** `ROADMAP.md` remains the sole authority for development sequence, dependencies, phase status, and acceptance gates. This register records component-level adoption decisions and evidence. `docs/ARCHITECTURE.md` defines the architectural ownership boundaries that every integration must preserve.

**Last reviewed:** 2026-11-30  
**Review status:** Initial source-level screening plus a focused OpenHands SDK source audit. No external candidate is approved as a production dependency.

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
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Standardized external tool/resource/prompt integration | Strong standards-based integration candidate. Exact version/API stability, transport security, dependency footprint, and current Evo integration gaps need confirmation before selection. | **High-priority evaluation.** Adopt only where it replaces bespoke integration work. |
| [llama-swap](https://github.com/mostlygeek/llama-swap) | Local inference-server lifecycle and model switching | MIT license confirmed in repository. Go binary, configuration-driven, broad compatible-server support, and runtime management APIs are promising. Must be tested against Evo's runtime ownership and resource policy; never seize or reconfigure an unmanaged running server. | **High-priority hardware/runtime evaluation.** Optional independently managed component, not a default takeover of existing runtimes. |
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

The initial technical sequence is:

1. Continue Phase 4 using Evo's existing coding-agent, task-workspace, and managed-execution foundations; do not add OpenHands SDK absent a specific measured gap.
2. Map concrete gaps in Evo's tool integration surface, then evaluate MCP as an optional interoperability standard rather than replacing Evo's internal tool/permission model.
3. Evaluate llama-swap as an optional runtime manager with strict process ownership and opt-in lifecycle control.
4. Map Evo's existing memory implementation before comparing Mem0 on a shared, locally runnable evaluation set.
5. Add Playwright only if current UI tests do not already provide equivalent end-to-end coverage.

This sequence is provisional engineering work ordering, not a replacement for the authoritative roadmap. Update `ROADMAP.md` if it changes phase dependencies or priorities.
