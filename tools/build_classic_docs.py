#!/usr/bin/env python3
"""Build Echo's classic static HTML docs from the markdown under docs/."""

from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from pathlib import Path

try:
    import markdown
    from markdown.extensions.tables import TableExtension
    from markdown.extensions.fenced_code import FencedCodeExtension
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

SIDEBAR: list[tuple[str, list[tuple[str, str]]]] = [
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
    (
        "Diagnostics",
        [
            ("Error codes", "errors-diagnostics/errors-and-troubleshooting"),
            ("Common mistakes", "errors-diagnostics/common-mistakes"),
            ("Known limitations", "errors-diagnostics/known-limitations"),
        ],
    ),
    (
        "Guides",
        [
            ("Install", "getting-started/installation"),
            ("Quick start", "getting-started/quick-start"),
            ("Choose your path", "start/choose-your-path"),
            ("Language tour", "getting-started/tour"),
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
            ("Syntax basics", "getting-started/syntax-basics"),
            ("Variables and types", "getting-started/variables-and-types"),
            ("Control flow", "getting-started/control-flow"),
            ("Functions (full)", "getting-started/functions"),
            ("Scope, use, watch", "core-concepts/scope-use-watch"),
            ("Classes and interfaces", "examples/classes-and-interfaces"),
            ("Modules (full)", "getting-started/modules"),
            ("Examples", "examples/hello-world"),
            ("Roadmap", "project/roadmap"),
            ("Think-aloud (lessons 1–4)", "project/think-aloud-lessons-1-4"),
        ],
    ),
    (
        "Playground",
        [
            ("Try Echo in the browser", "playground"),
        ],
    ),
]

TOP_NAV = [
    ("Home", "index"),
    ("Language", "reference/language-reference"),
    ("Library", "library/index"),
    ("Guides", "getting-started/installation"),
    ("Playground", "playground"),
    ("GitHub", "https://github.com/deekshith-poojary98/echo"),
]

FRONTMATTER_RE = re.compile(r"^---\n.*?\n---\n", re.DOTALL)
CONTAINER_RE = re.compile(
    r"::: *(\w+)(?: +([^\n]+))?\n(.*?):::",
    re.DOTALL,
)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
HREF_RE = re.compile(r'href="([^"]+)"')
SRC_RE = re.compile(r'src="([^"]+)"')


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
        # Relative to current page directory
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

    if path.endswith(".md"):
        path = path[: -len(".md")]
    if path.endswith(".html"):
        path = path[: -len(".html")]
    if path.endswith("/"):
        path = path.rstrip("/") + "/index"

    return page_href(path, base) + query + fragment


def rewrite_markdown_links(text: str, base: str, current_slug: str) -> str:
    def repl(match: re.Match[str]) -> str:
        label, target = match.group(1), match.group(2)
        return f"[{label}]({rewrite_md_link(target, base, current_slug)})"

    return MD_LINK_RE.sub(repl, text)


def rewrite_html_urls(content: str, base: str) -> str:
    def href_repl(match: re.Match[str]) -> str:
        url = match.group(1)
        if url.startswith(("http://", "https://", "mailto:", "#", "data:")):
            return match.group(0)
        if url.startswith(base) or url.startswith("/"):
            return match.group(0)
        return f'href="{base}{url.lstrip("/")}"'

    def src_repl(match: re.Match[str]) -> str:
        url = match.group(1)
        if url.startswith(("http://", "https://", "data:", "/")):
            return match.group(0)
        return f'src="{base}{url.lstrip("/")}"'

    content = HREF_RE.sub(href_repl, content)
    return SRC_RE.sub(src_repl, content)


MEMBER_HEADING_RE = re.compile(
    r"<h3([^>]*)>(.*?)</h3>",
    re.DOTALL,
)
FIRST_MEMBER_RE = re.compile(r"<code>([A-Za-z_][A-Za-z0-9_]*)")
API_FIELD_RE = re.compile(
    r"<p><strong>(Signature|Forms|Parameters|Returns|Aborts|Notes|Example|See also):</strong>\s*",
)


def member_id_from_heading(inner_html: str) -> str | None:
    match = FIRST_MEMBER_RE.search(inner_html)
    if not match:
        return None
    return match.group(1)


def enhance_reference_html(body: str) -> str:
    """Stable member anchors, API field classes, and on-page TOC for long pages."""

    toc_items: list[tuple[str, str]] = []

    def heading_repl(match: re.Match[str]) -> str:
        _attrs, inner = match.group(1), match.group(2)
        member = member_id_from_heading(inner)
        if not member:
            return match.group(0)
        toc_items.append((member, re.sub(r"<[^>]+>", "", inner).strip()))
        return f'<h3 id="{html.escape(member)}">{inner}</h3>'

    body = MEMBER_HEADING_RE.sub(heading_repl, body)
    body = API_FIELD_RE.sub(
        lambda m: f'<p class="api-field api-field-{m.group(1).lower().replace(" ", "-")}">'
        f"<strong>{m.group(1)}:</strong> ",
        body,
    )

    if len(toc_items) >= 4:
        toc = ['<nav class="page-toc"><strong>On this page</strong><ul>']
        seen: set[str] = set()
        for member, label in toc_items:
            if member in seen:
                continue
            seen.add(member)
            toc.append(
                f'<li><a href="#{html.escape(member)}">{html.escape(label)}</a></li>'
            )
        toc.append("</ul></nav>")
        # Insert after first h1 if present
        if "<h1" in body:
            body = re.sub(
                r"(</h1>)",
                r"\1\n" + "\n".join(toc),
                body,
                count=1,
            )
        else:
            body = "\n".join(toc) + "\n" + body

    return body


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


FONT_LINKS = """  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Source+Code+Pro:wght@400;500;600&family=Source+Sans+3:ital,wght@0,400;0,600;0,700;1,400&family=Source+Serif+4:opsz,wght@8..60,600&display=swap">"""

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
        if slug.startswith("http"):
            href = slug
        else:
            href = page_href(slug, base)
        links.append(f'<a href="{html.escape(href)}">{html.escape(label)}</a>')
    return (
        '<header class="site-header">'
        f'<a class="brand" href="{html.escape(page_href("index", base))}">'
        '<svg class="brand-mark" viewBox="0 0 128 128" width="28" height="28" aria-hidden="true">'
        '<rect x="0" y="48" width="16" height="32" rx="8"/>'
        '<rect x="26.75" y="26.75" width="16" height="74.5" rx="8"/>'
        '<rect x="53.25" y="0" width="16" height="128" rx="8"/>'
        '<rect x="80" y="37.25" width="16" height="53.5" rx="8"/>'
        '<rect x="106.75" y="21.25" width="16" height="85.5" rx="8"/>'
        "</svg>"
        "Echo</a>"
        f'<nav>{" ".join(links)}</nav>'
        '<button type="button" id="theme-toggle" aria-label="Switch theme">'
        '<svg class="icon-sun" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
        '<circle cx="12" cy="12" r="4" fill="currentColor"/>'
        '<path d="M12 2v2.5M12 19.5V22M4.93 4.93l1.77 1.77M17.3 17.3l1.77 1.77M2 12h2.5M19.5 12H22M4.93 19.07l1.77-1.77M17.3 6.7l1.77-1.77" '
        'fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"/>'
        "</svg>"
        '<svg class="icon-moon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
        '<path d="M19.5 13.5A7.5 7.5 0 1 1 10.5 4.5 6 6 0 0 0 19.5 13.5z" fill="currentColor"/>'
        "</svg>"
        "</button>"
        "</header>"
    )


def render_scripts(base: str, extra: str = "") -> str:
    parts = [
        f'<script src="{html.escape(base)}echo-highlight.js"></script>',
        f'<script src="{html.escape(base)}site.js"></script>',
    ]
    if extra:
        parts.append(extra)
    return "\n".join(parts)


def render_sidebar(base: str, active: str) -> str:
    parts = ['<aside class="sidebar">']
    for section, items in SIDEBAR:
        parts.append(f"<h2>{html.escape(section)}</h2><ul>")
        for label, slug in items:
            href = page_href(slug, base)
            cls = ' class="active"' if slug == active else ""
            parts.append(
                f'<li><a href="{html.escape(href)}"{cls}>{html.escape(label)}</a></li>'
            )
        parts.append("</ul>")
    parts.append("</aside>")
    return "\n".join(parts)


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
    extra_head: str = "",
) -> str:
    full_title = "Echo" if title == "Echo" else f"{title} — Echo"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(full_title)}</title>
{THEME_BOOT}
{FONT_LINKS}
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
</div>
{render_footer()}
{render_scripts(base)}
</body>
</html>
"""


def extract_title(md_text: str, fallback: str) -> str:
    for line in md_text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def convert_page(md_path: Path, slug: str, base: str) -> tuple[str, str]:
    raw = md_path.read_text(encoding="utf-8")
    raw = strip_frontmatter(raw)
    # Drop Vue / VitePress-only tags
    raw = re.sub(r"</?[A-Z][A-Za-z0-9]*\s*/?>", "", raw)
    raw = convert_containers(raw)
    title = extract_title(raw, slug.rsplit("/", 1)[-1].replace("-", " ").title())
    raw = rewrite_markdown_links(raw, base, slug)
    body = enhance_reference_html(md_to_html(raw))
    return title, body


def build_home(base: str) -> str:
    sample = html.escape(
        'import add from "lib/math";\n'
        'import stdOk from "std/meta";\n\n'
        'say("2+3 =", add(2, 3));\n'
        'say("std ready:", stdOk());\n'
    )

    def links_for(section_name: str) -> str:
        for section, items in SIDEBAR:
            if section != section_name:
                continue
            bits = ["<ul>"]
            for label, slug in items[:12]:
                href = page_href(slug, base)
                bits.append(
                    f'<li><a href="{html.escape(href)}">{html.escape(label)}</a></li>'
                )
            if len(items) > 12:
                bits.append(f"<li>…and {len(items) - 12} more in the sidebar</li>")
            bits.append("</ul>")
            return "\n".join(bits)
        return ""

    body = f"""
<h1>Echo Manual</h1>
<div class="home-intro">
  <p class="tagline">Authoritative language and library reference.</p>
  <p>
    These pages are the single source of truth for Echo’s surface.
    When implementation and this manual disagree, change the manual only after
    an explicit language decision — see
    <a href="{html.escape(page_href('language-semantics', base))}">Language semantics</a>.
  </p>
  <p>
    Types are declared explicitly and checked at runtime.
    Abort is the default failure mode; recovery is inquiry and <code>*Or</code> twins,
    not <code>try</code> / <code>catch</code>.
  </p>
  <p class="links">
    <a href="{html.escape(page_href('reference/language-reference', base))}">Language</a>
    <a href="{html.escape(page_href('library/index', base))}">Library</a>
    <a href="{html.escape(page_href('errors-diagnostics/errors-and-troubleshooting', base))}">Diagnostics</a>
    <a href="{html.escape(page_href('getting-started/installation', base))}">Install</a>
    <a href="{html.escape(page_href('playground', base))}">Playground</a>
  </p>
</div>

<h2>How to read these docs</h2>
<ul>
  <li><strong>Language</strong> — normative rules: values, types, statements, modules, failure.</li>
  <li><strong>Library</strong> — prelude builtins and <code>std/…</code> modules in API form
    (Signature, Parameters, Returns, Aborts).</li>
  <li><strong>Diagnostics</strong> — error codes and known limitations.</li>
  <li><strong>Guides</strong> — tutorials and practice; not the contract.</li>
</ul>

<div class="home-sample">
  <h2>Example</h2>
  <pre><code class="language-echo">{sample}</code></pre>
</div>

<h2>Language</h2>
{links_for('Language')}

<h2>Library</h2>
{links_for('Library')}

<h2>Diagnostics</h2>
{links_for('Diagnostics')}

<h2>Guides</h2>
{links_for('Guides')}
"""
    return wrap_page(title="Echo Manual", body=body, base=base, active="")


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
        "{\n  \"files\": [\n"
        + ",\n".join(f'    "{name}"' for name in files)
        + "\n  ]\n}\n",
        encoding="utf-8",
    )


def build_playground(base: str) -> str:
    template = (CLASSIC / "playground.html").read_text(encoding="utf-8")
    page = (
        template.replace("__BASE__", base)
        .replace("__HEADER__", render_header(base))
        .replace(
            "__SIDEBAR__",
            render_sidebar(base, "playground"),
        )
        .replace("__FOOTER__", render_footer())
    )
    return page


def iter_slugs() -> list[str]:
    slugs: list[str] = []
    seen: set[str] = set()
    for _, items in SIDEBAR:
        for _, slug in items:
            if slug == "playground":
                continue
            slugs.append(slug)
            seen.add(slug)
    # Pages linked from the sidebar set must exist as HTML even when they are
    # not themselves sidebar entries.
    for md_path in sorted(DOCS.rglob("*.md")):
        rel = md_path.relative_to(DOCS)
        if rel.parts[0] in {"_site", "classic", "public", "node_modules"}:
            continue
        slug = rel.with_suffix("").as_posix()
        if slug in seen or slug in {"index", "playground"}:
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
    logo = PUBLIC / "echo_logo.jpg"
    if logo.exists():
        shutil.copy2(logo, out / "echo_logo.jpg")
    mark = PUBLIC / "echo-mark.svg"
    if mark.exists():
        shutil.copy2(mark, out / "echo-mark.svg")
    worker = PUBLIC / "echo-playground-worker.js"
    if worker.exists():
        shutil.copy2(worker, out / "echo-playground-worker.js")

    copy_runtime(out)

    (out / "index.html").write_text(build_home(base), encoding="utf-8")
    (out / "playground.html").write_text(build_playground(base), encoding="utf-8")

    missing: list[str] = []
    for slug in iter_slugs():
        md_path = DOCS / f"{slug}.md"
        if not md_path.exists():
            missing.append(slug)
            continue
        title, body = convert_page(md_path, slug, base)
        page = wrap_page(title=title, body=body, base=base, active=slug)
        dest = out / f"{slug}.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")

    if missing:
        sys.stderr.write("Missing markdown for:\n")
        for slug in missing:
            sys.stderr.write(f"  - {slug}\n")
        raise SystemExit(1)

    print(f"Built classic docs → {out} (base={base})")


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
