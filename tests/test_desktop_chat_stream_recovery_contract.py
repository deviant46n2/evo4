from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")


class DesktopChatStreamRecoveryContractTests(unittest.TestCase):
    def test_stream_start_is_validated_before_treating_disconnect_as_accepted(self):
        self.assertIn('event.event === "start"', APP)
        self.assertIn('event.data.conversation_id !== conversationId', APP)
        self.assertIn('streamAccepted && !streamCompleted && !serverReportedTurnError', APP)
        self.assertIn('streamAccepted = true', APP)
        self.assertIn('"waiting" | "streaming"', APP)
        self.assertIn('setTurnPhase("streaming")', APP)
        self.assertIn("Waiting for model response…", APP)
        self.assertIn("Generating response…", APP)
        self.assertIn("let streamCompleted = false", APP)
        self.assertIn("if (streamAccepted && !streamCompleted)", APP)
        self.assertIn("streamCompleted = true", APP)

    def test_interrupted_turn_recovery_survives_reload_with_a_bounded_retention(self):
        self.assertIn('evo.desktop.interrupted-turn.v1', APP)
        self.assertIn('function loadInterruptedTurn()', APP)
        self.assertIn('TURN_RECOVERY_RETENTION_MS = 24 * 60 * 60 * 1000', APP)
        self.assertIn('useState<string | null>(() => loadInterruptedTurn())', APP)
        self.assertIn('conversation_id: turnRecoveryConversationId', APP)

    def test_interrupted_stream_explains_backend_may_continue(self):
        self.assertIn('role="region" aria-labelledby="turn-recovery-title"', APP)
        self.assertIn('<p role="status">The request was accepted by Evo.', APP)
        self.assertIn("Response stream interrupted", APP)
        self.assertIn("backend may still finish and save the response", APP)
        self.assertIn("Check for response", APP)
        self.assertIn(".turn-recovery", CSS)

    def test_recovery_reconciles_durable_messages_before_resend(self):
        self.assertIn("async function checkInterruptedTurn()", APP)
        self.assertIn("setMessages(rows)", APP)
        self.assertIn("const hasSavedResponse = latestUserIndex >= 0", APP)
        self.assertIn("if (hasSavedResponse) setTurnRecoveryConversationId(null)", APP)
        self.assertIn("No completed response is saved yet", APP)
        self.assertIn("Check the conversation before resending", APP)


if __name__ == "__main__":
    unittest.main()
