# SPDX-License-Identifier: Apache-2.0
"""Read local Python implementation dependencies without importing inspected code.

Lexical imports, including function and conditional imports, determine the closure
under ``tools/``. Callers explicitly seed dynamic command targets and subprocess
scripts, and bind their non-Python inputs separately. Filesystem containment and
source bytes are always read live on every call, while pure syntactic import and
binding extraction is memoized by content SHA-256 digest and byte length.
"""

import ast
import hashlib
import stat
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple, cast, override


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


class _ImportEdge(NamedTuple):
    names: tuple[str, ...]


class _ImportFromEdge(NamedTuple):
    level: int
    module: str | None
    names: tuple[str, ...]


type _Edges = tuple[_ImportEdge | _ImportFromEdge, ...]


class _RawSource:
    """Hashable cache key holding `(sha256, byte_length)` without retaining file bytes."""

    __slots__ = ("digest", "length", "raw")

    def __init__(self, digest: bytes, length: int, raw: bytes) -> None:
        self.digest = digest
        self.length = length
        self.raw = raw

    @override
    def __hash__(self) -> int:
        return hash((self.digest, self.length))

    @override
    def __eq__(self, other: object) -> bool:
        return isinstance(other, _RawSource) and self.digest == other.digest and self.length == other.length


@lru_cache(maxsize=2048)
def _extract_cached(key: _RawSource) -> tuple[_Edges, frozenset[str]]:
    """Extract immutable import edges and module runtime bindings from valid Python bytes."""
    text = key.raw.decode("utf-8")
    tree = ast.parse(text)
    edges: list[_ImportEdge | _ImportFromEdge] = []
    for node in _iter_imports(tree):
        if isinstance(node, ast.Import):
            edges.append(_ImportEdge(tuple(alias.name for alias in node.names)))
        else:
            edges.append(_ImportFromEdge(node.level, node.module, tuple(alias.name for alias in node.names)))
    runtime = _RuntimeBindings()
    runtime.visit(tree)
    key.raw = b""
    return tuple(edges), frozenset(runtime.names)


def _sources(root: Path, entrypoints: Iterable[str], *,
             parsed: dict[Path, Any] | None = None,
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

    def read(path: Path) -> tuple[_Edges, frozenset[str]]:
        if (cached := parsed.get(path)) is not None:
            return cast("tuple[_Edges, frozenset[str]]", cached)
        raw = path.read_bytes()
        key = _RawSource(hashlib.sha256(raw).digest(), len(raw), raw)
        try:
            extracted = _extract_cached(key)
        except UnicodeDecodeError as error:
            raise ValueError(f"invalid Python dependency: {path}: {error}") from error
        except SyntaxError:
            try:
                ast.parse(raw.decode("utf-8"), filename=str(path))
            except SyntaxError as error:
                raise ValueError(f"invalid Python dependency: {path}: {error}") from error
            raise
        parsed[path] = extracted
        return extracted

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
        edges, _ = read(path)
        relative = path.relative_to(tools)
        parts = (*relative.parts[:-1], path.stem)
        package = relative.parts[:-1]
        if path.name == "__init__.py":
            parts = package
        for length in range(1, len(parts)):
            add(".".join(parts[:length]), required=True)
        for edge in edges:
            if isinstance(edge, _ImportEdge):
                for alias_name in edge.names:
                    top = alias_name.split(".")[0]
                    add(alias_name, required=top in local or module(top) is not None)
            else:
                if edge.level:
                    if edge.level > len(package):
                        raise ValueError(f"relative Python import escapes its package: {path}")
                    anchor = package[:len(package) + 1 - edge.level]
                else:
                    anchor = ()
                name = ".".join((*anchor, *((edge.module,) if edge.module is not None else ())))
                top = name.split(".")[0]
                imported = add(name, required=bool(edge.level) or top in local
                               or module(top) is not None)
                if imported is None:
                    continue
                _, bound = read(imported)
                for alias_name in edge.names:
                    if alias_name == "*":
                        raise ValueError(f"wildcard local Python import is unsupported: {path}")
                    member = f"{name}.{alias_name}"
                    if module(member) is not None:
                        add(member, required=True)
                    elif alias_name not in bound:
                        raise ValueError(f"missing local Python dependency or export: {member}")
    return tuple(sorted(path.relative_to(boundary).as_posix() for path in found))


def sources(root: Path, entrypoints: Iterable[str]) -> tuple[str, ...]:
    """Return sorted checkout-relative sources for explicit Python entry points.

    Missing project-local modules refuse rather than disappearing from identity.
    A ``from`` member may instead be a statically bound attribute of its module;
    the symbol table distinguishes those exports from missing helper modules.
    """
    return _sources(root, entrypoints)
