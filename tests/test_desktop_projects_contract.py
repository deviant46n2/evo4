import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
# Fold comments legitimately name the dead classes/hex values they removed;
# rule assertions run against the comment-stripped stylesheet.
CSS_RULES = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
REGISTRY = (ROOT / "desktop" / "src" / "WorkspaceRegistryWorkspace.tsx").read_text(encoding="utf-8")


class DesktopProjectsContractTests(unittest.TestCase):
    """B3 projects contract: wizard/menu/row surfaces on the unified token
    language, dead sidebar generations folded, truthful checkout availability
    disclosure in the workspace registry, and preserved scoping labels."""

    def test_wizard_dialog_on_token_surface(self):
        # B3: the create/connect wizard joins the unified surface language
        # instead of its own blue-generation console look.
        self.assertIn(".project-wizard{width:min(480px,100%);max-height:min(90vh,720px);overflow:auto;padding:23px;border:1px solid var(--evo-border);border-radius:14px;background:var(--evo-surface);box-shadow:0 24px 80px #0009;color:var(--evo-text)}", CSS_RULES)
        self.assertIn("background:var(--evo-backdrop);backdrop-filter:blur(5px)", CSS_RULES)

    def test_wizard_submit_on_accent(self):
        # B3: the primary wizard action uses the accent token with dark ink,
        # matching the B2 send affordance; leftover blue is gone.
        self.assertIn(".project-wizard-submit{border:1px solid transparent;background:var(--evo-accent);color:#0d131a;font-weight:650}", CSS_RULES)
        self.assertIn(".project-wizard-submit:hover:not(:disabled){background:var(--evo-accent-strong)}", CSS_RULES)
        for dead in ("#355a7e", "#5d82a8", "#426c94"):
            self.assertNotIn(dead, CSS_RULES)

    def test_wizard_error_on_danger_tokens(self):
        # B3: wizard validation errors share the B2 danger pair and clear the
        # 11px banner floor.
        self.assertIn(".project-wizard-error{margin:0 0 14px;padding:9px 10px;border:1px solid var(--evo-danger-border);border-radius:7px;background:var(--evo-danger-bg);color:var(--evo-danger-text);font-size:11px;line-height:1.5}", CSS_RULES)

    def test_wizard_focus_and_selection_on_accent_language(self):
        # B3: wizard input focus matches the shipped composer focus violet;
        # the selected source card uses accent tokens, not leftover blue.
        self.assertIn(".project-wizard-field input:focus{border-color:#7767a6;box-shadow:0 0 0 2px #7767a622}", CSS_RULES)
        self.assertIn(".project-wizard-sources button.selected{border-color:var(--evo-accent);background:var(--evo-accent-soft);box-shadow:inset 0 0 0 1px #9681d744}", CSS_RULES)
        for dead in ("#759ac1", "#7198c0", "#203247"):
            self.assertNotIn(dead, CSS_RULES)

    def test_project_row_matches_nav_convention(self):
        # B3: project rows sit on the nav-item type scale and hover/selected
        # conventions shipped in B1; the shadowed base selected/dot declarations
        # are folded.
        self.assertIn(".project-navigation-trigger{display:flex;align-items:center;gap:8px;width:100%;min-height:36px;padding:7px 9px;border:0;border-radius:8px;background:transparent;color:#aab6c5;text-align:left;font:inherit;font-size:12px;cursor:pointer}", CSS_RULES)
        self.assertIn(".project-navigation-trigger:hover{background:#202b38;color:#e7eef7}", CSS_RULES)
        # B1 canonical rules own the selected row and the dot accent now.
        self.assertNotIn(".project-navigation-item.selected>.project-navigation-trigger{color:#f0f5fb;background:#1b2b3b}", CSS_RULES)
        self.assertNotIn("background:#86b7e7", CSS_RULES)

    def test_menu_popover_on_tokens_and_global_focus(self):
        # B3: the floating action menu joins the token surface language and its
        # focus-visible state uses the global accent outline (no outline:none,
        # no blue inset ring).
        self.assertIn("border:1px solid var(--evo-border);border-radius:8px;background:var(--evo-surface-raised);box-shadow:0 12px 30px #0008", CSS_RULES)
        self.assertIn(".project-action-menu-floating button:focus-visible{background:#241c3b;color:#f0edf9}", CSS_RULES)
        for dead in ("#26394d", "#668db7", "#83a9d255"):
            self.assertNotIn(dead, CSS_RULES)

    def test_dead_sidebar_generations_folded(self):
        # B3: classes with no live JSX are deleted in place (D-008), while the
        # live menu/row classes survive.
        for dead in (".project-conversation-row", ".project-conversations-heading",
                     ".project-conversations-toolbar", ".project-archive-toggle",
                     ".project-search-wrap", ".project-navigation-manage",
                     ".project-action-menu-row", ".project-action-menu>summary"):
            self.assertNotIn(dead, CSS_RULES)
        for live in (".project-action-menu-trigger", ".project-action-menu-popover",
                     ".project-navigation-empty", ".project-folder-picker-actions"):
            self.assertIn(live, CSS_RULES)

    def test_approval_card_token_collision_resolved(self):
        # B3: the canonical-block hex override of .approval-card cancelled the
        # D-013 warning tokens; the base token rule must be the last word.
        self.assertNotIn("border-color:#8b7549", CSS_RULES)
        self.assertIn(".approval-card{border:1px solid var(--evo-warning-border);background:var(--evo-warning-bg);", CSS_RULES)

    def test_registry_checkout_disclosure_truthful(self):
        # B3: the workspace registry keeps every checkout it loaded, offers only
        # available ones, and states how many were withheld instead of hiding
        # them silently. Submit-time availability validation is unchanged.
        self.assertIn("setCheckouts(result.items as Checkout[]);", REGISTRY)
        self.assertIn('const availableCheckouts = checkouts.filter(item => item.availability_status === "available");', REGISTRY)
        self.assertIn("const hiddenCheckoutCount = checkouts.length - availableCheckouts.length;", REGISTRY)
        self.assertIn("{availableCheckouts.map(item => (", REGISTRY)
        self.assertIn("not offered because ${hiddenCheckoutCount === 1 ? \"it is\" : \"they are\"} not currently available", REGISTRY)
        # The submit guard still re-checks availability of the selected checkout.
        self.assertIn('item.availability_status === "available")', REGISTRY)

    def test_inline_quiet_buttons_not_shadowed_by_base_blue(self):
        # B3: the base-generation .inline-actions button blue used to beat the
        # canonical quiet-button language on specificity (0,1,1 > 0,1,0); quiet
        # buttons inside inline actions must fall through to the token language.
        self.assertIn(".inline-actions button:not(.quiet-button),.approval-card button{border:1px solid #496b91", CSS_RULES)
        self.assertNotIn(".inline-actions button,.approval-card button{", CSS_RULES)

    def test_sidebar_scoping_labels_preserved(self):
        # B3 must not regress the scoping affordances: the conversations header
        # switches to PROJECT CONVERSATIONS and the history region announces the
        # project scope.
        self.assertIn('"PROJECT CONVERSATIONS"', APP)
        self.assertIn('scopeProjectId ? "Project conversation history"', APP)


if __name__ == "__main__":
    unittest.main()