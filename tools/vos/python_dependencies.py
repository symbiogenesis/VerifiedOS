# SPDX-License-Identifier: Apache-2.0
"""Read local Python implementation dependencies without importing inspected code.

Lexical imports, including function and conditional imports, determine the closure
under ``tools/``. Callers explicitly seed dynamic command targets and subprocess
scripts, and bind their non-Python inputs separately. No filesystem or parse cache
survives a call, so a changed import edge is read from the selected checkout.
"""

import ast
import stat
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import override


def _iter_imports(tree: ast.Module) -> Iterator[ast.Import | ast.ImportFrom]:
    """Yield every `import` / `from ... import` statement by walking only statement blocks."""
    blocks: list[list[ast.stmt]] = [tree.body]
    while blocks:
        for stmt in blocks.pop():
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                yield stmt
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                                   ast.With, ast.AsyncWith)):
                blocks.append(stmt.body)
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While, ast.If)):
                blocks.append(stmt.body)
                if stmt.orelse:
                    blocks.append(stmt.orelse)
            elif isinstance(stmt, (ast.Try, ast.TryStar)):
                blocks.append(stmt.body)
                blocks.extend(handler.body for handler in stmt.handlers)
                if stmt.orelse:
                    blocks.append(stmt.orelse)
                if stmt.finalbody:
                    blocks.append(stmt.finalbody)
            elif isinstance(stmt, ast.Match):
                blocks.extend(case.body for case in stmt.cases)


class _RuntimeBindings(ast.NodeVisitor):
    """Possible module assignments, excluding annotations and nested scopes."""

    def __init__(self) -> None:
        self.names: set[str] = set()

    @override
    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Store):
            self.names.add(node.id)

    @override
    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self.generic_visit(node)

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)

    @override
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)

    @override
    def visit_Lambda(self, node: ast.Lambda) -> None:
        pass

    @override
    def visit_ListComp(self, node: ast.ListComp) -> None:
        # Comprehension iteration variables never become module attributes.
        pass

    @override
    def visit_SetComp(self, node: ast.SetComp) -> None:
        pass

    @override
    def visit_DictComp(self, node: ast.DictComp) -> None:
        pass

    @override
    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        pass

    @override
    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name is not None:
            self.names.add(node.name)
        self.generic_visit(node)

    @override
    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name is not None:
            self.names.add(node.name)
        self.generic_visit(node)

    @override
    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name is not None:
            self.names.add(node.name)
        self.generic_visit(node)

    @override
    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest is not None:
            self.names.add(node.rest)
        self.generic_visit(node)

    @override
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.names.add(alias.asname or alias.name.split(".")[0])

    @override
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "__future__":
            return
        for alias in node.names:
            if alias.name != "*":
                self.names.add(alias.asname or alias.name)

    @override
    def visit_TypeAlias(self, node: ast.TypeAlias) -> None:
        self.names.add(node.name.id)


def _sources(root: Path, entrypoints: Iterable[str], *,
             parsed: dict[Path, tuple[ast.Module, frozenset[str]]] | None = None,
             regular_cache: dict[Path, bool] | None = None,
             module_cache: dict[str, Path | None] | None = None) -> tuple[str, ...]:
    """Return sorted checkout-relative sources using caller-provided per-call caches."""
    boundary = root.resolve()
    tools = boundary / "tools"
    if tools.resolve() != tools:
        raise ValueError("Python dependency root must not redirect outside tools")
    if parsed is None:
        parsed = {}
    if regular_cache is None:
        regular_cache = {}
    if module_cache is None:
        module_cache = {}
    found: set[Path] = set()
    pending: list[Path] = []

    def regular(path: Path) -> bool:
        cached = regular_cache.get(path)
        if cached is not None:
            return cached
        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            regular_cache[path] = False
            return False
        if path.resolve() != path or not path.is_relative_to(tools):
            raise ValueError(f"Python dependency path must stay within tools: {path}")
        result = stat.S_ISREG(mode)
        regular_cache[path] = result
        return result

    def read(path: Path) -> tuple[ast.Module, frozenset[str]]:
        if path not in parsed:
            text = path.read_text(encoding="utf-8")
            try:
                tree = ast.parse(text, filename=str(path))
            except SyntaxError as error:
                raise ValueError(f"invalid Python dependency: {path}: {error}") from error
            runtime = _RuntimeBindings()
            runtime.visit(tree)
            parsed[path] = tree, frozenset(runtime.names)
        return parsed[path]

    def module(name: str) -> Path | None:
        if name in module_cache:
            return module_cache[name]
        base = tools.joinpath(*name.split("."))
        found_path: Path | None = None
        for path in (base / "__init__.py", base.with_suffix(".py")):
            if regular(path):
                found_path = path
                break
        module_cache[name] = found_path
        return found_path

    entries = tuple(entrypoints)
    if not entries:
        raise ValueError("Python dependencies require at least one entry point")
    local: set[str] = set()
    for entry in entries:
        path = boundary / entry
        if (not entry or "\\" in entry or Path(entry).is_absolute()
                or ".." in Path(entry).parts or path.suffix != ".py"
                or not path.is_relative_to(tools) or not regular(path)):
            raise ValueError(f"missing or invalid Python entry point: {entry}")
        pending.append(path)
        local.add(path.relative_to(tools).parts[0].removesuffix(".py"))

    def add(name: str, *, required: bool) -> Path | None:
        path = module(name)
        if path is None:
            if required:
                raise ValueError(f"missing local Python dependency: {name}")
            return None
        pending.append(path)
        parts = name.split(".")
        for length in range(1, len(parts)):
            parent = module(".".join(parts[:length]))
            if parent is None or parent.name != "__init__.py":
                raise ValueError(f"missing local Python package: {'.'.join(parts[:length])}")
            pending.append(parent)
        return path

    while pending:
        path = pending.pop()
        if path in found:
            continue
        found.add(path)
        tree, _ = read(path)
        relative = path.relative_to(tools)
        parts = (*relative.parts[:-1], path.stem)
        package = relative.parts[:-1]
        if path.name == "__init__.py":
            parts = package
        for length in range(1, len(parts)):
            add(".".join(parts[:length]), required=True)
        for node in _iter_imports(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    add(alias.name, required=top in local or module(top) is not None)
            else:
                if node.level:
                    if node.level > len(package):
                        raise ValueError(f"relative Python import escapes its package: {path}")
                    anchor = package[:len(package) + 1 - node.level]
                else:
                    anchor = ()
                name = ".".join((*anchor, *((node.module,) if node.module is not None else ())))
                top = name.split(".")[0]
                imported = add(name, required=bool(node.level) or top in local
                               or module(top) is not None)
                if imported is None:
                    continue
                _, bound = read(imported)
                for alias in node.names:
                    if alias.name == "*":
                        raise ValueError(f"wildcard local Python import is unsupported: {path}")
                    member = f"{name}.{alias.name}"
                    if module(member) is not None:
                        add(member, required=True)
                    elif alias.name not in bound:
                        raise ValueError(f"missing local Python dependency or export: {member}")
    return tuple(sorted(path.relative_to(boundary).as_posix() for path in found))


def sources(root: Path, entrypoints: Iterable[str]) -> tuple[str, ...]:
    """Return sorted checkout-relative sources for explicit Python entry points.

    Missing project-local modules refuse rather than disappearing from identity.
    A ``from`` member may instead be a statically bound attribute of its module;
    the symbol table distinguishes those exports from missing helper modules.
    """
    return _sources(root, entrypoints)
