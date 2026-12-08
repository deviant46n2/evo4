# Validation and Acceptance

## Validation layers

### Functional
- Every visible control performs its advertised action.
- Core workflows work end to end against the actual API.
- Global and project conversation scopes remain correct.
- Search, navigation, project switching, settings, model/backend flows, and memory actions preserve state.
- Loading, empty, offline, error, and partial states are handled honestly.
- No regressions to existing functional areas.

### Visual
- Inspect screenshots of the main shell and every major workspace.
- Test at multiple desktop window sizes, including narrow and wide.
- Check spacing, alignment, hierarchy, typography, contrast, overflow, scroll behavior, and consistency.
- Verify long conversations, code, tables, forms, and dense inventories.
- Ensure advanced information is available without overwhelming default views.

### Accessibility
- Keyboard-only navigation.
- Visible focus.
- Semantic names and labels.
- Menus and dialogs support correct focus behavior.
- Contrast and non-color status cues.
- Reduced-motion support.

### Technical
- Focused tests for changed behavior.
- Frontend production build.
- Relevant backend tests if API behavior changes.
- Canonical repository validation command at coherent milestones.
- Browser console and network inspection.
- No new dependency or architecture guard regressions.

### Independent review
A separate reviewer should inspect the exact implementation branch/HEAD and challenge:
- User workflow completeness.
- Visual coherence and usability.
- Preservation of existing capabilities.
- Backend/API contract correctness.
- Accessibility and failure handling.
- Security, data, and runtime boundaries.

The author must not describe its own review as independent.

## Acceptance criteria

The work is ready for owner review when:

1. The default experience is clearly conversational and easy to understand.
2. Navigation for projects and conversations is coherent and matches the approved scope rules.
3. Settings are discoverable and supported settings are genuinely configurable.
4. Model acquisition and backend management have clear, truthful, usable experiences wherever the current backend supports them.
5. Memory and project continuity are understandable and inspectable.
6. Advanced capabilities remain accessible without cluttering the everyday interface.
7. Existing working functionality has not been silently removed.
8. Main workflows have been exercised in the running application with recorded evidence.
9. Production build and relevant regression checks pass, or failures are explicitly documented.
10. An independent review has examined the exact HEAD.
11. Progress, decisions, limitations, and handoff are current.

The user retains final product acceptance and any decision to merge or deploy. A green build alone is not acceptance.
