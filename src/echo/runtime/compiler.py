"""Compile analyzed Echo AST to bytecode chunks for the native VM."""

from __future__ import annotations

from dataclasses import dataclass, field

from echo.errors import EchoError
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
    ExportDeclaration,
    Expression,
    ExpressionStatement,
    ForStatement,
    ForeachStatement,
    FunctionDeclaration,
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
    TypeName,
    TypePattern,
    UnaryExpression,
    VariableDeclaration,
    VariableExpression,
    WhileStatement,
)
from echo.runtime.values import unescape_string
from echo.runtime.bytecode import (
    Chunk,
    ClassInfo,
    FunctionInfo,
    Op,
    encode_chunk,
    export_global,
    module_init_name,
)
from echo.runtime.builtins import core_builtin_names, prelude_builtin_names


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


def _op_lexeme(operator) -> str:
    return operator.lexeme if hasattr(operator, "lexeme") else str(operator)


@dataclass
class _ClassMeta:
    class_id: int
    name: str
    field_names: list[str]
    field_defaults: dict[str, Expression]
    instance_methods: dict[str, int]
    type_methods: dict[str, int]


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

    def compile(self, program: Program) -> bytes:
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
        main.local_count = len(locals_map)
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
        line = program.location.line if program.location else 1
        for abs_index in dep_init_abs_indices:
            self.chunk.emit(Op.CALL_KNOWN, line)
            self.chunk.emit_u16(0)
            operand_at = self.chunk.current()
            self.chunk.emit_u32(abs_index)
            self.chunk.absolute_call_operands.append(operand_at)

        for local, exporter_key, export_name in import_bindings:
            mangled = export_global(exporter_key, export_name)
            name_idx = self.chunk.add_const(mangled)
            self.chunk.emit(Op.GET_GLOBAL, line)
            self.chunk.emit_u32(name_idx)
            alias_idx = self.chunk.add_const(local)
            self.chunk.emit(Op.SET_GLOBAL, line)
            self.chunk.emit_u32(alias_idx)

        locals_map: dict[str, int] = {}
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
        init_info.local_count = len(locals_map)
        self.chunk.functions[init_index] = init_info
        return self.chunk, init_index

    def _compile_export_variable(
        self, declaration: VariableDeclaration, locals_map: dict[str, int]
    ) -> None:
        line = declaration.location.line if declaration.location else 1
        self._compile_expression(declaration.initializer, locals_map)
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
            info = FunctionInfo(
                name=qualified,
                arity=len(method.parameters),
                local_count=len(method.parameters),
            )
            self.chunk.functions.append(info)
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
        )

    def _register_function(self, declaration: FunctionDeclaration) -> None:
        if declaration.name in self._function_index:
            raise NativeCompileError(f"duplicate function '{declaration.name}'", declaration.location)
        index = len(self.chunk.functions)
        func_name = (
            f"{self._module_key}::{declaration.name}" if self._module_key else declaration.name
        )
        info = FunctionInfo(
            name=func_name,
            arity=len(declaration.parameters),
            local_count=len(declaration.parameters),
        )
        self.chunk.functions.append(info)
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
        for param in declaration.parameters:
            locals_map[param.name] = len(locals_map)
        body = declaration.body
        line = declaration.location.line if declaration.location else 1
        if isinstance(body, list):
            for statement in body:
                self._compile_statement(statement, locals_map)
        else:
            self._compile_expression(body, locals_map)
            self.chunk.emit(Op.RETURN, line)
            info = self.chunk.functions[index]
            info.code_offset = start
            info.code_len = self.chunk.current() - start
            info.local_count = max(info.local_count, len(locals_map))
            self.chunk.functions[index] = info
            self._current_class = prev_class
            return
        null_idx = self.chunk.add_const(None)
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(null_idx)
        self.chunk.emit(Op.RETURN, line)
        info = self.chunk.functions[index]
        info.code_offset = start
        info.code_len = self.chunk.current() - start
        info.local_count = max(info.local_count, len(locals_map))
        self.chunk.functions[index] = info
        self._current_class = prev_class

    def _local(self, locals_map: dict[str, int], name: str) -> int:
        if name not in locals_map:
            locals_map[name] = len(locals_map)
        return locals_map[name]

    def _compile_statement(self, statement: Statement, locals_map: dict[str, int]) -> None:
        line = statement.location.line if statement.location else 1
        if isinstance(statement, ExpressionStatement):
            expr = statement.expression
            if (
                isinstance(expr, CallExpression)
                and isinstance(expr.callee, VariableExpression)
                and expr.callee.name == "fail"
            ):
                self._compile_fail(expr, locals_map)
                return
            self._compile_expression(expr, locals_map)
            self.chunk.emit(Op.POP, line)
            return
        if isinstance(statement, VariableDeclaration):
            self._compile_expression(statement.initializer, locals_map)
            slot = self._local(locals_map, statement.name)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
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
            slot = self._local(locals_map, statement.name)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
            return
        if isinstance(statement, CompoundAssignment):
            slot = self._local(locals_map, statement.name)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
            self._compile_expression(statement.value, locals_map)
            base = _op_lexeme(statement.operator).replace("=", "")
            bin_op = _BIN_OPS.get(base)
            if bin_op is None:
                raise NativeCompileError(
                    f"unsupported compound operator '{_op_lexeme(statement.operator)}'",
                    statement.location,
                )
            self.chunk.emit(bin_op, line)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
            return
        if isinstance(statement, IfStatement):
            self._compile_expression(statement.condition, locals_map)
            jump_else = self.chunk.current()
            self.chunk.emit(Op.JUMP_IF_FALSE, line)
            self.chunk.emit_i32(0)
            for child in statement.then_branch:
                self._compile_statement(child, locals_map)
            jump_end = self.chunk.current()
            self.chunk.emit(Op.JUMP, line)
            self.chunk.emit_i32(0)
            else_pos = self.chunk.current()
            self.chunk.patch_i32(jump_else + 1, else_pos - (jump_else + 5))
            for child in statement.else_branch or []:
                self._compile_statement(child, locals_map)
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
            slot = self._local(locals_map, statement.name)
            self.chunk.emit(Op.LOAD_LOCAL, line)
            self.chunk.emit_u16(slot)
            self._compile_expression(statement.indices[0], locals_map)
            self._compile_expression(statement.value, locals_map)
            self.chunk.emit(Op.INDEX_SET, line)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
            return
        if isinstance(statement, IndexCompoundAssignment):
            self._compile_index_compound(statement, locals_map)
            return
        if isinstance(statement, MemberAssignment):
            self._compile_expression(statement.object, locals_map)
            self._compile_expression(statement.value, locals_map)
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
        line = statement.location.line if statement.location else 1
        self._compile_expression(statement.discriminant, locals_map)
        disc_slot = self._local(locals_map, f"__switch_disc_{line}")
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(disc_slot)
        end_jumps: list[int] = []
        for arm in statement.arms:
            jump_fail: int | None = None
            if arm.pattern is not None:
                self._compile_switch_arm_test(arm, disc_slot, locals_map, line)
                jump_fail = self.chunk.current()
                self.chunk.emit(Op.JUMP_IF_FALSE, line)
                self.chunk.emit_i32(0)
                if isinstance(arm.pattern, TypePattern):
                    if arm.pattern.binding is not None:
                        bind_slot = self._local(locals_map, arm.pattern.binding)
                        self.chunk.emit(Op.LOAD_LOCAL, line)
                        self.chunk.emit_u16(disc_slot)
                        self.chunk.emit(Op.STORE_LOCAL, line)
                        self.chunk.emit_u16(bind_slot)
            for child in arm.body:
                self._compile_statement(child, locals_map)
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

    def _compile_fail(self, expression: CallExpression, locals_map: dict[str, int]) -> None:
        line = expression.location.line if expression.location else 1
        if expression.arguments:
            self._compile_expression(expression.arguments[0].value, locals_map)
        else:
            idx = self.chunk.add_const("fail")
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(idx)
        self.chunk.emit(Op.ABORT, line)

    def _store_member_object_if_named(
        self, object_expr: Expression, locals_map: dict[str, int], line: int
    ) -> None:
        if isinstance(object_expr, VariableExpression):
            slot = self._local(locals_map, object_expr.name)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)

    def _compile_member_compound(
        self, statement: MemberCompoundAssignment, locals_map: dict[str, int]
    ) -> None:
        line = statement.location.line if statement.location else 1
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
        self.chunk.emit(Op.SET_FIELD, line)
        self.chunk.emit_u32(name_idx)
        self._store_member_object_if_named(statement.object, locals_map, line)

    def _compile_index_compound(self, statement: IndexCompoundAssignment, locals_map: dict[str, int]) -> None:
        base = _op_lexeme(statement.operator).replace("=", "")
        # Clean path without the mistaken POP
        line = statement.location.line if statement.location else 1
        if len(statement.indices) != 1:
            raise NativeCompileError("native runtime supports one index only", statement.location)
        slot = self._local(locals_map, statement.name)
        tmp = self._local(locals_map, f"__idx_cmp_{line}")
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(slot)
        self._compile_expression(statement.indices[0], locals_map)
        self.chunk.emit(Op.INDEX_GET, line)
        self._compile_expression(statement.value, locals_map)
        bin_op = _BIN_OPS.get(base)
        if bin_op is None:
            raise NativeCompileError(
                f"unsupported compound operator '{_op_lexeme(statement.operator)}'",
                statement.location,
            )
        self.chunk.emit(bin_op, line)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(tmp)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(slot)
        self._compile_expression(statement.indices[0], locals_map)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(tmp)
        self.chunk.emit(Op.INDEX_SET, line)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(slot)

    def _patch_breaks(self, ctx: _LoopCtx, exit_pos: int) -> None:
        for jump in ctx.break_jumps:
            self.chunk.patch_i32(jump + 1, exit_pos - (jump + 5))

    def _patch_continues(self, ctx: _LoopCtx, continue_pos: int) -> None:
        for jump in ctx.continue_jumps:
            self.chunk.patch_i32(jump + 1, continue_pos - (jump + 5))

    def _compile_while(self, statement: WhileStatement, locals_map: dict[str, int]) -> None:
        line = statement.location.line if statement.location else 1
        loop_start = self.chunk.current()
        ctx = _LoopCtx(continue_target=loop_start)
        self._loops.append(ctx)
        self._compile_expression(statement.condition, locals_map)
        jump_exit = self.chunk.current()
        self.chunk.emit(Op.JUMP_IF_FALSE, line)
        self.chunk.emit_i32(0)
        for child in statement.body:
            self._compile_statement(child, locals_map)
        self.chunk.emit(Op.JUMP, line)
        self.chunk.emit_i32(loop_start - (self.chunk.current() + 4))
        exit_pos = self.chunk.current()
        self.chunk.patch_i32(jump_exit + 1, exit_pos - (jump_exit + 5))
        self._patch_breaks(ctx, exit_pos)
        self._loops.pop()

    def _compile_foreach(self, statement: ForeachStatement, locals_map: dict[str, int]) -> None:
        """foreach x: T in xs { body } → index loop over list length."""
        line = statement.location.line if statement.location else 1
        list_slot = self._local(locals_map, f"__foreach_list_{line}")
        idx_slot = self._local(locals_map, f"__foreach_i_{line}")
        var_slot = self._local(locals_map, statement.var)
        self._compile_expression(statement.iterable, locals_map)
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
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(var_slot)
        for child in statement.body:
            self._compile_statement(child, locals_map)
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

    def _compile_for(self, statement: ForStatement, locals_map: dict[str, int]) -> None:
        """Numeric for: cache bounds, abort on by 0, compare using step sign."""
        line = statement.location.line if statement.location else 1
        slot = self._local(locals_map, statement.var)
        end_slot = self._local(locals_map, f"__for_end_{line}")
        step_slot = self._local(locals_map, f"__for_step_{line}")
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
        msg_idx = self.chunk.add_const("for-loop step 'by 0' is not allowed")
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
        for child in statement.body:
            self._compile_statement(child, locals_map)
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

    def _compile_expression(self, expression: Expression, locals_map: dict[str, int]) -> None:
        line = expression.location.line if expression.location else 1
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
            if expression.name in locals_map:
                self.chunk.emit(Op.LOAD_LOCAL, line)
                self.chunk.emit_u16(locals_map[expression.name])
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
            if isinstance(expression.callee, VariableExpression) and expression.callee.name == "fail":
                self._compile_fail(expression, locals_map)
                # leave null for expression context
                null_idx = self.chunk.add_const(None)
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(null_idx)
                return
            # Method-style builtin: xs.push(1) → HOST_CALL push(xs, 1)
            if isinstance(expression.callee, MemberExpression):
                if self._try_compile_class_method_call(expression, locals_map, line):
                    return
                method = expression.callee.name
                if (
                    method == "length"
                    and not expression.arguments
                    and not self._class_name_for_object(
                        expression.callee.object, locals_map
                    )
                ):
                    self._compile_expression(expression.callee.object, locals_map)
                    self.chunk.emit(Op.LEN, line)
                    return
                if method in self._prelude or method in _RUST_BUILTINS:
                    self._compile_expression(expression.callee.object, locals_map)
                    for arg in expression.arguments:
                        self._compile_expression(arg.value, locals_map)
                    name_idx = self.chunk.add_const(method)
                    self.chunk.emit(Op.HOST_CALL, line)
                    self.chunk.emit_u16(len(expression.arguments) + 1)
                    self.chunk.emit_u32(name_idx)
                    return
                raise NativeCompileError(
                    f"member '{method}' not yet on native runtime",
                    expression.location,
                )
            for arg in expression.arguments:
                self._compile_expression(arg.value, locals_map)
            if isinstance(expression.callee, VariableExpression):
                name = expression.callee.name
                if name in locals_map:
                    self._compile_expression(expression.callee, locals_map)
                    self.chunk.emit(Op.CALL, line)
                    self.chunk.emit_u16(len(expression.arguments))
                    return
                if name in self._function_index:
                    self.chunk.emit(Op.CALL_KNOWN, line)
                    self.chunk.emit_u16(len(expression.arguments))
                    self.chunk.emit_u32(self._function_index[name])
                    return
                if name in self._prelude or name in _RUST_BUILTINS:
                    name_idx = self.chunk.add_const(name)
                    self.chunk.emit(Op.HOST_CALL, line)
                    self.chunk.emit_u16(len(expression.arguments))
                    self.chunk.emit_u32(name_idx)
                    return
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
                key_idx = self.chunk.add_const(pair.key)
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
            if expression.name == "length":
                self._compile_expression(expression.object, locals_map)
                self.chunk.emit(Op.LEN, line)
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
            if object_expr.name == "this":
                return self._current_class
            if object_expr.name in self._local_class_types:
                return self._local_class_types[object_expr.name]
            if object_expr.name in self._classes:
                return None
        return None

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
            if method in meta.type_methods:
                func_idx = meta.type_methods[method]
                for arg in expression.arguments:
                    self._compile_expression(arg.value, locals_map)
                self.chunk.emit(Op.CALL_KNOWN, line)
                self.chunk.emit_u16(len(expression.arguments))
                self.chunk.emit_u32(func_idx)
                return True
            if method in meta.instance_methods:
                func_idx = meta.instance_methods[method]
                for arg in expression.arguments:
                    self._compile_expression(arg.value, locals_map)
                self.chunk.emit(Op.CALL_KNOWN, line)
                self.chunk.emit_u16(len(expression.arguments))
                self.chunk.emit_u32(func_idx)
                return True
            return False
        class_name = self._class_name_for_object(callee.object, locals_map)
        if class_name is None:
            return False
        meta = self._classes.get(class_name)
        if meta is None or method not in meta.instance_methods:
            return False
        # Only push receiver once we know this is an instance method.
        self._compile_expression(callee.object, locals_map)
        func_idx = meta.instance_methods[method]
        for arg in expression.arguments:
            self._compile_expression(arg.value, locals_map)
        self.chunk.emit(Op.CALL_KNOWN, line)
        self.chunk.emit_u16(len(expression.arguments) + 1)
        self.chunk.emit_u32(func_idx)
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
        const_idx = self.chunk.add_const(("fn", func_idx))
        self.chunk.emit(Op.LOAD_CONST, line)
        self.chunk.emit_u32(const_idx)
        return True

    def _compile_class_construction(
        self, expression: ClassConstruction, locals_map: dict[str, int]
    ) -> None:
        line = expression.location.line if expression.location else 1
        meta = self._classes.get(expression.class_name)
        if meta is None:
            raise NativeCompileError(
                f"unknown class '{expression.class_name}'",
                expression.location,
            )
        provided = {name: expr for name, expr in expression.fields}
        for field_name in meta.field_names:
            if field_name in provided:
                self._compile_expression(provided[field_name], locals_map)
            elif field_name in meta.field_defaults:
                self._compile_expression(meta.field_defaults[field_name], locals_map)
            else:
                null_idx = self.chunk.add_const(None)
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(null_idx)
        self.chunk.emit(Op.NEW, line)
        self.chunk.emit_u32(meta.class_id)


def compile_program(program: Program, *, require_std: bool = True) -> bytes:
    return BytecodeCompiler(require_std=require_std).compile(program)
