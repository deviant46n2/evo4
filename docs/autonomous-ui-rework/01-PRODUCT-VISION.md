# Product Vision

## The design thesis

Evo should feel as immediately approachable as ChatGPT while offering the capabilities ChatGPT does not provide because Evo owns the local AI environment.

Use ChatGPT as a reference for interaction simplicity, not as a feature ceiling or a visual template to copy pixel-for-pixel. Preserve familiar conversational behaviors where they are effective. Design original, coherent experiences for Evo's deeper capabilities.

## Two layers, one product

### The everyday layer

The default experience should be calm and obvious:

- Conversations are the primary workspace.
- The user can start a global or project conversation quickly.
- The active project and model are clear without dominating the screen.
- The composer is always easy to find.
- Work-in-progress is visible but unobtrusive.
- Results, files, approvals, and useful evidence return to the conversation.
- Memory and project continuity happen automatically where safe.
- Routine configuration is handled through good defaults and automation.

### The power layer

Advanced users can inspect and control the full system:

- Model catalog, discovery, download, integrity verification, and local inventory.
- Backend catalog, compatibility evidence, installation, version management, and rollback.
- Hardware-aware deployment planning and runtime configuration.
- Fine-grained settings, profiles, overrides, and history.
- Memory inspection, search, sources, confidence, corrections, and retrieval controls.
- Workflow/orchestration configuration and runtime state (the orchestration UI was removed by the 2026-12-09 directive, D-038; the plan APIs remain).
- Permissions, autonomy, resource budgets, and concurrency.
- Diagnostics, experiments, measurements, and reproducible deployment records.

These are not separate applications. They are connected views into one assistant and its capabilities.

## Product principles

1. **Conversational first:** the assistant is the front door, not a dashboard.
2. **Simple by default, powerful on demand:** advanced controls are discoverable and never silently removed.
3. **Automate routine work:** model/backend selection, memory retrieval, context assembly, and organization should require minimal manual administration.
4. **Make automation legible:** show what was selected, why, what is happening, and what remains uncertain.
5. **Local-first:** core utility must not depend on paid cloud services.
6. **Model/backend agnostic:** no single model family, provider, runtime, or agent framework owns the product.
7. **Hardware-aware:** local hardware and its constraints are first-class inputs to recommendations.
8. **Evidence over claims:** distinguish declared support, detected capability, tested behavior, and unknowns.
9. **Continuity:** conversations, projects, memory, settings, artifacts, and tasks build on each other.
10. **User authority:** the user controls goals, consequential permissions, and acceptance.
11. **Progressive disclosure:** don't put every subsystem on the home screen.
12. **Coherence:** the same design language, terminology, and interaction rules apply throughout.

## Model and backend experience

A user should be able to say, in ordinary language, "I want to run this model locally." Evo should guide or automate the complete supported path:

1. Discover candidate models and trusted sources.
2. Explain model variants, formats, quantizations, licenses, and storage needs.
3. Check local hardware and storage constraints.
4. Discover compatible inference backends and compare them on evidence.
5. Install a backend safely when needed, side-by-side and with provenance.
6. Generate an appropriate configuration for the exact model, backend build, and hardware.
7. Validate actual inference and resource behavior.
8. Save a reproducible deployment profile.

The interface should make the happy path approachable while keeping each consequential operation explicit and inspectable. Do not imply that download, install, activation, and execution are the same action.

## Settings philosophy

Every supported meaningful setting should be configurable. This does not mean every setting belongs in the primary navigation or should be exposed without explanation.

Provide:
- Sensible automatic defaults.
- A clear basic settings experience.
- An advanced view for detailed controls.
- Search across settings.
- Explanations, units, valid ranges, and impact where known.
- Inherited global/project/workflow/profile values and explicit overrides.
- Reset-to-default and revision/history where supported.
- Clear indication when a setting is unsupported, unavailable, estimated, or requires restart/revalidation.

Do not expose fake controls or UI-only settings that do not change actual behavior.

## Memory philosophy

Memory is a core product capability, not merely a list of notes. Its purpose is to preserve useful continuity across conversations and projects while reducing unnecessary transcript replay.

The system should automatically capture, organize, retrieve, reconcile, and update useful knowledge. It must preserve provenance and uncertainty, avoid cross-project leakage, and let the user inspect and correct it.

The objective is not to claim that a memory system literally replaces a 256K context window. The objective is to make the available context far more effective by retrieving the right durable knowledge and reconstructing the right working state rather than repeatedly loading irrelevant history.

## Product tone

The product should feel capable, calm, precise, modern, and trustworthy. Avoid both sterile enterprise-dashboard density and playful decoration that competes with the work. Prefer clear language over internal engineering terminology; advanced terminology can appear in advanced views with explanations.


## Implementation medium and design iteration

The target is a working, interactive redesign of Evo's existing React/Vite desktop application. Static mockups and Figma designs may support exploration, but they are not the deliverable. The user wants to navigate and operate the redesigned application in a browser, then continue refining it through hands-on feedback. Keep the application runnable at coherent milestones. Do not wait for MagicPath or Figma to be available. The existing conversation sidebar and chat experience are the preservation baseline; redesign the supporting workspaces as one coherent system. The approved three-level Memory explorer and the functional expectations are specified in `10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md`.
