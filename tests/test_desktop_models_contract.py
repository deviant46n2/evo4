"""B5 contract: model workflow shell, approval-chain gates, affordance split.

Pins the B5 target state (approval gates are the only primary buttons, dead
blue generation folded, policy notes on the muted token, structured library
sections) and guards the contractual gate behaviour the plan requires
untouched (preview-before-approve ordering, confirm payloads, disabled
preconditions, server-side eligibility enforcement is exercised in the
runtime check instead of here).
"""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKSPACES = (ROOT / "desktop" / "src" / "Workspaces.tsx").read_text(encoding="utf-8")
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


MODEL_RULES = (
    rules_with(".model-workflow-")
    + rules_with(".runtime-workflow-")
    + rules_with(".primary-button")
)
POLICY_RULES = rules_with(".policy-note")

MODEL_DEAD_HEX = [
    "#2d3947", "#151d26", "#aab8c8", "#4a617a", "#1a2632", "#587da6",
    "#202f40", "#edf4fc", "#405267", "#1c2835", "#a9c6e5", "#345678",
    "#6689b0", "#8495a9", "#2b3744", "#141c25", "#e7eef7", "#8c9caf",
    "#557da6", "#f1f6fc", "#3d668d", "#344252", "#18222d", "#9eafc2",
    "#526b85", "#dce8f5", "#263b52", "#f0f6fc", "#8092a7",
]


class DesktopModelsContractTests(unittest.TestCase):
    # ---- approval gates are the only primary buttons ----

    def test_prepare_steps_are_quiet_and_approvals_are_primary(self):
        self.assertIn(
            'className="quiet-button" disabled={busy||!host?.eligible||backendJob?.status==="installing"} '
            'onClick={()=>void prepareBackend()}',
            WORKSPACES,
        )
        self.assertIn(
            'className="primary-button" disabled={busy||backendJob?.status==="installing"||backendJob?.status==="completed"} '
            'onClick={()=>void installBackend()}',
            WORKSPACES,
        )
        self.assertIn(
            'className="quiet-button" disabled={busy||!host?.eligible} onClick={()=>void prepareModel()}',
            WORKSPACES,
        )
        self.assertIn(
            'className="primary-button" disabled={busy||!["previewed","failed","interrupted","cancelled"].includes(modelJob.status)} '
            'onClick={()=>void downloadModel()}',
            WORKSPACES,
        )
        self.assertIn(
            'className="quiet-button" disabled={busy||backendJob?.status!=="completed"||modelJob?.status!=="completed"} '
            'onClick={()=>void prepareDeployment()}',
            WORKSPACES,
        )
        self.assertIn(
            'className="primary-button" disabled={busy} onClick={()=>void launchModel()}',
            WORKSPACES,
        )
        # Stage navigation stays quiet too; the step nav owns progression.
        self.assertIn(
            'className="quiet-button" onClick={()=>setTab(tab==="models"?"backends":"runtime")}>Open ',
            WORKSPACES,
        )

    def test_no_primary_button_outside_approval_gates(self):
        # Every line still carrying a primary button must be one of the three
        # approval gates (the buttons are single-line JSX; attribute values
        # contain `=>`, so per-line matching is the safe boundary).
        gates = ("installBackend", "downloadModel", "launchModel")
        for number, line in enumerate(WORKSPACES.splitlines(), 1):
            if 'className="primary-button"' in line:
                self.assertTrue(any(gate in line for gate in gates), f"line {number}: {line[:120]}")

    # ---- gate ordering and payloads (guards) ----

    def test_approve_renders_only_after_preview(self):
        self.assertIn("!backendPreview?<button", WORKSPACES)
        self.assertIn("!modelJob?<button", WORKSPACES)

    def test_confirm_gates_carry_the_manifest_payload(self):
        self.assertIn('"Install the pinned Basalt 0.7.0 Linux x64 backend?', WORKSPACES)
        self.assertIn('SHA-256: "+m.sha256', WORKSPACES)
        self.assertIn('"Download the official Qwen4-35B-A3B Basalt pack?', WORKSPACES)
        self.assertIn('SHA-256: "+file.sha256', WORKSPACES)
        self.assertIn("fingerprint:deployment.fingerprint", WORKSPACES)
        self.assertIn("approved:true", WORKSPACES)

    def test_disabled_preconditions_keep_gates_closed(self):
        self.assertIn("disabled={busy||!host?.eligible||", WORKSPACES)
        self.assertIn('backendJob?.status!=="completed"||modelJob?.status!=="completed"', WORKSPACES)

    # ---- token language / dead-generation folds ----

    def test_model_workflow_generation_dead_hex_folded(self):
        for hex_value in MODEL_DEAD_HEX:
            self.assertNotIn(hex_value, MODEL_RULES.lower(), hex_value)

    def test_policy_note_on_muted_token(self):
        self.assertIn("var(--evo-muted)", POLICY_RULES)
        self.assertNotIn("#8393a6", POLICY_RULES)
        self.assertNotIn("#aabbd0", POLICY_RULES)

    def test_model_library_sections_structured_on_tokens(self):
        for selector in (".model-library-selection{", ".model-library-section-heading{",
                         ".model-library-meta", ".model-library-meta span{"):
            self.assertIn(selector, rules_with(".model-library-"), selector)
        self.assertIn("var(--evo-border)", rules_with(".model-library-"))

    def test_primary_button_disabled_state_exists(self):
        self.assertIn(".primary-button:disabled{opacity:.5;cursor:not-allowed}", CSS_RULES)


if __name__ == "__main__":
    unittest.main()