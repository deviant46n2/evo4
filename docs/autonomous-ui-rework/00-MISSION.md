# Autonomous UI/UX Recovery — Mission

**Target:** Evo 4 desktop application  
**Execution branch:** `experiment/qwen-autonomous-ui-recovery` (create it from `experiment/qwen-evo-functional-ui-handoff`, which contains the current documentation handoff and is based on the existing recovery documentation line).  
**Product owner:** User / CEO / Vision Officer  
**Autonomous implementer:** Qwen4 35B A3B through OpenCode + Basalt  
**Independent reviewer:** Kilo and/or GPT-6  
**Authority:** `ROADMAP.md` controls product priorities and acceptance gates. Existing `AGENTS.md`, `docs/PRODUCT-REDESIGN-PLAN.md`, `docs/UI-UX-INTERACTION-SPEC.md`, and `docs/ARCHITECTURE.md` remain in force except for the explicitly scoped temporary implementation-role delegation described in the task instructions.

## Mission

Recover Evo's desktop experience through a substantial, coherent UI/UX redesign. The present interface has become a major obstacle to the user's willingness to use the product. Do not settle for cosmetic polishing, isolated component restyling, or a new coat of paint over confusing information architecture.

Evo should combine:

1. The clarity, familiarity, and low-friction interaction of ChatGPT.
2. Capabilities that go materially beyond ChatGPT for a local AI workstation.
3. Deep configurability and observability without forcing complexity onto ordinary use.
4. Persistent memory and project continuity that reduce dependence on large conversation windows.

The result must be a genuinely usable desktop product, not a collection of subsystem dashboards. The required deliverable is a runnable, interactive application whose redesigned controls perform real supported actions. See `10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md` for the detailed product and functional handoff.

## Product promise

**Talk to Evo naturally. Evo manages the local AI environment, remembers what matters, and helps get work done.**

The user should not need to understand model formats, inference backends, GPU memory, orchestration graphs, retrieval algorithms, or internal service boundaries to complete ordinary tasks. Those capabilities must nevertheless be available, inspectable, and configurable when wanted.

## Outcomes

- A polished, cohesive, chat-first desktop application.
- Navigation and core workflows that are immediately understandable.
- Model discovery and acquisition as a first-class product capability.
- Backend discovery, compatibility assessment, installation, configuration, and validation as a coherent workflow.
- A settings system with sensible defaults and access to every supported meaningful setting.
- A powerful, trustworthy memory system with clear scopes, provenance, retrieval evidence, and correction.
- Advanced capabilities exposed through progressive disclosure rather than clutter.
- Existing working functionality preserved or improved, not silently removed.
- A working, interactive redesign implemented in the existing React/Vite desktop application—not merely a static Figma file, screenshots, or nonfunctional mockup.
- Visual and functional validation against the running application, including real browser interaction.

## Non-goals

- A superficial theme refresh.
- Treating Figma, MagicPath, screenshots, or a static design file as the final deliverable.
- Blindly cloning ChatGPT or another application.
- Replacing working backend/runtime architecture merely to simplify the frontend.
- Inventing capabilities that the backend does not implement.
- Hiding complexity by removing legitimate user control.
- Rewriting unrelated subsystems or the roadmap.
- Deploying to or modifying the user's everyday running Evo instance.
- Merging the implementation branch without owner approval.

## Definition of success

A user who has never seen Evo can open it, understand where to chat and how to create a project, and get a useful result without a tutorial. A power user can find and change advanced model, backend, memory, workflow, and autonomy settings without editing source files. The application feels like one product. Its important workflows work end to end, and the redesign is backed by browser-level evidence, regression checks, and an independent review.

A successful build is necessary but not sufficient. A passing test suite does not prove that the product is understandable or pleasant to use.
