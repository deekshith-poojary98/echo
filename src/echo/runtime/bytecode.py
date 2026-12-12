"""Echo bytecode chunk format v1 (see docs/project/bytecode-vm.md)."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path
from typing import Any


MAGIC = b"ECHO"
VERSION = 1


def export_global(module_key: str, name: str) -> str:
    return f"{module_key}::{name}"


def module_init_name(module_key: str) -> str:
    safe = module_key.replace("/", "_").replace(":", "_").replace(".", "_")
    return f"__init__{safe}"


def module_key_for(path: Path) -> str:
    return path.as_posix()


class Op(IntEnum):
    NOP = 0x00
    LOAD_CONST = 0x01
    LOAD_LOCAL = 0x02
    STORE_LOCAL = 0x03
    POP = 0x04
    DUP = 0x05
    ADD = 0x10
    SUB = 0x11
    MUL = 0x12
    DIV = 0x13
    MOD = 0x14
    NEG = 0x15
    NOT = 0x16
    EQ = 0x20
    NE = 0x21
    LT = 0x22
    LE = 0x23
    GT = 0x24
    GE = 0x25
    JUMP = 0x30
    JUMP_IF_FALSE = 0x31
    JUMP_IF_TRUE = 0x32
    CALL = 0x40
    RETURN = 0x41
    CALL_KNOWN = 0x42  # u16 arity + u32 func_index (no callee on stack)
    SAY = 0x50
    MAKE_LIST = 0x60
    MAKE_HASH = 0x61
    INDEX_GET = 0x62
    INDEX_SET = 0x63
    LEN = 0x64
    TO_STR = 0x65  # value → string
    GET_GLOBAL = 0x70
    SET_GLOBAL = 0x71
    LOAD_BUILTIN = 0x72
    HOST_CALL = 0x73  # u16 arity + u32 name const — trampoline to Python Host/builtins
    NEW = 0x80  # u32 class_id — pops field_count values (declaration order), pushes instance
    GET_FIELD = 0x81  # u32 field name const
    SET_FIELD = 0x82  # u32 field name const — instance value → instance
    ABORT = 0x7F


class ConstTag(IntEnum):
    NULL = 0
    BOOL = 1
    I64 = 2
    F64 = 3
    STRING = 4
    BIGINT = 5
    FUNCTION = 6


@dataclass
class FunctionInfo:
    name: str
    arity: int
    local_count: int
    code_offset: int = 0
    code_len: int = 0


@dataclass
class ClassInfo:
    name: str
    field_names: list[str]


@dataclass
class Chunk:
    consts: list[Any] = field(default_factory=list)
    functions: list[FunctionInfo] = field(default_factory=list)
    classes: list[ClassInfo] = field(default_factory=list)
    code: bytearray = field(default_factory=bytearray)
    lines: list[int] = field(default_factory=list)
    # Byte offsets of u32 function indices in CALL_KNOWN that are already absolute.
    absolute_call_operands: list[int] = field(default_factory=list)

    def add_const(self, value: Any) -> int:
        for index, existing in enumerate(self.consts):
            if existing == value and type(existing) is type(value):
                return index
        self.consts.append(value)
        return len(self.consts) - 1

    def emit(self, op: Op, line: int = 1) -> int:
        offset = len(self.code)
        self.code.append(int(op))
        self.lines.append(line)
        return offset

    def emit_u16(self, value: int) -> None:
        self.code.extend(struct.pack("<H", value))
        self.lines.extend([self.lines[-1] if self.lines else 1, self.lines[-1] if self.lines else 1])

    def emit_u32(self, value: int) -> None:
        self.code.extend(struct.pack("<I", value))
        line = self.lines[-1] if self.lines else 1
        self.lines.extend([line, line, line, line])

    def emit_i32(self, value: int) -> None:
        self.code.extend(struct.pack("<i", value))
        line = self.lines[-1] if self.lines else 1
        self.lines.extend([line, line, line, line])

    def patch_i32(self, at: int, value: int) -> None:
        self.code[at : at + 4] = struct.pack("<i", value)

    def current(self) -> int:
        return len(self.code)


def encode_chunk(chunk: Chunk) -> bytes:
    out = bytearray()
    out.extend(MAGIC)
    out.extend(struct.pack("<HH", VERSION, 0))
    out.extend(struct.pack("<I", len(chunk.consts)))
    for value in chunk.consts:
        out.extend(_encode_const(value))
    out.extend(struct.pack("<I", len(chunk.functions)))
    for func in chunk.functions:
        name_bytes = func.name.encode("utf-8")
        out.extend(struct.pack("<I", len(name_bytes)))
        out.extend(name_bytes)
        out.extend(
            struct.pack(
                "<HHIII",
                func.arity,
                func.local_count,
                func.code_offset,
                func.code_len,
                0,
            )
        )
    out.extend(struct.pack("<I", len(chunk.classes)))
    for class_info in chunk.classes:
        name_bytes = class_info.name.encode("utf-8")
        out.extend(struct.pack("<I", len(name_bytes)))
        out.extend(name_bytes)
        out.extend(struct.pack("<I", len(class_info.field_names)))
        for field_name in class_info.field_names:
            field_bytes = field_name.encode("utf-8")
            out.extend(struct.pack("<I", len(field_bytes)))
            out.extend(field_bytes)
    out.extend(struct.pack("<I", len(chunk.code)))
    out.extend(chunk.code)
    # Sparse line table: (bytecode_index, line) for each opcode start only would be better;
    # v1 stores one u32 line per code byte for simplicity (debug only).
    lines = chunk.lines[: len(chunk.code)]
    while len(lines) < len(chunk.code):
        lines.append(lines[-1] if lines else 1)
    out.extend(struct.pack("<I", len(lines)))
    for line in lines:
        out.extend(struct.pack("<I", line))
    return bytes(out)


def _encode_const(value: Any) -> bytes:
    if value is None:
        return bytes([ConstTag.NULL])
    if isinstance(value, bool):
        return bytes([ConstTag.BOOL, 1 if value else 0])
    if isinstance(value, int):
        if -(2**63) <= value < 2**63:
            return bytes([ConstTag.I64]) + struct.pack("<q", value)
        text = str(value).encode("ascii")
        return bytes([ConstTag.BIGINT]) + struct.pack("<I", len(text)) + text
    if isinstance(value, float):
        return bytes([ConstTag.F64]) + struct.pack("<d", value)
    if isinstance(value, str):
        data = value.encode("utf-8")
        return bytes([ConstTag.STRING]) + struct.pack("<I", len(data)) + data
    if isinstance(value, tuple) and len(value) == 2 and value[0] == "fn":
        return bytes([ConstTag.FUNCTION]) + struct.pack("<I", int(value[1]))
    raise TypeError(f"unsupported const: {value!r}")
