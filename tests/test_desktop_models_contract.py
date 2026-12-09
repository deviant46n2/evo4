"""M2+M3 contract: the models page is machine-first, not a workflow wizard.

User directive 2026-12-08 (M2): "entirely redesign the models page... a visually
striking model browser and same with backends, with model icons and several
bits of information on each model... don't really wanna keep any part of the
models page as is." The Qwen-branded standalone deployment panel is gone;
its approval-gated chain survives INSIDE entity cards (Basalt backend card =
compatibility + install; native model card = download + launch) because the
approval gates are binding product safety, not decoration.

User directive 2026-12-08 (M3): "show all of my installed models in different
locations... the browser to just be a list of models my hardware i can load
from huggingface... see when a model is running and be able to start and stop
it." The Models tab is now three machine sections — Running (Evo-managed
runtimes with Stop + foreign servers visible-but-untouchable), Installed
(read-only scan of known locations + profile records), Browse HuggingFace
(proxy + weight-only fit estimates + honest link-out) — with the two M2
acquisition chains folded into one collapsed Evo-managed acquisition
disclosure. The gates themselves are untouched.

Two jobs here:
1. Pin the browser/machine surface (tabbar, sections, hand-rolled SVG marks,
   honest API-sourced info, quantization strip, honest copy).
2. Keep the B5-era safety pins green through the moves: approval gates are
   the only primary buttons, preview-before-approve ordering, confirm
   payloads, disabled preconditions. The pinned JSX lives in
   ModelsBrowser.tsx; the pins follow the code.
"""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKSPACES = (ROOT / "desktop" / "src" / "Workspaces.tsx").read_text(encoding="utf-8")
BROWSER = (ROOT / "desktop" / "src" / "ModelsBrowser.tsx").read_text(encoding="utf-8")
CONSOLE = (ROOT / "desktop" / "src" / "ModelConsole.tsx").read_text(encoding="utf-8")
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


BROWSER_RULES = (
    rules_with(".models-tabbar")
    + rules_with(".model-browser")
    + rules_with(".machine-section")
    + rules_with(".running-")
    + rules_with(".inventory-")
    + rules_with(".browse-")
    + rules_with(".acquisition-disclosure")
    + rules_with(".catalog-")
    + rules_with(".console")
    + rules_with(".backend-browser")
    + rules_with(".primary-button")
    + rules_with(".runtime-workflow-")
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
    # ---- the standalone Qwen area is gone; the chain lives in cards ----

    def test_standalone_qwen_panel_removed(self):
        for dead in ("basalt-qwen4-panel", "NATIVE BLACKWELL DEPLOYMENT",
                     "Basalt inference backend", "Qwen4 model acquisition",
                     "Other model acquisition tools"):
            self.assertNotIn(dead, WORKSPACES, dead)
            self.assertNotIn(dead, BROWSER, dead)

    def test_old_workflow_shell_removed(self):
        # The 1-2-3 stage-card navigation and its intro/actions are replaced
        # by a quiet segmented tabbar; nothing may keep the old chrome.
        for dead in ("model-workflow-nav", "model-workflow-step",
                     "model-workflow-intro", "model-workflow-actions",
                     "model-workflow-number"):
            self.assertNotIn(dead, WORKSPACES, dead)
            self.assertNotIn(dead, CSS_RULES, dead)

    def test_tabbar_is_quiet_segmented_control(self):
        self.assertIn("models-tabbar", WORKSPACES)
        for label in ("Models", "Backends", "Runtime"):
            self.assertIn(label, WORKSPACES)
        # The runtime tab keeps its functional panels behind the new chrome.
        self.assertIn("runtime-workflow-nav", WORKSPACES)
        self.assertIn("DeploymentPlanPanel", WORKSPACES)

    def test_browser_exports_and_dependency_discipline(self):
        self.assertIn("export function ModelsBrowser", BROWSER)
        self.assertIn("export function BackendsBrowser", BROWSER)
        self.assertIn("export function ModelConsole", CONSOLE)
        # Hand-rolled SVG marks only: the desktop dependency set stays
        # unchanged (M1 contract pattern). React plus the local console module
        # are the only imports.
        for line in BROWSER.splitlines():
            if line.startswith("import "):
                self.assertTrue('from "react"' in line or 'from "./ModelConsole"' in line, line)
        for line in CONSOLE.splitlines():
            if line.startswith("import "):
                self.assertIn('from "react"', line, line)

    # ---- approval gates are the only primary buttons (pins moved verbatim) ----

    def test_prepare_steps_are_quiet_and_approvals_are_primary(self):
        self.assertIn(
            'className="quiet-button" disabled={busy||!host?.eligible||backendJob?.status==="installing"} '
            'onClick={()=>void prepareBackend()}',
            BROWSER,
        )
        self.assertIn(
            'className="primary-button" disabled={busy||backendJob?.status==="installing"||backendJob?.status==="completed"} '
            'onClick={()=>void installBackend()}',
            BROWSER,
        )
        self.assertIn(
            'className="quiet-button" disabled={busy||!host?.eligible} onClick={()=>void prepareModel()}',
            BROWSER,
        )
        self.assertIn(
            'className="primary-button" disabled={busy||!["previewed","failed","interrupted","cancelled"].includes(modelJob.status)} '
            'onClick={()=>void downloadModel()}',
            BROWSER,
        )
        self.assertIn(
            'className="quiet-button" disabled={busy||backendJob?.status!=="completed"||modelJob?.status!=="completed"} '
            'onClick={()=>void prepareDeployment()}',
            BROWSER,
        )
        self.assertIn(
            'className="primary-button" disabled={busy} onClick={()=>void launchModel()}',
            BROWSER,
        )

    def test_no_primary_button_outside_approval_gates(self):
        # Every line still carrying a primary button must be one of the four
        # approval gates (the buttons are single-line JSX; attribute values
        # contain `=>`, so per-line matching is the safe boundary). M3 adds
        # the runtime Load confirmation (confirmLaunch) to the gate family.
        gates = ("installBackend", "downloadModel", "launchModel", "confirmLaunch")
        for source, name in ((WORKSPACES, "Workspaces"), (BROWSER, "Browser")):
            for number, line in enumerate(source.splitlines(), 1):
                if 'className="primary-button"' in line:
                    self.assertTrue(any(gate in line for gate in gates),
                                    f"{name} line {number}: {line[:120]}")

    # ---- gate ordering and payloads (guards, unchanged by the redesign) ----

    def test_approve_renders_only_after_preview(self):
        self.assertIn("!backendPreview?<button", BROWSER)
        self.assertIn("!modelJob?<button", BROWSER)

    def test_confirm_gates_carry_the_manifest_payload(self):
        self.assertIn('"Install the pinned Basalt 0.7.0 Linux x64 backend?', BROWSER)
        self.assertIn('SHA-256: "+m.sha256', BROWSER)
        self.assertIn('"Download the official Qwen4-35B-A3B Basalt pack?', BROWSER)
        self.assertIn('SHA-256: "+file.sha256', BROWSER)
        self.assertIn("fingerprint:deployment.fingerprint", BROWSER)
        self.assertIn("approved:true", BROWSER)

    def test_disabled_preconditions_keep_gates_closed(self):
        self.assertIn("disabled={busy||!host?.eligible||", BROWSER)
        self.assertIn('backendJob?.status!=="completed"||modelJob?.status!=="completed"', BROWSER)

    # ---- the browser surface: icons, honest info, honest copy ----

    def test_marks_are_hand_rolled_svgs_per_entity(self):
        # Model icons: one stroke glyph per entity kind, no icon library.
        # M3 adds gguf (slab stack) and weights (cube) for installed formats.
        self.assertIn("BrowserMark", BROWSER)
        for kind in ("qwen", "basalt", "engine", "disk", "gguf", "weights"):
            self.assertIn(f'mark-{kind}', BROWSER + CSS_RULES, kind)
        self.assertIn("<svg", BROWSER)

    # ---- M4: one model, one backend, RUN/STOP; everything else hidden ----

    def test_console_replaces_information_heavy_sections(self):
        self.assertIn("<ModelConsole/>", BROWSER)
        for dead in ("Running models", "Installed models", "Browse HuggingFace",
                     "Evo does not download arbitrary HuggingFace models"):
            self.assertNotIn(dead, BROWSER, dead)
        # The two M2 acquisition chains survive inside one collapsed
        # disclosure; the page identity is no longer Qwen4-centric.
        self.assertIn("Evo-managed acquisition", BROWSER)
        self.assertIn("NativeModelCard", BROWSER)
        self.assertIn("GgufModelCard", BROWSER)
        # The disclosure lazy-loads the curated catalog when opened, so
        # the exact tag carries that onToggle handler.
        self.assertIn('<details className="model-browser acquisition-disclosure" onToggle=', BROWSER)

    def test_console_surface_is_minimal(self):
        for label in ("MODEL CONSOLE", "RUN", "STOP", "console-tile", "console-running"):
            self.assertIn(label, CONSOLE, label)
        self.assertIn("console-hero", CONSOLE)
        self.assertIn("contextSize", CONSOLE)
        self.assertIn("262144", CONSOLE)

    def test_console_endpoints_are_wired(self):
        for endpoint in ("/hardware/model-inventory", "/hardware/local-model-servers",
                         "/hardware/managed-runtimes", "/hardware/model-console/backends",
                         "/hardware/model-console/preview", "/hardware/model-console/launch",
                         "/hardware/model-console/stop"):
            self.assertIn(endpoint, CONSOLE, endpoint)

    def test_run_is_approval_gated_and_stop_is_narrow(self):
        self.assertIn("approved:true", CONSOLE)
        self.assertIn("fingerprint:plan.fingerprint", CONSOLE)
        self.assertIn("window.confirm", CONSOLE)
        self.assertIn("SIGTERM to that one process only", CONSOLE)
        self.assertIn("runtime_id:entry.runtimeId||undefined", CONSOLE)

    def test_inventory_feeds_the_pickers(self):
        self.assertIn("model-inventory", CONSOLE)
        self.assertIn("backend?.available", CONSOLE)
        self.assertIn("console-tiles", CONSOLE)

    def test_card_info_comes_from_real_api_fields(self):
        # Quantization strip: real discovered sets, never fabricated topics.
        self.assertIn("quantization_sets", BROWSER)
        self.assertIn("shard_count", BROWSER)
        self.assertIn("total_size_bytes", BROWSER)
        self.assertIn("disk_assessment", BROWSER)
        # Native card identity comes from the preflight response.
        self.assertIn("backend_version", BROWSER)
        self.assertIn("model_revision", BROWSER)

    def test_honest_copy_pinned(self):
        self.assertIn("Not downloaded", BROWSER)          # empty acquisition state
        self.assertIn("not Evo-managed", BROWSER)         # local candidate honesty
        # The Qwen4-pinned scope note was replaced by the curated-catalog
        # copy (user directive 2026-12-09): the honest scope statement now
        # names the catalog and its conservative weights-only verdicts.
        self.assertIn("curated catalog of popular models", BROWSER)
        # Stage-honesty labeling survives the move (F3 contract).
        self.assertIn("acquisitionStages", BROWSER)
        self.assertIn("never activates or launches the model", BROWSER)

    def test_new_surface_on_tokens_not_legacy_hex(self):
        for hex_value in MODEL_DEAD_HEX:
            self.assertNotIn(hex_value, BROWSER_RULES.lower(), hex_value)
        # The card/chip family is token-based (violet language, D-030).
        self.assertIn("var(--evo-", rules_with(".browser-card"))
        self.assertIn("var(--evo-", rules_with(".models-tabbar"))

    def test_machine_sections_on_tokens(self):
        for prefix in (".console-hero", ".console-picker", ".console-tile",
                       ".console-running", ".acquisition-disclosure"):
            self.assertIn("var(--evo-", rules_with(prefix), prefix)

    def test_policy_note_on_muted_token(self):
        self.assertIn("var(--evo-muted)", POLICY_RULES)
        self.assertNotIn("#8393a6", POLICY_RULES)
        self.assertNotIn("#aabbd0", POLICY_RULES)

    def test_primary_button_disabled_state_exists(self):
        self.assertIn(".primary-button:disabled{opacity:.5;cursor:not-allowed}", CSS_RULES)


if __name__ == "__main__":
    unittest.main()