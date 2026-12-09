"""Near-miss tolerance for user-supplied project directory paths.

A single capital letter (or a missing leading slash) in a user-supplied path
must resolve to the unique existing match and be disclosed, instead of hard
failing. Exact paths keep the strict behavior; ambiguous or absent matches
raise with candidate suggestions. Task-workspace strictness is unchanged
because it never routes through the tolerant resolver.
"""
import os
import tempfile
import unittest
from pathlib import Path

from evo_core.conversational_controls import execute_control_tool
from evo_core.platform_registry import initialize_platform_registry
from evo_core.project_checkouts import (
    CheckoutPathError,
    register_project,
    resolve_project_directory,
)
from evo_core.store import EvoStore


def make_store(db_path):
    store = EvoStore(db_path)
    initialize_platform_registry(store)
    return store


class ResolveNearMissTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.store = make_store(self.root / "near-miss.sqlite3")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.store.db.close)

    def test_exact_path_is_unchanged_and_silent(self):
        target = self.root / "Exact"
        target.mkdir()
        notes = []
        canonical = resolve_project_directory(str(target), notes=notes)
        self.assertEqual(canonical, str(target))
        self.assertEqual(notes, [])

    def test_unique_case_variant_resolves_and_discloses(self):
        target = self.root / "MyProjects"
        target.mkdir()
        notes = []
        canonical = resolve_project_directory(str(self.root / "myprojects"), notes=notes)
        self.assertEqual(canonical, str(target))
        self.assertEqual(len(notes), 1)
        self.assertIn("myprojects", notes[0])
        self.assertIn("MyProjects", notes[0])

    def test_case_variant_middle_segment_resolves(self):
        target = self.root / "Work" / "TeamFolder"
        target.mkdir(parents=True)
        notes = []
        supplied = str(self.root / "work" / "teamfolder")
        canonical = resolve_project_directory(supplied, notes=notes)
        self.assertEqual(canonical, str(target))
        self.assertEqual(len(notes), 1)

    def test_relative_input_missing_leading_slash_resolves(self):
        # Simulates the real failure: the user types an absolute-style path
        # without the leading slash. The CWD interpretation must dead-end and
        # the absolute interpretation must resolve uniquely.
        target = self.root / "Projects"
        target.mkdir()
        old_cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old_cwd)
        supplied = f"tmp/{self.root.name}/projects"
        notes = []
        canonical = resolve_project_directory(supplied, notes=notes)
        self.assertEqual(canonical, str(target))
        self.assertEqual(len(notes), 1)
        self.assertIn("absolute", notes[0])

    def test_ambiguous_case_variants_raise_with_candidates(self):
        (self.root / "Projects").mkdir()
        (self.root / "projects").mkdir()
        with self.assertRaises(CheckoutPathError) as ctx:
            resolve_project_directory(str(self.root / "PROJECTS"))
        message = str(ctx.exception)
        self.assertIn(str(self.root / "Projects"), message)
        self.assertIn(str(self.root / "projects"), message)

    def test_nonexistent_without_variants_keeps_plain_error(self):
        supplied = str(self.root / "does-not-exist-xyz")
        with self.assertRaises(CheckoutPathError) as ctx:
            resolve_project_directory(supplied)
        self.assertEqual(str(ctx.exception), "checkout directory does not exist")

    def test_file_path_keeps_directory_error(self):
        file_path = self.root / "file.txt"
        file_path.write_text("x", encoding="utf-8")
        with self.assertRaises(CheckoutPathError) as ctx:
            resolve_project_directory(str(file_path))
        self.assertEqual(str(ctx.exception), "checkout path must identify a directory")

    def test_empty_and_invalid_inputs_keep_strict_errors(self):
        with self.assertRaises(CheckoutPathError):
            resolve_project_directory("")
        with self.assertRaises(CheckoutPathError):
            resolve_project_directory("   ")
        with self.assertRaises(CheckoutPathError):
            resolve_project_directory(123)

    def test_relative_resolution_used_when_absolute_interpretation_absent(self):
        # Relative input resolving under the CWD while the absolute
        # interpretation does not exist must yield the single CWD resolution.
        if Path("/data").exists():
            self.skipTest("/data exists; the absolute interpretation is not isolable here")
        cwd_side = self.root / "cwdroot"
        cwd_side.mkdir()
        (cwd_side / "data").mkdir()
        (cwd_side / "data" / "Proj").mkdir()
        abs_side = self.root / "absroot"
        (abs_side / "data").mkdir(parents=True)
        (abs_side / "data" / "Proj").mkdir()
        old_cwd = os.getcwd()
        os.chdir(cwd_side)
        self.addCleanup(os.chdir, old_cwd)
        # "data/proj" resolves under cwd (data/Proj) and, reinterpreted as
        # absolute from /, does not exist -> single resolution, no ambiguity.
        notes = []
        canonical = resolve_project_directory("data/proj", notes=notes)
        self.assertEqual(canonical, str(cwd_side / "data" / "Proj"))


class NearMissFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.store = make_store(self.root / "flow.sqlite3")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.store.db.close)

    def test_provision_resolves_case_variant_parent_and_discloses(self):
        parent = self.root / "ProjectsParent"
        parent.mkdir()
        from evo_core import project_provisioning
        result = project_provisioning.provision_project(
            self.store, "calc", str(self.root / "projectsparent"))
        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["canonical_path"].startswith(str(parent) + os.sep))
        self.assertTrue(Path(result["canonical_path"]).is_dir())
        self.assertTrue((Path(result["canonical_path"]) / ".git").exists())
        resolutions = result.get("path_resolution") or []
        self.assertEqual(len(resolutions), 1)
        self.assertIn("projectsparent", resolutions[0])

    def test_provision_plain_parent_has_empty_resolution_list(self):
        parent = self.root / "plain-parent"
        parent.mkdir()
        from evo_core import project_provisioning
        result = project_provisioning.provision_project(self.store, "calc", str(parent))
        self.assertEqual(result.get("path_resolution"), [])

    def test_register_project_and_checkout_plumbs_notes(self):
        target = self.root / "ExistingFolder"
        target.mkdir()
        notes = []
        from evo_core.project_checkouts import register_project_and_checkout
        project, checkout = register_project_and_checkout(
            self.store, "Folder project", path=str(self.root / "existingfolder"),
            path_notes=notes)
        self.assertEqual(checkout["canonical_path"], str(target))
        self.assertEqual(project["name"], "Folder project")
        self.assertEqual(len(notes), 1)

    def test_ambiguous_parent_blocks_provisioning(self):
        (self.root / "Dup").mkdir()
        (self.root / "dup").mkdir()
        from evo_core import project_provisioning
        with self.assertRaises(project_provisioning.ProvisioningValidationError):
            project_provisioning.provision_project(self.store, "calc", str(self.root / "DUP"))
        # Nothing was created anywhere.
        self.assertFalse(list(self.root.glob("calc*")))


class NearMissControlToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.store = make_store(self.root / "tools.sqlite3")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.store.db.close)

    def _run(self, name, arguments):
        return execute_control_tool(self.store, None, name, arguments,
                                    conversation_id="unused")

    def test_create_project_path_mode_surfaces_resolution(self):
        from evo_core.conversational_controls import execute_control_tool
        target = self.root / "RealFolder"
        target.mkdir()
        result = self._run("create_project",
                           {"name": "Folder project", "path": str(self.root / "realfolder")})
        self.assertTrue(result["created"])
        self.assertEqual(result["project"]["path"], str(target))
        self.assertIn("realfolder", result["path_resolution"][0])

    def test_create_project_exact_path_has_no_resolution_key(self):
        from evo_core.conversational_controls import execute_control_tool
        target = self.root / "RealFolder"
        target.mkdir()
        result = self._run("create_project", {"name": "Folder project", "path": str(target)})
        self.assertTrue(result["created"])
        self.assertNotIn("path_resolution", result)

    def test_register_project_checkout_surfaces_resolution(self):
        from evo_core.conversational_controls import execute_control_tool
        project = register_project(self.store, "Target")
        target = self.root / "CheckoutFolder"
        target.mkdir()
        result = self._run("register_project_checkout",
                           {"project_id": project["project_id"],
                            "path": str(self.root / "checkoutfolder")})
        self.assertTrue(result["connected"])
        self.assertEqual(result["path"], str(target))
        self.assertIn("checkoutfolder", result["path_resolution"][0])