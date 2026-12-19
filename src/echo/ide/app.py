"""Tkinter desktop IDE for Echo — edit, Run, output."""

from __future__ import annotations

import codecs
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk

import echo
from echo import __version__
from echo.frontend.tokens import KEYWORDS, TYPE_NAMES
from echo.ide.files import MAX_OPEN_BYTES, is_inside, list_directory, new_file_path
from echo.runtime.builtins import builtin_names

STARTER = 'say("Hello, Echo!");\n'
GUTTER_WIDTH = 58
MAX_HIGHLIGHT_CHARS = 200_000
INDENT = "    "  # matches `elang fmt`
DOCS_URL = "https://deekshith-poojary98.github.io/echo/getting-started/ide.html"
OUTPUT_MIN_HEIGHT = 110
RUN_LABEL = "▶  Run"
STOP_LABEL = "■  Stop"
IS_MAC = sys.platform == "darwin"
MOD = "Command" if IS_MAC else "Control"
MOD_LABEL = "⌘" if IS_MAC else "Ctrl+"
MIN_FONT, MAX_FONT = 8, 32

# Diagnostics look like "  --> path/to/file.echo:12:5"; filenames may contain ':'.
_LOCATION_RE = re.compile(r"^\s*--> (?P<file>.+):(?P<line>\d+):(?P<col>\d+)\s*$", re.MULTILINE)

MONO_FONTS = ("JetBrains Mono", "SF Mono", "Menlo", "Cascadia Mono", "Consolas", "DejaVu Sans Mono")
UI_FONTS = ("SF Pro Text", "Inter", "Segoe UI", "Helvetica Neue", "Ubuntu", "DejaVu Sans")

_SYNTAX_RE = re.compile(
    r"(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)"
    r"|(?P<string>\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''"
    r"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
    r"|(?P<name>[A-Za-z_]\w*)"
)
_IMPORT_RE = re.compile(r"^\s*import\b", re.MULTILINE)


class Palette:
    bg = "#0f1117"
    surface = "#161922"
    surface_hi = "#1e2230"
    border = "#252b3b"
    text = "#d8dee9"
    muted = "#7c8699"
    faint = "#4d5668"
    accent = "#5b8cff"
    accent_hi = "#7aa2ff"
    success = "#46c26a"
    danger = "#f4677a"
    selection = "#28344f"
    line_highlight = "#171b26"
    error_line = "#3a1d26"
    danger_hi = "#ff8494"
    keyword = "#c792f0"
    type_name = "#67d3f5"
    string = "#98d472"
    number = "#ffb86b"
    comment = "#586074"
    builtin = "#5fd0cc"
    call = "#7fa6ff"


def launch(source_path: str | Path | None = None) -> int:
    """Open the Echo IDE window. Blocks until the window is closed."""
    app = EchoIdeApp(source_path=source_path)
    app.run()
    return 0


def rounded_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float, **kw) -> int:
    """Filled rounded rectangle (Tk has no native corner radius)."""
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    points = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]  # fmt: skip
    return canvas.create_polygon(points, smooth=True, **kw)


class EchoLogo(tk.Canvas):
    """The Echo mark: five rounded bars, same shape as the docs site logo."""

    # (x, y, height) in a 128x128 box, bar width 16 — mirrors tools/build_classic_docs.py.
    BARS = ((0, 48, 32), (26.75, 26.75, 74.5), (53.25, 0, 128), (80, 37.25, 53.5), (106.75, 21.25, 85.5))

    def __init__(self, master: tk.Misc, size: int = 22, *, bg: str, color: str) -> None:
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        scale = size / 128
        for x, y, height in self.BARS:
            cx = (x + 8) * scale
            self.create_line(
                cx, (y + 8) * scale, cx, (y + height - 8) * scale,
                width=16 * scale, capstyle=tk.ROUND, fill=color,
            )  # fmt: skip


def make_icon(size: int = 128) -> tk.PhotoImage:
    """Window/dock icon: the Echo bars on a dark rounded square."""
    image = tk.PhotoImage(width=size, height=size)
    scale = size / 128
    radius = size * 0.22
    bars = []
    for x, y, height in EchoLogo.BARS:
        bars.append(((x + 8) * scale, (y + 8) * scale, (y + height - 8) * scale, 8 * scale))

    def in_bars(px: float, py: float) -> bool:
        for cx, top, bottom, r in bars:
            cy = min(max(py, top), bottom)
            if (px - cx) ** 2 + (py - cy) ** 2 <= r * r:
                return True
        return False

    def in_square(px: float, py: float) -> bool:
        dx = max(radius - px, 0, px - (size - radius))
        dy = max(radius - py, 0, py - (size - radius))
        return dx * dx + dy * dy <= radius * radius

    pad = size * 0.2  # shrink the bars so they sit inside the square
    inner = size - 2 * pad
    for row in range(size):
        colors = []
        for col in range(size):
            if not in_square(col + 0.5, row + 0.5):
                colors.append("#000000")
                continue
            bx = (col + 0.5 - pad) / inner * size
            by = (row + 0.5 - pad) / inner * size
            colors.append(Palette.accent_hi if in_bars(bx, by) else Palette.bg)
        image.put("{" + " ".join(colors) + "}", to=(0, row))
    return image


class FlatButton(tk.Canvas):
    """Rounded canvas button so colors and corners survive the macOS aqua theme."""

    RADIUS = 8

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        command,
        *,
        font,
        primary: bool = False,
        padx: int = 14,
        pady: int = 6,
        tooltip: str | None = None,
    ) -> None:
        self._idle_bg = Palette.accent if primary else Palette.surface_hi
        self._hover_bg = Palette.accent_hi if primary else Palette.border
        self._fg = "#ffffff" if primary else Palette.text
        self._font = tkfont.Font(master, font=font)
        self._padx, self._pady = padx, pady
        self._text = text
        width = self._font.measure(text) + 2 * padx
        height = self._font.metrics("linespace") + 2 * pady
        super().__init__(
            master,
            width=width,
            height=height,
            bg=master.cget("bg"),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._command = command
        self._shape = rounded_rect(self, 1, 1, width - 1, height - 1, self.RADIUS, fill=self._idle_bg, outline="")
        self._caption = self.create_text(width / 2, height / 2, text=text, font=self._font, fill=self._fg)
        self.bind("<Enter>", lambda _e: self._paint(self._hover_bg))
        self.bind("<Leave>", lambda _e: self._paint(self._idle_bg))
        self.bind("<ButtonRelease-1>", self._on_click)
        self._tooltip = Tooltip(self, tooltip) if tooltip else None

    def set_tooltip(self, text: str) -> None:
        if self._tooltip is not None:
            self._tooltip.text = text

    def restyle(self, text: str, idle_bg: str, hover_bg: str) -> None:
        self._idle_bg, self._hover_bg = idle_bg, hover_bg
        self._text = text
        width = self._font.measure(text) + 2 * self._padx
        height = int(self.cget("height"))
        self.configure(width=width)
        self.coords(self._caption, width / 2, height / 2)
        self.itemconfigure(self._caption, text=text)
        self.delete(self._shape)
        self._shape = rounded_rect(self, 1, 1, width - 1, height - 1, self.RADIUS, fill=idle_bg, outline="")
        self.tag_lower(self._shape)

    def _paint(self, color: str) -> None:
        self.itemconfigure(self._shape, fill=color)

    def _on_click(self, _event: tk.Event) -> None:
        self._paint(self._hover_bg)
        self._command()


class Tooltip:
    """Small hover hint shown below a widget after a short delay."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self._widget = widget
        self.text = text
        self._window: tk.Toplevel | None = None
        self._job: str | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event: tk.Event) -> None:
        self._cancel()
        self._job = self._widget.after(450, self._show)

    def _cancel(self) -> None:
        if self._job is not None:
            self._widget.after_cancel(self._job)
            self._job = None

    def _show(self) -> None:
        self._job = None
        if self._window is not None:
            return
        x = self._widget.winfo_rootx()
        y = self._widget.winfo_rooty() + self._widget.winfo_height() + 6
        self._window = tk.Toplevel(self._widget)
        self._window.wm_overrideredirect(True)
        self._window.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self._window,
            text=self.text,
            bg=Palette.surface_hi,
            fg=Palette.text,
            padx=8,
            pady=4,
            bd=0,
            highlightthickness=1,
            highlightbackground=Palette.border,
        ).pack()

    def _hide(self, _event: tk.Event | None = None) -> None:
        self._cancel()
        if self._window is not None:
            self._window.destroy()
            self._window = None


class Explorer(tk.Frame):
    """Folder tree in the sidebar, drawn on a canvas so icons stay crisp vectors.

    Click a file to open it, a folder to expand it. Arrow keys move, Right/Left
    expand/collapse, Enter activates.
    """

    ROW = 26
    INDENT_PX = 20
    FOLDER = "#e0b45a"
    FOLDER_OPEN = "#f2cc7e"
    PAGE = "#8b95a9"
    DATA = "#e8a24c"

    def __init__(self, master: tk.Misc, app: EchoIdeApp) -> None:
        super().__init__(master, bg=Palette.surface, width=250)
        self._app = app
        self.folder: Path | None = None
        self._expanded: set[Path] = set()
        self._listing: dict[Path, list[Path]] = {}
        self._rows: list[tuple[Path, int, bool]] = []  # (path, depth, is_dir)
        self._selected: Path | None = None
        self._hover: int | None = None
        self._font = tkfont.Font(master, font=app._ui)

        header = tk.Frame(self, bg=Palette.surface)
        header.pack(side=tk.TOP, fill=tk.X, padx=(14, 10), pady=(10, 2))
        tk.Label(
            header, text="EXPLORER", bg=Palette.surface, fg=Palette.muted, font=app._ui_small
        ).pack(side=tk.LEFT)
        FlatButton(
            header, "↻", self.refresh, font=app._ui, padx=7, pady=1, tooltip="Refresh"
        ).pack(side=tk.RIGHT)
        FlatButton(
            header, "+", self._new_file, font=app._ui_bold, padx=8, pady=1, tooltip="New file"
        ).pack(side=tk.RIGHT, padx=(0, 4))

        self.folder_label = tk.Label(
            self, text="", bg=Palette.surface, fg=Palette.text, font=app._ui_bold, anchor="w"
        )
        self.folder_label.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(0, 8))

        # Empty state: shown until a folder is opened.
        self.empty = tk.Frame(self, bg=Palette.surface)
        tk.Label(
            self.empty, text="No folder open", bg=Palette.surface, fg=Palette.muted, font=app._ui
        ).pack(pady=(24, 4))
        tk.Label(
            self.empty,
            text="Open a folder to browse\nand edit its .echo files.",
            bg=Palette.surface,
            fg=Palette.faint,
            font=app._ui_small,
            justify=tk.CENTER,
        ).pack(pady=(0, 12))
        FlatButton(self.empty, "Open Folder…", app._open_folder, font=app._ui, primary=True).pack()

        self.body = tk.Frame(self, bg=Palette.surface)
        self.canvas = tk.Canvas(
            self.body,
            bg=Palette.surface,
            highlightthickness=0,
            bd=0,
            takefocus=True,
        )
        self._scrollbar = ttk.Scrollbar(
            self.body, orient=tk.VERTICAL, style="Echo.Vertical.TScrollbar", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self._scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas.bind("<Configure>", lambda _e: self._draw())
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        try:
            # Tk 9 on macOS reports trackpad two-finger scrolling as <TouchpadScroll>,
            # not <MouseWheel>; Tk 8.6 has no such event.
            self.canvas.bind("<TouchpadScroll>", self._on_touchpad)
        except tk.TclError:
            pass
        self.canvas.bind("<Button-4>", lambda _e: self._scroll_by(-3 * self.ROW))
        self.canvas.bind("<Button-5>", lambda _e: self._scroll_by(3 * self.ROW))
        self.canvas.bind("<Up>", lambda _e: self._move(-1))
        self.canvas.bind("<Down>", lambda _e: self._move(1))
        self.canvas.bind("<Right>", lambda _e: self._expand_selected(True))
        self.canvas.bind("<Left>", lambda _e: self._expand_selected(False))
        self.canvas.bind("<Return>", lambda _e: self._activate_selected())

        self.set_folder(None)

    # ----------------------------------------------------------------- folder

    def set_folder(self, folder: Path | None) -> None:
        self.folder = folder
        self._expanded.clear()
        self._listing.clear()
        self._selected = None
        if folder is None:
            self.folder_label.configure(text="")
            self.body.pack_forget()
            self.empty.pack(fill=tk.BOTH, expand=True)
            return
        self.folder_label.configure(text=folder.name or str(folder))
        self.empty.pack_forget()
        self.body.pack(fill=tk.BOTH, expand=True)
        self._rebuild()

    def refresh(self) -> None:
        if self.folder is None:
            return
        self._listing.clear()
        self._expanded = {path for path in self._expanded if path.is_dir()}
        self._rebuild()

    def _children(self, directory: Path) -> list[Path]:
        if directory not in self._listing:
            self._listing[directory] = list_directory(directory)
        return self._listing[directory]

    def _rebuild(self) -> None:
        self._rows = []
        if self.folder is not None:
            self._walk(self.folder, 0)
        self.canvas.configure(scrollregion=(0, 0, 1, max(len(self._rows), 1) * self.ROW))
        self._draw()

    def _walk(self, directory: Path, depth: int) -> None:
        for entry in self._children(directory):
            try:
                is_dir = entry.is_dir()
            except OSError:
                is_dir = False
            self._rows.append((entry, depth, is_dir))
            if is_dir and entry in self._expanded:
                self._walk(entry, depth + 1)

    # ---------------------------------------------------------------- drawing

    def _on_scroll(self, first: str, last: str) -> None:
        self._scrollbar.set(first, last)
        self._draw()

    def _draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        if self.folder is not None and not self._rows:
            canvas.create_text(
                18, 14, anchor="w", text="Empty folder", fill=Palette.faint, font=self._app._ui_small
            )
            return
        top = canvas.canvasy(0)
        first = max(int(top // self.ROW), 0)
        last = min(int((top + canvas.winfo_height()) // self.ROW) + 1, len(self._rows))
        for index in range(first, last):
            path, depth, is_dir = self._rows[index]
            y = index * self.ROW
            mid = y + self.ROW / 2
            if path == self._selected:
                canvas.create_rectangle(0, y, width, y + self.ROW, fill=Palette.selection, outline="")
            elif index == self._hover:
                canvas.create_rectangle(0, y, width, y + self.ROW, fill=Palette.surface_hi, outline="")
            x = 10 + depth * self.INDENT_PX
            # Indent guides: one faint line per open ancestor, through the chevron column.
            for level in range(depth):
                gx = 10 + level * self.INDENT_PX + 5
                canvas.create_line(gx, y, gx, y + self.ROW, fill="#4a556d")
            if is_dir:
                self._chevron(x + 5, mid, path in self._expanded)
                self._folder_icon(x + 16, mid, path in self._expanded)
            else:
                self._file_icon(x + 16, mid, path)
            canvas.create_text(
                x + 38,
                mid,
                anchor="w",
                text=path.name,
                fill=Palette.text if is_dir or path.suffix == ".echo" else Palette.muted,
                font=self._app._ui,
            )

    def _chevron(self, cx: float, cy: float, opened: bool) -> None:
        if opened:
            points = (cx - 3.5, cy - 2, cx + 3.5, cy - 2, cx, cy + 3)
        else:
            points = (cx - 2, cy - 3.5, cx - 2, cy + 3.5, cx + 3, cy)
        self.canvas.create_polygon(points, fill=Palette.muted, outline="")

    def _folder_icon(self, x: float, cy: float, opened: bool) -> None:
        c = self.canvas
        top = cy - 6
        color = self.FOLDER_OPEN if opened else self.FOLDER
        # Back panel with the tab, then the front face.
        c.create_polygon(
            x, top + 2, x + 5.5, top + 2, x + 7, top, x + 15, top, x + 15, top + 12, x, top + 12,
            fill=self.FOLDER, outline="",
        )  # fmt: skip
        if opened:
            c.create_polygon(
                x + 2.5, top + 5, x + 17, top + 5, x + 14.5, top + 12, x, top + 12,
                fill=color, outline="",
            )  # fmt: skip
        else:
            c.create_rectangle(x, top + 4.5, x + 15, top + 12, fill=color, outline="")

    def _file_icon(self, x: float, cy: float, path: Path) -> None:
        c = self.canvas
        suffix = path.suffix.lower()
        if suffix == ".echo":
            # The Echo mark itself, scaled to icon size.
            scale = 14 / 128
            for bx, by, height in EchoLogo.BARS:
                cx = x + 0.5 + (bx + 8) * scale
                c.create_line(
                    cx, cy - 7 + (by + 8) * scale, cx, cy - 7 + (by + height - 8) * scale,
                    width=16 * scale, capstyle=tk.ROUND, fill=Palette.accent_hi,
                )  # fmt: skip
            return
        data = suffix in (".json", ".yaml", ".yml", ".toml", ".csv")
        color = self.DATA if data else self.PAGE
        top = cy - 7
        c.create_polygon(
            x + 1.5, top, x + 9, top, x + 13.5, top + 4.5, x + 13.5, top + 14, x + 1.5, top + 14,
            fill="", outline=color, width=1.4,
        )  # fmt: skip
        c.create_polygon(x + 9, top, x + 9, top + 4.5, x + 13.5, top + 4.5, fill=color, outline=color)
        if data:
            # Square brackets mark structured data files.
            for edge, tip in ((x + 4, x + 6), (x + 11, x + 9)):
                c.create_line(tip, top + 6.5, edge, top + 6.5, edge, top + 12, tip, top + 12, fill=color, width=1)
        else:
            for offset in (7.5, 10, 12.5):
                c.create_line(x + 4, top + offset, x + 11, top + offset, fill=color, width=1)

    # ----------------------------------------------------------------- events

    def _row_at(self, y: float) -> int | None:
        index = int(self.canvas.canvasy(y) // self.ROW)
        return index if 0 <= index < len(self._rows) else None

    def _on_motion(self, event: tk.Event) -> None:
        index = self._row_at(event.y)
        if index != self._hover:
            self._hover = index
            self.canvas.configure(cursor="hand2" if index is not None else "")
            self._draw()

    def _on_leave(self, _event: tk.Event) -> None:
        if self._hover is not None:
            self._hover = None
            self._draw()

    def _scroll_by(self, pixels: float) -> None:
        total = len(self._rows) * self.ROW
        room = total - self.canvas.winfo_height()
        if room <= 0:
            return
        top = min(max(self.canvas.canvasy(0) + pixels, 0), room)
        self.canvas.yview_moveto(top / total)

    def _on_wheel(self, event: tk.Event) -> None:
        delta = event.delta
        # Windows sends multiples of 120; macOS mouse wheels send small, accelerated values.
        pixels = delta / 120 * self.ROW * 2 if abs(delta) >= 120 else delta * 8
        self._scroll_by(-pixels)

    def _on_touchpad(self, event: tk.Event) -> None:
        _dx, dy = self.tk.call("tk::PreciseScrollDeltas", event.delta)
        if dy:
            self._scroll_by(-int(dy))

    def _on_click(self, event: tk.Event) -> None:
        self.canvas.focus_set()
        index = self._row_at(event.y)
        if index is not None:
            self._activate(self._rows[index][0])

    def _activate(self, path: Path) -> None:
        self._selected = path
        if path.is_dir():
            self._set_open(path, path not in self._expanded)
        else:
            self._draw()
            self._app._open_from_explorer(path)

    def _set_open(self, path: Path, opened: bool) -> None:
        if opened:
            self._expanded.add(path)
        else:
            self._expanded.discard(path)
        self._rebuild()

    def _selected_index(self) -> int | None:
        for index, (path, _depth, _is_dir) in enumerate(self._rows):
            if path == self._selected:
                return index
        return None

    def _move(self, step: int) -> str:
        if not self._rows:
            return "break"
        current = self._selected_index()
        index = 0 if current is None else min(max(current + step, 0), len(self._rows) - 1)
        self._selected = self._rows[index][0]
        self._scroll_to(index)
        self._draw()
        return "break"

    def _expand_selected(self, opened: bool) -> str:
        if self._selected is not None and self._selected.is_dir():
            self._set_open(self._selected, opened)
        return "break"

    def _activate_selected(self) -> str:
        if self._selected is not None:
            self._activate(self._selected)
        return "break"

    def _scroll_to(self, index: int) -> None:
        top = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        row_top = index * self.ROW
        if row_top < top:
            self.canvas.yview_moveto(row_top / max(len(self._rows) * self.ROW, 1))
        elif row_top + self.ROW > top + height:
            target = row_top + self.ROW - height
            self.canvas.yview_moveto(target / max(len(self._rows) * self.ROW, 1))

    # -------------------------------------------------------------- selection

    def select(self, path: Path | None) -> None:
        """Highlight ``path`` in the tree, expanding its parent folders."""
        if self.folder is None or path is None or not is_inside(path, self.folder):
            self._selected = None
            self._draw()
            return
        try:
            relative = path.resolve().relative_to(self.folder.resolve())
        except (ValueError, OSError):
            return
        current = self.folder
        for part in relative.parts[:-1]:
            current = current / part
            self._expanded.add(current)
        target = self.folder / relative
        self._selected = target
        self._rebuild()
        index = self._selected_index()
        if index is not None:
            self._scroll_to(index)
            self._draw()

    def selected_directory(self) -> Path | None:
        """Folder to create a new file in: the selected folder, or the selected file's parent."""
        if self._selected is not None:
            return self._selected if self._selected.is_dir() else self._selected.parent
        return self.folder

    def _new_file(self) -> None:
        self._app._create_file(self.selected_directory())


class EditorText(tk.Text):
    """Text widget that emits <<Change>> on edits, cursor moves, and scrolls."""

    def __init__(self, master: tk.Misc, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self._proxy_target = f"{self._w}_actual"
        self.tk.call("rename", self._w, self._proxy_target)
        self.tk.createcommand(self._w, self._proxy)

    def _proxy(self, *args: str):
        try:
            result = self.tk.call((self._proxy_target,) + args)
        except tk.TclError:
            return None
        if args[0] in ("insert", "delete", "replace", "xview", "yview") or (
            args[:2] == ("mark", "set") and len(args) > 2 and args[2] == "insert"
        ):
            self.event_generate("<<Change>>", when="tail")
        return result


class LineNumbers(tk.Canvas):
    def __init__(self, master: tk.Misc, *, editor: tk.Text, font) -> None:
        super().__init__(
            master,
            width=GUTTER_WIDTH,
            bg=Palette.bg,
            highlightthickness=0,
            bd=0,
            takefocus=False,
        )
        self._editor = editor
        self._font = font
        self.error_line: int | None = None

    def set_font(self, font) -> None:
        self._font = font
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        current = int(self._editor.index(tk.INSERT).split(".")[0])
        index = self._editor.index("@0,0")
        while True:
            metrics = self._editor.dlineinfo(index)
            if metrics is None:
                break
            line = int(index.split(".")[0])
            if line == self.error_line:
                color = Palette.danger
                self.create_text(10, metrics[1], anchor="nw", text="●", font=self._font, fill=color)
            else:
                color = Palette.text if line == current else Palette.faint
            self.create_text(
                GUTTER_WIDTH - 14,
                metrics[1],
                anchor="ne",
                text=str(line),
                font=self._font,
                fill=color,
            )
            index = self._editor.index(f"{index}+1line")


class EchoIdeApp:
    def __init__(self, source_path: str | Path | None = None) -> None:
        self.root = tk.Tk()
        self.root.title(f"Echo IDE {__version__}")
        self.root.geometry("1040x720")
        self.root.minsize(820, 560)
        self.root.configure(bg=Palette.bg)
        try:
            self._icon = make_icon(128)  # keep a reference or Tk drops it
            self.root.iconphoto(True, self._icon)
        except tk.TclError:
            pass

        family, size = self._pick_font(MONO_FONTS, "Courier", 13 if IS_MAC else 11)
        self._default_code_size = size
        # Named fonts so zooming restyles every widget that uses them.
        self._mono = tkfont.Font(self.root, family=family, size=size)
        self._mono_small = tkfont.Font(self.root, family=family, size=size - 2)
        self._ui = self._pick_font(UI_FONTS, "Helvetica", 12 if IS_MAC else 9)
        self._ui_bold = (*self._ui, "bold")
        self._ui_small = (self._ui[0], self._ui[1] - 1)

        self.path: Path | None = None
        self.folder: Path | None = None
        self._sidebar_visible = True
        self._output_collapsed = False
        self._output_height = 210
        self._dirty = False
        self._running = False
        self._baseline = ""
        self._highlight_job: str | None = None
        self._events: queue.Queue[tuple] = queue.Queue()
        self._proc: subprocess.Popen[bytes] | None = None
        self._run_id = 0
        self._run_started = 0.0
        self._stopped = False
        self._stderr_text = ""
        self._saw_output = False
        self._timer_job: str | None = None

        self._style_scrollbars()
        self._build_menu()
        self._build_toolbar()
        self._build_status_bar()
        self._build_body()
        self._bind_keys()

        target = Path(source_path).expanduser().resolve() if source_path is not None else None
        if target is not None and target.is_dir():
            self._set_folder(target)
            self._load_text(STARTER)
        elif target is not None:
            self._open_path(target)
        else:
            self._load_text(STARTER)
        self._show_output_placeholder()

        self.root.protocol("WM_DELETE_WINDOW", self._on_quit)
        self.editor.focus_set()

    def run(self) -> None:
        self.root.mainloop()

    # ------------------------------------------------------------------ setup

    def _pick_font(self, candidates: tuple[str, ...], fallback: str, size: int) -> tuple[str, int]:
        available = set(tkfont.families(self.root))
        for name in candidates:
            if name in available:
                return (name, size)
        return (fallback, size)

    def _style_scrollbars(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Echo.Vertical.TScrollbar",
            gripcount=0,
            background=Palette.border,
            darkcolor=Palette.border,
            lightcolor=Palette.border,
            troughcolor=Palette.bg,
            bordercolor=Palette.bg,
            arrowcolor=Palette.bg,
            arrowsize=0,
            width=10,
        )
        style.map("Echo.Vertical.TScrollbar", background=[("active", Palette.surface_hi)])

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="New", command=self._new, accelerator=self._accel("N"))
        file_menu.add_command(label="Open File…", command=self._open, accelerator=self._accel("O"))
        file_menu.add_command(
            label="Open Folder…", command=self._open_folder, accelerator=self._accel("Shift+O")
        )
        file_menu.add_command(label="Save", command=self._save, accelerator=self._accel("S"))
        file_menu.add_command(label="Save As…", command=self._save_as)
        file_menu.add_separator()
        file_menu.add_command(label="Quit", command=self._on_quit, accelerator=self._accel("Q"))
        menubar.add_cascade(label="File", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Undo", command=lambda: self._edit("<<Undo>>"), accelerator=self._accel("Z"))
        edit_menu.add_command(
            label="Redo", command=lambda: self._edit("<<Redo>>"), accelerator=self._accel("Shift+Z")
        )
        edit_menu.add_separator()
        edit_menu.add_command(
            label="Toggle Comment", command=self._toggle_comment, accelerator=self._accel("/")
        )
        edit_menu.add_command(label="Indent", command=self._indent_lines, accelerator="Tab")
        edit_menu.add_command(label="Outdent", command=self._dedent_lines, accelerator="Shift+Tab")
        edit_menu.add_command(label="Go to Line…", command=self._goto_line, accelerator=self._accel("L"))
        menubar.add_cascade(label="Edit", menu=edit_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(
            label="Toggle Explorer", command=self._toggle_sidebar, accelerator=self._accel("B")
        )
        view_menu.add_command(
            label="Toggle Output", command=self._toggle_output, accelerator=self._accel("J")
        )
        view_menu.add_separator()
        view_menu.add_command(label="Zoom In", command=lambda: self._zoom(1), accelerator=self._accel("+"))
        view_menu.add_command(label="Zoom Out", command=lambda: self._zoom(-1), accelerator=self._accel("-"))
        view_menu.add_command(label="Actual Size", command=lambda: self._zoom(0), accelerator=self._accel("0"))
        menubar.add_cascade(label="View", menu=view_menu)

        run_menu = tk.Menu(menubar, tearoff=0)
        run_menu.add_command(label="Run", command=self._run, accelerator=self._accel("R"))
        run_menu.add_command(label="Stop", command=self._stop, accelerator=self._accel("."))
        run_menu.add_separator()
        run_menu.add_command(label="Clear Output", command=self._clear_output, accelerator=self._accel("K"))
        menubar.add_cascade(label="Run", menu=run_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Keyboard Shortcuts", command=self._show_shortcuts, accelerator="F1")
        help_menu.add_command(label="Documentation", command=self._open_docs)
        help_menu.add_separator()
        help_menu.add_command(label="About Echo IDE", command=self._show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.root.config(menu=menubar)

    def _accel(self, key: str) -> str:
        return f"Cmd+{key}" if IS_MAC else f"Ctrl+{key}"

    def _edit(self, virtual_event: str) -> None:
        try:
            self.editor.event_generate(virtual_event)
        except tk.TclError:
            pass

    def _build_toolbar(self) -> None:
        bar = tk.Frame(self.root, bg=Palette.surface)
        bar.pack(side=tk.TOP, fill=tk.X)
        inner = tk.Frame(bar, bg=Palette.surface)
        inner.pack(fill=tk.X, padx=16, pady=10)

        brand = tk.Frame(inner, bg=Palette.surface)
        brand.pack(side=tk.LEFT, padx=(0, 18))
        EchoLogo(brand, 24, bg=Palette.surface, color=Palette.accent_hi).pack(side=tk.LEFT)
        tk.Label(
            brand,
            text="Echo",
            bg=Palette.surface,
            fg=Palette.text,
            font=(self._ui[0], self._ui[1] + 4, "bold"),
            padx=9,
        ).pack(side=tk.LEFT)
        tk.Label(
            brand,
            text=f"v{__version__}",
            bg=Palette.surface_hi,
            fg=Palette.muted,
            font=self._ui_small,
            padx=7,
            pady=1,
        ).pack(side=tk.LEFT)

        self.run_button = FlatButton(
            inner,
            RUN_LABEL,
            self._toggle_run,
            font=self._ui_bold,
            primary=True,
            padx=18,
            pady=7,
            tooltip=f"Run ({MOD_LABEL}R or F5) · Stop ({MOD_LABEL}.)",
        )
        self.run_button.pack(side=tk.LEFT)
        tk.Frame(inner, bg=Palette.border, width=1, height=22).pack(side=tk.LEFT, padx=14)
        for label, command, key in (
            ("New", self._new, "N"),
            ("Open", self._open, "O"),
            ("Folder", self._open_folder, "Shift+O"),
            ("Save", self._save, "S"),
        ):
            FlatButton(
                inner,
                label,
                command,
                font=self._ui,
                pady=7,
                tooltip=f"{label} ({MOD_LABEL}{key})",
            ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Frame(self.root, bg=Palette.border, height=1).pack(side=tk.TOP, fill=tk.X)

        # Tab strip: the open file, with an accent underline and a dot when unsaved.
        strip = tk.Frame(self.root, bg=Palette.surface)
        strip.pack(side=tk.TOP, fill=tk.X)
        tab = tk.Frame(strip, bg=Palette.bg)
        tab.pack(side=tk.LEFT, padx=(12, 0))
        self.file_chip = tk.Label(
            tab,
            text="untitled.echo",
            bg=Palette.bg,
            fg=Palette.text,
            font=self._ui,
            padx=14,
            pady=7,
        )
        self.file_chip.pack(side=tk.TOP)
        tk.Frame(tab, bg=Palette.accent, height=2).pack(side=tk.BOTTOM, fill=tk.X)

    def _build_body(self) -> None:
        self.main_pane = tk.PanedWindow(
            self.root,
            orient=tk.HORIZONTAL,
            bg=Palette.border,
            sashwidth=1,
            sashrelief=tk.FLAT,
            bd=0,
            handlesize=0,
            handlepad=0,
        )
        self.main_pane.pack(fill=tk.BOTH, expand=True)
        self.explorer = Explorer(self.main_pane, self)
        self.main_pane.add(self.explorer, minsize=160, width=250, stretch="never")

        self.vpanes = panes = tk.PanedWindow(
            self.main_pane,
            orient=tk.VERTICAL,
            bg=Palette.border,
            sashwidth=5,
            sashrelief=tk.FLAT,
            bd=0,
            handlesize=0,
            handlepad=0,
        )
        self.main_pane.add(panes, minsize=420, stretch="always")
        panes.add(self._build_editor_pane(panes), minsize=180, stretch="always")
        self.output_frame = self._build_output_pane(panes)
        panes.add(self.output_frame, minsize=OUTPUT_MIN_HEIGHT, stretch="never", height=210)

    def _build_editor_pane(self, master: tk.Misc) -> tk.Frame:
        frame = tk.Frame(master, bg=Palette.bg)
        self.editor = EditorText(
            frame,
            wrap=tk.NONE,
            undo=True,
            font=self._mono,
            bg=Palette.bg,
            fg=Palette.text,
            insertbackground=Palette.accent,
            insertwidth=2,
            selectbackground=Palette.selection,
            selectforeground=Palette.text,
            inactiveselectbackground=Palette.selection,
            highlightthickness=0,
            bd=0,
            padx=12,
            pady=10,
            spacing1=2,
            spacing3=2,
            tabs=self._mono.measure(INDENT),
        )
        self.gutter = LineNumbers(frame, editor=self.editor, font=self._mono_small)
        scrollbar = ttk.Scrollbar(
            frame,
            orient=tk.VERTICAL,
            style="Echo.Vertical.TScrollbar",
            command=self.editor.yview,
        )
        self.editor.configure(yscrollcommand=scrollbar.set)

        self.gutter.pack(side=tk.LEFT, fill=tk.Y)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.editor.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.editor.tag_configure("current_line", background=Palette.line_highlight)
        for tag, color in (
            ("comment", Palette.comment),
            ("string", Palette.string),
            ("number", Palette.number),
            ("keyword", Palette.keyword),
            ("type", Palette.type_name),
            ("builtin", Palette.builtin),
            ("call", Palette.call),
        ):
            self.editor.tag_configure(tag, foreground=color)
        self.editor.tag_configure("error_line", background=Palette.error_line)
        self.editor.tag_lower("error_line")
        self.editor.tag_lower("current_line")

        self.editor.bind("<<Change>>", self._on_change)
        self.editor.bind("<<Modified>>", self._on_modified)
        self.editor.bind("<Configure>", lambda _e: self.gutter.redraw())
        self.editor.bind("<Tab>", self._on_tab)
        self.editor.bind("<Shift-Tab>", self._on_shift_tab)
        # X11 reports Shift+Tab as ISO_Left_Tab; Tk on macOS/Windows has no such keysym.
        try:
            self.editor.bind("<ISO_Left_Tab>", self._on_shift_tab)
        except tk.TclError:
            pass
        self.editor.bind("<Return>", self._on_return)
        self.editor.bind("<BackSpace>", self._on_backspace)
        self.editor.bind("<KeyRelease-braceright>", self._on_close_brace)
        return frame

    def _build_output_pane(self, master: tk.Misc) -> tk.Frame:
        frame = tk.Frame(master, bg=Palette.surface)

        header = tk.Frame(frame, bg=Palette.surface)
        header.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(8, 6))
        self.output_header = header
        title = tk.Label(
            header, text="OUTPUT", bg=Palette.surface, fg=Palette.muted, font=self._ui_bold
        )
        title.pack(side=tk.LEFT)
        for widget in (header, title):
            widget.bind("<Double-Button-1>", lambda _e: self._toggle_output())
        title.bind("<Button-1>", lambda _e: self._toggle_output())
        self.status_pill = tk.Label(
            header,
            text="● Ready",
            bg=Palette.surface_hi,
            fg=Palette.muted,
            font=self._ui,
            padx=10,
            pady=2,
        )
        self.status_pill.pack(side=tk.LEFT, padx=12)
        FlatButton(
            header,
            "Clear",
            self._clear_output,
            font=self._ui,
            padx=10,
            pady=3,
            tooltip=f"Clear output ({MOD_LABEL}K)",
        ).pack(side=tk.RIGHT)
        self.output_toggle = FlatButton(
            header,
            "▾",
            self._toggle_output,
            font=self._ui,
            padx=9,
            pady=3,
            tooltip=f"Collapse output ({MOD_LABEL}J)",
        )
        self.output_toggle.pack(side=tk.RIGHT, padx=(0, 6))

        body = tk.Frame(frame, bg=Palette.surface)
        body.pack(fill=tk.BOTH, expand=True)
        self.output_body = body

        # Console input for ask() / readLine(); shown while a program runs.
        self.input_row = tk.Frame(frame, bg=Palette.surface_hi)
        tk.Frame(self.input_row, bg=Palette.border, height=1).pack(side=tk.TOP, fill=tk.X)
        tk.Label(
            self.input_row, text="›", bg=Palette.surface_hi, fg=Palette.accent, font=self._mono_small
        ).pack(side=tk.LEFT, padx=(14, 6), pady=6)
        tk.Label(
            self.input_row,
            text="Enter sends a line · Ctrl+D ends input",
            bg=Palette.surface_hi,
            fg=Palette.faint,
            font=self._ui_small,
        ).pack(side=tk.RIGHT, padx=(6, 14))
        self.input_entry = tk.Entry(
            self.input_row,
            font=self._mono_small,
            bg=Palette.surface_hi,
            fg=Palette.text,
            insertbackground=Palette.accent,
            selectbackground=Palette.selection,
            relief=tk.FLAT,
            highlightthickness=0,
            bd=0,
        )
        self.input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=6)
        self.input_entry.bind("<Return>", self._submit_input)
        self.input_entry.bind("<Control-d>", self._submit_eof)

        # Gray placeholder: a label laid over the empty entry (Tk entries have none).
        # It starts a few pixels in so the text cursor stays visible before it.
        self._input_value = tk.StringVar(master=self.root)
        self.input_entry.configure(textvariable=self._input_value)
        self._input_placeholder = tk.Label(
            self.input_entry,
            text="Type a line for the program and press Enter…",
            bg=Palette.surface_hi,
            fg=Palette.faint,
            font=self._mono_small,
            bd=0,
            padx=0,
            pady=0,
            cursor="xterm",
        )
        self._input_placeholder.bind("<Button-1>", lambda _e: self.input_entry.focus_set())
        self._input_value.trace_add("write", lambda *_: self._sync_input_placeholder())
        self._sync_input_placeholder()

        self.output = tk.Text(
            body,
            wrap=tk.WORD,
            font=self._mono_small,
            bg=Palette.surface,
            fg=Palette.text,
            insertbackground=Palette.accent,
            selectbackground=Palette.selection,
            highlightthickness=0,
            bd=0,
            padx=14,
            pady=4,
            state=tk.DISABLED,
        )
        scrollbar = ttk.Scrollbar(
            body, orient=tk.VERTICAL, style="Echo.Vertical.TScrollbar", command=self.output.yview
        )
        self.output.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.output.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.output.tag_configure("stderr", foreground=Palette.danger)
        self.output.tag_configure("meta", foreground=Palette.faint)
        self.output.tag_configure("typed", foreground=Palette.accent)
        self.output.tag_configure("location", foreground=Palette.danger_hi, underline=True)
        self.output.tag_bind("location", "<Button-1>", self._on_location_click)
        self.output.tag_bind("location", "<Enter>", lambda _e: self.output.configure(cursor="hand2"))
        self.output.tag_bind("location", "<Leave>", lambda _e: self.output.configure(cursor=""))
        return frame

    def _build_status_bar(self) -> None:
        tk.Frame(self.root, bg=Palette.border, height=1).pack(side=tk.BOTTOM, fill=tk.X)
        bar = tk.Frame(self.root, bg=Palette.surface)
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        self.status_path = tk.Label(
            bar, text="untitled.echo", bg=Palette.surface, fg=Palette.muted, font=self._ui
        )
        self.status_path.pack(side=tk.LEFT, padx=14, pady=5)
        tk.Label(
            bar, text="Spaces: 4   UTF-8", bg=Palette.surface, fg=Palette.faint, font=self._ui
        ).pack(side=tk.RIGHT, padx=(0, 14))
        self.status_caret = tk.Label(
            bar, text="Ln 1, Col 1", bg=Palette.surface, fg=Palette.muted, font=self._ui
        )
        self.status_caret.pack(side=tk.RIGHT, padx=14)

    def _bind_keys(self) -> None:
        bindings = {
            "n": self._new,
            "o": self._open,
            "s": self._save,
            "r": self._run,
            "q": self._on_quit,
            "O": self._open_folder,
            "b": self._toggle_sidebar,
            "k": self._clear_output,
            "j": self._toggle_output,
            "l": self._goto_line,
            "period": self._stop,
            "slash": self._toggle_comment,
            "plus": lambda: self._zoom(1),
            "equal": lambda: self._zoom(1),
            "minus": lambda: self._zoom(-1),
            "0": lambda: self._zoom(0),
        }
        for key, command in bindings.items():
            for modifier in ("Control", "Command"):
                sequence = f"<{modifier}-{key}>"
                handler = lambda _e, c=command: self._shortcut(c)  # noqa: E731
                self.root.bind_all(sequence, handler)
                # Widget-level too: Text/Entry class bindings (Ctrl+K kill line,
                # Ctrl+O open line, Ctrl+/ select all) would otherwise run first.
                for widget in (self.editor, self.output, self.input_entry):
                    widget.bind(sequence, handler)
        self.root.bind_all("<F5>", lambda _e: self._shortcut(self._run))
        self.root.bind_all("<F1>", lambda _e: self._shortcut(self._show_shortcuts))
        self.root.bind_all("<Shift-F5>", lambda _e: self._shortcut(self._stop))

    def _shortcut(self, command) -> str:
        command()
        return "break"

    # ------------------------------------------------------------------ editor

    def _load_text(self, text: str) -> None:
        self.editor.delete("1.0", tk.END)
        self.editor.insert("1.0", text)
        self.editor.edit_reset()
        self.editor.edit_modified(False)
        self._baseline = text
        self._dirty = False
        self._refresh_labels()
        self._highlight()
        self.gutter.redraw()

    def _editor_text(self) -> str:
        return self.editor.get("1.0", "end-1c")

    def _on_change(self, _event: tk.Event | None = None) -> None:
        self.gutter.redraw()
        line, column = self.editor.index(tk.INSERT).split(".")
        self.status_caret.configure(text=f"Ln {line}, Col {int(column) + 1}")
        self.editor.tag_remove("current_line", "1.0", tk.END)
        self.editor.tag_add("current_line", "insert linestart", "insert lineend+1c")

    def _on_modified(self, _event: tk.Event | None = None) -> None:
        if not self.editor.edit_modified():
            return
        self.editor.edit_modified(False)
        self._dirty = self._editor_text() != self._baseline
        self._refresh_labels()
        self._schedule_highlight()
        self._clear_error_marker()

    def _selected_lines(self) -> tuple[int, int] | None:
        ranges = self.editor.tag_ranges("sel")
        if not ranges:
            return None
        first, last = str(ranges[0]), str(ranges[-1])
        start = int(first.split(".")[0])
        end = int(last.split(".")[0])
        # A selection ending at column 0 does not include that line.
        if end > start and last.endswith(".0"):
            end -= 1
        return start, end

    def _current_lines(self) -> tuple[int, int]:
        selected = self._selected_lines()
        if selected is not None:
            return selected
        line = int(self.editor.index(tk.INSERT).split(".")[0])
        return line, line

    def _edit_group(self, change) -> None:
        self.editor.configure(autoseparators=False)
        self.editor.edit_separator()
        try:
            change()
        finally:
            self.editor.edit_separator()
            self.editor.configure(autoseparators=True)

    def _indent_lines(self) -> None:
        start, end = self._current_lines()

        def change() -> None:
            for line in range(start, end + 1):
                self.editor.insert(f"{line}.0", INDENT)

        self._edit_group(change)

    def _dedent_lines(self) -> None:
        start, end = self._current_lines()

        def change() -> None:
            for line in range(start, end + 1):
                text = self.editor.get(f"{line}.0", f"{line}.end")
                remove = len(text) - len(text.lstrip(" "))
                remove = min(remove, len(INDENT))
                if remove:
                    self.editor.delete(f"{line}.0", f"{line}.{remove}")

        self._edit_group(change)

    def _toggle_comment(self) -> None:
        start, end = self._current_lines()
        lines = [self.editor.get(f"{n}.0", f"{n}.end") for n in range(start, end + 1)]
        code = [text for text in lines if text.strip()]
        if not code:
            return
        uncomment = all(text.lstrip().startswith("//") for text in code)
        column = min(len(text) - len(text.lstrip(" ")) for text in code)

        def change() -> None:
            for offset, text in enumerate(lines):
                if not text.strip():
                    continue
                line = start + offset
                if uncomment:
                    at = len(text) - len(text.lstrip(" "))
                    width = 3 if text[at:].startswith("// ") else 2
                    self.editor.delete(f"{line}.{at}", f"{line}.{at + width}")
                else:
                    self.editor.insert(f"{line}.{column}", "// ")

        self._edit_group(change)

    def _on_tab(self, _event: tk.Event) -> str:
        if self._selected_lines() is not None:
            self._indent_lines()
        else:
            column = int(self.editor.index(tk.INSERT).split(".")[1])
            self.editor.insert(tk.INSERT, " " * (len(INDENT) - column % len(INDENT)))
        return "break"

    def _on_shift_tab(self, _event: tk.Event) -> str:
        self._dedent_lines()
        return "break"

    def _on_backspace(self, _event: tk.Event) -> str | None:
        if self._selected_lines() is not None:
            return None
        before = self.editor.get("insert linestart", "insert")
        # Inside leading whitespace, step back to the previous indent stop.
        if before and not before.strip(" "):
            width = len(before) % len(INDENT) or len(INDENT)
            self.editor.delete(f"insert-{width}c", "insert")
            return "break"
        return None

    def _on_close_brace(self, _event: tk.Event) -> None:
        before = self.editor.get("insert linestart", "insert-1c")
        if before and not before.strip(" ") and len(before) >= len(INDENT):
            self.editor.delete("insert linestart", f"insert linestart+{len(INDENT)}c")

    def _on_return(self, _event: tk.Event) -> str:
        line = self.editor.get("insert linestart", "insert")
        indent = line[: len(line) - len(line.lstrip(" "))]
        after = self.editor.get("insert", "insert lineend")
        if line.rstrip().endswith("{"):
            if after.strip().startswith("}"):
                # Between braces: open an indented line and push "}" below it.
                self.editor.insert(tk.INSERT, f"\n{indent}{INDENT}")
                self.editor.mark_set("brace_return", tk.INSERT)
                self.editor.mark_gravity("brace_return", tk.LEFT)
                self.editor.insert(tk.INSERT, f"\n{indent}")
                self.editor.mark_set(tk.INSERT, "brace_return")
                self.editor.see(tk.INSERT)
                return "break"
            indent += INDENT
        self.editor.insert(tk.INSERT, f"\n{indent}")
        self.editor.see(tk.INSERT)
        return "break"

    def _goto_line(self) -> None:
        total = int(self.editor.index("end-1c").split(".")[0])
        line = simpledialog.askinteger(
            "Go to Line", f"Line number (1–{total}):", parent=self.root, minvalue=1, maxvalue=total
        )
        if line is not None:
            self._focus_line(line)

    def _focus_line(self, line: int, column: int = 0) -> None:
        self.editor.mark_set(tk.INSERT, f"{line}.{column}")
        self.editor.see(tk.INSERT)
        self.editor.focus_set()
        self._on_change()

    def _zoom(self, step: int) -> None:
        size = self._default_code_size if step == 0 else self._mono.cget("size") + step
        size = max(MIN_FONT, min(MAX_FONT, size))
        self._mono.configure(size=size)
        self._mono_small.configure(size=max(MIN_FONT, size - 2))
        self.editor.configure(tabs=self._mono.measure(INDENT))
        self.gutter.redraw()

    def _schedule_highlight(self) -> None:
        if self._highlight_job is not None:
            self.root.after_cancel(self._highlight_job)
        self._highlight_job = self.root.after(120, self._highlight)

    def _highlight(self) -> None:
        self._highlight_job = None
        source = self._editor_text()
        for tag in ("comment", "string", "number", "keyword", "type", "builtin", "call"):
            self.editor.tag_remove(tag, "1.0", tk.END)
        if len(source) > MAX_HIGHLIGHT_CHARS:
            return
        builtins = builtin_names()
        for match in _SYNTAX_RE.finditer(source):
            kind = match.lastgroup
            if kind == "name":
                word = match.group()
                if word in KEYWORDS:
                    kind = "keyword"
                elif word in TYPE_NAMES:
                    kind = "type"
                elif word in builtins:
                    kind = "builtin"
                elif source[match.end() :].lstrip(" ").startswith("("):
                    kind = "call"
                else:
                    continue
            start = self.editor.index(f"1.0+{match.start()}c")
            end = self.editor.index(f"1.0+{match.end()}c")
            self.editor.tag_add(kind, start, end)

    # -------------------------------------------------------------------- file

    def _refresh_labels(self) -> None:
        name = self.path.name if self.path else "untitled.echo"
        mark = " •" if self._dirty else ""
        where = f" — {self.folder.name}" if self.folder is not None else ""
        self.root.title(f"Echo IDE — {name}{mark}{where}")
        self.file_chip.configure(text=f"{name}{mark}")
        self.status_path.configure(text=str(self.path) if self.path else "untitled.echo")

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        return messagebox.askyesno("Unsaved changes", "Discard unsaved changes?", parent=self.root)

    def _new(self) -> None:
        if not self._confirm_discard():
            return
        self.path = None
        self._load_text(STARTER)
        self.explorer.select(None)

    def _open(self) -> None:
        if not self._confirm_discard():
            return
        chosen = filedialog.askopenfilename(
            parent=self.root,
            title="Open Echo file",
            initialdir=str(self._dialog_dir()),
            filetypes=[("Echo files", "*.echo"), ("All files", "*.*")],
        )
        if chosen:
            self._open_path(Path(chosen))

    def _dialog_dir(self) -> Path:
        if self.folder is not None:
            return self.folder
        if self.path is not None:
            return self.path.parent
        return Path.home()

    def _open_path(self, path: Path) -> None:
        try:
            if path.stat().st_size > MAX_OPEN_BYTES:
                raise OSError(f"{path.name} is larger than {MAX_OPEN_BYTES // (1024 * 1024)} MB.")
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            messagebox.showerror("Open failed", f"{path.name} is not a UTF-8 text file.", parent=self.root)
            return
        except OSError as exc:
            messagebox.showerror("Open failed", str(exc), parent=self.root)
            return
        self.path = path
        if self.folder is None or not is_inside(path, self.folder):
            self._set_folder(path.parent)
        self._load_text(text)
        self.explorer.select(path)

    # --------------------------------------------------------------- explorer

    def _set_folder(self, folder: Path | None) -> None:
        self.folder = folder
        self.explorer.set_folder(folder)
        if folder is not None and not self._sidebar_visible:
            self._toggle_sidebar()

    def _open_folder(self) -> None:
        chosen = filedialog.askdirectory(
            parent=self.root, title="Open folder", initialdir=str(self._dialog_dir()), mustexist=True
        )
        if chosen:
            self._set_folder(Path(chosen))
            self.explorer.select(self.path)
            self._refresh_labels()

    def _toggle_sidebar(self) -> None:
        if self._sidebar_visible:
            self.main_pane.forget(self.explorer)
        else:
            self.main_pane.add(
                self.explorer, before=self.main_pane.panes()[0], minsize=160, width=250, stretch="never"
            )
        self._sidebar_visible = not self._sidebar_visible

    def _open_from_explorer(self, path: Path) -> None:
        if path == self.path:
            return
        if not self._confirm_discard():
            self.explorer.select(self.path)
            return
        self._open_path(path)

    def _create_file(self, directory: Path | None) -> None:
        if directory is None:
            self._open_folder()
            return
        name = simpledialog.askstring("New file", f"File name (in {directory.name}):", parent=self.root)
        if name is None:
            return
        try:
            path = new_file_path(directory, name)
            path.touch(exist_ok=False)
        except (ValueError, OSError) as exc:
            messagebox.showerror("New file", str(exc), parent=self.root)
            return
        self.explorer.refresh()
        if self._confirm_discard():
            self._open_path(path)

    def _save(self) -> None:
        if self.path is None:
            self._save_as()
            return
        self._write_path(self.path)

    def _save_as(self) -> None:
        chosen = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save Echo file",
            initialdir=str(self._dialog_dir()),
            defaultextension=".echo",
            filetypes=[("Echo files", "*.echo"), ("All files", "*.*")],
        )
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix == "":
            path = path.with_suffix(".echo")
        self._write_path(path)

    def _write_path(self, path: Path) -> None:
        text = self._editor_text()
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.root)
            return
        self.path = path
        self._baseline = text
        self._dirty = False
        self._refresh_labels()
        if self.folder is not None and is_inside(path, self.folder):
            self.explorer.refresh()
            self.explorer.select(path)

    # --------------------------------------------------------------------- run

    def _set_status(self, text: str, color: str) -> None:
        self.status_pill.configure(text=f"● {text}", fg=color)

    def _clear_output(self) -> None:
        self.output.configure(state=tk.NORMAL)
        self.output.delete("1.0", tk.END)
        self.output.configure(state=tk.DISABLED)
        if not self._running:
            self._set_status("Ready", Palette.muted)

    def _show_output_placeholder(self) -> None:
        self._write_output(
            f"Press ▶ Run ({MOD_LABEL}R or F5) to run your program. Help → Keyboard Shortcuts (F1) lists everything.\n",
            "meta",
        )

    def _write_output(self, text: str, tag: str | None = None) -> None:
        self.output.configure(state=tk.NORMAL)
        self.output.insert(tk.END, text, tag or ())
        self.output.see(tk.END)
        self.output.configure(state=tk.DISABLED)

    def _toggle_run(self) -> None:
        if self._running:
            self._stop()
        else:
            self._run()

    def _child_command(self, source_file: str) -> tuple[list[str], dict[str, str], Path | None]:
        path = self.path
        command = [
            sys.executable,
            "-u",
            "-m",
            "echo.ide.child",
            source_file,
            str(path) if path else "<ide>",
        ]
        if path is not None and path.is_file():
            command.append(str(path))
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        # Make sure the child imports this same echo package, even from a source checkout.
        package_root = str(Path(echo.__file__).resolve().parent.parent)
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = os.pathsep.join([package_root, existing]) if existing else package_root
        cwd = path.parent if path is not None and path.parent.is_dir() else None
        return command, env, cwd

    def _run(self) -> None:
        if self._running:
            return
        source = self._editor_text()

        # Imports resolve from disk, so the file must match the buffer.
        if _IMPORT_RE.search(source) and self._dirty:
            self._save()
            if self._dirty:
                return

        try:
            fd, source_file = tempfile.mkstemp(prefix="echo-ide-", suffix=".echo")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(source)
        except OSError as exc:
            messagebox.showerror("Run failed", f"Could not write a temporary file: {exc}", parent=self.root)
            return

        command, env, cwd = self._child_command(source_file)
        try:
            proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=env,
                bufsize=0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            os.unlink(source_file)
            messagebox.showerror("Run failed", f"Could not start Python: {exc}", parent=self.root)
            return

        self._proc = proc
        self._running = True
        self._stopped = False
        self._stderr_text = ""
        self._saw_output = False
        self._run_started = time.perf_counter()
        self._clear_output()
        self._clear_error_marker()
        self.run_button.restyle(STOP_LABEL, Palette.danger, Palette.danger_hi)
        self._set_output_collapsed(False)  # a run's output (and input line) must be visible
        self.input_row.pack(side=tk.BOTTOM, fill=tk.X, before=self.output_body)
        self.input_entry.delete(0, tk.END)
        self.input_entry.focus_set()  # programs usually ask for input right away
        self._tick_timer()

        events = self._events

        def read(stream, tag: str | None) -> None:
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            while True:
                chunk = stream.read(4096)  # unbuffered pipe: returns as soon as data arrives
                if not chunk:
                    break
                text = decoder.decode(chunk)
                if text:
                    events.put(("out", text, tag))
            text = decoder.decode(b"", final=True)
            if text:
                events.put(("out", text, tag))

        readers = [
            threading.Thread(target=read, args=(proc.stdout, None), daemon=True),
            threading.Thread(target=read, args=(proc.stderr, "stderr"), daemon=True),
        ]

        def wait() -> None:
            for reader in readers:
                reader.join()
            code = proc.wait()
            try:
                os.unlink(source_file)
            except OSError:
                pass
            events.put(("done", code, time.perf_counter() - self._run_started))

        for reader in readers:
            reader.start()
        threading.Thread(target=wait, daemon=True).start()
        self._poll_run()

    def _stop(self) -> None:
        if not self._running or self._proc is None:
            return
        self._stopped = True
        self._set_status("Stopping…", Palette.muted)
        try:
            self._proc.kill()
        except OSError:
            pass

    def _tick_timer(self) -> None:
        self._timer_job = None
        if not self._running or self._stopped:
            return
        elapsed = time.perf_counter() - self._run_started
        self._set_status(f"Running… {elapsed:.1f}s", Palette.accent)
        self._timer_job = self.root.after(100, self._tick_timer)

    def _poll_run(self) -> None:
        # Tk calls must stay on the UI thread, so worker threads hand events over a queue.
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "out":
                _, text, tag = event
                self._saw_output = True
                if tag == "stderr":
                    self._stderr_text += text
                self._write_output(text, tag)
            elif event[0] == "done":
                self._on_run_done(event[1], event[2])
                return
        if self._running:
            self.root.after(30, self._poll_run)

    def _sync_input_placeholder(self) -> None:
        if self._input_value.get():
            self._input_placeholder.place_forget()
        else:
            self._input_placeholder.place(x=6, rely=0.5, anchor="w")

    def _submit_input(self, _event: tk.Event | None = None) -> str:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.stdin.closed:
            return "break"
        line = self.input_entry.get()
        self.input_entry.delete(0, tk.END)
        self._write_output(line + "\n", "typed")
        try:
            proc.stdin.write((line + "\n").encode("utf-8"))
            proc.stdin.flush()
        except OSError:
            pass  # the program already exited; its "done" event is on the way
        return "break"

    def _submit_eof(self, _event: tk.Event | None = None) -> str:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.stdin.closed:
            return "break"
        self._write_output("^D\n", "meta")
        try:
            proc.stdin.close()
        except OSError:
            pass
        return "break"

    def _on_run_done(self, code: int, elapsed: float) -> None:
        self._running = False
        self._proc = None
        if self._timer_job is not None:
            self.root.after_cancel(self._timer_job)
            self._timer_job = None
        had_input_focus = self.root.focus_get() is self.input_entry
        self.input_row.pack_forget()
        self.run_button.restyle(RUN_LABEL, Palette.accent, Palette.accent_hi)
        if had_input_focus:
            self.editor.focus_set()

        if code != 0 and not self._stopped:
            self._set_output_collapsed(False)  # show the error that ended the run
        if self._stopped:
            self._write_output("\n■ Stopped\n", "meta")
            self._set_status(f"Stopped after {elapsed:.1f}s", Palette.muted)
            return
        if not self._saw_output:
            self._write_output("(no output)\n", "meta")
        if code == 0:
            self._set_status(f"Finished in {elapsed:.2f}s", Palette.success)
        else:
            self._set_status(f"Exited with code {code}", Palette.danger)
        self._mark_error_locations()

    # ----------------------------------------------------------- output panel

    def _toggle_output(self) -> None:
        self._set_output_collapsed(not self._output_collapsed)

    def _set_output_collapsed(self, collapsed: bool) -> None:
        """Fold the output panel down to its header bar, or restore it."""
        if collapsed == self._output_collapsed:
            return
        panes = self.vpanes
        self.root.update_idletasks()
        if collapsed:
            self._output_height = max(
                panes.winfo_height() - panes.sash_coord(0)[1], OUTPUT_MIN_HEIGHT
            )
            self.output_body.pack_forget()
            self.input_row.pack_forget()
            self.output_toggle.restyle("▴", Palette.surface_hi, Palette.border)
            self.output_toggle_tip("Expand output")
            self.root.update_idletasks()
            bar = self.output_header.winfo_reqheight() + 14
            panes.paneconfigure(self.output_frame, minsize=bar)
            self._place_output_sash(bar)
        else:
            panes.paneconfigure(self.output_frame, minsize=OUTPUT_MIN_HEIGHT)
            self.output_body.pack(fill=tk.BOTH, expand=True)
            if self._running:
                self.input_row.pack(side=tk.BOTTOM, fill=tk.X, before=self.output_body)
            self.output_toggle.restyle("▾", Palette.surface_hi, Palette.border)
            self.output_toggle_tip(f"Collapse output ({MOD_LABEL}J)")
            self._place_output_sash(self._output_height)
        self._output_collapsed = collapsed

    def _place_output_sash(self, output_height: int) -> None:
        # The paned window re-lays itself out after the body is packed or
        # forgotten and would undo an immediate placement, so wait for it.
        def place() -> None:
            self.root.update_idletasks()
            self.vpanes.sash_place(0, 0, max(self.vpanes.winfo_height() - output_height, 0))

        self.root.after(30, place)

    def output_toggle_tip(self, text: str) -> None:
        self.output_toggle.set_tooltip(text)

    # ------------------------------------------------------------------- help

    # "{M}" stands for Cmd (macOS) or Ctrl (elsewhere).
    SHORTCUT_GROUPS = (
        (
            "Run",
            (
                ("Run program", "{M}R  /  F5"),
                ("Stop program", "{M}.  /  Shift+F5"),
                ("Clear output", "{M}K"),
            ),
        ),
        (
            "File",
            (
                ("New", "{M}N"),
                ("Open file", "{M}O"),
                ("Open folder", "{M}Shift+O"),
                ("Save", "{M}S"),
                ("Quit", "{M}Q"),
            ),
        ),
        (
            "Edit",
            (
                ("Toggle comment", "{M}/"),
                ("Indent / outdent", "Tab  /  Shift+Tab"),
                ("Go to line", "{M}L"),
                ("Undo / redo", "{M}Z  /  {M}Shift+Z"),
            ),
        ),
        (
            "View",
            (
                ("Toggle explorer", "{M}B"),
                ("Toggle output", "{M}J"),
                ("Zoom in / out / reset", "{M}=  /  {M}-  /  {M}0"),
                ("Keyboard shortcuts", "F1"),
            ),
        ),
    )

    def _show_shortcuts(self) -> None:
        existing = getattr(self, "_shortcuts_window", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            existing.focus_set()
            return
        win = tk.Toplevel(self.root)
        self._shortcuts_window = win
        win.title("Keyboard Shortcuts")
        win.configure(bg=Palette.surface)
        win.transient(self.root)
        win.resizable(False, False)
        body = tk.Frame(win, bg=Palette.surface)
        body.pack(padx=26, pady=20)
        tk.Label(
            body,
            text="Keyboard shortcuts",
            bg=Palette.surface,
            fg=Palette.text,
            font=(self._ui[0], self._ui[1] + 3, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        row = 1
        for group, items in self.SHORTCUT_GROUPS:
            tk.Label(
                body, text=group.upper(), bg=Palette.surface, fg=Palette.muted, font=self._ui_small
            ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(10, 4))
            row += 1
            for label, keys in items:
                tk.Label(
                    body, text=label, bg=Palette.surface, fg=Palette.text, font=self._ui, anchor="w"
                ).grid(row=row, column=0, sticky="w", padx=(0, 32), pady=2)
                tk.Label(
                    body,
                    text=keys.replace("{M}", MOD_LABEL),
                    bg=Palette.surface_hi,
                    fg=Palette.accent_hi,
                    font=self._ui,
                    padx=8,
                    pady=1,
                ).grid(row=row, column=1, sticky="e", pady=2)
                row += 1
        footer = tk.Frame(body, bg=Palette.surface)
        footer.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        FlatButton(footer, "Open documentation", self._open_docs, font=self._ui, primary=True).pack(
            side=tk.LEFT
        )
        FlatButton(footer, "Close", win.destroy, font=self._ui).pack(side=tk.RIGHT)
        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<F1>", lambda _e: win.destroy())
        win.focus_set()

    def _open_docs(self) -> None:
        if not webbrowser.open(DOCS_URL):
            messagebox.showinfo("Documentation", f"Open this page in your browser:\n{DOCS_URL}", parent=self.root)

    def _show_about(self) -> None:
        messagebox.showinfo(
            "About Echo IDE",
            f"Echo IDE {__version__}\n\nA small editor and runner for the Echo language.\n{DOCS_URL}",
            parent=self.root,
        )

    # ------------------------------------------------------------ diagnostics

    def _is_current_file(self, name: str) -> bool:
        if self.path is None:
            return name == "<ide>"
        return name in (str(self.path), "<ide>")

    def _mark_error_locations(self) -> None:
        text = self.output.get("1.0", "end-1c")
        first: tuple[int, int] | None = None
        for match in _LOCATION_RE.finditer(text):
            start = self.output.index(f"1.0+{match.start('file')}c")
            end = self.output.index(f"1.0+{match.end('col')}c")
            self.output.tag_add("location", start, end)
            if first is None and self._is_current_file(match.group("file")):
                first = (int(match.group("line")), int(match.group("col")))
        if first is None:
            return
        line, column = first
        self.editor.tag_add("error_line", f"{line}.0", f"{line}.0+1line")
        self.gutter.error_line = line
        self.editor.see(f"{line}.0")
        self.gutter.redraw()

    def _clear_error_marker(self) -> None:
        if self.gutter.error_line is None:
            return
        self.editor.tag_remove("error_line", "1.0", tk.END)
        self.gutter.error_line = None
        self.gutter.redraw()

    def _on_location_click(self, event: tk.Event) -> None:
        index = self.output.index(f"@{event.x},{event.y}")
        line_text = self.output.get(f"{index} linestart", f"{index} lineend")
        match = _LOCATION_RE.match(line_text)
        if match is None:
            return
        if not self._is_current_file(match.group("file")):
            self._set_status(f"Error is in {Path(match.group('file')).name}", Palette.muted)
            return
        self._focus_line(int(match.group("line")), max(int(match.group("col")) - 1, 0))

    def _on_quit(self) -> None:
        if not self._confirm_discard():
            return
        if self._proc is not None:
            try:
                self._proc.kill()
            except OSError:
                pass
        self.root.destroy()
