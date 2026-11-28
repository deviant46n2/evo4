import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")


class DesktopNavigationContractTests(unittest.TestCase):
    def test_mobile_toggle_exposes_navigation_relationship_and_state(self):
        self.assertIn('id="primary-navigation"', APP)
        self.assertIn('aria-controls="primary-navigation"', APP)
        self.assertIn('aria-expanded={mobileNavOpen}', APP)
        self.assertIn('aria-label={mobileNavOpen ? "Close navigation" : "Open navigation"}', APP)

    def test_mobile_drawer_keeps_conversation_history_and_scope_controls_available(self):
        self.assertIn('.sidebar.mobile-open .history{display:flex', CSS)
        self.assertIn('.sidebar.mobile-open .project-context{display:block}', CSS)
        self.assertIn('.sidebar.mobile-open .nav-item:not(.selected){display:flex', CSS)

    def test_mobile_drawer_has_backdrop_escape_and_focus_return(self):
        self.assertIn('className="mobile-nav-backdrop"', APP)
        self.assertIn('event.key === "Escape" && mobileNavOpen', APP)
        self.assertIn('firstFocusable?.focus()', APP)
        self.assertIn('mobileNavToggleRef.current?.focus()', APP)

    def test_mobile_drawer_respects_reduced_motion(self):
        self.assertIn('@media(prefers-reduced-motion:reduce)', CSS)
        self.assertIn('.sidebar{transition:none}', CSS)

    def test_secondary_navigation_closes_the_mobile_drawer(self):
        for destination in ("agents", "memory", "hardware", "experiments", "configurations", "workspaces"):
            self.assertIn(
                f'onClick={{() => {{ setMobileNavOpen(false); setView("{destination}"); }}}}',
                APP,
            )

    def test_archived_project_name_remains_in_chat_breadcrumb(self):
        self.assertIn(
            'projectNames[headerProjectId] || projects.find(project => project.project_id === headerProjectId)?.name || "Project"',
            APP,
        )

    def test_conversation_rename_and_delete_use_the_conversations_owning_scope(self):
        self.assertIn('const fallbackScope = activeRef.current === dialog.conversation.id', APP)
        self.assertIn('const params = scopeParamsFor(conversationScope);', APP)


if __name__ == "__main__":
    unittest.main()
