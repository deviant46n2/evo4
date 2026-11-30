from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
API = (ROOT / "src" / "evo_core" / "api.py").read_text(encoding="utf-8")


class DesktopChatCompletionContractTests(unittest.TestCase):
    def test_client_consumes_and_validates_backend_completion_event(self):
        self.assertIn('event.event === "complete"', APP)
        self.assertIn('data.conversation_id !== conversationId', APP)
        self.assertIn('data.truncated !== "boolean"', APP)
        self.assertIn('tokens_per_second: data.tokens_per_second as number | null', APP)
        self.assertIn('event.event === "error"', APP)
        self.assertIn('"event": "complete"', API)

    def test_completion_evidence_is_available_and_truncation_is_visible(self):
        self.assertIn('Response details', APP)
        self.assertIn('output tokens', APP)
        self.assertIn('tokens/sec', APP)
        self.assertIn('to first token', APP)
        self.assertIn('total</span>', APP)
        self.assertIn('Response reached the model\'s output limit', APP)
        self.assertIn('.message-completion-warning', CSS)

    def test_reconciled_transcript_keeps_current_turn_completion_metadata(self):
        self.assertIn('const completion = [...current].reverse().find(message => message.role === "assistant")?.completion', APP)
        self.assertIn('if (completion && lastAssistant) lastAssistant.completion = completion', APP)


if __name__ == "__main__":
    unittest.main()
