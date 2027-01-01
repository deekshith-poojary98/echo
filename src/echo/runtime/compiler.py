"""Compile analyzed Echo AST to bytecode chunks for the native VM."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from echo.errors import EchoError
from echo.frontend.ast.nodes import (
    Argument,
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
    IfExpression,
    IfStatement,
    ImportDeclaration,
    IndexAssignment,
    IndexCompoundAssignment,
    InterfaceDeclaration,
    HashLiteral,
    IndexExpression,
    ListLiteral,
    LiteralExpression,
    MemberAssignment,
    MemberCompoundAssignment,
    MemberExpression,
    ObjectType,
    Parameter,
    Pattern,
    Program,
    HashPattern,
    ListPattern,
    LiteralPattern,
    NamePattern,
    ReturnStatement,
    Statement,
    StringInterpolation,
    StringLiteralExpression,
    SwitchArm,
    SwitchStatement,
    TypeAnnotation,
    TypeName,
    TypePattern,
    UnaryExpression,
    UnionType,
    UseStatement,
    VariableDeclaration,
    VariableExpression,
    WhileStatement,
    hash_pattern_fixed,
    hash_pattern_rest,
    list_pattern_fixed,
    list_pattern_rest,
)
from echo.runtime.builtin_types import builtin_fn_type
from echo.runtime.values import (
    builtin_fn_assignable,
    format_type,
    function_signature_assignable,
    unescape_string,
)
from echo.runtime.bytecode import (
    NO_CONST,
    TYPE_BOOL,
    TYPE_FLOAT,
    TYPE_FN,
    TYPE_HASH,
    TYPE_INT,
    TYPE_LIST,
    TYPE_NULL,
    TYPE_STR,
    Chunk,
    ClassInfo,
    FunctionInfo,
    Op,
    Pos,
    encode_chunk,
    export_global,
    module_init_name,
)
from echo.runtime.builtins import (
    MUTATING_METHODS,
    check_builtin_arity,
    core_builtin_names,
    prelude_builtin_names,
    resolve_builtin_args,
)


class NativeCompileError(EchoError):
    def __init__(self, message: str, location=None, *, help_text: str | None = None) -> None:
        super().__init__(
            message,
            location,
            help_text=help_text
            or "Use --runtime python, or simplify the program to the native subset.",
            code="E3901",
        )


_BIN_OPS = {
    "+": Op.ADD,
    "-": Op.SUB,
    "*": Op.MUL,
    "/": Op.DIV,
    "%": Op.MOD,
    "==": Op.EQ,
    "!=": Op.NE,
    "<": Op.LT,
    "<=": Op.LE,
    ">": Op.GT,
    ">=": Op.GE,
}

# Fast-path builtins implemented in Rust (also available via HOST_CALL).
_RUST_BUILTINS = frozenset(
    {
        "say",
        "length",
        "type",
        "asInt",
        "asString",
        "asBool",
        "asFloat",
        "push",
        "slice",
        "clone",
        "fail",
        "keys",
        "values",
        "empty",
        "reverse",
        "join",
        "contains",
        "has",
        "ensure",
        "default",
    }
)


_TYPE_BITS = {
    "int": TYPE_INT,
    "float": TYPE_FLOAT,
    "str": TYPE_STR,
    "bool": TYPE_BOOL,
    "list": TYPE_LIST,
    "hash": TYPE_HASH,
    "fn": TYPE_FN,
    "void": TYPE_NULL,
}

_COMPARISONS = frozenset({"==", "!=", "<", "<=", ">", ">="})

# Prologue checks report the caller's call site (the VM maps line 0 to it).
_CALL_SITE = Pos(0, 0)


def _op_lexeme(operator) -> str:
    return operator.lexeme if hasattr(operator, "lexeme") else str(operator)


def _pos(node) -> int:
    location = getattr(node, "location", None)
    if location is None:
        return 1
    return Pos(location.line, location.column)


def _literal_value(expression: Expression | None) -> tuple[bool, object]:
    if isinstance(expression, LiteralExpression):
        return True, expression.value
    if isinstance(expression, StringLiteralExpression):
        return True, unescape_string(expression.value)
    return False, None


def _collect_names(node: object, out: set[str]) -> None:
    """Every variable name read or written anywhere under `node`."""
    if isinstance(node, (list, tuple)):
        for item in node:
            _collect_names(item, out)
        return
    if not dataclasses.is_dataclass(node) or isinstance(node, type):
        return
    if isinstance(node, VariableExpression):
        out.add(node.name)
    elif isinstance(node, (AssignmentStatement, CompoundAssignment, IndexAssignment, IndexCompoundAssignment)):
        out.add(node.name)
    elif isinstance(node, UseStatement):
        out.update(node.names)
    for item in dataclasses.fields(node):
        if item.name == "location":
            continue
        _collect_names(getattr(node, item.name), out)


def _pattern_names(pattern: Pattern) -> list[str]:
    if isinstance(pattern, NamePattern):
        return [pattern.name]
    if isinstance(pattern, ListPattern):
        return [name for element in pattern.elements for name in _pattern_names(element)]
    if isinstance(pattern, HashPattern):
        return [field.name for field in pattern.fields]
    return []


def _function_info(name: str, declaration: FunctionDeclaration) -> FunctionInfo:
    params = declaration.parameters
    variadic = bool(params) and params[-1].variadic
    has_defaults = any(param.default is not None for param in params)
    required = 0
    for index, param in enumerate(params):
        if param.default is None and not param.variadic:
            required = index + 1
    return FunctionInfo(
        name=name,
        arity=len(params),
        local_count=len(params) + (1 if has_defaults else 0),
        required=required if (has_defaults or variadic) else None,
        variadic=variadic,
        has_argc=has_defaults,
        param_names=[param.name for param in params],
    )


@dataclass
class _ClassMeta:
    class_id: int
    name: str
    field_names: list[str]
    field_defaults: dict[str, Expression]
    instance_methods: dict[str, int]
    type_methods: dict[str, int]
    field_types: dict[str, TypeAnnotation] = field(default_factory=dict)


@dataclass
class _LoopCtx:
    continue_target: int
    break_jumps: list[int] = field(default_factory=list)
    # For for/foreach, continue jumps to a patchable slot filled after the body.
    continue_jumps: list[int] = field(default_factory=list)
    use_continue_jumps: bool = False


class BytecodeCompiler:
    def __init__(self, *, require_std: bool = True) -> None:
        self.chunk = Chunk()
        self._function_index: dict[str, int] = {}
        self._pending_bodies: list[tuple[FunctionDeclaration, int]] = []
        self._loops: list[_LoopCtx] = []
        self._prelude = prelude_builtin_names(require_std=require_std) | core_builtin_names()
        self._module_key = ""
        self._export_names: set[str] = set()
        self._global_bindings: set[str] = set()
        self._export_functions: set[str] = set()
        self._classes: dict[str, _ClassMeta] = {}
        self._current_class: str | None = None
        self._local_class_types: dict[str, str] = {}
        self._function_decls: dict[int, FunctionDeclaration] = {}
        # Function index -> entry that skips parameter type checks, used by direct
        # calls whose argument types are already known at compile time.
        self._unchecked_entry: dict[int, int] = {}
        # Top-level variables that functions read or write: stored as VM globals.
        self._shared_globals: set[str] = set()
        self._global_types: dict[str, TypeAnnotation] = {}
        self._global_class_types: dict[str, str] = {}
        self._local_types: dict[str, TypeAnnotation] = {}
        self._in_function = False
        self._function_name = ""
        self._return_type: TypeAnnotation | None = None
        # Nested if/while/switch/for bodies: names declared here shadow outer slots.
        self._block_scopes: list[dict[str, tuple]] = []
        # Unique suffix for compiler temps. Line numbers collide when two
        # loops share a source line (`for i ... { for j ... }`).
        self._temp_id = 0

    def _host_name(self, name: str) -> str:
        """trace() reports the enclosing function, which only the compiler knows."""
        if name == "trace" and self._in_function:
            return f"trace@{self._function_name}"
        return name

    def _compute_shared_globals(self, statements: list[Statement]) -> None:
        declared: dict[str, TypeAnnotation | None] = {}
        bodies: list[object] = []
        for statement in statements:
            if isinstance(statement, ExportDeclaration):
                if isinstance(statement.declaration, (FunctionDeclaration, ClassDeclaration)):
                    bodies.append(statement.declaration)
                continue
            if isinstance(statement, VariableDeclaration):
                declared[statement.name] = statement.declared_type
                if isinstance(statement.initializer, ClassConstruction):
                    self._global_class_types[statement.name] = statement.initializer.class_name
                elif isinstance(statement.declared_type, (TypeName, ClassType)):
                    self._global_class_types[statement.name] = statement.declared_type.name
            elif isinstance(statement, AssignmentStatement) and statement.inferred_type is not None:
                declared.setdefault(statement.name, statement.inferred_type)
            elif isinstance(statement, DestructureDeclaration):
                for name in _pattern_names(statement.pattern):
                    declared.setdefault(name, None)
            elif isinstance(statement, (FunctionDeclaration, ClassDeclaration)):
                bodies.append(statement)
        if not declared or not bodies:
            return
        used: set[str] = set()
        _collect_names(bodies, used)
        self._shared_globals = {name for name in declared if name in used}
        self._global_types = {
            name: declared[name]  # type: ignore[misc]
            for name in self._shared_globals
            if declared[name] is not None
        }

    def _global_key(self, name: str) -> str:
        return export_global(self._module_key, name) if self._module_key else name

    def _var_type(self, name: str, locals_map: dict[str, int]) -> TypeAnnotation | None:
        if name in locals_map:
            return self._local_types.get(name)
        if name in self._shared_globals:
            return self._global_types.get(name)
        return None

    def _emit_load_var(self, name: str, locals_map: dict[str, int], line: int) -> None:
        if name in locals_map:
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(locals_map[name])
            return
        if name in self._shared_globals:
            self.chunk.emit(Op.GET_GLOBAL, line)
            self.chunk.emit_u32(self.chunk.add_const(self._global_key(name)))
            return
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(self._local(locals_map, name))

    def _emit_store_var(
        self, name: str, locals_map: dict[str, int], line: int, *, declare: bool = False
    ) -> None:
        """Store the top of the stack. In a function, declaring a name makes a local."""
        if name not in locals_map and name in self._shared_globals and not (declare and self._in_function):
            self.chunk.emit(Op.SET_GLOBAL, line)
            self.chunk.emit_u32(self.chunk.add_const(self._global_key(name)))
            return
        slot = self._declare_name(name, locals_map) if declare else self._local(locals_map, name)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(slot)

    def _record_var_type(self, name: str, var_type: TypeAnnotation | None, locals_map: dict[str, int]) -> None:
        if var_type is None:
            return
        if name in locals_map:
            self._local_types[name] = var_type
        elif name in self._shared_globals:
            self._global_types[name] = var_type

    # -- runtime type checks -------------------------------------------------

    def _type_mask(self, type_ann: TypeAnnotation | None) -> tuple[int, list[str]] | None:
        """(mask, class names) for a type, or None when it is not checked natively."""
        if type_ann is None:
            return None
        if isinstance(type_ann, TypeName):
            if type_ann.name in _TYPE_BITS:
                return _TYPE_BITS[type_ann.name], []
            if type_ann.name in self._classes:
                return 0, [type_ann.name]
            return None
        if isinstance(type_ann, ClassType):
            return (0, [type_ann.name]) if type_ann.name in self._classes else None
        if isinstance(type_ann, FunctionType):
            return TYPE_FN, []
        if isinstance(type_ann, ObjectType):
            return TYPE_HASH, []
        if isinstance(type_ann, UnionType):
            mask = 0
            classes: list[str] = []
            for member in type_ann.members:
                part = self._type_mask(member)
                if part is None:
                    return None
                mask |= part[0]
                classes.extend(part[1])
            return mask, classes
        return None

    def _type_operands(self, type_ann: TypeAnnotation | None) -> tuple[int, int] | None:
        found = self._type_mask(type_ann)
        if found is None or len(found[1]) > 1:
            return None
        mask, classes = found
        class_const = self.chunk.add_const(classes[0]) if classes else NO_CONST
        return mask, class_const

    def _static_type(self, expression: Expression | None, locals_map: dict[str, int]) -> str | None:
        """Cheap static type of an expression (a `_TYPE_BITS` key or class name)."""
        if isinstance(expression, LiteralExpression):
            value = expression.value
            if isinstance(value, bool):
                return "bool"
            if isinstance(value, int):
                return "int"
            if isinstance(value, float):
                return "float"
            if isinstance(value, str):
                return "str"
            return None
        if isinstance(expression, (StringLiteralExpression, StringInterpolation)):
            return "str"
        if isinstance(expression, ListLiteral):
            return "list"
        if isinstance(expression, HashLiteral):
            return "hash"
        if isinstance(expression, ClassConstruction):
            return expression.class_name
        if isinstance(expression, VariableExpression):
            var_type = self._var_type(expression.name, locals_map)
            if isinstance(var_type, TypeName) and var_type.name in _TYPE_BITS:
                return var_type.name
            if isinstance(var_type, (TypeName, ClassType)) and var_type.name in self._classes:
                return var_type.name
            return None
        if isinstance(expression, CallExpression) and isinstance(
            expression.callee, VariableExpression
        ):
            name = expression.callee.name
            if name in self._classes:
                return name
            index = self._function_index.get(name)
            if index is not None:
                ret = self._function_decls[index].return_type
                if isinstance(ret, (TypeName, ClassType)) and ret.name in self._classes:
                    return ret.name
        if isinstance(expression, UnaryExpression):
            op = _op_lexeme(expression.operator)
            if op == "!":
                return "bool"
            inner = self._static_type(expression.operand, locals_map)
            return inner if op == "-" and inner in ("int", "float") else None
        if isinstance(expression, BinaryExpression):
            op = _op_lexeme(expression.operator)
            if op in _COMPARISONS or op in ("&&", "||"):
                return "bool"
            if op in ("+", "-", "*", "/", "%"):
                left = self._static_type(expression.left, locals_map)
                right = self._static_type(expression.right, locals_map)
                if left == right and left in ("int", "float"):
                    return left
                if op == "+" and left == right == "str":
                    return "str"
        return None

    def _proven(self, type_ann: TypeAnnotation | None, static: str | None) -> bool:
        """True when a value of static type `static` needs no runtime check against `type_ann`."""
        if isinstance(type_ann, ObjectType):
            return False
        if self._contains_function_type(type_ann) and (static is None or static == "fn"):
            return False
        found = self._type_mask(type_ann)
        if found is not None and len(found[1]) > 1:
            return False
        if self._type_operands(type_ann) is None:
            return True
        if static is None:
            return False
        assert found is not None
        return bool(static in _TYPE_BITS and found[0] & _TYPE_BITS[static]) or static in found[1]

    def _contains_function_type(self, type_ann: TypeAnnotation | None) -> bool:
        if isinstance(type_ann, FunctionType):
            return True
        if isinstance(type_ann, UnionType):
            return any(self._contains_function_type(member) for member in type_ann.members)
        return False

    def _flatten_union(self, type_ann: TypeAnnotation) -> list[TypeAnnotation]:
        if isinstance(type_ann, UnionType):
            out: list[TypeAnnotation] = []
            for member in type_ann.members:
                out.extend(self._flatten_union(member))
            return out
        return [type_ann]

    def _register_unchecked_entry(self, index: int, declaration: FunctionDeclaration) -> None:
        params = declaration.parameters
        # A const parameter freezes its argument in the prologue, so it cannot be skipped.
        if any(p.default is not None or p.variadic or p.pattern is not None or p.const for p in params):
            return
        if not any(p.type is not None and p.name != "this" for p in params):
            return
        self._unchecked_entry[index] = len(self.chunk.functions)
        self.chunk.functions.append(dataclasses.replace(self.chunk.functions[index]))

    def _finish_unchecked_entry(self, index: int, checked_end: int) -> None:
        alias = self._unchecked_entry.get(index)
        if alias is None:
            return
        info = self.chunk.functions[index]
        end = info.code_offset + info.code_len
        self.chunk.functions[alias] = dataclasses.replace(
            info, code_offset=checked_end, code_len=end - checked_end
        )

    def _call_entry(self, index: int, params: list[Parameter], args: list[Expression | None], locals_map: dict[str, int]) -> int:
        alias = self._unchecked_entry.get(index)
        if alias is None or len(args) != len(params):
            return index
        for param, arg in zip(params, args):
            if param.name == "this":
                continue
            if arg is None or not self._proven(param.type, self._static_type(arg, locals_map)):
                return index
        return alias

    def _emit_type_check(
        self,
        type_ann: TypeAnnotation | None,
        message: str,
        line: int,
        *,
        value: Expression | None = None,
        locals_map: dict[str, int] | None = None,
        slot: int | None = None,
    ) -> None:
        """Check the top of the stack (or local `slot`); `{}` in message gets the actual type."""
        if isinstance(type_ann, ObjectType):
            self._emit_object_shape_check(type_ann, message, line, slot=slot)
            return
        if isinstance(type_ann, FunctionType):
            self._emit_function_type_check(type_ann, message, line, slot=slot)
            return
        if isinstance(type_ann, UnionType) and self._contains_function_type(type_ann):
            self._emit_union_with_function_check(type_ann, message, line, slot=slot)
            return
        found = self._type_mask(type_ann)
        if found is not None and len(found[1]) > 1:
            self._emit_union_class_check(found[0], found[1], message, line, slot=slot)
            return
        operands = self._type_operands(type_ann)
        if operands is None:
            return
        mask, class_const = operands
        if value is not None and locals_map is not None:
            if self._proven(type_ann, self._static_type(value, locals_map)):
                return
        message_const = self.chunk.add_const(message)
        if slot is None:
            self.chunk.emit(Op.CHECK_TYPE, line)
        else:
            self.chunk.emit(Op.CHECK_LOCAL, line)
            self.chunk.emit_u16(slot)
        self.chunk.emit_u8(mask)
        self.chunk.emit_u32(class_const)
        self.chunk.emit_u32(message_const)

    def _matching_function_indices(self, type_ann: FunctionType) -> list[int]:
        matched: list[int] = []
        for index, decl in self._function_decls.items():
            params = decl.parameters
            if function_signature_assignable(
                [param.type for param in params],
                [param.default is not None for param in params],
                bool(params) and params[-1].variadic,
                decl.return_type,
                type_ann,
            ):
                matched.append(index)
        return matched

    def _matching_builtin_names(self, type_ann: FunctionType) -> list[str]:
        names: list[str] = []
        for name in self._prelude | _RUST_BUILTINS:
            try:
                if builtin_fn_assignable(builtin_fn_type(name), type_ann):
                    names.append(name)
            except Exception:
                continue
        return names

    def _emit_function_identity_allowlist(
        self,
        func_indices: list[int],
        builtin_names: list[str],
        message: str,
        line: int,
    ) -> None:
        """Leave stack-top unchanged if it is one of the allowed function values."""
        match_jumps: list[int] = []
        for index in func_indices:
            self.chunk.emit(Op.DUP, line)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(self.chunk.add_const(("fn", index)))
            self.chunk.emit(Op.EQ, line)
            jump = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_TRUE, line)
            self.chunk.emit_i32(0)
            match_jumps.append(jump)
        for name in builtin_names:
            self.chunk.emit(Op.DUP, line)
            self.chunk.emit(Op.LOAD_BUILTIN, line)
            self.chunk.emit_u32(self.chunk.add_const(name))
            self.chunk.emit(Op.EQ, line)
            jump = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_TRUE, line)
            self.chunk.emit_i32(0)
            match_jumps.append(jump)
        self.chunk.emit(Op.CHECK_TYPE, line)
        self.chunk.emit_u8(0)
        self.chunk.emit_u32(NO_CONST)
        self.chunk.emit_u32(self.chunk.add_const(message))
        ok_pos = self.chunk.current()
        for jump in match_jumps:
            self.chunk.patch_i32(jump + 1, ok_pos - (jump + 5))

    def _emit_function_type_check(
        self,
        type_ann: FunctionType,
        message: str,
        line: int,
        *,
        slot: int | None = None,
    ) -> None:
        if slot is not None:
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
        self.chunk.emit(Op.CHECK_TYPE, line)
        self.chunk.emit_u8(TYPE_FN)
        self.chunk.emit_u32(NO_CONST)
        self.chunk.emit_u32(self.chunk.add_const(message))
        if not self._module_key:
            self._emit_function_identity_allowlist(
                self._matching_function_indices(type_ann),
                self._matching_builtin_names(type_ann),
                message,
                line,
            )
        if slot is not None:
            self.chunk.emit(Op.POP, line)

    def _emit_union_with_function_check(
        self,
        type_ann: UnionType,
        message: str,
        line: int,
        *,
        slot: int | None = None,
    ) -> None:
        members = self._flatten_union(type_ann)
        fn_members = [m for m in members if isinstance(m, FunctionType)]
        remaining = [m for m in members if not isinstance(m, FunctionType)]
        if slot is not None:
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
        self.chunk.emit(Op.DUP, line)
        builtin_idx = self.chunk.add_const("type")
        self.chunk.emit(Op.HOST_CALL, line)
        self.chunk.emit_u16(1)
        self.chunk.emit_u32(builtin_idx)
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(self.chunk.add_const("fn"))
        self.chunk.emit(Op.EQ, line)
        jump_not_fn = self.chunk.current()
        self.chunk.emit(Op.JUMP_IF_FALSE, line)
        self.chunk.emit_i32(0)
        func_indices: list[int] = []
        builtin_names: list[str] = []
        seen_fn: set[int] = set()
        seen_builtin: set[str] = set()
        for member in fn_members:
            for index in self._matching_function_indices(member):
                if index not in seen_fn:
                    seen_fn.add(index)
                    func_indices.append(index)
            for name in self._matching_builtin_names(member):
                if name not in seen_builtin:
                    seen_builtin.add(name)
                    builtin_names.append(name)
        if self._module_key:
            # Linked modules cannot see other units' function decls; TYPE_FN is
            # the conservative check (same as the previous native behaviour).
            pass
        else:
            self._emit_function_identity_allowlist(func_indices, builtin_names, message, line)
        jump_ok = self.chunk.current()
        self.chunk.emit(Op.JUMP, line)
        self.chunk.emit_i32(0)
        not_fn = self.chunk.current()
        self.chunk.patch_i32(jump_not_fn + 1, not_fn - (jump_not_fn + 5))
        if not remaining:
            self.chunk.emit(Op.CHECK_TYPE, line)
            self.chunk.emit_u8(0)
            self.chunk.emit_u32(NO_CONST)
            self.chunk.emit_u32(self.chunk.add_const(message))
        elif len(remaining) == 1:
            self._emit_type_check(remaining[0], message, line)
        else:
            mask = 0
            classes: list[str] = []
            checkable = True
            for member in remaining:
                part = self._type_mask(member)
                if part is None:
                    checkable = False
                    break
                mask |= part[0]
                classes.extend(part[1])
            if checkable:
                if len(classes) > 1:
                    self._emit_union_class_check(mask, classes, message, line, slot=None)
                else:
                    class_const = self.chunk.add_const(classes[0]) if classes else NO_CONST
                    self.chunk.emit(Op.CHECK_TYPE, line)
                    self.chunk.emit_u8(mask)
                    self.chunk.emit_u32(class_const)
                    self.chunk.emit_u32(self.chunk.add_const(message))
        ok_pos = self.chunk.current()
        self.chunk.patch_i32(jump_ok + 1, ok_pos - (jump_ok + 5))
        if slot is not None:
            self.chunk.emit(Op.POP, line)

    def _emit_assign_check(
        self,
        name: str,
        type_ann: TypeAnnotation | None,
        line: int,
        value: Expression | None,
        locals_map: dict[str, int],
    ) -> None:
        if type_ann is None:
            return
        self._emit_type_check(
            type_ann,
            f"[E2001] Cannot assign {{}} to {format_type(type_ann)} variable '{name}'",
            line,
            value=value,
            locals_map=locals_map,
        )

    def _mask_type_names(self, mask: int) -> list[str]:
        names = []
        for bit, name in (
            (TYPE_INT, "int"),
            (TYPE_FLOAT, "float"),
            (TYPE_STR, "str"),
            (TYPE_BOOL, "bool"),
            (TYPE_LIST, "list"),
            (TYPE_HASH, "hash"),
            (TYPE_FN, "fn"),
            (TYPE_NULL, "dynamic"),
        ):
            if mask & bit:
                names.append(name)
        return names

    def _emit_type_name_alternatives(
        self, names: list[str], message: str, line: int, slot: int | None
    ) -> None:
        """Succeed if type() of the value is one of `names`; otherwise CHECK_TYPE-abort."""
        if slot is not None:
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
        else:
            self.chunk.emit(Op.DUP, line)
        builtin_idx = self.chunk.add_const("type")
        self.chunk.emit(Op.HOST_CALL, line)
        self.chunk.emit_u16(1)
        self.chunk.emit_u32(builtin_idx)
        match_jumps: list[int] = []
        for name in names:
            self.chunk.emit(Op.DUP, line)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(self.chunk.add_const(name))
            self.chunk.emit(Op.EQ, line)
            jump = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_TRUE, line)
            self.chunk.emit_i32(0)
            match_jumps.append(jump)
        self.chunk.emit(Op.POP, line)
        if slot is not None:
            self.chunk.emit(Op.CHECK_LOCAL, line)
            self.chunk.emit_u16(slot)
        else:
            self.chunk.emit(Op.CHECK_TYPE, line)
        self.chunk.emit_u8(0)
        self.chunk.emit_u32(NO_CONST)
        self.chunk.emit_u32(self.chunk.add_const(message))
        match_pos = self.chunk.current()
        for jump in match_jumps:
            self.chunk.patch_i32(jump + 1, match_pos - (jump + 5))
        # HOST_CALL type() already consumed the LOAD_LOCAL/DUP copy.
        self.chunk.emit(Op.POP, line)

    def _emit_union_class_check(
        self, mask: int, classes: list[str], message: str, line: int, slot: int | None
    ) -> None:
        names = [*self._mask_type_names(mask), *classes]
        self._emit_type_name_alternatives(names, message, line, slot)

    def _emit_object_shape_check(
        self, type_ann: ObjectType, message: str, line: int, slot: int | None
    ) -> None:
        """A hash with the required fields (and no extras when `exact`)."""
        msg_idx = self.chunk.add_const(message)
        if slot is not None:
            self.chunk.emit(Op.CHECK_LOCAL, line)
            self.chunk.emit_u16(slot)
        else:
            self.chunk.emit(Op.CHECK_TYPE, line)
        self.chunk.emit_u8(TYPE_HASH)
        self.chunk.emit_u32(NO_CONST)
        self.chunk.emit_u32(msg_idx)
        for field_name, field_type in type_ann.fields.items():
            if slot is not None:
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(slot)
            else:
                self.chunk.emit(Op.DUP, line)
            self.chunk.emit(Op.GET_KEY, line)
            self.chunk.emit_u32(self.chunk.add_const(field_name))
            self._emit_type_check(field_type, message, line)
            self.chunk.emit(Op.POP, line)
        if type_ann.exact:
            if slot is not None:
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(slot)
            else:
                self.chunk.emit(Op.DUP, line)
            self.chunk.emit(Op.LEN, line)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(self.chunk.add_const(len(type_ann.fields)))
            self.chunk.emit(Op.EQ, line)
            jump_ok = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_TRUE, line)
            self.chunk.emit_i32(0)
            extra = self.chunk.add_const("[E3208] Exact type does not allow extra fields")
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(extra)
            self.chunk.emit(Op.ABORT, line)
            ok_pos = self.chunk.current()
            self.chunk.patch_i32(jump_ok + 1, ok_pos - (jump_ok + 5))

    def _emit_return_check(self, line: int) -> None:
        type_ann = self._return_type
        if type_ann is None:
            return
        if isinstance(type_ann, TypeName) and type_ann.name == "void":
            message = (
                f"[E2206] Function '{self._function_name}' is declared as void but returns a value"
            )
        else:
            message = (
                f"[E2207] Function '{self._function_name}' must return type "
                f"{format_type(type_ann)}, got {{}}"
            )
        self._emit_type_check(type_ann, message, line)

    def _declare_name(self, name: str, locals_map: dict[str, int]) -> int:
        """Bind `name` in the current block, shadowing any outer slot."""
        if self._block_scopes:
            saved = self._block_scopes[-1]
            if name not in saved:
                saved[name] = (
                    name in locals_map,
                    locals_map.get(name),
                    name in self._local_types,
                    self._local_types.get(name),
                    name in self._local_class_types,
                    self._local_class_types.get(name),
                )
            slot = self._fresh_local(locals_map)
            locals_map[name] = slot
            self._local_types.pop(name, None)
            self._local_class_types.pop(name, None)
            return slot
        return self._local(locals_map, name)

    def _restore_var(self, locals_map: dict[str, int], name: str, saved: tuple) -> None:
        had, slot, had_type, typ, had_class, cls = saved
        if had:
            locals_map[name] = slot
        else:
            locals_map.pop(name, None)
        if had_type:
            self._local_types[name] = typ
        else:
            self._local_types.pop(name, None)
        if had_class:
            self._local_class_types[name] = cls
        else:
            self._local_class_types.pop(name, None)

    def _compile_block(self, statements: list[Statement], locals_map: dict[str, int]) -> None:
        self._block_scopes.append({})
        try:
            for child in statements:
                self._compile_statement(child, locals_map)
        finally:
            for name, saved in self._block_scopes.pop().items():
                self._restore_var(locals_map, name, saved)

    def _emit_check_each(
        self,
        slot: int,
        type_ann: TypeAnnotation | None,
        message: str,
        locals_map: dict[str, int],
        line: int,
    ) -> None:
        """Type-check every element of the list in local `slot`."""
        if self._type_operands(type_ann) is None:
            return
        index_slot = self._local(locals_map, f"#each{len(locals_map)}")
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(self.chunk.add_const(0))
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(index_slot)
        loop_start = self.chunk.current()
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(index_slot)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(slot)
        self.chunk.emit(Op.LEN, line)
        self.chunk.emit(Op.LT, line)
        jump_exit = self.chunk.current()
        self.chunk.emit(Op.JUMP_IF_FALSE, line)
        self.chunk.emit_i32(0)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(slot)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(index_slot)
        self.chunk.emit(Op.INDEX_GET, line)
        self._emit_type_check(type_ann, message, line)
        self.chunk.emit(Op.POP, line)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(index_slot)
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(self.chunk.add_const(1))
        self.chunk.emit(Op.ADD, line)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(index_slot)
        self.chunk.emit(Op.JUMP, line)
        self.chunk.emit_i32(loop_start - (self.chunk.current() + 4))
        exit_pos = self.chunk.current()
        self.chunk.patch_i32(jump_exit + 1, exit_pos - (jump_exit + 5))

    # -- destructuring -------------------------------------------------------

    def _compile_unpack(
        self,
        pattern: Pattern,
        locals_map: dict[str, int],
        line: int,
        *,
        declare: bool,
        const: bool = False,
    ) -> None:
        """Bind `pattern` from the value on top of the stack (consumed)."""
        if isinstance(pattern, NamePattern):
            if declare:
                self._emit_assign_check(pattern.name, pattern.declared_type, line, None, locals_map)
            else:
                self._emit_assign_check(
                    pattern.name, self._var_type(pattern.name, locals_map), line, None, locals_map
                )
            if const:
                self.chunk.emit(Op.FREEZE, line)
            self._emit_store_var(pattern.name, locals_map, line, declare=declare)
            if declare:
                self._record_var_type(pattern.name, pattern.declared_type, locals_map)
            return
        tmp = self._local(locals_map, f"#unpack{len(locals_map)}")
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(tmp)
        if isinstance(pattern, ListPattern):
            fixed = list_pattern_fixed(pattern)
            rest = list_pattern_rest(pattern)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(tmp)
            self.chunk.emit(Op.CHECK_LEN, line)
            self.chunk.emit_u16(len(fixed))
            self.chunk.emit_u8(1 if rest is not None else 0)
            self.chunk.emit(Op.POP, line)
            for index, element in enumerate(fixed):
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(tmp)
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(self.chunk.add_const(index))
                self.chunk.emit(Op.INDEX_GET, line)
                self._compile_unpack(element, locals_map, line, declare=declare, const=const)
            if rest is not None:
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(tmp)
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(self.chunk.add_const(len(fixed)))
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(tmp)
                self.chunk.emit(Op.LEN, line)
                self.chunk.emit(Op.HOST_CALL, line)
                self.chunk.emit_u16(3)
                self.chunk.emit_u32(self.chunk.add_const("slice"))
                self.chunk.emit(Op.STORE_LOCAL, line)
                self.chunk.emit_u16(tmp)
                if rest.declared_type is not None:
                    self._emit_check_each(
                        tmp,
                        rest.declared_type,
                        f"[E2001] Cannot assign {{}} to {format_type(rest.declared_type)} variable '{rest.name}'",
                        locals_map,
                        line,
                    )
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(tmp)
                if const:
                    self.chunk.emit(Op.FREEZE, line)
                self._emit_store_var(rest.name, locals_map, line, declare=declare)
            return
        if isinstance(pattern, HashPattern):
            if hash_pattern_rest(pattern) is not None:
                raise NativeCompileError(
                    "hash destructuring with a rest binding is not supported on native runtime",
                    pattern.location,
                )
            fixed = hash_pattern_fixed(pattern)
            if not fixed:
                raise NativeCompileError(
                    "empty hash destructuring is not supported on native runtime",
                    pattern.location,
                )
            for name_pattern in fixed:
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(tmp)
                self.chunk.emit(Op.GET_KEY, line)
                self.chunk.emit_u32(self.chunk.add_const(name_pattern.source_key()))
                self._compile_unpack(name_pattern, locals_map, line, declare=declare, const=const)
            return
        raise NativeCompileError(
            f"unsupported destructuring pattern: {type(pattern).__name__}",
            pattern.location,
        )

    # -- calls ---------------------------------------------------------------

    def _compile_user_args(
        self,
        params: list[Parameter],
        arguments: list[Argument],
        locals_map: dict[str, int],
        location,
    ) -> list[Expression | None]:
        """Push arguments in parameter order (named ones reordered).

        Returns the pushed expressions; None marks a constant default filled in.
        """
        if not any(argument.name for argument in arguments):
            for argument in arguments:
                self._compile_expression(argument.value, locals_map)
            return [argument.value for argument in arguments]
        if any(param.variadic for param in params):
            raise NativeCompileError(
                "named arguments to variadic functions are not supported on native runtime",
                location,
            )
        names = [param.name for param in params]
        slots: list[Expression | None] = [None] * len(params)
        positional = [argument for argument in arguments if not argument.name]
        if len(positional) > len(params):
            raise NativeCompileError("too many arguments", location)
        for index, argument in enumerate(positional):
            slots[index] = argument.value
        for argument in arguments:
            if not argument.name:
                continue
            if argument.name not in names or slots[names.index(argument.name)] is not None:
                raise NativeCompileError(f"bad keyword argument '{argument.name}'", location)
            slots[names.index(argument.name)] = argument.value
        last = max(index for index, slot in enumerate(slots) if slot is not None)
        line = _pos(location) if location is not None else 1
        pushed: list[Expression | None] = []
        for index in range(last + 1):
            slot = slots[index]
            pushed.append(slot)
            if slot is not None:
                self._compile_expression(slot, locals_map)
                continue
            is_const, value = _literal_value(params[index].default)
            if not is_const:
                raise NativeCompileError(
                    "skipping a parameter whose default is not a constant is not supported on native runtime",
                    location,
                )
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(self.chunk.add_const(value))
        return pushed

    def _builtin_args(
        self, name: str, arguments: list[Argument], has_target: bool, location
    ) -> list[Argument]:
        try:
            resolved = list(resolve_builtin_args(name, list(arguments), has_target, location))
            # The Python runtime reports the arity error when the call runs.
            check_builtin_arity(name, len(resolved), has_target, location)
            return resolved
        except EchoError as exc:
            raise NativeCompileError(exc.message, location) from exc

    def compile(self, program: Program) -> bytes:
        self._compute_shared_globals(program.statements)
        for statement in program.statements:
            if isinstance(statement, InterfaceDeclaration):
                raise NativeCompileError(
                    "interfaces are not supported on native runtime",
                    statement.location,
                )
            if isinstance(statement, ClassDeclaration):
                if statement.implements:
                    raise NativeCompileError(
                        "class implements clauses are not supported on native runtime",
                        statement.location,
                    )
                self._register_class(statement)
            elif isinstance(statement, FunctionDeclaration):
                self._register_function(statement)

        main = FunctionInfo(name="<main>", arity=0, local_count=0)
        main_index = len(self.chunk.functions)
        self.chunk.functions.append(main)

        for declaration, index in list(self._pending_bodies):
            self._compile_function_body(declaration, index)

        main_start = self.chunk.current()
        locals_map: dict[str, int] = {}
        self._local_class_types = {}
        self._local_types = {}
        self._in_function = False
        self._return_type = None
        self._block_scopes = []
        for statement in program.statements:
            if isinstance(statement, (FunctionDeclaration, ClassDeclaration)):
                continue
            self._compile_statement(statement, locals_map)

        null_idx = self.chunk.add_const(None)
        self.chunk.emit(Op.LOAD_CONST, 1)
        self.chunk.emit_u32(null_idx)
        self.chunk.emit(Op.RETURN, 1)

        main.code_offset = main_start
        main.code_len = self.chunk.current() - main_start
        main.local_count = self._slot_count(locals_map)
        self.chunk.functions[main_index] = main
        return encode_chunk(self.chunk)

    def compile_module(
        self,
        program: Program,
        *,
        module_key: str,
        export_names: set[str],
        import_bindings: list[tuple[str, str, str]],
        dep_init_abs_indices: list[int],
    ) -> tuple[Chunk, int]:
        self.chunk = Chunk()
        self._function_index = {}
        self._pending_bodies = []
        self._loops = []
        self._module_key = module_key
        self._export_names = set(export_names)
        self._global_bindings = {local for local, _, _ in import_bindings}
        self._export_functions = set()
        self._shared_globals = set()
        self._global_types = {}
        self._global_class_types = {}
        self._compute_shared_globals(program.statements)

        for statement in program.statements:
            if isinstance(statement, ClassDeclaration):
                raise NativeCompileError(
                    "classes in modules are not supported on native runtime yet",
                    statement.location,
                )
            if isinstance(statement, ExportDeclaration):
                if statement.declaration is not None and isinstance(
                    statement.declaration, ClassDeclaration
                ):
                    raise NativeCompileError(
                        "classes in modules are not supported on native runtime yet",
                        statement.location,
                    )
                if isinstance(statement.declaration, FunctionDeclaration):
                    self._export_functions.add(statement.declaration.name)
                    self._register_function(statement.declaration)
                continue
            if isinstance(statement, FunctionDeclaration):
                self._register_function(statement)

        init_name = module_init_name(module_key)
        init_index = len(self.chunk.functions)
        init_info = FunctionInfo(name=init_name, arity=0, local_count=0)
        self.chunk.functions.append(init_info)

        for declaration, index in list(self._pending_bodies):
            self._compile_function_body(declaration, index)

        init_start = self.chunk.current()
        line = _pos(program)
        # The linker calls every module init once in dependency order. Emitting
        # per-module dep inits here re-ran shared modules on diamond graphs.
        _ = dep_init_abs_indices

        for local, exporter_key, export_name in import_bindings:
            mangled = export_global(exporter_key, export_name)
            name_idx = self.chunk.add_const(mangled)
            self.chunk.emit(Op.GET_GLOBAL, line)
            self.chunk.emit_u32(name_idx)
            alias_idx = self.chunk.add_const(local)
            self.chunk.emit(Op.SET_GLOBAL, line)
            self.chunk.emit_u32(alias_idx)

        locals_map: dict[str, int] = {}
        self._local_class_types = {}
        self._local_types = {}
        self._in_function = False
        self._return_type = None
        self._block_scopes = []
        for statement in program.statements:
            if isinstance(statement, (ImportDeclaration, FunctionDeclaration)):
                continue
            if isinstance(statement, ExportDeclaration):
                inner = statement.declaration
                if inner is None or isinstance(inner, FunctionDeclaration):
                    continue
                if isinstance(inner, VariableDeclaration):
                    self._compile_export_variable(inner, locals_map)
                continue
            self._compile_statement(statement, locals_map)

        for name in sorted(self._export_functions):
            if name not in self._function_index:
                continue
            fn_idx = self._function_index[name]
            const_idx = self.chunk.add_const(("fn", fn_idx))
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(const_idx)
            mangled_idx = self.chunk.add_const(export_global(module_key, name))
            self.chunk.emit(Op.SET_GLOBAL, line)
            self.chunk.emit_u32(mangled_idx)

        null_idx = self.chunk.add_const(None)
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(null_idx)
        self.chunk.emit(Op.RETURN, line)

        init_info.code_offset = init_start
        init_info.code_len = self.chunk.current() - init_start
        init_info.local_count = self._slot_count(locals_map)
        self.chunk.functions[init_index] = init_info
        return self.chunk, init_index

    def _compile_export_variable(
        self, declaration: VariableDeclaration, locals_map: dict[str, int]
    ) -> None:
        line = _pos(declaration)
        self._compile_expression(declaration.initializer, locals_map)
        self._emit_assign_check(
            declaration.name, declaration.declared_type, line, declaration.initializer, locals_map
        )
        if declaration.const:
            self.chunk.emit(Op.FREEZE, line)
        mangled_idx = self.chunk.add_const(export_global(self._module_key, declaration.name))
        if declaration.name not in self._global_bindings:
            self._global_bindings.add(declaration.name)
            simple_idx = self.chunk.add_const(declaration.name)
            self.chunk.emit(Op.DUP, line)
            self.chunk.emit(Op.SET_GLOBAL, line)
            self.chunk.emit_u32(simple_idx)
        self.chunk.emit(Op.SET_GLOBAL, line)
        self.chunk.emit_u32(mangled_idx)

    def _register_class(self, statement: ClassDeclaration) -> None:
        if statement.name in self._classes:
            raise NativeCompileError(
                f"duplicate class '{statement.name}'",
                statement.location,
            )
        for class_field in statement.fields:
            if class_field.private:
                raise NativeCompileError(
                    "private class members are not supported on native runtime",
                    class_field.location,
                )
        instance_methods: dict[str, int] = {}
        type_methods: dict[str, int] = {}
        for method in statement.methods:
            if method.private:
                raise NativeCompileError(
                    "private class members are not supported on native runtime",
                    method.location,
                )
            qualified = f"{statement.name}::{method.name}"
            if any(f.name == qualified for f in self.chunk.functions):
                raise NativeCompileError(
                    f"duplicate method '{method.name}' on class '{statement.name}'",
                    method.location,
                )
            index = len(self.chunk.functions)
            has_this = bool(
                method.parameters and method.parameters[0].name == "this"
            )
            info = _function_info(qualified, method)
            self._function_decls[index] = method
            self.chunk.functions.append(info)
            self._register_unchecked_entry(index, method)
            self._pending_bodies.append((method, index))
            self.chunk.add_const(("fn", index))
            if has_this:
                instance_methods[method.name] = index
            else:
                type_methods[method.name] = index

        class_id = len(self.chunk.classes)
        field_names = [field.name for field in statement.fields]
        field_defaults = {
            field.name: field.default
            for field in statement.fields
            if field.default is not None
        }
        self.chunk.classes.append(ClassInfo(name=statement.name, field_names=field_names))
        self._classes[statement.name] = _ClassMeta(
            class_id=class_id,
            name=statement.name,
            field_names=field_names,
            field_defaults=field_defaults,
            instance_methods=instance_methods,
            type_methods=type_methods,
            field_types={field.name: field.type for field in statement.fields if field.type is not None},
        )

    def _register_function(self, declaration: FunctionDeclaration) -> None:
        if declaration.name in self._function_index:
            raise NativeCompileError(f"duplicate function '{declaration.name}'", declaration.location)
        index = len(self.chunk.functions)
        func_name = (
            f"{self._module_key}::{declaration.name}" if self._module_key else declaration.name
        )
        info = _function_info(func_name, declaration)
        self._function_decls[index] = declaration
        self.chunk.functions.append(info)
        self._register_unchecked_entry(index, declaration)
        self._function_index[declaration.name] = index
        self._pending_bodies.append((declaration, index))
        self.chunk.add_const(("fn", index))

    def _compile_function_body(self, declaration: FunctionDeclaration, index: int) -> None:
        start = self.chunk.current()
        prev_class = self._current_class
        func_name = self.chunk.functions[index].name
        if "::" in func_name:
            self._current_class = func_name.split("::", 1)[0]
        locals_map: dict[str, int] = {}
        self._local_class_types = {}
        self._local_types = {}
        prev_in_function = self._in_function
        prev_function_name = self._function_name
        self._in_function = True
        self._function_name = declaration.name
        prev_return_type = self._return_type
        self._return_type = declaration.return_type
        self._block_scopes = []
        for param in declaration.parameters:
            locals_map[param.name] = len(locals_map)
            if isinstance(param.type, (TypeName, ClassType)) and param.type.name in self._classes:
                self._local_class_types[param.name] = param.type.name
            if param.type is not None and not param.variadic and param.pattern is None:
                self._local_types[param.name] = param.type
        if self.chunk.functions[index].has_argc:
            locals_map["#argc"] = len(locals_map)
        self._compile_prologue(declaration, func_name, locals_map)
        checked_end = self.chunk.current()
        body = declaration.body
        line = _pos(declaration)
        if isinstance(body, list):
            for statement in body:
                self._compile_statement(statement, locals_map)
        else:
            self._compile_expression(body, locals_map)
            self._emit_return_check(line)
            self.chunk.emit(Op.RETURN, line)
            info = self.chunk.functions[index]
            info.code_offset = start
            info.code_len = self.chunk.current() - start
            info.local_count = max(info.local_count, self._slot_count(locals_map))
            self.chunk.functions[index] = info
            self._finish_unchecked_entry(index, checked_end)
            self._current_class = prev_class
            self._in_function = prev_in_function
            self._function_name = prev_function_name
            self._return_type = prev_return_type
            return
        null_idx = self.chunk.add_const(None)
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(null_idx)
        self._emit_return_check(line)
        self.chunk.emit(Op.RETURN, line)
        info = self.chunk.functions[index]
        info.code_offset = start
        info.code_len = self.chunk.current() - start
        info.local_count = max(info.local_count, self._slot_count(locals_map))
        self.chunk.functions[index] = info
        self._finish_unchecked_entry(index, checked_end)
        self._current_class = prev_class
        self._in_function = prev_in_function
        self._function_name = prev_function_name
        self._return_type = prev_return_type

    def _compile_prologue(
        self, declaration: FunctionDeclaration, func_name: str, locals_map: dict[str, int]
    ) -> None:
        """Defaults, parameter type checks and destructuring, in parameter order."""
        kind = "method" if "::" in func_name else "function"
        short_name = declaration.name
        for index, param in enumerate(declaration.parameters):
            if index == 0 and param.name == "this":
                continue
            if param.default is not None:
                line = _pos(param.default)
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(locals_map["#argc"])
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(self.chunk.add_const(index))
                self.chunk.emit(Op.GT, line)
                skip = self.chunk.current()
                self.chunk.emit(Op.JUMP_IF_TRUE, line)
                self.chunk.emit_i32(0)
                self._compile_expression(param.default, locals_map)
                self.chunk.emit(Op.STORE_LOCAL, line)
                self.chunk.emit_u16(index)
                self.chunk.patch_i32(skip + 1, self.chunk.current() - (skip + 5))
            if param.variadic:
                self._emit_check_each(
                    index,
                    param.type,
                    f"[E2706] Argument '{param.name}' in {kind} '{short_name}' must be a list of "
                    f"{format_type(param.type)}, got list",
                    locals_map,
                    _CALL_SITE,
                )
                self._emit_freeze_param(index, param, locals_map)
                continue
            label = "destructuring parameter" if param.pattern is not None else f"'{param.name}'"
            self._emit_type_check(
                param.type,
                f"[E2706] Argument {label} in {kind} '{short_name}' must be of type "
                f"{format_type(param.type)}, got {{}}",
                _CALL_SITE,
                slot=index,
            )
            if param.pattern is not None:
                self.chunk.emit(Op.LOAD_LOCAL, _CALL_SITE)
                self.chunk.emit_u16(index)
                self._compile_unpack(param.pattern, locals_map, _CALL_SITE, declare=True)
            else:
                self._emit_freeze_param(index, param, locals_map)

    def _emit_freeze_param(self, slot: int, param: Parameter, locals_map: dict[str, int]) -> None:
        """A `const` parameter freezes the list/hash/instance it was handed."""
        if not param.const:
            return
        self.chunk.emit(Op.LOAD_LOCAL, _CALL_SITE)
        self.chunk.emit_u16(slot)
        self.chunk.emit(Op.FREEZE, _CALL_SITE)
        self.chunk.emit(Op.POP, _CALL_SITE)

    def _slot_count(self, locals_map: dict[str, int]) -> int:
        return max(locals_map.values(), default=-1) + 1

    def _local(self, locals_map: dict[str, int], name: str) -> int:
        if name not in locals_map:
            locals_map[name] = self._slot_count(locals_map)
        return locals_map[name]

    def _fresh_local(self, locals_map: dict[str, int]) -> int:
        """Allocate a slot that is not tied to a source name (loop temps)."""
        self._temp_id += 1
        name = f"__tmp_{self._temp_id}"
        slot = self._slot_count(locals_map)
        locals_map[name] = slot
        return slot

    def _bind_loop_var(
        self,
        locals_map: dict[str, int],
        name: str,
        var_type: TypeAnnotation | None,
    ) -> tuple[int, tuple]:
        """Give the loop variable its own slot so it can shadow an outer binding.

        The Python walker creates a fresh Environment per iteration. Native
        locals are function-wide, so reusing `locals_map[name]` overwrote the
        outer variable and nested `for i` loops smashed each other.
        """
        saved = (
            name in locals_map,
            locals_map.get(name),
            name in self._local_types,
            self._local_types.get(name),
            name in self._local_class_types,
            self._local_class_types.get(name),
        )
        slot = self._fresh_local(locals_map)
        locals_map[name] = slot
        if var_type is not None:
            self._local_types[name] = var_type
        return slot, saved

    def _unbind_loop_var(self, locals_map: dict[str, int], name: str, saved: tuple) -> None:
        had, slot, had_type, typ, had_class, cls = saved
        if had:
            locals_map[name] = slot
        else:
            locals_map.pop(name, None)
        if had_type:
            self._local_types[name] = typ
        else:
            self._local_types.pop(name, None)
        if had_class:
            self._local_class_types[name] = cls
        else:
            self._local_class_types.pop(name, None)

    def _compile_statement(self, statement: Statement, locals_map: dict[str, int]) -> None:
        line = _pos(statement)
        if isinstance(statement, ExpressionStatement):
            self._compile_expression(statement.expression, locals_map)
            self.chunk.emit(Op.POP, line)
            return
        if isinstance(statement, VariableDeclaration):
            self._compile_expression(statement.initializer, locals_map)
            self._emit_assign_check(
                statement.name, statement.declared_type, line, statement.initializer, locals_map
            )
            if statement.const:
                self.chunk.emit(Op.FREEZE, line)
            self._emit_store_var(statement.name, locals_map, line, declare=True)
            self._record_var_type(statement.name, statement.declared_type, locals_map)
            class_name = None
            if isinstance(statement.declared_type, (TypeName, ClassType)):
                type_name = statement.declared_type.name
                if type_name in self._classes:
                    class_name = type_name
            elif isinstance(statement.initializer, ClassConstruction):
                if statement.initializer.class_name in self._classes:
                    class_name = statement.initializer.class_name
            if class_name is not None:
                self._local_class_types[statement.name] = class_name
            return
        if isinstance(statement, AssignmentStatement):
            self._compile_expression(statement.value, locals_map)
            if statement.inferred_type is not None:
                self._emit_assign_check(
                    statement.name, statement.inferred_type, line, statement.value, locals_map
                )
                self._emit_store_var(statement.name, locals_map, line, declare=True)
                self._record_var_type(statement.name, statement.inferred_type, locals_map)
                if isinstance(statement.value, ClassConstruction) and statement.value.class_name in self._classes:
                    self._local_class_types[statement.name] = statement.value.class_name
                return
            self._emit_assign_check(
                statement.name,
                self._var_type(statement.name, locals_map),
                line,
                statement.value,
                locals_map,
            )
            self._emit_store_var(statement.name, locals_map, line)
            return
        if isinstance(statement, (DestructureDeclaration, DestructureAssignment)):
            declare = isinstance(statement, DestructureDeclaration)
            value = statement.initializer if declare else statement.value
            self._compile_expression(value, locals_map)
            self._compile_unpack(
                statement.pattern,
                locals_map,
                line,
                declare=declare,
                const=declare and statement.const,
            )
            return
        if isinstance(statement, UseStatement):
            return
        if isinstance(statement, CompoundAssignment):
            self._emit_load_var(statement.name, locals_map, line)
            self._compile_expression(statement.value, locals_map)
            base = _op_lexeme(statement.operator).replace("=", "")
            bin_op = _BIN_OPS.get(base)
            if bin_op is None:
                raise NativeCompileError(
                    f"unsupported compound operator '{_op_lexeme(statement.operator)}'",
                    statement.location,
                )
            self.chunk.emit(bin_op, line)
            self._emit_assign_check(
                statement.name, self._var_type(statement.name, locals_map), line, None, locals_map
            )
            self._emit_store_var(statement.name, locals_map, line)
            return
        if isinstance(statement, IfStatement):
            self._compile_expression(statement.condition, locals_map)
            jump_else = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            self._compile_block(statement.then_branch, locals_map)
            jump_end = self.chunk.current()
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(0)
            else_pos = self.chunk.current()
            self.chunk.patch_i32(jump_else + 1, else_pos - (jump_else + 5))
            self._compile_block(statement.else_branch or [], locals_map)
            end_pos = self.chunk.current()
            self.chunk.patch_i32(jump_end + 1, end_pos - (jump_end + 5))
            return
        if isinstance(statement, WhileStatement):
            self._compile_while(statement, locals_map)
            return
        if isinstance(statement, ForStatement):
            self._compile_for(statement, locals_map)
            return
        if isinstance(statement, ForeachStatement):
            self._compile_foreach(statement, locals_map)
            return
        if isinstance(statement, SwitchStatement):
            self._compile_switch(statement, locals_map)
            return
        if isinstance(statement, ReturnStatement):
            if statement.value is None:
                null_idx = self.chunk.add_const(None)
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(null_idx)
            else:
                self._compile_expression(statement.value, locals_map)
            self._emit_return_check(line)
            self.chunk.emit(Op.RETURN, line)
            return
        if isinstance(statement, BreakStatement):
            if not self._loops:
                raise NativeCompileError("break outside loop", statement.location)
            jump = self.chunk.current()
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(0)
            self._loops[-1].break_jumps.append(jump)
            return
        if isinstance(statement, ContinueStatement):
            if not self._loops:
                raise NativeCompileError("continue outside loop", statement.location)
            ctx = self._loops[-1]
            if ctx.use_continue_jumps:
                jump = self.chunk.current()
                self.chunk.emit(Op.JUMP, line)
                self.chunk.emit_i32(0)
                ctx.continue_jumps.append(jump)
            else:
                self.chunk.emit(Op.JUMP, line)
                self.chunk.emit_i32(ctx.continue_target - (self.chunk.current() + 4))
            return
        if isinstance(statement, IndexAssignment):
            if len(statement.indices) != 1:
                raise NativeCompileError("native runtime supports one index only", statement.location)
            self._emit_load_var(statement.name, locals_map, line)
            self._compile_expression(statement.indices[0], locals_map)
            self._compile_expression(statement.value, locals_map)
            self.chunk.emit(Op.INDEX_SET, line)
            self._emit_store_var(statement.name, locals_map, line)
            self._emit_index_mutation_check(statement.name, locals_map, line)
            return
        if isinstance(statement, IndexCompoundAssignment):
            self._compile_index_compound(statement, locals_map)
            return
        if isinstance(statement, MemberAssignment):
            self._compile_expression(statement.object, locals_map)
            self._compile_expression(statement.value, locals_map)
            field_type = self._known_field_type(statement.object, statement.name, locals_map)
            if field_type is not None:
                self._emit_assign_check(statement.name, field_type, line, statement.value, locals_map)
            name_idx = self.chunk.add_const(statement.name)
            self.chunk.emit(Op.SET_FIELD, line)
            self.chunk.emit_u32(name_idx)
            self._store_member_object_if_named(statement.object, locals_map, line)
            return
        if isinstance(statement, MemberCompoundAssignment):
            self._compile_member_compound(statement, locals_map)
            return
        if isinstance(statement, ClassDeclaration):
            return
        raise NativeCompileError(
            f"not supported on native runtime: {type(statement).__name__}",
            statement.location,
        )

    def _compile_switch(self, statement: SwitchStatement, locals_map: dict[str, int]) -> None:
        line = _pos(statement)
        self._compile_expression(statement.discriminant, locals_map)
        disc_slot = self._fresh_local(locals_map)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(disc_slot)
        end_jumps: list[int] = []
        for arm in statement.arms:
            jump_fail: int | None = None
            self._block_scopes.append({})
            try:
                if arm.pattern is not None:
                    self._compile_switch_arm_test(arm, disc_slot, locals_map, line)
                    jump_fail = self.chunk.current()
                    self.chunk.emit(Op.JUMP_IF_FALSE, line)
                    self.chunk.emit_i32(0)
                    if isinstance(arm.pattern, TypePattern) and arm.pattern.binding is not None:
                        bind_slot = self._declare_name(arm.pattern.binding, locals_map)
                        self._record_var_type(arm.pattern.binding, arm.pattern.type, locals_map)
                        self.chunk.emit(Op.LOAD_LOCAL, line)
                        self.chunk.emit_u16(disc_slot)
                        self.chunk.emit(Op.STORE_LOCAL, line)
                        self.chunk.emit_u16(bind_slot)
                for child in arm.body:
                    self._compile_statement(child, locals_map)
            finally:
                for name, saved in self._block_scopes.pop().items():
                    self._restore_var(locals_map, name, saved)
            jump_end = self.chunk.current()
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(0)
            end_jumps.append(jump_end)
            if jump_fail is not None:
                next_arm = self.chunk.current()
                self.chunk.patch_i32(jump_fail + 1, next_arm - (jump_fail + 5))
        end_pos = self.chunk.current()
        for jump in end_jumps:
            self.chunk.patch_i32(jump + 1, end_pos - (jump + 5))

    def _compile_switch_arm_test(
        self,
        arm: SwitchArm,
        disc_slot: int,
        locals_map: dict[str, int],
        line: int,
    ) -> None:
        pattern = arm.pattern
        if pattern is None:
            return
        if isinstance(pattern, LiteralPattern):
            expected = pattern.value
            if isinstance(expected, str):
                expected = unescape_string(expected)
            const_idx = self.chunk.add_const(expected)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(disc_slot)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(const_idx)
            self.chunk.emit(Op.EQ, line)
            return
        if isinstance(pattern, TypePattern):
            type_name = self._switch_type_pattern_name(pattern.type, pattern.location)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(disc_slot)
            builtin_idx = self.chunk.add_const("type")
            self.chunk.emit(Op.HOST_CALL, line)
            self.chunk.emit_u16(1)
            self.chunk.emit_u32(builtin_idx)
            name_idx = self.chunk.add_const(type_name)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(name_idx)
            self.chunk.emit(Op.EQ, line)
            return
        if isinstance(pattern, (ListPattern, HashPattern, NamePattern)):
            raise NativeCompileError(
                "switch destructuring patterns are not supported on native runtime yet",
                pattern.location,
            )
        raise NativeCompileError(
            f"unsupported switch pattern: {type(pattern).__name__}",
            pattern.location,
        )

    def _switch_type_pattern_name(self, type_ann, location) -> str:
        if isinstance(type_ann, TypeName):
            return type_ann.name
        if isinstance(type_ann, ClassType):
            return type_ann.name
        raise NativeCompileError(
            "only plain type and class names are supported in native switch type arms",
            location,
        )

    def _store_member_object_if_named(
        self, object_expr: Expression, locals_map: dict[str, int], line: int
    ) -> None:
        if isinstance(object_expr, VariableExpression):
            self._emit_store_var(object_expr.name, locals_map, line)
        else:
            self.chunk.emit(Op.POP, line)

    def _known_field_type(
        self, object_expr: Expression, name: str, locals_map: dict[str, int]
    ) -> TypeAnnotation | None:
        class_name = self._class_name_for_object(object_expr, locals_map)
        meta = self._classes.get(class_name) if class_name else None
        return meta.field_types.get(name) if meta else None

    def _compile_member_compound(
        self, statement: MemberCompoundAssignment, locals_map: dict[str, int]
    ) -> None:
        line = _pos(statement)
        self._compile_expression(statement.object, locals_map)
        self.chunk.emit(Op.DUP, line)
        name_idx = self.chunk.add_const(statement.name)
        self.chunk.emit(Op.GET_FIELD, line)
        self.chunk.emit_u32(name_idx)
        self._compile_expression(statement.value, locals_map)
        base = _op_lexeme(statement.operator).replace("=", "")
        bin_op = _BIN_OPS.get(base)
        if bin_op is None:
            raise NativeCompileError(
                f"unsupported compound operator '{_op_lexeme(statement.operator)}'",
                statement.location,
            )
        self.chunk.emit(bin_op, line)
        field_type = self._known_field_type(statement.object, statement.name, locals_map)
        if field_type is not None:
            self._emit_assign_check(statement.name, field_type, line, None, locals_map)
        self.chunk.emit(Op.SET_FIELD, line)
        self.chunk.emit_u32(name_idx)
        self._store_member_object_if_named(statement.object, locals_map, line)

    def _compile_index_compound(self, statement: IndexCompoundAssignment, locals_map: dict[str, int]) -> None:
        base = _op_lexeme(statement.operator).replace("=", "")
        # Clean path without the mistaken POP
        line = _pos(statement)
        if len(statement.indices) != 1:
            raise NativeCompileError("native runtime supports one index only", statement.location)
        tmp = self._fresh_local(locals_map)
        key_tmp = self._fresh_local(locals_map)
        bin_op = _BIN_OPS.get(base)
        if bin_op is None:
            raise NativeCompileError(
                f"unsupported compound operator '{_op_lexeme(statement.operator)}'",
                statement.location,
            )
        self._compile_expression(statement.indices[0], locals_map)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(key_tmp)
        self._emit_load_var(statement.name, locals_map, line)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(key_tmp)
        self.chunk.emit(Op.INDEX_GET, line)
        self._compile_expression(statement.value, locals_map)
        self.chunk.emit(bin_op, line)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(tmp)
        self._emit_load_var(statement.name, locals_map, line)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(key_tmp)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(tmp)
        self.chunk.emit(Op.INDEX_SET, line)
        self._emit_store_var(statement.name, locals_map, line)
        self._emit_index_mutation_check(statement.name, locals_map, line)

    def _emit_index_mutation_check(
        self, name: str, locals_map: dict[str, int], line: int
    ) -> None:
        """Re-check object/exact shape after INDEX_SET. Stack must not hold the value."""
        var_type = self._var_type(name, locals_map)
        if var_type is None:
            return
        self._emit_load_var(name, locals_map, line)
        self._emit_assign_check(name, var_type, line, None, locals_map)
        self.chunk.emit(Op.POP, line)

    def _patch_breaks(self, ctx: _LoopCtx, exit_pos: int) -> None:
        for jump in ctx.break_jumps:
            self.chunk.patch_i32(jump + 1, exit_pos - (jump + 5))

    def _patch_continues(self, ctx: _LoopCtx, continue_pos: int) -> None:
        for jump in ctx.continue_jumps:
            self.chunk.patch_i32(jump + 1, continue_pos - (jump + 5))

    def _compile_while(self, statement: WhileStatement, locals_map: dict[str, int]) -> None:
        line = _pos(statement)
        loop_start = self.chunk.current()
        ctx = _LoopCtx(continue_target=loop_start)
        self._loops.append(ctx)
        self._compile_expression(statement.condition, locals_map)
        jump_exit = self.chunk.current()
        self.chunk.emit(Op.JUMP_IF_FALSE, line)
        self.chunk.emit_i32(0)
        self._compile_block(statement.body, locals_map)
        self.chunk.emit(Op.JUMP, line)
        self.chunk.emit_i32(loop_start - (self.chunk.current() + 4))
        exit_pos = self.chunk.current()
        self.chunk.patch_i32(jump_exit + 1, exit_pos - (jump_exit + 5))
        self._patch_breaks(ctx, exit_pos)
        self._loops.pop()

    def _compile_foreach(self, statement: ForeachStatement, locals_map: dict[str, int]) -> None:
        """foreach x: T in xs { body } → index loop over list length."""
        line = _pos(statement)
        list_slot = self._fresh_local(locals_map)
        idx_slot = self._fresh_local(locals_map)
        var_slot, saved_var = self._bind_loop_var(locals_map, statement.var, statement.var_type)
        try:
            self._compile_expression(statement.iterable, locals_map)
            self.chunk.emit(Op.ITER_SNAPSHOT, line)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(list_slot)
            zero = self.chunk.add_const(0)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(zero)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(idx_slot)
            loop_start = self.chunk.current()
            ctx = _LoopCtx(continue_target=0, use_continue_jumps=True)
            self._loops.append(ctx)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(idx_slot)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(list_slot)
            self.chunk.emit(Op.LEN, line)
            self.chunk.emit(Op.LT, line)
            jump_exit = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(list_slot)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(idx_slot)
            self.chunk.emit(Op.INDEX_GET, line)
            self._emit_type_check(
                statement.var_type,
                f"[E2703] Loop variable {statement.var} must be of type "
                f"{format_type(statement.var_type)}, got {{}}",
                line,
            )
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(var_slot)
            self._compile_block(statement.body, locals_map)
            continue_pos = self.chunk.current()
            self._patch_continues(ctx, continue_pos)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(idx_slot)
            one = self.chunk.add_const(1)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(one)
            self.chunk.emit(Op.ADD, line)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(idx_slot)
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(loop_start - (self.chunk.current() + 4))
            exit_pos = self.chunk.current()
            self.chunk.patch_i32(jump_exit + 1, exit_pos - (jump_exit + 5))
            self._patch_breaks(ctx, exit_pos)
            self._loops.pop()
        finally:
            self._unbind_loop_var(locals_map, statement.var, saved_var)

    def _compile_for(self, statement: ForStatement, locals_map: dict[str, int]) -> None:
        """Numeric for: cache bounds, abort on by 0, compare using step sign."""
        line = _pos(statement)
        slot, saved_var = self._bind_loop_var(locals_map, statement.var, statement.var_type)
        end_slot = self._fresh_local(locals_map)
        step_slot = self._fresh_local(locals_map)
        try:
            self._compile_expression(statement.start, locals_map)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
            self._compile_expression(statement.end, locals_map)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(end_slot)
            self._compile_expression(statement.step, locals_map)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(step_slot)

            zero = self.chunk.add_const(0)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(step_slot)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(zero)
            self.chunk.emit(Op.EQ, line)
            jump_nonzero = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            msg_idx = self.chunk.add_const("[E2702] for-loop step 'by 0' is not allowed")
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(msg_idx)
            self.chunk.emit(Op.ABORT, line)
            after_zero = self.chunk.current()
            self.chunk.patch_i32(jump_nonzero + 1, after_zero - (jump_nonzero + 5))

            loop_start = self.chunk.current()
            ctx = _LoopCtx(continue_target=0, use_continue_jumps=True)
            self._loops.append(ctx)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(step_slot)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(zero)
            self.chunk.emit(Op.GT, line)
            jump_negative = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(end_slot)
            self.chunk.emit(Op.LE if statement.inclusive else Op.LT, line)
            jump_join = self.chunk.current()
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(0)
            negative_pos = self.chunk.current()
            self.chunk.patch_i32(jump_negative + 1, negative_pos - (jump_negative + 5))
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(end_slot)
            self.chunk.emit(Op.GE if statement.inclusive else Op.GT, line)
            join_pos = self.chunk.current()
            self.chunk.patch_i32(jump_join + 1, join_pos - (jump_join + 5))
            jump_exit = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            self._compile_block(statement.body, locals_map)
            continue_pos = self.chunk.current()
            self._patch_continues(ctx, continue_pos)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(step_slot)
            self.chunk.emit(Op.ADD, line)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(loop_start - (self.chunk.current() + 4))
            exit_pos = self.chunk.current()
            self.chunk.patch_i32(jump_exit + 1, exit_pos - (jump_exit + 5))
            self._patch_breaks(ctx, exit_pos)
            self._loops.pop()
        finally:
            self._unbind_loop_var(locals_map, statement.var, saved_var)

    def _compile_expression(self, expression: Expression, locals_map: dict[str, int]) -> None:
        line = _pos(expression)
        if isinstance(expression, LiteralExpression):
            idx = self.chunk.add_const(expression.value)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(idx)
            return
        if isinstance(expression, StringLiteralExpression):
            idx = self.chunk.add_const(unescape_string(expression.value))
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(idx)
            return
        if isinstance(expression, StringInterpolation):
            if not expression.parts:
                idx = self.chunk.add_const("")
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(idx)
                return
            for index, part in enumerate(expression.parts):
                self._compile_expression(part, locals_map)
                if not isinstance(part, StringLiteralExpression):
                    self.chunk.emit(Op.TO_STR, line)
                if index > 0:
                    self.chunk.emit(Op.ADD, line)
            return
        if isinstance(expression, VariableExpression):
            if expression.name in locals_map or expression.name in self._shared_globals:
                self._emit_load_var(expression.name, locals_map, line)
                return
            if expression.name in self._function_index:
                const_idx = self.chunk.add_const(("fn", self._function_index[expression.name]))
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(const_idx)
                return
            if expression.name in self._global_bindings:
                name_idx = self.chunk.add_const(expression.name)
                self.chunk.emit(Op.GET_GLOBAL, line)
                self.chunk.emit_u32(name_idx)
                return
            if expression.name in self._prelude or expression.name in _RUST_BUILTINS:
                name_idx = self.chunk.add_const(expression.name)
                self.chunk.emit(Op.LOAD_BUILTIN, line)
                self.chunk.emit_u32(name_idx)
                return
            if expression.name not in locals_map:
                name_idx = self.chunk.add_const(expression.name)
                self.chunk.emit(Op.GET_GLOBAL, line)
                self.chunk.emit_u32(name_idx)
                return
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(locals_map[expression.name])
            return
        if isinstance(expression, UnaryExpression):
            self._compile_expression(expression.operand, locals_map)
            op = _op_lexeme(expression.operator)
            if op == "-":
                self.chunk.emit(Op.NEG, line)
            elif op == "!":
                self.chunk.emit(Op.NOT, line)
            else:
                raise NativeCompileError(f"unsupported unary '{op}'", expression.location)
            return
        if isinstance(expression, BinaryExpression):
            op = _op_lexeme(expression.operator)
            if op == "&&":
                self._compile_expression(expression.left, locals_map)
                self.chunk.emit(Op.DUP, line)
                jump = self.chunk.current()
                self.chunk.emit(Op.JUMP_IF_FALSE, line)
                self.chunk.emit_i32(0)
                self.chunk.emit(Op.POP, line)
                self._compile_expression(expression.right, locals_map)
                self.chunk.patch_i32(jump + 1, self.chunk.current() - (jump + 5))
                # Walker returns bool, not the operand. `!!` is Op.NOT twice.
                self.chunk.emit(Op.NOT, line)
                self.chunk.emit(Op.NOT, line)
                return
            if op == "||":
                self._compile_expression(expression.left, locals_map)
                self.chunk.emit(Op.DUP, line)
                jump = self.chunk.current()
                self.chunk.emit(Op.JUMP_IF_TRUE, line)
                self.chunk.emit_i32(0)
                self.chunk.emit(Op.POP, line)
                self._compile_expression(expression.right, locals_map)
                self.chunk.patch_i32(jump + 1, self.chunk.current() - (jump + 5))
                self.chunk.emit(Op.NOT, line)
                self.chunk.emit(Op.NOT, line)
                return
            bin_op = _BIN_OPS.get(op)
            if bin_op is None:
                raise NativeCompileError(f"unsupported operator '{op}'", expression.location)
            self._compile_expression(expression.left, locals_map)
            self._compile_expression(expression.right, locals_map)
            self.chunk.emit(bin_op, line)
            return
        if isinstance(expression, CallExpression):
            if isinstance(expression.callee, VariableExpression) and expression.callee.name == "say":
                for arg in expression.arguments:
                    self._compile_expression(arg.value, locals_map)
                self.chunk.emit(Op.SAY, line)
                self.chunk.emit_u16(len(expression.arguments))
                return
            # Method-style call: known class → CALL_KNOWN; typed list/str/hash →
            # LEN/HOST_CALL; otherwise CALL_METHOD (instance method or builtin).
            if isinstance(expression.callee, MemberExpression):
                if self._try_compile_class_method_call(expression, locals_map, line):
                    return
                method = expression.callee.name
                class_name = self._class_name_for_object(expression.callee.object, locals_map)
                if class_name and method in self._classes[class_name].field_names:
                    raise NativeCompileError(
                        f"calling field '{method}' is not supported on native runtime",
                        expression.location,
                    )
                static = self._static_type(expression.callee.object, locals_map)
                collection = static in ("list", "str", "hash")
                if class_name is None and not collection and self._can_compile_dynamic_method(method):
                    self._emit_call_method(expression, locals_map, line)
                    if method in MUTATING_METHODS and isinstance(
                        expression.callee.object, VariableExpression
                    ):
                        self._emit_index_mutation_check(
                            expression.callee.object.name, locals_map, line
                        )
                    return
                if method == "length" and not expression.arguments and not class_name:
                    self._compile_expression(expression.callee.object, locals_map)
                    self.chunk.emit(Op.LEN, line)
                    return
                if method in self._prelude or method in _RUST_BUILTINS:
                    arguments = self._builtin_args(method, expression.arguments, True, expression.location)
                    self._compile_expression(expression.callee.object, locals_map)
                    for arg in arguments:
                        self._compile_expression(arg.value, locals_map)
                    name_idx = self.chunk.add_const(self._host_name(method))
                    self.chunk.emit(Op.HOST_CALL, line)
                    self.chunk.emit_u16(len(arguments) + 1)
                    self.chunk.emit_u32(name_idx)
                    if method in MUTATING_METHODS and isinstance(
                        expression.callee.object, VariableExpression
                    ):
                        self._emit_index_mutation_check(
                            expression.callee.object.name, locals_map, line
                        )
                    return
                raise NativeCompileError(
                    f"member '{method}' not yet on native runtime",
                    expression.location,
                )
            if isinstance(expression.callee, VariableExpression):
                name = expression.callee.name
                is_value = name in locals_map or name in self._shared_globals
                if not is_value and name in self._function_index:
                    index = self._function_index[name]
                    params = self._function_decls[index].parameters
                    pushed = self._compile_user_args(
                        params, expression.arguments, locals_map, expression.location
                    )
                    self.chunk.emit(Op.CALL_KNOWN, line)
                    self.chunk.emit_u16(len(pushed))
                    self.chunk.emit_u32(self._call_entry(index, params, pushed, locals_map))
                    return
                if not is_value and name in self._classes:
                    self._compile_positional_construction(expression, locals_map)
                    return
                if not is_value and (name in self._prelude or name in _RUST_BUILTINS):
                    arguments = self._builtin_args(name, expression.arguments, False, expression.location)
                    for arg in arguments:
                        self._compile_expression(arg.value, locals_map)
                    name_idx = self.chunk.add_const(self._host_name(name))
                    self.chunk.emit(Op.HOST_CALL, line)
                    self.chunk.emit_u16(len(arguments))
                    self.chunk.emit_u32(name_idx)
                    if (
                        name in MUTATING_METHODS
                        and arguments
                        and isinstance(arguments[0].value, VariableExpression)
                    ):
                        self._emit_index_mutation_check(
                            arguments[0].value.name, locals_map, line
                        )
                    return
            if any(arg.name for arg in expression.arguments):
                raise NativeCompileError(
                    "named arguments to a function value are not supported on native runtime",
                    expression.location,
                )
            for arg in expression.arguments:
                self._compile_expression(arg.value, locals_map)
            self._compile_expression(expression.callee, locals_map)
            self.chunk.emit(Op.CALL, line)
            self.chunk.emit_u16(len(expression.arguments))
            return
        if isinstance(expression, IfExpression):
            self._compile_expression(expression.condition, locals_map)
            jump_else = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            self._compile_expression(expression.then_branch, locals_map)
            jump_end = self.chunk.current()
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(0)
            else_pos = self.chunk.current()
            self.chunk.patch_i32(jump_else + 1, else_pos - (jump_else + 5))
            self._compile_expression(expression.else_branch, locals_map)
            self.chunk.patch_i32(jump_end + 1, self.chunk.current() - (jump_end + 5))
            return
        if isinstance(expression, ListLiteral):
            for element in expression.elements:
                self._compile_expression(element, locals_map)
            self.chunk.emit(Op.MAKE_LIST, line)
            self.chunk.emit_u16(len(expression.elements))
            return
        if isinstance(expression, HashLiteral):
            for pair in expression.pairs:
                # pair.key is a raw lexeme, same as StringLiteralExpression.
                key_idx = self.chunk.add_const(unescape_string(pair.key))
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(key_idx)
                self._compile_expression(pair.value, locals_map)
            self.chunk.emit(Op.MAKE_HASH, line)
            self.chunk.emit_u16(len(expression.pairs))
            return
        if isinstance(expression, IndexExpression):
            self._compile_expression(expression.target, locals_map)
            self._compile_expression(expression.index, locals_map)
            self.chunk.emit(Op.INDEX_GET, line)
            return
        if isinstance(expression, MemberExpression):
            if self._try_compile_class_field_read(expression, locals_map, line):
                return
            if self._try_compile_type_method_value(expression, locals_map, line):
                return
            raise NativeCompileError(
                f"member '{expression.name}' not yet on native runtime",
                expression.location,
            )
        if isinstance(expression, ClassConstruction):
            self._compile_class_construction(expression, locals_map)
            return
        raise NativeCompileError(
            f"not supported on native runtime: {type(expression).__name__}",
            expression.location,
        )


    def _class_name_for_object(
        self, object_expr: Expression, locals_map: dict[str, int]
    ) -> str | None:
        if isinstance(object_expr, VariableExpression):
            name = object_expr.name
            if name == "this":
                return self._current_class
            if name in self._local_class_types:
                return self._local_class_types[name]
            if name not in locals_map and self._global_class_types.get(name) in self._classes:
                return self._global_class_types[name]
        static = self._static_type(object_expr, locals_map)
        if static in self._classes:
            return static
        return None

    def _can_compile_dynamic_method(self, method: str) -> bool:
        if method in self._prelude or method in _RUST_BUILTINS:
            return True
        return any(method in meta.instance_methods for meta in self._classes.values())

    def _emit_call_method(
        self, expression: CallExpression, locals_map: dict[str, int], line: int
    ) -> None:
        callee = expression.callee
        assert isinstance(callee, MemberExpression)
        if any(arg.name for arg in expression.arguments):
            raise NativeCompileError(
                "named arguments to a method value are not supported on native runtime",
                expression.location,
            )
        self._compile_expression(callee.object, locals_map)
        for arg in expression.arguments:
            self._compile_expression(arg.value, locals_map)
        name_idx = self.chunk.add_const(callee.name)
        self.chunk.emit(Op.CALL_METHOD, line)
        self.chunk.emit_u16(len(expression.arguments) + 1)
        self.chunk.emit_u32(name_idx)

    def _try_compile_class_method_call(
        self, expression: CallExpression, locals_map: dict[str, int], line: int
    ) -> bool:
        callee = expression.callee
        if not isinstance(callee, MemberExpression):
            return False
        method = callee.name
        type_target = (
            isinstance(callee.object, VariableExpression)
            and callee.object.name in self._classes
        )
        if type_target:
            meta = self._classes[callee.object.name]
            func_idx = meta.type_methods.get(method, meta.instance_methods.get(method))
            if func_idx is None:
                return False
            params = self._function_decls[func_idx].parameters
            pushed = self._compile_user_args(
                params, expression.arguments, locals_map, expression.location
            )
            self.chunk.emit(Op.CALL_KNOWN, line)
            self.chunk.emit_u16(len(pushed))
            self.chunk.emit_u32(self._call_entry(func_idx, params, pushed, locals_map))
            return True
        class_name = self._class_name_for_object(callee.object, locals_map)
        if class_name is None:
            return False
        meta = self._classes.get(class_name)
        if meta is None or method not in meta.instance_methods:
            return False
        # Only push receiver once we know this is an instance method.
        self._compile_expression(callee.object, locals_map)
        func_idx = meta.instance_methods[method]
        params = self._function_decls[func_idx].parameters
        pushed = self._compile_user_args(
            params[1:], expression.arguments, locals_map, expression.location
        )
        self.chunk.emit(Op.CALL_KNOWN, line)
        self.chunk.emit_u16(len(pushed) + 1)
        self.chunk.emit_u32(self._call_entry(func_idx, params, [callee.object, *pushed], locals_map))
        return True

    def _try_compile_class_field_read(
        self, expression: MemberExpression, locals_map: dict[str, int], line: int
    ) -> bool:
        if isinstance(expression.object, VariableExpression):
            if expression.object.name in self._classes:
                return False
        class_name = self._class_name_for_object(expression.object, locals_map)
        if class_name is None:
            return False
        meta = self._classes.get(class_name)
        if meta is None or expression.name not in meta.field_names:
            return False
        self._compile_expression(expression.object, locals_map)
        name_idx = self.chunk.add_const(expression.name)
        self.chunk.emit(Op.GET_FIELD, line)
        self.chunk.emit_u32(name_idx)
        return True

    def _try_compile_type_method_value(
        self, expression: MemberExpression, locals_map: dict[str, int], line: int
    ) -> bool:
        if not isinstance(expression.object, VariableExpression):
            return False
        class_name = expression.object.name
        if class_name not in self._classes:
            return False
        meta = self._classes[class_name]
        func_idx = meta.type_methods.get(expression.name)
        if func_idx is None:
            func_idx = meta.instance_methods.get(expression.name)
        if func_idx is None:
            return False
        if class_name in locals_map or class_name in self._shared_globals:
            return False
        const_idx = self.chunk.add_const(("fn", func_idx))
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(const_idx)
        return True

    def _compile_class_construction(
        self, expression: ClassConstruction, locals_map: dict[str, int]
    ) -> None:
        meta = self._classes.get(expression.class_name)
        if meta is None:
            raise NativeCompileError(
                f"unknown class '{expression.class_name}'",
                expression.location,
            )
        self._emit_construction(meta, list(expression.fields), locals_map, _pos(expression))

    def _compile_positional_construction(
        self, expression: CallExpression, locals_map: dict[str, int]
    ) -> None:
        name = expression.callee.name  # type: ignore[union-attr]
        meta = self._classes[name]
        arguments = expression.arguments
        if any(arg.name for arg in arguments) or len(arguments) > len(meta.field_names):
            raise NativeCompileError(
                f"invalid positional construction of '{name}'", expression.location
            )
        for field_name in meta.field_names[len(arguments) :]:
            if field_name not in meta.field_defaults:
                raise NativeCompileError(
                    f"positional construction of '{name}' is missing field '{field_name}'",
                    expression.location,
                )
        provided = [(meta.field_names[index], arg.value) for index, arg in enumerate(arguments)]
        self._emit_construction(meta, provided, locals_map, _pos(expression))

    def _emit_construction(
        self,
        meta: _ClassMeta,
        provided: list[tuple[str, Expression]],
        locals_map: dict[str, int],
        line: int,
    ) -> None:
        """Provided values in source order, then defaults, then type checks; NEW takes declaration order."""
        values = dict(provided)
        provided_names = [name for name, _ in provided]
        declared_order = [name for name in meta.field_names if name in values]
        missing_defaults = [
            meta.field_defaults[name]
            for name in meta.field_names
            if name not in values and name in meta.field_defaults
        ]
        direct = provided_names == declared_order and all(
            _literal_value(default)[0] for default in missing_defaults
        )

        def field_message(field_name: str) -> str:
            type_ann = meta.field_types.get(field_name)
            return f"[E2001] Cannot assign {{}} to {format_type(type_ann)} variable '{field_name}'"

        def check(field_name: str, value: Expression | None) -> None:
            type_ann = meta.field_types.get(field_name)
            if type_ann is not None:
                self._emit_type_check(
                    type_ann, field_message(field_name), line, value=value, locals_map=locals_map
                )

        if direct:
            for field_name in meta.field_names:
                if field_name in values:
                    expr = values[field_name]
                    self._compile_expression(expr, locals_map)
                    check(field_name, expr)
                elif field_name in meta.field_defaults:
                    expr = meta.field_defaults[field_name]
                    self._compile_expression(expr, locals_map)
                    check(field_name, expr)
                else:
                    self.chunk.emit(Op.LOAD_CONST, line)
                    self.chunk.emit_u32(self.chunk.add_const(None))
            self.chunk.emit(Op.NEW, line)
            self.chunk.emit_u32(meta.class_id)
            return

        slots: dict[str, int] = {}
        sources: dict[str, Expression] = {}

        def evaluate(field_name: str, expr: Expression) -> None:
            self._compile_expression(expr, locals_map)
            slot = self._local(locals_map, f"#field{len(locals_map)}")
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
            slots[field_name] = slot
            sources[field_name] = expr

        for field_name, expr in provided:
            evaluate(field_name, expr)
        for field_name in meta.field_names:
            if field_name not in values and field_name in meta.field_defaults:
                evaluate(field_name, meta.field_defaults[field_name])
        for field_name in meta.field_names:
            if field_name in slots and field_name in meta.field_types:
                self._emit_type_check(
                    meta.field_types[field_name],
                    field_message(field_name),
                    line,
                    value=sources[field_name],
                    locals_map=locals_map,
                    slot=slots[field_name],
                )
        for field_name in meta.field_names:
            if field_name in slots:
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(slots[field_name])
            else:
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(self.chunk.add_const(None))
        self.chunk.emit(Op.NEW, line)
        self.chunk.emit_u32(meta.class_id)


def compile_program(program: Program, *, require_std: bool = True) -> bytes:
    return BytecodeCompiler(require_std=require_std).compile(program)
