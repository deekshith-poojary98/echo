"""Compile analyzed Echo AST to bytecode chunks for the native VM."""

from __future__ import annotations

from echo.errors import EchoError
from echo.frontend.ast.nodes import (
    AssignmentStatement,
    BinaryExpression,
    BreakStatement,
    CallExpression,
    CompoundAssignment,
    ContinueStatement,
    Expression,
    ExpressionStatement,
    ForStatement,
    ForeachStatement,
    FunctionDeclaration,
    IfExpression,
    IfStatement,
    IndexAssignment,
    HashLiteral,
    IndexExpression,
    ListLiteral,
    LiteralExpression,
    MemberExpression,
    Program,
    ReturnStatement,
    Statement,
    StringInterpolation,
    StringLiteralExpression,
    UnaryExpression,
    VariableDeclaration,
    VariableExpression,
    WhileStatement,
)
from echo.runtime.bytecode import Chunk, FunctionInfo, Op, encode_chunk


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


def _op_lexeme(operator) -> str:
    return operator.lexeme if hasattr(operator, "lexeme") else str(operator)


class BytecodeCompiler:
    def __init__(self) -> None:
        self.chunk = Chunk()
        self._function_index: dict[str, int] = {}
        self._pending_bodies: list[tuple[FunctionDeclaration, int]] = []

    def compile(self, program: Program) -> bytes:
        for statement in program.statements:
            if isinstance(statement, FunctionDeclaration):
                self._register_function(statement)

        main = FunctionInfo(name="<main>", arity=0, local_count=0)
        main_index = len(self.chunk.functions)
        self.chunk.functions.append(main)

        for declaration, index in list(self._pending_bodies):
            self._compile_function_body(declaration, index)

        main_start = self.chunk.current()
        locals_map: dict[str, int] = {}
        for statement in program.statements:
            if isinstance(statement, FunctionDeclaration):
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

    def _register_function(self, declaration: FunctionDeclaration) -> None:
        if declaration.name in self._function_index:
            raise NativeCompileError(f"duplicate function '{declaration.name}'", declaration.location)
        index = len(self.chunk.functions)
        info = FunctionInfo(
            name=declaration.name,
            arity=len(declaration.parameters),
            local_count=len(declaration.parameters),
        )
        self.chunk.functions.append(info)
        self._function_index[declaration.name] = index
        self._pending_bodies.append((declaration, index))
        self.chunk.add_const(("fn", index))

    def _compile_function_body(self, declaration: FunctionDeclaration, index: int) -> None:
        start = self.chunk.current()
        locals_map: dict[str, int] = {}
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

    def _local(self, locals_map: dict[str, int], name: str) -> int:
        if name not in locals_map:
            locals_map[name] = len(locals_map)
        return locals_map[name]

    def _compile_statement(self, statement: Statement, locals_map: dict[str, int]) -> None:
        line = statement.location.line if statement.location else 1
        if isinstance(statement, ExpressionStatement):
            self._compile_expression(statement.expression, locals_map)
            self.chunk.emit(Op.POP, line)
            return
        if isinstance(statement, VariableDeclaration):
            self._compile_expression(statement.initializer, locals_map)
            slot = self._local(locals_map, statement.name)
            self.chunk.emit(Op.STORE_LOCAL, line)
            self.chunk.emit_u16(slot)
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
            loop_start = self.chunk.current()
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
            return
        if isinstance(statement, ForStatement):
            self._compile_for(statement, locals_map)
            return
        if isinstance(statement, ForeachStatement):
            self._compile_foreach(statement, locals_map)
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
        if isinstance(statement, (BreakStatement, ContinueStatement)):
            raise NativeCompileError(
                f"{type(statement).__name__} not yet supported on native runtime",
                statement.location,
            )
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
        raise NativeCompileError(
            f"not supported on native runtime: {type(statement).__name__}",
            statement.location,
        )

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

    def _compile_for(self, statement: ForStatement, locals_map: dict[str, int]) -> None:
        line = statement.location.line if statement.location else 1
        slot = self._local(locals_map, statement.var)
        self._compile_expression(statement.start, locals_map)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(slot)
        loop_start = self.chunk.current()
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(slot)
        self._compile_expression(statement.end, locals_map)
        self.chunk.emit(Op.LE if statement.inclusive else Op.LT, line)
        jump_exit = self.chunk.current()
        self.chunk.emit(Op.JUMP_IF_FALSE, line)
        self.chunk.emit_i32(0)
        for child in statement.body:
            self._compile_statement(child, locals_map)
        self.chunk.emit(Op.LOAD_LOCAL, line)
        self.chunk.emit_u16(slot)
        self._compile_expression(statement.step, locals_map)
        self.chunk.emit(Op.ADD, line)
        self.chunk.emit(Op.STORE_LOCAL, line)
        self.chunk.emit_u16(slot)
        self.chunk.emit(Op.JUMP, line)
        self.chunk.emit_i32(loop_start - (self.chunk.current() + 4))
        exit_pos = self.chunk.current()
        self.chunk.patch_i32(jump_exit + 1, exit_pos - (jump_exit + 5))

    def _compile_expression(self, expression: Expression, locals_map: dict[str, int]) -> None:
        line = expression.location.line if expression.location else 1
        if isinstance(expression, LiteralExpression):
            idx = self.chunk.add_const(expression.value)
            self.chunk.emit(Op.LOAD_CONST, line)
            self.chunk.emit_u32(idx)
            return
        if isinstance(expression, StringLiteralExpression):
            idx = self.chunk.add_const(expression.value)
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
            if expression.name in self._function_index:
                const_idx = self.chunk.add_const(("fn", self._function_index[expression.name]))
                self.chunk.emit(Op.LOAD_CONST, line)
                self.chunk.emit_u32(const_idx)
                return
            if expression.name == "say":
                name_idx = self.chunk.add_const("say")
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
                # left; DUP; JUMP_IF_FALSE end; POP; right; end:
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
            if (
                isinstance(expression.callee, MemberExpression)
                and expression.callee.name == "length"
                and not expression.arguments
            ):
                self._compile_expression(expression.callee.object, locals_map)
                self.chunk.emit(Op.LEN, line)
                return
            for arg in expression.arguments:
                self._compile_expression(arg.value, locals_map)
            if isinstance(expression.callee, VariableExpression):
                name = expression.callee.name
                if name in self._function_index:
                    self.chunk.emit(Op.CALL_KNOWN, line)
                    self.chunk.emit_u16(len(expression.arguments))
                    self.chunk.emit_u32(self._function_index[name])
                    return
                if name not in locals_map:
                    # May resolve via GET_GLOBAL at runtime — keep dynamic CALL.
                    pass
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
            if expression.name == "length":
                self._compile_expression(expression.object, locals_map)
                self.chunk.emit(Op.LEN, line)
                return
            raise NativeCompileError(
                f"member '{expression.name}' not yet on native runtime",
                expression.location,
            )
        raise NativeCompileError(
            f"not supported on native runtime: {type(expression).__name__}",
            expression.location,
        )


def compile_program(program: Program) -> bytes:
    return BytecodeCompiler().compile(program)
