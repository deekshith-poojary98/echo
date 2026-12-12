from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from echo.errors import ModuleGraphError, SourceLocation


def _cycle_labels(cycle: Sequence[Path]) -> list[str]:
    """Short labels that stay unique for nested same-basename modules."""
    resolved = [Path(part).expanduser().resolve() for part in cycle]
    if len(resolved) <= 1:
        return [part.name for part in resolved]
    try:
        root = Path(os.path.commonpath([str(part.parent) for part in resolved]))
    except ValueError:
        return [part.as_posix() for part in resolved]
    labels: list[str] = []
    for part in resolved:
        try:
            labels.append(part.relative_to(root).as_posix())
        except ValueError:
            labels.append(part.as_posix())
    return labels


class ModuleGraph:
    def __init__(self) -> None:
        self._nodes: dict[Path, None] = {}
        self._edges: dict[Path, set[Path]] = {}

    def canonicalize(self, path: str | Path) -> Path:
        return Path(path).expanduser().resolve()

    def add_module(self, path: str | Path) -> Path:
        identity = self.canonicalize(path)
        if identity not in self._nodes:
            self._nodes[identity] = None
            self._edges[identity] = set()
        return identity

    def add_dependency(self, importer: str | Path, dependency: str | Path) -> None:
        src = self.add_module(importer)
        dst = self.add_module(dependency)
        self._edges[src].add(dst)

    def modules(self) -> list[Path]:
        return list(self._nodes)

    def dependencies_of(self, path: str | Path) -> frozenset[Path]:
        identity = self.canonicalize(path)
        return frozenset(self._edges.get(identity, ()))

    def detect_cycles(self) -> None:
        visiting: set[Path] = set()
        visited: set[Path] = set()
        stack: list[Path] = []

        def visit(node: Path) -> None:
            if node in visited:
                return
            if node in visiting:
                cycle_start = stack.index(node)
                cycle = stack[cycle_start:] + [node]
                names = " -> ".join(_cycle_labels(cycle))
                raise ModuleGraphError(
                    f"circular dependency: {names}",
                    SourceLocation(1, 1, str(node)),
                    help_text="Break the cycle by moving shared declarations into a third module.",
                    code="E3003",
                )
            visiting.add(node)
            stack.append(node)
            for dependency in self._edges[node]:
                visit(dependency)
            stack.pop()
            visiting.remove(node)
            visited.add(node)

        for node in self._nodes:
            visit(node)

    def dependency_order(self, entry: str | Path | None = None) -> list[Path]:
        self.detect_cycles()
        if entry is None:
            roots = list(self._nodes)
        else:
            roots = [self.canonicalize(entry)]
            if roots[0] not in self._nodes:
                raise ModuleGraphError(
                    f"module '{roots[0].name}' is not in the graph",
                    code="E3004",
                )

        ordered: list[Path] = []
        seen: set[Path] = set()

        def visit(node: Path) -> None:
            if node in seen:
                return
            seen.add(node)
            for dependency in self._edges[node]:
                visit(dependency)
            ordered.append(node)

        for root in roots:
            visit(root)
        return ordered
