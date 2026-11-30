import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")


class ChatNavigationReturnTests(unittest.TestCase):
    def test_opening_a_history_item_returns_to_chat_view(self):
        start = APP.index("const openConversation = useCallback")
        end = APP.index("\n  }, [scopeProjectId", start)
        handler = APP[start:end]
        self.assertIn('setView("chat")', handler)

    def test_conversations_navigation_is_available_from_every_workspace_view(self):
        start = APP.index('title="Conversations"')
        end = APP.index("</button>", start)
        navigation_item = APP[start:end]
        self.assertIn('view === "chat"', navigation_item)
        self.assertIn("setMobileNavOpen(false)", navigation_item)
        self.assertIn('setView("chat")', navigation_item)


if __name__ == "__main__":
    unittest.main()
