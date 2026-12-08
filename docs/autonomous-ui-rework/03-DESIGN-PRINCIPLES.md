# Visual and Interaction Design Principles

## Desired result

Create an original, polished desktop design that feels as clear and effortless as ChatGPT while expressing Evo's distinctive local-AI capabilities. Do not copy another product's layout blindly. Use reference products as quality benchmarks, not templates.

## Visual hierarchy

- Chat and conversation navigation dominate the default view.
- Secondary capabilities are easy to find but visually quieter.
- Advanced technical information appears in context or in dedicated advanced views.
- Each screen should have one obvious primary action.
- Use whitespace, grouping, typography, and alignment to communicate structure rather than excessive borders, cards, or color.
- Avoid dashboard grids as the default home screen.
- Avoid persistent status badges for every subsystem.

## Consistency

Establish and use shared tokens for:
- Typography scale and weights.
- Spacing.
- Surface/background hierarchy.
- Borders and separators.
- Radius.
- Elevation/shadows.
- Interactive states.
- Semantic colors.
- Icon sizing and alignment.

Build reusable primitives and patterns before styling every screen independently. Do not introduce multiple competing visual languages.

## Density and progressive disclosure

- Default screens should be calm and readable.
- Use expandable sections, detail panels, tabs within a workspace, popovers, and advanced sections to reveal complexity.
- Keep related controls together.
- Avoid hiding important state behind obscure menus.
- Advanced settings must remain discoverable through navigation and search.
- Dense technical tables are appropriate for inventories and diagnostics, not for the main chat experience.

## Typography and content

- Optimize for long-form conversation, code, tables, and technical output.
- Keep line lengths comfortable.
- Use clear heading hierarchy and restrained emphasis.
- Ensure code blocks, diffs, logs, and long tool output remain readable.
- Use plain language for user-facing labels; explain unavoidable technical terms.
- Avoid vague labels such as "Manage", "Configure", or "Advanced" without contextual meaning.

## Interaction quality

- Provide immediate feedback for actions.
- Make hover, focus, pressed, disabled, loading, success, and error states deliberate.
- Support keyboard navigation and shortcuts where appropriate.
- Avoid hover-only functionality.
- Preserve drafts and selections across reasonable navigation transitions.
- Do not use animation to conceal latency or make the interface feel busy.
- Respect reduced-motion preferences.
- Use confirmation only for meaningful destructive or consequential actions, not routine navigation.

## Accessibility and resilience

- Semantic controls and labels.
- Keyboard-operable menus and dialogs.
- Visible focus.
- Adequate contrast.
- Screen-reader names for icon-only controls.
- Responsive behavior for resized desktop windows.
- Useful empty, loading, offline, error, and partial-data states.
- No critical information conveyed by color alone.

## Design exploration

Before committing to a visual direction:
1. Inspect the current application and identify its actual component system and constraints.
2. Capture screenshots of the important current workflows.
3. Identify the largest usability and hierarchy problems.
4. Explore at least two materially different design directions when the architecture permits.
5. Select one coherent direction and explain the tradeoffs in the audit.
6. Implement the complete shell and core workflow consistently before polishing low-priority details.

Do not spend the whole task producing mockups. The objective is a working, validated application.


## Working application over static mockups

Design exploration must lead directly into a working application. A static Figma canvas or screenshot can help compare visual directions, but it does not satisfy this mission. Build the shared design system in the existing React/Vite application and keep it runnable for hands-on review. Every primary control must have a meaningful behavior backed by an existing API or a documented implementation task; do not leave inert controls or fake success states. Validate the actual rendered application in a browser, including navigation, forms, overlays, editing, save/reload, error states, and keyboard operation. The current Figma file is an exploratory reference for one Memory screen only, not a canonical design or clickable prototype.
