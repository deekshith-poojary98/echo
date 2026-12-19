from __future__ import annotations

import builtins
import contextlib
from dataclasses import dataclass
import html
import importlib.util
import io
import json
from pathlib import Path
import re
import time

import pytest

from echo.errors import EchoError, EchoExit
from echo.frontend.ast.nodes import ImportDeclaration
from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.modules.loader import ModuleLoader
from echo.runtime.host import Host
from echo.runtime.interpreter import Interpreter
from echo.semantics.analyzer import SemanticAnalyzer

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
BUILD_SCRIPT = REPO_ROOT / "tools" / "build_classic_docs.py"

FENCE_OPEN_RE = re.compile(r"^([ \t]*)(`{3,})([^\n`]*)$")
H2_RE = re.compile(r"^##\s+")
OUTPUT_LABEL_RE = re.compile(
    r"^(?:#{2,5}\s*Output\b|\*\*Output:?\*\*|Expected output:?|Output:?)\s*$",
    re.I,
)
WATCH_LOC_RE = re.compile(r"(\bWATCH: [^\n]*? at )[^\n]+:(?:\d+|<line>):(?:\d+|<col>)$", re.M)
HREF_OR_SRC_RE = re.compile(r'\b(?:href|src)="([^"]+)"')
HTML_ID_RE = re.compile(r'\bid="([^"]+)"')


def _load_build_module():
    spec = importlib.util.spec_from_file_location("build_classic_docs", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class EchoDocBlock:
    rel_source: str
    line: int
    section_index: int
    code: str
    meta: tuple[str, ...]
    expected_output: str | None

    @property
    def label(self) -> str:
        return f"{self.rel_source}:{self.line}"

    @property
    def is_skip(self) -> bool:
        return "skip" in self.meta

    @property
    def is_check_only(self) -> bool:
        return "check" in self.meta

    @property
    def expected_error(self) -> str | None:
        for token in self.meta:
            if token.startswith("error="):
                return token.split("=", 1)[1]
            if token == "error":
                return "error"
        return None

    @property
    def file_name(self) -> str | None:
        for token in self.meta:
            if token.startswith("file="):
                return token.split("=", 1)[1]
        return None


def extract_echo_blocks(md_path: Path) -> list[EchoDocBlock]:
    rel_source = md_path.relative_to(REPO_ROOT).as_posix()
    lines = md_path.read_text(encoding="utf-8").splitlines()
    blocks: list[EchoDocBlock] = []
    section_index = 0
    idx = 0

    while idx < len(lines):
        line = lines[idx]
        if H2_RE.match(line):
            section_index += 1
            idx += 1
            continue

        open_match = FENCE_OPEN_RE.match(line)
        if not open_match:
            idx += 1
            continue

        ticks = open_match.group(2)
        info = open_match.group(3).strip()
        start_line = idx + 1
        idx += 1
        body_lines: list[str] = []
        close_re = re.compile(rf"^[ \t]*`{{{len(ticks)},}}[ \t]*$")
        while idx < len(lines) and not close_re.match(lines[idx]):
            body_lines.append(lines[idx])
            idx += 1
        if idx < len(lines):
            idx += 1  # consume closing fence

        parts = info.split()
        if not parts or parts[0] != "echo":
            continue

        meta = tuple(parts[1:])
        code = "\n".join(body_lines) + "\n"

        # Check for an immediately paired ```text output block (only after an
        # explicit Output heading/label or directly adjacent with blank lines).
        expected_output: str | None = None
        probe = idx
        saw_output_label = False
        crossed_boundary = False
        while probe < len(lines):
            stripped = lines[probe].strip()
            if not stripped:
                probe += 1
                continue
            if OUTPUT_LABEL_RE.match(stripped):
                saw_output_label = True
                probe += 1
                continue
            if stripped.startswith(("<details", "</details", "<summary")):
                crossed_boundary = True
            break

        if not crossed_boundary and probe < len(lines):
            next_fence = FENCE_OPEN_RE.match(lines[probe])
            if next_fence and next_fence.group(3).strip() == "text" and saw_output_label:
                out_ticks = next_fence.group(2)
                out_close_re = re.compile(rf"^[ \t]*`{{{len(out_ticks)},}}[ \t]*$")
                probe += 1
                out_lines: list[str] = []
                while probe < len(lines) and not out_close_re.match(lines[probe]):
                    out_lines.append(lines[probe])
                    probe += 1
                expected_output = "\n".join(out_lines)

        blocks.append(
            EchoDocBlock(
                rel_source=rel_source,
                line=start_line,
                section_index=section_index,
                code=code,
                meta=meta,
                expected_output=expected_output,
            )
        )

    return blocks


def collect_all_doc_markdown_files() -> list[Path]:
    build_mod = _load_build_module()
    paths = [REPO_ROOT / "README.md"]
    for slug in build_mod.iter_slugs():
        paths.append(DOCS_DIR / f"{slug}.md")
    return paths


def _normalize_output(text: str) -> str:
    normalized = text.replace("\r\n", "\n").rstrip("\n")
    return WATCH_LOC_RE.sub(r"\1<loc>", normalized)


def _check_static_only(target_path: Path, code: str, host: Host) -> None:
    tokens = Lexer().tokenize(code, filename=str(target_path))
    program = Parser(tokens).parse()
    if any(isinstance(stmt, ImportDeclaration) for stmt in program.statements):
        ModuleLoader().check(target_path, host=host)
    else:
        SemanticAnalyzer(language_level=host.language_level).analyze(
            program,
            scope=SemanticAnalyzer.prelude_scope(program.location, host),
        )


def _execute_doc_block(target_path: Path, code: str, host: Host) -> int:
    interpreter = Interpreter(host=host)
    tokens = Lexer().tokenize(code, filename=str(target_path))
    program = Parser(tokens).parse()
    try:
        if any(isinstance(stmt, ImportDeclaration) for stmt in program.statements):
            ModuleLoader().load(target_path, host=host, interpreter=interpreter)
        else:
            SemanticAnalyzer(language_level=host.language_level).analyze(
                program,
                scope=SemanticAnalyzer.prelude_scope(program.location, host),
            )
            interpreter.execute(program)
        return 0
    except EchoExit as exc:
        return exc.code


def test_all_published_docs_echo_examples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)

    def _no_interactive_stdin(_prompt: str = "") -> str:
        raise EOFError("interactive stdin is disabled in docs CI")

    monkeypatch.setattr(builtins, "input", _no_interactive_stdin)

    md_files = collect_all_doc_markdown_files()
    assert len(md_files) >= 80

    checked_count = 0
    executed_count = 0
    error_verified_count = 0
    output_verified_count = 0
    failures: list[str] = []

    for file_idx, md_path in enumerate(md_files):
        blocks = extract_echo_blocks(md_path)
        for block_idx, block in enumerate(blocks):
            section_dir = tmp_path / f"doc_{file_idx}_sec_{block.section_index}"
            section_dir.mkdir(parents=True, exist_ok=True)

            target_path = (
                section_dir / block.file_name
                if block.file_name
                else section_dir / f"snippet_{block_idx}.echo"
            )
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if block.file_name or not block.is_skip or block.expected_error:
                target_path.write_text(block.code, encoding="utf-8")

            if block.is_skip and not block.expected_error:
                continue

            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            host = Host(
                cwd=section_dir,
                allow_files=True,
                allow_http=False,
                allow_run=False,
                require_std=True,
            )

            expected_err = block.expected_error
            if expected_err is not None:
                try:
                    with (
                        contextlib.redirect_stdout(stdout_buf),
                        contextlib.redirect_stderr(stderr_buf),
                    ):
                        _execute_doc_block(target_path, block.code, host)
                except EchoError as exc:
                    if expected_err != "error" and exc.code != expected_err:
                        failures.append(
                            f"{block.label}: expected {expected_err}, got {exc.code} ({exc.message})"
                        )
                    else:
                        error_verified_count += 1
                except Exception as exc:  # pragma: no cover - defensive
                    failures.append(f"{block.label}: unexpected Python exception {exc!r}")
                else:
                    failures.append(
                        f"{block.label}: expected error {expected_err}, but block succeeded"
                    )
                continue

            if block.is_check_only:
                try:
                    _check_static_only(target_path, block.code, host)
                    checked_count += 1
                except EchoError as exc:
                    failures.append(
                        f"{block.label}: static check failed with {exc.code}: {exc.message}"
                    )
                continue

            try:
                with (
                    contextlib.redirect_stdout(stdout_buf),
                    contextlib.redirect_stderr(stderr_buf),
                ):
                    exit_code = _execute_doc_block(target_path, block.code, host)
            except EchoError as exc:
                failures.append(f"{block.label}: failed with {exc.code}: {exc.message}")
                continue
            except Exception as exc:  # pragma: no cover - defensive
                failures.append(f"{block.label}: unexpected Python exception {exc!r}")
                continue

            if exit_code != 0:
                failures.append(f"{block.label}: non-zero exit code {exit_code}")
                continue

            executed_count += 1
            if block.expected_output is not None and "..." not in block.expected_output:
                actual = _normalize_output(stdout_buf.getvalue())
                expected = _normalize_output(block.expected_output)
                if actual != expected:
                    failures.append(
                        f"{block.label}: stdout mismatch\n"
                        f"  expected: {expected!r}\n"
                        f"  actual:   {actual!r}"
                    )
                else:
                    output_verified_count += 1

    assert not failures, "Docs Echo example failures:\n" + "\n".join(failures)
    assert executed_count >= 250
    assert error_verified_count >= 25
    assert checked_count >= 10
    assert output_verified_count >= 20


def test_newline_bracket_and_paren_continuation_hints() -> None:
    # Issue #150: a line starting with '[' or '(' continues the previous expression;
    # ensure both parse and semantic failures include an actionable semicolon hint.
    host = Host()

    src_bracket = "xs: list = [10, 20]\n[a, b] = xs\n"
    with pytest.raises(EchoError) as bracket_exc:
        tokens = Lexer().tokenize(src_bracket, filename="sample.echo")
        Parser(tokens).parse()
    assert bracket_exc.value.code == "E0001"
    assert bracket_exc.value.help_text is not None
    assert "';'" in bracket_exc.value.help_text

    src_paren = "x: int = 1\n(x)\n"
    with pytest.raises(EchoError) as paren_exc:
        tokens = Lexer().tokenize(src_paren, filename="sample.echo")
        program = Parser(tokens).parse()
        SemanticAnalyzer().analyze(
            program,
            scope=SemanticAnalyzer.prelude_scope(program.location, host),
        )
    assert paren_exc.value.code == "E1002"
    assert paren_exc.value.help_text is not None
    assert "';'" in paren_exc.value.help_text


def test_classic_docs_site_build_and_link_integrity(tmp_path: Path) -> None:
    build_mod = _load_build_module()
    base = "/echo/"
    out_dir = tmp_path / "_site"
    build_mod.build(out_dir, base)

    # Core pages & assets exist.
    for rel in (
        "index.html",
        "404.html",
        "playground.html",
        "search-index.json",
        "echo-ide.svg",
        "getting-started/ide.html",
        "fonts/source-sans-3.woff2",
        "fonts/source-serif-4.woff2",
        "fonts/source-code-pro.woff2",
    ):
        assert (out_dir / rel).is_file(), f"missing built asset: {rel}"

    # Excluded internal / archive docs are not published.
    for forbidden in (
        "README.html",
        "archive",
        "project/priority.html",
        "project/profile-notes-x6.html",
        "project/think-aloud-lessons-1-4.html",
        "v0.2-roadmap.html",
    ):
        assert not (out_dir / forbidden).exists(), f"excluded doc leaked into site: {forbidden}"

    # Search index covers pages, library members, and E-codes.
    entries = json.loads((out_dir / "search-index.json").read_text(encoding="utf-8"))
    titles_and_codes = {e["t"] for e in entries}
    assert any("rangeList" in t for t in titles_and_codes)
    assert any("E2715" in t for t in titles_and_codes)

    # Collect HTML files & anchor IDs, verify no external Google Fonts, and validate all links.
    html_files = sorted(out_dir.rglob("*.html"))
    assert len(html_files) >= 80
    ids_by_file: dict[Path, set[str]] = {}
    for html_file in html_files:
        content = html_file.read_text(encoding="utf-8")
        assert "fonts.googleapis.com" not in content, f"Google Fonts link in {html_file}"
        assert "fonts.gstatic.com" not in content, f"Google Fonts asset in {html_file}"
        ids_by_file[html_file] = set(HTML_ID_RE.findall(content))

    style_css = (out_dir / "style.css").read_text(encoding="utf-8")
    assert "fonts.googleapis.com" not in style_css

    broken_links: list[str] = []
    for html_file in html_files:
        content = html_file.read_text(encoding="utf-8")
        rel_page = html_file.relative_to(out_dir).as_posix()
        for raw_target in HREF_OR_SRC_RE.findall(content):
            target = html.unescape(raw_target)
            if target.startswith(("http://", "https://", "mailto:", "javascript:", "data:")):
                continue
            path_part, frag = (target.split("#", 1) + [""])[:2]
            path_part = path_part.split("?", 1)[0]

            if not path_part:
                target_file = html_file
            elif path_part.startswith(base):
                sub = path_part[len(base) :]
                target_file = out_dir / (sub or "index.html")
                if target_file.is_dir():
                    target_file = target_file / "index.html"
            elif path_part.startswith("/"):
                broken_links.append(f"{rel_page}: unprefixed root link {target!r}")
                continue
            else:
                target_file = (html_file.parent / path_part).resolve()

            if not target_file.is_file():
                broken_links.append(f"{rel_page}: missing target {target!r}")
                continue

            if frag and target_file.suffix == ".html":
                if frag not in ids_by_file.get(target_file, set()):
                    broken_links.append(
                        f"{rel_page}: missing anchor #{frag} in "
                        f"{target_file.relative_to(out_dir).as_posix()}"
                    )

    assert not broken_links, "Broken internal links or anchors:\n" + "\n".join(broken_links)
