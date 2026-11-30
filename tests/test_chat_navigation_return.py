import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")


class ChatNavigationReturnTests(unittest.TestCase):
    def test_opening_a_history_item_returns_to_chat_view(self):
        match = re.search(
            r'const openConversation = useCallback\\(async \\(conversation: Conversation\\) => \\{(.*?)\\n  \\}, \\[',
            APP,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "Conversation history handler must remain identifiable")
        self.assertIn('setView("chat")', match.group(1))

    def test_conversations_navigation_is_available_from_every_workspace_view(self):
        match = re.search(
            r'<button className=\\{\\{"nav-item " \\+ \\(view === "chat".*?title="Conversations".*?onClick=\\{\\(\\) => \\{(.*?)\\}\\}\\}>',
            APP,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "A dedicated Conversations navigation control must be present")
        handler = match.group(1)
        self.assertIn("setMobileNavOpen(false)", handler)
        self.assertIn('setView("chat")', handler)


if __name__ == "__main__":
    unittest.main()
