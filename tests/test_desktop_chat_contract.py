import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")


class DesktopChatContractTests(unittest.TestCase):
    """B2 chat/transcript/composer contract: type floor, send affordance,
    semantic banner tokens, and preserved live regions (source-text guards)."""

    def test_composer_type_floor_and_send_affordance(self):
        # B2: the composer hint line clears the 10px floor and the send
        # affordance uses the shipped accent token with a disabled state.
        self.assertIn(".composer-footer{align-items:center;flex-wrap:wrap;font-size:10px", CSS)
        self.assertIn(".send-button{width:38px;height:38px;border-radius:10px;background:var(--evo-accent);color:#0d131a}", CSS)
        self.assertIn(".send-button:disabled{opacity:.45;cursor:not-allowed}", CSS)

    def test_transcript_type_floor(self):
        # B2: message body and completion metadata clear the readable floor.
        self.assertIn(".message-content{font-size:14px;line-height:1.78}", CSS)
        self.assertIn(".message-completion{margin-top:10px;color:#8799ad;font-size:11px", CSS)

    def test_semantic_banner_tokens(self):
        # B2: interruption and failure banners share one semantic token pair
        # instead of per-rule ad-hoc amber/red hex values.
        self.assertIn("--evo-warning-border:#8c7048", CSS)
        self.assertIn("--evo-warning-bg:#211d18", CSS)
        self.assertIn("--evo-danger-border:#744542", CSS)
        self.assertIn(".turn-recovery{display:flex;align-items:center;justify-content:space-between;gap:14px;margin:10px 18px;padding:12px 14px;border:1px solid var(--evo-warning-border);border-radius:10px;background:var(--evo-warning-bg);", CSS)
        self.assertIn(".error-banner{max-width:900px;border-radius:9px;border:1px solid var(--evo-danger-border);background:var(--evo-danger-bg);", CSS)

    def test_live_regions_preserved(self):
        # B2: the composer turn-status live region must not regress. The
        # task-status announcement was removed with the chat task-activity
        # surface (D-038), so only the turn-status region is contracted here.
        self.assertIn('className="composer-turn-status" role="status" aria-live="polite"', APP)

    def test_mobile_footer_live_region_reachable(self):
        # B2: the dead <=620 generation (.composer-footer span:last-child{display:none})
        # hid the turn-status live region at mobile width; the canonical block
        # restores it with an equal-specificity later rule.
        self.assertIn(".composer-footer>span:first-child{display:none}", CSS)
        self.assertIn(".composer-footer>span:last-child{display:inline}", CSS)


if __name__ == "__main__":
    unittest.main()