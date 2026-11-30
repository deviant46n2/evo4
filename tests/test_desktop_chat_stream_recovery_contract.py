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
        self.assertIn("if (streamAccepted && !streamCompleted && !serverReportedTurnError && conversationId)", APP)
        self.assertIn("streamCompleted = true", APP)

    def test_interrupted_turn_recovery_is_per_conversation_bounded_and_migrates_v1(self):
        self.assertIn('evo.desktop.interrupted-turn.v1', APP)
        self.assertIn('function loadInterruptedTurns()', APP)
        self.assertIn('TURN_RECOVERY_RETENTION_MS = 24 * 60 * 60 * 1000', APP)
        self.assertIn('TURN_RECOVERY_MAX_ENTRIES = 50', APP)
        self.assertIn('useState<Record<string, number>>(() => loadInterruptedTurns())', APP)
        self.assertIn('version: 2, turns: turnRecoveryConversationIds', APP)
        self.assertIn('parsed.version === 1', APP)
        self.assertIn('markTurnRecovery(conversationId, true)', APP)
        self.assertIn('markTurnRecovery(conversationId, false)', APP)
        self.assertIn('turnRecoveryConversationIds[active]', APP)

    def test_interrupted_stream_explains_backend_may_continue(self):
        self.assertIn('role="region" aria-labelledby="turn-recovery-title"', APP)
        self.assertIn('<p role="status">The request was accepted by Evo.', APP)
        self.assertIn("Response stream interrupted", APP)
        self.assertIn("backend may still be processing it even though this window stopped receiving the response", APP)
        self.assertIn("Check for response", APP)
        self.assertIn(".turn-recovery", CSS)

    def test_recovery_checks_server_turn_activity_before_loading_transcript(self):
        self.assertIn('/turn-status?', APP)
        self.assertIn('status.active', APP)
        self.assertIn('Evo is still processing this accepted request', APP)
        self.assertIn('Conversation turn status returned invalid identity or activity evidence', APP)

    def test_previous_recovery_record_is_cleared_only_after_new_turn_is_accepted(self):
        send_start = APP.index("async function send()")
        accepted = APP.index("streamAccepted = true;", send_start)
        recovery_clear = APP.index("markTurnRecovery(conversationId, false)", send_start)
        self.assertGreater(recovery_clear, accepted)
        self.assertIn("request is no longer active", APP)

    def test_recovery_reconciles_durable_messages_before_resend(self):
        self.assertIn("async function checkInterruptedTurn()", APP)
        self.assertIn("setMessages(rows)", APP)
        self.assertIn("const hasSavedResponse = latestUserIndex >= 0", APP)
        self.assertIn("if (hasSavedResponse) markTurnRecovery(conversationId, false)", APP)
        self.assertIn("No completed assistant response is saved", APP)
        self.assertIn("Check the conversation before resending", APP)


    def test_deleting_a_conversation_clears_only_its_recovery_record(self):
        delete_start = APP.index('await request(path, { method: "DELETE" });')
        recovery_clear = APP.index('markTurnRecovery(dialog.conversation.id, false);', delete_start)
        active_cleanup = APP.index('if (activeRef.current === dialog.conversation.id)', delete_start)
        self.assertLess(delete_start, recovery_clear)
        self.assertLess(recovery_clear, active_cleanup)

if __name__ == "__main__":
    unittest.main()
