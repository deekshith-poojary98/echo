from __future__ import annotations

import math

from echo.errors import EchoRuntimeError, EchoTypeError, SourceLocation
from echo.frontend.tokens import TokenType
from echo.runtime.instances import ClassInstance
from echo.runtime.values import describe_type, is_truthy


def binary_op(op: TokenType, left: object, right: object, location: SourceLocation | None = None) -> object:
    try:
        if op == TokenType.PLUS:
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
            if isinstance(left, (int, float)) and isinstance(right, (int, float)) and not isinstance(left, bool) and not isinstance(right, bool):
                return left + right
            raise EchoTypeError(
                f"Cannot add {describe_type(left)} and {describe_type(right)}",
                location,
                code="E2101",
            )
        if op == TokenType.MINUS:
            return _numeric(op, left, right, location, lambda a, b: a - b)
        if op == TokenType.STAR:
            return _numeric(op, left, right, location, lambda a, b: a * b)
        if op == TokenType.SLASH:
            _require_number(left, right, location)
            if right == 0:
                raise EchoRuntimeError("integer division by zero" if _both_int(left, right) else "division by zero", location, code="E2102")
            if _both_int(left, right):
                quotient = abs(int(left)) // abs(int(right))
                if (left < 0) != (right < 0):
                    quotient = -quotient
                return quotient
            return left / right  # type: ignore[operator]
        if op == TokenType.PERCENT:
            _require_number(left, right, location)
            if right == 0:
                raise EchoRuntimeError("integer modulo by zero" if _both_int(left, right) else "modulo by zero", location, code="E2103")
            if _both_int(left, right):
                quotient = abs(int(left)) // abs(int(right))
                if (left < 0) != (right < 0):
                    quotient = -quotient
                return int(left) - (quotient * int(right))
            # Float `%` truncates toward zero like int `%`: the result takes the dividend's sign.
            try:
                return math.fmod(left, right)  # type: ignore[arg-type]
            except ValueError:  # fmod(inf, y) is undefined
                return math.nan
        if op == TokenType.EQUAL_EQUAL:
            return echo_equal(left, right)
        if op == TokenType.BANG_EQUAL:
            return not echo_equal(left, right)
        if op in {TokenType.LESS, TokenType.GREATER, TokenType.LESS_EQUAL, TokenType.GREATER_EQUAL}:
            if not _comparable(left, right):
                raise EchoTypeError(
                    f"Cannot compare {describe_type(left)} and {describe_type(right)}",
                    location,
                    code="E2104",
                )
            if op == TokenType.LESS:
                return left < right  # type: ignore[operator]
            if op == TokenType.GREATER:
                return left > right  # type: ignore[operator]
            if op == TokenType.LESS_EQUAL:
                return left <= right  # type: ignore[operator]
            return left >= right  # type: ignore[operator]
        if op == TokenType.AND_AND:
            return bool(is_truthy(left) and is_truthy(right))
        if op == TokenType.OR_OR:
            return bool(is_truthy(left) or is_truthy(right))
    except EchoRuntimeError:
        raise
    except OverflowError as exc:
        raise EchoTypeError(
            "Numeric operator cannot convert an integer that is too large for float",
            location,
            code="E2108",
        ) from exc
    except TypeError as exc:
        raise EchoTypeError(str(exc), location, code="E2104") from exc
    raise EchoRuntimeError(f"Unknown operator: {op.name}", location, code="E2105")


def _comparable(left: object, right: object) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right)
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return True
    return isinstance(left, str) and isinstance(right, str)


def echo_equal(left: object, right: object) -> bool:
    seen: set[tuple[int, int]] = set()

    def eq(a: object, b: object, depth: int = 0) -> bool:
        if depth > 200:
            raise EchoRuntimeError(
                "Cannot compare values nested too deeply",
                None,
                code="E2104",
            )
        if a is b:
            return True
        if isinstance(a, bool) or isinstance(b, bool):
            return type(a) is type(b) and a == b
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                return False
            pair = (id(a), id(b))
            if pair in seen:
                return True
            seen.add(pair)
            return all(eq(left_item, right_item, depth + 1) for left_item, right_item in zip(a, b))
        if isinstance(a, dict) and isinstance(b, dict):
            if a.keys() != b.keys():
                return False
            pair = (id(a), id(b))
            if pair in seen:
                return True
            seen.add(pair)
            return all(eq(a[key], b[key], depth + 1) for key in a)
        if isinstance(a, ClassInstance) and isinstance(b, ClassInstance):
            if a.record is not None and b.record is not None:
                if a.record is not b.record:
                    return False
            elif a.class_name != b.class_name:
                return False
            if a.fields.keys() != b.fields.keys():
                return False
            pair = (id(a), id(b))
            if pair in seen:
                return True
            seen.add(pair)
            return all(eq(a.fields[key], b.fields[key], depth + 1) for key in a.fields)
        return a == b

    try:
        return eq(left, right)
    except RecursionError as exc:
        raise EchoRuntimeError(
            "Cannot compare values nested too deeply",
            None,
            code="E2104",
        ) from exc


def unary_op(op: TokenType, operand: object, location: SourceLocation | None = None) -> object:
    if op == TokenType.BANG:
        return not is_truthy(operand)
    if op == TokenType.MINUS:
        if isinstance(operand, bool) or not isinstance(operand, (int, float)):
            raise EchoTypeError(f"Unary '-' requires a numeric operand, got {describe_type(operand)}", location, code="E2106")
        return -operand
    raise EchoRuntimeError(f"Unknown unary operator: {op.name}", location, code="E2107")


def _both_int(left: object, right: object) -> bool:
    return isinstance(left, int) and not isinstance(left, bool) and isinstance(right, int) and not isinstance(right, bool)


def _require_number(left: object, right: object, location: SourceLocation | None) -> None:
    if isinstance(left, bool) or isinstance(right, bool) or not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        raise EchoTypeError("Numeric operator requires numeric operands", location, code="E2108")


def _numeric(op: TokenType, left: object, right: object, location: SourceLocation | None, impl) -> object:
    _require_number(left, right, location)
    return impl(left, right)
