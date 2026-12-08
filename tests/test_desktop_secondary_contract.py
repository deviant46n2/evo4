"""B7 contract: secondary surfaces on the unified language.

Covers the plan's B7 areas — hardware telemetry, workload scheduler, runtime
sub-panel chrome, experiments, workspace-registry checkout rows, and the task
workspace browser — plus the progressive-disclosure structure that keeps
secondary tuning one click away. Pins token rebases, type floors, folded
dead generations, and the safety copy these surfaces carry.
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


def rules_for(*prefixes: str) -> str:
    return "\n".join(rules_with(prefix) for prefix in prefixes)


HARDWARE_DEAD_HEX = [
    "#2d3947", "#171f29", "#8d9db0", "#e5edf6", "#7f90a4", "#2b3744",
    "#638db7", "#9cabbc", "#66563b", "#2b261d", "#d8c69e", "#744541",
    "#30211f", "#e4b0aa", "#40556c", "#1e2a37", "#b4c9df", "#9bc7aa",
    "#355744", "#1b2b23", "#7d8ea2", "#354252", "#78a4d1", "#77899d",
    "#354456", "#141c25", "#dbe5ef", "#9fb0c2", "#d0dbe7", "#8293a7",
    "#2a3542", "#b6c4d3", "#72849a", "#2b3948", "#78899d", "#dce5ef",
    "#1b2733", "#394f66", "#c2d8ed", "#a2b3c5", "#7f91a5", "#91c9a9",
    "#345a48", "#1b3028", "#d7e1ec",
]
SCHEDULER_DEAD_HEX = [
    "#2b3948", "#141c25", "#8fa1b5", "#344252", "#101720", "#dce6f0",
    "#638db7", "#8193a7", "#8c9db0", "#e0e9f3", "#c5d8eb", "#8192a6",
    "#9fb4c9", "#0d141c", "#c4d1df", "#273441",
]
EXPERIMENTS_DEAD_HEX = [
    "#2b3948", "#141c25", "#e1eaf3", "#7f90a4", "#dce6f0", "#7d8fa3",
    "#2a3542", "#dce6ef", "#8192a6", "#e0a39b",
]
REGISTRY_DEAD_HEX = [
    "#2b3948", "#141c25", "#8294a8", "#dce5ef", "#91a2b5", "#354454",
    "#111923", "#3b4a5a", "#222d39", "#aebdcd", "#536273", "#9ed2b7",
    "#3b6654", "#e4a7a0", "#754a45", "#e0c18d", "#725c38", "#587da6",
    "#8192a6",
]
TASK_REVIEW_DEAD_HEX = [
    "#293644", "#2d3b49", "#111923", "#2a3948", "#0e151d", "#090f16",
    "#273441", "#0d141c", "#26313d", "#b58b54", "#211d17", "#d6b98f",
    "#d0b58b", "#83a9d2", "#9eafc1", "#aebdcd", "#b6c5d5", "#8fa3b8",
    "#9aadc1", "#8393a6", "#91a4b8", "#9eb2c7", "#c7d7e7", "#d0dce9",
    "#d4e0ec", "#8497ab", "#536e89", "#17222e", "#c2d1e0", "#e0a49d",
    "#b9c9d9", "#d2dfeb", "#8396aa", "#bdcad8", "#72849a", "#8fa0b3",
    "#8295aa", "#a9bacb", "#101720",
]

HARDWARE_PREFIXES = (".metric-", ".history-chart", ".history-grid", ".resource-warning",
                     ".healthy-state", ".process-row", ".process-header", ".process-table",
                     ".budget-recommendation", ".runtime-details", ".policy-copy",
                     ".warning-list", ".live-indicator", ".telemetry-", ".reconciliation-")
SCHEDULER_PREFIXES = (".scheduler-", ".execution-")
EXPERIMENTS_PREFIXES = (".aggregate-", ".experiment-", ".failed-note")
REGISTRY_PREFIXES = (".project-fields", ".project-list-search", ".checkout-",
                     ".project-checkout", ".search-clear")
TASK_REVIEW_PREFIXES = (".conversation-task-review", ".conversation-run-summary",
                        ".conversation-run-event")


class DesktopSecondaryContractTests(unittest.TestCase):
    def assertNoDeadHex(self, rules: str, dead: list, label: str):
        for hex_value in dead:
            self.assertNotIn(hex_value, rules.lower(), f"{label}: {hex_value} still present")

    def assertTypeFloor(self, rules: str, label: str):
        self.assertNotIn("font-size:8px", rules, f"{label}: 8px text remains")
        self.assertNotIn("font-size:9px", rules, f"{label}: 9px text remains")

    # ---- hardware telemetry generation ----

    def test_hardware_generation_on_tokens(self):
        rules = rules_for(*HARDWARE_PREFIXES)
        self.assertNoDeadHex(rules, HARDWARE_DEAD_HEX, "hardware")

    def test_hardware_warning_family_uses_semantic_tokens(self):
        rules = rules_for(".resource-warning", ".healthy-state")
        self.assertIn("var(--evo-warning-border)", rules)
        self.assertIn("var(--evo-danger-border)", rules)
        self.assertIn("var(--evo-accent-soft)", rules)

    def test_hardware_type_floor(self):
        self.assertTypeFloor(rules_for(*HARDWARE_PREFIXES), "hardware")

    def test_metric_card_partials_folded_into_base(self):
        # The canonical partial rules must be gone; the base generation owns them.
        self.assertNotIn(".metric-card{padding:17px 18px}", CSS_RULES)
        self.assertNotIn(".metric-track{background:#293a30}", CSS_RULES)
        base = rules_with(".metric-card")
        self.assertIn("padding:17px 18px", base)
        self.assertIn("#96a99a", base)
        self.assertIn("#83b68f", rules_with(".metric-track"))

    # ---- scheduler generation ----

    def test_scheduler_generation_on_tokens(self):
        rules = rules_for(*SCHEDULER_PREFIXES)
        self.assertNoDeadHex(rules, SCHEDULER_DEAD_HEX, "scheduler")

    def test_scheduler_inputs_owned_by_canonical_rule(self):
        rules = rules_with(".scheduler-form input")
        self.assertNotIn("background:", rules, "input colours must come from the canonical workspace-input rule")
        self.assertIn("height:34px", rules, "geometry stays in the base generation")

    def test_scheduler_type_floor_and_missing_structure(self):
        rules = rules_for(*SCHEDULER_PREFIXES)
        self.assertTypeFloor(rules, "scheduler")
        self.assertIn(".execution-measurements", rules)
        self.assertIn(".scheduler-decision-history", rules)

    # ---- experiments generation ----

    def test_experiments_generation_on_tokens(self):
        rules = rules_for(*EXPERIMENTS_PREFIXES)
        self.assertNoDeadHex(rules, EXPERIMENTS_DEAD_HEX, "experiments")
        self.assertTypeFloor(rules, "experiments")
        self.assertIn("var(--evo-danger-text)", rules, "failed-note belongs to the danger family")

    # ---- workspace registry / checkout rows ----

    def test_registry_generation_on_tokens(self):
        rules = rules_for(*REGISTRY_PREFIXES)
        self.assertNoDeadHex(rules, REGISTRY_DEAD_HEX, "registry")
        self.assertTypeFloor(rules, "registry")

    def test_checkout_availability_states_on_semantic_tokens(self):
        rules = rules_for(".checkout-availability")
        self.assertIn("var(--evo-accent)", rules)
        self.assertIn("var(--evo-danger-text)", rules)
        self.assertIn("var(--evo-warning-text)", rules)

    # ---- task workspace browser ----

    def test_task_review_generation_on_tokens(self):
        rules = rules_for(*TASK_REVIEW_PREFIXES)
        self.assertNoDeadHex(rules, TASK_REVIEW_DEAD_HEX, "task review")

    def test_task_review_type_floor_and_accent_focus(self):
        rules = rules_for(*TASK_REVIEW_PREFIXES)
        self.assertTypeFloor(rules, "task review")
        self.assertNotIn("#83a9d2", rules, "focus outline must use the canonical accent")

    def test_task_review_warnings_on_warning_tokens(self):
        rules = rules_for(".conversation-task-review-warning", ".conversation-task-review-unavailable",
                          ".conversation-task-review-recovery")
        self.assertIn("var(--evo-warning-border)", rules)
        self.assertIn("var(--evo-warning-text)", rules)

    # ---- guards: behaviour and safety copy stay ----

    def test_hardware_safety_copy_preserved(self):
        self.assertIn("Observe-first guardrails. No process control is enabled in this milestone.", WORKSPACES)
        self.assertIn("Command-line arguments are intentionally hidden.", WORKSPACES)
        self.assertIn('"resource-warning "+w.level', WORKSPACES)
        self.assertIn("ADVISORY ONLY", WORKSPACES)

    def test_scheduler_safety_copy_preserved(self):
        self.assertIn("Execution uses argv exactly as entered—never a shell string.", WORKSPACES)
        self.assertIn("workspace.allowed_commands", WORKSPACES)

    def test_secondary_tuning_stays_behind_disclosure(self):
        self.assertIn('<details className="runtime-advanced-tools" open={runtimeTabs.slice(2).some(', WORKSPACES)
        self.assertIn("runtimeTabs.slice(0,2).map(", WORKSPACES)

    def test_experiments_view_keeps_provenance_chips(self):
        self.assertIn("record-category", WORKSPACES)
        self.assertIn("/experiments?limit=100", WORKSPACES)


if __name__ == "__main__":
    unittest.main()
