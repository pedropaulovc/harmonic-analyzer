r"""Pure build-graph enumeration shared by the doit ``dodo.py`` and the legacy
``build_all.py`` shim.

This module holds only filesystem/string logic -- no SolidWorks, no COM -- so the
part/assembly enumeration and the part->assembly dependency scan are unit-testable
in plain CI. ``references_of`` is the inverse of ``dependents_of``: the former
yields a build script's prerequisites (the DAG edges doit consumes as
``file_dep``), the latter yields a part's downstream assemblies (what the legacy
``--rebuild`` deleted).

Assembly artefact edges come from source-consuming call arguments and manifests,
not occurrences of part names in prose. Unknown source expressions fail loudly.
"""

from __future__ import annotations

import ast
import atexit
import contextlib
import functools
import hashlib
import io
import itertools
import json
import os
import pickle
import re
import stat
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, fields
from enum import Enum
from pathlib import Path
from typing import NamedTuple

SCRIPTS_DIR = Path(__file__).resolve().parent
CAD_OUT = SCRIPTS_DIR.parent / "out"
CONFIG_DIR = SCRIPTS_DIR.parent / "config"
# Per-assembly contracts (flip seeds, free-DOF sets): see _assembly_contract.
ASSEMBLY_CONTRACT_DIR = CONFIG_DIR / "assemblies"
ASSEMBLY_CONTRACT_PY = (SCRIPTS_DIR / "_assembly_contract.py").resolve()
ASSEMBLY_CONTRACTS_TOKEN = "assemblies/*"
REFERENCES_DIR = SCRIPTS_DIR.parent / "references"

# Vendored DXF/DWG inputs imported at run time (e.g. build_fr_nameplate ->
# fr-nameplate-field.dxf). Tracked as file deps so edits rebuild the part and
# bust its cache key (see data_deps_of and dodo._part_file_deps).
_DATA_EXTENSIONS = (".dxf", ".dwg")
_DATA_LITERAL_RE = re.compile(r"""["']([^"']+\.(?:dxf|dwg))["']""", re.IGNORECASE)

# Sub-assemblies in build order, ending with ha_harmonic_analyzer. doit derives
# ordering from file_dep, while this tuple enumerates the assembly tasks.
# Output splits by function into summing -> magnifier -> pen + paper-drive,
# with measuring-stick as its own sub (MS, 2026-10-09). Shop-fixture assemblies
# (is_shop_fixture: TL-00/TL-05 tooling kits) build here too, but
# MACHINE_ASSEMBLIES excludes them from the machine tree.
ASSEMBLY_ORDER = (
    "fr_frame",
    "dt_drive_train",
    "ch_channel",
    "sm_summing",
    "mg_magnifier",
    "pn_pen",
    "pd_paper_drive",
    "ms_measuring_stick",
    "dt_cone_tip_gear_tl_cutter",
    "dt_cone_gear_tl_arbor",
    "ch_rocker_strap_tl_fixture",
    "dt_cylinder_gear_tl_cam_turning",
    "ha_harmonic_analyzer",
)


def is_shop_fixture(stem: str) -> bool:
    """Classify tooling by its TL stem.

    A fixture part may appear only in a shop-fixture assembly, which never
    enters a machine assembly or BOM (test_part_coverage.py, #1239).
    """
    return "_tl_" in stem


# The machine's own assemblies: the harmonic-analyzer and the subs it places.
MACHINE_ASSEMBLIES = tuple(a for a in ASSEMBLY_ORDER if not is_shop_fixture(a))

# Diagnostic build_*.py scripts that consume saved assemblies and produce no
# .SLDPRT part, excluded from the SolidWorks part queue.
NON_PART_SCRIPTS = frozenset({"build_kinematic_probe.py"})

# Post-assembly hooks: scripts that mutate an already-built assembly in place
# after its base assembly runs. Keyed by assembly stem; run in listed order.
# Currently empty: every assembly carries Default plus the derived drawing
# configuration "Default Simplified" (_assembly.sync_simplified_configuration).
POST_ASSEMBLY: dict[str, tuple[str, ...]] = {}
_POST_SCRIPT_NAMES = frozenset(s for v in POST_ASSEMBLY.values() for s in v)


def part_scripts() -> list[Path]:
    """Every build_*.py except the assemblies, config hooks, diagnostic probes
    and the orchestrator."""
    out = []
    for path in sorted(SCRIPTS_DIR.glob("build_*.py")):
        if (
            path.name in NON_PART_SCRIPTS
            or path.name in _POST_SCRIPT_NAMES
            or path.name.endswith("_assembly.py")
        ):
            continue
        out.append(path)
    return out


def part_stems() -> list[str]:
    """Part stems (``build_<stem>.py`` -> ``<stem>``), undashed."""
    return [p.stem.removeprefix("build_") for p in part_scripts()]


def artefact_for(script: Path) -> Path:
    """The .SLDPRT/.SLDASM a build script produces (dashed artefact name)."""
    stem = script.stem.removeprefix("build_")
    if stem.endswith("_assembly"):
        name = stem.removesuffix("_assembly").replace("_", "-")
        return CAD_OUT / "sldasm" / f"{name}.SLDASM"
    return CAD_OUT / "sldprt" / f"{stem.replace('_', '-')}.SLDPRT"


def script_for(stem: str) -> Path:
    """The build script for a part/assembly stem (assemblies get _assembly)."""
    if stem in ASSEMBLY_ORDER:
        return SCRIPTS_DIR / f"build_{stem}_assembly.py"
    return SCRIPTS_DIR / f"build_{stem}.py"


class _SourceAvailability(Enum):
    AVAILABLE = "available"
    FUTURE = "future"


class _AssemblySources:
    """Bounded enumeration of source arguments, not log/error/documentation text.

    Local assignments, literal loop manifests, wrapper parameters and batch part
    fields are supported. Unresolved source expressions fail task discovery; an
    all-assembly fallback could create cycles. Builders are never executed.

    Source sinks must remain in the builder: place_component, its batch form, or
    InsertComponentParameters. check:graph enforces the imported-source boundary
    and canonical helper passthrough contracts, in addition to the eight-builder
    insertion manifests. That coverage guard runs in the full pipeline, not a
    standalone assembly task. This is not a general Python/dataflow interpreter.
    """

    def __init__(self, source: str):
        self.tree = ast.parse(source)
        self.scopes: dict[ast.AST, ast.AST] = {}
        self.parents: dict[ast.AST, ast.AST] = {}
        self.nodes: dict[ast.AST, list[ast.AST]] = {}
        self.aliases: dict[str, str] = {}
        self._index(self.tree, self.tree)
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom):
                self.aliases.update({a.asname or a.name: a.name for a in node.names})

    def _index(self, node: ast.AST, scope: ast.AST) -> None:
        self.scopes[node] = scope
        self.nodes.setdefault(scope, []).append(node)
        child_scope = (
            node if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else scope
        )
        for child in ast.iter_child_nodes(node):
            self.parents[child] = node
            self._index(child, child_scope)

    def call_name(self, node: ast.Call) -> str:
        name = (
            node.func.id
            if isinstance(node.func, ast.Name)
            else getattr(node.func, "attr", "")
        )
        return self.aliases.get(name, name)

    @staticmethod
    def fail(node: ast.AST):
        raise ValueError(
            f"Unresolved assembly source at line {getattr(node, 'lineno', '?')}: "
            f"{ast.unparse(node)}; extend the source-expression contract explicitly"
        )

    @staticmethod
    def argument(call: ast.Call, index: int, keyword: str) -> ast.AST:
        if len(call.args) > index:
            return call.args[index]
        for item in call.keywords:
            if item.arg == keyword:
                return item.value
        return _AssemblySources.fail(call)

    @staticmethod
    def arguments(call: ast.Call) -> tuple[ast.AST, ...]:
        return (*call.args, *(item.value for item in call.keywords))

    def scope_nodes(self, node: ast.AST) -> list[ast.AST]:
        scope = self.scopes[node]
        if scope is self.tree:
            return self.nodes[scope]
        return [*self.nodes[scope], *self.nodes[self.tree]]

    def availability_before(self, item: ast.AST, node: ast.AST) -> _SourceAvailability:
        """Include lexical, deferred-global and possible prior-iteration writes."""
        if self.scopes[node] is not self.tree and self.scopes[item] is self.tree:
            return _SourceAvailability.AVAILABLE
        if (getattr(item, "lineno", 0), getattr(item, "col_offset", 0)) < (
            node.lineno,
            node.col_offset,
        ):
            return _SourceAvailability.AVAILABLE
        ancestors = set()
        cursor = item
        while cursor in self.parents:
            cursor = self.parents[cursor]
            ancestors.add(cursor)
        cursor = node
        while cursor in self.parents:
            cursor = self.parents[cursor]
            if (
                isinstance(cursor, (ast.For, ast.AsyncFor, ast.While))
                and cursor in ancestors
            ):
                return _SourceAvailability.AVAILABLE
        return _SourceAvailability.FUTURE

    def bindings(self, node: ast.Name, trail: frozenset[ast.AST]) -> list[ast.AST]:
        found = []
        scope = self.scopes[node]
        for item in self.scope_nodes(node):
            if self.availability_before(item, node) is _SourceAvailability.FUTURE:
                continue
            if (
                isinstance(item, ast.AugAssign)
                and isinstance(item.target, ast.Name)
                and item.target.id == node.id
            ):
                self.fail(item)
            targets = (
                item.targets
                if isinstance(item, ast.Assign)
                else ([item.target] if isinstance(item, ast.AnnAssign) else [])
            )
            for target in targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == node.id
                    and item.value is not None
                ):
                    found.append(item.value)
            if (
                isinstance(item, ast.NamedExpr)
                and isinstance(item.target, ast.Name)
                and item.target.id == node.id
            ):
                found.append(item.value)
            if not isinstance(item, (ast.For, ast.AsyncFor)):
                continue
            if isinstance(item.target, ast.Name) and item.target.id == node.id:
                found.extend(self.items(item.iter, trail))
            if isinstance(item.target, (ast.Tuple, ast.List)):
                for index, target in enumerate(item.target.elts):
                    if not isinstance(target, ast.Name) or target.id != node.id:
                        continue
                    for row in self.items(item.iter, trail):
                        if not isinstance(row, (ast.Tuple, ast.List)) or index >= len(
                            row.elts
                        ):
                            self.fail(row)
                        found.append(row.elts[index])
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [*scope.args.posonlyargs, *scope.args.args]
            for index, arg in enumerate(args):
                if arg.arg != node.id:
                    continue
                for call in ast.walk(self.tree):
                    if (
                        isinstance(call, ast.Call)
                        and self.call_name(call) == scope.name
                    ):
                        found.append(self.argument(call, index, node.id))
        if not found:
            self.fail(node)
        return found

    def items(self, node: ast.AST, trail: frozenset[ast.AST]) -> list[ast.AST]:
        if node in trail:
            self.fail(node)
        trail = trail | {node}
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return list(node.elts)
        if not isinstance(node, ast.Name):
            return self.fail(node)
        values = [
            item
            for binding in self.bindings(node, trail)
            for item in self.items(binding, trail)
        ]
        for item in self.scope_nodes(node):
            available = (
                self.availability_before(item, node) is _SourceAvailability.AVAILABLE
            )
            if isinstance(item, (ast.Assign, ast.AnnAssign)):
                targets = (
                    item.targets if isinstance(item, ast.Assign) else [item.target]
                )
                for target in targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id == node.id
                        and len(targets) != 1
                    ):
                        self.fail(item)
                    if (
                        isinstance(target, ast.Subscript)
                        and isinstance(target.value, ast.Name)
                        and target.value.id == node.id
                    ):
                        self.fail(item)
            if (
                isinstance(item, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
                and isinstance(item.value, ast.Name)
                and item.value.id == node.id
                and available
            ):
                self.fail(item)  # mutable collection aliasing is not enumerated
            if (
                isinstance(item, ast.Call)
                and available
                and node not in self.arguments(item)
                and self.call_name(item) not in {"len", "enumerate"}
                and any(
                    isinstance(arg, ast.Name) and arg.id == node.id
                    for arg in self.arguments(item)
                )
            ):
                self.fail(item)  # an opaque consumer could mutate the manifest
            if (
                isinstance(item, ast.Call)
                and isinstance(item.func, ast.Attribute)
                and isinstance(item.func.value, ast.Name)
                and item.func.value.id == node.id
                and available
            ):
                if item.func.attr != "append":
                    self.fail(item)
                values.append(self.argument(item, 0, "object"))
        return values

    def validate_row_uses(self, loop: ast.For) -> None:
        """Batch rows may receive non-source metadata, never opaque part edits."""
        row = loop.target.id
        for item in ast.walk(loop):
            if isinstance(
                item, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)
            ):
                if isinstance(item.value, ast.Name) and item.value.id == row:
                    self.fail(item)
                targets = (
                    item.targets if isinstance(item, ast.Assign) else [item.target]
                )
                for target in targets:
                    if (
                        not isinstance(target, ast.Subscript)
                        or not isinstance(target.value, ast.Name)
                        or target.value.id != row
                    ):
                        continue
                    if (
                        not isinstance(target.slice, ast.Constant)
                        or target.slice.value == "part"
                    ):
                        self.fail(item)
            if isinstance(item, ast.Call):
                if any(
                    isinstance(arg, ast.Name) and arg.id == row
                    for arg in self.arguments(item)
                ):
                    self.fail(item)
                if (
                    isinstance(item.func, ast.Attribute)
                    and isinstance(item.func.value, ast.Name)
                    and item.func.value.id == row
                    and item.func.attr not in {"get", "items"}
                ):
                    self.fail(item)

    def direct_mapping_bindings(self, node: ast.AST, owner: ast.Name) -> list[ast.AST]:
        """Read direct owner assignments without interpreting generated row shapes."""
        found = []
        for item in self.scope_nodes(node):
            if self.availability_before(item, node) is _SourceAvailability.FUTURE:
                continue
            if (
                isinstance(item, ast.AugAssign)
                and isinstance(item.target, ast.Name)
                and item.target.id == owner.id
            ):
                self.fail(item)
            targets = (
                item.targets
                if isinstance(item, ast.Assign)
                else [item.target]
                if isinstance(item, (ast.AnnAssign, ast.NamedExpr))
                else []
            )
            if any(
                isinstance(target, ast.Name) and target.id == owner.id
                for target in targets
            ):
                if item.value is not None:
                    found.append(item.value)
        return found

    def prepared_row_selections(self, node: ast.AST, owner: ast.Name) -> set[ast.AST]:
        """Recognize selection from the same unescaped collection prepared earlier."""
        found = set()
        for value in self.direct_mapping_bindings(node, owner):
            if not isinstance(value, ast.Subscript) or not isinstance(
                value.value, ast.Name
            ):
                continue
            collection = value.value
            loops = [
                item
                for item in self.scope_nodes(node)
                if isinstance(item, ast.For)
                and isinstance(item.target, ast.Name)
                and item.target.id == owner.id
                and isinstance(item.iter, ast.Name)
                and item.iter.id == collection.id
                and self.availability_before(item, value)
                is _SourceAvailability.AVAILABLE
            ]
            if not loops:
                continue
            for loop in loops:
                if set(self.bindings(loop.iter, frozenset())) != set(
                    self.bindings(collection, frozenset())
                ):
                    self.fail(
                        value
                    )  # collection was rebound after its rows were prepared
            for use in self.scope_nodes(node):
                if (
                    not isinstance(use, ast.Name)
                    or use.id != collection.id
                    or not isinstance(use.ctx, ast.Load)
                ):
                    continue
                parent = self.parents[use]
                if (
                    isinstance(parent, ast.Subscript)
                    and parent.value is use
                    and isinstance(parent.ctx, ast.Load)
                ):
                    assignment = self.parents[parent]
                    if (
                        isinstance(assignment, ast.Assign)
                        and assignment.value is parent
                        and len(assignment.targets) == 1
                        and isinstance(assignment.targets[0], ast.Name)
                        and assignment.targets[0].id == owner.id
                    ):
                        continue
                if parent in loops and parent.iter is use:
                    continue
                self.fail(
                    use
                )  # collection alias/mutation/opaque consumer is unsupported
            found.add(value)
        return found

    def validate_mapping_owner_bindings(
        self, node: ast.AST, owner: ast.Name, key: ast.AST, prepared_rows: set[ast.AST]
    ) -> None:
        """Reject bindings outside direct assignments or proven row preparation.

        A prior literal initializer must not hide a loop/unpacked/opaque binding
        that changes which mapping a keyed source read actually consumes.
        """
        prepared_loops = {
            loop
            for value in prepared_rows
            for loop in self.scope_nodes(node)
            if isinstance(loop, ast.For)
            and isinstance(loop.target, ast.Name)
            and loop.target.id == owner.id
            and isinstance(loop.iter, ast.Name)
            and loop.iter.id == value.value.id
            and self.availability_before(loop, value) is _SourceAvailability.AVAILABLE
        }
        for item in self.scope_nodes(node):
            if self.availability_before(item, node) is _SourceAvailability.FUTURE:
                continue
            if (
                isinstance(item, ast.Subscript)
                and isinstance(item.ctx, (ast.Store, ast.Del))
                and isinstance(item.value, ast.Name)
                and item.value.id == owner.id
            ):
                if (
                    isinstance(item.slice, ast.Constant)
                    and isinstance(key, ast.Constant)
                    and item.slice.value != key.value
                ):
                    continue
                parent = self.parents[item]
                if not isinstance(parent, ast.Assign):
                    # field_writes interprets direct assignments only. Loop,
                    # context, unpacked and deleted targets must not disappear.
                    self.fail(parent)
            if (
                isinstance(item, ast.Name)
                and item.id == owner.id
                and isinstance(item.ctx, (ast.Store, ast.Del))
            ):
                parent = self.parents[item]
                if parent in prepared_loops:
                    continue
                if isinstance(parent, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                    # Only direct name targets are interpreted above. A nested
                    # unpacking target has a Tuple/List/Starred parent instead.
                    continue
                self.fail(parent)
            if isinstance(item, ast.arg) and item.arg == owner.id:
                self.fail(item)
            if isinstance(item, ast.alias):
                bound = item.asname or item.name.split(".")[0]
                if bound == owner.id or item.name == "*":
                    self.fail(item)
            if isinstance(
                item,
                (
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.ClassDef,
                    ast.ExceptHandler,
                    ast.MatchAs,
                    ast.MatchStar,
                ),
            ):
                if item.name == owner.id:
                    self.fail(item)
            if isinstance(item, ast.MatchMapping) and item.rest == owner.id:
                self.fail(item)

    def field_writes(
        self, node: ast.AST, owner: ast.AST, key: ast.AST | None
    ) -> list[ast.AST]:
        found = []
        if not isinstance(owner, ast.Name):
            self.fail(node)
        # Keep generated rows' explicit field-write contract: their non-source
        # shape need not be interpreted. Direct map assignments still cannot hide
        # an initial source, opaque rebinding or whole-container augmentation.
        initial_values = (
            self.bindings(owner, frozenset())
            if key is None
            else self.direct_mapping_bindings(node, owner)
        )
        prepared_rows = (
            self.prepared_row_selections(node, owner) if key is not None else set()
        )
        if key is not None:
            # The get/items path already uses full bindings(), including literal
            # loop owners. This guard closes the newer direct-mapping path only.
            self.validate_mapping_owner_bindings(node, owner, key, prepared_rows)
        for initial in initial_values:
            if initial in prepared_rows:
                continue
            if not isinstance(initial, ast.Dict) or any(
                value is None for value in initial.keys
            ):
                self.fail(initial)
            if key is None:
                found.extend(initial.values)
                continue
            for field, value in zip(initial.keys, initial.values, strict=True):
                if ast.dump(field) == ast.dump(key):
                    found.append(value)
                    continue
                if (
                    isinstance(field, ast.Constant)
                    and isinstance(key, ast.Constant)
                    and field.value != key.value
                ):
                    continue
                self.fail(initial)
        for item in self.scope_nodes(node):
            if (
                isinstance(item, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
                and item.value is not None
                and ast.dump(item.value) == ast.dump(owner)
            ):
                self.fail(item)
            if (
                isinstance(item, ast.Assign)
                and len(item.targets) != 1
                and any(
                    isinstance(target, ast.Name)
                    and isinstance(owner, ast.Name)
                    and target.id == owner.id
                    for target in item.targets
                )
            ):
                self.fail(item)
            if (
                isinstance(item, ast.Call)
                and self.call_name(item) not in {"len", "sorted", "enumerate"}
                and any(
                    ast.dump(arg) == ast.dump(owner) for arg in self.arguments(item)
                )
            ):
                self.fail(item)
            if (
                isinstance(item, ast.Call)
                and isinstance(item.func, ast.Attribute)
                and ast.dump(item.func.value) == ast.dump(owner)
                and item.func.attr not in {"get", "items"}
            ):
                self.fail(item)
            if (
                isinstance(item, (ast.AnnAssign, ast.AugAssign))
                and isinstance(item.target, ast.Subscript)
                and ast.dump(item.target.value) == ast.dump(owner)
            ):
                self.fail(item)
            if not isinstance(item, ast.Assign):
                continue
            for target in item.targets:
                if not isinstance(target, ast.Subscript) or ast.dump(
                    target.value
                ) != ast.dump(owner):
                    continue
                if (
                    key is not None
                    and self.availability_before(item, node)
                    is _SourceAvailability.FUTURE
                ):
                    continue
                if key is not None and ast.dump(target.slice) != ast.dump(key):
                    if (
                        isinstance(target.slice, ast.Constant)
                        and isinstance(key, ast.Constant)
                        and target.slice.value != key.value
                    ):
                        continue
                    self.fail(item)  # different key syntax can still alias the read
                found.append(item.value)
        if not found:
            self.fail(node)
        return found

    def strings(
        self, node: ast.AST, trail: frozenset[ast.AST] = frozenset()
    ) -> set[str]:
        if node in trail:
            # A loop's dictionary memo can feed itself. Only an anchored name
            # elsewhere in that cycle permits collection to succeed.
            return set()
        trail = trail | {node}
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {node.value}
        if isinstance(node, ast.Name):
            return {
                s
                for binding in self.bindings(node, trail)
                for s in self.strings(binding, trail)
            }
        if isinstance(node, ast.IfExp):
            return self.strings(node.body, trail) | self.strings(node.orelse, trail)
        if isinstance(node, ast.JoinedStr):
            prefix = node.values[0] if node.values else None
            if (
                not isinstance(prefix, ast.Constant)
                or not isinstance(prefix.value, str)
                or not prefix.value
            ):
                return self.fail(node)
            return {prefix.value + ("*" if len(node.values) > 1 else "")}
        if isinstance(node, ast.Call) and self.call_name(node) in {
            "_part",
            "_subassembly",
        }:
            self.validate_path_wrapper(node)
            return self.strings(self.argument(node, 0, "name"), trail)
        if isinstance(node, ast.Call) and self.call_name(node) == "part_path":
            return self.strings(self.argument(node, 0, "name"), trail)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
        ):
            values = self.field_writes(node, node.func.value, None)
            defaults = [
                *node.args[1:],
                *(item.value for item in node.keywords if item.arg == "default"),
            ]
            values.extend(
                value
                for value in defaults
                if not isinstance(value, ast.Constant) or value.value is not None
            )
            return {s for value in values for s in self.strings(value, trail)}
        if isinstance(node, ast.Subscript):
            values = self.field_writes(node, node.value, node.slice)
            return {s for value in values for s in self.strings(value, trail)}
        return self.fail(node)

    def validate_path_wrapper(self, call: ast.Call) -> None:
        """Prove the two local path wrappers preserve the supplied stem.

        The existence guard may change without changing source identity; changing
        the path expression/return/parameter requires explicit enumeration work.
        """
        name = self.call_name(call)
        functions = [
            node
            for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == name
        ]
        if len(functions) != 1:
            self.fail(call)
        function = functions[0]
        if len(function.args.args) != 1 or function.args.args[0].arg != "name":
            self.fail(function)
        extension = "SLDPRT" if name == "_part" else "SLDASM"
        expected = ast.parse(
            f'path = (OUT_{extension} / f"{{name}}.{extension}").resolve()'
        ).body[0]
        assignments = [
            node
            for node in ast.walk(function)
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign))
        ]
        returns = [node for node in ast.walk(function) if isinstance(node, ast.Return)]
        if len(assignments) != 1 or ast.dump(assignments[0]) != ast.dump(expected):
            self.fail(function)
        if len(returns) != 1 or ast.dump(returns[0]) != ast.dump(
            ast.parse("return str(path)").body[0]
        ):
            self.fail(function)

    def collect(self) -> frozenset[str]:
        expressions = []
        source_calls = {
            "place_component",
            "place_components_batch",
            "InsertComponentParameters",
        }
        for node in ast.walk(self.tree):
            name = node.id if isinstance(node, ast.Name) else getattr(node, "attr", "")
            if self.aliases.get(name, name) not in source_calls or not isinstance(
                getattr(node, "ctx", None), ast.Load
            ):
                continue
            parent = self.parents.get(node)
            if not isinstance(parent, ast.Call) or parent.func is not node:
                self.fail(node)  # do not lose indirect callable aliases
        for call in ast.walk(self.tree):
            if not isinstance(call, ast.Call):
                continue
            name = self.call_name(call)
            if name == "place_component":
                expressions.append(self.argument(call, 1, "part"))
            if name == "InsertComponentParameters":
                expressions.append(self.argument(call, 0, "file_path"))
            if name == "insert_component":
                parameters = self.argument(call, 0, "parameters")
                if (
                    not isinstance(parameters, ast.Call)
                    or self.call_name(parameters) != "InsertComponentParameters"
                ):
                    self.fail(call)
            if name != "place_components_batch":
                continue
            manifest = self.argument(call, 1, "specs")
            if isinstance(manifest, ast.Name):
                for item in self.scope_nodes(manifest):
                    if (
                        isinstance(item, ast.For)
                        and isinstance(item.iter, ast.Name)
                        and item.iter.id == manifest.id
                        and isinstance(item.target, ast.Name)
                    ):
                        self.validate_row_uses(item)
            for item in self.items(manifest, frozenset()):
                if not isinstance(item, ast.Dict) or any(
                    key is None for key in item.keys
                ):
                    self.fail(item)
                fields = [
                    value
                    for key, value in zip(item.keys, item.values, strict=True)
                    if isinstance(key, ast.Constant) and key.value == "part"
                ]
                if len(fields) != 1:
                    self.fail(item)
                expressions.extend(fields)
        names = set()
        for expression in expressions:
            resolved = self.strings(expression)
            if not resolved:
                self.fail(expression)
            names.update(resolved)
        return frozenset(names)


def references_of(asm_stem: str) -> list[str]:
    """Part + sub-assembly stems this assembly's build script references.

    These are the prerequisite artefacts (the DAG edges): each output sub
    (summing/magnifier/pen/paper_drive/measuring_stick) references its leaf
    parts; ``harmonic_analyzer`` references eight sub-assemblies: the seven in
    build_ha_harmonic_analyzer_assembly.SUBASSEMBLIES plus ``ms_measuring_stick``,
    inserted separately at its derived parked pose. doit turns each into a
    ``file_dep`` on the referenced ``.SLDPRT``/sub-``.SLDASM`` target, so order
    and the refresh/full decision fall out of the graph.
    """
    candidates = part_stems() + [a for a in ASSEMBLY_ORDER if a != asm_stem]
    by_name = {stem.replace("_", "-"): stem for stem in candidates}
    found = set()
    source = script_for(asm_stem).read_text(encoding="utf-8")
    for name in _assembly_source_names(source):
        name = name.replace("\\", "/").rsplit("/", 1)[-1]
        name = re.sub(r"\.(?:SLDPRT|SLDASM)$", "", name, flags=re.IGNORECASE)
        if name in by_name:
            found.add(by_name[name])
            continue
        if name.endswith("*"):
            prefix = name[:-1]
            matches = {
                stem for dashed, stem in by_name.items() if dashed.startswith(prefix)
            }
            # In-script variants inherit the longest existing producer family,
            # not the shorter 'channel' assembly prefix.
            parents = [dashed for dashed in by_name if prefix.startswith(dashed + "-")]
            if parents:
                matches.add(by_name[max(parents, key=len)])
            if matches:
                found.update(matches)
                continue
        raise ValueError(
            f"Unresolved assembly source {name!r} in {script_for(asm_stem)}"
        )
    return [stem for stem in candidates if stem in found]


# Observation-only and seat-teardown modules no recipe folds in: an edit to one
# re-keys nothing. Each is imported by tracked code (``_session`` imports
# ``_seat_forensics`` and ``_seat_session``) but can never change a saved
# artefact, which ``check:inert`` (test_recipe_inert.py) and ``check:partiso``
# (test_part_isolation.py) enforce (pinned call sites, no COM mutator before a
# save, never reachable from a part recipe) and derive their scope from this
# constant. See AGENTS.md, "Recipe-inert modules".
RECIPE_INERT_MODULES = frozenset({"_seat_forensics.py", "_seat_session.py"})

# Shared import-closure exclusions for recipes and other cache-keyed leaves.
# Keep the stricter check:inert proof scope in RECIPE_INERT_MODULES above.
RECIPE_SKIP_MODULES = frozenset({
    "_buildgraph.py",
    "_extract.py",
    "_rewrite_imports.py",
    "_telemetry.py",
    "_watchdog.py",
    *RECIPE_INERT_MODULES,
})


def _is_reparse_entry(entry: os.DirEntry[str]) -> bool:
    """True when ``entry`` is a symlink or (on Windows) any reparse point/junction."""
    try:
        if entry.is_symlink():
            return True
    except OSError:
        return True
    if os.name == "nt":
        try:
            attrs = entry.stat(follow_symlinks=False).st_file_attributes
        except OSError:
            return True
        return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def _entry_is_dir(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_dir(follow_symlinks=True)
    except OSError:
        return False


def _entry_is_file(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_file(follow_symlinks=True)
    except OSError:
        return False


def _dir_identity(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_dev, st.st_ino) if st.st_ino else None


def _scandir_files(
    root: Path,
    suffix: str,
    *,
    recursive: bool = True,
    skip_dirs: frozenset[str] = frozenset(),
    require_init: bool = False,
) -> list[tuple[Path, Path]]:
    """Enumerate files ending with ``suffix`` under ``root`` via ``os.scandir``.

    Returns sorted ``(lexical_path, resolved_path)`` pairs. Matches
    ``Path.rglob``'s default ``recurse_symlinks=False`` by never descending into
    symlinked or junction directories, and tracks visited directories as a
    defense-in-depth cycle guard. For non-reparse entries under an
    already-resolved directory, ``resolved_dir / entry.name`` carries the exact
    on-disk casing with zero extra ``_getfinalpathname`` syscalls; symlinked or
    reparse file entries fall back to :func:`_resolved`. When ``Path.resolve``
    is monkeypatched, always delegates to ``path.resolve``.
    """
    use_fast = Path.resolve is _ORIG_PATH_RESOLVE
    resolved_root = _resolved(root)
    if use_fast and root.is_absolute():
        _RESOLVED_PATHS[str(root)] = resolved_root
    results: list[tuple[Path, Path]] = []
    visited_paths: set[Path] = {resolved_root}
    visited_inodes: set[tuple[int, int]] = set()
    root_id = _dir_identity(resolved_root)
    if root_id is not None:
        visited_inodes.add(root_id)

    def walk(lexical_dir: Path, resolved_dir: Path, is_root: bool) -> None:
        try:
            with os.scandir(lexical_dir) as it:
                entries = list(it)
        except OSError:
            return
        if not is_root and require_init:
            if not any(
                e.name == "__init__.py" and _entry_is_file(e)
                for e in entries
            ):
                return
        for entry in entries:
            name = entry.name
            lexical_child = lexical_dir / name
            reparse = _is_reparse_entry(entry)
            if _entry_is_dir(entry):
                if reparse or not recursive or name in skip_dirs:
                    continue
                if use_fast:
                    resolved_child = resolved_dir / name
                    if lexical_child.is_absolute():
                        _RESOLVED_PATHS[str(lexical_child)] = resolved_child
                else:
                    resolved_child = _resolved(lexical_child)
                if resolved_child in visited_paths:
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                    child_id = (st.st_dev, st.st_ino) if st.st_ino else None
                except OSError:
                    child_id = None
                if child_id is not None:
                    if child_id in visited_inodes:
                        continue
                    visited_inodes.add(child_id)
                visited_paths.add(resolved_child)
                walk(lexical_child, resolved_child, False)
                continue
            if not name.endswith(suffix):
                continue
            if use_fast and not reparse:
                resolved_child = resolved_dir / name
                if lexical_child.is_absolute():
                    _RESOLVED_PATHS[str(lexical_child)] = resolved_child
            else:
                resolved_child = _resolved(lexical_child)
            results.append((lexical_child, resolved_child))

    walk(root, resolved_root, True)
    results.sort(key=lambda pair: pair[0])
    return results


@functools.lru_cache(maxsize=1)
def _local_modules() -> dict[str, Path]:
    """Every local importable module a build script may pull in transitively,
    keyed by its dotted module path.

    This includes top-level modules (the ``_*.py`` helpers, sibling
    ``build_*.py`` scripts, and ordinary siblings) plus modules recursively
    contained in real Python packages below :data:`SCRIPTS_DIR`.  A package's
    ``__init__.py`` is keyed by the package name itself, while its children use
    names such as ``diagnostics.diag_mcmaster_fillister``.  Directories without
    ``__init__.py`` are not searched as namespace packages, and ``tests`` and
    ``__pycache__`` trees are never build inputs.

    A part/assembly can reuse another module -- e.g.
    ``build_channel_spring_installed`` imports ``build_channel_spring.build_spring``,
    or ``build_pen_assembly`` imports ``pen_driver.install`` -- so the closure must
    follow those edges, or an edit to that reused module (or the config IT reads)
    would leave the dependent target reported up to date (codex review). Following
    ALL local modules (not just ``_*``/``build_*``) closes config and recipe
    under-invalidation.

    Excludes the build-GRAPH tooling (``_buildgraph`` + one-shot extraction
    scripts) and the test modules, which are never a geometry input. Standalone CLI
    tools (verify/cut_release/...) stay in the map but are harmless: they are never
    imported by a build script, so ``_direct_local_imports`` never selects them.

    ``_telemetry`` is excluded too: ``_check`` and other focused helpers import it,
    so leaving it in would pull it into their ``file_dep`` + artefact-cache key, and a
    logging-only edit would then invalidate affected remote-cache entries and force
    those SolidWorks leaves to rebuild. Telemetry output can never change saved CAD bytes,
    so dropping it cannot under-invalidate (the one cardinal sin here) -- it only
    stops a spurious over-rebuild. ``_watchdog`` is excluded for the same reason:
    imported by ``_session``, it only ever aborts-or-logs (crash/idle/hung
    detection) -- a build it kills produces NO artefact at all, so its content can
    never change saved CAD bytes either (codex #344).

    :data:`RECIPE_INERT_MODULES` are excluded on the same argument, but theirs is
    ENFORCED rather than argued: ``check:inert`` proves each one is reached only
    from pinned call sites and runs no COM mutator that could land in a saved
    artefact.
    """
    out: dict[str, Path] = {}
    for path, _resolved_path in _scandir_files(
        SCRIPTS_DIR,
        ".py",
        recursive=True,
        skip_dirs=frozenset({"tests", "__pycache__"}),
        require_init=True,
    ):
        if path.name in RECIPE_SKIP_MODULES or path.name.startswith("test_"):
            continue
        relative = path.relative_to(SCRIPTS_DIR)
        module_parts = (
            relative.parent.parts
            if path.name == "__init__.py"
            else relative.with_suffix("").parts
        )
        if module_parts:
            # Keep the lexical path instead of path.resolve(). Callers resolve
            # at point of use; resolving here would freeze symlink targets and
            # rewrite Path.name, breaking the __init__.py check in
            # _direct_local_imports and dropping package initializers.
            out[".".join(module_parts)] = path
    return out


@functools.lru_cache(maxsize=None)
def _module_by_path() -> dict[Path, str]:
    """Reverse of :func:`_local_modules`, keyed by resolved path."""
    return {_resolved(path): name for name, path in _local_modules().items()}


# --- Machine-wide syntax-fact cache ---------------------------------------------
# Graph loads parse each local module up to three times (~1400 parses per load).
# Facts depend only on source text, so we cache them across processes keyed by
# the text SHA-256 in a store file named by this analyzer's SHA-256. Stored
# outside the checkout (farm workspaces run clean -ffdx) and best-effort;
# HARMONIC_BUILDGRAPH_CACHE overrides the directory or disables it ("off").
_FACTS_ENV = "HARMONIC_BUILDGRAPH_CACHE"
# Beyond this many entries a save trims the oldest entries while keeping every
# entry used by this process, so a long-lived store sheds old source versions
# without a single-leaf worker wiping the shared host store (~6-7k entries per
# commit across all fact namespaces; 30k gives ~4-5 commits of headroom).
_FACTS_MAX_ENTRIES = 30_000
# Bump when the encoded shape of a stored fact changes without _buildgraph.py
# itself changing.
_FACTS_SCHEMA = 1
_THIS_FILE = Path(__file__).resolve()


@functools.lru_cache(maxsize=None)
def _file_version_tag(path: Path) -> str:
    """Short content hash of an external analyzer source file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


class _BuiltinsOnly(pickle.Unpickler):
    """The store holds builtin containers of strings only; refuse anything else."""

    _ALLOWED = frozenset({"frozenset", "set", "tuple", "list", "dict", "str"})

    def find_class(self, module: str, name: str):
        if module == "builtins" and name in self._ALLOWED:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"refused {module}.{name}")


class _FactStore:
    def __init__(self) -> None:
        self._entries: dict[bytes, object] | None = None
        self._used: dict[bytes, object] = {}
        self._dirty = False
        self._path: Path | None = None

    def _location(self) -> Path | None:
        """The store file, or None when disabled or when no home can be named.

        A farm leaf runs under a filtered environment; a missing
        ``LOCALAPPDATA`` and home (``Path.home()`` raises ``RuntimeError``)
        disables the store rather than failing the graph load.
        """
        try:
            setting = os.environ.get(_FACTS_ENV, "")
            if setting.lower() in {"off", "0", "false", "no"}:
                return None
            base = (
                Path(setting)
                if setting
                else Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
                / "harmonic-analyzer"
                / "buildgraph"
            )
            analyzer = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
        except Exception:  # noqa: BLE001 - the store is an optimisation only
            return None
        # The interpreter matters too: ``ast`` output differs across versions
        # and implementations (cache_tag is e.g. ``cpython-314``).
        interpreter = sys.implementation.cache_tag or (
            f"{sys.implementation.name}-{sys.version_info[0]}{sys.version_info[1]}"
        )
        return base / (
            f"syntax-facts-v{_FACTS_SCHEMA}-{analyzer}-{interpreter}.pickle"
        )

    def _read(self, path: Path) -> dict[bytes, object]:
        try:
            with path.open("rb") as handle:
                entries = _BuiltinsOnly(io.BytesIO(handle.read())).load()
        except Exception:  # noqa: BLE001 - unreadable, corrupt or foreign: empty
            return {}
        return entries if isinstance(entries, dict) else {}

    def _load(self) -> dict[bytes, object]:
        if self._entries is None:
            self._path = self._location()
            self._entries = {} if self._path is None else self._read(self._path)
        return self._entries

    def get(self, key: bytes) -> tuple[bool, object]:
        entries = self._load()
        if key not in entries:
            return False, None
        self._used[key] = entries[key]
        return True, entries[key]

    def put(self, key: bytes, value: object) -> None:
        self._load()[key] = value
        self._used[key] = value
        if self._path is not None and not self._dirty:
            self._dirty = True
            atexit.register(self.save)

    def save(self) -> None:
        if not self._dirty or self._path is None:
            return
        self._dirty = False
        # Merge with whatever a concurrent process saved since we loaded: every
        # entry is content-addressed, so any union of them is still correct.
        # Move entries touched by this process to the tail so capacity trimming
        # sheds the oldest unused entries instead of wiping the shared store.
        merged = {**self._read(self._path), **(self._entries or {})}
        for key in self._used:
            merged.pop(key, None)
        merged.update(self._used)
        if len(merged) > _FACTS_MAX_ENTRIES:
            keep = max(len(self._used), _FACTS_MAX_ENTRIES)
            drop = len(merged) - keep
            merged = dict(itertools.islice(merged.items(), drop, None))
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(
                dir=self._path.parent, prefix=".facts-", suffix=".tmp"
            )
            with os.fdopen(fd, "wb") as handle:
                pickle.dump(merged, handle, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(temporary, self._path)
        except Exception:  # noqa: BLE001 - a failed save only costs a re-parse
            with contextlib.suppress(OSError, UnboundLocalError):
                os.unlink(temporary)


_FACTS = _FactStore()


def _persisted_facts(
    name: str,
    encode=lambda value: value,
    decode=lambda raw: raw,
    *,
    version_files: tuple[Path, ...] = (),
    version_salt: str = "",
):
    """Keep a pure ``text -> facts`` function's results in :data:`_FACTS`.

    ``encode`` must reduce the result to builtin containers of strings (the
    store refuses to unpickle anything else) and ``decode`` must rebuild it.
    Exceptions (a ``SyntaxError``) are never stored: the next process re-raises
    them by parsing again.

    Because the pickle filename only hashes ``_buildgraph.py``, any decorated
    function defined outside ``_buildgraph.py`` automatically folds the SHA-256
    of its own source file (plus any extra ``version_files`` / ``version_salt``)
    into the fact key so analyzer edits invalidate stale persisted entries.
    """

    def wrap(function):
        code_file = function.__code__.co_filename
        source_path = (
            Path(code_file).resolve()
            if code_file and not (code_file.startswith("<") and code_file.endswith(">"))
            else None
        )
        watched_files = tuple(
            sorted(
                {
                    *(
                        (source_path,)
                        if source_path is not None and source_path != _THIS_FILE
                        else ()
                    ),
                    *(Path(p).resolve() for p in version_files),
                }
            )
        )
        code_tag = (
            hashlib.sha256(function.__code__.co_code).hexdigest()[:16]
            if source_path is None and not watched_files
            else ""
        )

        @functools.wraps(function)
        def facts(text: str, *extra):
            digest = hashlib.sha256()
            # Sets hash in sorted order (their iteration order is per-process);
            # every other extra is a plain value whose repr is already stable.
            parts = (
                repr(sorted(e)) if isinstance(e, (set, frozenset)) else repr(e)
                for e in extra
            )
            version_parts: list[str] = []
            for path in watched_files:
                try:
                    version_parts.append(f"file:{_file_version_tag(path)}")
                except OSError:
                    fallback = hashlib.sha256(function.__code__.co_code).hexdigest()[:16]
                    version_parts.append(f"code:{fallback}")
            if code_tag:
                version_parts.append(f"code:{code_tag}")
            if version_salt:
                version_parts.append(f"salt:{version_salt}")
            for part in (name, *version_parts, text, *parts):
                digest.update(part.encode("utf-8", "surrogatepass"))
                digest.update(b"\0")
            key = digest.digest()
            found, raw = _FACTS.get(key)
            if found:
                try:
                    return decode(raw)
                except Exception:  # noqa: BLE001 - a malformed entry is a miss
                    pass
            value = function(text, *extra)
            _FACTS.put(key, encode(value))
            return value

        return facts

    return wrap


@functools.lru_cache(maxsize=128)
@_persisted_facts(
    "assembly_source_names",
    encode=lambda names: tuple(sorted(names)),
    decode=frozenset,
)
def _assembly_source_names(source: str) -> frozenset[str]:
    """Reuse syntax by content, never file time or a previously resolved DAG.

    Persisted like the other syntax facts: the bounded enumeration walks each
    assembly script's whole tree (~0.9 s for the eight scripts per graph load).
    An unresolved source raises and is never stored."""
    return _AssemblySources(source).collect()


class _ModuleSyntax(NamedTuple):
    """Syntax facts of ONE source text: what it imports, and what each top-level
    function calls.

    Deliberately holds nothing that depends on WHERE the text came from, so the
    import-closure analysis and the stamping call graph can share a single parse
    (see :func:`_module_syntax`). Aliases are kept verbatim and in source order:
    both consumers replay them into dicts where the last binding wins.
    """

    imports: tuple[tuple[str, str | None], ...]
    from_imports: tuple[
        tuple[int, str | None, tuple[tuple[str, str | None], ...]], ...
    ]
    functions: tuple[tuple[str, frozenset[str], frozenset[tuple[str, str]]], ...]


def _function_call_names(
    node: ast.AST,
) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
    """Within ``node`` (a function or module), the names it calls: bare-name calls
    ``f(...)`` -> ``{"f"}`` and attribute calls ``m.f(...)`` -> ``{("m", "f")}``."""
    simple: set[str] = set()
    attrs: set[tuple[str, str]] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            fn = n.func
            if isinstance(fn, ast.Name):
                simple.add(fn.id)
            elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
                attrs.add((fn.value.id, fn.attr))
    return frozenset(simple), frozenset(attrs)


@functools.lru_cache(maxsize=1024)
@_persisted_facts("module_syntax", encode=tuple, decode=lambda raw: _ModuleSyntax(*raw))
def _module_syntax(text: str) -> _ModuleSyntax:
    """Parse one source CONTENT once, for every syntax consumer of it.

    ``_direct_local_imports`` and the stamping call graph each used to parse the
    same ~570 local modules, and the call graph re-parsed all of them once per
    stamping contract -- three full-repo parses per ``doit`` graph load. They now
    share this one.

    Keyed by CONTENT, never by path or file time: a same-size/same-mtime rewrite
    produces a different key and is re-analyzed, and two files that happen to
    hold identical text share the work. The parsed tree is DROPPED on return --
    retaining every module's AST measured ~195 MB, these facts a few hundred kB
    -- and every path-dependent decision (relative-import anchoring, local-module
    membership, which stamping primitive counts) stays with the caller, so
    identical text in two different packages can still resolve differently.
    """
    tree = ast.parse(text)
    imports: list[tuple[str, str | None]] = []
    from_imports: list[
        tuple[int, str | None, tuple[tuple[str, str | None], ...]]
    ] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend((alias.name, alias.asname) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            from_imports.append(
                (
                    node.level,
                    node.module,
                    tuple((alias.name, alias.asname) for alias in node.names),
                )
            )
    return _ModuleSyntax(
        tuple(imports),
        tuple(from_imports),
        tuple(
            (node.name, *_function_call_names(node))
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ),
    )


@functools.lru_cache(maxsize=None)
def _direct_local_imports(path: Path) -> frozenset[str]:
    """Local dotted module names imported ANYWHERE in ``path``.

    Imports may be top-level or lazy inside a function.  Each import is resolved
    against the local module map only, choosing its most specific local dotted
    prefix: ``import diagnostics.recipe`` and ``from diagnostics.recipe import
    build`` therefore select ``diagnostics.recipe``, not merely
    ``diagnostics``.  Package ``__init__.py`` ancestors are included because
    Python executes them while importing a child.  For ``from package import
    child``, a local ``package.child`` module is included conservatively as well.
    Absolute and package-relative imports are supported; site/external packages
    cannot enter the closure because no filesystem/import-system lookup occurs.
    """
    mods = _local_modules()
    found: set[str] = set()

    def resolve(name: str) -> str | None:
        candidate = name
        while candidate:
            if candidate in mods:
                return candidate
            candidate = candidate.rpartition(".")[0]
        return None

    def add(name: str) -> None:
        module = resolve(name)
        if module is None:
            return
        found.add(module)
        parent = module.rpartition(".")[0]
        while parent:
            package_path = mods.get(parent)
            if package_path is not None and package_path.name == "__init__.py":
                found.add(parent)
            parent = parent.rpartition(".")[0]

    current_module = _module_by_path().get(_resolved(path))
    syntax = _module_syntax(read_source(path))
    for name, _asname in syntax.imports:
        add(name)
    for level, module, names in syntax.from_imports:
        if level == 0:
            base = module
        elif current_module is not None:
            package = (
                current_module.split(".")
                if path.name == "__init__.py"
                else current_module.split(".")[:-1]
            )
            keep = len(package) - level + 1
            if keep < 1:
                continue
            base_parts = package[:keep]
            if module:
                base_parts.extend(module.split("."))
            base = ".".join(base_parts)
        else:
            continue

        if not base:
            continue
        add(base)
        for name, _asname in names:
            if name != "*":
                add(f"{base}.{name}")
    return frozenset(found)


def module_deps_of(script: Path) -> list[str]:
    """Resolved paths of every local Python module ``script`` transitively
    imports -- the exact geometry-input edges for doit's ``file_dep``.

    Local modules include top-level helpers/build recipes and recursively
    discovered package modules.  This replaces the old blanket "every ``_*.py``
    is a dep of every build" rule: a leaf importing only the focused helpers it
    uses no longer rebuilds for unrelated helpers, while dotted imports such as
    ``diagnostics.diag_build_90280A196`` retain their exact recipe chain.
    Following real imports transitively prevents under-invalidation so long as a
    script imports what it uses, which Python enforces at run time.  The BFS is
    cycle-safe.
    """
    return list(_module_closure(_resolved(script)))


_ORIG_PATH_RESOLVE = Path.resolve
_RESOLVED_PATHS: dict[str, Path] = {}


def _resolve_absolute(path: Path) -> Path:
    """Resolve an absolute ``path`` using parent-memoized ``lstat`` fast path.

    For nonexistent targets (e.g. clean ``cad/out`` outputs), checking
    ``os.lstat(resolved_parent / name)`` replaces 4-9 kernel ``_getfinalpathname``
    and ``readlink`` calls with one ``lstat`` while still seeing any newly
    created file, symlink or junction. Falls back to ``path.resolve()`` whenever
    ``Path.resolve`` is monkeypatched, ``..``/8.3/trailing-dot components appear,
    or the path exists on Windows (so NTFS canonical casing is preserved).
    """
    if Path.resolve is not _ORIG_PATH_RESOLVE:
        return path.resolve()
    key = str(path)
    cached = _RESOLVED_PATHS.get(key)
    if cached is not None:
        return cached
    parent_str, name = os.path.split(key)
    if (
        parent_str == key
        or not name
        or ".." in path.parts
        or "~" in name
        or name.endswith((".", " "))
    ):
        resolved = path.resolve()
        _RESOLVED_PATHS[key] = resolved
        return resolved
    resolved_parent = _resolve_absolute(Path(parent_str))
    candidate = resolved_parent / name
    try:
        st = os.lstat(candidate)
    except (FileNotFoundError, NotADirectoryError):
        # Neither exists nor is a symlink/junction: resolved path is exact.
        _RESOLVED_PATHS[key] = candidate
        return candidate
    except OSError:
        resolved = path.resolve()
        _RESOLVED_PATHS[key] = resolved
        return resolved
    is_reparse = stat.S_ISLNK(st.st_mode) or (
        os.name == "nt"
        and bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    )
    if is_reparse or os.name == "nt":
        # Preserve exact NTFS on-disk casing for existing files and follow links.
        resolved = path.resolve()
    else:
        resolved = candidate
    _RESOLVED_PATHS[key] = resolved
    return resolved


def _resolved(path: Path) -> Path:
    """``path.resolve()``, once per ABSOLUTE path per process.

    A doit graph load resolves the same few hundred module and config paths
    ~56k times (every closure re-resolves every member); on Windows each is a
    ``GetFinalPathNameByHandle`` round trip, which measured ~5 s of a ~21 s
    load. Only absolute paths are memoized: the memo key ignores the working
    directory, so a relative path is resolved afresh every time. Dropped by
    :func:`clear_import_caches`.
    """
    if not path.is_absolute():
        return path.resolve()
    return _resolve_absolute(path)


@functools.lru_cache(maxsize=None)
def _module_closure(script: Path) -> tuple[str, ...]:
    """:func:`module_deps_of` for one RESOLVED script, computed once.

    The graph asks for the same closure from several task generators (helper
    deps, config deps, data deps, the check gates). Every input is already
    memoized per process (``_direct_local_imports``), so the closure is too;
    it is dropped with them (:func:`clear_import_caches`).
    """
    mods = _local_modules()
    result: set[str] = set()
    frontier = set(_direct_local_imports(script))
    while frontier:
        mod = frontier.pop()
        if mod in result:
            continue
        result.add(mod)
        frontier |= set(_direct_local_imports(_resolved(mods[mod]))) - result
    return tuple(sorted(str(_resolved(mods[m])) for m in result))


# path -> ((st_mtime_ns, st_size), text) for :func:`read_source`. Only entries
# whose mtime was already settled when read are stored (see ``_RACY_NS``).
_SOURCE_TEXT: dict[Path, tuple[tuple[int, int], str]] = {}

# A file modified within this window of the read is "racily clean": a second
# same-size write inside one file-time tick (~15.6 ms on NTFS, 2 s on FAT)
# leaves (mtime_ns, size) unchanged, so its stamp cannot vouch for the text.
# Such reads are never memoized (git's racy-git rule). The window assumes the
# file clock and this process's clock agree to well under it (a local disk);
# a skewed network filesystem is not a supported checkout location.
_RACY_NS = 2_000_000_000


def is_racy_mtime(mtime_s: float) -> bool:
    """True when an mtime (seconds) is too recent to identify file content."""
    return time.time_ns() - int(mtime_s * 1e9) < _RACY_NS


def is_racy_mtime_ns(mtime_ns: int) -> bool:
    """True when a nanosecond mtime is too recent to identify file content."""
    return time.time_ns() - mtime_ns < _RACY_NS


def read_source(path: Path) -> str:
    """``path``'s UTF-8 text, re-read only when its (mtime_ns, size) moved.

    One doit graph load asks for the same few hundred local sources ~20k times:
    every task's config/data/fastener scan re-reads its whole import closure
    (a part closure is ~30 modules, and ~250 tasks share them). Those reads
    measured ~2.2 s of a ~6 s load on Windows. Unlike the per-path import facts
    this memo validates itself: a caller that edits a source and asks again
    (a test fixture, a long-lived process) must see the new text, because a
    stale DXF literal or config read would leave a real input out of a cache
    key. A stat is a fraction of the read it saves. The stat comes first, so an
    edit landing between it and the read stores the new text under the old
    stamp and is simply re-read next time. A file modified within ``_RACY_NS``
    of the read is returned but not memoized: a same-size rewrite in the same
    file-time tick would otherwise keep its stale text. An ``OSError``
    propagates and is not memoized.
    """
    st = os.stat(path)
    stamp = (st.st_mtime_ns, st.st_size)
    cached = _SOURCE_TEXT.get(path)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    text = path.read_text(encoding="utf-8")
    if time.time_ns() - st.st_mtime_ns < _RACY_NS:
        _SOURCE_TEXT.pop(path, None)
        return text
    _SOURCE_TEXT[path] = (stamp, text)
    return text


_CACHE_CLEAR_HOOKS: list[Callable[[], None]] = []


def _register_cache_clear_hook(hook: Callable[[], None]) -> None:
    """Register a process-cache clearer invoked by :func:`clear_import_caches`."""
    if hook not in _CACHE_CLEAR_HOOKS:
        _CACHE_CLEAR_HOOKS.append(hook)


def clear_import_caches() -> None:
    """Forget every per-process fact about the local module tree: the module map,
    each module's direct imports, the import closures, the resolved paths and the
    source texts.

    The one entry point for "re-read the tree" -- a test that rebuilds its
    fixture sources, or a long-lived process whose checkout moved. The syntax
    facts themselves need no clearing: they are keyed by source content.
    """
    _local_modules.cache_clear()
    _module_by_path.cache_clear()
    _direct_local_imports.cache_clear()
    _module_closure.cache_clear()
    _stamps_in_closure.cache_clear()
    _file_version_tag.cache_clear()
    _RESOLVED_PATHS.clear()
    _SOURCE_TEXT.clear()
    for hook in _CACHE_CLEAR_HOOKS:
        hook()


# --- Syntax digests of recipe sources ---------------------------------------
# Cache keys hash each local module's AST instead of raw bytes so comments,
# whitespace, and formatting do not move keys. Docstrings are dropped unless
# the module references __doc__ (e.g. argparse description=__doc__). Line
# numbers are dropped too, so leaves whose output includes source lines or
# bytes (cam manifest, text-reading check:* gates) also fold dodo._source_text_dep.
# Bumping this constant moves COM leaf keys once without shifting review keys.
SOURCE_DIGEST_SCHEME = "python-ast-1"
_DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


@functools.lru_cache(maxsize=None)
@_persisted_facts("syntax_digest")
def _syntax_digest(text: str) -> str:
    tree = ast.parse(text)
    if "__doc__" not in text:
        for node in tuple(ast.walk(tree)):
            if not isinstance(node, _DOCSTRING_OWNERS) or not node.body:
                continue
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                del node.body[0]
    digest = hashlib.sha256(SOURCE_DIGEST_SCHEME.encode("ascii") + b"\0")
    digest.update(
        ast.dump(tree, include_attributes=False).encode("utf-8", "surrogatepass")
    )
    return digest.hexdigest()


def syntax_digest(path: Path) -> str | None:
    """The digest of a local module's syntax tree, or ``None`` for any other file.

    Local modules (:func:`_local_modules`) are everything a recipe can import.
    Tests, the build-graph tooling and files outside ``cad/scripts`` are not
    recipe code, and a module that does not parse has no tree: each keeps the
    caller's byte digest. A missing file raises ``OSError`` as a byte read
    would.
    """
    if _resolved(path) not in _module_by_path():
        return None
    try:
        return _syntax_digest(read_source(path))
    except (SyntaxError, ValueError, RecursionError):
        return None


@functools.lru_cache(maxsize=None)
def _text_digest(text: str) -> str:
    return hashlib.md5(text.encode("utf-8", "surrogatepass")).hexdigest()


def source_text_digest(path: Path) -> str | None:
    """The digest of a local module's text, or ``None`` for any other file:
    what :func:`syntax_digest` leaves out, for the tasks that read it."""
    if _resolved(path) not in _module_by_path():
        return None
    try:
        return _text_digest(read_source(path))
    except ValueError:
        return None


def _drawing_registry_value(node: ast.AST) -> object:
    """Read one declarative registry value, including approved enum members."""
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "DrawingLayout"
        and node.attr in {"LANDSCAPE", "PORTRAIT"}
    ):
        return node.attr.lower()
    if isinstance(node, ast.Tuple):
        return tuple(_drawing_registry_value(element) for element in node.elts)
    return ast.literal_eval(node)


@functools.lru_cache(maxsize=32)
@_persisted_facts("drawing_registry_source")
def _drawing_registry_source(
    text: str, field_names: tuple[str, ...]
) -> tuple[str, tuple[tuple[object, str], ...]]:
    """Cache immutable source projections, never parsed ASTs or selected values."""
    tree = ast.parse(text)
    declarations = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
        and node.id == "DRAWINGS"
        and isinstance(node.ctx, ast.Store)
    ]
    declaration = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "DRAWINGS"
        ),
        None,
    )
    if len(declarations) != 1 or declaration is None:
        raise ValueError("drawing registry requires one declarative DRAWINGS tuple")
    if not isinstance(declaration.value, ast.Tuple):
        raise ValueError("drawing registry requires a declarative DRAWINGS tuple")
    rows = []
    for row in declaration.value.elts:
        if (
            not isinstance(row, ast.Call)
            or not isinstance(row.func, ast.Name)
            or row.func.id != "DrawingSpec"
            or any(keyword.arg is None for keyword in row.keywords)
            or len(row.args) > len(field_names)
        ):
            raise ValueError("drawing registry rows must be literal DrawingSpec calls")
        try:
            values = {
                name: _drawing_registry_value(value)
                for name, value in zip(field_names, row.args)
            }
            for keyword in row.keywords:
                if keyword.arg in values:
                    raise ValueError("duplicate drawing field")
                values[keyword.arg] = _drawing_registry_value(keyword.value)
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "drawing registry rows must contain only literals or DrawingLayout members"
            ) from exc
        rows.append((values.get("name"), ast.dump(row, include_attributes=False)))
    declaration.value = ast.Tuple(elts=[], ctx=ast.Load())
    return ast.dump(tree, include_attributes=False), tuple(rows)


def drawing_registry_recipe(text: str, spec: object) -> str:
    """Project declarative row data without dropping shared registry semantics.

    Reject executable row expressions rather than silently removing their effects.
    The selected source row also tracks edits before an importing caller reloads
    its dataclass instance. AST locations and source line endings are irrelevant.
    """
    shared, rows = _drawing_registry_source(
        text, tuple(field.name for field in fields(spec))
    )
    selected = [source for name, source in rows if name == getattr(spec, "name")]
    if len(selected) != 1:
        raise ValueError("drawing registry must contain exactly one selected row")
    return json.dumps(
        {
            "shared": shared,
            "selected_source": selected[0],
            "selected_fields": asdict(spec),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


@functools.lru_cache(maxsize=512)
@_persisted_facts("drawing_registry_reads")
def _drawing_registry_reads(text: str) -> frozenset[str] | None:
    """Cache a source's literal row read set; None denotes an unclassified use."""
    nodes = tuple(ast.walk(ast.parse(text)))
    parents = {
        id(child): node for node in nodes for child in ast.iter_child_nodes(node)
    }
    registry_names = {"_drawing_registry", "DRAWINGS", "DRAWINGS_BY_NAME"}
    # The row schema, templates and report paths live in _drawing_types; the
    # row table exports nothing else a consumer may import and still narrow.
    allowed_exports = {"DRAWINGS_BY_NAME"}
    for node in nodes:
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.rsplit(".", 1)[-1] == "_drawing_registry"
        ):
            return None  # string aliases can escape the static import graph
        if isinstance(node, ast.Import):
            if any(
                alias.name.rsplit(".", 1)[-1] == "_drawing_registry"
                for alias in node.names
            ):
                return None
        elif isinstance(node, ast.ImportFrom):
            registry = (
                node.module is not None
                and node.module.rsplit(".", 1)[-1] == "_drawing_registry"
            )
            for alias in node.names:
                if alias.name in {"*", "import_module"} or (
                    node.module == "sys" and alias.name == "modules"
                ):
                    return None
                if registry:
                    if alias.asname is not None or alias.name not in allowed_exports:
                        return None
                elif alias.name in registry_names or alias.asname in registry_names:
                    return None

    rows = set()
    for node in nodes:
        if isinstance(node, ast.Attribute) and (
            node.attr in registry_names or node.attr in {"import_module", "modules"}
        ):
            return None
        if not isinstance(node, ast.Name):
            continue
        if node.id == "vars" and _vars_of_plain_name(
            parents.get(id(node)), node, registry_names
        ):
            # ``vars(module)`` is ``module.__dict__``: no wider than the
            # attribute reads above. Bare ``vars()`` is the caller's namespace.
            continue
        if node.id in {
            "eval",
            "exec",
            "globals",
            "locals",
            "vars",
            "__import__",
            "import_module",
        }:
            return None
        if node.id not in registry_names:
            continue
        parent = parents.get(id(node))
        if node.id == "DRAWINGS_BY_NAME" and (
            isinstance(parent, ast.Subscript)
            and parent.value is node
            and isinstance(parent.ctx, ast.Load)
            and isinstance(parent.slice, ast.Constant)
            and isinstance(parent.slice.value, str)
        ):
            rows.add(parent.slice.value)
            continue
        return None
    return frozenset(rows)


def _vars_of_plain_name(
    call: ast.AST | None, func: ast.Name, registry_names: set[str]
) -> bool:
    """Whether ``func`` is the callee of ``vars(<name>)`` on a non-registry name."""
    return (
        isinstance(call, ast.Call)
        and call.func is func
        and not call.keywords
        and len(call.args) == 1
        and isinstance(call.args[0], ast.Name)
        and call.args[0].id not in registry_names
    )


def drawing_registry_reads_selected(texts: tuple[str, ...], stem: str) -> bool:
    """Whether a complete consumer closure uses only the selected registry row.

    Only the row table's ``DRAWINGS_BY_NAME`` import and literal selected index lookups
    can narrow. Module imports, aliases, re-exports and unclassified uses retain
    the full file; this deliberately does not attempt general Python dataflow.
    """
    for text in texts:
        rows = _drawing_registry_reads(text)
        if rows is None or any(name != stem for name in rows):
            return False
    return True


_CONTRACT_MODULE = "_assembly_contract"
# Everything _assembly_contract exports that reaches a contract file by a
# runtime value (or the whole family): no consumer may bind or call these.
_CONTRACT_DYNAMIC_NAMES = frozenset(
    {_CONTRACT_MODULE, "contract_path", "contract_files", "CONTRACT_DIR"}
)


@functools.lru_cache(maxsize=512)
@_persisted_facts("assembly_contract_reads")
def _assembly_contract_reads(text: str) -> frozenset[str] | None:
    """The dashed stems one source passes to ``assembly_contract("<literal>")``.

    ``None`` denotes an unclassified use: a module import, an alias, a
    re-export, a non-literal stem, a dynamic import or a namespace escape.
    Importing the ``AssemblyContract`` type reads no contract.
    """
    nodes = tuple(ast.walk(ast.parse(text)))
    parents = {
        id(child): node for node in nodes for child in ast.iter_child_nodes(node)
    }
    guarded = {"assembly_contract", *_CONTRACT_DYNAMIC_NAMES}
    for node in nodes:
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.rsplit(".", 1)[-1] == _CONTRACT_MODULE
        ):
            return None  # string aliases can escape the static import graph
        if isinstance(node, ast.Import):
            if any(a.name.rsplit(".", 1)[-1] == _CONTRACT_MODULE for a in node.names):
                return None
        elif isinstance(node, ast.ImportFrom):
            contract = (
                node.module is not None
                and node.module.rsplit(".", 1)[-1] == _CONTRACT_MODULE
            )
            for alias in node.names:
                if alias.name in {"*", "import_module"} or (
                    node.module == "sys" and alias.name == "modules"
                ):
                    return None
                if contract:
                    if alias.asname is not None or alias.name not in {
                        "assembly_contract",
                        "AssemblyContract",
                    }:
                        return None
                elif alias.name in guarded or alias.asname in guarded:
                    return None
    stems = set()
    for node in nodes:
        if isinstance(node, ast.Attribute) and (
            node.attr in guarded or node.attr in {"import_module", "modules"}
        ):
            return None
        if not isinstance(node, ast.Name):
            continue
        if node.id == "vars" and _vars_of_plain_name(
            parents.get(id(node)), node, guarded
        ):
            continue
        if node.id in {
            "eval",
            "exec",
            "globals",
            "locals",
            "vars",
            "__import__",
            "import_module",
        } or node.id in _CONTRACT_DYNAMIC_NAMES:
            return None
        if node.id != "assembly_contract":
            continue
        call = parents.get(id(node))
        if (
            isinstance(call, ast.Call)
            and call.func is node
            and not call.keywords
            and len(call.args) == 1
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            stems.add(call.args[0].value)
            continue
        return None
    return frozenset(stems)


def assembly_contract_reads(script: Path) -> frozenset[str] | None:
    """The assembly contracts ``script``'s whole closure reads, as dashed stems.

    ``None`` when any source in the closure (the accessor module itself
    excepted) uses ``_assembly_contract`` unclassifiably: that consumer keeps
    the whole ``assemblies/*`` family. Like the drawing-registry narrowing,
    this does not attempt general Python dataflow: only literal stems count.
    """
    stems: set[str] = set()
    for source in (_resolved(script), *(Path(p) for p in module_deps_of(script))):
        if _resolved(source) == ASSEMBLY_CONTRACT_PY:
            continue
        reads = _assembly_contract_reads(read_source(source))
        if reads is None:
            return None
        stems |= reads
    return frozenset(stems)


@functools.lru_cache(maxsize=32)
@_persisted_facts("dict_table_source")
def _dict_table_source(
    text: str, table: str
) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Split a module into its shared code and the entries of one dict table.

    The table must be ONE module-level assignment of a dict display with unique
    string-literal keys; anything else raises, so a caller keeps the whole file.
    Entry values may be any expression: each is kept as its own AST dump, and
    every name it references is module code, which stays in the shared part.
    """
    tree = ast.parse(text)
    stores = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id == table and isinstance(node.ctx, ast.Store)
    ]
    declaration = next(
        (
            node
            for node in tree.body
            if isinstance(node, (ast.Assign, ast.AnnAssign))
            and [target for target in (
                node.targets if isinstance(node, ast.Assign) else [node.target]
            ) if isinstance(target, ast.Name) and target.id == table]
        ),
        None,
    )
    if len(stores) != 1 or declaration is None or not isinstance(declaration.value, ast.Dict):
        raise ValueError(f"{table} must be one module-level dict display")
    entries = []
    for key, value in zip(declaration.value.keys, declaration.value.values):
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            raise ValueError(f"{table} keys must be string literals")
        entries.append((key.value, ast.dump(value, include_attributes=False)))
    if len({key for key, _ in entries}) != len(entries):
        raise ValueError(f"{table} has duplicate keys")
    declaration.value = ast.Dict(keys=[], values=[])
    return ast.dump(tree, include_attributes=False), tuple(entries)


def dict_table_entries(text: str, table: str) -> tuple[str, ...]:
    """The keys of a dict table, in source order (raises like ``dict_table_recipe``)."""
    return tuple(key for key, _ in _dict_table_source(text, table)[1])


def dict_table_recipe(text: str, table: str, keys: frozenset[str]) -> str:
    """The recipe of a dict-table module as seen by a consumer of ``keys`` only.

    Shared code (everything but the table's entries) plus the selected entries.
    An entry outside ``keys`` can change without moving this recipe; a selected
    key that is absent is recorded as absent, so adding it moves the recipe too.
    """
    shared, entries = _dict_table_source(text, table)
    by_key = dict(entries)
    return json.dumps(
        {"shared": shared, "entries": {key: by_key.get(key) for key in sorted(keys)}},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


class TableReads(NamedTuple):
    """What one source reads from a dict table through its accessor function."""

    keys: frozenset[str]  # literal (or literal-constant) keys it asks for
    dynamic: bool  # it also calls the accessor with a runtime value


_ESCAPE_NAMES = frozenset({"eval", "exec", "globals", "vars", "__import__"})
_ESCAPE_ATTRIBUTES = frozenset({"import_module", "modules"})


def _escapes_static_reads(node: ast.AST, module: str) -> bool:
    """Whether ``node`` can reach an accessor without a visible call to it:
    ``eval``/``exec``/``globals``/``vars``/``__import__``, an ``import_module``
    or ``sys.modules`` lookup, or a star/``import_module`` import from another
    module. Shared by the accessor classifiers so both stay conservative alike."""
    if isinstance(node, ast.ImportFrom):
        return (
            node.module is None or node.module.rsplit(".", 1)[-1] != module
        ) and any(alias.name in {"*", "import_module"} for alias in node.names)
    if isinstance(node, ast.Attribute):
        return node.attr in _ESCAPE_ATTRIBUTES
    return isinstance(node, ast.Name) and node.id in _ESCAPE_NAMES


@functools.lru_cache(maxsize=512)
@_persisted_facts(
    "table_reads",
    encode=lambda reads: None if reads is None else (reads.keys, reads.dynamic),
    decode=lambda raw: None if raw is None else TableReads(frozenset(raw[0]), bool(raw[1])),
)
def table_reads(
    text: str, module: str, table: str, accessor: str, exports: frozenset[str]
) -> TableReads | None:
    """Classify how ``text`` uses ``module.table``; ``None`` keeps the whole file.

    A source may import only ``accessor`` and the names in ``exports`` from
    ``module`` (no alias, no star, no module import, no string alias), may never
    name ``table``, and may call ``accessor`` with one positional argument. A
    string literal, or a module-level name assigned a string literal exactly
    once, is a literal key; any other argument is a dynamic read. Everything
    else is unclassified. Like the drawing-registry reader this deliberately
    does no general dataflow: a use it cannot prove narrow keeps the file.
    """
    tree = ast.parse(text)
    nodes = tuple(ast.walk(tree))
    constants: dict[str, str] = {}
    stored: dict[str, int] = {}
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            stored[node.id] = stored.get(node.id, 0) + 1
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            constants[node.targets[0].id] = node.value.value
    constants = {name: value for name, value in constants.items() if stored.get(name) == 1}

    accessor_names: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value.rsplit(".", 1)[-1] == module:
                return None  # a string alias can escape the static import graph
        elif isinstance(node, ast.Import):
            if any(alias.name.rsplit(".", 1)[-1] == module for alias in node.names):
                return None
        elif isinstance(node, ast.ImportFrom):
            if node.module is None or node.module.rsplit(".", 1)[-1] != module:
                if _escapes_static_reads(node, module):
                    return None
                continue
            for alias in node.names:
                if alias.asname is not None:
                    return None
                if alias.name == accessor:
                    accessor_names.add(alias.name)
                elif alias.name not in exports:
                    return None
        elif isinstance(node, ast.Attribute) and node.attr == table:
            return None
        elif isinstance(node, ast.Name) and node.id == table:
            return None
        elif _escapes_static_reads(node, module):
            return None

    keys: set[str] = set()
    dynamic = False
    calls = {
        id(node.func): node
        for node in nodes
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in accessor_names
    }
    for node in nodes:
        if not (isinstance(node, ast.Name) and node.id in accessor_names):
            continue
        if isinstance(node.ctx, ast.Store):
            return None
        call = calls.get(id(node))
        if call is None or len(call.args) != 1 or call.keywords:
            return None  # passed around, re-exported or called unusually
        argument = call.args[0]
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            keys.add(argument.value)
        elif isinstance(argument, ast.Name) and argument.id in constants:
            keys.add(constants[argument.id])
        else:
            dynamic = True
    return TableReads(frozenset(keys), dynamic)


FASTENER_TABLE = ("_fastener_catalog", "FASTENERS", "fastener", frozenset({"PurchasedFastenerSpec"}))


def fastener_rows_selected(
    texts: tuple[str, ...], own_row: str | None, rows: frozenset[str]
) -> frozenset[str] | None:
    """The catalog rows a complete consumer closure can read, or ``None`` (whole file).

    Literal reads name their rows. A dynamic read (``fastener(part_name)`` in a
    shared helper) is attributed to the task's own row when it has one (a
    catalogued part, or the drawing of one). ``fastener`` enforces the result at
    run time against ``HARMONIC_FASTENER_ROWS``: a dynamic read of any row outside
    the set -- including by a task with no own row -- fails the build instead of
    reusing an artefact keyed without that row.
    """
    selected: set[str] = set()
    for text in texts:
        reads = table_reads(text, *FASTENER_TABLE)
        if reads is None:
            return None
        selected |= reads.keys
        if reads.dynamic and own_row in rows:
            selected.add(own_row)
    return frozenset(selected)


def data_deps_of_sources(sources: list[Path] | set[Path] | tuple[Path, ...]) -> list[str]:
    """Resolved vendored DXF/DWG paths referenced by ``sources`` (scanned once each)."""
    found: set[str] = set()
    for src in sources:
        try:
            text = read_source(src)
        except OSError:
            continue
        for literal in _data_literals(text):
            candidate = REFERENCES_DIR / Path(literal).name
            found.add(str(_resolved(candidate)))
    return sorted(found)


def data_deps_of(script: Path) -> list[str]:
    """Resolved paths of every vendored DXF/DWG artefact ``script`` (or a helper
    it imports) references by filename -- the run-time-imported input edges doit
    must treat as ``file_dep`` (and fold into the remote-cache key).

    ``module_deps_of`` only follows Python imports; a build that imports a data
    file (``build_fr_nameplate`` -> ``cad/references/fr-nameplate-field.dxf`` via
    ``adapter.import_dxf_dwg``) has no import edge to it, so an edit to the DXF
    would otherwise not rebuild the part. This scans the script's transitive
    module closure source for quoted ``*.dxf``/``*.dwg`` literals and resolves
    each basename under ``cad/references``.

    A named artefact is listed **whether or not it currently exists on disk**: a
    referenced input that is accidentally deleted or renamed after a build is a
    MISSING runtime dependency, and keeping it in ``file_dep`` makes doit/the
    build fail loud on it rather than silently report the stale ``.SLDPRT`` up to
    date. It is CONSERVATIVE (can over- but never under-invalidate): only files
    named by a literal in the script's own import closure are ever listed.
    """
    sources = [_resolved(script), *(Path(p) for p in module_deps_of(script))]
    return data_deps_of_sources(sources)


@functools.lru_cache(maxsize=1024)
def _data_literals(text: str) -> tuple[str, ...]:
    """The quoted DXF/DWG names in one source CONTENT (every task re-scans its
    whole closure, so the ~600 shared helpers are scanned once, not ~1600 times)."""
    return tuple(_DATA_LITERAL_RE.findall(text))


# --- Per-script config read-set ---------------------------------------------
# Maps each build script to only the cad/config YAML files it reads, avoiding
# full rebuilds on unrelated config edits (like active_count or dimensions.yaml).
# Machine, part-registry, and tolerance configs are split per concern (_config.py
# re-aggregates them). config_files_of returns concrete paths or wildcard tokens
# ("machine/*", "tolerances/*", "parts/*", "assemblies/*", or "**" fallback);
# dodo._config_deps narrows "parts/*" and "assemblies/*" to each task's own files.

# Accessors reading a fixed file (kept in sync with _config.py by
# test_config_accessor_coverage). Note active_count reads machine/channels.yaml,
# distinct from top-level channels.yaml.
_FIXED_ACCESSOR_TOKENS: dict[str, frozenset[str]] = {
    "channels": frozenset({"channels.yaml"}),
    "cone_teeth": frozenset({"channels.yaml"}),
    "amplitudes": frozenset({"channels.yaml"}),
    "poses": frozenset({"poses.yaml"}),
    "active_count": frozenset({"machine/channels.yaml"}),
    "active_channels": frozenset({"channels.yaml", "machine/channels.yaml"}),
    "release_revision": frozenset({"release.yaml"}),
    "title_block": frozenset({"title_block.yaml"}),
    "materials": frozenset({"materials.yaml"}),
    "palette": frozenset({"materials.yaml"}),
}
# Accessors whose file(s) come from their first positional argument:
#   machine(<subsystem>, ...) -> machine/<subsystem>.yaml   (dynamic -> machine/*)
#   parts(<dashed-name>)      -> parts/<name>.yaml+_defaults (dynamic -> parts/*)
#   fit(<group>, ...)         -> tolerances/<group>.yaml    (dynamic -> tolerances/*)
#   provenance/_doc(<doc>)    -> that doc's file family     (dynamic -> "**")
_FAMILY_ACCESSORS: frozenset[str] = frozenset(
    {"machine", "parts", "fit", "provenance", "_doc"}
)


class _UnknownConfigUse(Exception):
    """A ``_config`` usage we cannot statically classify -> fall back to the whole
    config (never under-invalidate)."""


@functools.lru_cache(maxsize=1)
def _top_level_docs() -> frozenset[str]:
    """Single-file config doc stems (channels, materials, dimensions)."""
    return frozenset(p.stem for p in CONFIG_DIR.glob("*.yaml"))


@functools.lru_cache(maxsize=1)
def _machine_subsystems() -> frozenset[str]:
    """Machine subsystem stems (``machine/<sub>.yaml`` minus the units _base)."""
    d = CONFIG_DIR / "machine"
    return (
        frozenset(p.stem for p in d.glob("*.yaml") if p.stem != "_base")
        if d.is_dir()
        else frozenset()
    )


@functools.lru_cache(maxsize=1)
def _part_registry_names() -> frozenset[str]:
    """Per-part registry stems (``parts/<dashed-name>.yaml`` minus _defaults)."""
    d = CONFIG_DIR / "parts"
    return (
        frozenset(p.stem for p in d.glob("*.yaml") if p.stem != "_defaults")
        if d.is_dir()
        else frozenset()
    )


@functools.lru_cache(maxsize=1)
def _tolerance_groups() -> frozenset[str]:
    """Fit-group stems (``tolerances/<group>.yaml`` minus the units _base)."""
    d = CONFIG_DIR / "tolerances"
    return (
        frozenset(p.stem for p in d.glob("*.yaml") if p.stem != "_base")
        if d.is_dir()
        else frozenset()
    )


def _doc_family_tokens(doc: str) -> frozenset[str] | None:
    """The token(s) covering a whole doc by name (for provenance/_doc): the split
    docs map to their family glob, single-file docs to their file. None = unknown
    doc name."""
    if doc == "machine":
        return frozenset({"machine/*"})
    if doc == "parts":
        return frozenset({"parts/*"})
    if doc == "tolerances":
        return frozenset({"tolerances/*"})
    if doc in _top_level_docs():
        return frozenset({f"{doc}.yaml"})
    return None


def _family_tokens(accessor: str, arg: str | None) -> frozenset[str]:
    """Resolve a family accessor at one call site. ``arg`` is the literal first-arg
    string, or None when there is no positional arg OR it is non-literal."""
    if accessor == "fit":
        if arg in _tolerance_groups():
            return frozenset({f"tolerances/{arg}.yaml"})
        return frozenset({"tolerances/*"})
    if accessor == "machine":
        if arg is None:
            return frozenset({"machine/*"})  # dynamic subsystem -> whole family
        if arg in _machine_subsystems():
            return frozenset({f"machine/{arg}.yaml"})
        raise _UnknownConfigUse  # unknown subsystem
    if accessor == "parts":
        if arg is None:
            return frozenset({"parts/*"})  # dynamic part name (_part_properties)
        if arg in _part_registry_names():
            return frozenset({f"parts/{arg}.yaml", "parts/_defaults.yaml"})
        raise _UnknownConfigUse  # unknown registry row
    # provenance / _doc: a non-literal doc name is unresolvable -> whole config.
    if arg is None:
        raise _UnknownConfigUse
    fam = _doc_family_tokens(arg)
    if fam is None:
        raise _UnknownConfigUse
    return fam


# Config-accessor modules tracked by the read-set analysis (#151).
_CONFIG_MODULES: frozenset[str] = frozenset({"_config"})


def _literal_first_arg(call: ast.Call) -> str | None:
    """The first positional arg of ``call`` if it is a string literal, else None
    (no arg, or a non-literal/dynamic arg)."""
    arg = call.args[0] if call.args else None
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    return None


class _ConfigUse(Enum):
    CALL = "call"
    REFERENCE = "reference"


@functools.lru_cache(maxsize=512)
@_persisted_facts(
    "config_references",
    encode=lambda refs: None
    if refs is None
    else tuple((attr, use.value, argument) for attr, use, argument in refs),
    decode=lambda raw: None
    if raw is None
    else tuple((attr, _ConfigUse(use), argument) for attr, use, argument in raw),
)
def _config_references_in_text(
    text: str, config_modules: frozenset[str]
) -> tuple[tuple[str, _ConfigUse, str | None], ...] | None:
    """Extract immutable syntax facts once per source content, not per consumer.

    Shared helpers occur in many task closures. Repeating their AST walks made
    config analysis dominate task loading. Do not cache resolved config tokens
    here: family membership and accessor mappings are evaluated by the caller.
    None denotes an unclassifiable import or escaped module reference, never
    an empty read set.
    """
    nodes = tuple(ast.walk(ast.parse(text)))
    aliases = set(config_modules)
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and node.module in config_modules:
            return None
        if isinstance(node, ast.Import):
            aliases.update(
                alias.asname
                for alias in node.names
                if alias.name in config_modules and alias.asname
            )
    calls: dict[int, str | None] = {}
    for node in nodes:
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in aliases
        ):
            calls[id(node.func)] = _literal_first_arg(node)
    attribute_receivers = {
        id(node.value) for node in nodes if isinstance(node, ast.Attribute)
    }
    references = []
    for node in nodes:
        if (
            isinstance(node, ast.Name)
            and node.id in aliases
            and id(node) not in attribute_receivers
        ):
            return None  # passing/aliasing the module can hide arbitrary reads
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in aliases
        ):
            use = _ConfigUse.CALL if id(node) in calls else _ConfigUse.REFERENCE
            references.append((node.attr, use, calls.get(id(node))))
    return tuple(references)


def _config_tokens_in_source(path: Path) -> frozenset[str]:
    """Resolve ONE source's config reads; reject every unclassified use.

    Only syntax is reused across contents; the text comes from :func:`read_source`,
    which re-reads a source whose (mtime_ns, size) moved, and
    accessor/family resolution is not memoized by this function.
    """
    references = _config_references_in_text(read_source(path), _CONFIG_MODULES)
    if references is None:
        raise _UnknownConfigUse
    tokens: set[str] = set()
    for attr, use, argument in references:
        if attr == "fit" and use is _ConfigUse.REFERENCE:
            tokens.add("tolerances/*")
            continue
        if attr in _FIXED_ACCESSOR_TOKENS:
            tokens |= _FIXED_ACCESSOR_TOKENS[attr]
            continue
        if attr in _FAMILY_ACCESSORS and use is _ConfigUse.CALL:
            tokens |= _family_tokens(attr, argument)
            continue
        raise _UnknownConfigUse
    return frozenset(tokens)


def config_files_of_sources(
    sources: list[Path] | set[Path] | tuple[Path, ...],
) -> frozenset[str]:
    """Config file TOKENS read across an explicit deduplicated set of resolved sources.

    Identical to unioning :func:`config_files_of` across every source's closure
    when ``sources`` is already closed under :func:`module_deps_of`, while
    scanning each shared helper only once.
    """
    tokens: set[str] = set()
    saw_contract = False
    for src in sources:
        if src == ASSEMBLY_CONTRACT_PY:
            saw_contract = True
        try:
            tokens |= _config_tokens_in_source(src)
        except (_UnknownConfigUse, SyntaxError, OSError):
            return frozenset({"**"})  # conservative: the whole config
    if saw_contract:
        tokens.add(ASSEMBLY_CONTRACTS_TOKEN)
    return frozenset(tokens)


@functools.lru_cache(maxsize=None)
def config_files_of(script: Path) -> frozenset[str]:
    """Config file TOKENS a build script reads, across its transitive import
    closure (see the module comment for the token vocabulary).

    The conservative complement of ``module_deps_of``: scans the script plus every
    local module it imports for ``_config`` accessor calls and unions the tokens
    they read. Returns ``frozenset({"**"})`` if any source uses ``_config``
    unclassifiably or fails to parse -- so doit over-rebuilds rather than ever
    skipping a real change.

    Runtime-loaded requirement declarations are deliberately not discovered here:
    package:features:<stem> callers enumerate only source_paths(stem) and analyze each
    Python source's closure. Full export reads produced bundles instead of these
    declarations. Following every discovered drawing from the generic exporter
    would make one declaration edit invalidate every feature leaf.
    """
    sources = [_resolved(script), *(Path(p) for p in module_deps_of(script))]
    return config_files_of_sources(sources)


# --- Token -> concrete file expansion helpers (pure; dodo.py adds per-task
# narrowing of the "parts/*" token).
def all_config_files() -> list[str]:
    """Every config file (recursive) -- the ``"**"`` whole-config expansion."""
    return sorted(
        str(resolved)
        for _lexical, resolved in _scandir_files(CONFIG_DIR, ".yaml", recursive=True)
    )


def machine_family_files() -> list[str]:
    """Every machine/*.yaml (incl _base) -- the ``"machine/*"`` expansion."""
    d = CONFIG_DIR / "machine"
    return (
        sorted(
            str(resolved)
            for _lexical, resolved in _scandir_files(d, ".yaml", recursive=False)
        )
        if d.is_dir()
        else []
    )


def tolerance_family_files() -> list[str]:
    """Every tolerance group plus units/general base; whole-family expansion."""
    return sorted(
        str(resolved)
        for _lexical, resolved in _scandir_files(
            CONFIG_DIR / "tolerances", ".yaml", recursive=False
        )
    )


def parts_registry_files() -> list[str]:
    """Every parts/*.yaml (incl _defaults) -- the conservative ``"parts/*"``
    expansion (dodo.py narrows this per task)."""
    d = CONFIG_DIR / "parts"
    return (
        sorted(
            str(resolved)
            for _lexical, resolved in _scandir_files(d, ".yaml", recursive=False)
        )
        if d.is_dir()
        else []
    )


def assembly_contract_file(stem: str) -> str:
    """One assembly's contract (``stem`` dashed or underscored) -- the narrowed
    ``"assemblies/*"`` expansion for that assembly's own tasks. Listed whether
    or not it exists, so a missing contract fails the task loud."""
    dashed = stem.replace("_", "-")
    return str(_resolved(ASSEMBLY_CONTRACT_DIR / f"{dashed}.yaml"))


def interference_module(stem: str) -> str:
    """The dotted name of one assembly's allowed-interference table module
    (``stem`` dashed or underscored): ``_<stem>_interference``, exporting
    ``ALLOWED_PAIRS``. Its builder imports it statically; verify.py and
    refresh_assembly.py resolve their own stem's module through this name."""
    return f"_{stem.replace('-', '_')}_interference"


def interference_contract_file(stem: str) -> str:
    """Resolved path of :func:`interference_module`'s source. Listed whether
    or not it exists, so a missing table fails the task loud."""
    return str(_resolved(SCRIPTS_DIR / f"{interference_module(stem)}.py"))


def assembly_contract_files() -> list[str]:
    """Every assembly contract -- the conservative ``"assemblies/*"``
    expansion for a consumer that is not one assembly's task."""
    d = ASSEMBLY_CONTRACT_DIR
    return (
        sorted(
            str(resolved)
            for _lexical, resolved in _scandir_files(d, ".yaml", recursive=False)
        )
        if d.is_dir()
        else []
    )


def part_row_files(dashed_name: str) -> list[str]:
    """The registry files a single part reads when it stamps its own properties:
    its row + the shared defaults. Empty if the part is unregistered (then
    ``part_properties`` reads neither -- see _part_properties)."""
    row = CONFIG_DIR / "parts" / f"{dashed_name}.yaml"
    if not row.exists():
        return []
    defaults = CONFIG_DIR / "parts" / "_defaults.yaml"
    return sorted({str(_resolved(row)), str(_resolved(defaults))})


# A generic custom-property write says nothing about registry ownership: only
# these calls generate and stamp a registry-owned part.
_PART_STAMP_PRIMITIVES = frozenset({"part_properties", "save_part_and_images"})


def _stamping_modules_for(scope: dict[str, Path]) -> frozenset[str]:
    """Run the function-level stamping fixpoint over ``scope`` (a closed subset
    of :func:`_local_modules`)."""
    local = _local_modules()
    func_calls: dict[
        tuple[str, str], tuple[frozenset[str], frozenset[tuple[str, str]]]
    ] = {}
    imp_name: dict[str, dict[str, tuple[str, str]]] = {}  # stem -> name -> (mod, orig)
    imp_alias: dict[str, dict[str, str]] = {}  # stem -> alias -> mod
    for stem, path in scope.items():
        try:
            syntax = _module_syntax(read_source(path))
        except (OSError, SyntaxError):
            continue
        n2q: dict[str, tuple[str, str]] = {}
        a2m: dict[str, str] = {}
        for level, module, names in syntax.from_imports:
            if level == 0 and module in local:
                for name, asname in names:
                    n2q[asname or name] = (module, name)
        for name, asname in syntax.imports:
            if name in local:
                a2m[asname or name] = name
        imp_name[stem], imp_alias[stem] = n2q, a2m
        for function, simple, attrs in syntax.functions:
            func_calls[(stem, function)] = (simple, attrs)

    # Fixpoint: a function stamps if it calls a primitive, a stamping function in
    # its own module, or an imported name that resolves to a stamping function.
    stamping: set[tuple[str, str]] = set()
    changed = True
    while changed:
        changed = False
        for key, (simple, attrs) in func_calls.items():
            if key in stamping:
                continue
            stem, _ = key
            hit = bool(simple & _PART_STAMP_PRIMITIVES)
            if not hit:
                for s in simple:
                    if (stem, s) in stamping or imp_name[stem].get(s) in stamping:
                        hit = True
                        break
            if not hit:
                for v, attr in attrs:
                    m = imp_alias[stem].get(v)
                    if m and (m, attr) in stamping:
                        hit = True
                        break
            if hit:
                stamping.add(key)
                changed = True
    return frozenset(stem for stem, _ in stamping)


@functools.lru_cache(maxsize=1)
def _stamping_modules() -> frozenset[str]:
    """Module stems that contain a function which TRANSITIVELY calls a part
    stamping primitive -- a whole-program, function-level call graph over every
    local module."""
    return _stamping_modules_for(_local_modules())


@functools.lru_cache(maxsize=None)
def _stamps_in_closure(stem: str) -> bool:
    """True when ``stem`` reaches a stamping primitive within its own local
    import closure (avoiding reading all ~1250 local modules for one assembly)."""
    local = _local_modules()
    path = local.get(stem)
    if path is None:
        return False
    by_path = _module_by_path()
    scope: dict[str, Path] = {stem: path}
    for dep in _module_closure(_resolved(path)):
        mod = by_path.get(Path(dep))
        if mod is not None and mod in local:
            scope[mod] = local[mod]
    return stem in _stamping_modules_for(scope)


def stamps_part_properties(script: Path) -> bool:
    """True when this script generates and stamps a part-registry-owned part.

    No assembly does since the channel's spring variants became configurations
    of their part (#1610). The predicate controls referenced part-row and
    part-template recipe dependencies.
    """
    return _stamps_in_closure(script.stem)


def dependents_of(stem: str) -> list[str]:
    """Assembly stems whose build script references this part/assembly (legacy).

    The inverse of ``references_of``, preserved verbatim from ``build_all.py`` for
    parity (and the ``--rebuild`` shim). Includes the transitive top-add: any part
    pulled into a sub-assembly also flows up to harmonic_analyzer, so the top is
    appended whenever a direct dependent exists. The doit graph does not need this
    transitive edge -- it propagates through ``<sub>.SLDASM -> harmonic-analyzer
    .SLDASM`` -- so ``references_of`` is the DIRECT inverse only.
    """
    deps = [asm for asm in ASSEMBLY_ORDER if asm != stem and stem in references_of(asm)]
    # Only a machine sub flows up to the top; a shop-fixture jig never does.
    if (
        any(not is_shop_fixture(asm) for asm in deps)
        and "ha_harmonic_analyzer" not in deps
    ):
        deps.append("ha_harmonic_analyzer")
    return deps
