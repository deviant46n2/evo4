import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")


class ProjectSidebarNavigationTests(unittest.TestCase):
    def test_projects_and_conversations_are_independent_sidebar_sections(self):
        self.assertIn('aria-label="Projects"', APP)
        self.assertIn('aria-label="Conversations"', APP)
        self.assertIn('className="projects-navigation-heading"', APP)
        self.assertIn('className="conversations-navigation-heading"', APP)
        self.assertIn('aria-label="Create project"', APP)
        self.assertIn('aria-label="New conversation"', APP)

    def test_project_rows_expand_and_select_project_creation_scope(self):
        self.assertIn('className="project-navigation-trigger"', APP)
        self.assertIn('aria-expanded={expanded}', APP)
        self.assertIn('setExpandedProjectId(nextExpanded)', APP)
        self.assertIn('if (!expanded) switchScope(project.project_id, null)', APP)
        self.assertIn('startProjectConversation(project.project_id, false)', APP)

    def test_global_conversation_list_excludes_project_conversations_even_when_project_history_is_loaded(self):
        self.assertIn('const globalConversations = conversations.filter(conversation => !conversation.project_id && !conversation.workspace_id)', APP)
        self.assertIn('{globalConversations.map(conversation =>', APP)
        self.assertIn('{globalConversations.length + (showPinnedActiveConversation && !showArchived ? 1 : 0)}', APP)
        self.assertIn('{!loadingConversations && globalConversations.length === 0', APP)
        self.assertIn('const activeConversationIsGlobal = Boolean(activeConversation &&', APP)
        self.assertIn('activeConversationIsGlobal &&', APP)
        self.assertIn('assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }, true)', APP)
        self.assertNotIn('all-conversations-link', APP)

    def test_project_conversation_rows_remain_scoped_to_their_project(self):
        self.assertIn('conversation.project_id === project.project_id && (showArchived', APP)
        self.assertIn('Project details and settings', APP)
        self.assertIn('>Workspaces</button>', APP)

    def test_global_new_conversation_explicitly_uses_global_scope(self):
        self.assertIn('createConversation({ projectId: null, workspaceId: null })', APP)
        self.assertIn('scopeBodyFor(targetScope)', APP)

    def test_project_creation_wizard_uses_existing_project_and_checkout_apis(self):
        self.assertIn('project-wizard-backdrop', APP)
        self.assertIn('Import Git repository', APP)
        self.assertIn('Select local folder', APP)
        self.assertIn('git_remote: projectWizardSource === "git" ? projectWizardGitRemote.trim() : null', APP)
        self.assertIn('/checkouts', APP)
        self.assertIn('The remote is saved to the project. This flow does not clone the repository.', APP)

    def test_sidebar_sections_and_wizard_have_responsive_styles(self):
        self.assertIn('.conversations-navigation', CSS)
        self.assertIn('.sidebar.collapsed .conversations-navigation-heading', CSS)
        self.assertIn('.project-wizard-backdrop', CSS)
        self.assertIn('.project-wizard-sources', CSS)


if __name__ == "__main__":
    unittest.main()
