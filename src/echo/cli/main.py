from __future__ import annotations

import argparse
import sys
from pathlib import Path

from echo import __version__
from echo.errors import (
    ArgumentError,
    EchoError,
    EchoExit,
    EchoIndexError,
    EchoNameError,
    EchoTypeError,
    LexError,
    ModuleGraphError,
    ModuleLoadError,
    ModuleResolveError,
    MutationError,
    ParseError,
    SemanticError,
    SourceLocation,
    format_diagnostic,
)
from echo.formatter import format_source
from echo.linter import LintFinding, lint_source
from echo.frontend.ast.nodes import ImportDeclaration, Program
from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.frontend.tokens import TokenType
from echo.modules.loader import ModuleLoader
from echo.modules.records import Module
from echo.runtime.context import Environment
from echo.runtime.functions import EchoFunction
from echo.runtime.host import Host, resolve_filesystem_path
from echo.runtime.interpreter import Interpreter
from echo.runtime.values import echo_print
from echo.semantics.analyzer import SemanticAnalyzer
from echo.semantics.modules import ModuleSymbols
from echo.semantics.scope import Scope


def _add_prelude_policy_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--require-std",
        action="store_true",
        help="Hide peeled stdlib names from the prelude (default)",
    )
    group.add_argument(
        "--full-prelude",
        action="store_true",
        help="Include peeled stdlib names in the prelude (legacy dual-path)",
    )


def _require_std_from_args(args: argparse.Namespace) -> bool:
    if getattr(args, "full_prelude", False):
        return False
    return True


def _add_level_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--level",
        type=int,
        choices=(1, 2, 3, 4),
        default=None,
        help="Staged language subset (1=basics … 4=modules; omit for full language)",
    )


def _host_from_args(args: argparse.Namespace, *, program_args: list[str] | None = None) -> Host:
    return Host(
        args=list(program_args or []),
        require_std=_require_std_from_args(args),
        language_level=getattr(args, "level", None),
    )
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.text import Text
except ImportError:
    Console = None
    Panel = None
    Text = None


def _resolve_run_runtime(runtime: str) -> str:
    from echo.runtime.native import resolve_runtime

    return resolve_runtime(runtime)


def run_source(
    source: str,
    filename: str = "<input>",
    *,
    plain: bool = True,
    host: Host | None = None,
    runtime: str = "python",
) -> int:
    host = host or Host()
    resolved = _resolve_run_runtime(runtime)
    if resolved == "native":
        code = _run_native_source(source, filename, plain=plain, host=host, strict=(runtime == "native"))
        if code is not None:
            return code
        # auto: unsupported native surface → python fallback
    interpreter = Interpreter(host=host)
    try:
        tokens = Lexer().tokenize(source, filename=filename)
        program = Parser(tokens).parse()
        SemanticAnalyzer(language_level=host.language_level).analyze(
            program,
            scope=SemanticAnalyzer.prelude_scope(program.location, host),
        )
        interpreter.execute(program)
        return 0
    except EchoExit as exc:
        return exc.code
    except EchoError as exc:
        _print_error(exc, source, plain)
        _print_stack(interpreter, plain)
        _print_watched(interpreter, plain)
        return 1


def _run_native_source(
    source: str,
    filename: str,
    *,
    plain: bool,
    host: Host,
    strict: bool = True,
) -> int | None:
    """Run on native VM. Returns exit code, or None when auto should fall back to python."""
    from echo.runtime.compiler import NativeCompileError
    from echo.runtime.native import NativeRuntimeUnavailable, run_native_source

    try:
        code, _output = run_native_source(source, filename, host=host, capture=False)
        return code
    except (NativeRuntimeUnavailable, NativeCompileError) as exc:
        if not strict:
            return None
        _print_error(exc, source, plain)
        return 1
    except EchoError as exc:
        # Runtime/parse/semantic errors already happened on native (host I/O
        # included). Re-running on python would duplicate side effects.
        _print_error(exc, source, plain)
        return 1


def _resolve_user_path(source_path: str, plain: bool) -> Path | None:
    try:
        return resolve_filesystem_path(Path(source_path).expanduser())
    except (OSError, RuntimeError):
        # Symlink cycles: Linux may raise RuntimeError; Darwin raises OSError.
        _print_plain_error("Error", f"cannot resolve source path: {source_path}", plain)
        return None


def _open_source_file(source_path: str, plain: bool) -> tuple[Path, str] | None:
    file_path = _resolve_user_path(source_path, plain)
    if file_path is None:
        return None
    if not file_path.exists() or not file_path.is_file():
        _print_plain_error("Error", f"source file not found: {file_path}", plain)
        return None
    try:
        return file_path, file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        _print_plain_error("Error", f"source file is not valid UTF-8: {file_path}", plain)
        return None
    except OSError:
        _print_plain_error("Error", f"cannot read source file: {file_path}", plain)
        return None


def check_file(source_path: str, plain: bool = False, host: Host | None = None) -> int:
    host = host or Host()
    opened = _open_source_file(source_path, plain)
    if opened is None:
        return 1
    file_path, source = opened
    try:
        tokens = Lexer().tokenize(source, filename=str(file_path))
        program = Parser(tokens).parse()
        if _has_imports(program):
            ModuleLoader().check(file_path, host=host)
        else:
            SemanticAnalyzer(language_level=host.language_level).analyze(
                program,
                scope=SemanticAnalyzer.prelude_scope(program.location, host),
            )
        return 0
    except EchoError as exc:
        _print_error(exc, _error_source(exc, source), plain)
        return 1


def run_file(
    source_path: str,
    plain: bool = False,
    host: Host | None = None,
    *,
    runtime: str = "python",
) -> int:
    host = host or Host()
    opened = _open_source_file(source_path, plain)
    if opened is None:
        return 1
    file_path, source = opened
    resolved = _resolve_run_runtime(runtime)
    strict = runtime == "native"
    if resolved == "native":
        try:
            tokens = Lexer().tokenize(source, filename=str(file_path))
            program = Parser(tokens).parse()
        except EchoError as exc:
            _print_error(exc, _error_source(exc, source), plain)
            return 1
        # Under auto, import graphs stay on the Python walker until linker parity
        # matches diamond/shared-init semantics. Explicit --runtime native still runs them.
        use_native = strict or not _has_imports(program)
        if use_native and _has_imports(program):
            from echo.runtime.compiler import NativeCompileError
            from echo.runtime.native import NativeRuntimeUnavailable, run_native_path

            try:
                code, _output = run_native_path(file_path, host=host, capture=False)
                return int(code)
            except (NativeRuntimeUnavailable, NativeCompileError) as exc:
                if strict:
                    _print_error(exc, _error_source(exc, source), plain)
                    return 1
                # auto: unsupported native surface → python walker
            except EchoError as exc:
                _print_error(exc, _error_source(exc, source), plain)
                return 1
        elif use_native:
            code = _run_native_source(
                source, str(file_path), plain=plain, host=host, strict=strict
            )
            if code is not None:
                return code
            if strict:
                return 1
            # auto: fall through to python
    interpreter = Interpreter(host=host)
    try:
        tokens = Lexer().tokenize(source, filename=str(file_path))
        program = Parser(tokens).parse()
        if _has_imports(program):
            ModuleLoader().load(file_path, host=host, interpreter=interpreter)
        else:
            SemanticAnalyzer(language_level=host.language_level).analyze(
                program,
                scope=SemanticAnalyzer.prelude_scope(program.location, host),
            )
            interpreter.execute(program)
        return 0
    except EchoExit as exc:
        return exc.code
    except EchoError as exc:
        _print_error(exc, _error_source(exc, source), plain)
        _print_stack(interpreter, plain)
        _print_watched(interpreter, plain)
        return 1


def _has_imports(program: Program) -> bool:
    return any(isinstance(statement, ImportDeclaration) for statement in program.statements)


def _error_source(error: EchoError, fallback: str) -> str:
    if error.location is None or error.location.filename is None:
        return fallback
    origin = Path(error.location.filename)
    if not origin.is_file():
        return fallback
    try:
        return origin.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return fallback


def _category(error: EchoError) -> str:
    if isinstance(error, LexError):
        return "Syntax Error"
    if isinstance(error, ParseError):
        return "Syntax Error"
    if isinstance(error, SemanticError):
        return "Semantic Error"
    if isinstance(error, EchoNameError):
        return "Name Error"
    if isinstance(error, EchoTypeError):
        return "Type Error"
    if isinstance(error, ArgumentError):
        return "Argument Error"
    if isinstance(error, EchoIndexError):
        return "Index Error"
    if isinstance(error, MutationError):
        return "Mutation Error"
    if isinstance(error, (ModuleResolveError, ModuleGraphError, ModuleLoadError)):
        return "Module Error"
    return "Execution Error"


def _print_error(error: EchoError, source: str, plain: bool) -> None:
    help_text = error.help_text
    error.help_text = None
    message = format_diagnostic(error, source)
    error.help_text = help_text
    title = _category(error)
    _print_plain_error(title, message, plain)
    if help_text:
        _print_plain_error("Hint", help_text, plain)


def _print_watched(interpreter: Interpreter, plain: bool) -> None:
    snapshot = interpreter.watched_snapshot()
    if not snapshot:
        return
    lines = ["Watched:"]
    for name, rendered in snapshot:
        lines.append(f"  {name} = {rendered}")
    _print_plain_error("Watch", "\n".join(lines), plain)


def _print_stack(interpreter: Interpreter, plain: bool) -> None:
    snapshot = interpreter.stack_snapshot()
    if not snapshot:
        return
    lines: list[str] = []
    index = 0
    while index < len(snapshot):
        frame = snapshot[index]
        run = 1
        while index + run < len(snapshot) and snapshot[index + run] == frame:
            run += 1
        lines.append(f"  {frame}")
        if run > 1:
            lines.append(f"  ... {run - 1} more identical frames")
            index += run
            continue
        index += 1
    _print_plain_error("Stack", "\n".join(lines), plain)


def _print_plain_error(title: str, message: str, plain: bool) -> None:
    if not plain and Console is not None and Panel is not None:
        try:
            # Text(): source snippets like `xs[i]` must not be read as Rich markup.
            Console().print(Panel(Text(message), title=title, border_style="red", expand=False))
            return
        except UnicodeEncodeError:
            # Same surrogate-escape names that crash say() can appear in diagnostics.
            pass
    echo_print(f"{title}: {message}")


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw[:1] == ["check"]:
        return _main_check(raw[1:])
    if raw[:1] == ["test"]:
        return _main_test(raw[1:])
    if raw[:1] == ["fmt"]:
        return _main_fmt(raw[1:])
    if raw[:1] == ["lint"]:
        return _main_lint(raw[1:])
    if raw[:1] == ["builtins"]:
        return _main_builtins(raw[1:])
    if raw[:1] == ["std"]:
        return _main_std(raw[1:])
    if raw[:1] == ["lsp"]:
        return _main_lsp(raw[1:])
    if raw[:1] == ["ide"]:
        return _main_ide(raw[1:])
    if raw[:1] == ["new"]:
        return _main_new(raw[1:])
    parser = argparse.ArgumentParser(
        description="Run an Echo source file",
        epilog=(
            "Subcommands: check, test, fmt, lint, builtins, std, lsp, ide, new.\n"
            "Use 'elang <subcommand> -h' for details. "
            "'elang --version' prints the interpreter version."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("source", nargs="?", help="Path to .echo source file")
    parser.add_argument("--plain", action="store_true", help="Disable Rich styling and use plain text output")
    parser.add_argument(
        "--runtime",
        choices=("auto", "python", "native"),
        default="auto",
        help=(
            "Execution engine: auto (CLI default) prefers native when echo_vm is installed "
            "(single-file; import graphs and gaps fall back to python); "
            "native is strict; python forces the tree-walker"
        ),
    )
    _add_prelude_policy_args(parser)
    _add_level_arg(parser)
    parser.add_argument(
        "-V",
        "--version",
        action="store_true",
        help="Print the Echo version and exit",
    )
    if "--" in raw:
        split_at = raw.index("--")
        interpreter_argv, program_args = raw[:split_at], raw[split_at + 1 :]
        args, unknown = parser.parse_known_args(interpreter_argv)
        if unknown:
            parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    else:
        args, program_args = parser.parse_known_args(raw)

    if args.version:
        print(f"Echo {__version__}")
        return 0
    host = _host_from_args(args, program_args=program_args)
    if not args.source:
        if args.runtime == "native":
            _print_plain_error(
                "Error",
                "native runtime REPL is not supported yet; pass a file or use --runtime python",
                args.plain,
            )
            return 1
        # auto / python → tree-walker REPL
        return run_repl(plain=args.plain, host=host)
    return run_file(args.source, plain=args.plain, host=host, runtime=args.runtime)


def run_repl(*, plain: bool = True, host: Host | None = None) -> int:
    host = host or Host()
    interpreter = Interpreter(host=host)
    env = Environment()
    session_scope = SemanticAnalyzer.prelude_scope(SourceLocation(1, 1, "<repl>"), host)
    try:
        loader = ModuleLoader()
    except EchoError as exc:
        # ModuleResolver resolves ECHO_STD_ROOT at construction. A symlink
        # cycle used to leak RuntimeError before the prompt was shown.
        _print_error(exc, "", plain)
        return 1
    print(f"Echo {__version__}")
    buffer: list[str] = []
    while True:
        prompt = "echo> " if not buffer else "... "
        try:
            line = input(prompt)
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            buffer.clear()
            continue
        if not buffer and not line.strip():
            continue
        buffer.append(line)
        source = "\n".join(buffer)
        if _repl_source_incomplete(source):
            continue
        buffer.clear()
        try:
            session_scope = _run_repl_snippet(source, interpreter, env, session_scope, loader)
        except EchoExit as exc:
            return exc.code
        except EchoError as exc:
            _print_error(exc, source, plain)
            _print_stack(interpreter, plain)
            _print_watched(interpreter, plain)
        except KeyboardInterrupt:
            print()
        except Exception:
            _print_plain_error("Execution Error", "unexpected error", plain)


def _run_repl_snippet(
    source: str,
    interpreter: Interpreter,
    env: Environment,
    session_scope: Scope,
    loader: ModuleLoader,
) -> Scope:
    from echo.errors import ParseError
    from echo.frontend.ast.nodes import ExpressionStatement
    from echo.runtime.values import echo_print, stringify

    tokens = Lexer().tokenize(source, filename="<repl>")
    try:
        program = Parser(tokens).parse()
    except ParseError as exc:
        # Bare expressions at the prompt: allow omitting the trailing ';'.
        if (
            "Expected ;" in exc.message
            and not source.rstrip().endswith(";")
            and "\n" not in source.rstrip()
        ):
            tokens = Lexer().tokenize(source.rstrip() + ";", filename="<repl>")
            program = Parser(tokens).parse()
        else:
            raise
    snippet_scope = session_scope.copy()
    dependencies = _repl_import_dependencies(program, loader, interpreter.host)
    SemanticAnalyzer(language_level=interpreter.host.language_level).analyze(
        program, dependencies=dependencies, scope=snippet_scope
    )
    _repl_bind_imports(program, loader, env, interpreter.host)
    if len(program.statements) == 1 and isinstance(program.statements[0], ExpressionStatement):
        value = interpreter.evaluate(program.statements[0].expression, env)
        if value is not None:
            echo_print(stringify(value))
    else:
        interpreter.execute(program, env)
    return snippet_scope


def _repl_import_dependencies(
    program: Program,
    loader: ModuleLoader,
    host: Host,
) -> dict[str, ModuleSymbols]:
    if not _has_imports(program):
        return {}
    importer = Path.cwd() / "<repl>"
    dependencies: dict[str, ModuleSymbols] = {}
    for statement in program.statements:
        if not isinstance(statement, ImportDeclaration) or statement.module in dependencies:
            continue
        path = loader.resolver.resolve(importer, statement.module)
        module = loader.check(path, host=host)
        dependencies[statement.module] = SemanticAnalyzer().collect_symbols(module.ast)
    return dependencies

def _repl_bind_imports(program: Program, loader: ModuleLoader, env: Environment, host: Host) -> None:
    if not _has_imports(program):
        return
    importer = Path.cwd() / "<repl>"
    loaded: dict[str, Module] = {}
    for statement in program.statements:
        if not isinstance(statement, ImportDeclaration):
            continue
        if statement.module not in loaded:
            path = loader.resolver.resolve(importer, statement.module)
            loaded[statement.module] = loader.load(path, host=host)
        dependency = loaded[statement.module]
        if statement.name in dependency.class_exports:
            record = (
                dependency.env.resolve_class(statement.name) if dependency.env is not None else None
            )
            if record is not None:
                env.define_class(statement.name, record)
            continue
        value = _repl_export_value(dependency, statement.name)
        if isinstance(value, EchoFunction):
            env.define_function(statement.name, value)
        module_env = dependency.env
        is_const = bool(module_env.const.get(statement.name, False)) if module_env is not None else False
        env.define(statement.name, value, mutable=False, const=is_const)


def _repl_export_value(module: Module, name: str) -> object:
    module_env = module.env
    if module_env is None:
        raise ModuleLoadError(
            f"module '{module.path.name}' is not fully initialized",
            code="E3005",
        )
    if name in module_env.values:
        return module_env.values[name]
    function = module_env.functions.get(name)
    if function is not None:
        return function
    raise ModuleLoadError(
        f"module '{module.path.name}' has no export '{name}'",
        code="E3005",
    )


def _repl_source_incomplete(source: str) -> bool:
    try:
        tokens = Lexer().tokenize(source, filename="<repl>")
    except LexError as exc:
        return "closing \"\"\"" in exc.message or "closing '''" in exc.message
    except EchoError:
        return False
    braces = 0
    parens = 0
    brackets = 0
    for token in tokens:
        if token.type is TokenType.COMMENT:
            continue
        if token.type is TokenType.LEFT_BRACE:
            braces += 1
        elif token.type is TokenType.RIGHT_BRACE:
            braces -= 1
            if braces < 0:
                return False
        elif token.type is TokenType.LEFT_PAREN:
            parens += 1
        elif token.type is TokenType.RIGHT_PAREN:
            parens -= 1
            if parens < 0:
                return False
        elif token.type is TokenType.LEFT_BRACKET:
            brackets += 1
        elif token.type is TokenType.RIGHT_BRACKET:
            brackets -= 1
            if brackets < 0:
                return False
    return braces > 0 or parens > 0 or brackets > 0


def _main_check(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="elang check",
        description=(
            "Analyze Echo source files without running them. "
            "Reports parse and static semantic errors, including literal type errors, "
            "unknown methods, field names, constant division by zero, and constant indexes."
        ),
    )
    parser.add_argument("paths", nargs="*", help="Files or directories of .echo sources")
    parser.add_argument("--plain", action="store_true", help="Disable Rich styling and use plain text output")
    _add_prelude_policy_args(parser)
    _add_level_arg(parser)
    args = parser.parse_args(argv)
    if not args.paths:
        parser.print_help()
        return 2
    host = _host_from_args(args)
    status = 0
    for raw_path in args.paths:
        collected = _collect_echo_files(raw_path, args.plain)
        if isinstance(collected, int):
            return collected
        for file_path in collected:
            code = check_file(str(file_path), plain=args.plain, host=host)
            if code != 0:
                status = code
    return status


def _main_builtins(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="elang builtins",
        description="List Echo prelude builtin names",
    )
    parser.add_argument(
        "--count",
        action="store_true",
        help="Print only the number of builtins",
    )
    _add_prelude_policy_args(parser)
    args = parser.parse_args(argv)
    from echo.runtime.builtins import prelude_builtin_names

    names = sorted(prelude_builtin_names(require_std=_require_std_from_args(args)))
    if args.count:
        print(len(names))
        return 0
    for name in names:
        print(name)
    return 0


def _main_std(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="elang std",
        description="List install-tree std/… modules (pairs with echo builtins)",
    )
    parser.add_argument(
        "--count",
        action="store_true",
        help="Print only the number of std modules",
    )
    parser.add_argument(
        "--exports",
        action="store_true",
        help="Also list each module's export names",
    )
    parser.add_argument(
        "--path",
        action="store_true",
        help="Print the resolved std root directory and exit",
    )
    args = parser.parse_args(argv)
    from echo.std import list_std_inventory, list_std_modules, resolve_std_root

    try:
        if args.path:
            print(resolve_std_root())
            return 0
        if args.count:
            print(len(list_std_modules()))
            return 0
        if args.exports:
            for specifier, _path, exports in list_std_inventory():
                print(specifier)
                for name in exports:
                    print(f"  {name}")
            return 0
        for specifier in list_std_modules():
            print(specifier)
        return 0
    except OSError as exc:
        print(f"Error: {exc}")
        return 1


def _main_lsp(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="elang lsp",
        description="Thin Echo language server over stdio (diagnostics + builtin hover)",
    )
    _add_prelude_policy_args(parser)
    _add_level_arg(parser)
    args = parser.parse_args(argv)
    from echo.lsp.server import run_stdio

    return run_stdio(host=_host_from_args(args))


def _main_new(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="elang new",
        description="Create a new Echo project (main.echo, main_test.echo, README)",
    )
    parser.add_argument(
        "path",
        help="Directory to create (must not exist, or must be empty)",
    )
    args = parser.parse_args(argv)
    from echo.cli.scaffold import scaffold_project

    target = Path(args.path).expanduser()
    try:
        created = scaffold_project(target)
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    except OSError as exc:
        print(f"Error: {exc}")
        return 1
    print(f"Created Echo project in {target.resolve()}")
    for path in created:
        print(f"  {path.relative_to(target)}")
    print("Next: elang main.echo   or   elang test .")
    return 0


def _main_ide(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="elang ide",
        description="Open the Echo desktop editor (edit, Run, output)",
    )
    parser.add_argument(
        "source",
        nargs="?",
        help="Optional .echo file or folder to open",
    )
    args = parser.parse_args(argv)
    try:
        from echo.ide.app import launch
    except ImportError as exc:
        print(
            "elang ide requires Tkinter, which is not available in this Python.\n"
            "On Homebrew: brew install python-tk@3.13   (match your Python version)\n"
            "Or use the python.org / macOS installer build, which includes Tk."
        )
        print(f"({exc})")
        return 1
    return launch(args.source)


def format_file(
    source_path: str,
    *,
    check: bool = False,
    diff: bool = False,
    plain: bool = False,
) -> int:
    opened = _open_source_file(source_path, plain)
    if opened is None:
        return 1
    file_path, source = opened
    try:
        formatted = format_source(source, filename=str(file_path))
    except EchoError as exc:
        _print_error(exc, _error_source(exc, source), plain)
        return 1
    if formatted == source:
        return 0
    if check:
        print(file_path)
        return 1
    if diff:
        import difflib

        label = str(file_path)
        for line in difflib.unified_diff(
            source.splitlines(keepends=True),
            formatted.splitlines(keepends=True),
            fromfile=f"a/{label}",
            tofile=f"b/{label}",
        ):
            print(line, end="")
        return 1
    file_path.write_text(formatted, encoding="utf-8")
    return 0


def _collect_echo_files(source_path: str, plain: bool) -> list[Path] | int:
    path = _resolve_user_path(source_path, plain)
    if path is None:
        return 1
    if path.is_file():
        return [path]
    if path.is_dir():
        return sorted(item for item in path.rglob("*.echo") if item.is_file())
    _print_plain_error("Error", f"source file not found: {path}", plain)
    return 1


def _main_fmt(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="elang fmt", description="Format Echo source files")
    parser.add_argument("paths", nargs="*", help="Files or directories of .echo sources")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if any file would change (print paths; do not write)",
    )
    mode.add_argument(
        "--diff",
        action="store_true",
        help="Print a unified diff of formatting changes; exit 1 if dirty (do not write)",
    )
    mode.add_argument(
        "--write",
        action="store_true",
        help="Rewrite files in place (default when neither --check nor --diff is set)",
    )
    parser.add_argument("--plain", action="store_true", help="Disable Rich styling and use plain text output")
    args = parser.parse_args(argv)
    if not args.paths:
        parser.print_help()
        return 2
    status = 0
    for raw_path in args.paths:
        collected = _collect_echo_files(raw_path, args.plain)
        if isinstance(collected, int):
            return collected
        for file_path in collected:
            code = format_file(
                str(file_path),
                check=args.check,
                diff=args.diff,
                plain=args.plain,
            )
            if code != 0:
                status = code
    return status


def lint_file(source_path: str, *, plain: bool = False) -> tuple[int, list[LintFinding]]:
    opened = _open_source_file(source_path, plain)
    if opened is None:
        return 1, []
    file_path, source = opened
    try:
        findings = lint_source(source, filename=str(file_path))
    except EchoError as exc:
        _print_error(exc, _error_source(exc, source), plain)
        return 1, []
    return (1 if findings else 0), findings


def _main_lint(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="elang lint", description="Lint Echo source files for style and convention")
    parser.add_argument("paths", nargs="*", help="Files or directories of .echo sources")
    parser.add_argument("--plain", action="store_true", help="Disable Rich styling and use plain text output")
    args = parser.parse_args(argv)
    if not args.paths:
        parser.print_help()
        return 2
    status = 0
    for raw_path in args.paths:
        collected = _collect_echo_files(raw_path, args.plain)
        if isinstance(collected, int):
            return collected
        for file_path in collected:
            code, findings = lint_file(str(file_path), plain=args.plain)
            for finding in findings:
                print(finding.format())
            if code != 0:
                status = code
    return status


def _main_test(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="elang test", description="Run Echo tests")
    parser.add_argument("paths", nargs="*", help="Test files or directories of *_test.echo files")
    parser.add_argument(
        "-run",
        "--run",
        metavar="PATTERN",
        dest="run",
        help="Run only testXxx units whose names match glob PATTERN (e.g. testAdd or *Add*)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Write a machine-readable JSON report to stdout instead of the human summary",
    )
    parser.add_argument("--plain", action="store_true", help="Disable Rich styling and use plain text output")
    args = parser.parse_args(argv)
    if not args.paths:
        parser.print_help()
        return 2
    from echo.cli.test_runner import print_json_report, print_summary, run_tests

    code, results = run_tests(args.paths, plain=args.plain, run=args.run, json_output=args.json)
    if args.json:
        if not results and code != 0:
            return code
        print_json_report(results)
        return code
    if not results and code != 0:
        return code
    print_summary(results)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
