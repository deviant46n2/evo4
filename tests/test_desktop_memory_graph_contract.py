"""M1 contract: memory graph view — user directive 2026-12-08.

The plotted graph becomes the primary Memory surface: three zoom levels
(categories -> subjects/tags -> individual records) as nested bubbles with
supersedes lineage edges and a click-revealed side panel. The accepted
B6/F1 list explorer stays intact behind a Graph/List toggle.

The layout is hand-rolled SVG: the desktop dependency set must not grow
(adoption ladder — nothing installed solves nested-bubble semantic zoom,
and adding a graph library for one view is rejected).

Pins are exact-string where the markup is the contract (data attributes the
browser check asserts, zoom thresholds, honest empty/ghost copy), and
structural where wording may evolve.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACES = (ROOT / "desktop" / "src" / "Workspaces.tsx").read_text(encoding="utf-8")
GRAPH = (ROOT / "desktop" / "src" / "MemoryGraph.tsx").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
CSS_RULES = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
PKG = json.loads((ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))

GRAPH_DEAD_HEX = [
    "#2c3947", "#141c25", "#344252", "#111820", "#dce5ef", "#e2eaf3",
    "#7f90a4", "#74869a", "#a9c2df", "#26384b", "#354b63", "#947d54",
]

EXPECTED_DEPENDENCIES = {
    "@vitejs/plugin-react", "react", "react-dom", "react-markdown",
    "remark-gfm", "typescript", "vite",
}
EXPECTED_DEV_DEPENDENCIES = {"@types/react", "@types/react-dom"}


def graph_rules(prefix: str) -> str:
    return "\n".join(
        selector.strip() + "{" + body + "}"
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS_RULES)
        if prefix in selector
    )


class MemoryGraphContractTest(unittest.TestCase):
    def test_dependency_set_unchanged(self):
        # M1 must not introduce a graph/library dependency.
        self.assertEqual(set(PKG["dependencies"]), EXPECTED_DEPENDENCIES)
        self.assertEqual(set(PKG.get("devDependencies", {})), EXPECTED_DEV_DEPENDENCIES)

    def test_workspaces_mounts_graph_behind_toggle(self):
        self.assertIn('import { MemoryGraph } from "./MemoryGraph";', WORKSPACES)
        self.assertIn("const [graphMode, setGraphMode] = useState(true);", WORKSPACES)
        # Graph is the primary surface; the accepted list explorer survives.
        self.assertIn('aria-label="Memory view mode"', WORKSPACES)
        self.assertIn("aria-pressed={graphMode}", WORKSPACES)
        self.assertIn(">Graph</button>", WORKSPACES)
        self.assertIn(">List</button>", WORKSPACES)
        self.assertIn("<MemoryGraph memories={items} status={status} />", WORKSPACES)
        # The level nav only renders in list mode.
        self.assertIn("{!graphMode && <nav", WORKSPACES)

    def test_semantic_zoom_contract(self):
        # Level thresholds are relative to the fit scale; controls and the
        # native (non-passive) wheel listener are the zoom surface.
        self.assertIn("TAGS_ZOOM = 1.5", GRAPH)
        self.assertIn("MEMORIES_ZOOM = 2.4", GRAPH)
        self.assertIn('addEventListener("wheel"', GRAPH)
        self.assertIn('aria-label="Zoom in"', GRAPH)
        self.assertIn('aria-label="Zoom out"', GRAPH)
        self.assertIn('aria-label="Reset view"', GRAPH)
        self.assertIn("data-zoom=", GRAPH)

    def test_three_level_nodes_are_addressable(self):
        # The browser check addresses nodes by these data attributes; they
        # are also the accessibility anchors (focusable, labelled buttons).
        self.assertIn("data-category=", GRAPH)
        self.assertIn("data-tag=", GRAPH)
        self.assertIn("data-memory=", GRAPH)
        self.assertIn('role="button"', GRAPH)
        self.assertIn("tabIndex={0}", GRAPH)

    def test_lineage_edges_are_real_data_only(self):
        # Edges come from the exposed supersedes lineage; priors outside the
        # plotted status set render as honest ghosts, never fabricated links.
        self.assertIn("supersedes_memory_id", GRAPH)
        self.assertIn("Superseded record", GRAPH)
        self.assertIn("memory-graph-edge", GRAPH)
        # contradicts/supports are not exposed by the memories API yet; the
        # graph must not pretend to plot them.
        self.assertNotIn("contradicts", GRAPH)

    def test_honest_copy_pinned(self):
        self.assertIn("to plot yet", GRAPH)          # empty state
        self.assertIn("Unsorted", GRAPH)             # tagless-memory group
        self.assertIn("caps each page at 200", GRAPH)  # API cap disclosure
        self.assertIn("aria-label=\"Memory details\"", GRAPH)  # side panel

    def test_centerpiece_markers_pinned(self):
        # User directive 2026-12-08: the graph is the visual centerpiece and
        # labels must stay readable while zooming (the tiny-constant-label
        # complaint). labelGrowth ties label size to zoom depth; the level
        # indicator and legend are part of the surface contract.
        self.assertIn("labelGrowth", GRAPH)
        self.assertIn("memory-graph-level", GRAPH)
        self.assertIn('aria-live="polite"', GRAPH)
        self.assertIn("memory-graph-legend", GRAPH)
        for name in ("Categories", "Subjects", "Records"):
            self.assertIn(name, GRAPH)

    def test_graph_css_type_floor_and_hex(self):
        rules = graph_rules(".memory-graph") + graph_rules(".mem-view-toggle")
        self.assertTrue(rules, "no .memory-graph CSS rules found")
        for size in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", rules):
            self.assertGreaterEqual(float(size), 10, f"type floor violated: {size}px")
        # Scope: the new component and the new graph/toggle rules — pre-existing
        # legacy hexes elsewhere in style.css are out of M1's contract.
        m1_surface = GRAPH + rules
        for hex_value in GRAPH_DEAD_HEX:
            self.assertNotIn(hex_value, m1_surface.lower())


if __name__ == "__main__":
    unittest.main()