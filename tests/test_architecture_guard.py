"""Tests for the repository's AST-based architecture dependency guard."""

from pathlib import Path
import tempfile
import unittest

from scripts.check_architecture import audit


class ArchitectureGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.source = Path(self.temp_dir.name) / "src"
        (self.source / "evo_core").mkdir(parents=True)
        (self.source / "evo_experiments").mkdir(parents=True)
        (self.source / "evo_core" / "__init__.py").write_text("", encoding="utf-8")
        (self.source / "evo_experiments" / "__init__.py").write_text("", encoding="utf-8")

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_module(self, package, name, source):
        path = self.source / package / f"{name}.py"
        path.write_text(source, encoding="utf-8")
        return path

    def test_resolves_relative_and_nested_imports(self):
        self.write_module("evo_core", "consumer", "def load():\n    from . import provider\n")
        self.write_module("evo_core", "provider", "VALUE = 1\n")
        self.write_module("evo_experiments", "runtime", "VALUE = 2\n")
        result = audit(self.source)
        edges = {(edge.importer, edge.imported) for edge in result.edges}
        self.assertIn(("evo_core.consumer", "evo_core.provider"), edges)
        self.assertEqual(result.cycles, [])

    def test_detects_import_cycle(self):
        self.write_module("evo_core", "first", "import evo_core.second\n")
        self.write_module("evo_core", "second", "from . import first\n")
        result = audit(self.source)
        self.assertEqual(result.cycles, [["evo_core.first", "evo_core.second"]])

    def test_lazy_function_import_does_not_create_import_time_cycle(self):
        self.write_module(
            "evo_core",
            "first",
            "def load_second():\n    import evo_core.second\n",
        )
        self.write_module("evo_core", "second", "import evo_core.first\n")
        result = audit(self.source)
        self.assertEqual(result.cycles, [])
        self.assertEqual(sum(edge.lazy for edge in result.edges), 1)

    def test_type_checking_import_does_not_create_import_time_cycle(self):
        self.write_module(
            "evo_core",
            "first",
            "from typing import TYPE_CHECKING as TC\n"
            "if TC:\n"
            "    import evo_core.second\n",
        )
        self.write_module("evo_core", "second", "import evo_core.first\n")
        result = audit(self.source)
        self.assertEqual(result.cycles, [])
        self.assertEqual(sum(edge.lazy for edge in result.edges), 1)

    def test_detects_self_import(self):
        self.write_module("evo_core", "self_import", "import evo_core.self_import\n")
        result = audit(self.source)
        self.assertEqual(result.cycles, [["evo_core.self_import"]])

    def test_detects_reverse_and_unapproved_private_dependencies(self):
        self.write_module(
            "evo_core",
            "consumer",
            "from evo_experiments.runtime import _internal\n"
            "from evo_experiments import _root_private\n"
            "from evo_experiments import *\n"
            "import evo_experiments._hidden\n"
            "from evo_experiments._hidden import VALUE\n",
        )
        self.write_module("evo_experiments", "runtime", "from evo_core import store\n")
        self.write_module("evo_experiments", "_hidden", "VALUE = 1\n")
        result = audit(self.source)
        self.assertEqual(len(result.reverse_dependencies), 1)
        private_names = {
            name for edge in result.private_violations for name in edge.private_names
        }
        self.assertEqual(private_names, {"_internal", "_root_private", "*", "_hidden"})
        self.assertEqual(
            sum("_hidden" in edge.private_names for edge in result.private_violations), 2
        )

    def test_nested_package_symbol_is_not_a_module_edge(self):
        package = self.source / "evo_core" / "subpkg"
        package.mkdir()
        (package / "__init__.py").write_text("VALUE = 1\\n", encoding="utf-8")
        self.write_module("evo_core", "consumer", "from evo_core.subpkg import VALUE\\n")
        result = audit(self.source)
        edge = next(
            edge for edge in result.edges
            if edge.importer == "evo_core.consumer" and edge.imported == "evo_core.subpkg"
        )
        self.assertFalse(edge.module_edge)

    def test_detects_reverse_dependency_from_package_initializer(self):
        (self.source / "evo_experiments" / "__init__.py").write_text(
            "from evo_core import store\n", encoding="utf-8"
        )
        self.write_module("evo_core", "store", "VALUE = 1\n")
        result = audit(self.source)
        self.assertEqual(len(result.reverse_dependencies), 1)

    def test_rejects_unverifiable_dynamic_import_target(self):
        self.write_module(
            "evo_core",
            "consumer",
            "def load(module_name):\n    return __import__(module_name)\n",
        )
        result = audit(self.source)
        self.assertEqual(
            result.dynamic_local_imports,
            [("evo_core.consumer", 2, "<non-literal target>")],
        )

    def test_detects_static_dynamic_local_imports(self):
        self.write_module(
            "evo_core",
            "consumer",
            "import importlib\n"
            "from importlib import import_module as load_module\n"
            "import builtins as builtins_alias\n"
            "from builtins import __import__ as import_builtin\n"
            "def load():\n"
            "    return importlib.import_module('evo_experiments.runtime')\n"
            "def load_alias():\n"
            "    return load_module('evo_core.store')\n"
            "def load_builtin():\n"
            "    return __import__('evo_experiments.runtime')\n"
            "def load_builtins_alias():\n"
            "    return builtins_alias.__import__('evo_core.store')\n"
            "def load_builtin_alias():\n"
            "    return import_builtin('evo_experiments.runtime')\n"
            "def load_relative_importlib():\n"
            "    return importlib.import_module('.runtime', 'evo_experiments')\n"
            "def load_relative_builtin():\n"
            "    return __import__('runtime', globals(), locals(), [], 1)\n"
            "def load_relative_builtins_alias():\n"
            "    return builtins_alias.__import__('runtime', globals(), locals(), [], 1)\n",
        )
        self.write_module("evo_core", "store", "VALUE = 1\n")
        self.write_module("evo_experiments", "runtime", "VALUE = 1\n")
        result = audit(self.source)
        self.assertEqual(
            result.dynamic_local_imports,
            [
                ("evo_core.consumer", 6, "evo_experiments.runtime"),
                ("evo_core.consumer", 8, "evo_core.store"),
                ("evo_core.consumer", 10, "evo_experiments.runtime"),
                ("evo_core.consumer", 12, "evo_core.store"),
                ("evo_core.consumer", 14, "evo_experiments.runtime"),
                ("evo_core.consumer", 16, "<relative target>"),
                ("evo_core.consumer", 18, "<relative target>"),
                ("evo_core.consumer", 20, "<relative target>"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
