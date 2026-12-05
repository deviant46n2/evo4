#!/usr/bin/env python3
"""Enforce Evo's small, intentional Python package dependency contract.

The check is deliberately standard-library-only. It scans imports in every
scope, while distinguishing eager module/class-body imports from lazy imports
inside functions so only import-time dependencies participate in cycle checks.
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PACKAGE_ROOTS = {"evo_core", "evo_experiments"}

# Exact existing exceptions. Each entry is (importer, imported module, name).
# Remove an exception when the consumer switches to a public contract.
PRIVATE_IMPORT_ALLOWLIST = {
    ("evo_core.coding_agent", "evo_experiments.execution", "_canonical_execution_specification"),
    ("evo_core.coding_agent", "evo_experiments.execution", "_sanitize_environment_contract"),
    ("evo_core.coding_agent", "evo_experiments.execution", "_validate_expected_artifacts"),
    ("evo_core.coding_agent", "evo_experiments.execution", "_validate_resource_limits"),
    ("evo_core.managed_runtime_api", "evo_experiments.runtime_lifecycle", "_safe_argv"),
    ("evo_core.managed_runtime_api", "evo_experiments.runtime_lifecycle", "_validate_readiness_probe"),
    ("evo_core.model_deployment_api", "evo_experiments.runtime_lifecycle", "_verify_runtime_process"),
    ("evo_core.model_deployment_api", "evo_experiments.runtime_lifecycle", "_verify_guardian"),
}


@dataclass(frozen=True)
class ImportEdge:
    importer: str
    imported: str
    line: int
    private_names: tuple[str, ...] = ()
    lazy: bool = False
    module_edge: bool = True


@dataclass
class Audit:
    modules: set[str]
    edges: list[ImportEdge]
    dynamic_local_imports: list[tuple[str, int, str]]
    cycles: list[list[str]]
    reverse_dependencies: list[ImportEdge]
    private_violations: list[ImportEdge]
    local_import_statements: int


def _module_inventory(source_root: Path) -> tuple[dict[str, Path], set[str]]:
    paths: dict[str, Path] = {}
    packages: set[str] = set()
    for path in sorted(source_root.rglob("*.py")):
        relative = path.relative_to(source_root).with_suffix("")
        if relative.name == "__init__":
            module = ".".join(relative.parts[:-1])
            if module:
                packages.add(module)
        else:
            module = ".".join(relative.parts)
        if module:
            paths[module] = path
    return paths, packages


def _is_local_module(name: str, modules: dict[str, Path]) -> bool:
    return name in modules


def _resolve_from_module(
    importer: str,
    is_package: bool,
    node: ast.ImportFrom,
    modules: dict[str, Path],
    packages: set[str],
) -> tuple[str | None, list[tuple[str, str, bool]]]:
    """Return the imported base module and resolved (module, imported-name) pairs."""
    if node.level:
        package = importer if is_package else importer.rpartition(".")[0]
        if not package:
            return None, []
        relative_name = "." * node.level + (node.module or "")
        try:
            base = importlib.util.resolve_name(relative_name, package)
        except ImportError:
            return None, []
    else:
        base = node.module or ""

    if not base:
        return None, []

    resolved: list[tuple[str, str, bool]] = []
    for alias in node.names:
        candidate = f"{base}.{alias.name}"
        if alias.name != "*" and _is_local_module(candidate, modules):
            resolved.append((candidate, alias.name, True))
        elif _is_local_module(base, modules):
            # Imports from a package root are dependencies for boundary checks,
            # but exported symbols are not separate module nodes for SCC checks.
            resolved.append((base, alias.name, base not in packages))

    if not resolved and (base in modules or base in packages):
        resolved.append((base, "", base not in packages))

    return base, resolved


def _import_nodes(tree: ast.AST) -> list[tuple[ast.Import | ast.ImportFrom, bool]]:
    """Collect imports and mark function-local/type-only imports as lazy."""
    imports: list[tuple[ast.Import | ast.ImportFrom, bool]] = []
    type_checking_names = {"TYPE_CHECKING"}
    typing_aliases = {"typing"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "typing":
                    typing_aliases.add(alias.asname or "typing")
        elif isinstance(node, ast.ImportFrom) and node.module in {"typing", "typing_extensions"}:
            for alias in node.names:
                if alias.name == "TYPE_CHECKING":
                    type_checking_names.add(alias.asname or alias.name)

    class Collector(ast.NodeVisitor):
        function_depth = 0
        type_checking_depth = 0

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.function_depth += 1
            self.generic_visit(node)
            self.function_depth -= 1

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            self.function_depth += 1
            self.generic_visit(node)
            self.function_depth -= 1

        def visit_If(self, node: ast.If) -> None:
            test = node.test
            is_type_checking = (
                isinstance(test, ast.Name) and test.id in type_checking_names
            ) or (
                isinstance(test, ast.Attribute)
                and test.attr == "TYPE_CHECKING"
                and isinstance(test.value, ast.Name)
                and test.value.id in typing_aliases
            )
            if is_type_checking:
                self.type_checking_depth += 1
                for statement in node.body:
                    self.visit(statement)
                self.type_checking_depth -= 1
                for statement in node.orelse:
                    self.visit(statement)
            else:
                self.generic_visit(node)

        def visit_Import(self, node: ast.Import) -> None:
            imports.append((node, self.function_depth > 0 or self.type_checking_depth > 0))

        def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
            imports.append((node, self.function_depth > 0 or self.type_checking_depth > 0))

    Collector().visit(tree)
    return imports


def _dynamic_imports(
    tree: ast.AST, importer: str, modules: dict[str, Path]
) -> list[tuple[str, int, str]]:
    importlib_aliases = {"importlib"}
    builtins_aliases = {"builtins"}
    import_module_aliases = {"import_module"}
    builtin_import_aliases = {"__import__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "importlib":
                    importlib_aliases.add(alias.asname or alias.name.split(".")[0])
                elif alias.name == "builtins":
                    builtins_aliases.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module == "importlib":
                for alias in node.names:
                    if alias.name == "import_module":
                        import_module_aliases.add(alias.asname or alias.name)
            elif node.module == "builtins":
                for alias in node.names:
                    if alias.name == "__import__":
                        builtin_import_aliases.add(alias.asname or alias.name)

    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        uses_builtin_import = isinstance(node.func, ast.Name) and node.func.id in builtin_import_aliases
        is_dynamic = uses_builtin_import or (
            isinstance(node.func, ast.Name) and node.func.id in import_module_aliases
        )
        if isinstance(node.func, ast.Attribute):
            if node.func.attr == "import_module":
                is_dynamic = isinstance(node.func.value, ast.Name) and node.func.value.id in importlib_aliases
            elif node.func.attr == "__import__":
                uses_builtin_import = isinstance(node.func.value, ast.Name) and node.func.value.id in builtins_aliases
                is_dynamic = uses_builtin_import
        if not is_dynamic:
            continue
        argument = node.args[0]
        if not isinstance(argument, ast.Constant) or not isinstance(argument.value, str):
            findings.append((importer, node.lineno, "<non-literal target>"))
            continue
        target = argument.value
        relative = target.startswith(".")
        if uses_builtin_import:
            level = node.args[4] if len(node.args) > 4 else next(
                (keyword.value for keyword in node.keywords if keyword.arg == "level"),
                None,
            )
            relative = relative or (
                isinstance(level, ast.Constant)
                and isinstance(level.value, int)
                and level.value > 0
            )
        if relative:
            findings.append((importer, node.lineno, "<relative target>"))
            continue
        if any(target == root or target.startswith(root + ".") for root in PACKAGE_ROOTS):
            if target in modules or any(name.startswith(target + ".") for name in modules):
                findings.append((importer, node.lineno, target))
    return sorted(findings)


def _strongly_connected_components(
    modules: set[str], adjacency: dict[str, set[str]]
) -> list[list[str]]:
    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def visit(node: str) -> None:
        nonlocal index
        indices[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in sorted(adjacency.get(node, set())):
            if target not in indices:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[target])
        if lowlinks[node] == indices[node]:
            component = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1 or node in adjacency.get(node, set()):
                components.append(sorted(component))

    for module in sorted(modules):
        if module not in indices:
            visit(module)
    return components


def audit(source_root: Path = SRC) -> Audit:
    modules, packages = _module_inventory(source_root)
    package_by_module = {
        name: next((root for root in PACKAGE_ROOTS if name == root or name.startswith(root + ".")), None)
        for name in modules
    }
    edges: list[ImportEdge] = []
    dynamic: list[tuple[str, int, str]] = []
    local_import_statements = 0

    for importer, path in modules.items():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError) as error:
            raise RuntimeError(f"Cannot parse {path}: {error}") from error
        is_package = importer in packages
        dynamic.extend(_dynamic_imports(tree, importer, modules))

        for node, lazy in _import_nodes(tree):
            before = len(edges)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = alias.name
                    if target in modules:
                        parts = target.split(".")
                        private_names = tuple(
                            part for part in parts[1:] if part.startswith("_")
                        )
                        edges.append(
                            ImportEdge(importer, target, node.lineno, private_names, lazy)
                        )
            else:
                base, resolved = _resolve_from_module(
                    importer, is_package, node, modules, packages
                )
                for target, imported_name, module_edge in resolved:
                    private_parts = tuple(
                        part for part in target.split(".")[1:] if part.startswith("_")
                    )
                    imported_private = (
                        (imported_name,)
                        if imported_name.startswith("_") or imported_name == "*"
                        else ()
                    )
                    private_names = tuple(dict.fromkeys(private_parts + imported_private))
                    edges.append(
                        ImportEdge(
                            importer, target, node.lineno, private_names, lazy, module_edge
                        )
                    )
            if len(edges) > before:
                local_import_statements += 1

    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        if not edge.lazy and edge.module_edge:
            adjacency[edge.importer].add(edge.imported)

    reverse = [
        edge for edge in edges
        if (edge.importer == "evo_experiments" or edge.importer.startswith("evo_experiments."))
        and (edge.imported == "evo_core" or edge.imported.startswith("evo_core."))
    ]
    private_violations = []
    for edge in edges:
        if not edge.private_names:
            continue
        if package_by_module.get(edge.importer) == package_by_module.get(edge.imported):
            continue
        for name in edge.private_names:
            key = (edge.importer, edge.imported, name)
            if key not in PRIVATE_IMPORT_ALLOWLIST:
                private_violations.append(edge)

    return Audit(
        modules=set(modules),
        edges=edges,
        dynamic_local_imports=dynamic,
        cycles=_strongly_connected_components(set(modules), adjacency),
        reverse_dependencies=reverse,
        private_violations=private_violations,
        local_import_statements=local_import_statements,
    )


def main() -> int:
    result = audit()
    unique_edges = {
        (edge.importer, edge.imported) for edge in result.edges if edge.module_edge
    }
    eager_edges = {
        (edge.importer, edge.imported)
        for edge in result.edges if edge.module_edge and not edge.lazy
    }
    eager_statements = {
        (edge.importer, edge.line) for edge in result.edges if not edge.lazy
    }
    lazy_statements = {
        (edge.importer, edge.line) for edge in result.edges if edge.lazy
    }
    print(
        f"Architecture import audit: {len(result.modules)} modules, "
        f"{len(eager_edges)} eager module edges, {len(unique_edges)} total module edges"
    )
    print(f"  Local import statements: {result.local_import_statements}")
    print(f"  Eager import statements: {len(eager_statements)}")
    print(f"  Lazy import statements: {len(lazy_statements)}")
    print(f"  Resolved import references: {len(result.edges)}")
    print(f"  Package-symbol dependencies: {sum(not edge.module_edge for edge in result.edges)}")
    print(f"  Lazy import references: {sum(edge.lazy for edge in result.edges)}")
    print(f"  Import-time cycles: {len(result.cycles)}")
    print(f"  evo_experiments -> evo_core dependencies: {len(result.reverse_dependencies)}")
    print(f"  Unapproved private cross-package imports: {len(result.private_violations)}")
    print(f"  Dynamic local/unverifiable imports: {len(result.dynamic_local_imports)}")

    failures = False
    if result.cycles:
        failures = True
        for component in result.cycles:
            print(
                "ERROR: cyclic import component: " + ", ".join(component),
                file=sys.stderr,
            )
    for edge in result.reverse_dependencies:
        failures = True
        print(
            f"ERROR: forbidden reverse dependency {edge.importer}:{edge.line} -> {edge.imported}",
            file=sys.stderr,
        )
    for edge in result.private_violations:
        failures = True
        print(
            f"ERROR: unapproved private/wildcard import {edge.importer}:{edge.line} -> "
            f"{edge.imported}.{','.join(edge.private_names)}",
            file=sys.stderr,
        )
    for importer, line, target in result.dynamic_local_imports:
        failures = True
        print(
            f"ERROR: dynamic import of local or unverifiable target {target!r} at {importer}:{line}",
            file=sys.stderr,
        )

    if failures:
        return 1
    print("Architecture dependency contract passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
