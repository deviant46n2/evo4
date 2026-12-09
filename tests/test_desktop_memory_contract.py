"""B6 contract: memory continuity surface.

Pins the B6 target state (constrained category control per F-09, recall input
that does not truncate, supersession lineage and status honesty on cards) and
guards the contractual behaviour the plan requires untouched (read-only
duplicate scan, candidate gating copy, supersede editor payload).

F1 adaptation: the flat record list became the three-level explorer; the
lineage/status pins now reference the explorer's identifiers (recordRow uses
`m.`, the record inspector uses `activeMemory.`). The contractual behaviour
is unchanged and is proven end-to-end by check-b6-memory.mjs and
check-f1-memory.mjs against the live harness.
"""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKSPACES = (ROOT / "desktop" / "src" / "Workspaces.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
CSS_RULES = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)


def rules_with(prefix: str) -> str:
    return "\n".join(
        selector.strip() + "{" + body + "}"
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS_RULES)
        if prefix in selector
    )


MEMORY_RULES = rules_with(".memory-") + rules_with(".record-") + rules_with(".candidate-")

MEMORY_DEAD_HEX = [
    "#2c3947", "#141c25", "#344252", "#111820", "#dce5ef", "#e2eaf3",
    "#7f90a4", "#74869a", "#a9c2df", "#26384b", "#354b63", "#947d54",
]


class DesktopMemoryContractTests(unittest.TestCase):
    # ---- F-09: constrained category control ----

    def test_category_is_a_constrained_select(self):
        self.assertIn('<select aria-label="Memory category" value={category}', WORKSPACES)
        self.assertIn("const MEMORY_CATEGORIES = [", WORKSPACES)
        self.assertNotIn('<input aria-label="Memory category"', WORKSPACES)

    def test_recall_input_is_not_width_constrained(self):
        self.assertIn('.memory-add-footer input[aria-label="Memory recall query"]{width:auto;flex:1;min-width:0}',
                      CSS_RULES)

    # ---- continuity narrative ----

    def test_supersession_lineage_rendered_on_cards(self):
        # F1: the collection-level record row and the record inspector both
        # carry the lineage fields (row: compact note; inspector: full card).
        self.assertIn("m.supersedes_memory_id", WORKSPACES)
        self.assertIn("m.supersession_reason", WORKSPACES)
        self.assertIn("activeMemory.supersedes_memory_id", WORKSPACES)
        self.assertIn("activeMemory.supersession_reason", WORKSPACES)

    def test_lineage_identifies_the_specific_prior_record(self):
        # B8 review correction: the lineage must show WHICH prior memory was
        # superseded (its content) and offer navigation to that record, not
        # just the narrative reason. F1: rendered in the record inspector.
        self.assertIn("activeMemory.supersedes_memory.content", WORKSPACES)
        self.assertIn("View prior record", WORKSPACES)
        self.assertIn("revealPriorRecord", WORKSPACES)
        # Reason-only narrative remains as the honest fallback when the
        # reference is unresolved (out of scope or missing).
        self.assertIn("Corrects a prior record", WORKSPACES)

    def test_lineage_navigation_highlights_the_prior_card(self):
        self.assertIn("highlightedMemoryId", WORKSPACES)
        self.assertIn("record-highlight", WORKSPACES)
        highlight = rules_with(".record-highlight")
        self.assertIn("var(--evo-accent)", highlight)

    def test_lineage_api_resolves_the_prior_record_additively(self):
        api_src = (ROOT / "src" / "evo_core" / "api.py").read_text(encoding="utf-8")
        # The additive resolution keeps the original fields untouched.
        self.assertIn('"supersedes_memory_id": supersedes_id,', api_src)
        self.assertIn('"supersedes_memory": priors.get(supersedes_id) if supersedes_id else None,', api_src)
        # The prior lookup stays inside the caller's scope.
        self.assertIn("SELECT id, content, status FROM memories WHERE id IN (", api_src)

    def test_non_active_status_is_honest_on_cards(self):
        # F1: the collection-level record row keeps the lifecycle chip.
        self.assertIn('className={"record-status record-status-" + m.status}', WORKSPACES)

    # ---- guards: contractual behaviour stays ----

    def test_duplicate_scan_stays_read_only(self):
        self.assertIn("This scan is read-only and never merges or changes memories.", WORKSPACES)

    def test_candidates_stay_gated_until_accepted(self):
        self.assertIn("Heuristically detected candidates are not used as trusted memories until accepted.",
                      WORKSPACES)

    def test_supersede_editor_payload_kept(self):
        self.assertIn('json({ content: replacement.trim(), reason: reason.trim() })', WORKSPACES)

    # ---- token language / folds ----

    def test_memory_generation_dead_hex_folded(self):
        for hex_value in MEMORY_DEAD_HEX:
            self.assertNotIn(hex_value, MEMORY_RULES.lower(), hex_value)

    def test_record_status_chip_on_tokens(self):
        chip = rules_with(".record-status")
        self.assertIn(".record-status{", chip)
        self.assertIn("var(--evo-border-deep)", chip)

    def test_memory_type_floors(self):
        self.assertNotIn("font-size:9px", MEMORY_RULES)


if __name__ == "__main__":
    unittest.main()