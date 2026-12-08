"""B4 contract: settings + AI configurations recovery.

Pins the B4 target state (dirty/save clarity, revision honesty, token
language, type floors) and guards the existing contractual behavior the
plan requires untouched (expected_revision flows, immutable-revision
language, restore contract).
"""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SETTINGS = (ROOT / "desktop" / "src" / "SettingsWorkspace.tsx").read_text(encoding="utf-8")
CONFIG = (ROOT / "desktop" / "src" / "ConfigurationsWorkspace.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
# Fold comments legitimately name the dead classes/hex values they removed;
# rule assertions run against the comment-stripped stylesheet.
CSS_RULES = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)


def rules_with(prefix: str) -> str:
    """Join every top-level rule whose selector mentions `prefix`."""
    return "\n".join(
        selector.strip() + "{" + body + "}"
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS_RULES)
        if prefix in selector
    )


SETTINGS_RULES = rules_with(".settings-")
CONFIGURATION_RULES = rules_with(".configuration-") + rules_with(".revision-current")

# Dead blue-generation hex values that must not survive in the B4 surfaces.
SETTINGS_DEAD_HEX = [
    "#34475c", "#1b2a3a", "#19232f", "#8daecc", "#2c3948", "#2a3542",
    "#e2eaf3", "#8292a6", "#26313e", "#dfe8f2", "#91a0b2", "#6f8094",
    "#354354", "#111820", "#e0e8f1", "#a7b7c9", "#72859a", "#718196",
    "#78899d", "#91b5da", "#e8f0f8", "#93a4b8",
]
CONFIGURATION_DEAD_HEX = [
    "#2b3948", "#171f29", "#141c25", "#8192a6", "#344252", "#91a2b5",
    "#293d52", "#496582", "#e0ebf7", "#dce5ef", "#8293a7", "#2d3b49",
    "#8395a9", "#dce6f0", "#dce6ef", "#0e151d", "#c9d8e7", "#101720",
    "#638db7", "#8798ab", "#9aabbd", "#e3ebf4", "#8999ac",
]


class DesktopSettingsContractTests(unittest.TestCase):
    # ---- dirty/save clarity ----

    def test_settings_dirty_state_is_single_source(self):
        # One derived `dirty` value drives both the Unsaved chip and the
        # Save button's disabled state; the two must not drift apart.
        self.assertIn(
            "const dirty = String(item.value) !== (drafts[item.key] ?? String(item.value));",
            SETTINGS,
        )
        self.assertIn("disabled={saving !== null || !dirty}", SETTINGS)
        self.assertIn("{dirty && <span className=\"settings-dirty\">Unsaved</span>}", SETTINGS)

    def test_quiet_button_disabled_state_exists(self):
        # A disabled Save button must look disabled; the quiet-button layer
        # had no disabled state at all before B4.
        self.assertIn(".quiet-button:disabled{opacity:.5;cursor:not-allowed}", CSS_RULES)

    def test_settings_dirty_chip_on_accent_family(self):
        self.assertIn(".settings-dirty{", SETTINGS_RULES)
        chip = next(
            rule for rule in SETTINGS_RULES.splitlines()
            if rule.startswith(".settings-dirty{")
        )
        self.assertIn("var(--evo-accent-soft)", chip)
        self.assertIn("var(--evo-accent)", chip)

    # ---- revision honesty / contractual flows (guards) ----

    def test_settings_patch_and_restore_use_expected_revision(self):
        self.assertIn("expected_revision: item.revision", SETTINGS)
        self.assertIn("expected_revision: current.revision", SETTINGS)

    def test_settings_revision_displayed_per_row(self):
        self.assertIn("Revision {item.revision}", SETTINGS)

    def test_settings_history_disclosure_and_restore_notice(self):
        self.assertIn('<details className="settings-group settings-history">', SETTINGS)
        self.assertIn("history was preserved", SETTINGS)

    def test_configurations_restore_contract_untouched(self):
        self.assertIn("/restore/${encodeURIComponent(revision.revision_id)}", CONFIG)
        self.assertIn("Restore as new revision", CONFIG)
        self.assertIn("window.prompt", CONFIG)

    def test_configurations_immutable_language(self):
        self.assertIn("Changes create revisions; they never overwrite history.", CONFIG)
        self.assertIn("Previous revisions remain intact.", CONFIG)

    # ---- token language / dead-generation folds ----

    def test_settings_base_generation_dead_hex_folded(self):
        for hex_value in SETTINGS_DEAD_HEX:
            self.assertNotIn(hex_value, SETTINGS_RULES.lower(), hex_value)

    def test_configurations_dead_hex_folded(self):
        for hex_value in CONFIGURATION_DEAD_HEX:
            self.assertNotIn(hex_value, CONFIGURATION_RULES.lower(), hex_value)

    def test_configurations_on_token_language(self):
        self.assertIn("var(--evo-border)", CONFIGURATION_RULES)
        self.assertIn("var(--evo-surface)", CONFIGURATION_RULES)
        self.assertIn("var(--evo-muted)", CONFIGURATION_RULES)

    def test_type_floors_on_b4_surfaces(self):
        # D-013 established the 10px metadata floor where real text sits;
        # 8px/9px declarations must not survive on these two surfaces.
        for surface in (SETTINGS_RULES, CONFIGURATION_RULES):
            self.assertNotIn("font-size:8px", surface)
            self.assertNotIn("font-size:9px", surface)

    def test_configuration_notice_preserved(self):
        # The notice banner is live green-family language shared by settings,
        # configurations, and the registry; B4 keeps it as-is (no success
        # token pair exists for a single rule — D-016).
        self.assertIn(".configuration-notice{", CSS_RULES)
        self.assertIn("#355744", CSS_RULES)


if __name__ == "__main__":
    unittest.main()