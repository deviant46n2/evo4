# Interactive Product Implementation Brief

**Status:** Approved direction for the Qwen UI/UX recovery implementation
**Date:** 2026-12-08
**Authority:** `ROADMAP.md` remains authoritative for sequencing and acceptance. This document clarifies the product experience and implementation deliverable for this UI/UX mission.

**Superseded in part (2026-12-09, `ac3b7cf1`; D-038):** chat is the coding surface. The Activity tab, the agent-run UI (in-chat activity panel, task launcher), and the §4 Orchestration workflow-editor surface were removed; §3's "inline task/activity/approval presentation" no longer describes shipped product. This brief remains the historical record of the approved direction, not a current-state description.

## 1. What Qwen is being asked to build

Build a **working, interactive redesign of the existing Evo desktop application**. The deliverable is the application running in a browser, not a static Figma file, a set of screenshots, or a nonfunctional visual mockup.

The user wants to continue refining the design by actually using it: navigating between pages, opening and editing memory, changing workflow nodes, inspecting hardware/model information, and exercising real controls. Every primary visible control introduced or retained in the redesigned surfaces must have a meaningful behavior. Do not leave decorative buttons, dead navigation, inert forms, or fake success states.

Use the existing React/Vite desktop application and its real API/backend contracts. Preserve working backend capabilities. Add or change backend/API behavior only when a demonstrated workflow gap requires it, with tests and appropriate review. If a capability is not implemented by the backend, represent it honestly as unavailable, planned, or read-only; do not fabricate live data or claim a setting was applied.

## 2. Design collaboration and iteration

The user prefers to refine the product through natural conversation and hands-on interaction, not by learning design terminology.

- Make a coherent first implementation pass without requiring the user to approve every spacing, component, or routine engineering decision.
- Keep the application runnable throughout meaningful milestones so the user can inspect it and give concrete feedback.
- Treat feedback as product direction and update the relevant design/decision documents.
- Do not declare the design frozen merely because a mockup exists or because an initial implementation is complete.
- Do not block implementation on MagicPath or Figma availability.
- Figma may be used as an optional editable visual reference. The current Figma file is only an early exploratory reconstruction of one Memory screen; it is not a complete clickable prototype, not the canonical design, and not an implementation requirement.
- The previous MagicPath prototype is an imperfect visual reference only. Its source and visuals may be consulted where accessible, but it is not authoritative and must not block progress.
- The running Evo application is the primary medium for design review. Use browser-level interaction and screenshots to validate the actual result.

## 3. Preserve the existing conversation experience

The existing sidebar and conversation interface are the strongest part of the current product direction and should be preserved as the starting point. Do not redesign them wholesale.

Retain the familiar ChatGPT-like conversational experience:
- Persistent sidebar with Projects and Conversations, each with a clear add/new action.
- Project-specific conversation lists distinct from global conversations.
- Simple project creation/import and folder connection flows.
- Search across conversations.
- Conversation-first interaction, composer, transcript, and inline task/activity/approval presentation.

Improve only where a demonstrated usability issue requires it. Avoid introducing a separate "start coding task" destination or turning the home screen into a metrics dashboard. Conversation remains the primary control surface for the entire application.

## 4. Redesign the supporting workspaces as one coherent product

Every non-conversation page should feel like a view into the same assistant and share one visual system. Keep the default experience calm and understandable; expose technical depth through progressive disclosure.

### Overview

A useful orientation and continuation surface, not a dashboard full of unrelated metric cards. Prioritize current project/context, recent work, meaningful system readiness, and clear routes back into conversations or relevant capabilities. Do not duplicate the conversation home screen.

### Memory — three-level explorer (explicitly approved)

The user explicitly approved this structure:

1. **Memory universe:** show a compact overview of collections/topic clusters, counts, scope, and useful high-level signals. Do not render every memory as a graph node.
2. **Topic exploration:** opening a collection reveals its subtopics and grouped memories. Support search, filtering, and navigation without overwhelming the user.
3. **Individual memory inspection/editing:** show the actual memory content, scope (global/project/conversation as applicable), source conversation or artifact, timestamps, provenance, confidence/verification, freshness/current status, and relationships. Allow supported edits, correction, archival, and supersession with clear consequences.

Memory is automatically extracted and organized from useful conversation/project activity, in a Hermes-like experience. The user should not have to manually curate every record. The long-term model is shared project-specific memory available across conversations in that project, plus appropriately scoped global memory. Never leak knowledge across project boundaries.

The visual graph is an optional navigation/relationship lens, not the database and not the primary organization mechanism. It must not attempt to render thousands of records simultaneously. The design must remain usable with hundreds or thousands of memories. Prefer collection/topic aggregation, progressive loading, and search.

Do not imply that all automatic extraction, semantic clustering, deduplication, contradiction resolution, or consolidation is already implemented. Connect to existing behavior where available; clearly expose gaps and propose backend work separately when needed. Preserve SQLite as the source of truth and all existing provenance/history guarantees.

### Orchestration

Make orchestration understandable as a visual workflow editor rather than a wall of configuration forms.

- Show a clear workflow canvas with nodes and directional connections.
- Nodes represent meaningful roles/steps/capabilities (for example reasoning, planning, retrieval, implementation, review, tools, or model selection), not arbitrary decorative boxes.
- Selecting a node opens an inspector for its actual supported configuration.
- Support adding/removing nodes, editing node properties, and creating/removing/reconnecting edges where the underlying workflow model permits it.
- Make global, project, and per-node settings/instructions distinguishable, including inherited values and overrides.
- Show validation, unavailable capabilities, and execution/runtime state honestly.
- Provide readable linear/list access and keyboard-accessible alternatives; do not make canvas dragging the only way to edit.
- Saving must persist through a real supported API. If the current backend only supports bounded sequential plans rather than a general graph, represent that limitation explicitly and do not pretend arbitrary graph execution works.

### Models and backend acquisition

Treat model and inference-backend management as a first-class Evo differentiator.

- Discover models and trustworthy acquisition sources.
- Explain variants, formats, quantizations, licenses, file sizes, and storage requirements when known.
- Show local inventory and acquisition progress.
- Discover compatible inference backends and compare model/hardware support, features, security, maintenance, and measured performance evidence.
- Support safe side-by-side backend installation/version management where the backend supports it.
- Generate hardware-aware configuration candidates for the exact model/backend/build.
- Distinguish download, verification, installation, configuration, activation, launch, readiness, and validated inference.
- Preserve user-managed models, runtimes, and services. Never silently replace or stop them.
- Do not assume llama.cpp is the only backend. Do not claim compatibility or performance without evidence.

### Hardware and runtime

Make this a useful system-information and runtime utility, not merely a few GPU cards.

- Present CPU, GPU, VRAM, RAM, storage where available, driver/runtime versions, detected inference processes, model/runtime identity, and resource headroom.
- Distinguish live, cached, stale, estimated, historical, unavailable, and unknown values at the point of use.
- Show timestamps and source/coverage where useful.
- Explain resource pressure and deployment estimates without presenting estimates as guarantees.
- Make runtime lifecycle and resource controls visible only where supported and authorized.
- Preserve read-only observation boundaries and existing process-safety rules.

### Settings

Provide a coherent settings center with sensible defaults and meaningful depth.

- Search settings and group them by understandable purpose.
- Offer a simple/basic view and an advanced view.
- Expose every meaningful setting the backend actually supports, with units, ranges, explanations, and impact where known.
- Distinguish global defaults, project overrides, workflow/node settings, and profile-specific values.
- Show inherited versus overridden values.
- Provide reset/history where supported.
- Identify settings that require restart, revalidation, or are unavailable.
- Never create UI-only controls that do not change actual behavior.

## 5. Visual direction

Aim for the simplicity and clarity of ChatGPT, with Evo's own identity and workstation depth.

- Calm, polished, modern desktop application.
- Clear typography and strong information hierarchy.
- Restrained use of color, borders, cards, badges, and decorative graphics.
- Consistent spacing, surfaces, radii, iconography, and interaction states.
- Avoid overcomplicated dashboard layouts and dense technical data on default views.
- Use compact summaries with detail-on-demand.
- Make loading, empty, offline, stale, partial, error, success, and disabled states deliberate.
- Support keyboard navigation, visible focus, accessible names, reduced motion, and resized desktop windows.

Do not overfit to the early Figma Memory screen or reproduce a reference pixel-for-pixel. Establish a shared design system from the actual Evo application and apply it consistently.

## 6. Functional acceptance expectations

A page is not complete because it looks finished. For each redesigned workspace, identify the user journeys and make the important paths work end to end.

At minimum:
- Navigation opens the correct page and preserves relevant context.
- Search and filters change the displayed results.
- Collection/topic navigation drills into the next Memory level and back.
- Memory detail can be inspected and supported edits/corrections are persisted.
- Orchestration nodes and edges can be manipulated within the actual supported workflow contract; save/reload preserves changes.
- Model/backend inventory, discovery, and acquisition controls invoke real supported operations or clearly state why they are unavailable.
- Hardware refresh and history states use actual telemetry APIs and label stale/estimated data.
- Settings changes persist, are read back, and report whether they apply immediately or require restart/revalidation.
- Errors and denied/unsupported operations are visible and recoverable.
- Keyboard and accessible alternatives exist for core interactions.

Use browser automation or equivalent real browser interaction to test the rendered application. Capture before/after screenshots for the principal screens and record the tested paths. Automated unit tests and a successful production build are necessary but not sufficient.

## 7. Scope and safety

This remains a UI/UX recovery mission, not an unrestricted rewrite.

- Inspect the actual current frontend, backend contracts, tests, roadmap, and working tree before implementation.
- Preserve existing functionality, APIs, user data, settings, conversations, memory, project records, models, backends, and running services.
- Do not deploy to or alter the user's everyday running Evo instance.
- Do not weaken authorization, approval, project-scope, process, or filesystem boundaries to make a UI interaction easier.
- Do not fabricate demo data as live state. Fixtures may be used in isolated tests and must be visibly identified if ever shown in the product.
- Do not expand backend scope without a demonstrated blocker and a documented, tested change.
- Keep implementation isolated on the designated feature branch and retain the review/acceptance gates in the root and scoped AGENTS instructions.

## 8. Completion report

For each coherent milestone, report:
- Screens/workflows completed.
- Real interactions implemented and their backend/API source.
- What remains read-only, unavailable, estimated, or simulated (simulation should normally be confined to tests).
- Browser journeys and screenshots captured.
- Automated tests and production build results.
- Known gaps and the next useful milestone.

Use the repository's completion-state vocabulary: implemented, validated, independently reviewed, integrated, accepted. Do not conflate them.
