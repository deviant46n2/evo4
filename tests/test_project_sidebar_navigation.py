import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")


class ProjectSidebarNavigationTests(unittest.TestCase):
    def test_sidebar_renders_projects_as_an_expanding_navigation_area(self):
        self.assertIn('aria-label="Projects"', APP)
        self.assertIn('className="project-navigation-trigger"', APP)
        self.assertIn('aria-expanded={expanded}', APP)
        self.assertIn('setExpandedProjectId(nextExpanded)', APP)

    def test_expanding_a_project_sets_the_new_conversation_scope(self):
        self.assertIn('if (!expanded) switchScope(project.project_id, null)', APP)
        self.assertIn('startProjectConversation(project.project_id, false)', APP)

    def test_project_navigation_exposes_conversations_and_project_details(self):
        self.assertIn('className={active === conversation.id ? "project-conversation-row active" : "project-conversation-row"}', APP)
        self.assertIn('Project details and settings', APP)
        self.assertIn('>Workspaces</button>', APP)

    def test_global_conversation_navigation_remains_available(self):
        self.assertIn('all-conversations-link', APP)
        self.assertIn('switchScope(null, null)', APP)

    def test_project_navigation_has_collapsed_sidebar_styles(self):
        self.assertIn('.sidebar.collapsed .project-navigation-trigger', CSS)
        self.assertIn('.project-navigation-details', CSS)


if __name__ == "__main__":
    unittest.main()