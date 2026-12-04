import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
API = (ROOT / "src" / "evo_core" / "api.py").read_text(encoding="utf-8")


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
        self.assertIn('startProjectConversation(project.project_id)', APP)

    def test_one_sidebar_history_follows_selected_project_and_global_search(self):
        self.assertIn('const globalConversations = conversations.filter(conversation => !conversation.project_id && !conversation.workspace_id)', APP)
        self.assertIn('const visibleConversations = search.trim()', APP)
        self.assertIn('conversations.filter(conversation => conversation.project_id === scopeProjectId)', APP)
        self.assertIn(': globalConversations;', APP)
        self.assertIn('{visibleConversations.map(conversation =>', APP)
        self.assertIn('{visibleConversations.length + (showPinnedActiveConversation && !showArchived ? 1 : 0)}', APP)
        self.assertIn('{!loadingConversations && visibleConversations.length === 0', APP)
        self.assertIn('aria-label="Search all conversations"', APP)
        self.assertIn('placeholder="Search all conversations…"', APP)
        self.assertIn('Search results across all conversations', APP)
        self.assertIn('assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }, true)', APP)
        self.assertNotIn('all-conversations-link', APP)

    def test_project_navigation_has_no_duplicate_conversation_search_or_list(self):
        self.assertNotIn('Search project conversations', APP)
        self.assertNotIn('project-conversation-row', APP)
        self.assertEqual(APP.count('className="search-wrap"'), 1)
        self.assertNotIn('Project details and settings', APP)
        self.assertNotIn('setView("projects")', APP)
        self.assertNotIn('view === "projects"', APP)
        self.assertIn('className={`project-action-menu-trigger ', APP)
        self.assertIn('conversationActionMenuPopoverRef', APP)
        self.assertIn('conversation-action-menu', APP)
        self.assertIn('Move to project', APP)
        self.assertIn('Global conversations', APP)
        self.assertIn('projects.map(project => <button', APP)
        self.assertIn('/move${suffix}', APP)
        self.assertIn('@app.post("/api/v1/conversations/{conversation_id}/move")', API)
        self.assertIn('class ConversationMove(BaseModel)', API)
        self.assertIn('Connect local folder…', APP)
        self.assertIn('Connect GitHub repository…', APP)
        self.assertIn('Create GitHub repository…', APP)
        self.assertIn('>Workspaces</button>', APP)

    def test_global_new_conversation_explicitly_uses_global_scope(self):
        self.assertIn('createConversation({ projectId: null, workspaceId: null })', APP)
        self.assertIn('scopeBodyFor(targetScope)', APP)

    def test_project_creation_wizard_uses_existing_project_and_checkout_apis(self):
        self.assertIn('project-wizard-backdrop', APP)
        self.assertIn('Connect GitHub repository', APP)
        self.assertIn('Connect local folder', APP)
        self.assertIn('Browse folders…', APP)
        self.assertIn('git_remote: projectWizardSource === "git" ? projectWizardGitRemote.trim() : null', APP)
        self.assertIn('/checkouts', APP)
        self.assertIn('The repository URL is saved as project metadata. This does not clone or push.', APP)
        self.assertIn('https://github.com/new', APP)

    def test_sidebar_sections_and_wizard_have_responsive_styles(self):
        self.assertIn('.conversations-navigation', CSS)
        self.assertIn('.sidebar.collapsed .conversations-navigation-heading', CSS)
        self.assertIn('.project-wizard-backdrop', CSS)
        self.assertIn('.project-wizard-sources', CSS)
        self.assertIn('.project-action-menu-popover', CSS)
        self.assertIn('createPortal(', APP)
        self.assertIn('aria-haspopup="menu"', APP)
        self.assertIn('projectActionMenuPopoverRef', APP)
        self.assertIn('.project-action-menu-floating{position:fixed', CSS)
        self.assertIn('@keyframes project-menu-emerge', CSS)
        self.assertIn('prefers-reduced-motion:reduce){.project-action-menu-floating{animation:none}}', CSS)
        self.assertIn('.project-wizard-help', CSS)


if __name__ == "__main__":
    unittest.main()
