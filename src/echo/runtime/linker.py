"""Link per-module native bytecode chunks into one executable image."""

from __future__ import annotations

import struct
from dataclasses import dataclass, replace
from pathlib import Path

from echo.modules.graph import ModuleGraph
from echo.modules.loader import ModuleLoader
from echo.runtime.bytecode import (
    NO_CONST,
    Chunk,
    FunctionInfo,
    Op,
    encode_chunk,
    module_key_for,
)
from echo.runtime.compiler import BytecodeCompiler
from echo.runtime.host import Host


def _append_consts(target: Chunk, source: Chunk, *, func_base: int) -> int:
    const_base = len(target.consts)
    for value in source.consts:
        if isinstance(value, tuple) and len(value) == 2 and value[0] == "fn":
            target.consts.append(("fn", int(value[1]) + func_base))
        else:
            target.consts.append(value)
    return const_base


def _relocate_code(
    source: Chunk,
    *,
    const_base: int,
    func_base: int,
    class_base: int,
    absolute_operands: set[int],
) -> bytes:
    code = bytearray(source.code)
    absolute_set = set(absolute_operands)
    i = 0
    while i < len(code):
        op = Op(code[i])
        i += 1
        if op in {
            Op.LOAD_CONST,
            Op.GET_GLOBAL,
            Op.SET_GLOBAL,
            Op.LOAD_BUILTIN,
            Op.GET_FIELD,
            Op.SET_FIELD,
            Op.GET_KEY,
        }:
            pos = i
            (idx,) = struct.unpack_from("<I", code, pos)
            struct.pack_into("<I", code, pos, idx + const_base)
            i += 4
            continue
        if op == Op.HOST_CALL:
            i += 2  # arity u16
            pos = i
            (idx,) = struct.unpack_from("<I", code, pos)
            struct.pack_into("<I", code, pos, idx + const_base)
            i += 4
            continue
        if op == Op.CALL_KNOWN:
            i += 2  # arity u16
            pos = i
            (idx,) = struct.unpack_from("<I", code, pos)
            if pos not in absolute_set:
                struct.pack_into("<I", code, pos, idx + func_base)
            i += 4
            continue
        if op in {Op.CHECK_TYPE, Op.CHECK_LOCAL}:
            if op == Op.CHECK_LOCAL:
                i += 2  # slot u16
            i += 1  # mask u8
            for _ in range(2):
                (idx,) = struct.unpack_from("<I", code, i)
                if idx != NO_CONST:
                    struct.pack_into("<I", code, i, idx + const_base)
                i += 4
            continue
        if op == Op.CHECK_LEN:
            i += 3
            continue
        if op in {Op.LOAD_LOCAL, Op.STORE_LOCAL}:
            i += 2
            continue
        if op in {Op.JUMP, Op.JUMP_IF_FALSE, Op.JUMP_IF_TRUE}:
            i += 4
            continue
        if op in {Op.CALL, Op.SAY, Op.MAKE_LIST, Op.MAKE_HASH}:
            i += 2
            continue
        if op == Op.NEW:
            pos = i
            (idx,) = struct.unpack_from("<I", code, pos)
            struct.pack_into("<I", code, pos, idx + class_base)
            i += 4
            continue
    return bytes(code)


def _append_module_chunk(
    target: Chunk,
    source: Chunk,
    *,
    func_base: int,
    class_base: int,
) -> None:
    const_base = _append_consts(target, source, func_base=func_base)
    code_offset = len(target.code)
    relocated = _relocate_code(
        source,
        const_base=const_base,
        func_base=func_base,
        class_base=class_base,
        absolute_operands=set(source.absolute_call_operands),
    )
    target.code.extend(relocated)
    for table, source_table, fill in (
        (target.lines, source.lines, 1),
        (target.columns, source.columns, 0),
    ):
        table.extend(source_table[: len(relocated)])
        while len(table) < len(target.code):
            table.append(table[-1] if table else fill)

    for func in source.functions:
        target.functions.append(replace(func, code_offset=func.code_offset + code_offset))
    target.classes.extend(source.classes)


@dataclass
class _LinkedModule:
    init_absolute: int


def link_entry(loader: ModuleLoader, entry_path: str | Path, *, host: Host | None = None) -> bytes:
    effective_host = host or loader.host
    entry = loader.resolver.canonicalize(entry_path)
    graph = ModuleGraph()
    for module in loader.modules():
        graph.add_module(module.path)
        for dependency in module.dependencies:
            graph.add_dependency(module.path, dependency)
    ordered = graph.dependency_order(entry)

    merged = Chunk()
    linked: dict[Path, _LinkedModule] = {}
    func_base = 0
    class_base = 0

    order_rank = {path: index for index, path in enumerate(ordered)}

    for path in ordered:
        module = loader.module(path)
        if module is None:
            raise RuntimeError(f"missing module record for {path}")
        key = module_key_for(path)
        is_std = loader._is_std_module(path)
        # std modules re-export host builtins (`export yamlParse: dynamic = yamlParse`).
        require_std = False if is_std else effective_host.require_std

        import_bindings = [
            (local, module_key_for(dep_path), local)
            for local, dep_path in module.imported_bindings
        ]
        deps_sorted = sorted(module.dependencies, key=lambda dep: order_rank[dep])
        dep_init_abs = [linked[dep].init_absolute for dep in deps_sorted]

        compiler = BytecodeCompiler(require_std=require_std)
        piece, init_local = compiler.compile_module(
            module.ast,
            module_key=key,
            export_names=set(module.exports),
            import_bindings=import_bindings,
            dep_init_abs_indices=dep_init_abs,
        )
        init_absolute = func_base + init_local
        _append_module_chunk(merged, piece, func_base=func_base, class_base=class_base)
        linked[path] = _LinkedModule(init_absolute=init_absolute)
        func_base += len(piece.functions)
        class_base += len(piece.classes)

    entry_init = linked[entry].init_absolute
    main = FunctionInfo(name="<main>", arity=0, local_count=0)
    main_index = len(merged.functions)
    merged.functions.append(main)
    main_start = len(merged.code)
    merged.emit(Op.CALL_KNOWN, 1)
    merged.emit_u16(0)
    merged.emit_u32(entry_init)
    null_idx = len(merged.consts)
    merged.consts.append(None)
    merged.emit(Op.LOAD_CONST, 1)
    merged.emit_u32(null_idx)
    merged.emit(Op.RETURN, 1)
    main.code_offset = main_start
    main.code_len = len(merged.code) - main_start
    merged.functions[main_index] = main
    return encode_chunk(merged)


def compile_and_link(entry_path: str | Path, *, host: Host | None = None) -> bytes:
    effective_host = host or Host()
    loader = ModuleLoader()
    loader.check(entry_path, host=effective_host)
    return link_entry(loader, entry_path, host=effective_host)


__all__ = [
    "compile_and_link",
    "link_entry",
]