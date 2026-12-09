from __future__ import annotations

from echo.errors import SemanticError
from echo.frontend.ast.nodes import ClassType, InterfaceType, TypeAnnotation
from echo.semantics.symbols import Symbol, SymbolKind


class Scope:
    def __init__(self, parent: Scope | None = None, *, is_function: bool = False, is_loop: bool = False):
        self.parent = parent
        self.symbols: dict[str, Symbol] = {}
        self.is_function = is_function
        # Nested functions start a new control-flow context. Inheriting is_loop
        # from an enclosing for/while/foreach used to let `break`/`continue`
        # inside a nested function (or lambda) pass the analyzer, then leak
        # BreakSignal/ContinueSignal when that function ran outside the loop.
        self.is_loop = is_loop if is_function else (is_loop or (parent.is_loop if parent else False))
        self.in_function = is_function or (parent.in_function if parent else False)
        # Shared with nested block scopes so `use mut` applies to the whole function.
        if is_function:
            self.mutable_imports: set[str] = set()
        elif parent is not None and parent.in_function:
            self.mutable_imports = parent.mutable_imports
        else:
            self.mutable_imports = set()
        self.type_aliases: dict[str, TypeAnnotation] = {}
        self.classes: dict[str, ClassType] = {}
        self.interfaces: dict[str, InterfaceType] = {}
        if parent:
            self.type_aliases = dict(parent.type_aliases)
            self.classes = dict(parent.classes)
            self.interfaces = dict(parent.interfaces)

    def copy(self) -> Scope:
        clone = Scope(self.parent, is_function=self.is_function, is_loop=self.is_loop)
        clone.symbols = dict(self.symbols)
        clone.type_aliases = dict(self.type_aliases)
        clone.classes = dict(self.classes)
        clone.interfaces = dict(self.interfaces)
        clone.in_function = self.in_function
        clone.mutable_imports = set(self.mutable_imports)
        return clone

    def define(self, symbol: Symbol) -> None:
        existing = self.symbols.get(symbol.name)
        if existing is not None and not existing.builtin:
            kind = "function" if existing.kind == SymbolKind.FUNCTION else "name"
            hint = (
                "A function with this name is already defined in this scope."
                if existing.kind == SymbolKind.FUNCTION
                else "Use assignment without a type to update an existing variable."
            )
            raise SemanticError(
                f"{kind.capitalize()} '{symbol.name}' is already declared",
                symbol.location,
                help_text=hint,
                code="E1001",
            )
        self.symbols[symbol.name] = symbol

    def resolve(self, name: str) -> Symbol | None:
        current: Scope | None = self
        while current:
            symbol = current.symbols.get(name)
            if symbol is not None:
                return symbol
            current = current.parent
        return None

    def binding_scope(self, name: str) -> Scope | None:
        current: Scope | None = self
        while current:
            if name in current.symbols:
                return current
            current = current.parent
        return None

    def is_within(self, outer: Scope) -> bool:
        current: Scope | None = self
        while current:
            if current is outer:
                return True
            current = current.parent
        return False

    def contains_local(self, name: str) -> bool:
        return name in self.symbols

    def enclosing_function(self) -> Scope | None:
        current: Scope | None = self
        while current:
            if current.is_function:
                return current
            current = current.parent
        return None

    def known_names(self) -> list[str]:
        names: list[str] = []
        seen: set[str] = set()
        current: Scope | None = self
        while current:
            for name in current.symbols:
                if name not in seen:
                    seen.add(name)
                    names.append(name)
            current = current.parent
        return names
