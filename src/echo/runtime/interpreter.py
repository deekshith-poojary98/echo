from __future__ import annotations

import sys
import threading
from dataclasses import dataclass
from functools import cmp_to_key

from echo.core.hashes import ensure, require_hash, take, take_last, wipe
from echo.core.lists import count_of, empty, find, insert_at, pull, push, remove_value, require_list
from echo.core.strings import apply_format, require_string
from echo.errors import (
    ArgumentError,
    EchoError,
    EchoIndexError,
    EchoNameError,
    EchoRuntimeError,
    EchoTypeError,
    SourceLocation,
)
from echo.frontend.ast.nodes import (
    AssignmentStatement,
    BinaryExpression,
    BreakStatement,
    CallExpression,
    CompoundAssignment,
    ClassConstruction,
    ClassDeclaration,
    ContinueStatement,
    DestructureAssignment,
    DestructureDeclaration,
    ExportDeclaration,
    Expression,
    ExpressionStatement,
    ForStatement,
    ForeachStatement,
    FunctionDeclaration,
    HashLiteral,
    HashPattern,
    IfExpression,
    IfStatement,
    ImportDeclaration,
    IndexAssignment,
    IndexCompoundAssignment,
    IndexExpression,
    InterfaceDeclaration,
    LambdaExpression,
    ListLiteral,
    ListPattern,
    LiteralExpression,
    LiteralPattern,
    MemberAssignment,
    MemberCompoundAssignment,
    MemberExpression,
    NamePattern,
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
    TypeName,
    TypePattern,
    UnaryExpression,
    UseStatement,
    VariableDeclaration,
    VariableExpression,
    WatchStatement,
    WhileStatement,
    list_pattern_fixed,
    list_pattern_rest,
    hash_pattern_fixed,
    hash_pattern_rest,
)
from echo.frontend.tokens import TokenType
from echo.runtime.instances import ClassInstance, ClassRecord
from echo.runtime.builtins import (
    BUILTIN_NAMES,
    MUTATING_METHODS,
    as_bool,
    as_float,
    as_float_or,
    as_int,
    as_int_or,
    builtin_value,
    do_abs,
    do_args,
    do_ask,
    do_assert,
    do_ceil,
    do_chunk,
    do_clone,
    do_contains,
    do_copy_file,
    do_cwd,
    do_days,
    do_ends_with,
    do_env,
    do_env_or,
    do_exit,
    do_expect,
    do_expect_eq,
    do_expect_neq,
    do_fail,
    do_file_exists,
    do_flatten,
    do_floor,
    do_format_time,
    do_has,
    do_hours,
    do_http_get,
    do_http_get_or,
    do_http_ok,
    do_http_post,
    do_http_post_or,
    do_http_redirect,
    do_index_of,
    do_is_dir,
    do_join,
    do_last_index_of,
    do_length,
    do_list_files,
    do_max,
    do_merge,
    do_min,
    do_minutes,
    do_mkdir,
    do_mkdir_all,
    do_now,
    do_pad_end,
    do_pad_start,
    do_parse_json,
    do_parse_json_or,
    do_parse_time,
    do_path_join,
    do_random,
    do_random_int,
    do_range_list,
    do_range_values,
    do_read_file,
    do_read_file_or,
    do_read_line,
    do_regex_find,
    do_regex_match,
    do_regex_replace,
    do_regex_split,
    do_remove_file,
    do_remove_tree,
    do_repeat,
    do_replace,
    do_replace_first,
    do_reverse,
    do_run,
    do_slice,
    do_split,
    do_starts_with,
    do_unique,
    do_url_decode,
    do_url_encode,
    do_url_join,
    do_url_query,
    do_base64_decode,
    do_base64_encode,
    do_wait,
    do_write_file,
    do_write_json,
    do_yaml_parse,
    do_yaml_parse_or,
    do_yaml_write,
    do_zip,
    prelude_builtin_names,
    require_int_convertible,
    check_builtin_arity,
    resolve_builtin_args,
)
from echo.runtime.host import Host
from echo.runtime.context import Environment
from echo.runtime.freeze import freeze, require_unfrozen
from echo.runtime.testing import TestSession
from echo.runtime.functions import (
    BoundBuiltin,
    BoundMethod,
    BreakSignal,
    ContinueSignal,
    EchoBuiltin,
    EchoFunction,
    ReturnValue,
    UnboundMethod,
    bind_arguments,
    callable_name,
    check_return,
    is_echo_callable,
    is_native_function,
    undefined_function,
)
from echo.runtime.operators import binary_op, echo_equal, unary_op
from echo.runtime.values import (
    echo_print,
    echo_type_name,
    format_type,
    format_value,
    is_truthy,
    matches_type,
    raise_exact_shape_error,
    stringify,
    unescape_string,
    validate_type,
)


@dataclass(frozen=True)
class CallFrame:
    name: str
    call_site: SourceLocation | None


# `reverse` also works on strings, so it resolves its own receiver.
_STANDALONE_MUTATORS = MUTATING_METHODS - {"reverse"}

class Interpreter:
    def __init__(self, host: Host | None = None, test_session: TestSession | None = None) -> None:
        self.host = host or Host()
        self.test_session = test_session
        self.prelude_names = prelude_builtin_names(require_std=self.host.require_std)
        self._class_visibility_stack: list[int] = []
        self._watched: list[tuple[Environment, str]] = []
        self._frames: list[CallFrame] = []
        self._abort_frames: list[CallFrame] | None = None

    def use_full_prelude(self) -> None:
        self.prelude_names = BUILTIN_NAMES

    def use_host_prelude(self) -> None:
        self.prelude_names = prelude_builtin_names(require_std=self.host.require_std)

    def execute(self, program: Program, env: Environment | None = None) -> None:
        if not getattr(self, "_deep_stack", False):
            self._execute_on_deep_stack(program, env)
            return
        self._execute_body(program, env)

    def _execute_on_deep_stack(self, program: Program, env: Environment | None) -> None:
        """Run interpretation on a larger stack so recursion can go past ~150 frames."""
        box: dict[str, BaseException] = {}

        def target() -> None:
            self._deep_stack = True
            previous = sys.getrecursionlimit()
            try:
                sys.setrecursionlimit(max(previous, 30000))
                self._execute_body(program, env)
            except BaseException as exc:  # noqa: BLE001 — re-raise on the caller thread
                box["error"] = exc
            finally:
                sys.setrecursionlimit(previous)
                self._deep_stack = False

        try:
            threading.stack_size(64 * 1024 * 1024)
        except (ValueError, RuntimeError):
            self._execute_body(program, env)
            return
        worker = threading.Thread(target=target, name="echo-interpreter")
        try:
            worker.start()
        except RuntimeError:
            # Pyodide and other hosts without threads raise here
            # ("can't start new thread"). Run on the current thread.
            try:
                threading.stack_size(0)
            except (ValueError, RuntimeError):
                pass
            self._execute_body(program, env)
            return
        worker.join()
        try:
            threading.stack_size(0)
        except (ValueError, RuntimeError):
            pass
        error = box.get("error")
        if error is not None:
            raise error

    def _execute_body(self, program: Program, env: Environment | None = None) -> None:
        self._abort_frames = None
        self.global_env = env or Environment()
        try:
            for statement in program.statements:
                self.execute_statement(statement, self.global_env)
        except RecursionError as exc:
            # Deeply nested expressions (not just function calls) blow the
            # Python stack. Function bodies convert this in
            # _run_with_class_visibility so the Echo stack snapshot is kept.
            location = self._frames[-1].call_site if self._frames else program.location
            raise EchoRuntimeError(
                "Call stack nested too deeply",
                location,
                code="E2797",
            ) from exc
        except (BreakSignal, ContinueSignal) as exc:
            kind = "break" if isinstance(exc, BreakSignal) else "continue"
            location = self._frames[-1].call_site if self._frames else program.location
            raise EchoRuntimeError(
                f"'{kind}' statement outside loop",
                location,
                help_text=f"'{kind}' can only be used inside for/foreach/while loops.",
                code="E1004",
            ) from exc

    def execute_statement(self, statement: Statement, env: Environment) -> None:
        if isinstance(statement, TypeAliasStatement):
            return
        if isinstance(statement, ClassDeclaration):
            methods = {
                method.name: EchoFunction(method, env, class_id=id(statement))
                for method in statement.methods
            }
            getters = {
                getter.name: EchoFunction(getter, env, class_id=id(statement))
                for getter in statement.getters
            }
            setters = {
                setter.name: EchoFunction(setter, env, class_id=id(statement))
                for setter in statement.setters
            }
            from echo.frontend.ast.nodes import FunctionType, TypeName
            from echo.runtime.class_registry import register_class_methods

            typed: dict[str, FunctionType] = {}
            for method in statement.methods:
                if not method.parameters or method.parameters[0].name != "this":
                    continue
                rest = method.parameters[1:]
                return_type = method.return_type or TypeName(method.location, "void")
                typed[method.name] = FunctionType(
                    method.location,
                    [parameter.type for parameter in rest],
                    return_type,
                    any(parameter.variadic for parameter in rest),
                )
            record = ClassRecord(
                name=statement.name,
                methods=methods,
                field_defaults={
                    field.name: field.default
                    for field in statement.fields
                    if field.default is not None
                },
                field_types={field.name: field.type for field in statement.fields},
                method_types=typed,
                class_id=id(statement),
                closure=env,
                private_fields=frozenset(field.name for field in statement.fields if field.private),
                private_methods=frozenset(
                    method.name for method in statement.methods if method.private
                ),
                getters=getters,
                setters=setters,
                private_getters=frozenset(
                    getter.name for getter in statement.getters if getter.private
                ),
                private_setters=frozenset(
                    setter.name for setter in statement.setters if setter.private
                ),
            )
            env.define_class(statement.name, record)
            register_class_methods(statement.name, typed)
            return
        if isinstance(statement, InterfaceDeclaration):
            return
        if isinstance(statement, ImportDeclaration):
            return
        if isinstance(statement, ExportDeclaration):
            if statement.declaration is not None:
                self.execute_statement(statement.declaration, env)
            return
        if isinstance(statement, VariableDeclaration):
            value = self.evaluate(statement.initializer, env)
            validate_type(statement.name, value, statement.declared_type, statement.location)
            if env.is_watched(statement.name):
                self._watch(statement.name, value, env, location=statement.location)
            if statement.const:
                freeze(value)
            env.define(
                statement.name,
                value,
                statement.declared_type,
                mutable=not statement.const,
                const=statement.const,
            )
            return
        if isinstance(statement, DestructureDeclaration):
            value = self.evaluate(statement.initializer, env)
            self._unpack_pattern(
                statement.pattern,
                value,
                env,
                declare=True,
                const=statement.const,
                location=statement.location,
            )
            return
        if isinstance(statement, DestructureAssignment):
            value = self.evaluate(statement.value, env)
            self._unpack_pattern(
                statement.pattern,
                value,
                env,
                declare=False,
                const=False,
                location=statement.location,
            )
            return
        if isinstance(statement, AssignmentStatement):
            value = self.evaluate(statement.value, env)
            if statement.inferred_type is not None:
                validate_type(statement.name, value, statement.inferred_type, statement.location)
                if env.is_watched(statement.name):
                    self._watch(statement.name, value, env, location=statement.location)
                env.define(
                    statement.name,
                    value,
                    statement.inferred_type,
                    mutable=True,
                    const=False,
                )
                return
            if env.is_watched(statement.name):
                self._watch(statement.name, value, env, location=statement.location)
            env.assign(statement.name, value, statement.location)
            return
        if isinstance(statement, CompoundAssignment):
            current = env.get(statement.name, statement.location)
            rhs = self.evaluate(statement.value, env)
            op = {
                TokenType.PLUS_EQUAL: TokenType.PLUS,
                TokenType.MINUS_EQUAL: TokenType.MINUS,
                TokenType.STAR_EQUAL: TokenType.STAR,
                TokenType.SLASH_EQUAL: TokenType.SLASH,
                TokenType.PERCENT_EQUAL: TokenType.PERCENT,
            }[statement.operator.type]
            value = binary_op(op, current, rhs, statement.location)
            if env.is_watched(statement.name):
                self._watch(statement.name, value, env, location=statement.location)
            env.assign(statement.name, value, statement.location)
            return
        if isinstance(statement, IndexAssignment):
            env.require_mutable(statement.name, statement.location)
            container = env.get(statement.name, statement.location)
            inner = container
            for index_expr in statement.indices[:-1]:
                key = self.evaluate(index_expr, env)
                inner = self._index(inner, key, statement.location)
            final_key = self.evaluate(statement.indices[-1], env)
            value = self.evaluate(statement.value, env)
            self._index_assign(inner, final_key, value, statement.location)
            self._revalidate_binding(env, statement.name, container, statement.location)
            if env.is_watched(statement.name):
                self._watch(
                    statement.name,
                    container,
                    env,
                    "modified by index assignment to",
                    location=statement.location,
                )
            return
        if isinstance(statement, IndexCompoundAssignment):
            env.require_mutable(statement.name, statement.location)
            container = env.get(statement.name, statement.location)
            inner = container
            for index_expr in statement.indices[:-1]:
                key = self.evaluate(index_expr, env)
                inner = self._index(inner, key, statement.location)
            final_key = self.evaluate(statement.indices[-1], env)
            current = self._index(inner, final_key, statement.location)
            rhs = self.evaluate(statement.value, env)
            op = {
                TokenType.PLUS_EQUAL: TokenType.PLUS,
                TokenType.MINUS_EQUAL: TokenType.MINUS,
                TokenType.STAR_EQUAL: TokenType.STAR,
                TokenType.SLASH_EQUAL: TokenType.SLASH,
                TokenType.PERCENT_EQUAL: TokenType.PERCENT,
            }[statement.operator.type]
            value = binary_op(op, current, rhs, statement.location)
            self._index_assign(inner, final_key, value, statement.location)
            self._revalidate_binding(env, statement.name, container, statement.location)
            if env.is_watched(statement.name):
                self._watch(
                    statement.name,
                    container,
                    env,
                    "modified by index assignment to",
                    location=statement.location,
                )
            return
        if isinstance(statement, MemberAssignment):
            target = self.evaluate(statement.object, env)
            if isinstance(statement.object, VariableExpression):
                env.require_mutable(statement.object.name, statement.location)
            value = self.evaluate(statement.value, env)
            self._member_assign(target, statement.name, value, statement.location)
            if isinstance(statement.object, VariableExpression) and env.is_watched(statement.object.name):
                self._watch(
                    statement.object.name,
                    target,
                    env,
                    "modified by field assignment to",
                    location=statement.location,
                )
            return
        if isinstance(statement, MemberCompoundAssignment):
            target = self.evaluate(statement.object, env)
            if isinstance(statement.object, VariableExpression):
                env.require_mutable(statement.object.name, statement.location)
            current = self._member_get(target, statement.name, statement.location)
            rhs = self.evaluate(statement.value, env)
            op = {
                TokenType.PLUS_EQUAL: TokenType.PLUS,
                TokenType.MINUS_EQUAL: TokenType.MINUS,
                TokenType.STAR_EQUAL: TokenType.STAR,
                TokenType.SLASH_EQUAL: TokenType.SLASH,
                TokenType.PERCENT_EQUAL: TokenType.PERCENT,
            }[statement.operator.type]
            value = binary_op(op, current, rhs, statement.location)
            self._member_assign(target, statement.name, value, statement.location)
            if isinstance(statement.object, VariableExpression) and env.is_watched(statement.object.name):
                self._watch(
                    statement.object.name,
                    target,
                    env,
                    "modified by field assignment to",
                    location=statement.location,
                )
            return
        if isinstance(statement, ExpressionStatement):
            self.evaluate(statement.expression, env)
            return
        if isinstance(statement, IfStatement):
            if is_truthy(self.evaluate(statement.condition, env)):
                self._execute_block(statement.then_branch, Environment(env))
            elif statement.else_branch:
                self._execute_block(statement.else_branch, Environment(env))
            return
        if isinstance(statement, SwitchStatement):
            discriminant = self.evaluate(statement.discriminant, env)
            for arm in statement.arms:
                arm_env = Environment(env)
                if arm.pattern is None or self._try_match_switch_pattern(
                    arm.pattern, discriminant, arm_env, statement.location
                ):
                    self._execute_block(arm.body, arm_env)
                    return
            return
        if isinstance(statement, WhileStatement):
            try:
                while is_truthy(self.evaluate(statement.condition, env)):
                    try:
                        self._execute_block(statement.body, Environment(env))
                    except ContinueSignal:
                        continue
            except BreakSignal:
                return
            return
        if isinstance(statement, ForStatement):
            start = self._loop_bound(statement.start, env, statement.location)
            end = self._loop_bound(statement.end, env, statement.location)
            step = self._loop_bound(statement.step, env, statement.location)
            if step == 0:
                raise EchoRuntimeError("for-loop step 'by 0' is not allowed", statement.location, code="E2702")
            i = start
            try:
                while (i <= end if statement.inclusive else i < end) if step > 0 else (i >= end if statement.inclusive else i > end):
                    iter_env = Environment(env)
                    iter_env.define(statement.var, i, statement.var_type)
                    try:
                        self._execute_block(statement.body, iter_env)
                    except ContinueSignal:
                        pass
                    i += step
            except BreakSignal:
                return
            return
        if isinstance(statement, ForeachStatement):
            items = self.evaluate(statement.iterable, env)
            if isinstance(items, dict):
                # Snapshot keys so inserting/removing entries mid-loop is defined
                # instead of raising Python's "dictionary changed size during iteration".
                iterator = list(items.keys())
            elif isinstance(items, list):
                # Snapshot items so push/insert/pull mid-loop is defined instead of
                # hanging forever or silently skipping remaining elements.
                iterator = list(items)
            else:
                raise EchoTypeError(
                    f"foreach iterable must be a list or hash, got {echo_type_name(items)}",
                    statement.location,
                    code="E2703",
                )
            try:
                for item in iterator:
                    raise_exact_shape_error(item, statement.var_type, statement.location)
                    if not matches_type(item, statement.var_type):
                        raise EchoTypeError(
                            f"Loop variable {statement.var} must be of type {format_type(statement.var_type)}",
                            statement.location,
                            code="E2703",
                        )
                    iter_env = Environment(env)
                    iter_env.define(statement.var, item, statement.var_type)
                    try:
                        self._execute_block(statement.body, iter_env)
                    except ContinueSignal:
                        continue
            except BreakSignal:
                return
            return
        if isinstance(statement, FunctionDeclaration):
            env.define_function(statement.name, EchoFunction(statement, env))
            return
        if isinstance(statement, ReturnStatement):
            value = self.evaluate(statement.value, env) if statement.value is not None else None
            raise ReturnValue(value)
        if isinstance(statement, BreakStatement):
            raise BreakSignal()
        if isinstance(statement, ContinueStatement):
            raise ContinueSignal()
        if isinstance(statement, UseStatement):
            for name in statement.names:
                env.import_variable(name, statement.mutable, statement.location)
            return
        if isinstance(statement, WatchStatement):
            for name in statement.names:
                env.watch(name, statement.location)
                self._watched.append((env, name))
            return
        raise EchoRuntimeError(f"Unknown statement: {type(statement).__name__}", statement.location, code="E2799")

    def evaluate(self, expression: Expression, env: Environment) -> object:
        if isinstance(expression, LiteralExpression):
            return expression.value
        if isinstance(expression, StringLiteralExpression):
            return unescape_string(expression.value)
        if isinstance(expression, StringInterpolation):
            chunks = []
            for part in expression.parts:
                if isinstance(part, StringLiteralExpression):
                    chunks.append(unescape_string(part.value))
                else:
                    chunks.append(stringify(self.evaluate(part, env)))
            return "".join(chunks)
        if isinstance(expression, VariableExpression):
            if env.is_defined(expression.name):
                return env.get(expression.name, expression.location)
            function = env.resolve_function(expression.name)
            if function is not None:
                return function
            if expression.name in self.prelude_names:
                return builtin_value(expression.name)
            raise EchoNameError(f"Variable '{expression.name}' is not defined", expression.location, code="E2002")
        if isinstance(expression, ListLiteral):
            return [self.evaluate(element, env) for element in expression.elements]
        if isinstance(expression, HashLiteral):
            # Hash keys are stored as raw lexemes (same as StringLiteralExpression).
            # Lookups go through evaluate() → unescape_string(), so literals must
            # too; otherwise { "a\tb": 1 }["a\tb"] misses and fmt/JSON see the
            # backslashes as part of the key.
            return {
                unescape_string(pair.key): self.evaluate(pair.value, env)
                for pair in expression.pairs
            }
        if isinstance(expression, BinaryExpression):
            if expression.operator.type == TokenType.AND_AND:
                left = self.evaluate(expression.left, env)
                if not is_truthy(left):
                    return False
                return bool(is_truthy(self.evaluate(expression.right, env)))
            if expression.operator.type == TokenType.OR_OR:
                left = self.evaluate(expression.left, env)
                if is_truthy(left):
                    return True
                return bool(is_truthy(self.evaluate(expression.right, env)))
            left = self.evaluate(expression.left, env)
            right = self.evaluate(expression.right, env)
            return binary_op(expression.operator.type, left, right, expression.location)
        if isinstance(expression, UnaryExpression):
            return unary_op(expression.operator.type, self.evaluate(expression.operand, env), expression.location)
        if isinstance(expression, IndexExpression):
            return self._index(self.evaluate(expression.target, env), self.evaluate(expression.index, env), expression.location)
        if isinstance(expression, IfExpression):
            if is_truthy(self.evaluate(expression.condition, env)):
                return self.evaluate(expression.then_branch, env)
            return self.evaluate(expression.else_branch, env)
        if isinstance(expression, SliceExpression):
            target = self.evaluate(expression.target, env)
            start = self.evaluate(expression.start, env) if expression.start is not None else 0
            if expression.end is not None:
                end = self.evaluate(expression.end, env)
            elif isinstance(target, (list, str)):
                end = len(target)
            else:
                end = 0
            return do_slice(target, start, end, expression.location)
        if isinstance(expression, RangeExpression):
            return do_range_values(
                self.evaluate(expression.start, env),
                self.evaluate(expression.end, env),
                self.evaluate(expression.step, env),
                expression.location,
                inclusive=expression.inclusive,
            )
        if isinstance(expression, LambdaExpression):
            return self._lambda_function(expression, env)
        if isinstance(expression, MemberExpression):
            if isinstance(expression.object, VariableExpression):
                class_name = expression.object.name
                record = env.resolve_class(class_name)
                if record is not None and not env.is_defined(class_name):
                    method = self._record_method(record, expression.name)
                    if method is not None:
                        self._require_method_runtime_visible(record, expression.name, expression.location)
                        return UnboundMethod(method, class_name)
                    raise EchoRuntimeError(
                        f"Unknown method '{expression.name}' on {class_name}",
                        expression.location,
                        code="E2704",
                    )
            target = self.evaluate(expression.object, env)
            if isinstance(target, ClassInstance):
                if expression.name in target.fields:
                    self._require_field_runtime_visible(target, expression.name, expression.location)
                    return target.fields[expression.name]
                if target.record is not None and expression.name in target.record.getters:
                    self._require_getter_runtime_visible(target.record, expression.name, expression.location)
                    return self._call_accessor(
                        target.record.getters[expression.name],  # type: ignore[arg-type]
                        target,
                        [],
                        expression.location,
                    )
                if target.record is not None and expression.name in target.record.setters:
                    raise EchoRuntimeError(
                        f"Property '{expression.name}' on {target.class_name} is write-only",
                        expression.location,
                        code="E3217",
                    )
                method = self._instance_method(target, expression.name)
                if method is not None:
                    if not method.declaration.parameters or method.declaration.parameters[0].name != "this":
                        raise EchoRuntimeError(
                            f"Type method '{expression.name}' must be accessed as "
                            f"'{target.class_name}.{expression.name}'",
                            expression.location,
                            code="E3213",
                        )
                    self._require_method_runtime_visible(target.record, expression.name, expression.location)
                    return BoundMethod(method, target)
                if expression.name == "clone":
                    return BoundBuiltin("clone", target)
                raise EchoRuntimeError(
                    f"Unknown field '{expression.name}' on {target.class_name}",
                    expression.location,
                    code="E2704",
                )
            if expression.name in BUILTIN_NAMES:
                return BoundBuiltin(expression.name, target)
            raise EchoRuntimeError(
                f"Property access '.{expression.name}' is not supported; use method calls or hash indexing",
                expression.location,
                code="E2704",
            )
        if isinstance(expression, ClassConstruction):
            record = env.resolve_class(expression.class_name)
            if record is None:
                raise EchoRuntimeError(
                    f"Unknown class '{expression.class_name}'",
                    expression.location,
                    code="E3211",
                )
            values = {name: self.evaluate(value, env) for name, value in expression.fields}
            return self._finish_construction(record, values, env, expression.location)
        if isinstance(expression, CallExpression):
            return self._call(expression, env)
        raise EchoRuntimeError(f"Unknown expression: {type(expression).__name__}", expression.location, code="E2798")

    def _construct_positional(
        self,
        record: ClassRecord,
        raw_args,
        env: Environment,
        location: SourceLocation,
    ) -> object:
        for argument in raw_args:
            if argument.name is not None:
                raise EchoRuntimeError(
                    f"Positional construction of '{record.name}' does not take keyword arguments",
                    location,
                    help_text=f"Use '{record.name} {{ field: value, ... }}' for named fields.",
                    code="E3216",
                )
        field_names = list(record.field_types.keys())
        if len(raw_args) > len(field_names):
            raise EchoRuntimeError(
                f"Class '{record.name}' expects at most {len(field_names)} positional "
                f"argument(s), got {len(raw_args)}",
                location,
                code="E3216",
            )
        values: dict[str, object] = {}
        for index, field_name in enumerate(field_names):
            if index < len(raw_args):
                values[field_name] = self.evaluate(raw_args[index].value, env)
            elif field_name not in record.field_defaults:
                raise EchoRuntimeError(
                    f"Class '{record.name}' is missing required field '{field_name}' "
                    f"in positional construction",
                    location,
                    code="E3209",
                )
        return self._finish_construction(record, values, env, location)

    def _finish_construction(
        self,
        record: ClassRecord,
        values: dict[str, object],
        env: Environment,
        location: SourceLocation,
    ) -> ClassInstance:
        default_env = record.closure if isinstance(record.closure, Environment) else env
        for field_name, default_expr in record.field_defaults.items():
            if field_name not in values:
                values[field_name] = self.evaluate(default_expr, default_env)  # type: ignore[arg-type]
        ordered = {name: values[name] for name in record.field_types if name in values}
        ordered.update(values)
        values = ordered
        for field_name, value in values.items():
            expected = record.field_types.get(field_name)
            if expected is not None:
                validate_type(field_name, value, expected, location)  # type: ignore[arg-type]
        return ClassInstance(record.name, values, record)

    def _call(self, expression: CallExpression, env: Environment) -> object:
        callee = expression.callee
        if isinstance(callee, MemberExpression):
            if isinstance(callee.object, VariableExpression):
                class_name = callee.object.name
                record = env.resolve_class(class_name)
                if record is not None and not env.is_defined(class_name):
                    method = self._record_method(record, callee.name)
                    if method is not None:
                        self._require_method_runtime_visible(
                            record, callee.name, expression.location
                        )
                        return self._call_user_function(
                            method, expression.arguments, env, expression.location
                        )
                    raise EchoRuntimeError(
                        f"Unknown method '{callee.name}' on {class_name}",
                        expression.location,
                        code="E2704",
                    )
            target = self.evaluate(callee.object, env)
            if isinstance(target, ClassInstance):
                method = self._instance_method(target, callee.name)
                if method is not None:
                    if not method.declaration.parameters or method.declaration.parameters[0].name != "this":
                        raise EchoRuntimeError(
                            f"Type method '{callee.name}' must be called as "
                            f"'{target.class_name}.{callee.name}(...)'",
                            expression.location,
                            code="E3213",
                        )
                    self._require_method_runtime_visible(
                        target.record, callee.name, expression.location
                    )
                    return self._call_method(method, target, expression.arguments, env, expression.location)
                if callee.name in target.fields:
                    self._require_field_runtime_visible(target, callee.name, expression.location)
                    return self._call_value(
                        target.fields[callee.name],
                        expression.arguments,
                        env,
                        expression.location,
                        callee.name,
                    )
                if callee.name == "clone":
                    return self._call_builtin(
                        "clone",
                        expression.arguments,
                        env,
                        target,
                        expression.location,
                        callee.object,
                    )
                raise EchoRuntimeError(
                    f"Unknown method '{callee.name}' on {target.class_name}",
                    expression.location,
                    code="E2704",
                )
            return self._call_builtin(callee.name, expression.arguments, env, target, expression.location, callee.object)
        if isinstance(callee, VariableExpression):
            # Match evaluate(): a lexical value (parameter / variable) wins over a
            # same-named user function or builtin. Otherwise `map(xs, f)` inside
            # `fn apply(map: fn(...), ...)` silently calls the builtin `map`.
            if env.is_defined(callee.name):
                value = env.get(callee.name, expression.location)
                return self._call_value(value, expression.arguments, env, expression.location, callee.name)
            function = env.resolve_function(callee.name)
            if function is not None:
                return self._call_user_function(function, expression.arguments, env, expression.location)
            if callee.name in self.prelude_names:
                return self._call_builtin(callee.name, expression.arguments, env, None, expression.location, None)
            record = env.resolve_class(callee.name)
            if record is not None:
                return self._construct_positional(record, expression.arguments, env, expression.location)
            undefined_function(callee.name, expression.location)
        value = self.evaluate(callee, env)
        return self._call_value(value, expression.arguments, env, expression.location, None)

    def _call_value(
        self,
        value: object,
        raw_args,
        env: Environment,
        location: SourceLocation,
        name: str | None,
    ) -> object:
        if isinstance(value, EchoFunction):
            return self._call_user_function(value, raw_args, env, location)
        if isinstance(value, EchoBuiltin):
            return self._call_builtin(value.name, raw_args, env, None, location, None)
        if isinstance(value, BoundBuiltin):
            return self._call_builtin(value.name, raw_args, env, value.receiver, location, None)
        if isinstance(value, BoundMethod):
            return self._call_method(value.function, value.receiver, raw_args, env, location)
        if isinstance(value, UnboundMethod):
            return self._call_user_function(value.function, raw_args, env, location)
        if name is not None:
            raise EchoTypeError(
                f"Cannot call '{name}' because it is not a function",
                location,
                code="E2705",
            )
        raise EchoRuntimeError("Invalid call target", location, code="E2705")

    def _record_method(self, record: ClassRecord, name: str) -> EchoFunction | None:
        method = record.methods.get(name)
        return method if isinstance(method, EchoFunction) else None

    def _instance_method(self, target: ClassInstance, name: str) -> EchoFunction | None:
        if target.record is None:
            return None
        return self._record_method(target.record, name)

    def _lambda_function(self, expression: LambdaExpression, env: Environment) -> EchoFunction:
        declaration = FunctionDeclaration(
            expression.location,
            "<lambda>",
            expression.parameters,
            expression.body,
            expression.inline,
            expression.return_type,
        )
        return EchoFunction(declaration, env)

    def _call_user_function(self, function: EchoFunction, raw_args, env: Environment, location: SourceLocation) -> object:
        declaration = function.declaration
        bound = bind_arguments(declaration.name, declaration.parameters, raw_args, location)
        new_env = Environment(parent=function.closure, is_function=True)
        new_env.function_name = declaration.name
        for parameter in declaration.parameters:
            value = self.evaluate(bound[parameter.name], new_env if parameter.default is bound[parameter.name] else env)
            if parameter.variadic:
                if not isinstance(value, list):
                    raise EchoTypeError(
                        f"Argument '{parameter.name}' in function '{declaration.name}' must be a list of "
                        f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                        location,
                        code="E2706",
                    )
                for item in value:
                    raise_exact_shape_error(item, parameter.type, location)
                    if not matches_type(item, parameter.type):
                        raise EchoTypeError(
                            f"Argument '{parameter.name}' in function '{declaration.name}' must be a list of "
                            f"{format_type(parameter.type)}, got list",
                            location,
                            code="E2706",
                        )
            else:
                raise_exact_shape_error(value, parameter.type, location)
                if not matches_type(value, parameter.type):
                    label = "destructuring parameter" if parameter.pattern is not None else f"'{parameter.name}'"
                    raise EchoTypeError(
                        f"Argument {label} in function '{declaration.name}' must be of type "
                        f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                        location,
                        code="E2706",
                    )
            if parameter.pattern is not None:
                self._unpack_pattern(
                    parameter.pattern,
                    value,
                    new_env,
                    declare=True,
                    const=parameter.const,
                    location=location,
                )
            else:
                if parameter.const:
                    freeze(value)
                new_env.define(
                    parameter.name,
                    value,
                    parameter.type,
                    mutable=not parameter.const,
                    const=parameter.const,
                )

        return self._run_with_class_visibility(function.class_id, declaration, new_env, location)

    def _call_method(
        self,
        function: EchoFunction,
        receiver: object,
        raw_args,
        env: Environment,
        location: SourceLocation,
    ) -> object:
        declaration = function.declaration
        if not declaration.parameters or declaration.parameters[0].name != "this":
            raise EchoRuntimeError(
                f"Type method '{declaration.name}' must be called on the class name",
                location,
                help_text="Type methods have no 'this'; call them as ClassName.method(...).",
                code="E3213",
            )
        rest = declaration.parameters[1:]
        bound = bind_arguments(declaration.name, rest, raw_args, location)
        new_env = Environment(parent=function.closure, is_function=True)
        new_env.function_name = declaration.name
        this_param = declaration.parameters[0]
        raise_exact_shape_error(receiver, this_param.type, location)
        if not matches_type(receiver, this_param.type):
            raise EchoTypeError(
                f"Argument 'this' in method '{declaration.name}' must be of type "
                f"{format_type(this_param.type)}, got {echo_type_name(receiver)}",
                location,
                code="E2706",
            )
        new_env.define("this", receiver, this_param.type, mutable=True, const=False)
        for parameter in rest:
            value = self.evaluate(bound[parameter.name], new_env if parameter.default is bound[parameter.name] else env)
            if parameter.variadic:
                if not isinstance(value, list):
                    raise EchoTypeError(
                        f"Argument '{parameter.name}' in method '{declaration.name}' must be a list of "
                        f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                        location,
                        code="E2706",
                    )
                for item in value:
                    raise_exact_shape_error(item, parameter.type, location)
                    if not matches_type(item, parameter.type):
                        raise EchoTypeError(
                            f"Argument '{parameter.name}' in method '{declaration.name}' must be a list of "
                            f"{format_type(parameter.type)}, got list",
                            location,
                            code="E2706",
                        )
            else:
                raise_exact_shape_error(value, parameter.type, location)
                if not matches_type(value, parameter.type):
                    label = "destructuring parameter" if parameter.pattern is not None else f"'{parameter.name}'"
                    raise EchoTypeError(
                        f"Argument {label} in method '{declaration.name}' must be of type "
                        f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                        location,
                        code="E2706",
                    )
            if parameter.pattern is not None:
                self._unpack_pattern(
                    parameter.pattern,
                    value,
                    new_env,
                    declare=True,
                    const=parameter.const,
                    location=location,
                )
            else:
                if parameter.const:
                    freeze(value)
                new_env.define(
                    parameter.name,
                    value,
                    parameter.type if not parameter.variadic else TypeName(parameter.location, "list"),
                    mutable=not parameter.const,
                    const=parameter.const,
                )

        return self._run_with_class_visibility(function.class_id, declaration, new_env, location)

    def _call_method_values(
        self,
        function: EchoFunction,
        receiver: object,
        values: list[object],
        location: SourceLocation | None,
    ) -> object:
        declaration = function.declaration
        rest = declaration.parameters[1:]
        if len(values) != len(rest):
            raise ArgumentError(
                f"Function '{declaration.name}' expected {len(rest)} arguments, got {len(values)}",
                location,
                code="E2707",
            )
        new_env = Environment(parent=function.closure, is_function=True)
        new_env.function_name = declaration.name
        this_param = declaration.parameters[0]
        raise_exact_shape_error(receiver, this_param.type, location)
        if not matches_type(receiver, this_param.type):
            raise EchoTypeError(
                f"Argument 'this' in method '{declaration.name}' must be of type "
                f"{format_type(this_param.type)}, got {echo_type_name(receiver)}",
                location,
                code="E2706",
            )
        new_env.define("this", receiver, this_param.type, mutable=True, const=False)
        for parameter, value in zip(rest, values):
            raise_exact_shape_error(value, parameter.type, location)
            if not matches_type(value, parameter.type):
                label = "destructuring parameter" if parameter.pattern is not None else f"'{parameter.name}'"
                raise EchoTypeError(
                    f"Argument {label} in function '{declaration.name}' must be of type "
                    f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                    location,
                    code="E2706",
                )
            if parameter.pattern is not None:
                self._unpack_pattern(
                    parameter.pattern,
                    value,
                    new_env,
                    declare=True,
                    const=parameter.const,
                    location=location,
                )
            else:
                if parameter.const:
                    freeze(value)
                new_env.define(
                    parameter.name,
                    value,
                    parameter.type,
                    mutable=not parameter.const,
                    const=parameter.const,
                )
        return self._run_with_class_visibility(function.class_id, declaration, new_env, location)

    def call_function_with_values(self, function: object, values: list[object], location: SourceLocation | None = None) -> object:
        if isinstance(function, EchoBuiltin):
            return self._invoke_builtin_values(function.name, None, values, location)
        if isinstance(function, BoundBuiltin):
            return self._invoke_builtin_values(function.name, function.receiver, values, location)
        if isinstance(function, BoundMethod):
            return self._call_method_values(function.function, function.receiver, values, location)
        if is_native_function(function):
            if len(values) != function.arity:
                raise ArgumentError(
                    f"Function '{function.name}' expected {function.arity} arguments, got {len(values)}",
                    location,
                    code="E2707",
                )
            return function(*values)
        if not isinstance(function, EchoFunction):
            raise EchoTypeError("Expected a function value", location, code="E2705")
        declaration = function.declaration
        if len(values) != len(declaration.parameters):
            raise ArgumentError(
                f"Function '{declaration.name}' expected {len(declaration.parameters)} arguments, got {len(values)}",
                location,
                code="E2707",
            )
        new_env = Environment(parent=function.closure, is_function=True)
        new_env.function_name = declaration.name
        for parameter, value in zip(declaration.parameters, values):
            raise_exact_shape_error(value, parameter.type, location)
            if not matches_type(value, parameter.type):
                label = "destructuring parameter" if parameter.pattern is not None else f"'{parameter.name}'"
                raise EchoTypeError(
                    f"Argument {label} in function '{declaration.name}' must be of type "
                    f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                    location,
                    code="E2706",
                )
            if parameter.pattern is not None:
                self._unpack_pattern(
                    parameter.pattern,
                    value,
                    new_env,
                    declare=True,
                    const=parameter.const,
                    location=location,
                )
            else:
                if parameter.const:
                    freeze(value)
                new_env.define(
                    parameter.name,
                    value,
                    parameter.type,
                    mutable=not parameter.const,
                    const=parameter.const,
                )
        return self._run_with_class_visibility(function.class_id, declaration, new_env, location)

    def _call_builtin(
        self,
        method: str,
        raw_args,
        env: Environment,
        target: object,
        location: SourceLocation,
        target_expr: Expression | None,
    ) -> object:
        # `x.default("guest")` with x == null: the null receiver is still the
        # first argument, so dispatch it like the standalone form.
        null_receiver = target is None and target_expr is not None
        args = resolve_builtin_args(method, raw_args, target is not None or null_receiver, location)
        check_builtin_arity(method, len(args), target is not None or null_receiver, location)
        if method in MUTATING_METHODS and isinstance(target_expr, VariableExpression):
            if method != "reverse" or isinstance(target, list):
                env.require_mutable(target_expr.name, location)

        evaluated = [self.evaluate(arg.value, env) for arg in args]
        if null_receiver:
            evaluated.insert(0, None)
        collection = target if target is not None else (evaluated[0] if evaluated else None)
        if method in MUTATING_METHODS:
            if method != "reverse" or isinstance(collection, list):
                require_unfrozen(collection, location)
        result = self._dispatch_builtin(method, target, evaluated, env, location)

        collection_name = None
        if isinstance(target_expr, VariableExpression):
            collection_name = target_expr.name
        elif target is None and args:
            first = args[0].value
            if isinstance(first, VariableExpression):
                collection_name = first.name
        if method in MUTATING_METHODS and collection_name is not None:
            self._revalidate_binding(
                env, collection_name, env.get(collection_name, location), location
            )

        if method in MUTATING_METHODS and isinstance(target_expr, VariableExpression) and env.is_watched(target_expr.name):
            self._watch(
                target_expr.name,
                env.get(target_expr.name, location),
                env,
                f"modified by {method}() to",
                location=location,
            )
        return result

    def _invoke_builtin_values(
        self,
        method: str,
        target: object,
        values: list[object],
        location: SourceLocation | None,
    ) -> object:
        env = getattr(self, "global_env", None) or Environment()
        collection = target if target is not None else (values[0] if values else None)
        if method in MUTATING_METHODS:
            if method != "reverse" or isinstance(collection, list):
                require_unfrozen(collection, location)
        return self._dispatch_builtin(method, target, values, env, location or SourceLocation(0, 0))

    def _dispatch_builtin(self, method: str, target: object, args: list[object], env: Environment, location: SourceLocation) -> object:
        if method == "say":
            echo_print(" ".join(stringify(value) for value in args))
            return None
        if method == "trace":
            value = target if target is not None else _first(args, method, location)
            try:
                rendered = stringify(value)
            except EchoRuntimeError:
                rendered = "<nested too deeply>"
            if self._frames:
                fname = self._frames[-1].name
            else:
                fname = env.current_function_name()
            where = f" (in {fname})"
            at = f" at {location}" if location is not None else ""
            echo_print(f"TRACE: {rendered}{where}{at}")
            return value
        if method == "eprint":
            echo_print(" ".join(stringify(value) for value in args), file=sys.stderr)
            return None
        if method == "wait":
            if not args:
                raise ArgumentError("wait() requires a seconds argument", location, code="E2608")
            do_wait(args[0], location)
            return None
        if method == "ask":
            prompt = target if target is not None else (args[0] if args else "")
            return do_ask(prompt, location)
        if method == "asInt":
            return as_int(target if target is not None else _first(args, method, location), location)
        if method == "asFloat":
            return as_float(target if target is not None else _first(args, method, location), location)
        if method == "asIntOr":
            value = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return as_int_or(value, fallback, location)
        if method == "asFloatOr":
            value = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return as_float_or(value, fallback, location)
        if method == "asBool":
            return as_bool(target if target is not None else _first(args, method, location))
        if method == "asString":
            return stringify(target if target is not None else _first(args, method, location))
        if method == "type":
            return echo_type_name(target if target is not None else _first(args, method, location))
        if method == "default":
            value = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return value if is_truthy(value) else fallback
        if method == "trim":
            return require_string(target if target is not None else _first(args, method, location), method, location).strip()
        if method == "upperCase":
            return require_string(target if target is not None else _first(args, method, location), method, location).upper()
        if method == "lowerCase":
            return require_string(target if target is not None else _first(args, method, location), method, location).lower()
        if method == "length":
            return do_length(target if target is not None else _first(args, method, location), location)
        if method == "keys":
            return list(require_hash(target if target is not None else _first(args, method, location), method, location).keys())
        if method == "values":
            return list(require_hash(target if target is not None else _first(args, method, location), method, location).values())
        if method == "pairs":
            value = require_hash(target if target is not None else _first(args, method, location), method, location)
            return [[key, item] for key, item in value.items()]
        if method == "reverse":
            return do_reverse(target if target is not None else _first(args, method, location), location)
        if method == "format":
            if target is not None:
                template = require_string(target, method, location)
                return apply_format(template, args, location)
            if not args:
                raise ArgumentError("format() requires a template string", location, code="E2615")
            template = require_string(args[0], method, location)
            return apply_format(template, args[1:], location)
        if method == "clone":
            return do_clone(target if target is not None else _first(args, method, location), location)
        if method == "countOf":
            collection = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            value = _nth(args, 0 if target is not None else 1, method, location)
            return count_of(collection, value, echo_equal)
        if method == "find":
            collection = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            value = _nth(args, 0 if target is not None else 1, method, location)
            return find(collection, value, echo_equal)
        if method in _STANDALONE_MUTATORS:
            # Standalone form: `push(xs, 9)` passes the collection as the first argument.
            if target is None:
                target = _first(args, method, location)
                args = args[1:]
        if method == "push":
            return push(require_list(target, method, location), _first(args, method, location))
        if method == "empty":
            return empty(require_list(target, method, location))
        if method == "insertAt":
            return insert_at(require_list(target, method, location), _nth(args, 0, method, location), _nth(args, 1, method, location), location)
        if method == "pull":
            index = args[0] if args else None
            return pull(require_list(target, method, location), index, location)
        if method == "removeValue":
            return remove_value(require_list(target, method, location), _first(args, method, location), location, echo_equal)
        if method == "order":
            return self._order(require_list(target, method, location), args, env, location)
        if method == "merge":
            return do_merge(target, _first(args, method, location), location)
        if method == "wipe":
            return wipe(require_hash(target, method, location))
        if method == "take":
            return take(require_hash(target, method, location), _first(args, method, location), location)
        if method == "take_last":
            return take_last(require_hash(target, method, location), location)
        if method == "ensure":
            return ensure(require_hash(target, method, location), _nth(args, 0, method, location), _nth(args, 1, method, location), location)
        if method == "split":
            value = target if target is not None else _nth(args, 0, method, location)
            separator = _nth(args, 0 if target is not None else 1, method, location)
            return do_split(value, separator, location)
        if method == "replace":
            value = target if target is not None else _nth(args, 0, method, location)
            old = _nth(args, 0 if target is not None else 1, method, location)
            new = _nth(args, 1 if target is not None else 2, method, location)
            return do_replace(value, old, new, location)
        if method == "contains":
            value = target if target is not None else _nth(args, 0, method, location)
            part = _nth(args, 0 if target is not None else 1, method, location)
            return do_contains(value, part, location)
        if method == "has":
            value = target if target is not None else _nth(args, 0, method, location)
            key = _nth(args, 0 if target is not None else 1, method, location)
            return do_has(value, key, location)
        if method == "slice":
            value = target if target is not None else _nth(args, 0, method, location)
            start = _nth(args, 0 if target is not None else 1, method, location)
            end = _nth(args, 1 if target is not None else 2, method, location)
            return do_slice(value, start, end, location)
        if method == "args":
            if target is not None:
                raise ArgumentError("args() takes no arguments", location, code="E2807")
            return do_args(args, self.host, location)
        if method == "env":
            return do_env(target if target is not None else _first(args, method, location), self.host, location)
        if method == "envOr":
            name = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return do_env_or(name, fallback, self.host, location)
        if method == "readFile":
            return do_read_file(target if target is not None else _first(args, method, location), self.host, location)
        if method == "readFileOr":
            path = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return do_read_file_or(path, fallback, self.host, location)
        if method == "writeFile":
            path = target if target is not None else _nth(args, 0, method, location)
            contents = _nth(args, 0 if target is not None else 1, method, location)
            return do_write_file(path, contents, self.host, location)
        if method == "parseJson":
            return do_parse_json(target if target is not None else _first(args, method, location), location)
        if method == "parseJsonOr":
            text = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return do_parse_json_or(text, fallback, location)
        if method == "writeJson":
            return do_write_json(target if target is not None else _first(args, method, location), location)
        if method == "yamlParse":
            return do_yaml_parse(target if target is not None else _first(args, method, location), location)
        if method == "yamlParseOr":
            text = target if target is not None else _nth(args, 0, method, location)
            fallback = _nth(args, 0 if target is not None else 1, method, location)
            return do_yaml_parse_or(text, fallback, location)
        if method == "yamlWrite":
            return do_yaml_write(target if target is not None else _first(args, method, location), location)
        if method == "join":
            value = target if target is not None else _nth(args, 0, method, location)
            separator = _nth(args, 0 if target is not None else 1, method, location)
            return do_join(value, separator, location)
        if method == "startsWith":
            value = target if target is not None else _nth(args, 0, method, location)
            prefix = _nth(args, 0 if target is not None else 1, method, location)
            return do_starts_with(value, prefix, location)
        if method == "endsWith":
            value = target if target is not None else _nth(args, 0, method, location)
            suffix = _nth(args, 0 if target is not None else 1, method, location)
            return do_ends_with(value, suffix, location)
        if method == "indexOf":
            value = target if target is not None else _nth(args, 0, method, location)
            part = _nth(args, 0 if target is not None else 1, method, location)
            return do_index_of(value, part, location)
        if method == "lastIndexOf":
            value = target if target is not None else _nth(args, 0, method, location)
            part = _nth(args, 0 if target is not None else 1, method, location)
            return do_last_index_of(value, part, location)
        if method == "repeat":
            value = target if target is not None else _nth(args, 0, method, location)
            count = _nth(args, 0 if target is not None else 1, method, location)
            return do_repeat(value, count, location)
        if method == "padStart":
            value = target if target is not None else _nth(args, 0, method, location)
            width = _nth(args, 0 if target is not None else 1, method, location)
            fill = _nth(args, 1 if target is not None else 2, method, location)
            return do_pad_start(value, width, fill, location)
        if method == "padEnd":
            value = target if target is not None else _nth(args, 0, method, location)
            width = _nth(args, 0 if target is not None else 1, method, location)
            fill = _nth(args, 1 if target is not None else 2, method, location)
            return do_pad_end(value, width, fill, location)
        if method == "replaceFirst":
            value = target if target is not None else _nth(args, 0, method, location)
            old = _nth(args, 0 if target is not None else 1, method, location)
            new = _nth(args, 1 if target is not None else 2, method, location)
            return do_replace_first(value, old, new, location)
        if method == "regexMatch":
            text = target if target is not None else _nth(args, 0, method, location)
            pattern = _nth(args, 0 if target is not None else 1, method, location)
            return do_regex_match(text, pattern, location)
        if method == "regexFind":
            text = target if target is not None else _nth(args, 0, method, location)
            pattern = _nth(args, 0 if target is not None else 1, method, location)
            return do_regex_find(text, pattern, location)
        if method == "regexReplace":
            text = target if target is not None else _nth(args, 0, method, location)
            pattern = _nth(args, 0 if target is not None else 1, method, location)
            replacement = _nth(args, 1 if target is not None else 2, method, location)
            return do_regex_replace(text, pattern, replacement, location)
        if method == "regexSplit":
            text = target if target is not None else _nth(args, 0, method, location)
            pattern = _nth(args, 0 if target is not None else 1, method, location)
            return do_regex_split(text, pattern, location)
        if method == "formatTime":
            secs = target if target is not None else _nth(args, 0, method, location)
            pattern = _nth(args, 0 if target is not None else 1, method, location)
            return do_format_time(secs, pattern, location)
        if method == "parseTime":
            text = target if target is not None else _nth(args, 0, method, location)
            pattern = _nth(args, 0 if target is not None else 1, method, location)
            return do_parse_time(text, pattern, location)
        if method == "days":
            return do_days(target if target is not None else _first(args, method, location), location)
        if method == "hours":
            return do_hours(target if target is not None else _first(args, method, location), location)
        if method == "minutes":
            return do_minutes(target if target is not None else _first(args, method, location), location)
        if method == "httpGet":
            url = target if target is not None else _nth(args, 0, method, location)
            headers = None
            if target is not None:
                if len(args) > 1:
                    raise ArgumentError("httpGet() expected at most 1 argument(s)", location, code="E2604")
                if args:
                    headers = args[0]
            else:
                if len(args) > 2:
                    raise ArgumentError("httpGet() expected at most 2 argument(s)", location, code="E2604")
                if len(args) >= 2:
                    headers = args[1]
            return do_http_get(url, self.host, location, headers=headers)
        if method == "httpPost":
            url = target if target is not None else _nth(args, 0, method, location)
            body = _nth(args, 0 if target is not None else 1, method, location)
            headers = None
            if target is not None:
                if len(args) > 2:
                    raise ArgumentError("httpPost() expected at most 2 argument(s)", location, code="E2604")
                if len(args) >= 2:
                    headers = args[1]
            else:
                if len(args) > 3:
                    raise ArgumentError("httpPost() expected at most 3 argument(s)", location, code="E2604")
                if len(args) >= 3:
                    headers = args[2]
            return do_http_post(url, body, self.host, location, headers=headers)
        if method == "httpGetOr":
            url = target if target is not None else _nth(args, 0, method, location)
            headers = None
            if target is not None:
                fallback = _nth(args, 0, method, location)
                if len(args) > 2:
                    raise ArgumentError("httpGetOr() expected at most 2 argument(s)", location, code="E2604")
                if len(args) >= 2:
                    headers = args[1]
            else:
                fallback = _nth(args, 1, method, location)
                if len(args) > 3:
                    raise ArgumentError("httpGetOr() expected at most 3 argument(s)", location, code="E2604")
                if len(args) >= 3:
                    headers = args[2]
            return do_http_get_or(url, fallback, self.host, location, headers=headers)
        if method == "httpPostOr":
            url = target if target is not None else _nth(args, 0, method, location)
            body = _nth(args, 0 if target is not None else 1, method, location)
            headers = None
            if target is not None:
                fallback = _nth(args, 1, method, location)
                if len(args) > 3:
                    raise ArgumentError("httpPostOr() expected at most 3 argument(s)", location, code="E2604")
                if len(args) >= 3:
                    headers = args[2]
            else:
                fallback = _nth(args, 2, method, location)
                if len(args) > 4:
                    raise ArgumentError("httpPostOr() expected at most 4 argument(s)", location, code="E2604")
                if len(args) >= 4:
                    headers = args[3]
            return do_http_post_or(url, body, fallback, self.host, location, headers=headers)
        if method == "httpOk":
            return do_http_ok(target if target is not None else _first(args, method, location), location)
        if method == "httpRedirect":
            return do_http_redirect(target if target is not None else _first(args, method, location), location)
        if method == "urlEncode":
            return do_url_encode(target if target is not None else _first(args, method, location), location)
        if method == "urlDecode":
            return do_url_decode(target if target is not None else _first(args, method, location), location)
        if method == "urlJoin":
            base = target if target is not None else _nth(args, 0, method, location)
            path = _nth(args, 0 if target is not None else 1, method, location)
            return do_url_join(base, path, location)
        if method == "urlQuery":
            return do_url_query(target if target is not None else _first(args, method, location), location)
        if method == "base64Encode":
            return do_base64_encode(target if target is not None else _first(args, method, location), location)
        if method == "base64Decode":
            return do_base64_decode(target if target is not None else _first(args, method, location), location)
        if method == "fileExists":
            return do_file_exists(target if target is not None else _first(args, method, location), self.host, location)
        if method == "cwd":
            if target is not None:
                raise ArgumentError("cwd() takes no arguments", location, code="E2807")
            return do_cwd(args, self.host, location)
        if method == "exit":
            do_exit(target if target is not None else _first(args, method, location), location)
            return None
        if method == "isDir":
            return do_is_dir(target if target is not None else _first(args, method, location), self.host, location)
        if method == "listFiles":
            return do_list_files(target if target is not None else _first(args, method, location), self.host, location)
        if method == "mkdir":
            return do_mkdir(target if target is not None else _first(args, method, location), self.host, location)
        if method == "mkdirAll":
            return do_mkdir_all(target if target is not None else _first(args, method, location), self.host, location)
        if method == "removeFile":
            return do_remove_file(target if target is not None else _first(args, method, location), self.host, location)
        if method == "removeTree":
            return do_remove_tree(target if target is not None else _first(args, method, location), self.host, location)
        if method == "abs":
            return do_abs(target if target is not None else _first(args, method, location), location)
        if method == "min":
            left = target if target is not None else _nth(args, 0, method, location)
            right = _nth(args, 0 if target is not None else 1, method, location)
            return do_min(left, right, location)
        if method == "max":
            left = target if target is not None else _nth(args, 0, method, location)
            right = _nth(args, 0 if target is not None else 1, method, location)
            return do_max(left, right, location)
        if method == "floor":
            return do_floor(target if target is not None else _first(args, method, location), location)
        if method == "ceil":
            return do_ceil(target if target is not None else _first(args, method, location), location)
        if method == "assert":
            cond = target if target is not None else _nth(args, 0, method, location)
            message = _nth(args, 0 if target is not None else 1, method, location)
            return do_assert(cond, message, location)
        if method == "expect":
            cond = target if target is not None else _nth(args, 0, method, location)
            message = _nth(args, 0 if target is not None else 1, method, location)
            return do_expect(cond, message, location, self.test_session)
        if method == "expectEq":
            left = target if target is not None else _nth(args, 0, method, location)
            right = _nth(args, 0 if target is not None else 1, method, location)
            message = _nth(args, 1 if target is not None else 2, method, location)
            return do_expect_eq(left, right, message, location, self.test_session)
        if method == "expectNeq":
            left = target if target is not None else _nth(args, 0, method, location)
            right = _nth(args, 0 if target is not None else 1, method, location)
            message = _nth(args, 1 if target is not None else 2, method, location)
            return do_expect_neq(left, right, message, location, self.test_session)
        if method == "fail":
            return do_fail(target if target is not None else _first(args, method, location), location)
        if method == "map":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._map(items, callback, location)
        if method == "mapValues":
            items = require_hash(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._mapValues(items, callback, location)
        if method == "filter":
            items = target if target is not None else _nth(args, 0, method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            if isinstance(items, list):
                return self._filter(items, callback, location)
            if isinstance(items, dict):
                return self._filter_hash(items, callback, location)
            raise EchoTypeError("filter() can only be called on lists or hashes", location, code="E2401")
        if method == "flatMap":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._flatMap(items, callback, location)
        if method == "forEach":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._forEach(items, callback, location)
        if method == "reduce":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            init = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            callback = _nth(args, 1, method, location) if target is not None else _nth(args, 2, method, location)
            return self._reduce(items, init, callback, location)
        if method == "some":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._some(items, callback, location)
        if method == "every":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._every(items, callback, location)
        if method == "findIndex":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._findIndex(items, callback, location)
        if method == "zip":
            left = target if target is not None else _nth(args, 0, method, location)
            right = _nth(args, 0 if target is not None else 1, method, location)
            return do_zip(left, right, location)
        if method == "unique":
            return do_unique(target if target is not None else _first(args, method, location), location)
        if method == "flatten":
            return do_flatten(target if target is not None else _first(args, method, location), location)
        if method == "partition":
            items = require_list(target if target is not None else _nth(args, 0, method, location), method, location)
            callback = _nth(args, 0, method, location) if target is not None else _nth(args, 1, method, location)
            return self._partition(items, callback, location)
        if method == "chunk":
            items = target if target is not None else _nth(args, 0, method, location)
            size = _nth(args, 0 if target is not None else 1, method, location)
            return do_chunk(items, size, location)
        if method == "rangeList":
            start = target if target is not None else _nth(args, 0, method, location)
            end = _nth(args, 0 if target is not None else 1, method, location)
            return do_range_list(start, end, location, inclusive=False, method=method)
        if method == "rangeListInclusive":
            start = target if target is not None else _nth(args, 0, method, location)
            end = _nth(args, 0 if target is not None else 1, method, location)
            return do_range_list(start, end, location, inclusive=True, method=method)
        if method == "copyFile":
            src = target if target is not None else _nth(args, 0, method, location)
            dest = _nth(args, 0 if target is not None else 1, method, location)
            return do_copy_file(src, dest, self.host, location)
        if method == "pathJoin":
            parts = ([target] if target is not None else []) + list(args)
            return do_path_join(parts, location)
        if method == "run":
            command = target if target is not None else _nth(args, 0, method, location)
            argv = _nth(args, 0 if target is not None else 1, method, location)
            return do_run(command, argv, self.host, location)
        if method == "now":
            if target is not None:
                raise ArgumentError("now() takes no arguments", location, code="E2807")
            return do_now(args, location)
        if method == "random":
            if target is not None:
                raise ArgumentError("random() takes no arguments", location, code="E2807")
            return do_random(args, location)
        if method == "randomInt":
            low = target if target is not None else _nth(args, 0, method, location)
            high = _nth(args, 0 if target is not None else 1, method, location)
            return do_random_int(low, high, location)
        if method == "readLine":
            if target is not None:
                raise ArgumentError("readLine() takes no arguments", location, code="E2807")
            return do_read_line(args, location)
        from echo.core.suggest import did_you_mean

        hint = did_you_mean(method, _method_candidates(target))
        raise EchoRuntimeError(f"Unknown method: {method}", location, help_text=hint, code="E2616")

    def _order(self, target: list, args: list[object], env: Environment, location: SourceLocation) -> list:
        if not args:
            try:
                target.sort()
            except TypeError as exc:
                raise EchoTypeError(
                    "order() cannot compare mixed or incomparable values",
                    location,
                    code="E2411",
                ) from exc
            return target
        if len(args) != 1:
            raise ArgumentError("order() accepts either no arguments or a single comparator function", location, code="E2617")
        comparator = args[0]
        if isinstance(comparator, str):
            resolved = env.resolve_function(comparator)
            if resolved is None:
                raise EchoNameError(f"Comparator function '{comparator}' is not defined", location, code="E2618")
            comparator = resolved
        if not is_echo_callable(comparator):
            raise EchoTypeError("order() comparator must be a function name or function", location, code="E2619")
        if not self._callable_has_arity(comparator, 2):
            raise EchoTypeError(
                f"Comparator function '{callable_name(comparator)}' must take exactly two arguments",
                location,
                code="E2409",
            )

        def compare(left, right):
            result = self.call_function_with_values(comparator, [left, right], location)
            if not isinstance(result, int) or isinstance(result, bool):
                raise EchoTypeError(
                    f"Comparator function '{callable_name(comparator)}' must return int",
                    location,
                    code="E2410",
                )
            return result

        try:
            target.sort(key=cmp_to_key(compare))
        except TypeError as exc:
            raise EchoTypeError(
                "order() cannot compare mixed or incomparable values",
                location,
                code="E2411",
            ) from exc
        except ValueError as exc:
            # CPython raises ValueError: list modified during sort when the
            # comparator mutates `target` (push/pull/index assign, etc.).
            raise EchoRuntimeError(
                "order() cannot modify the list while sorting",
                location,
                code="E2411",
            ) from exc
        return target

    def _callable_has_arity(self, callback: object, arity: int) -> bool:
        if isinstance(callback, EchoFunction):
            return len(callback.declaration.parameters) == arity
        if is_native_function(callback):
            return callback.arity == arity
        from echo.runtime.builtin_types import builtin_callback_arity

        if isinstance(callback, EchoBuiltin):
            actual = builtin_callback_arity(callback.name, bound=False)
        elif isinstance(callback, BoundBuiltin):
            actual = builtin_callback_arity(callback.name, bound=True)
        else:
            return False
        return actual == arity

    def _require_callback(
        self,
        method: str,
        callback: object,
        location: SourceLocation,
        arity: int,
        not_fn_code: str,
        arity_code: str,
    ) -> object:
        if not is_echo_callable(callback):
            raise EchoTypeError(f"{method}() callback must be a function", location, code=not_fn_code)
        if not self._callable_has_arity(callback, arity):
            expected = {1: "one argument", 2: "two arguments"}.get(arity, f"{arity} arguments")
            raise EchoTypeError(
                f"{method}() callback '{callable_name(callback)}' must take exactly {expected}",
                location,
                code=arity_code,
            )
        return callback

    def _require_unary_callback(self, method: str, callback: object, location: SourceLocation) -> object:
        return self._require_callback(method, callback, location, 1, "E2829", "E2830")

    def _map(self, items: list, callback: object, location: SourceLocation) -> list:
        function = self._require_unary_callback("map", callback, location)
        return [self.call_function_with_values(function, [item], location) for item in list(items)]

    def _mapValues(self, items: dict, callback: object, location: SourceLocation) -> dict:
        function = self._require_callback("mapValues", callback, location, 1, "E2844", "E2845")
        return {
            key: self.call_function_with_values(function, [value], location)
            for key, value in list(items.items())
        }

    def _filter(self, items: list, callback: object, location: SourceLocation) -> list:
        function = self._require_unary_callback("filter", callback, location)
        kept: list[object] = []
        for item in list(items):
            keep = self.call_function_with_values(function, [item], location)
            if not isinstance(keep, bool):
                raise EchoTypeError(
                    f"filter() callback '{callable_name(function)}' must return bool",
                    location,
                    code="E2831",
                )
            if keep is True:
                kept.append(item)
        return kept

    def _filter_hash(self, items: dict, callback: object, location: SourceLocation) -> dict:
        function = self._require_unary_callback("filter", callback, location)
        kept: dict = {}
        for key, value in list(items.items()):
            keep = self.call_function_with_values(function, [value], location)
            if not isinstance(keep, bool):
                raise EchoTypeError(
                    f"filter() callback '{callable_name(function)}' must return bool",
                    location,
                    code="E2831",
                )
            if keep is True:
                kept[key] = value
        return kept

    def _flatMap(self, items: list, callback: object, location: SourceLocation) -> list:
        function = self._require_callback("flatMap", callback, location, 1, "E2837", "E2838")
        flattened: list[object] = []
        for item in list(items):
            mapped = self.call_function_with_values(function, [item], location)
            if not isinstance(mapped, list):
                raise EchoTypeError(
                    f"flatMap() callback '{callable_name(function)}' must return list",
                    location,
                    code="E2839",
                )
            flattened.extend(mapped)
        return flattened

    def _forEach(self, items: list, callback: object, location: SourceLocation) -> None:
        function = self._require_callback("forEach", callback, location, 1, "E2835", "E2836")
        for item in list(items):
            self.call_function_with_values(function, [item], location)
        return None

    def _bool_predicate(self, method: str, function: object, item: object, location: SourceLocation) -> bool:
        matched = self.call_function_with_values(function, [item], location)
        if not isinstance(matched, bool):
            raise EchoTypeError(
                f"{method}() callback '{callable_name(function)}' must return bool",
                location,
                code="E2831",
            )
        return matched

    def _some(self, items: list, callback: object, location: SourceLocation) -> bool:
        function = self._require_callback("some", callback, location, 1, "E2840", "E2841")
        for item in list(items):
            if self._bool_predicate("some", function, item, location) is True:
                return True
        return False

    def _every(self, items: list, callback: object, location: SourceLocation) -> bool:
        function = self._require_callback("every", callback, location, 1, "E2840", "E2841")
        for item in list(items):
            if self._bool_predicate("every", function, item, location) is not True:
                return False
        return True

    def _findIndex(self, items: list, callback: object, location: SourceLocation) -> int:
        function = self._require_callback("findIndex", callback, location, 1, "E2840", "E2841")
        for index, item in enumerate(list(items)):
            if self._bool_predicate("findIndex", function, item, location) is True:
                return index
        return -1

    def _partition(self, items: list, callback: object, location: SourceLocation) -> list:
        function = self._require_callback("partition", callback, location, 1, "E2847", "E2848")
        matches: list[object] = []
        rest: list[object] = []
        for item in list(items):
            if self._bool_predicate("partition", function, item, location) is True:
                matches.append(item)
            else:
                rest.append(item)
        return [matches, rest]

    def _reduce(self, items: list, init: object, callback: object, location: SourceLocation) -> object:
        function = self._require_callback("reduce", callback, location, 2, "E2832", "E2833")
        accumulator = init
        expected = echo_type_name(init)
        for item in list(items):
            accumulator = self.call_function_with_values(function, [accumulator, item], location)
            if expected != "dynamic" and echo_type_name(accumulator) != expected:
                raise EchoTypeError(
                    f"reduce() callback '{callable_name(function)}' must return {expected}, "
                    f"got {echo_type_name(accumulator)}",
                    location,
                    code="E2834",
                )
        return accumulator

    def _loop_bound(self, expression: Expression, env: Environment, location: SourceLocation) -> int:
        return require_int_convertible(
            self.evaluate(expression, env),
            location,
            what="for-loop bounds",
            code="E2702",
        )

    def _try_match_switch_pattern(
        self,
        pattern: Pattern,
        value: object,
        env: Environment,
        location: SourceLocation,
    ) -> bool:
        if isinstance(pattern, LiteralPattern):
            expected = pattern.value
            if isinstance(expected, str):
                # STRING arms store the raw lexeme (same as StringLiteralExpression).
                # Discriminants go through unescape_string(), so "a\tb" must match
                # a value that contains a tab, not the two characters '\' and 't'.
                expected = unescape_string(expected)
            return echo_equal(value, expected)
        if isinstance(pattern, TypePattern):
            if not matches_type(value, pattern.type):
                return False
            if pattern.binding is not None:
                env.define(pattern.binding, value, pattern.type)
            return True
        return self._try_unpack_pattern(pattern, value, env, location)

    def _try_unpack_pattern(
        self,
        pattern: Pattern,
        value: object,
        env: Environment,
        location: SourceLocation,
    ) -> bool:
        if isinstance(pattern, ListPattern):
            if not isinstance(value, list):
                return False
            fixed = list_pattern_fixed(pattern)
            rest = list_pattern_rest(pattern)
            if rest is None:
                if len(value) != len(fixed):
                    return False
            elif len(value) < len(fixed):
                return False
            for index, element in enumerate(fixed):
                if not self._try_unpack_pattern(element, value[index], env, location):
                    return False
            if rest is not None:
                rest_value = list(value[len(fixed) :])
                if rest.declared_type is not None:
                    for item in rest_value:
                        if not matches_type(item, rest.declared_type):
                            return False
                self._bind_pattern_name(rest, rest_value, env, declare=True, const=False, location=location)
            return True
        if isinstance(pattern, HashPattern):
            if isinstance(value, ClassInstance):
                mapping = value.fields
            elif isinstance(value, dict):
                mapping = value
            else:
                return False
            fixed = hash_pattern_fixed(pattern)
            rest = hash_pattern_rest(pattern)
            taken: set[str] = set()
            for field in fixed:
                source_key = field.source_key()
                if source_key not in mapping:
                    return False
                if isinstance(value, ClassInstance):
                    self._require_field_runtime_visible(value, source_key, location)
                if field.declared_type is not None and not matches_type(mapping[source_key], field.declared_type):
                    return False
                self._bind_pattern_name(field, mapping[source_key], env, declare=True, const=False, location=location)
                taken.add(source_key)
            if rest is not None:
                rest_value = self._visible_hash_rest(value, mapping, taken)
                if rest.declared_type is not None:
                    for item in rest_value.values():
                        if not matches_type(item, rest.declared_type):
                            return False
                self._bind_pattern_name(rest, rest_value, env, declare=True, const=False, location=location)
            return True
        if isinstance(pattern, NamePattern):
            if pattern.declared_type is not None and not matches_type(value, pattern.declared_type):
                return False
            self._bind_pattern_name(pattern, value, env, declare=True, const=False, location=location)
            return True
        return False

    def _unpack_pattern(
        self,
        pattern: Pattern,
        value: object,
        env: Environment,
        *,
        declare: bool,
        const: bool,
        location: SourceLocation,
    ) -> None:
        if isinstance(pattern, ListPattern):
            if not isinstance(value, list):
                raise EchoTypeError(
                    f"List destructuring expected a list, got {echo_type_name(value)}",
                    location,
                    code="E3206",
                )
            fixed = list_pattern_fixed(pattern)
            rest = list_pattern_rest(pattern)
            if rest is None:
                if len(value) != len(fixed):
                    raise EchoRuntimeError(
                        f"List destructuring expected {len(fixed)} element(s), got {len(value)}",
                        location,
                        code="E3205",
                    )
            elif len(value) < len(fixed):
                raise EchoRuntimeError(
                    f"List destructuring expected at least {len(fixed)} element(s), got {len(value)}",
                    location,
                    code="E3205",
                )
            for index, element in enumerate(fixed):
                self._unpack_pattern(
                    element,
                    value[index],
                    env,
                    declare=declare,
                    const=const,
                    location=location,
                )
            if rest is not None:
                rest_value = list(value[len(fixed) :])
                if rest.declared_type is not None:
                    for item in rest_value:
                        if not matches_type(item, rest.declared_type):
                            validate_type(rest.name, item, rest.declared_type, location)
                self._bind_pattern_name(rest, rest_value, env, declare=declare, const=const, location=location)
            return
        if isinstance(pattern, HashPattern):
            if isinstance(value, ClassInstance):
                mapping = value.fields
            elif isinstance(value, dict):
                mapping = value
            else:
                raise EchoTypeError(
                    f"Hash destructuring expected a hash, got {echo_type_name(value)}",
                    location,
                    code="E3207",
                )
            fixed = hash_pattern_fixed(pattern)
            rest = hash_pattern_rest(pattern)
            taken: set[str] = set()
            for field in fixed:
                source_key = field.source_key()
                if source_key not in mapping:
                    raise EchoRuntimeError(f"Key '{source_key}' not found in hash", location, code="E2711")
                if isinstance(value, ClassInstance):
                    self._require_field_runtime_visible(value, source_key, location)
                self._bind_pattern_name(
                    field, mapping[source_key], env, declare=declare, const=const, location=location
                )
                taken.add(source_key)
            if rest is not None:
                rest_value = self._visible_hash_rest(value, mapping, taken)
                if rest.declared_type is not None:
                    for item in rest_value.values():
                        if not matches_type(item, rest.declared_type):
                            validate_type(rest.name, item, rest.declared_type, location)
                self._bind_pattern_name(rest, rest_value, env, declare=declare, const=const, location=location)
            return
        if isinstance(pattern, NamePattern):
            self._bind_pattern_name(pattern, value, env, declare=declare, const=const, location=location)

    def _member_get(self, target: object, name: str, location: SourceLocation) -> object:
        if not isinstance(target, ClassInstance):
            raise EchoTypeError(
                f"Cannot read field on type {echo_type_name(target)}",
                location,
                code="E2704",
            )
        if name in target.fields:
            self._require_field_runtime_visible(target, name, location)
            return target.fields[name]
        if target.record is not None and name in target.record.getters:
            self._require_getter_runtime_visible(target.record, name, location)
            return self._call_accessor(
                target.record.getters[name],  # type: ignore[arg-type]
                target,
                [],
                location,
            )
        if target.record is not None and name in target.record.setters:
            raise EchoRuntimeError(
                f"Property '{name}' on {target.class_name} is write-only",
                location,
                code="E3217",
            )
        raise EchoRuntimeError(
            f"Unknown field '{name}' on {target.class_name}",
            location,
            code="E2704",
        )

    def _member_assign(self, target: object, name: str, value: object, location: SourceLocation) -> None:
        require_unfrozen(target, location)
        if not isinstance(target, ClassInstance):
            raise EchoTypeError(
                f"Cannot assign field on type {echo_type_name(target)}",
                location,
                code="E2704",
            )
        if target.record is not None and name in target.record.setters:
            self._require_setter_runtime_visible(target.record, name, location)
            self._call_accessor(
                target.record.setters[name],  # type: ignore[arg-type]
                target,
                [value],
                location,
            )
            return
        if name in target.fields:
            self._require_field_runtime_visible(target, name, location)
            if target.record is not None:
                expected = target.record.field_types.get(name)
                if expected is not None:
                    validate_type(name, value, expected, location)
            target.fields[name] = value
            return
        if target.record is not None and name in target.record.getters:
            raise EchoRuntimeError(
                f"Property '{name}' on {target.class_name} is read-only",
                location,
                code="E3217",
            )
        raise EchoRuntimeError(
            f"Unknown field '{name}' on {target.class_name}",
            location,
            code="E2704",
        )

    def _call_accessor(
        self,
        function: EchoFunction,
        receiver: object,
        values: list[object],
        location: SourceLocation,
    ) -> object:
        declaration = function.declaration
        rest = declaration.parameters[1:]
        if len(values) != len(rest):
            raise EchoRuntimeError(
                f"Property '{declaration.name}' expected {len(rest)} value(s), got {len(values)}",
                location,
                code="E3217",
            )
        new_env = Environment(parent=function.closure, is_function=True)
        new_env.function_name = declaration.name
        this_param = declaration.parameters[0]
        raise_exact_shape_error(receiver, this_param.type, location)
        if not matches_type(receiver, this_param.type):
            raise EchoTypeError(
                f"Argument 'this' in property '{declaration.name}' must be of type "
                f"{format_type(this_param.type)}, got {echo_type_name(receiver)}",
                location,
                code="E2706",
            )
        new_env.define("this", receiver, this_param.type, mutable=True, const=False)
        for parameter, value in zip(rest, values, strict=True):
            raise_exact_shape_error(value, parameter.type, location)
            if not matches_type(value, parameter.type):
                raise EchoTypeError(
                    f"Argument '{parameter.name}' in property '{declaration.name}' must be of type "
                    f"{format_type(parameter.type)}, got {echo_type_name(value)}",
                    location,
                    code="E2706",
                )
            if parameter.const:
                freeze(value)
            new_env.define(
                parameter.name,
                value,
                parameter.type,
                mutable=not parameter.const,
                const=parameter.const,
            )
        return self._run_with_class_visibility(function.class_id, declaration, new_env, location)

    def _run_with_class_visibility(
        self,
        class_id: int | None,
        declaration: FunctionDeclaration,
        new_env: Environment,
        location: SourceLocation | None,
    ) -> object:
        pushed = False
        if class_id is not None:
            self._class_visibility_stack.append(class_id)
            pushed = True
        frame_name = declaration.name or "<function>"
        self._frames.append(CallFrame(frame_name, location))
        try:
            if declaration.inline:
                result = self.evaluate(declaration.body, new_env)  # type: ignore[arg-type]
            else:
                try:
                    self._execute_block(declaration.body, new_env)  # type: ignore[arg-type]
                    result = None
                except ReturnValue as returned:
                    result = returned.value
            check_return(declaration.name, result, declaration.return_type, location)
            return result
        except RecursionError as exc:
            raise EchoRuntimeError(
                "Call stack nested too deeply",
                location,
                code="E2797",
            ) from exc
        except (BreakSignal, ContinueSignal) as exc:
            # Nested functions used to inherit the enclosing loop's is_loop
            # flag, so `break`/`continue` compiled. Invoking that function
            # outside the loop leaked BreakSignal/ContinueSignal because
            # only for/while/foreach catch those signals.
            kind = "break" if isinstance(exc, BreakSignal) else "continue"
            raise EchoRuntimeError(
                f"'{kind}' statement outside loop",
                location,
                help_text=f"'{kind}' can only be used inside for/foreach/while loops.",
                code="E1004",
            ) from exc
        finally:
            if self._frames:
                exc = sys.exc_info()[1]
                if isinstance(exc, EchoError) and self._abort_frames is None:
                    self._abort_frames = list(self._frames)
                self._frames.pop()
            if pushed:
                self._class_visibility_stack.pop()

    def _is_field_runtime_visible(self, target: ClassInstance, name: str) -> bool:
        record = target.record
        if record is None or name not in record.private_fields:
            return True
        return record.class_id in self._class_visibility_stack

    def _visible_hash_rest(
        self, value: object, mapping: dict[str, object], taken: set[str]
    ) -> dict[str, object]:
        instance = value if isinstance(value, ClassInstance) else None
        rest_value: dict[str, object] = {}
        for key, item in mapping.items():
            if key in taken:
                continue
            if instance is not None and not self._is_field_runtime_visible(instance, key):
                continue
            rest_value[key] = item
        return rest_value

    def _require_field_runtime_visible(
        self, target: ClassInstance, name: str, location: SourceLocation
    ) -> None:
        if self._is_field_runtime_visible(target, name):
            return
        raise EchoRuntimeError(
            f"Field '{name}' is private on {target.class_name}",
            location,
            help_text="Private fields are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _require_method_runtime_visible(
        self, record: ClassRecord | None, name: str, location: SourceLocation
    ) -> None:
        if record is None or name not in record.private_methods:
            return
        if record.class_id in self._class_visibility_stack:
            return
        raise EchoRuntimeError(
            f"Method '{name}' is private on {record.name}",
            location,
            help_text="Private methods are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _require_getter_runtime_visible(
        self, record: ClassRecord | None, name: str, location: SourceLocation
    ) -> None:
        if record is None or name not in record.private_getters:
            return
        if record.class_id in self._class_visibility_stack:
            return
        raise EchoRuntimeError(
            f"Getter '{name}' is private on {record.name}",
            location,
            help_text="Private getters are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _require_setter_runtime_visible(
        self, record: ClassRecord | None, name: str, location: SourceLocation
    ) -> None:
        if record is None or name not in record.private_setters:
            return
        if record.class_id in self._class_visibility_stack:
            return
        raise EchoRuntimeError(
            f"Setter '{name}' is private on {record.name}",
            location,
            help_text="Private setters are only accessible inside methods of the same class.",
            code="E3215",
        )

    def _bind_pattern_name(
        self,
        pattern: NamePattern,
        value: object,
        env: Environment,
        *,
        declare: bool,
        const: bool,
        location: SourceLocation,
    ) -> None:
        declared_type = (
            TypeName(pattern.location, pattern.rest_container or "list")
            if pattern.rest
            else pattern.declared_type
        )
        if declare:
            if declared_type is not None:
                validate_type(pattern.name, value, declared_type, location)
            if env.is_watched(pattern.name):
                self._watch(pattern.name, value, env, location=location)
            if const:
                freeze(value)
            env.define(pattern.name, value, declared_type, mutable=not const, const=const)
            return
        if env.is_watched(pattern.name):
            self._watch(pattern.name, value, env, location=location)
        env.assign(pattern.name, value, location)

    def _revalidate_binding(
        self,
        env: Environment,
        name: str,
        value: object,
        location: SourceLocation,
    ) -> None:
        """Re-check a named binding after in-place mutation (index assign / mutators).

        `env.assign` type-checks whole-value writes, but `p["age"] = "old"` and
        `p.ensure("y", 1)` used to skip the declared object/exact shape.
        """
        expected = env.get_type(name)
        if expected is None:
            return
        validate_type(name, value, expected, location)

    def _index_assign(self, target: object, index: object, value: object, location: SourceLocation) -> None:
        require_unfrozen(target, location)
        if isinstance(target, dict):
            if not isinstance(index, str):
                raise EchoTypeError(f"Hash key must be a string, got {echo_type_name(index)}", location, code="E2710")
            target[index] = value
            return
        if isinstance(target, list):
            if not isinstance(index, int) or isinstance(index, bool):
                raise EchoTypeError(f"List index must be an integer, got {echo_type_name(index)}", location, code="E2714")
            if index < 0 or index >= len(target):
                raise EchoIndexError(
                    f"List index {format_value(index)} out of range",
                    location,
                    code="E2715",
                )
            target[index] = value
            return
        raise EchoTypeError(f"Cannot index type {echo_type_name(target)}", location, code="E2716")

    def _index(self, target: object, index: object, location: SourceLocation) -> object:
        try:
            if isinstance(target, dict):
                if not isinstance(index, str):
                    raise EchoTypeError(f"Hash key must be a string, got {echo_type_name(index)}", location, code="E2710")
                if index not in target:
                    raise EchoRuntimeError(f"Key '{index}' not found in hash", location, code="E2711")
                return target[index]
            if isinstance(target, str):
                if not isinstance(index, int) or isinstance(index, bool):
                    raise EchoTypeError(f"String index must be an integer, got {echo_type_name(index)}", location, code="E2712")
                if index < 0 or index >= len(target):
                    raise EchoIndexError(
                        f"String index {format_value(index)} out of range",
                        location,
                        code="E2713",
                    )
                return target[index]
            if isinstance(target, list):
                if not isinstance(index, int) or isinstance(index, bool):
                    raise EchoTypeError(f"List index must be an integer, got {echo_type_name(index)}", location, code="E2714")
                if index < 0 or index >= len(target):
                    raise EchoIndexError(
                        f"List index {format_value(index)} out of range",
                        location,
                        code="E2715",
                    )
                return target[index]
            raise EchoTypeError(f"Cannot index type {echo_type_name(target)}", location, code="E2716")
        except EchoRuntimeError:
            raise

    def _execute_block(self, statements: list[Statement], env: Environment) -> None:
        for statement in statements:
            self.execute_statement(statement, env)

    def _watch(
        self,
        name: str,
        value: object,
        env: Environment,
        action: str = "changed to",
        location: SourceLocation | None = None,
    ) -> None:
        # stringify() already handles cycles and converts RecursionError on
        # extreme nesting into EchoRuntimeError. Watch must not abort the
        # assignment that triggered it, so fall back to a placeholder.
        try:
            rendered = stringify(value)
        except EchoRuntimeError:
            rendered = "<nested too deeply>"
        where = f" (in {env.current_function_name()})"
        at = f" at {location}" if location is not None else ""
        echo_print(f"WATCH: {name} {action} {rendered}{where}{at}")

    def watched_snapshot(self, env: Environment | None = None) -> list[tuple[str, str]]:
        snapshot: list[tuple[str, str]] = []
        seen: set[str] = set()
        entries = list(self._watched)
        if not entries:
            root = env or getattr(self, "global_env", None)
            if root is not None:
                for name in root.all_watched_names():
                    entries.append((root, name))
        for watch_env, name in entries:
            if name in seen:
                continue
            seen.add(name)
            try:
                value = watch_env.get(name, None)
            except EchoRuntimeError:
                rendered = "<unavailable>"
            else:
                try:
                    rendered = stringify(value)
                except EchoRuntimeError:
                    rendered = "<nested too deeply>"
            snapshot.append((name, rendered))
        return snapshot

    def stack_snapshot(self) -> list[str]:
        """Newest frame first. Empty when abort happens outside any call."""
        frames = self._abort_frames if self._abort_frames is not None else self._frames
        lines: list[str] = []
        for frame in reversed(frames):
            at = f" at {frame.call_site}" if frame.call_site is not None else ""
            lines.append(f"in {frame.name}{at}")
        return lines


def _method_candidates(target: object) -> tuple[str, ...]:
    if isinstance(target, str):
        return (
            "trim", "upperCase", "lowerCase", "length", "reverse", "format", "clone",
            "split", "replace", "contains", "slice", "startsWith", "endsWith", "indexOf",
            "lastIndexOf", "repeat", "padStart", "padEnd", "replaceFirst",
        )
    if isinstance(target, list):
        return (
            "length", "reverse", "clone", "countOf", "find", "push", "empty", "insertAt",
            "pull", "removeValue", "order", "merge", "contains", "slice", "join", "map",
            "filter", "unique", "flatten",
        )
    if isinstance(target, dict):
        return ("length", "keys", "values", "pairs", "clone", "merge", "wipe", "take", "ensure", "has")
    return ("type", "asString", "asInt", "asFloat", "asBool", "clone")


def _first(args: list[object], method: str, location: SourceLocation) -> object:
    return _nth(args, 0, method, location)


def _nth(args: list[object], index: int, method: str, location: SourceLocation) -> object:
    if index >= len(args):
        raise ArgumentError(f"{method}() requires a target or at least one argument", location, code="E2620")
    return args[index]
