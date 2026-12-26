#!/usr/bin/env python3
"""Build Echo's static HTML documentation site from Markdown under docs/."""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

try:
    import markdown
    from markdown.extensions.fenced_code import FencedCodeExtension
    from markdown.extensions.tables import TableExtension
    from markdown.extensions.toc import TocExtension
except ImportError:
    sys.stderr.write(
        "Missing dependency: markdown\n"
        "Install with: python3 -m pip install markdown\n"
    )
    raise SystemExit(1)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
CLASSIC = DOCS / "classic"
PUBLIC = DOCS / "public"
ECHO_SRC = ROOT / "src" / "echo"
DEFAULT_OUT = DOCS / "_site"

BASE_DEFAULT = "/echo/"

# Sidebar item is either (label, slug) or ("subgroup", label, [(sublabel, subslug), ...]).
SidebarEntry = tuple[str, str] | tuple[str, str, list[tuple[str, str]]]

SIDEBAR: list[tuple[str, list[SidebarEntry]]] = [
    (
        "Start",
        [
            ("Install", "getting-started/installation"),
            ("Quick start", "getting-started/quick-start"),
            ("Echo IDE", "getting-started/ide"),
            ("Choose your path", "start/choose-your-path"),
            ("Language tour", "getting-started/tour"),
            ("Try in Playground", "playground"),
        ],
    ),
    (
        "Learn",
        [
            ("1. First program", "learn/first-program"),
            ("2. Values and variables", "learn/values-and-variables"),
            ("3. Making decisions", "learn/making-decisions"),
            ("4. Repeating things", "learn/repeating-things"),
            ("5. Functions", "learn/functions"),
            ("6. Lists and hashes", "learn/lists-and-hashes"),
            ("7. Strings", "learn/strings"),
            ("8. Modules", "learn/modules"),
            ("9. Classes", "learn/classes"),
            ("Practice: change / predict / fix", "practice/change-predict-fix"),
            ("Practice: small exercises", "practice/small-exercises"),
            ("Practice: mini projects", "practice/mini-projects"),
        ],
    ),
    (
        "Guides",
        [
            ("Syntax basics", "getting-started/syntax-basics"),
            ("Variables and types", "getting-started/variables-and-types"),
            ("Strings and interpolation", "getting-started/strings-and-interpolation"),
            ("Control flow", "getting-started/control-flow"),
            ("Functions", "getting-started/functions"),
            ("Scope, use, and watch", "core-concepts/scope-use-watch"),
            ("Lists", "core-concepts/lists"),
            ("Hashes", "core-concepts/hashes"),
            ("Type aliases", "core-concepts/type-aliases"),
            ("Classes and interfaces", "examples/classes-and-interfaces"),
            ("Modules", "getting-started/modules"),
            ("Examples: Hello world", "examples/hello-world"),
            ("Examples: Functions", "examples/functions-in-practice"),
            ("Examples: Lists", "examples/lists-in-practice"),
            ("Examples: Hashes", "examples/hash-usage"),
            ("Examples: Mini programs", "examples/mini-programs"),
            ("Examples: Algorithms", "examples/algorithms"),
        ],
    ),
    (
        "Language",
        [
            ("Language index", "reference/language-reference"),
            ("Language semantics", "language-semantics"),
            ("Module semantics", "module-semantics"),
            ("Operators", "reference/operators"),
            ("Loops", "reference/loops-reference"),
            ("Failure model", "failure-model"),
            ("CLI and execution", "reference/cli-and-execution-model"),
            ("Capability matrix", "language-capability-matrix"),
        ],
    ),
    (
        "Library",
        [
            ("Library index", "library/index"),
            ("Conventions", "library/conventions"),
            ("I/O", "library/io"),
            ("Conversion", "library/conversion"),
            ("Strings", "library/string"),
            ("Numbers", "library/math"),
            ("Lists", "library/list"),
            ("Hashes", "library/hash"),
            ("Files and OS", "library/fs-os"),
            ("HTTP and URL", "library/net"),
            ("Time", "library/time"),
            ("JSON and YAML", "library/data"),
            ("Regex", "library/re"),
            ("Testing", "library/testing"),
            ("Builtin inventory", "reference/builtin-inventory"),
            ("Std inventory", "reference/std-inventory"),
            (
                "subgroup",
                "std modules",
                [
                    ("std/base64", "library/std-base64"),
                    ("std/fs", "library/std-fs"),
                    ("std/http", "library/std-http"),
                    ("std/json", "library/std-json"),
                    ("std/math", "library/std-math"),
                    ("std/meta", "library/std-meta"),
                    ("std/os", "library/std-os"),
                    ("std/random", "library/std-random"),
                    ("std/re", "library/std-re"),
                    ("std/time", "library/std-time"),
                    ("std/url", "library/std-url"),
                    ("std/yaml", "library/std-yaml"),
                ],
            ),
        ],
    ),
    (
        "Diagnostics",
        [
            ("Error codes", "errors-diagnostics/errors-and-troubleshooting"),
            ("Common mistakes", "errors-diagnostics/common-mistakes"),
            ("Known limitations", "errors-diagnostics/known-limitations"),
        ],
    ),
    (
        "Project",
        [
            ("Roadmap", "project/roadmap"),
            ("Architecture", "architecture"),
            ("Module architecture", "module-architecture"),
            ("Bytecode VM", "project/bytecode-vm"),
            ("Native VM dev", "project/native-vm-dev"),
        ],
    ),
]

TOP_NAV = [
    ("Learn", "learn/first-program"),
    ("Language", "reference/language-reference"),
    ("Library", "library/index"),
    ("Diagnostics", "errors-diagnostics/errors-and-troubleshooting"),
    ("Playground", "playground"),
    ("GitHub", "https://github.com/deekshith-poojary98/echo"),
]

EXCLUDED_DIRS = frozenset({"_site", "classic", "public", "node_modules", "archive", ".vitepress"})
EXCLUDED_SLUGS = frozenset(
    {
        "README",
        "index",
        "playground",
        "project/priority",
        "project/profile-notes-x6",
        "project/think-aloud-lessons-1-4",
    }
)

HOST_DENIED_CALL_RE = re.compile(
    r"\b("
    r"readFile|readFileOr|writeFile|writeJson|copyFile|removeFile|removeTree|"
    r"mkdir|mkdirAll|listFiles|fileExists|isDir|cwd|"
    r"httpGet|httpGetOr|httpPost|httpPostOr|run|env|envOr|args"
    r")\s*\("
)
LOCAL_IMPORT_RE = re.compile(r'^\s*import\b[^\n]*?\bfrom\s+"(?!std/)[^"]+"', re.M)

FRONTMATTER_RE = re.compile(r"^---\n.*?\n---\n", re.DOTALL)
CONTAINER_RE = re.compile(r"::: *(\w+)(?: +([^\n]+))?\n(.*?):::", re.DOTALL)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
HREF_RE = re.compile(r'href="([^"]+)"')
SRC_RE = re.compile(r'src="([^"]+)"')
ECHO_META_FENCE_RE = re.compile(r"^([ \t>]*`{3,})echo[ \t]+([^\n`]+)$", re.M)
ECHO_META_HTML_RE = re.compile(
    r'<pre><code class="language-echo-meta-(\d+)">(.*?)</code></pre>',
    re.DOTALL,
)
ECHO_PLAIN_HTML_RE = re.compile(
    r'<pre><code class="language-echo">(.*?)</code></pre>',
    re.DOTALL,
)
HEADING_RE = re.compile(r"<(h[23])([^>]*)>(.*?)</\1>", re.DOTALL)
CUSTOM_ID_RE = re.compile(r"\s*\{#([A-Za-z0-9_:-]+)\}\s*$")
ID_ATTR_RE = re.compile(r'\bid="([^"]+)"')
FIRST_MEMBER_RE = re.compile(r"<code>([A-Za-z_][A-Za-z0-9_]*)")
ALSO_DOCS_RE = re.compile(r"<p>Also documents:(.*?)</p>", re.DOTALL)
CODE_NAME_RE = re.compile(r"<code>([A-Za-z_][A-Za-z0-9_]*)</code>")
API_FIELD_RE = re.compile(
    r"<p><strong>(Signature|Forms|Parameters|Returns|Aborts|Notes|Example|See also):</strong>\s*",
)
ERROR_CODE_RE = re.compile(r"\bE\d{4}\b")
TAG_STRIP_RE = re.compile(r"<[^>]+>")


def iter_sidebar_pages() -> list[tuple[str, str, str]]:
    """Return flat [(section, label, slug), ...] in sidebar order."""
    pages: list[tuple[str, str, str]] = []
    for section, items in SIDEBAR:
        for entry in items:
            if len(entry) == 2:
                label, slug = entry
                pages.append((section, label, slug))
            else:
                _, _sublabel, subitems = entry
                for sub_label, sub_slug in subitems:
                    pages.append((section, sub_label, sub_slug))
    return pages


def section_for_slug(slug: str) -> str:
    for section, _label, item_slug in iter_sidebar_pages():
        if item_slug == slug:
            return section
    return "Docs"


def strip_frontmatter(text: str) -> str:
    return FRONTMATTER_RE.sub("", text, count=1)


def convert_containers(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        kind = match.group(1).strip()
        title = (match.group(2) or kind.capitalize()).strip()
        body = match.group(3).strip()
        return f"> **{title}**\n>\n> " + body.replace("\n", "\n> ") + "\n"

    return CONTAINER_RE.sub(repl, text)


def page_href(slug: str, base: str) -> str:
    if slug in ("", "index"):
        return f"{base}index.html"
    return f"{base}{slug}.html"


def rewrite_md_link(target: str, base: str, current_slug: str) -> str:
    if target.startswith(("http://", "https://", "mailto:", "#")):
        return target
    if target.startswith("`") or target.endswith("`"):
        return target

    path, frag = (target.split("#", 1) + [""])[:2]
    fragment = f"#{frag}" if frag else ""
    query = ""
    if "?" in path:
        path, query = path.split("?", 1)
        query = "?" + query

    if path.startswith("/"):
        path = path.lstrip("/")
    elif path:
        current_dir = "" if "/" not in current_slug else current_slug.rsplit("/", 1)[0]
        parts = (f"{current_dir}/{path}" if current_dir else path).split("/")
        stack: list[str] = []
        for part in parts:
            if part in ("", "."):
                continue
            if part == "..":
                if stack:
                    stack.pop()
                continue
            stack.append(part)
        path = "/".join(stack)

    if not path:
        return fragment or "#"

    # Static assets such as /echo-ide.svg keep their extension.
    if re.search(r"\.(svg|png|jpg|jpeg|gif|webp|pdf)$", path, re.I):
        return f"{base}{path}" + query + fragment

    if path.endswith(".md"):
        path = path[: -len(".md")]
    if path.endswith(".html"):
        path = path[: -len(".html")]
    if path.endswith("/"):
        path = path.rstrip("/") + "/index"

    return page_href(path, base) + query + fragment


def rewrite_markdown_links(text: str, base: str, current_slug: str) -> str:
    # Avoid rewriting ![alt](src) differently from normal links when src is an image;
    # rewrite_md_link already preserves image extensions cleanly.
    def repl(match: re.Match[str]) -> str:
        label, target = match.group(1), match.group(2)
        return f"[{label}]({rewrite_md_link(target, base, current_slug)})"

    return MD_LINK_RE.sub(repl, text)


def preprocess_echo_fences(text: str) -> tuple[str, dict[int, str]]:
    meta_map: dict[int, str] = {}

    def repl(match: re.Match[str]) -> str:
        prefix, meta = match.group(1), match.group(2).strip()
        idx = len(meta_map)
        meta_map[idx] = meta
        return f"{prefix}echo-meta-{idx}"

    return ECHO_META_FENCE_RE.sub(repl, text), meta_map


def is_playground_unsafe(code_text: str) -> bool:
    raw = html.unescape(code_text)
    if HOST_DENIED_CALL_RE.search(raw):
        return True
    if LOCAL_IMPORT_RE.search(raw):
        return True
    return False


def restore_echo_fences(body: str, meta_map: dict[int, str]) -> str:
    def meta_repl(match: re.Match[str]) -> str:
        idx = int(match.group(1))
        inner = match.group(2)
        meta = meta_map.get(idx, "")
        tokens = meta.split()
        err_code = ""
        for tok in tokens:
            if tok.startswith("error="):
                err_code = tok.split("=", 1)[1]
            elif tok == "error":
                err_code = "error"
        escaped_meta = html.escape(meta)
        if err_code:
            label = (
                f"Deliberate error example ({html.escape(err_code)})"
                if err_code != "error"
                else "Deliberate error example"
            )
            return (
                f'<div class="code-example code-example-error" data-error="{html.escape(err_code)}">'
                f'<div class="code-example-badge">{label}</div>'
                f'<pre data-echo-meta="{escaped_meta}" data-no-run="1">'
                f'<code class="language-echo">{inner}</code></pre></div>'
            )
        return (
            f'<pre data-echo-meta="{escaped_meta}" data-no-run="1">'
            f'<code class="language-echo">{inner}</code></pre>'
        )

    body = ECHO_META_HTML_RE.sub(meta_repl, body)

    def plain_repl(match: re.Match[str]) -> str:
        inner = match.group(1)
        if is_playground_unsafe(inner):
            return f'<pre data-no-run="1"><code class="language-echo">{inner}</code></pre>'
        return match.group(0)

    return ECHO_PLAIN_HTML_RE.sub(plain_repl, body)


def plain_text(fragment: str) -> str:
    return html.unescape(TAG_STRIP_RE.sub("", fragment)).strip()


def slugify_heading(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned or "section"


def member_id_from_heading(inner_html: str) -> str | None:
    match = FIRST_MEMBER_RE.search(inner_html)
    if not match:
        return None
    return match.group(1)


def enhance_page_html(
    body: str,
    *,
    slug: str,
    title: str,
    section: str,
) -> tuple[str, str, list[dict[str, Any]]]:
    """Add heading IDs & permalinks, library TOC or right TOC rail, error-code IDs, and search entries."""
    is_api_library = slug.startswith("library/") and slug not in {
        "library/index",
        "library/conventions",
    }

    used_ids: set[str] = set()
    member_toc: list[tuple[str, str]] = []
    rail_toc: list[tuple[str, str, str]] = []
    heading_positions: list[tuple[int, int, str, str]] = []

    def reserve_id(candidate: str) -> str:
        base_id = candidate
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(candidate)
        return candidate

    rebuilt: list[str] = []
    last_end = 0
    for match in HEADING_RE.finditer(body):
        tag, attrs, inner = match.group(1), match.group(2), match.group(3)
        custom = CUSTOM_ID_RE.search(inner)
        if custom:
            desired_id = custom.group(1)
            inner = inner[: custom.start()].rstrip()
        elif is_api_library and tag == "h3" and member_id_from_heading(inner):
            desired_id = member_id_from_heading(inner) or "member"
        else:
            existing = ID_ATTR_RE.search(attrs)
            desired_id = existing.group(1) if existing else slugify_heading(plain_text(inner))

        hid = reserve_id(desired_id)
        label = plain_text(inner)
        if is_api_library and tag == "h3" and member_id_from_heading(inner):
            member_toc.append((hid, label))
        rail_toc.append((tag, hid, label))

        rebuilt.append(body[last_end : match.start()])
        start_pos = sum(len(chunk) for chunk in rebuilt)
        anchor = (
            f'<a class="heading-anchor" href="#{html.escape(hid)}" '
            f'aria-label="Link to {html.escape(label)}">#</a>'
        )
        rebuilt.append(f'<{tag} id="{html.escape(hid)}">{inner}{anchor}</{tag}>')
        end_pos = sum(len(chunk) for chunk in rebuilt)
        heading_positions.append((start_pos, end_pos, hid, label))
        last_end = match.end()

    rebuilt.append(body[last_end:])
    body = "".join(rebuilt)

    also_entries: list[dict[str, Any]] = []
    if is_api_library:
        def also_repl(match: re.Match[str]) -> str:
            inner_also = match.group(1)
            names = CODE_NAME_RE.findall(inner_also)
            spans: list[str] = []
            for name in names:
                if name not in used_ids:
                    used_ids.add(name)
                    esc = html.escape(name)
                    spans.append(f'<span id="{esc}" class="also-anchor"></span>')
                    also_entries.append(
                        {
                            "t": name,
                            "p": title,
                            "s": section,
                            "u": f"{slug}.html#{name}",
                            "k": name,
                            "x": f"Documented on {title} (see { ', '.join(names) }).",
                        }
                    )
            return f'<p>{"".join(spans)}Also documents:{inner_also}</p>'

        body = ALSO_DOCS_RE.sub(also_repl, body)

    # Extract search records before injecting TOC blocks.
    search_entries: list[dict[str, Any]] = []
    intro_end = heading_positions[0][0] if heading_positions else len(body)
    intro_snippet = " ".join(plain_text(body[:intro_end]).split())
    if intro_snippet.startswith(title):
        intro_snippet = intro_snippet[len(title) :].strip()
    page_codes = sorted(set(ERROR_CODE_RE.findall(body)))
    search_entries.append(
        {
            "t": title,
            "p": title,
            "s": section,
            "u": f"{slug}.html",
            "k": " ".join(page_codes[:12]),
            "x": intro_snippet[:150],
        }
    )

    for idx, (_start, end_pos, hid, label) in enumerate(heading_positions):
        next_start = heading_positions[idx + 1][0] if idx + 1 < len(heading_positions) else len(body)
        chunk_html = body[end_pos:next_start]
        snippet = " ".join(plain_text(chunk_html).split())[:150]
        codes = sorted(set(ERROR_CODE_RE.findall(chunk_html)))
        member = member_id_from_heading(label) or ""
        search_entries.append(
            {
                "t": label,
                "p": title,
                "s": section,
                "u": f"{slug}.html#{hid}",
                "k": " ".join(filter(None, [member, *codes])),
                "x": snippet,
            }
        )
    search_entries.extend(also_entries)

    # Add direct anchors & search entries for error-code catalog rows (E0001..E3999).
    if slug == "errors-diagnostics/errors-and-troubleshooting":
        seen_codes: set[str] = set()

        def code_id_repl(m: re.Match[str]) -> str:
            code = m.group(1)
            if code in seen_codes or code in used_ids:
                return m.group(0)
            seen_codes.add(code)
            used_ids.add(code)
            return f'<code id="{code}">{code}</code>'

        body = re.sub(r"<code>(E\d{4})</code>", code_id_repl, body)
        for row in re.finditer(r"<tr>\s*<td><code[^>]*>(E\d{4})</code></td>\s*<td>(.*?)</td>\s*</tr>", body, re.S):
            code, desc_html = row.group(1), row.group(2)
            desc = " ".join(plain_text(desc_html).split())
            search_entries.append(
                {
                    "t": f"{code} — {desc[:70]}",
                    "p": title,
                    "s": "Diagnostics",
                    "u": f"{slug}.html#{code}",
                    "k": code,
                    "x": desc[:150],
                }
            )

    body = API_FIELD_RE.sub(
        lambda m: f'<p class="api-field api-field-{m.group(1).lower().replace(" ", "-")}">'
        f"<strong>{m.group(1)}:</strong> ",
        body,
    )

    if is_api_library and len(member_toc) >= 4:
        toc = ['<nav class="page-toc"><strong>On this page</strong><ul>']
        for hid, label in member_toc:
            toc.append(f'<li><a href="#{html.escape(hid)}">{html.escape(label)}</a></li>')
        toc.append("</ul></nav>")
        if "<h1" in body:
            body = re.sub(r"(</h1>)", r"\1\n" + "\n".join(toc), body, count=1)
        else:
            body = "\n".join(toc) + "\n" + body

    toc_rail_html = ""
    if not is_api_library and len(rail_toc) >= 3:
        items = [
            f'<li class="toc-{tag}"><a href="#{html.escape(hid)}">{html.escape(label)}</a></li>'
            for tag, hid, label in rail_toc
        ]
        toc_rail_html = (
            '<aside class="toc-rail" aria-label="On this page">'
            '<div class="toc-rail-inner">'
            "<strong>On this page</strong>"
            f'<ul>{"".join(items)}</ul>'
            "</div></aside>"
        )

    return body, toc_rail_html, search_entries


def md_to_html(text: str) -> str:
    return markdown.markdown(
        text,
        extensions=[
            FencedCodeExtension(),
            TableExtension(),
            TocExtension(permalink=False),
            "sane_lists",
            "smarty",
        ],
        output_format="html5",
    )


THEME_BOOT = """  <script>
    (function () {
      try {
        var t = localStorage.getItem("echo-docs-theme");
        if (t !== "dark" && t !== "light") {
          t = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        }
        document.documentElement.setAttribute("data-theme", t);
      } catch (e) {}
    })();
  </script>"""


def render_header(base: str) -> str:
    links = []
    for label, slug in TOP_NAV:
        href = slug if slug.startswith("http") else page_href(slug, base)
        links.append(f'<a href="{html.escape(href)}">{html.escape(label)}</a>')
    return (
        '<header class="site-header">'
        '<button type="button" id="menu-toggle" class="icon-btn menu-toggle" '
        'aria-label="Toggle navigation menu" aria-expanded="false" aria-controls="site-sidebar">'
        '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">'
        '<path d="M4 6h16M4 12h16M4 18h16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
        "</svg>"
        "</button>"
        f'<a class="brand" href="{html.escape(page_href("index", base))}">'
        '<svg class="brand-mark" viewBox="0 0 128 128" width="26" height="26" aria-hidden="true">'
        '<rect x="0" y="48" width="16" height="32" rx="8"/>'
        '<rect x="26.75" y="26.75" width="16" height="74.5" rx="8"/>'
        '<rect x="53.25" y="0" width="16" height="128" rx="8"/>'
        '<rect x="80" y="37.25" width="16" height="53.5" rx="8"/>'
        '<rect x="106.75" y="21.25" width="16" height="85.5" rx="8"/>'
        "</svg>"
        "Echo</a>"
        f'<nav class="top-nav" aria-label="Main sections">{" ".join(links)}</nav>'
        '<div class="header-actions">'
        '<button type="button" id="search-open" class="search-trigger" aria-label="Search documentation">'
        '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">'
        '<circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<path d="M20 20l-3.5-3.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
        "</svg>"
        '<span class="search-trigger-label">Search</span>'
        "<kbd>/</kbd>"
        "</button>"
        '<button type="button" id="theme-toggle" class="icon-btn" aria-label="Switch theme">'
        '<svg class="icon-sun" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
        '<circle cx="12" cy="12" r="4" fill="currentColor"/>'
        '<path d="M12 2v2.5M12 19.5V22M4.93 4.93l1.77 1.77M17.3 17.3l1.77 1.77M2 12h2.5M19.5 12H22M4.93 19.07l1.77-1.77M17.3 6.7l1.77-1.77" '
        'fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"/>'
        "</svg>"
        '<svg class="icon-moon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
        '<path d="M19.5 13.5A7.5 7.5 0 1 1 10.5 4.5 6 6 0 0 0 19.5 13.5z" fill="currentColor"/>'
        "</svg>"
        "</button>"
        "</div>"
        "</header>"
    )


def render_search_modal() -> str:
    return (
        '<div class="search-modal" id="search-modal" hidden role="dialog" aria-modal="true" aria-label="Search documentation">'
        '<div class="search-backdrop" data-search-close></div>'
        '<div class="search-dialog">'
        '<div class="search-input-row">'
        '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
        '<circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<path d="M20 20l-3.5-3.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
        "</svg>"
        '<input type="search" id="search-input" placeholder="Search pages, functions (rangeList), error codes (E2715)…" autocomplete="off" spellcheck="false">'
        '<button type="button" class="search-close" data-search-close aria-label="Close search">Esc</button>'
        "</div>"
        '<ul class="search-results" id="search-results" role="listbox"></ul>'
        '<div class="search-hint"><span><kbd>↑</kbd> <kbd>↓</kbd> navigate</span><span><kbd>↵</kbd> open</span><span><kbd>Esc</kbd> close</span></div>'
        "</div>"
        "</div>"
    )


def render_scripts(base: str, extra: str = "") -> str:
    parts = [
        f'<script src="{html.escape(base)}echo-highlight.js"></script>',
        f'<script src="{html.escape(base)}site.js"></script>',
    ]
    if extra:
        parts.append(extra)
    return "\n".join(parts)


def section_contains_slug(items: list[SidebarEntry], active: str) -> bool:
    for entry in items:
        if len(entry) == 2:
            if entry[1] == active:
                return True
        else:
            if any(sub_slug == active for _, sub_slug in entry[2]):
                return True
    return False


def render_sidebar(base: str, active: str) -> str:
    mobile_links = [f'<a href="{html.escape(page_href("index", base))}">Home</a>']
    for label, slug in TOP_NAV:
        href = slug if slug.startswith("http") else page_href(slug, base)
        mobile_links.append(f'<a href="{html.escape(href)}">{html.escape(label)}</a>')

    parts = [
        '<div class="sidebar-backdrop" id="sidebar-backdrop" hidden></div>',
        '<aside class="sidebar" id="site-sidebar" aria-label="Documentation navigation">',
        f'<nav class="mobile-top-nav" aria-label="Quick links">{" ".join(mobile_links)}</nav>',
    ]
    for idx, (section, items) in enumerate(SIDEBAR):
        is_open = section_contains_slug(items, active) or (not active and idx == 0)
        open_attr = " open" if is_open else ""
        parts.append(f'<details class="sidebar-section"{open_attr}>')
        parts.append(f"<summary>{html.escape(section)}</summary><ul>")
        for entry in items:
            if len(entry) == 2:
                label, slug = entry
                href = page_href(slug, base)
                cls = ' class="active"' if slug == active else ""
                parts.append(
                    f'<li><a href="{html.escape(href)}"{cls}>{html.escape(label)}</a></li>'
                )
            else:
                _, sublabel, subitems = entry
                sub_open = " open" if any(s == active for _, s in subitems) else ""
                parts.append(
                    f'<li class="sidebar-subgroup-item"><details class="sidebar-subgroup"{sub_open}>'
                    f"<summary>{html.escape(sublabel)}</summary><ul>"
                )
                for sub_label, sub_slug in subitems:
                    href = page_href(sub_slug, base)
                    cls = ' class="active"' if sub_slug == active else ""
                    parts.append(
                        f'<li><a href="{html.escape(href)}"{cls}>{html.escape(sub_label)}</a></li>'
                    )
                parts.append("</ul></details></li>")
        parts.append("</ul></details>")
    parts.append("</aside>")
    return "\n".join(parts)


def render_prev_next(slug: str, base: str) -> str:
    seq = [
        (section, label, item_slug)
        for section, label, item_slug in iter_sidebar_pages()
        if item_slug != "playground"
    ]
    idx = next((i for i, (_, _, s) in enumerate(seq) if s == slug), -1)
    if idx == -1:
        return ""
    prev_item = seq[idx - 1] if idx > 0 else None
    next_item = seq[idx + 1] if idx + 1 < len(seq) else None
    if not prev_item and not next_item:
        return ""

    bits = ['<nav class="prev-next" aria-label="Page navigation">']
    if prev_item:
        p_sec, p_label, p_slug = prev_item
        bits.append(
            f'<a class="prev-link" href="{html.escape(page_href(p_slug, base))}">'
            f'<span class="pn-dir">← Previous · {html.escape(p_sec)}</span>'
            f'<span class="pn-title">{html.escape(p_label)}</span></a>'
        )
    else:
        bits.append("<span></span>")
    if next_item:
        n_sec, n_label, n_slug = next_item
        bits.append(
            f'<a class="next-link" href="{html.escape(page_href(n_slug, base))}">'
            f'<span class="pn-dir">Next · {html.escape(n_sec)} →</span>'
            f'<span class="pn-title">{html.escape(n_label)}</span></a>'
        )
    bits.append("</nav>")
    return "".join(bits)


def render_footer() -> str:
    return (
        '<footer class="site-footer">'
        "Echo documentation · "
        '<a href="https://github.com/deekshith-poojary98/echo">GitHub</a>'
        "</footer>"
    )


def wrap_page(
    *,
    title: str,
    body: str,
    base: str,
    active: str,
    toc_rail: str = "",
    extra_head: str = "",
) -> str:
    full_title = "Echo" if title == "Echo" else f"{title} — Echo"
    return f"""<!DOCTYPE html>
<html lang="en" data-base="{html.escape(base)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(full_title)}</title>
{THEME_BOOT}
  <link rel="stylesheet" href="{html.escape(base)}style.css">
  <link rel="icon" href="{html.escape(base)}echo_logo.jpg" type="image/jpeg">
  {extra_head}
</head>
<body>
{render_header(base)}
<div class="layout">
{render_sidebar(base, active)}
<main class="content">
{body}
</main>
{toc_rail}
</div>
{render_footer()}
{render_search_modal()}
{render_scripts(base)}
</body>
</html>
"""


def extract_title(md_text: str, fallback: str) -> str:
    for line in md_text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def convert_page(md_path: Path, slug: str, base: str) -> tuple[str, str, str, list[dict[str, Any]]]:
    raw = md_path.read_text(encoding="utf-8")
    raw = strip_frontmatter(raw)
    raw = re.sub(r"</?[A-Z][A-Za-z0-9]*\s*/?>", "", raw)
    raw = convert_containers(raw)
    title = extract_title(raw, slug.rsplit("/", 1)[-1].replace("-", " ").title())
    raw = rewrite_markdown_links(raw, base, slug)
    raw, meta_map = preprocess_echo_fences(raw)
    body = restore_echo_fences(md_to_html(raw), meta_map)
    section = section_for_slug(slug)
    body, toc_rail, search_entries = enhance_page_html(
        body,
        slug=slug,
        title=title,
        section=section,
    )
    body = body + render_prev_next(slug, base)
    return title, body, toc_rail, search_entries


def build_home(base: str) -> str:
    sample = html.escape(
        'say("Hello, Echo!")\n\n'
        'name: str = "Ada"\n'
        "scores: list = [8, 13, 21]\n\n"
        "fn total(values: list) -> int {\n"
        "    sum: int = 0\n"
        "    foreach value: int in values {\n"
        "        sum = sum + value\n"
        "    }\n"
        "    return sum\n"
        "}\n\n"
        'say("${name} scored ${total(scores)}")\n'
    )
    sample_out = html.escape("Hello, Echo!\nAda scored 42\n")

    body = f"""
<section class="home-hero">
  <h1>Echo</h1>
  <p class="tagline">A small scripting language for programs that should stay easy to read.</p>
  <p class="home-lead">
    Values have explicit types, mistakes stop the program with a located error instead of silent coercion,
    and the command you run is <code>elang</code>.
  </p>
  <div class="hero-actions">
    <a class="btn btn-primary" href="{html.escape(page_href('getting-started/installation', base))}">Get started</a>
    <a class="btn btn-secondary" href="{html.escape(page_href('playground', base))}">Try in browser</a>
    <a class="hero-sublink" href="{html.escape(page_href('learn/first-program', base))}">Start Lesson 1 →</a>
  </div>
</section>

<section class="home-sample">
  <div class="home-sample-grid">
    <div>
      <h2>A first look</h2>
      <pre><code class="language-echo">{sample}</code></pre>
    </div>
    <div>
      <h2>Output</h2>
      <pre class="home-output"><code>{sample_out}</code></pre>
      <p class="home-install-tip">
        Install with <code>pipx install echolang</code>, or click <strong>Run ▶</strong> on any example to open it in the Playground.
      </p>
    </div>
  </div>
</section>

<section class="home-cards" aria-label="Documentation sections">
  <a class="home-card" href="{html.escape(page_href('learn/first-program', base))}">
    <h3>Learn Echo</h3>
    <p>Nine short lessons from your first <code>say(...)</code> to modules and classes, followed by guided practice.</p>
  </a>
  <a class="home-card" href="{html.escape(page_href('reference/language-reference', base))}">
    <h3>Language reference</h3>
    <p>Exact rules for values, types, operators, loops, file modules, CLI subcommands, and Echo's abort-first failure model.</p>
  </a>
  <a class="home-card" href="{html.escape(page_href('library/index', base))}">
    <h3>Standard library</h3>
    <p>Prelude builtins and <code>std/…</code> modules documented with signatures, parameters, return types, and abort codes.</p>
  </a>
  <a class="home-card" href="{html.escape(page_href('errors-diagnostics/errors-and-troubleshooting', base))}">
    <h3>Error codes &amp; help</h3>
    <p>Lookup table for <code>E0001</code>–<code>E3901</code>, plain-language fixes for common beginner mistakes, and known limits.</p>
  </a>
</section>

<p class="home-rosetta">
  See Echo solutions on <a href="https://rosettacode.org/wiki/Category:Echo">Rosetta Code</a>.
</p>
"""
    return wrap_page(title="Echo", body=body, base=base, active="")


def build_404(base: str) -> str:
    body = f"""
<div class="not-found">
  <p class="not-found-code">404</p>
  <h1>Page not found</h1>
  <p>That documentation page does not exist or may have moved.</p>
  <div class="hero-actions">
    <button type="button" class="btn btn-primary" data-open-search>Search documentation</button>
    <a class="btn btn-secondary" href="{html.escape(page_href('index', base))}">Go to home page</a>
  </div>
  <h2>Main sections</h2>
  <ul>
    <li><a href="{html.escape(page_href('getting-started/installation', base))}">Install Echo</a> &amp; <a href="{html.escape(page_href('getting-started/quick-start', base))}">Quick start</a></li>
    <li><a href="{html.escape(page_href('learn/first-program', base))}">Learn Echo (Lessons 1–9)</a></li>
    <li><a href="{html.escape(page_href('reference/language-reference', base))}">Language reference</a></li>
    <li><a href="{html.escape(page_href('library/index', base))}">Standard library</a></li>
    <li><a href="{html.escape(page_href('errors-diagnostics/errors-and-troubleshooting', base))}">Error codes &amp; troubleshooting</a></li>
    <li><a href="{html.escape(page_href('playground', base))}">Browser playground</a></li>
  </ul>
</div>
"""
    return wrap_page(title="Page not found", body=body, base=base, active="")


def copy_runtime(out: Path) -> None:
    dest = out / "echo-runtime"
    if dest.exists():
        shutil.rmtree(dest)
    files: list[str] = []

    def walk(src: Path, rel: str = "") -> None:
        for entry in sorted(src.iterdir()):
            if entry.name.startswith(".") or entry.name == "__pycache__":
                continue
            next_rel = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_dir():
                walk(entry, next_rel)
                continue
            if entry.suffix in {".py", ".echo"}:
                target = dest / next_rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(entry, target)
                files.append(next_rel.replace("\\", "/"))

    walk(ECHO_SRC)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "manifest.json").write_text(
        '{\n  "files": [\n'
        + ",\n".join(f'    "{name}"' for name in files)
        + "\n  ]\n}\n",
        encoding="utf-8",
    )


def build_playground(base: str) -> str:
    template = (CLASSIC / "playground.html").read_text(encoding="utf-8")
    return (
        template.replace("__BASE__", base)
        .replace("__HEADER__", render_header(base))
        .replace("__SIDEBAR__", render_sidebar(base, "playground"))
        .replace("__FOOTER__", render_footer())
        .replace("__SEARCH_MODAL__", render_search_modal())
    )


def iter_slugs() -> list[str]:
    slugs: list[str] = []
    seen: set[str] = set()
    for _section, _label, slug in iter_sidebar_pages():
        if slug == "playground" or slug in seen:
            continue
        slugs.append(slug)
        seen.add(slug)
    for md_path in sorted(DOCS.rglob("*.md")):
        rel = md_path.relative_to(DOCS)
        if rel.parts[0] in EXCLUDED_DIRS:
            continue
        slug = rel.with_suffix("").as_posix()
        if slug in seen or slug in EXCLUDED_SLUGS:
            continue
        slugs.append(slug)
        seen.add(slug)
    return slugs


def build(out: Path, base: str) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    shutil.copy2(CLASSIC / "style.css", out / "style.css")
    for name in ("echo-highlight.js", "site.js", "playground.js"):
        shutil.copy2(CLASSIC / name, out / name)

    fonts_src = CLASSIC / "fonts"
    if fonts_src.is_dir():
        fonts_dest = out / "fonts"
        fonts_dest.mkdir(parents=True, exist_ok=True)
        for font_file in sorted(fonts_src.iterdir()):
            if font_file.is_file():
                shutil.copy2(font_file, fonts_dest / font_file.name)

    for asset in ("echo_logo.jpg", "echo-mark.svg", "echo-ide.svg", "echo-playground-worker.js"):
        src_asset = PUBLIC / asset
        if src_asset.exists():
            shutil.copy2(src_asset, out / asset)

    copy_runtime(out)

    (out / "index.html").write_text(build_home(base), encoding="utf-8")
    (out / "404.html").write_text(build_404(base), encoding="utf-8")
    (out / "playground.html").write_text(build_playground(base), encoding="utf-8")

    all_search: list[dict[str, Any]] = [
        {
            "t": "Playground",
            "p": "Playground",
            "s": "Start",
            "u": "playground.html",
            "k": "repl browser run online try",
            "x": "Run Echo programs directly in your browser with zero install.",
        }
    ]

    missing: list[str] = []
    for slug in iter_slugs():
        md_path = DOCS / f"{slug}.md"
        if not md_path.exists():
            missing.append(slug)
            continue
        title, body, toc_rail, search_entries = convert_page(md_path, slug, base)
        all_search.extend(search_entries)
        page = wrap_page(
            title=title,
            body=body,
            base=base,
            active=slug,
            toc_rail=toc_rail,
        )
        dest = out / f"{slug}.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")

    if missing:
        sys.stderr.write("Missing markdown for:\n")
        for slug in missing:
            sys.stderr.write(f"  - {slug}\n")
        raise SystemExit(1)

    (out / "search-index.json").write_text(
        json.dumps(all_search, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    print(f"Built classic docs → {out} (base={base}, pages={len(iter_slugs())}, search={len(all_search)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Output directory (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--base",
        default=BASE_DEFAULT,
        help=f"URL base path (default: {BASE_DEFAULT})",
    )
    args = parser.parse_args()
    base = args.base
    if not base.endswith("/"):
        base += "/"
    build(args.out.resolve(), base)


if __name__ == "__main__":
    main()
