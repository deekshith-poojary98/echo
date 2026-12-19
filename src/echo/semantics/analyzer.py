from __future__ import annotations

from collections.abc import Mapping

from echo.errors import ArgumentError, EchoTypeError, SemanticError, SourceLocation
from echo.frontend.ast.nodes import (
    AssignmentStatement,
    BinaryExpression,
    BreakStatement,
    CallExpression,
    ClassConstruction,
    ClassDeclaration,
    ClassType,
    CompoundAssignment,
    ContinueStatement,
    DestructureAssignment,
    DestructureDeclaration,
    ExportDeclaration,
    Expression,
    ExpressionStatement,
    ForStatement,
    ForeachStatement,
    FunctionDeclaration,
    FunctionType,
    HashLiteral,
    HashPattern,
    IfExpression,
    IfStatement,
    ImportDeclaration,
    IndexAssignment,
    IndexCompoundAssignment,
    IndexExpression,
    InterfaceDeclaration,
    InterfaceType,
    LambdaExpression,
    ListLiteral,
    ListPattern,
    LiteralExpression,
    LiteralPattern,
    MemberAssignment,
    MemberCompoundAssignment,
    MemberExpression,
    NamePattern,
    ObjectType,
    Parameter,
    Pattern,
    Program,
    RangeExpression,
    ReturnStatement,
    SliceExpression,
    Statement,
    StringInterpolation,
    StringLiteralExpression,
    SwitchStatement,
    TypeAliasStatement,
    TypeAnnotation,
    TypeName,
    TypePattern,
    UnaryExpression,
    UnionType,
    UseStatement,
    VariableDeclaration,
    VariableExpression,
    WatchStatement,
    WhileStatement,
    iter_name_patterns,
    list_pattern_fixed,
    list_pattern_rest,
    hash_pattern_fixed,
)
from echo.frontend.tokens import TokenType
from echo.runtime.builtins import (
    MUTATING_METHODS,
    builtin_names,
    prelude_builtin_names,
    check_builtin_arity,
    resolve_builtin_args,
    standalone_min_args,
)
from echo.runtime.builtin_types import builtin_fn_type, builtin_method_fn_type
from echo.runtime.host import Host
from echo.runtime.functions import bind_arguments
from echo.runtime.class_registry import register_class_methods
from echo.core.suggest import did_you_mean
from echo.runtime.values import (
    builtin_fn_assignable,
    flatten_union_members,
    format_type,
    function_signature_assignable,
    make_union,
    type_assignable,
)
from echo.semantics.modules import ModuleSymbols
from echo.semantics.scope import Scope
from echo.semantics.levels import feature_allowed, feature_help
from echo.semantics.symbols import Symbol, SymbolKind


_MISSING = object()


def _typed_name(name: str) -> str:
    if name == "return value" or name.startswith("argument "):
        return name
    return f"variable '{name}'"


_STRING_METHODS = frozenset({
    "trim", "upperCase", "lowerCase", "length", "reverse", "format", "clone",
    "split", "replace", "contains", "slice", "startsWith", "endsWith", "indexOf",
    "lastIndexOf", "repeat", "padStart", "padEnd", "replaceFirst", "regexMatch",
    "regexFind", "regexReplace", "regexSplit", "asInt", "asFloat", "asBool",
    "asString", "type", "default", "trace",
})
_LIST_METHODS = frozenset({
    "length", "reverse", "clone", "countOf", "find", "push", "empty", "insertAt",
    "pull", "removeValue", "order", "merge", "contains", "slice", "join", "map",
    "mapValues", "filter", "flatMap", "forEach", "reduce", "some", "every",
    "findIndex", "zip", "unique", "flatten", "partition", "chunk", "asString",
    "type", "default", "trace", "indexOf",
})
_LIST_RESIZING_METHODS = frozenset({"push", "insertAt", "merge", "pull", "removeValue", "empty"})
# Methods that keep a reference to an argument (merge only copies the elements).
_STORING_METHODS = frozenset({"push", "insertAt", "ensure"})
_HASH_METHODS = frozenset({
    "length", "keys", "values", "pairs", "clone", "merge", "wipe", "take",
    "take_last", "ensure", "has", "filter", "mapValues", "asString", "type",
    "default", "trace",
})
_NUMBER_METHODS = frozenset({
    "asInt", "asFloat", "asBool", "asString", "type", "default", "trace", "abs",
    "floor", "ceil",
})
_METHOD_TYPE_ERRORS = {
    "upperCase": ("str", "upperCase() can only be called on strings", "E2305"),
    "lowerCase": ("str", "lowerCase() can only be called on strings", "E2305"),
    "trim": ("str", "trim() can only be called on strings", "E2305"),
    "push": ("list", "push() can only be called on lists", "E2305"),
}


_PEELED_MODULES = {
    "abs": "std/math",
    "floor": "std/math",
    "ceil": "std/math",
    "min": "std/math",
    "max": "std/math",
    "random": "std/random",
    "randomInt": "std/random",
    "parseJson": "std/json",
    "parseJsonOr": "std/json",
    "writeJson": "std/json",
    "readFile": "std/fs",
    "readFileOr": "std/fs",
    "writeFile": "std/fs",
    "fileExists": "std/fs",
    "isDir": "std/fs",
    "listFiles": "std/fs",
    "mkdir": "std/fs",
    "mkdirAll": "std/fs",
    "removeFile": "std/fs",
    "removeTree": "std/fs",
    "copyFile": "std/fs",
    "pathJoin": "std/fs",
    "cwd": "std/fs",
    "env": "std/os",
    "envOr": "std/os",
    "args": "std/os",
    "run": "std/os",
    "now": "std/time",
    "wait": "std/time",
    "formatTime": "std/time",
    "parseTime": "std/time",
    "days": "std/time",
    "hours": "std/time",
    "minutes": "std/time",
    "regexMatch": "std/re",
    "regexFind": "std/re",
    "regexReplace": "std/re",
    "regexSplit": "std/re",
    "base64Encode": "std/base64",
    "base64Decode": "std/base64",
    "urlEncode": "std/url",
    "urlDecode": "std/url",
    "urlJoin": "std/url",
    "urlQuery": "std/url",
    "yamlParse": "std/yaml",
    "yamlParseOr": "std/yaml",
    "yamlWrite": "std/yaml",
    "httpGet": "std/http",
    "httpPost": "std/http",
    "httpGetOr": "std/http",
    "httpPostOr": "std/http",
    "httpOk": "std/http",
    "httpRedirect": "std/http",
}


def _peeled_import_hint(name: str) -> str | None:
    module = _PEELED_MODULES.get(name)
    if module is None:
        return None
    return f'Import it with `import {name} from "{module}";`.'


class SemanticAnalyzer:
    def __init__(self, *, language_level: int | None = None) -> None:
        self.language_level = language_level
        self.module_symbols = ModuleSymbols()
        self._dependencies: Mapping[str, ModuleSymbols] = {}
        self._pending_exports: list[ExportDeclaration] = []
        self._return_types: list[TypeAnnotation | None] = []
        self._function_names: list[str] = []
        self._enclosing_class: ClassType | None = None
        self._const_values: dict[tuple[int, str], object] = {}
        self._const_shapes: dict[tuple[int, str], object] = {}
        self._initializing_binding: tuple[str, int] | None = None

    def analyze(
        self,
        program: Program,
        *,
        dependencies: Mapping[str, ModuleSymbols] | None = None,
        scope: Scope | None = None,
        language_level: int | None = None,
    ) -> Program:
        if language_level is not None:
            self.language_level = language_level
        self.module_symbols = ModuleSymbols()
        self._dependencies = dependencies or {}
        self._pending_exports = []
        self._return_types = []
        self._function_names = []
        self._enclosing_class = None
        self._const_values = {}
        self._const_shapes = {}
        self._initializing_binding = None
        if scope is None:
            scope = self.module_scope(program.location)
        try:
            self._statements(program.statements, scope)
        except RecursionError as exc:
            # A tree that barely parsed can still overflow here. Convert so
            # check / LSP / module analysis do not leak RecursionError.
            raise SemanticError(
                "Program nested too deeply",
                program.location,
                code="E1100",
            ) from exc
        return program

    @staticmethod
    def module_scope(
        location: SourceLocation,
        names: frozenset[str] | None = None,
    ) -> Scope:
        scope = Scope()
        for name in names if names is not None else builtin_names():
            signature = builtin_fn_type(name)
            param_types = list(signature.param_types)
            scope.define(
                Symbol(
                    name=name,
                    kind=SymbolKind.FUNCTION,
                    location=location,
                    declared_type=signature.return_type,
                    builtin=True,
                    param_count=None if signature.variadic else len(param_types),
                    param_names=[f"arg{index}" for index in range(len(param_types))],
                    param_types=param_types,
                    param_defaults=[False] * len(param_types),
                    variadic=signature.variadic,
                )
            )
        return scope

    @staticmethod
    def prelude_scope(location: SourceLocation, host: Host | None = None) -> Scope:
        require_std = bool(host.require_std) if host is not None else True
        return SemanticAnalyzer.module_scope(
            location,
            names=prelude_builtin_names(require_std=require_std),
        )

    def collect_symbols(self, program: Program) -> ModuleSymbols:
        return self._collect_symbols(program)

    def analyze_modules(self, modules: Mapping[str, Program]) -> dict[str, ModuleSymbols]:
        catalog = {name: self._collect_symbols(program) for name, program in modules.items()}
        results: dict[str, ModuleSymbols] = {}
        for name, program in modules.items():
            analyzer = SemanticAnalyzer()
            analyzer.analyze(program, dependencies=catalog)
            results[name] = analyzer.module_symbols
        return results

    def _statements(self, statements: list[Statement], scope: Scope) -> None:
        for statement in statements:
            function = self._function_declaration(statement)
            if function is None:
                continue
            self._require_feature("function", function.location)
            if isinstance(statement, ExportDeclaration):
                self._require_module_scope(scope, statement, "export")
                self._require_feature("module", statement.location)
            if function.return_type is not None:
                function.return_type = self._resolve_type(function.return_type, scope)
            symbol = self._function_symbol(function)
            scope.define(symbol)
            if scope.parent is None:
                self._record(symbol, exported=isinstance(statement, ExportDeclaration))
        for statement in statements:
            if isinstance(statement, ImportDeclaration):
                self._require_feature("module", statement.location)
                self._bind_import(statement, scope)
        for statement in statements:
            if isinstance(statement, ImportDeclaration):
                continue
            function = self._function_declaration(statement)
            if function is not None:
                if isinstance(statement, ExportDeclaration):
                    self._function_body(function, scope)
                else:
                    self._function_body(statement, scope)
            else:
                self._statement(statement, scope)
        if scope.parent is None:
            self._resolve_pending_exports()

    def _require_feature(self, feature: str, location: SourceLocation) -> None:
        if feature_allowed(self.language_level, feature):
            return
        raise SemanticError(
            f"'{feature}' is not available at language level {self.language_level}",
            location,
            help_text=feature_help(feature),
            code="E1020",
        )

    def _statement(self, statement: Statement, scope: Scope) -> None:
        if isinstance(statement, TypeAliasStatement):
            self._type_alias(statement, scope)
        elif isinstance(statement, ClassDeclaration):
            self._require_feature("class", statement.location)
            self._class_declaration(statement, scope)
        elif isinstance(statement, InterfaceDeclaration):
            self._require_feature("interface", statement.location)
            self._interface_declaration(statement, scope)
        elif isinstance(statement, VariableDeclaration):
            prev_init = self._initializing_binding
            self._initializing_binding = (statement.name, statement.location.line)
            try:
                self._expression(statement.initializer, scope)
            finally:
                self._initializing_binding = prev_init
            self._escape(statement.initializer, scope)
            statement.declared_type = self._resolve_type(statement.declared_type, scope)
            self._check_typed_binding(
                statement.initializer,
                statement.declared_type,
                scope,
                statement.location,
                statement.name,
            )
            symbol = Symbol(
                statement.name,
                SymbolKind.VARIABLE,
                statement.location,
                statement.declared_type,
                mutable=not statement.const,
                const=statement.const,
            )
            scope.define(symbol)
            self._remember_constant(scope, statement.name, statement.initializer)
            if scope.parent is None:
                self._record(symbol)
        elif isinstance(statement, DestructureDeclaration):
            self._expression(statement.initializer, scope)
            self._resolve_pattern_types(statement.pattern, scope)
            self._check_pattern_against_value(statement.pattern, statement.initializer, statement.location, scope)
            self._define_pattern(statement.pattern, scope, const=statement.const, location=statement.location)
        elif isinstance(statement, DestructureAssignment):
            self._expression(statement.value, scope)
            self._escape(statement.value, scope)
            self._assign_pattern(statement.pattern, scope, statement)
            self._check_pattern_against_value(statement.pattern, statement.value, statement.location, scope)
        elif isinstance(statement, AssignmentStatement):
            self._expression(statement.value, scope)
            self._escape(statement.value, scope)
            existing = scope.resolve(statement.name)
            if existing is None:
                inferred = self._infer_declaration_type(statement.value, scope)
                if inferred is None:
                    raise SemanticError(
                        f"Cannot infer type for '{statement.name}'",
                        statement.location,
                        help_text=(
                            f'Declare the type explicitly, e.g. {statement.name}: int = ...; '
                            "Inference works for literals like 5, 1.0, \"text\", true, [], and {}."
                        ),
                        code="E1011",
                    )
                statement.inferred_type = inferred
                symbol = Symbol(
                    statement.name,
                    SymbolKind.VARIABLE,
                    statement.location,
                    inferred,
                    mutable=True,
                    const=False,
                )
                scope.define(symbol)
                self._remember_constant(scope, statement.name, statement.value)
                if scope.parent is None:
                    self._record(symbol)
            else:
                statement.inferred_type = None
                self._forget_constant(scope, statement.name)
                self._require_assignable(statement.name, statement, scope)
                self._require_outer_mut(statement.name, statement, scope)
                # A narrowed binding still accepts every member of its declared type.
                self._check_typed_binding(
                    statement.value,
                    existing.refined_from or existing.declared_type,
                    scope,
                    statement.location,
                    statement.name,
                )
                self._reset_refinement(existing, statement.value, scope)
        elif isinstance(statement, CompoundAssignment):
            self._forget_constant(scope, statement.name)
            self._expression(statement.value, scope)
            self._require_assignable(statement.name, statement, scope)
            self._require_outer_mut(statement.name, statement, scope)
        elif isinstance(statement, IndexAssignment):
            self._forget_constant(scope, statement.name)
            self._require_variable(statement.name, statement, scope)
            self._require_not_const_mutation(statement.name, statement, scope)
            self._require_outer_mut(statement.name, statement, scope)
            for index in statement.indices:
                self._expression(index, scope)
            self._expression(statement.value, scope)
            self._escape(statement.value, scope)
        elif isinstance(statement, IndexCompoundAssignment):
            self._require_variable(statement.name, statement, scope)
            self._require_not_const_mutation(statement.name, statement, scope)
            self._require_outer_mut(statement.name, statement, scope)
            for index in statement.indices:
                self._expression(index, scope)
            self._expression(statement.value, scope)
            self._check_index_compound(statement, scope)
            self._forget_constant(scope, statement.name)
        elif isinstance(statement, MemberAssignment):
            self._expression(statement.object, scope)
            self._expression(statement.value, scope)
            self._escape(statement.value, scope)
            if isinstance(statement.object, VariableExpression):
                self._require_not_const_mutation(statement.object.name, statement, scope)
                self._require_outer_mut(statement.object.name, statement, scope)
            self._require_field_visible(statement.object, statement.name, statement.location, scope)
            self._require_setter_visible(statement.object, statement.name, statement.location, scope)
        elif isinstance(statement, MemberCompoundAssignment):
            self._expression(statement.object, scope)
            self._expression(statement.value, scope)
            if isinstance(statement.object, VariableExpression):
                self._require_not_const_mutation(statement.object.name, statement, scope)
                self._require_outer_mut(statement.object.name, statement, scope)
            self._require_field_visible(statement.object, statement.name, statement.location, scope)
            self._require_getter_visible(statement.object, statement.name, statement.location, scope)
            self._require_setter_visible(statement.object, statement.name, statement.location, scope)
        elif isinstance(statement, ExpressionStatement):
            self._expression(statement.expression, scope)
        elif isinstance(statement, IfStatement):
            self._require_feature("if", statement.location)
            self._if_statement(statement, scope)
        elif isinstance(statement, SwitchStatement):
            self._require_feature("switch", statement.location)
            self._switch(statement, scope)
        elif isinstance(statement, WhileStatement):
            self._require_feature("loop", statement.location)
            self._expression(statement.condition, scope)
            self._statements(statement.body, Scope(scope, is_loop=True))
        elif isinstance(statement, ForStatement):
            self._require_feature("loop", statement.location)
            statement.var_type = self._resolve_type(statement.var_type, scope)
            if isinstance(statement.var_type, TypeName) and statement.var_type.name != "int":
                raise SemanticError(
                    f"For loop variable must be of type int, got {statement.var_type.name}",
                    statement.location,
                    code="E1008",
                )
            self._expression(statement.start, scope)
            self._expression(statement.end, scope)
            self._expression(statement.step, scope)
            self._check_range_bound(statement.start, "For-loop bound")
            self._check_range_bound(statement.end, "For-loop bound")
            self._check_range_bound(statement.step, "For-loop step")
            loop_scope = Scope(scope, is_loop=True)
            loop_scope.define(Symbol(statement.var, SymbolKind.VARIABLE, statement.location, statement.var_type))
            self._statements(statement.body, loop_scope)
        elif isinstance(statement, ForeachStatement):
            self._require_feature("loop", statement.location)
            statement.var_type = self._resolve_type(statement.var_type, scope)
            self._expression(statement.iterable, scope)
            loop_scope = Scope(scope, is_loop=True)
            loop_scope.define(Symbol(statement.var, SymbolKind.VARIABLE, statement.location, statement.var_type))
            if isinstance(statement.iterable, ListLiteral):
                for item in statement.iterable.elements:
                    self._check_value_against_type(
                        item,
                        statement.var_type,
                        scope,
                        statement.location,
                        statement.var,
                    )
            self._statements(statement.body, loop_scope)
        elif isinstance(statement, FunctionDeclaration):
            self._function_body(statement, scope)
        elif isinstance(statement, ReturnStatement):
            if not scope.in_function:
                raise SemanticError(
                    "'return' statement outside function",
                    statement.location,
                    help_text="'return' can only be used inside a function body.",
                    code="E1003",
                )
            if statement.value is not None:
                self._expression(statement.value, scope)
                self._escape(statement.value, scope)
                if self._return_types:
                    self._check_typed_binding(
                        statement.value,
                        self._return_types[-1],
                        scope,
                        statement.location,
                        "return value",
                    )
        elif isinstance(statement, BreakStatement):
            if not scope.is_loop:
                raise SemanticError(
                    "'break' statement outside loop",
                    statement.location,
                    help_text="'break' can only be used inside for/foreach/while loops.",
                    code="E1004",
                )
        elif isinstance(statement, ContinueStatement):
            if not scope.is_loop:
                raise SemanticError(
                    "'continue' statement outside loop",
                    statement.location,
                    help_text="'continue' can only be used inside for/foreach/while loops.",
                    code="E1004",
                )
        elif isinstance(statement, UseStatement):
            if not scope.in_function:
                raise SemanticError("'use' statements can only be used inside functions", statement.location, code="E1005")
            function = scope.enclosing_function()
            for name in statement.names:
                symbol = scope.resolve(name)
                if symbol is None:
                    hint = did_you_mean(name, scope.known_names())
                    raise SemanticError(
                        f"Cannot import undefined variable '{name}'",
                        statement.location,
                        help_text=hint,
                        code="E1006",
                    )
                if statement.mutable and not symbol.mutable:
                    if symbol.const:
                        raise SemanticError(
                            f"Cannot use mut on const binding '{name}'",
                            statement.location,
                            help_text=f"'{name}' is declared with const.",
                            code="E3204",
                        )
                    raise SemanticError(
                        f"Cannot use mut on '{name}' because it is not a mutable binding",
                        statement.location,
                        code="E3107",
                    )
                if statement.mutable and function is not None:
                    function.mutable_imports.add(name)
        elif isinstance(statement, ExportDeclaration):
            self._export_statement(statement, scope)
        elif isinstance(statement, ImportDeclaration):
            self._bind_import(statement, scope)
        elif isinstance(statement, WatchStatement):
            for name in statement.names:
                if scope.resolve(name) is None:
                    raise SemanticError(f"Cannot watch undefined variable '{name}'", statement.location, code="E1007")

    def _if_statement(self, statement: IfStatement, scope: Scope) -> None:
        self._expression(statement.condition, scope)
        then_scope = Scope(scope)
        else_scope = Scope(scope)
        guard = self._type_equality_guard(statement.condition)
        if guard is not None:
            name, type_name = guard
            symbol = scope.resolve(name)
            if symbol is not None and symbol.declared_type is not None:
                declared = self._resolve_type(symbol.declared_type, scope)
                then_type = self._narrow_to_type_name(declared, type_name, scope)
                else_type = self._exclude_type_name(declared, type_name, scope)
                if then_type is not None:
                    then_scope = self._scope_with_refined_binding(scope, symbol, then_type, declared)
                if else_type is not None:
                    else_scope = self._scope_with_refined_binding(scope, symbol, else_type, declared)
        self._statements(statement.then_branch, then_scope)
        if statement.else_branch:
            self._statements(statement.else_branch, else_scope)

    def _reset_refinement(self, symbol: Symbol, value: Expression, scope: Scope) -> None:
        """After `x = value` inside a type guard, narrowing follows the assigned value."""
        if symbol.refined_from is None:
            return
        inferred = self._inferred_value_type(value)
        narrowed = None
        if isinstance(inferred, TypeName):
            narrowed = self._narrow_to_type_name(symbol.refined_from, inferred.name, scope)
        symbol.declared_type = narrowed if narrowed is not None else symbol.refined_from

    def _type_equality_guard(self, condition: Expression) -> tuple[str, str] | None:
        if not isinstance(condition, BinaryExpression):
            return None
        if condition.operator.type != TokenType.EQUAL_EQUAL:
            return None
        left, right = condition.left, condition.right
        call, literal = None, None
        if isinstance(left, CallExpression) and isinstance(right, StringLiteralExpression):
            call, literal = left, right
        elif isinstance(right, CallExpression) and isinstance(left, StringLiteralExpression):
            call, literal = right, left
        else:
            return None
        if not isinstance(call.callee, VariableExpression) or call.callee.name != "type":
            return None
        if len(call.arguments) != 1 or call.arguments[0].name is not None:
            return None
        target = call.arguments[0].value
        if not isinstance(target, VariableExpression):
            return None
        return target.name, literal.value

    def _scope_with_refined_binding(
        self,
        scope: Scope,
        symbol: Symbol,
        refined: TypeAnnotation,
        declared: TypeAnnotation,
    ) -> Scope:
        child = Scope(scope)
        child.define(
            Symbol(
                symbol.name,
                symbol.kind,
                symbol.location,
                refined,
                mutable=symbol.mutable,
                param_count=symbol.param_count,
                param_names=symbol.param_names,
                param_types=symbol.param_types,
                param_defaults=symbol.param_defaults,
                variadic=symbol.variadic,
                builtin=symbol.builtin,
                imported=symbol.imported,
                const=symbol.const,
                refined_from=symbol.refined_from or declared,
            )
        )
        return child

    def _narrow_to_type_name(
        self,
        declared: TypeAnnotation,
        type_name: str,
        scope: Scope,
    ) -> TypeAnnotation | None:
        members = (
            flatten_union_members(declared.members)
            if isinstance(declared, UnionType)
            else [declared]
        )
        matched = [member for member in members if self._member_matches_type_name(member, type_name, scope)]
        if not matched:
            return None
        if len(matched) == 1:
            return matched[0]
        return UnionType(declared.location, matched)

    def _exclude_type_name(
        self,
        declared: TypeAnnotation,
        type_name: str,
        scope: Scope,
    ) -> TypeAnnotation | None:
        if not isinstance(declared, UnionType):
            return None
        members = flatten_union_members(declared.members)
        remaining = [member for member in members if not self._member_matches_type_name(member, type_name, scope)]
        if not remaining or len(remaining) == len(members):
            return None
        if len(remaining) == 1:
            return remaining[0]
        return UnionType(declared.location, remaining)

    def _member_matches_type_name(
        self,
        member: TypeAnnotation,
        type_name: str,
        scope: Scope,
    ) -> bool:
        if isinstance(member, TypeName):
            if type_name == "hash" and member.name in {"hash", "dynamic"}:
                return member.name == "hash"
            return member.name == type_name
        if isinstance(member, ObjectType):
            return type_name == "hash"
        if isinstance(member, FunctionType):
            return type_name == "fn"
        if isinstance(member, ClassType):
            return member.name == type_name
        if isinstance(member, InterfaceType):
            return member.name == type_name
        return False

    def _switch(self, statement: SwitchStatement, scope: Scope) -> None:
        self._expression(statement.discriminant, scope)
        has_else = False
        for arm in statement.arms:
            arm_scope = Scope(scope)
            if arm.pattern is None:
                has_else = True
            else:
                self._analyze_switch_pattern(arm.pattern, arm_scope)
            self._statements(arm.body, arm_scope)
        if not has_else and not self._switch_is_exhaustive(statement, scope):
            raise SemanticError(
                "switch needs an else arm (or arms that cover every member of the discriminant's type)",
                statement.location,
                code="E3210",
                help_text="Add else { ... }, or cover each union member / both true and false for bool.",
            )

    def _analyze_switch_pattern(self, pattern: Pattern, scope: Scope) -> None:
        if isinstance(pattern, LiteralPattern):
            return
        if isinstance(pattern, TypePattern):
            pattern.type = self._resolve_type(pattern.type, scope)
            if pattern.binding is not None:
                scope.define(
                    Symbol(
                        pattern.binding,
                        SymbolKind.VARIABLE,
                        pattern.location,
                        pattern.type,
                        mutable=True,
                        const=False,
                    )
                )
            return
        self._resolve_pattern_types(pattern, scope)
        self._define_pattern(pattern, scope, const=False, location=pattern.location)

    def _switch_is_exhaustive(self, statement: SwitchStatement, scope: Scope) -> bool:
        discriminant_type = self._discriminant_type(statement.discriminant, scope)
        if discriminant_type is None:
            return False
        if isinstance(discriminant_type, TypeName) and discriminant_type.name == "bool":
            seen = {
                arm.pattern.value
                for arm in statement.arms
                if isinstance(arm.pattern, LiteralPattern) and isinstance(arm.pattern.value, bool)
            }
            return True in seen and False in seen
        if isinstance(discriminant_type, UnionType):
            members = flatten_union_members(discriminant_type.members)
            type_arms = [
                arm.pattern.type
                for arm in statement.arms
                if isinstance(arm.pattern, TypePattern)
            ]
            if not type_arms:
                return False
            return all(
                any(type_assignable(member, arm_type) for arm_type in type_arms)
                for member in members
            )
        return False

    def _discriminant_type(self, expression: Expression, scope: Scope) -> TypeAnnotation | None:
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is not None and symbol.declared_type is not None:
                return self._resolve_type(symbol.declared_type, scope)
        return None

    def _expression_class_type(self, expression: Expression, scope: Scope) -> ClassType | None:
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is None or symbol.declared_type is None:
                return None
            resolved = self._resolve_type(symbol.declared_type, scope)
            return resolved if isinstance(resolved, ClassType) else None
        if isinstance(expression, ClassConstruction):
            return scope.classes.get(expression.class_name)
        return None

    def _expression_method_owner(
        self, expression: Expression, scope: Scope
    ) -> ClassType | InterfaceType | None:
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is None or symbol.declared_type is None:
                return None
            resolved = self._resolve_type(symbol.declared_type, scope)
            if isinstance(resolved, (ClassType, InterfaceType)):
                return resolved
            return None
        if isinstance(expression, ClassConstruction):
            return scope.classes.get(expression.class_name)
        return None

    def _require_field_visible(
        self,
        object_expr: Expression,
        field_name: str,
        location: SourceLocation,
        scope: Scope,
    ) -> None:
        owner = self._expression_class_type(object_expr, scope)
        if owner is None or field_name not in owner.private_fields:
            return
        if self._enclosing_class is not None and self._enclosing_class.class_id == owner.class_id:
            return
        raise SemanticError(
            f"Field '{field_name}' is private on {owner.name}",
            location,
            help_text="Private fields are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _require_method_visible(
        self,
        object_expr: Expression,
        method_name: str,
        location: SourceLocation,
        scope: Scope,
        *,
        unbound: bool = False,
    ) -> None:
        if unbound:
            owner = self._bare_class_type(object_expr, scope)
        else:
            owner = self._expression_class_type(object_expr, scope)
        if owner is None:
            return
        is_private = (
            method_name in owner.private_methods or method_name in owner.private_type_methods
        )
        if not is_private:
            return
        if self._enclosing_class is not None and self._enclosing_class.class_id == owner.class_id:
            return
        raise SemanticError(
            f"Method '{method_name}' is private on {owner.name}",
            location,
            help_text="Private methods are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _require_getter_visible(
        self,
        object_expr: Expression,
        name: str,
        location: SourceLocation,
        scope: Scope,
    ) -> None:
        owner = self._expression_class_type(object_expr, scope)
        if owner is None or name not in owner.private_getters:
            return
        if self._enclosing_class is not None and self._enclosing_class.class_id == owner.class_id:
            return
        raise SemanticError(
            f"Getter '{name}' is private on {owner.name}",
            location,
            help_text="Private getters are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _require_setter_visible(
        self,
        object_expr: Expression,
        name: str,
        location: SourceLocation,
        scope: Scope,
    ) -> None:
        owner = self._expression_class_type(object_expr, scope)
        if owner is None or name not in owner.private_setters:
            return
        if self._enclosing_class is not None and self._enclosing_class.class_id == owner.class_id:
            return
        raise SemanticError(
            f"Setter '{name}' is private on {owner.name}",
            location,
            help_text="Private setters are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _check_positional_construction(
        self,
        class_type: ClassType,
        expression: CallExpression,
        scope: Scope,
    ) -> None:
        for argument in expression.arguments:
            if argument.name is not None:
                raise SemanticError(
                    f"Positional construction of '{class_type.name}' does not take keyword arguments",
                    expression.location,
                    help_text=f"Use '{class_type.name} {{ field: value, ... }}' for named fields.",
                    code="E3216",
                )
        field_names = list(class_type.fields.keys())
        n_args = len(expression.arguments)
        if n_args > len(field_names):
            raise SemanticError(
                f"Class '{class_type.name}' expects at most {len(field_names)} positional "
                f"argument(s), got {n_args}",
                expression.location,
                code="E3216",
            )
        for index, field_name in enumerate(field_names):
            if index < n_args:
                argument = expression.arguments[index]
                self._expression(argument.value, scope)
                self._check_typed_binding(
                    argument.value,
                    class_type.fields[field_name],
                    scope,
                    expression.location,
                    field_name,
                )
            elif field_name not in class_type.default_fields:
                raise SemanticError(
                    f"Class '{class_type.name}' is missing required field '{field_name}' "
                    f"in positional construction",
                    expression.location,
                    help_text="Pass a value for every field without a default, in declaration order.",
                    code="E3209",
                )

    def _class_method_type(self, expression: MemberExpression, scope: Scope) -> FunctionType | None:
        owner = self._expression_method_owner(expression.object, scope)
        if owner is None:
            return None
        return owner.methods.get(expression.name)

    def _bare_class_type(self, expression: Expression, scope: Scope) -> ClassType | None:
        """Class name used as a value path (`Point.length`), not an instance binding."""
        if not isinstance(expression, VariableExpression):
            return None
        if scope.resolve(expression.name) is not None:
            return None
        return scope.classes.get(expression.name)

    def _unbound_class_method_type(
        self, expression: MemberExpression, scope: Scope
    ) -> FunctionType | None:
        class_type = self._bare_class_type(expression.object, scope)
        if class_type is None:
            return None
        type_method = class_type.type_methods.get(expression.name)
        if type_method is not None:
            return type_method
        method = class_type.methods.get(expression.name)
        if method is None:
            return None
        return FunctionType(
            method.location,
            [class_type, *method.param_types],
            method.return_type,
            method.variadic,
        )

    def _function_body(self, statement: FunctionDeclaration, scope: Scope) -> None:
        self._analyze_callable(
            statement.parameters,
            statement.body,
            statement.inline,
            statement.return_type,
            statement.location,
            statement.name,
            scope,
        )
        symbol = scope.resolve(statement.name)
        if symbol is not None and symbol.kind == SymbolKind.FUNCTION:
            symbol.param_types = [parameter.type for parameter in statement.parameters]
            symbol.param_defaults = [parameter.default is not None for parameter in statement.parameters]
            symbol.declared_type = statement.return_type

    def _analyze_callable(
        self,
        parameters: list[Parameter],
        body: list[Statement] | Expression,
        inline: bool,
        return_type: TypeAnnotation | None,
        location: SourceLocation,
        name: str,
        scope: Scope,
    ) -> None:
        for parameter in parameters:
            parameter.type = self._resolve_type(parameter.type, scope)

        has_return = self._contains_return(body)
        if has_return and return_type is None:
            kind = "lambda" if name == "<lambda>" else f"function '{name}'"
            raise SemanticError(
                f"Return type annotation required for {kind} because it contains a return statement",
                location,
                code="E1009",
            )

        function_scope = Scope(scope, is_function=True)
        for parameter in parameters:
            if parameter.default is not None:
                self._expression(parameter.default, function_scope)
            if parameter.pattern is not None:
                self._resolve_pattern_types(parameter.pattern, scope)
                self._define_pattern(
                    parameter.pattern,
                    function_scope,
                    const=parameter.const,
                    location=parameter.location,
                )
            else:
                function_scope.define(
                    Symbol(
                        parameter.name,
                        SymbolKind.VARIABLE,
                        parameter.location,
                        parameter.type,
                        mutable=not parameter.const,
                        const=parameter.const,
                    )
                )

        self._return_types.append(return_type)
        self._function_names.append(name)
        try:
            if inline:
                assert isinstance(body, Expression)
                self._expression(body, function_scope)
                self._escape(body, function_scope)
                self._check_typed_binding(body, return_type, function_scope, location, "return value")
            else:
                assert isinstance(body, list)
                self._statements(body, function_scope)
        finally:
            self._return_types.pop()
            self._function_names.pop()

    def _expression(self, expression: Expression, scope: Scope) -> None:
        if isinstance(expression, VariableExpression):
            if scope.resolve(expression.name) is None:
                init_hint = None
                if (
                    self._initializing_binding is not None
                    and self._initializing_binding[0] == expression.name
                    and expression.location.line > self._initializing_binding[1]
                ):
                    decl_line = self._initializing_binding[1]
                    init_hint = (
                        f"'{expression.name}' is still being initialized from line {decl_line}: "
                        "a line starting with '(' or '[' continues the previous expression. "
                        f"Add ';' at the end of line {decl_line} to start a new statement."
                    )
                hint = did_you_mean(expression.name, scope.known_names())
                peeled = _peeled_import_hint(expression.name)
                raise SemanticError(
                    f"Variable '{expression.name}' is not defined",
                    expression.location,
                    help_text=init_hint or peeled or hint or "Declare the variable with a type before using it.",
                    code="E1002",
                )
        elif isinstance(expression, BinaryExpression):
            self._expression(expression.left, scope)
            self._expression(expression.right, scope)
            self._check_binary_static(expression, scope)
        elif isinstance(expression, UnaryExpression):
            self._expression(expression.operand, scope)
        elif isinstance(expression, CallExpression):
            if isinstance(expression.callee, VariableExpression):
                symbol = scope.resolve(expression.callee.name)
                class_type = scope.classes.get(expression.callee.name)
                if symbol is None and class_type is not None:
                    self._check_positional_construction(class_type, expression, scope)
                elif symbol is None:
                    hint = did_you_mean(expression.callee.name, scope.known_names())
                    peeled = _peeled_import_hint(expression.callee.name)
                    raise SemanticError(
                        f"Function '{expression.callee.name}' is not defined",
                        expression.location,
                        help_text=peeled
                        or hint
                        or "Define the function with 'fn name(...) { ... }' before calling it.",
                        code="E1010",
                    )
                elif symbol.kind == SymbolKind.FUNCTION:
                    self._check_call_arity(symbol, expression, scope)
                elif symbol.kind == SymbolKind.VARIABLE:
                    declared = symbol.declared_type
                    if isinstance(declared, FunctionType):
                        self._check_function_type_arity(declared, expression)
                    elif isinstance(declared, UnionType):
                        fn_members = [m for m in declared.members if isinstance(m, FunctionType)]
                        if any(isinstance(m, TypeName) and m.name == "dynamic" for m in declared.members):
                            pass
                        elif len(fn_members) == 1:
                            self._check_function_type_arity(fn_members[0], expression)
                        elif not fn_members:
                            raise SemanticError(
                                f"Cannot call '{expression.callee.name}' because it is not a function",
                                expression.location,
                                code="E1014",
                            )
                    elif not (isinstance(declared, TypeName) and declared.name == "dynamic"):
                        raise SemanticError(
                            f"Cannot call '{expression.callee.name}' because it is not a function",
                            expression.location,
                            code="E1014",
                        )
                else:
                    raise SemanticError(
                        f"Cannot call '{expression.callee.name}' because it is not a function",
                        expression.location,
                        code="E1014",
                    )
            elif isinstance(expression.callee, MemberExpression):
                unbound = self._unbound_class_method_type(expression.callee, scope)
                if unbound is not None:
                    self._require_method_visible(
                        expression.callee.object,
                        expression.callee.name,
                        expression.location,
                        scope,
                        unbound=True,
                    )
                    self._check_function_type_arity(unbound, expression)
                else:
                    bare = self._bare_class_type(expression.callee.object, scope)
                    if bare is not None:
                        candidates = list(bare.methods) + list(bare.type_methods)
                        hint = did_you_mean(expression.callee.name, candidates)
                        raise SemanticError(
                            f"Unknown method '{expression.callee.name}' on {bare.name}",
                            expression.location,
                            help_text=hint,
                            code="E2704",
                        )
                    self._expression(expression.callee.object, scope)
                    owner = self._expression_method_owner(expression.callee.object, scope)
                    if (
                        isinstance(owner, ClassType)
                        and expression.callee.name in owner.type_methods
                    ):
                        raise SemanticError(
                            f"Type method '{expression.callee.name}' must be called as "
                            f"'{owner.name}.{expression.callee.name}(...)'",
                            expression.location,
                            help_text="Type methods have no 'this'; call them on the class name.",
                            code="E3213",
                        )
                    method_type = self._class_method_type(expression.callee, scope)
                    if method_type is not None:
                        self._require_method_visible(
                            expression.callee.object,
                            expression.callee.name,
                            expression.location,
                            scope,
                        )
                        self._check_function_type_arity(method_type, expression)
            else:
                self._expression(expression.callee, scope)
            self._check_const_mutation_call(expression, scope)
            for argument in expression.arguments:
                self._expression(argument.value, scope)
            if isinstance(expression.callee, MemberExpression):
                self._check_method_static(expression.callee, scope, expression)
            self._forget_call_list_lengths(expression, scope)
        elif isinstance(expression, MemberExpression):
            unbound = self._unbound_class_method_type(expression, scope)
            if unbound is not None:
                self._require_method_visible(
                    expression.object,
                    expression.name,
                    expression.location,
                    scope,
                    unbound=True,
                )
            else:
                bare = self._bare_class_type(expression.object, scope)
                if bare is not None:
                    candidates = list(bare.methods) + list(bare.type_methods)
                    hint = did_you_mean(expression.name, candidates)
                    raise SemanticError(
                        f"Unknown method '{expression.name}' on {bare.name}",
                        expression.location,
                        help_text=hint,
                        code="E2704",
                    )
                self._expression(expression.object, scope)
                owner = self._expression_method_owner(expression.object, scope)
                if isinstance(owner, ClassType) and expression.name in owner.type_methods:
                    raise SemanticError(
                        f"Type method '{expression.name}' must be accessed as "
                        f"'{owner.name}.{expression.name}'",
                        expression.location,
                        help_text="Type methods have no 'this'; use the class name.",
                        code="E3213",
                    )
                if isinstance(owner, ClassType):
                    if expression.name in owner.methods:
                        self._require_method_visible(
                            expression.object,
                            expression.name,
                            expression.location,
                            scope,
                        )
                    elif expression.name in owner.getters:
                        self._require_getter_visible(
                            expression.object,
                            expression.name,
                            expression.location,
                            scope,
                        )
                    elif expression.name in owner.fields:
                        self._require_field_visible(
                            expression.object,
                            expression.name,
                            expression.location,
                            scope,
                        )
                    elif (
                        expression.name not in owner.setters
                        and expression.name != "clone"
                    ):
                        candidates = (
                            list(owner.fields)
                            + list(owner.methods)
                            + list(owner.getters)
                        )
                        raise SemanticError(
                            f"Unknown field '{expression.name}' on {owner.name}",
                            expression.location,
                            help_text=did_you_mean(expression.name, candidates),
                            code="E2704",
                        )
        elif isinstance(expression, ClassConstruction):
            class_type = scope.classes.get(expression.class_name)
            if class_type is None:
                raise SemanticError(
                    f"Unknown class '{expression.class_name}'",
                    expression.location,
                    help_text="Declare the class with 'class Name { ... }' before constructing it.",
                    code="E3211",
                )
            provided = {name for name, _ in expression.fields}
            for field_name in class_type.fields:
                if field_name not in provided and field_name not in class_type.default_fields:
                    raise SemanticError(
                        f"Class '{expression.class_name}' is missing required field '{field_name}'",
                        expression.location,
                        help_text="Class construction requires every declared field without a default.",
                        code="E3209",
                    )
            for field_name, field_value in expression.fields:
                if field_name not in class_type.fields:
                    raise SemanticError(
                        f"Class '{expression.class_name}' does not allow extra field '{field_name}'",
                        expression.location,
                        help_text="Remove extra fields.",
                        code="E3208",
                    )
                self._expression(field_value, scope)
                self._escape(field_value, scope)
                self._check_typed_binding(
                    field_value,
                    class_type.fields[field_name],
                    scope,
                    expression.location,
                    field_name,
                )
        elif isinstance(expression, IndexExpression):
            self._expression(expression.target, scope)
            self._expression(expression.index, scope)
            self._check_index_static(expression, scope)
        elif isinstance(expression, IfExpression):
            self._require_feature("if", expression.location)
            self._expression(expression.condition, scope)
            self._expression(expression.then_branch, scope)
            self._expression(expression.else_branch, scope)
        elif isinstance(expression, SliceExpression):
            self._expression(expression.target, scope)
            if expression.start is not None:
                self._expression(expression.start, scope)
            if expression.end is not None:
                self._expression(expression.end, scope)
        elif isinstance(expression, RangeExpression):
            self._expression(expression.start, scope)
            self._expression(expression.end, scope)
            self._expression(expression.step, scope)
            self._check_range_bound(expression.start, "Range bound")
            self._check_range_bound(expression.end, "Range bound")
            self._check_range_bound(expression.step, "Range step")
        elif isinstance(expression, LambdaExpression):
            self._require_feature("function", expression.location)
            return_type = expression.return_type
            if return_type is not None:
                expression.return_type = self._resolve_type(return_type, scope)
            self._analyze_callable(
                expression.parameters,
                expression.body,
                expression.inline,
                expression.return_type,
                expression.location,
                "<lambda>",
                scope,
            )
        elif isinstance(expression, ListLiteral):
            self._require_feature("list", expression.location)
            for element in expression.elements:
                self._expression(element, scope)
                self._escape(element, scope)
        elif isinstance(expression, HashLiteral):
            self._require_feature("hash", expression.location)
            for pair in expression.pairs:
                self._expression(pair.value, scope)
                self._escape(pair.value, scope)
        elif isinstance(expression, StringInterpolation):
            for part in expression.parts:
                self._expression(part, scope)
        elif isinstance(expression, (LiteralExpression, StringLiteralExpression)):
            return

    def _check_call_arity(self, symbol: Symbol, expression: CallExpression, scope: Scope) -> None:
        if symbol.builtin:
            self._check_builtin_call(symbol, expression)
            return
        if symbol.param_names is None:
            return
        parameters = self._parameters_from_symbol(symbol)
        try:
            # Arity / keyword validation only — defaults are placeholders here.
            bind_arguments(symbol.name, parameters, expression.arguments, expression.location)
        except ArgumentError as exc:
            raise SemanticError(exc.message, expression.location, help_text=exc.help_text, code=exc.code) from exc
        self._function_names.append(symbol.name)
        try:
            self._check_call_argument_types(symbol, expression, scope, parameters)
        finally:
            self._function_names.pop()

    def _check_call_argument_types(self, symbol: Symbol, expression: CallExpression, scope: Scope, parameters) -> None:
        types = symbol.param_types or []
        type_by_name = {
            name: types[index]
            for index, name in enumerate(symbol.param_names)
            if index < len(types)
        }
        required = [parameter for parameter in parameters if not parameter.variadic]
        variadic = next((parameter for parameter in parameters if parameter.variadic), None)
        positional_index = 0
        # Only type-check values from the call site. Synthetic default placeholders
        # are LiteralExpression(None) and must not be checked as void.
        for argument in expression.arguments:
            if argument.name is not None:
                # Keyword for a variadic param supplies the whole rest list, not
                # one element — skip the element-type check (runtime still validates).
                if variadic is not None and argument.name == variadic.name:
                    continue
                expected = type_by_name.get(argument.name)
                if expected is not None:
                    self._check_typed_binding(
                        argument.value,
                        expected,
                        scope,
                        expression.location,
                        f"argument '{argument.name}'",
                    )
                continue
            if positional_index < len(required):
                parameter = required[positional_index]
                positional_index += 1
                expected = type_by_name.get(parameter.name)
                if expected is not None:
                    self._check_typed_binding(
                        argument.value,
                        expected,
                        scope,
                        expression.location,
                        f"argument '{parameter.name}'",
                    )
                continue
            if variadic is not None:
                expected = type_by_name.get(variadic.name)
                if expected is not None:
                    self._check_typed_binding(
                        argument.value,
                        expected,
                        scope,
                        expression.location,
                        f"argument '{variadic.name}'",
                    )

    def _check_function_type_arity(self, function_type: FunctionType, expression: CallExpression) -> None:
        if any(argument.name for argument in expression.arguments):
            return
        count = len(expression.arguments)
        expected = len(function_type.param_types)
        if function_type.variadic:
            minimum = max(0, expected - 1)
            if count < minimum:
                raise SemanticError(
                    f"Function value expected at least {minimum} argument(s), got {count}",
                    expression.location,
                    code="E2205",
                )
            return
        if count != expected:
            noun = "argument" if expected == 1 else "arguments"
            if count > expected:
                raise SemanticError(
                    f"Function value expected at most {expected} {noun}, got {count}",
                    expression.location,
                    code="E2202",
                )
            raise SemanticError(
                f"Function value expected {expected} {noun}, got {count}",
                expression.location,
                code="E2205",
            )

    def _check_typed_binding(
        self,
        expression: Expression,
        expected: TypeAnnotation | None,
        scope: Scope,
        location: SourceLocation,
        name: str,
    ) -> None:
        if expected is None:
            return
        if isinstance(expected, FunctionType):
            self._check_function_value_assignable(expression, expected, scope, location, name)
            return
        if isinstance(expected, UnionType):
            fn_members = [m for m in expected.members if isinstance(m, FunctionType)]
            if fn_members and self._function_signature_of(expression, scope) is not None:
                if any(
                    self._function_value_matches(expression, member, scope) for member in fn_members
                ):
                    return
                non_fn = [m for m in expected.members if not isinstance(m, FunctionType)]
                if not non_fn:
                    raise SemanticError(
                        self._mismatch_message("fn", format_type(expected), name),
                        location,
                        code="E2001",
                    )
            self._check_value_against_type(expression, expected, scope, location, name)
            return
        self._check_value_against_type(expression, expected, scope, location, name)

    def _function_value_matches(
        self,
        expression: Expression,
        expected: FunctionType,
        scope: Scope,
    ) -> bool:
        signature = self._function_signature_of(expression, scope)
        if signature is None:
            return False
        param_types, param_defaults, variadic, return_type, from_builtin = signature
        if from_builtin:
            actual = FunctionType(
                expected.location,
                param_types,
                return_type if return_type is not None else TypeName(expected.location, "dynamic"),
                variadic,
            )
            return builtin_fn_assignable(actual, expected)
        return function_signature_assignable(param_types, param_defaults, variadic, return_type, expected)

    def _check_function_value_assignable(
        self,
        expression: Expression,
        expected: FunctionType,
        scope: Scope,
        location: SourceLocation,
        name: str,
    ) -> None:
        if self._function_value_matches(expression, expected, scope):
            return
        signature = self._function_signature_of(expression, scope)
        if signature is None:
            return
        raise SemanticError(
            self._mismatch_message("fn", format_type(expected), name),
            location,
            code="E2001",
        )

    def _function_signature_of(
        self,
        expression: Expression,
        scope: Scope,
    ) -> tuple[list[TypeAnnotation], list[bool], bool, TypeAnnotation | None, bool] | None:
        if isinstance(expression, LambdaExpression):
            return (
                [parameter.type for parameter in expression.parameters],
                [parameter.default is not None for parameter in expression.parameters],
                any(parameter.variadic for parameter in expression.parameters),
                expression.return_type,
                False,
            )
        if isinstance(expression, MemberExpression):
            unbound = self._unbound_class_method_type(expression, scope)
            if unbound is not None:
                return (
                    list(unbound.param_types),
                    [False] * len(unbound.param_types),
                    unbound.variadic,
                    unbound.return_type,
                    False,
                )
            method_type = self._class_method_type(expression, scope)
            if method_type is not None:
                return (
                    list(method_type.param_types),
                    [False] * len(method_type.param_types),
                    method_type.variadic,
                    method_type.return_type,
                    False,
                )
            if expression.name in builtin_names():
                signature = builtin_method_fn_type(expression.name)
                param_types = list(signature.param_types)
                return (
                    param_types,
                    [False] * len(param_types),
                    signature.variadic,
                    signature.return_type,
                    True,
                )
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is None or symbol.kind != SymbolKind.FUNCTION:
                return None
            return (
                symbol.param_types or [],
                symbol.param_defaults or [False] * len(symbol.param_names or []),
                symbol.variadic,
                symbol.declared_type,
                symbol.builtin,
            )
        return None

    def _parameters_from_symbol(self, symbol: Symbol) -> list[Parameter]:
        names = symbol.param_names or []
        defaults = symbol.param_defaults or [False] * len(names)
        dummy_type = TypeName(symbol.location, "dynamic")
        dummy_default = LiteralExpression(symbol.location, None)
        parameters: list[Parameter] = []
        for index, name in enumerate(names):
            variadic = bool(symbol.variadic) and index == len(names) - 1
            has_default = defaults[index] if index < len(defaults) else False
            default = dummy_default if has_default and not variadic else None
            parameters.append(Parameter(name, dummy_type, symbol.location, default, variadic))
        return parameters

    def _check_builtin_call(self, symbol: Symbol, expression: CallExpression) -> None:
        try:
            resolve_builtin_args(symbol.name, expression.arguments, False, expression.location)
        except (ArgumentError, EchoTypeError) as exc:
            raise SemanticError(exc.message, expression.location, help_text=exc.help_text, code=exc.code) from exc
        try:
            check_builtin_arity(symbol.name, len(expression.arguments), False, expression.location)
        except ArgumentError as exc:
            raise SemanticError(exc.message, expression.location, help_text=exc.help_text, code=exc.code) from exc
        if any(argument.name for argument in expression.arguments):
            return
        required = standalone_min_args(symbol.name)
        if required is None:
            return
        count = len(expression.arguments)
        if required == 0 and count > 0:
            raise SemanticError(f"{symbol.name}() takes no arguments", expression.location, code="E2807")
        if count < required:
            if symbol.name == "wait":
                message = "wait() requires a seconds argument"
                code = "E2608"
            elif symbol.name == "format":
                message = "format() requires a template string"
                code = "E2615"
            else:
                message = f"{symbol.name}() expected at least {required} argument(s)"
                code = "E2620"
            raise SemanticError(message, expression.location, code=code)

    def _collect_symbols(self, program: Program) -> ModuleSymbols:
        symbols = ModuleSymbols()
        declared: dict[str, Symbol] = {}
        pending: list[ExportDeclaration] = []

        def add(symbol: Symbol, exported: bool) -> None:
            if symbol.name in declared:
                existing = declared[symbol.name]
                kind = "function" if existing.kind == SymbolKind.FUNCTION else "name"
                raise SemanticError(
                    f"{kind.capitalize()} '{symbol.name}' is already declared",
                    symbol.location,
                    code="E1001",
                )
            declared[symbol.name] = symbol
            if exported:
                symbols.exports[symbol.name] = symbol
            else:
                symbols.private[symbol.name] = symbol

        for statement in program.statements:
            if isinstance(statement, ExportDeclaration):
                if isinstance(statement.declaration, FunctionDeclaration):
                    add(self._function_symbol(statement.declaration), True)
                elif isinstance(statement.declaration, VariableDeclaration):
                    add(self._variable_symbol(statement.declaration), True)
                elif isinstance(statement.declaration, ClassDeclaration):
                    symbols.classes[statement.declaration.name] = self._class_type(statement.declaration)
                elif isinstance(statement.declaration, InterfaceDeclaration):
                    symbols.interfaces[statement.declaration.name] = self._interface_type(statement.declaration)
                else:
                    pending.append(statement)
            elif isinstance(statement, FunctionDeclaration):
                add(self._function_symbol(statement), False)
            elif isinstance(statement, VariableDeclaration):
                add(self._variable_symbol(statement), False)
            elif isinstance(statement, ClassDeclaration):
                pass
            elif isinstance(statement, InterfaceDeclaration):
                pass
            elif isinstance(statement, DestructureDeclaration):
                for name_pattern in iter_name_patterns(statement.pattern):
                    declared = TypeName(name_pattern.location, "list") if name_pattern.rest else name_pattern.declared_type
                    add(
                        Symbol(
                            name_pattern.name,
                            SymbolKind.VARIABLE,
                            name_pattern.location,
                            declared,
                            mutable=not statement.const,
                            const=statement.const,
                        ),
                        False,
                    )

        for statement in pending:
            existing = declared.get(statement.name)
            if existing is None:
                raise SemanticError(
                    f"Cannot export '{statement.name}' because it is not declared",
                    statement.location,
                    code="E3101",
                )
            if statement.name in symbols.private:
                symbols.exports[statement.name] = symbols.private.pop(statement.name)
        return symbols

    def _function_declaration(self, statement: Statement) -> FunctionDeclaration | None:
        if isinstance(statement, FunctionDeclaration):
            return statement
        if isinstance(statement, ExportDeclaration) and isinstance(statement.declaration, FunctionDeclaration):
            return statement.declaration
        return None

    def _function_symbol(self, statement: FunctionDeclaration) -> Symbol:
        return Symbol(
            statement.name,
            SymbolKind.FUNCTION,
            statement.location,
            statement.return_type,
            param_count=len(statement.parameters),
            param_names=[parameter.name for parameter in statement.parameters],
            param_types=[parameter.type for parameter in statement.parameters],
            param_defaults=[parameter.default is not None for parameter in statement.parameters],
            variadic=any(parameter.variadic for parameter in statement.parameters),
        )

    def _variable_symbol(self, statement: VariableDeclaration) -> Symbol:
        return Symbol(
            statement.name,
            SymbolKind.VARIABLE,
            statement.location,
            statement.declared_type,
            mutable=not statement.const,
            const=statement.const,
        )

    def _class_type(self, statement: ClassDeclaration) -> ClassType:
        methods: dict[str, FunctionType] = {}
        type_methods: dict[str, FunctionType] = {}
        private_methods: set[str] = set()
        private_type_methods: set[str] = set()
        for method in statement.methods:
            return_type = method.return_type or TypeName(method.location, "void")
            if method.parameters and method.parameters[0].name == "this":
                rest = method.parameters[1:]
                methods[method.name] = FunctionType(
                    method.location,
                    [parameter.type for parameter in rest],
                    return_type,
                    any(parameter.variadic for parameter in rest),
                )
                if method.private:
                    private_methods.add(method.name)
            else:
                type_methods[method.name] = FunctionType(
                    method.location,
                    [parameter.type for parameter in method.parameters],
                    return_type,
                    any(parameter.variadic for parameter in method.parameters),
                )
                if method.private:
                    private_type_methods.add(method.name)
        getters: dict[str, FunctionType] = {}
        setters: dict[str, FunctionType] = {}
        private_getters: set[str] = set()
        private_setters: set[str] = set()
        for getter in statement.getters:
            return_type = getter.return_type or TypeName(getter.location, "void")
            getters[getter.name] = FunctionType(getter.location, [], return_type, False)
            if getter.private:
                private_getters.add(getter.name)
        for setter in statement.setters:
            value_type = setter.parameters[1].type
            setters[setter.name] = FunctionType(
                setter.location,
                [value_type],
                TypeName(setter.location, "void"),
                False,
            )
            if setter.private:
                private_setters.add(setter.name)
        return ClassType(
            statement.location,
            statement.name,
            {field.name: field.type for field in statement.fields},
            methods,
            frozenset(field.name for field in statement.fields if field.default is not None),
            type_methods,
            id(statement),
            frozenset(field.name for field in statement.fields if field.private),
            frozenset(private_methods),
            frozenset(private_type_methods),
            getters,
            setters,
            frozenset(private_getters),
            frozenset(private_setters),
        )

    def _interface_type(self, statement: InterfaceDeclaration) -> InterfaceType:
        methods: dict[str, FunctionType] = {}
        for method in statement.methods:
            rest = method.parameters[1:]
            methods[method.name] = FunctionType(
                method.location,
                [parameter.type for parameter in rest],
                method.return_type,
                any(parameter.variadic for parameter in rest),
            )
        return InterfaceType(statement.location, statement.name, methods)

    def _imported_symbol(self, exported: Symbol, statement: ImportDeclaration) -> Symbol:
        return Symbol(
            exported.name,
            exported.kind,
            statement.location,
            exported.declared_type,
            mutable=False,
            param_count=exported.param_count,
            param_names=exported.param_names,
            param_types=exported.param_types,
            param_defaults=exported.param_defaults,
            variadic=exported.variadic,
            imported=True,
            const=exported.const,
        )

    def _record(self, symbol: Symbol, *, exported: bool = False) -> None:
        if symbol.imported:
            self.module_symbols.imports[symbol.name] = symbol
        elif exported:
            self.module_symbols.exports[symbol.name] = symbol
        else:
            self.module_symbols.private[symbol.name] = symbol

    def _require_module_scope(self, scope: Scope, statement: Statement, construct: str) -> None:
        if scope.parent is not None:
            raise SemanticError(
                f"'{construct}' can only appear at module scope",
                statement.location,
                code="E3100",
            )

    def _export_statement(self, statement: ExportDeclaration, scope: Scope) -> None:
        self._require_module_scope(scope, statement, "export")
        if isinstance(statement.declaration, VariableDeclaration):
            self._statement(statement.declaration, scope)
            self._mark_exported(statement.name, statement)
            return
        if isinstance(statement.declaration, ClassDeclaration):
            self._class_declaration(statement.declaration, scope, exported=True)
            return
        if isinstance(statement.declaration, InterfaceDeclaration):
            self._interface_declaration(statement.declaration, scope, exported=True)
            return
        self._pending_exports.append(statement)

    def _bind_import(self, statement: ImportDeclaration, scope: Scope) -> None:
        self._require_module_scope(scope, statement, "import")
        dependency = self._dependencies.get(statement.module)
        if dependency is None:
            raise SemanticError(
                f"Cannot import '{statement.name}' from '{statement.module}'",
                statement.location,
                code="E3104",
            )
        class_type = dependency.classes.get(statement.name)
        if class_type is not None:
            scope.classes[statement.name] = class_type
            register_class_methods(statement.name, class_type.methods)
            return
        interface_type = dependency.interfaces.get(statement.name)
        if interface_type is not None:
            scope.interfaces[statement.name] = interface_type
            return
        exported = dependency.exports.get(statement.name)
        if exported is None:
            if statement.name in dependency.private:
                raise SemanticError(
                    f"Cannot import '{statement.name}' from '{statement.module}' because it is not exported",
                    statement.location,
                    code="E3102",
                )
            raise SemanticError(
                f"Cannot import '{statement.name}' from '{statement.module}' because it does not exist",
                statement.location,
                code="E3103",
            )
        bound = self._imported_symbol(exported, statement)
        scope.define(bound)
        self._record(bound)

    def _resolve_pending_exports(self) -> None:
        for statement in self._pending_exports:
            self._mark_exported(statement.name, statement)
        self._pending_exports = []

    def _mark_exported(self, name: str, statement: ExportDeclaration) -> None:
        if name in self.module_symbols.exports:
            return
        if name in self.module_symbols.imports:
            raise SemanticError(
                f"Cannot re-export imported name '{name}'",
                statement.location,
                code="E3101",
            )
        symbol = self.module_symbols.private.pop(name, None)
        if symbol is None:
            raise SemanticError(
                f"Cannot export '{name}' because it is not declared",
                statement.location,
                code="E3101",
            )
        self.module_symbols.exports[name] = symbol

    def _resolve_pattern_types(self, pattern: Pattern, scope: Scope) -> None:
        if isinstance(pattern, NamePattern):
            if pattern.declared_type is not None:
                pattern.declared_type = self._resolve_type(pattern.declared_type, scope)
            return
        if isinstance(pattern, ListPattern):
            for element in pattern.elements:
                self._resolve_pattern_types(element, scope)
            return
        if isinstance(pattern, HashPattern):
            for field in pattern.fields:
                self._resolve_pattern_types(field, scope)

    def _binding_type(self, pattern: NamePattern) -> TypeAnnotation:
        if pattern.rest:
            container = pattern.rest_container or "list"
            return TypeName(pattern.location, container)
        assert pattern.declared_type is not None
        return pattern.declared_type

    def _define_pattern(self, pattern: Pattern, scope: Scope, *, const: bool, location: SourceLocation) -> None:
        for name_pattern in iter_name_patterns(pattern):
            declared = self._binding_type(name_pattern)
            symbol = Symbol(
                name_pattern.name,
                SymbolKind.VARIABLE,
                name_pattern.location,
                declared,
                mutable=not const,
                const=const,
            )
            scope.define(symbol)
            if scope.parent is None:
                self._record(symbol)

    def _assign_pattern(self, pattern: Pattern, scope: Scope, statement: Statement) -> None:
        for name_pattern in iter_name_patterns(pattern):
            self._require_assignable(name_pattern.name, statement, scope)
            self._forget_constant(scope, name_pattern.name)

    def _check_pattern_against_value(
        self,
        pattern: Pattern,
        value: Expression,
        location: SourceLocation,
        scope: Scope,
    ) -> None:
        if isinstance(pattern, ListPattern):
            if isinstance(value, HashLiteral) or isinstance(value, StringLiteralExpression):
                raise SemanticError(
                    "List destructuring expected a list",
                    location,
                    code="E3206",
                )
            if isinstance(value, LiteralExpression) and not isinstance(value.value, list):
                raise SemanticError(
                    "List destructuring expected a list",
                    location,
                    code="E3206",
                )
            if not isinstance(value, ListLiteral):
                return
            fixed = list_pattern_fixed(pattern)
            rest = list_pattern_rest(pattern)
            actual = len(value.elements)
            if rest is None:
                if actual != len(fixed):
                    raise SemanticError(
                        f"List destructuring expected {len(fixed)} element(s), got {actual}",
                        location,
                        code="E3205",
                    )
            elif actual < len(fixed):
                raise SemanticError(
                    f"List destructuring expected at least {len(fixed)} element(s), got {actual}",
                    location,
                    code="E3205",
                )
            for element_pattern, element_value in zip(fixed, value.elements):
                self._check_pattern_against_value(element_pattern, element_value, location, scope)
            return
        if isinstance(pattern, HashPattern):
            if isinstance(value, ListLiteral) or isinstance(value, StringLiteralExpression):
                raise SemanticError(
                    "Hash destructuring expected a hash",
                    location,
                    code="E3207",
                )
            if isinstance(value, LiteralExpression) and not isinstance(value.value, dict):
                raise SemanticError(
                    "Hash destructuring expected a hash",
                    location,
                    code="E3207",
                )
            if not isinstance(value, HashLiteral):
                source = scope.resolve(value.name) if isinstance(value, VariableExpression) else None
                source_type = source.declared_type if source is not None else None
                if isinstance(source_type, ObjectType):
                    for field in hash_pattern_fixed(pattern):
                        expected = field.declared_type
                        actual = source_type.fields.get(field.source_key())
                        if (
                            expected is not None
                            and actual is not None
                            and not type_assignable(actual, expected)
                        ):
                            raise SemanticError(
                                self._mismatch_message(format_type(actual), format_type(expected), field.name),
                                location,
                                help_text="An open hash type is not assignable to an exact type "
                                "(it might have extra fields).",
                                code="E2001",
                            )
                return
            keys = {pair.key for pair in value.pairs}
            pairs = {pair.key: pair.value for pair in value.pairs}
            fixed = hash_pattern_fixed(pattern)
            for field in fixed:
                source_key = field.source_key()
                if source_key not in keys:
                    raise SemanticError(
                        f"Key '{source_key}' not found in hash",
                        location,
                        code="E2711",
                    )
                self._check_pattern_field_type(field, pairs[source_key], location, scope)
            return
        if isinstance(pattern, NamePattern):
            self._check_pattern_field_type(pattern, value, location, scope)

    def _check_pattern_field_type(
        self,
        field: NamePattern,
        value: Expression,
        location: SourceLocation,
        scope: Scope,
    ) -> None:
        expected = field.declared_type
        if expected is None:
            symbol = scope.resolve(field.name)
            expected = symbol.declared_type if symbol is not None else None
        if expected is None:
            return
        self._check_value_against_type(value, expected, scope, location, field.name)

    def _check_value_against_type(
        self,
        expression: Expression,
        expected: TypeAnnotation | None,
        scope: Scope,
        location: SourceLocation,
        name: str,
    ) -> None:
        if expected is None:
            return
        if isinstance(expected, UnionType):
            self._check_value_against_union(expression, expected, scope, location, name)
            return
        if isinstance(expected, TypeName) and expected.name == "dynamic":
            return
        # Object / exact shapes need field-level checks — not a coarse "hash" label.
        if isinstance(expected, ObjectType):
            if isinstance(expression, HashLiteral):
                self._check_hash_literal_against_object(expression, expected, scope, location, name)
                return
            if isinstance(expression, VariableExpression):
                symbol = scope.resolve(expression.name)
                if symbol is None or symbol.declared_type is None:
                    return
                if type_assignable(symbol.declared_type, expected):
                    return
                if isinstance(symbol.declared_type, ObjectType):
                    raise SemanticError(
                        self._mismatch_message(format_type(symbol.declared_type), format_type(expected), name),
                        location,
                        help_text="An open hash type is not assignable to an exact type (it might have extra fields).",
                        code="E2001",
                    )
            return
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is not None and symbol.declared_type is not None:
                actual = self._resolve_type(symbol.declared_type, scope)
                if isinstance(actual, TypeName) and actual.name == "dynamic":
                    return
                if type_assignable(actual, expected):
                    return
                raise SemanticError(
                    self._mismatch_message(format_type(actual), format_type(expected), name),
                    location,
                    code="E2001",
                )
        inferred = self._inferred_value_type(expression)
        if inferred is not None:
            if type_assignable(inferred, expected):
                return
            raise SemanticError(
                self._mismatch_message(format_type(inferred), format_type(expected), name),
                location,
                code="E2001",
            )

    def _inferred_value_type(self, expression: Expression) -> TypeAnnotation | None:
        """Best-effort static type for literals (and similar) so ``elang check`` can catch mismatches."""
        if isinstance(expression, LiteralExpression):
            value = expression.value
            if isinstance(value, bool):
                return TypeName(expression.location, "bool")
            if isinstance(value, int):
                return TypeName(expression.location, "int")
            if isinstance(value, float):
                return TypeName(expression.location, "float")
            if value is None:
                return TypeName(expression.location, "void")
            return None
        if isinstance(expression, (StringLiteralExpression, StringInterpolation)):
            return TypeName(expression.location, "str")
        if isinstance(expression, ListLiteral):
            return TypeName(expression.location, "list")
        if isinstance(expression, HashLiteral):
            return TypeName(expression.location, "hash")
        if isinstance(expression, IfExpression):
            then_type = self._inferred_value_type(expression.then_branch)
            else_type = self._inferred_value_type(expression.else_branch)
            if then_type is None or else_type is None:
                return None
            if (
                isinstance(then_type, TypeName)
                and isinstance(else_type, TypeName)
                and then_type.name == else_type.name
            ):
                return TypeName(expression.location, then_type.name)
            return TypeName(expression.location, "dynamic")
        return None

    def _infer_declaration_type(self, expression: Expression, scope: Scope) -> TypeAnnotation | None:
        """Infer a binding type for `name = expr` declarations (X1). Rejects null."""
        if isinstance(expression, LiteralExpression) and expression.value is None:
            return None
        if isinstance(expression, ClassConstruction):
            class_type = scope.classes.get(expression.class_name)
            return class_type
        inferred = self._inferred_value_type(expression)
        if isinstance(inferred, TypeName) and inferred.name == "void":
            return None
        return inferred

    def _check_value_against_union(
        self,
        expression: Expression,
        expected: UnionType,
        scope: Scope,
        location: SourceLocation,
        name: str,
    ) -> None:
        if isinstance(expression, HashLiteral):
            object_members = [m for m in expected.members if isinstance(m, ObjectType)]
            accepts_hash = any(
                isinstance(m, TypeName) and m.name in {"dynamic", "hash"} for m in expected.members
            )
            if accepts_hash:
                return
            if not object_members:
                return
            errors: list[SemanticError] = []
            for member in object_members:
                try:
                    self._check_hash_literal_against_object(expression, member, scope, location, name)
                    return
                except SemanticError as exc:
                    errors.append(exc)
            other_members = [
                m
                for m in expected.members
                if not isinstance(m, ObjectType)
                and not (isinstance(m, TypeName) and m.name in {"dynamic", "hash"})
            ]
            if other_members:
                raise SemanticError(
                    self._mismatch_message("hash", format_type(expected), name),
                    location,
                    code="E2001",
                )
            if errors and all(exc.code in {"E3208", "E3209"} for exc in errors):
                raise errors[0]
            raise SemanticError(
                self._mismatch_message("hash", format_type(expected), name),
                location,
                code="E2001",
            )
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is None or symbol.declared_type is None:
                return
            if type_assignable(symbol.declared_type, expected):
                return
            if isinstance(symbol.declared_type, (ObjectType, UnionType)):
                raise SemanticError(
                    self._mismatch_message(format_type(symbol.declared_type), format_type(expected), name),
                    location,
                    code="E2001",
                )
            return
        inferred = self._inferred_value_type(expression)
        if inferred is not None:
            if type_assignable(inferred, expected):
                return
            raise SemanticError(
                self._mismatch_message(format_type(inferred), format_type(expected), name),
                location,
                code="E2001",
            )

    def _check_hash_literal_against_object(
        self,
        expression: HashLiteral,
        expected: ObjectType,
        scope: Scope,
        location: SourceLocation,
        name: str,
    ) -> None:
        keys = {pair.key for pair in expression.pairs}
        if expected.exact:
            for field_name in expected.fields:
                if field_name not in keys:
                    raise SemanticError(
                        f"Exact type {format_type(expected)} is missing required field '{field_name}'",
                        location,
                        help_text="Exact types require every listed field.",
                        code="E3209",
                    )
            for pair in expression.pairs:
                if pair.key not in expected.fields:
                    raise SemanticError(
                        f"Exact type {format_type(expected)} does not allow extra field '{pair.key}'",
                        location,
                        help_text="Remove extra fields, or use an open hash type { ... } if extras are allowed.",
                        code="E3208",
                    )
        for pair in expression.pairs:
            field_type = expected.fields.get(pair.key)
            if field_type is not None:
                self._check_value_against_type(pair.value, field_type, scope, location, f"{name}.{pair.key}")

    def _require_assignable(self, name: str, statement: Statement, scope: Scope) -> None:
        symbol = scope.resolve(name)
        if symbol is not None and symbol.const:
            raise SemanticError(
                f"Cannot reassign const binding '{name}'",
                statement.location,
                help_text=f"'{name}' is declared with const.",
                code="E3201",
            )
        if symbol is not None and not symbol.mutable:
            raise SemanticError(
                f"Cannot rebind imported name '{name}'",
                statement.location,
                code="E3106",
            )
        self._require_variable(name, statement, scope)

    def _require_outer_mut(self, name: str, node: Statement | Expression, scope: Scope) -> None:
        """Mirror runtime ``use mut`` for same-module outer bindings (Model A).

        Cross-module ``import`` bindings are not covered by ``use mut`` — mutating
        an imported collection shares object identity (see module-semantics §8).
        """
        function = scope.enclosing_function()
        if function is None:
            return
        owner = scope.binding_scope(name)
        if owner is None or owner.is_within(function):
            return
        symbol = scope.resolve(name)
        if symbol is not None and symbol.imported:
            return
        if name in function.mutable_imports:
            return
        raise SemanticError(
            f"Cannot modify outer variable '{name}' without 'use mut'",
            node.location,
            help_text=f"Use 'use mut {name};' inside the function before mutating that outer variable.",
            code="E2003",
        )

    def _require_not_const_mutation(self, name: str, node: Statement | Expression, scope: Scope) -> None:
        symbol = scope.resolve(name)
        if symbol is not None and symbol.const:
            raise SemanticError(
                f"Cannot mutate const binding '{name}'",
                node.location,
                help_text=f"'{name}' is declared with const and cannot be changed in place.",
                code="E3202",
            )

    def _check_range_bound(self, expression: Expression, label: str) -> None:
        if isinstance(expression, LiteralExpression):
            value = expression.value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SemanticError(
                    f"{label} must be convertible to int",
                    expression.location,
                    help_text="Range and for-loop bounds must be numeric (int or float).",
                    code="E1015",
                )
            return
        if isinstance(expression, (StringLiteralExpression, ListLiteral, HashLiteral, LambdaExpression)):
            raise SemanticError(
                f"{label} must be convertible to int",
                expression.location,
                help_text="Range and for-loop bounds must be numeric (int or float).",
                code="E1015",
            )

    def _check_const_mutation_call(self, expression: CallExpression, scope: Scope) -> None:
        callee = expression.callee
        method: str | None = None
        target_name: str | None = None
        if isinstance(callee, MemberExpression) and callee.name in MUTATING_METHODS:
            method = callee.name
            if isinstance(callee.object, VariableExpression):
                target_name = callee.object.name
        elif isinstance(callee, VariableExpression) and callee.name in MUTATING_METHODS:
            method = callee.name
            if expression.arguments:
                argument = expression.arguments[0]
                if argument.name is None and isinstance(argument.value, VariableExpression):
                    target_name = argument.value.name
        if method is None or target_name is None:
            return
        symbol = scope.resolve(target_name)
        if symbol is not None and method == "reverse" and isinstance(symbol.declared_type, TypeName) and symbol.declared_type.name == "str":
            return
        self._require_not_const_mutation(target_name, expression, scope)
        self._require_outer_mut(target_name, expression, scope)

    def _require_variable(self, name: str, statement: Statement, scope: Scope) -> None:
        symbol = scope.resolve(name)
        if symbol is None or symbol.kind != SymbolKind.VARIABLE:
            hint = did_you_mean(name, scope.known_names())
            raise SemanticError(
                f"Variable '{name}' is not declared",
                statement.location,
                help_text=hint or 'Declare variables with a type before assigning, e.g. name: str = "Echo";',
                code="E1011",
            )

    def _type_alias(self, statement: TypeAliasStatement, scope: Scope) -> None:
        if statement.name in scope.type_aliases:
            raise SemanticError(f"Type alias '{statement.name}' is already defined", statement.location, code="E1012")
        if statement.name in scope.classes:
            raise SemanticError(
                f"Cannot define type alias '{statement.name}' because a class with that name exists",
                statement.location,
                code="E1012",
            )
        if statement.name in scope.interfaces:
            raise SemanticError(
                f"Cannot define type alias '{statement.name}' because an interface with that name exists",
                statement.location,
                code="E1012",
            )
        resolved = self._resolve_type(statement.target, scope)
        scope.type_aliases[statement.name] = resolved
        statement.target = resolved

    def _class_declaration(self, statement: ClassDeclaration, scope: Scope, *, exported: bool = False) -> None:
        self._require_module_scope(scope, statement, "class")
        if statement.getters or statement.setters:
            self._require_feature("property", statement.location)
        if statement.name in scope.classes:
            raise SemanticError(f"Class '{statement.name}' is already defined", statement.location, code="E1012")
        if statement.name in scope.interfaces:
            raise SemanticError(
                f"Cannot define class '{statement.name}' because an interface with that name exists",
                statement.location,
                code="E1012",
            )
        if statement.name in scope.type_aliases:
            raise SemanticError(
                f"Cannot define class '{statement.name}' because a type alias with that name exists",
                statement.location,
                code="E1012",
            )
        fields: dict[str, TypeAnnotation] = {}
        default_fields: set[str] = set()
        for field in statement.fields:
            fields[field.name] = self._resolve_type(field.type, scope)
            field.type = fields[field.name]
            if field.default is not None:
                default_fields.add(field.name)
                self._expression(field.default, scope)
                self._check_typed_binding(
                    field.default,
                    field.type,
                    scope,
                    field.location,
                    field.name,
                )
        class_type = ClassType(
            statement.location,
            statement.name,
            fields,
            {},
            frozenset(default_fields),
            class_id=id(statement),
            private_fields=frozenset(field.name for field in statement.fields if field.private),
        )
        scope.classes[statement.name] = class_type
        methods: dict[str, FunctionType] = {}
        type_methods: dict[str, FunctionType] = {}
        private_methods: set[str] = set()
        private_type_methods: set[str] = set()
        for method in statement.methods:
            is_instance = bool(method.parameters) and method.parameters[0].name == "this"
            if is_instance:
                this_param = method.parameters[0]
                this_param.type = class_type
                for parameter in method.parameters[1:]:
                    if parameter.pattern is None:
                        parameter.type = self._resolve_type(parameter.type, scope)
                if method.return_type is not None:
                    method.return_type = self._resolve_type(method.return_type, scope)
                rest = method.parameters[1:]
                return_type = method.return_type or TypeName(method.location, "void")
                methods[method.name] = FunctionType(
                    method.location,
                    [parameter.type for parameter in rest],
                    return_type,
                    any(parameter.variadic for parameter in rest),
                )
                if method.private:
                    private_methods.add(method.name)
            else:
                for parameter in method.parameters:
                    if parameter.pattern is None:
                        parameter.type = self._resolve_type(parameter.type, scope)
                if method.return_type is not None:
                    method.return_type = self._resolve_type(method.return_type, scope)
                return_type = method.return_type or TypeName(method.location, "void")
                type_methods[method.name] = FunctionType(
                    method.location,
                    [parameter.type for parameter in method.parameters],
                    return_type,
                    any(parameter.variadic for parameter in method.parameters),
                )
                if method.private:
                    private_type_methods.add(method.name)
        class_type.methods = methods
        class_type.type_methods = type_methods
        class_type.private_methods = frozenset(private_methods)
        class_type.private_type_methods = frozenset(private_type_methods)
        getters: dict[str, FunctionType] = {}
        setters: dict[str, FunctionType] = {}
        private_getters: set[str] = set()
        private_setters: set[str] = set()
        for getter in statement.getters:
            this_param = getter.parameters[0]
            this_param.type = class_type
            if getter.return_type is not None:
                getter.return_type = self._resolve_type(getter.return_type, scope)
            return_type = getter.return_type or TypeName(getter.location, "void")
            getters[getter.name] = FunctionType(getter.location, [], return_type, False)
            if getter.private:
                private_getters.add(getter.name)
        for setter in statement.setters:
            this_param = setter.parameters[0]
            this_param.type = class_type
            value_param = setter.parameters[1]
            value_param.type = self._resolve_type(value_param.type, scope)
            setters[setter.name] = FunctionType(
                setter.location,
                [value_param.type],
                TypeName(setter.location, "void"),
                False,
            )
            if setter.private:
                private_setters.add(setter.name)
        class_type.getters = getters
        class_type.setters = setters
        class_type.private_getters = frozenset(private_getters)
        class_type.private_setters = frozenset(private_setters)
        register_class_methods(statement.name, methods)
        self._check_implements(statement, class_type, scope)
        previous_class = self._enclosing_class
        self._enclosing_class = class_type
        try:
            for method in statement.methods:
                self._analyze_callable(
                    method.parameters,
                    method.body,
                    method.inline,
                    method.return_type,
                    method.location,
                    method.name,
                    scope,
                )
            for getter in statement.getters:
                self._analyze_callable(
                    getter.parameters,
                    getter.body,
                    getter.inline,
                    getter.return_type,
                    getter.location,
                    getter.name,
                    scope,
                )
            for setter in statement.setters:
                self._analyze_callable(
                    setter.parameters,
                    setter.body,
                    setter.inline,
                    setter.return_type,
                    setter.location,
                    setter.name,
                    scope,
                )
        finally:
            self._enclosing_class = previous_class
        if exported:
            self.module_symbols.classes[statement.name] = class_type

    def _check_implements(
        self,
        statement: ClassDeclaration,
        class_type: ClassType,
        scope: Scope,
    ) -> None:
        from echo.runtime.values import type_assignable

        for name in statement.implements:
            interface = scope.interfaces.get(name)
            if interface is None:
                if name in scope.classes:
                    raise SemanticError(
                        f"Class '{statement.name}' cannot implement '{name}' because it is a class, not an interface",
                        statement.location,
                        code="E3214",
                    )
                raise SemanticError(
                    f"Unknown interface '{name}' in implements list for class '{statement.name}'",
                    statement.location,
                    help_text="Declare the interface before the class, or import it.",
                    code="E3214",
                )
            for method_name, expected in interface.methods.items():
                actual = class_type.methods.get(method_name)
                if actual is None or method_name in class_type.private_methods:
                    raise SemanticError(
                        f"Class '{statement.name}' does not implement interface '{name}': "
                        f"missing method '{method_name}'"
                        if actual is None
                        else f"Class '{statement.name}' does not implement interface '{name}': "
                        f"method '{method_name}' is private",
                        statement.location,
                        help_text="Interface methods must be public instance methods.",
                        code="E3214",
                    )
                if not type_assignable(actual, expected):
                    raise SemanticError(
                        f"Class '{statement.name}' does not implement interface '{name}': "
                        f"method '{method_name}' has an incompatible signature",
                        statement.location,
                        code="E3214",
                    )

    def _interface_declaration(
        self, statement: InterfaceDeclaration, scope: Scope, *, exported: bool = False
    ) -> None:
        self._require_module_scope(scope, statement, "interface")
        if statement.name in scope.interfaces:
            raise SemanticError(
                f"Interface '{statement.name}' is already defined",
                statement.location,
                code="E1012",
            )
        if statement.name in scope.classes:
            raise SemanticError(
                f"Cannot define interface '{statement.name}' because a class with that name exists",
                statement.location,
                code="E1012",
            )
        if statement.name in scope.type_aliases:
            raise SemanticError(
                f"Cannot define interface '{statement.name}' because a type alias with that name exists",
                statement.location,
                code="E1012",
            )
        interface_type = InterfaceType(statement.location, statement.name, {})
        scope.interfaces[statement.name] = interface_type
        methods: dict[str, FunctionType] = {}
        for method in statement.methods:
            if not method.parameters or method.parameters[0].name != "this":
                raise SemanticError(
                    f"Interface method '{method.name}' must start with an untyped 'this' parameter",
                    method.location,
                    code="E3212",
                )
            this_param = method.parameters[0]
            this_param.type = interface_type
            for parameter in method.parameters[1:]:
                parameter.type = self._resolve_type(parameter.type, scope)
            method.return_type = self._resolve_type(method.return_type, scope)
            rest = method.parameters[1:]
            methods[method.name] = FunctionType(
                method.location,
                [parameter.type for parameter in rest],
                method.return_type,
                any(parameter.variadic for parameter in rest),
            )
        interface_type.methods = methods
        if exported:
            self.module_symbols.interfaces[statement.name] = interface_type

    def _resolve_type(self, type_annotation: TypeAnnotation, scope: Scope) -> TypeAnnotation:
        if isinstance(type_annotation, UnionType):
            self._require_feature("union", type_annotation.location)
            members = [self._resolve_type(member, scope) for member in type_annotation.members]
            return make_union(type_annotation.location, members)
        if isinstance(type_annotation, FunctionType):
            param_types = [self._resolve_type(param_type, scope) for param_type in type_annotation.param_types]
            return_type = self._resolve_type(type_annotation.return_type, scope)
            return FunctionType(type_annotation.location, param_types, return_type, type_annotation.variadic)
        if isinstance(type_annotation, ObjectType):
            if type_annotation.exact:
                self._require_feature("exact", type_annotation.location)
            fields = {
                name: self._resolve_type(field_type, scope)
                for name, field_type in type_annotation.fields.items()
            }
            return ObjectType(type_annotation.location, fields, type_annotation.exact)
        if isinstance(type_annotation, ClassType):
            existing = scope.classes.get(type_annotation.name)
            if existing is not None:
                return existing
            fields = {
                name: self._resolve_type(field_type, scope)
                for name, field_type in type_annotation.fields.items()
            }
            methods: dict[str, FunctionType] = {}
            for name, method_type in type_annotation.methods.items():
                resolved = self._resolve_type(method_type, scope)
                if isinstance(resolved, FunctionType):
                    methods[name] = resolved
            type_methods: dict[str, FunctionType] = {}
            for name, method_type in type_annotation.type_methods.items():
                resolved = self._resolve_type(method_type, scope)
                if isinstance(resolved, FunctionType):
                    type_methods[name] = resolved
            return ClassType(
                type_annotation.location,
                type_annotation.name,
                fields,
                methods,
                type_annotation.default_fields,
                type_methods,
                type_annotation.class_id,
                type_annotation.private_fields,
                type_annotation.private_methods,
                type_annotation.private_type_methods,
                type_annotation.getters,
                type_annotation.setters,
                type_annotation.private_getters,
                type_annotation.private_setters,
            )
        if isinstance(type_annotation, InterfaceType):
            existing = scope.interfaces.get(type_annotation.name)
            if existing is not None:
                return existing
            methods = {}
            for name, method_type in type_annotation.methods.items():
                resolved = self._resolve_type(method_type, scope)
                if isinstance(resolved, FunctionType):
                    methods[name] = resolved
            return InterfaceType(type_annotation.location, type_annotation.name, methods)
        if isinstance(type_annotation, TypeName):
            if type_annotation.name in {"int", "float", "str", "bool", "dynamic", "list", "hash", "void"}:
                return type_annotation
            class_type = scope.classes.get(type_annotation.name)
            if class_type is not None:
                return class_type
            interface_type = scope.interfaces.get(type_annotation.name)
            if interface_type is not None:
                return interface_type
            alias = scope.type_aliases.get(type_annotation.name)
            if alias is None:
                raise SemanticError(
                    f"Unknown type '{type_annotation.name}'",
                    type_annotation.location,
                    code="E1013",
                )
            return alias
        return type_annotation

    def _mismatch_message(self, actual: str, expected: str, name: str) -> str:
        function = self._function_names[-1] if self._function_names else None
        if name.startswith("argument '") and name.endswith("'"):
            arg = name[len("argument '") : -1]
            where = f" in function '{function}'" if function and function != "<lambda>" else ""
            return f"Argument '{arg}'{where} must be of type {expected}, got {actual}"
        if name == "return value":
            if function and function != "<lambda>":
                return f"Function '{function}' is declared to return {expected} but returns {actual}"
            return f"Return value must be of type {expected}, got {actual}"
        return f"Cannot assign {actual} to {expected} {_typed_name(name)}"

    def _binding_scope(self, scope: Scope, name: str) -> Scope | None:
        current: Scope | None = scope
        while current is not None:
            if name in current.symbols:
                return current
            current = current.parent
        return None

    def _remember_constant(self, scope: Scope, name: str, expression: Expression) -> None:
        key = (id(scope), name)
        value = self._literal_value(expression)
        if value is not _MISSING:
            self._const_values[key] = value
        shape = self._constant_shape(expression)
        if shape is not None:
            self._const_shapes[key] = shape

    def _forget_constant(self, scope: Scope, name: str) -> None:
        owner = self._binding_scope(scope, name)
        if owner is None:
            return
        self._const_values.pop((id(owner), name), None)
        self._const_shapes.pop((id(owner), name), None)

    def _forget_list_length(self, scope: Scope, expression: Expression) -> None:
        if not isinstance(expression, VariableExpression):
            return
        owner = self._binding_scope(scope, expression.name)
        if owner is None or owner.symbols[expression.name].const:
            return
        key = (id(owner), expression.name)
        shape = self._const_shapes.get(key)
        if isinstance(shape, tuple) and shape[0] == "list":
            del self._const_shapes[key]

    def _escape(self, expression: Expression, scope: Scope) -> None:
        """Drop tracked list/hash shapes for collections that `expression` may alias.

        Collections are shared by reference, so once a tracked variable is stored
        somewhere else (another name, a list, a hash, a field, a return value) it can be
        resized through that other reference and its remembered shape is stale.
        """
        if isinstance(expression, VariableExpression):
            owner = self._binding_scope(scope, expression.name)
            if owner is None or owner.symbols[expression.name].const:
                return
            key = (id(owner), expression.name)
            shape = self._const_shapes.get(key)
            if isinstance(shape, tuple) and shape[0] in {"list", "hash"}:
                del self._const_shapes[key]
        elif isinstance(expression, IfExpression):
            self._escape(expression.then_branch, scope)
            self._escape(expression.else_branch, scope)
        elif isinstance(expression, BinaryExpression):
            if expression.operator.type in {TokenType.AND_AND, TokenType.OR_OR}:
                self._escape(expression.left, scope)
                self._escape(expression.right, scope)
        elif isinstance(expression, ListLiteral):
            for element in expression.elements:
                self._escape(element, scope)
        elif isinstance(expression, HashLiteral):
            for pair in expression.pairs:
                self._escape(pair.value, scope)
        elif isinstance(expression, ClassConstruction):
            for _, value in expression.fields:
                self._escape(value, scope)

    def _forget_call_list_lengths(self, call: CallExpression, scope: Scope) -> None:
        # Arguments are evaluated before the call can change the list.
        callee = call.callee
        # A mutating builtin can store its arguments inside the receiver (`xs.push(ys)`).
        stores = (isinstance(callee, MemberExpression) and callee.name in _STORING_METHODS) or (
            isinstance(callee, VariableExpression) and callee.name in _STORING_METHODS
        )
        if stores:
            for argument in call.arguments:
                self._escape(argument.value, scope)
        if isinstance(callee, MemberExpression):
            if callee.name in _LIST_RESIZING_METHODS:
                self._forget_list_length(scope, callee.object)
            if callee.name in self._methods_for(self._static_type_name(callee.object, scope)):
                return
        elif isinstance(callee, VariableExpression):
            symbol = scope.resolve(callee.name)
            if symbol is not None and symbol.builtin:
                if callee.name in _LIST_RESIZING_METHODS and call.arguments:
                    self._forget_list_length(scope, call.arguments[0].value)
                return

        # User code can resize a list through a parameter.
        for argument in call.arguments:
            self._forget_list_length(scope, argument.value)

    def _lookup_constant(self, scope: Scope, name: str) -> object:
        owner = self._binding_scope(scope, name)
        if owner is None:
            return _MISSING
        return self._const_values.get((id(owner), name), _MISSING)

    def _lookup_shape(self, scope: Scope, expression: Expression) -> object:
        if isinstance(expression, VariableExpression):
            owner = self._binding_scope(scope, expression.name)
            if owner is None:
                return None
            return self._const_shapes.get((id(owner), expression.name))
        return self._constant_shape(expression)

    def _literal_value(self, expression: Expression) -> object:
        if isinstance(expression, LiteralExpression):
            return expression.value
        if isinstance(expression, StringLiteralExpression):
            return expression.value
        return _MISSING

    def _constant_shape(self, expression: Expression) -> object:
        if isinstance(expression, ListLiteral):
            return ("list", len(expression.elements))
        if isinstance(expression, HashLiteral):
            values: dict[str, str | None] = {}
            for pair in expression.pairs:
                inferred = self._inferred_value_type(pair.value)
                values[pair.key] = inferred.name if isinstance(inferred, TypeName) else None
            return ("hash", values)
        if isinstance(expression, StringLiteralExpression):
            return ("str", len(expression.value))
        return None

    def _static_type_name(self, expression: Expression, scope: Scope) -> str | None:
        if isinstance(expression, VariableExpression):
            symbol = scope.resolve(expression.name)
            if symbol is None or symbol.declared_type is None:
                return None
            resolved = self._resolve_type(symbol.declared_type, scope)
            if isinstance(resolved, TypeName):
                return resolved.name
            if isinstance(resolved, ClassType):
                return resolved.name
            return None
        inferred = self._inferred_value_type(expression)
        if isinstance(inferred, TypeName):
            return inferred.name
        if isinstance(expression, BinaryExpression):
            left = self._static_type_name(expression.left, scope)
            right = self._static_type_name(expression.right, scope)
            if expression.operator.type == TokenType.PLUS and left == right == "str":
                return "str"
            if left in {"int", "float"} and right in {"int", "float"}:
                return "float" if "float" in {left, right} else "int"
        return None

    def _const_operand(self, expression: Expression, scope: Scope) -> object:
        direct = self._literal_value(expression)
        if direct is not _MISSING:
            return direct
        if isinstance(expression, VariableExpression):
            return self._lookup_constant(scope, expression.name)
        return _MISSING

    def _check_binary_static(self, expression: BinaryExpression, scope: Scope) -> None:
        left = self._static_type_name(expression.left, scope)
        right = self._static_type_name(expression.right, scope)
        op = expression.operator.type
        if left is not None and right is not None and left != "dynamic" and right != "dynamic":
            if op == TokenType.PLUS:
                same_text = left == right == "str"
                same_list = left == right == "list"
                numbers = left in {"int", "float"} and right in {"int", "float"}
                if not (same_text or same_list or numbers):
                    raise SemanticError(
                        f"Cannot add {left} and {right}",
                        expression.location,
                        code="E2101",
                    )
            elif op in {TokenType.MINUS, TokenType.STAR, TokenType.SLASH, TokenType.PERCENT}:
                if left not in {"int", "float"} or right not in {"int", "float"}:
                    raise SemanticError(
                        "Numeric operator requires numeric operands",
                        expression.location,
                        code="E2108",
                    )
            elif op in {TokenType.LESS, TokenType.GREATER, TokenType.LESS_EQUAL, TokenType.GREATER_EQUAL}:
                comparable = (
                    left in {"int", "float"} and right in {"int", "float"}
                ) or (left == right == "str") or (left == right == "bool")
                if not comparable:
                    raise SemanticError(
                        f"Cannot compare {left} and {right}",
                        expression.location,
                        code="E2104",
                    )
        if op in {TokenType.SLASH, TokenType.PERCENT}:
            divisor = self._const_operand(expression.right, scope)
            if divisor == 0 and not isinstance(divisor, bool):
                if op == TokenType.SLASH:
                    message = "integer division by zero" if left == "int" and right == "int" else "division by zero"
                    code = "E2102"
                else:
                    message = "integer modulo by zero" if left == "int" and right == "int" else "modulo by zero"
                    code = "E2103"
                raise SemanticError(message, expression.location, code=code)

    def _check_index_static(self, expression: IndexExpression, scope: Scope) -> None:
        shape = self._lookup_shape(scope, expression.target)
        index = self._const_operand(expression.index, scope)
        if not isinstance(shape, tuple) or not isinstance(index, int) or isinstance(index, bool):
            return
        kind, size = shape[0], shape[1]
        if kind in {"list", "str"} and (index < 0 or index >= size):
            label = "List" if kind == "list" else "String"
            raise SemanticError(
                f"{label} index {index} out of range",
                expression.location,
                code="E2715" if kind == "list" else "E2713",
            )

    def _check_index_compound(self, statement: IndexCompoundAssignment, scope: Scope) -> None:
        shape = self._lookup_shape(scope, VariableExpression(statement.location, statement.name))
        if not isinstance(shape, tuple) or shape[0] != "hash" or not statement.indices:
            return
        key = self._const_operand(statement.indices[0], scope)
        if not isinstance(key, str):
            return
        current = shape[1].get(key)
        added = self._static_type_name(statement.value, scope)
        if current is None or added is None:
            return
        if statement.operator.type != TokenType.PLUS_EQUAL:
            return
        same_text = current == added == "str"
        same_list = current == added == "list"
        numbers = current in {"int", "float"} and added in {"int", "float"}
        if not (same_text or same_list or numbers):
            raise SemanticError(
                f"Cannot add {current} and {added}",
                statement.location,
                code="E2101",
            )

    def _methods_for(self, type_name: str | None) -> frozenset[str]:
        if type_name == "str":
            return _STRING_METHODS
        if type_name == "list":
            return _LIST_METHODS
        if type_name == "hash":
            return _HASH_METHODS
        if type_name in {"int", "float"}:
            return _NUMBER_METHODS
        if type_name == "bool":
            return frozenset({"asBool", "asString", "type", "default", "trace"})
        return frozenset()

    def _check_method_static(
        self, callee: MemberExpression, scope: Scope, call: CallExpression | None = None
    ) -> None:
        owner = self._expression_method_owner(callee.object, scope)
        if isinstance(owner, (ClassType, InterfaceType)):
            return
        type_name = self._static_type_name(callee.object, scope)
        if type_name is None or type_name == "dynamic":
            return
        allowed = self._methods_for(type_name)
        if not allowed:
            return
        if callee.name not in builtin_names() and callee.name not in allowed:
            raise SemanticError(
                f"Unknown method: {callee.name}",
                callee.location,
                help_text=did_you_mean(callee.name, allowed),
                code="E2616",
            )
        if callee.name in allowed:
            if call is not None:
                try:
                    check_builtin_arity(callee.name, len(call.arguments), True, call.location)
                except ArgumentError as exc:
                    raise SemanticError(exc.message, call.location, help_text=exc.help_text, code=exc.code) from exc
            return
        known = _METHOD_TYPE_ERRORS.get(callee.name)
        if known is not None and type_name != known[0]:
            raise SemanticError(known[1], callee.location, code=known[2])

    def _contains_return(self, body: list[Statement] | Expression) -> bool:
        if not isinstance(body, list):
            return False
        for statement in body:
            if isinstance(statement, ReturnStatement):
                return True
            if isinstance(statement, FunctionDeclaration):
                continue
            for key in ("then_branch", "else_branch", "body"):
                branch = getattr(statement, key, None)
                if isinstance(branch, list) and self._contains_return(branch):
                    return True
        return False
