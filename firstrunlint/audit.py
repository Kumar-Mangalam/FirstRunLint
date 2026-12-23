"""Project inventory and checks. Dataset contents are never needed."""
from __future__ import annotations

import ast
import json
import os
import posixpath
import re
import shlex
import subprocess
import warnings
from collections import defaultdict
from pathlib import Path

from .inputs import Inputs, Value
from .model import Finding, Report

IGNORED = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
           ".ipynb_checkpoints", ".tox", ".mypy_cache", ".pytest_cache", ".nox",
           "site-packages", ".ruff_cache"}
SOURCE_LIMIT = 8 * 1024 * 1024
COMMAND = re.compile(
    r"^(?:[$>]\s+)?(?:python(?:3(?:\.\d+)?)?|py)(?:\.exe)?\s+(.+)$", re.I)
URL = re.compile(r"^[A-Za-z][\w+.-]*://")
LOCAL = re.compile(r"^(?:[a-zA-Z]:|/|~(?:/|$)|\$(?:HOME|\{HOME\})/|%USERPROFILE%/)", re.I)


def commands(text: str):
    for number, raw in enumerate(text.splitlines(), 1):
        match = COMMAND.match(raw.strip().strip("`"))
        if not match:
            continue
        try:
            tokens = shlex.split(match[1], posix=False)
        except ValueError:
            continue
        for token in tokens:
            if re.fullmatch(r"-(?:[uOBEsISq]+|3(?:\.\d+)?)", token):
                continue
            name = token.strip("\"'")
            if name.lower().endswith(".py") and not any(c in name for c in "<>{}*$"):
                yield number, name
            break


def tracked_files(root: Path) -> set[str]:
    if not (root / ".git").exists():
        raise ValueError("--tracked requires the root of a Git checkout.")
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "-z"],
            capture_output=True, check=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Could not read the Git index. Check Git and the checkout.") from exc
    return {os.fsdecode(f) for f in result.stdout.split(b"\0") if f}


def inventory(root: Path, skip: set[str]) -> set[str]:
    def on_error(exc):
        raise exc

    names = set()
    for parent, dirs, files in os.walk(root, onerror=on_error, followlinks=False):
        base = Path(parent)
        dirs[:] = [d for d in dirs if d not in skip and not (base / d).is_symlink()
                   and not getattr(base / d, "is_junction", lambda: False)()]
        for name in files:
            path = base / name
            if name == ".git" or path.is_symlink() or not path.is_file():
                continue
            names.add(path.relative_to(root).as_posix())
    return names


class Project:
    def __init__(self, root: Path, tracked: bool, exclude):
        self.report = Report(tracked)
        self.root = root
        self.local = inventory(root, IGNORED | set(exclude))
        self.available = self.local & tracked_files(root) if tracked else self.local
        self.by_case = defaultdict(list)
        self.by_name = defaultdict(list)
        self.scripts = []
        for path in sorted(self.available):
            self.by_case[path.casefold()].append(path)
            self.by_name[posixpath.basename(path).casefold()].append(path)
            if path.lower().endswith(".py") and posixpath.basename(path) != "__init__.py":
                self.scripts.append(path)

    def suggestion(self, path: str, command: bool) -> str:
        candidates = self.by_name[posixpath.basename(path).casefold()]
        if len(candidates) == 1:
            target = candidates[0]
        elif command and len(self.scripts) == 1:
            target = self.scripts[0]
        else:
            return ("Check the script name and document the working directory." if command
                    else "Supply the input or document how to obtain it. Check the working directory.")
        if command:
            return f"Check the intended entry point. Try python \"{target}\" from the project root."
        return f"Check the matching file '{target}'. Resolve it relative to the script or project root."

    def reference(self, file: str, cell: int, line: int, item: Value | None, command=False):
        r = self.report
        if not item or not item.text:
            r.unresolved += 1
            return
        text = item.text
        if URL.match(text) and not re.match(r"^(?:file|[a-z]):", text, re.I):
            r.external += 1
            return
        r.references += 1
        unix = text.replace("\\", "/")
        path = posixpath.normpath(unix)
        kind = "Script" if command else "Input"
        origin = ""
        if item.line:
            where = f"cell {item.cell}, " if item.cell else ""
            origin = f" The path was assigned at {where}line {item.line}."

        def add(code, title, detail, fix, level="error"):
            r.findings.append(Finding(file, cell, line, code, level, title, detail + origin, fix))

        if LOCAL.match(unix) or unix.lower().startswith("file:"):
            add("FR101", "Machine-specific path",
                f"{kind} uses a fixed local path. The original directory is hidden.",
                self.suggestion(path, command))
        elif any(ord(c) < 32 for c in text):
            add("FR107", "Control character in path",
                f"{kind} includes a tab, newline or other control character.",
                "Check string escapes and use pathlib or a raw string for Windows paths.", "warning")
        elif path == ".." or path.startswith("../"):
            add("FR102", "Path leaves the project",
                f"{kind} depends on a file outside the scanned root.",
                "Accept a path as an argument or document where the external input comes from.")
        elif path not in self.available:
            matches = self.by_case[path.casefold()]
            if len(matches) == 1:
                add("FR103", "Filename case mismatch", f"'{path}' differs from the checkout.",
                    f"Use the exact spelling '{matches[0]}' on every platform.")
            elif self.report.tracked and path in self.local:
                add("FR104", "File missing from Git",
                    f"'{path}' exists locally but is absent from the Git index.",
                    "Review its contents and license before adding it. For private data, document setup instead.")
            elif command:
                add("FR201", "README points to a missing script",
                    f"'{path}' was not found at the project root.", self.suggestion(path, True))
            else:
                add("FR105", "Input not found", f"'{path}' is missing from the scanned files.",
                    self.suggestion(path, False), "warning")
        elif "\\" in text:
            add("FR106", "Windows path separator", f"'{path}' exists, but the code uses backslashes.",
                "Use forward slashes or join path components with pathlib.", "warning")

    def skipped(self, file, reason, cell=0, line=1):
        self.report.incomplete += 1
        self.report.findings.append(Finding(
            file, cell, line, "FR901", "warning", "Incomplete check", reason,
            "Inspect this source manually or fix the input and run the check again."))

    def source(self, name, code, visitor):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                warnings.simplefilter("ignore", DeprecationWarning)
                tree = ast.parse(code)
            visitor.visit(tree)
        except (SyntaxError, ValueError, RecursionError, OverflowError) as exc:
            self.skipped(name, "Could not parse this Python source.", visitor.cell,
                         getattr(exc, "lineno", 1) or 1)
            visitor.env.clear()

    def notebook(self, name, text, visitor):
        try:
            doc = json.loads(text)
            if not isinstance(doc, dict) or not isinstance(doc.get("cells"), list):
                raise ValueError()
        except (ValueError, RecursionError):
            self.skipped(name, "Expected notebook JSON with a cells list.")
            return
        for i, cell in enumerate(doc["cells"], 1):
            if not isinstance(cell, dict) or "cell_type" not in cell:
                self.skipped(name, "Invalid cell.", i)
                continue
            if cell["cell_type"] != "code":
                continue
            code = cell.get("source")
            if isinstance(code, list) and all(isinstance(s, str) for s in code):
                code = "".join(code)
            if not isinstance(code, str) or code.lstrip().startswith("%%"):
                self.skipped(name, "Unsupported cell source or cell magic.", i)
                continue
            visitor.cell = i
            # Preserve physical cell line numbers while ignoring IPython commands.
            lines = ["" if s.lstrip().startswith(("!", "%", "?")) else s
                     for s in code.splitlines()]
            self.source(name, "\n".join(lines), visitor)

    def run(self) -> Report:
        for name in sorted(self.available):
            path = self.root / name
            md = path.name.lower() in ("readme.md", "readme.markdown")
            nb = path.suffix.lower() == ".ipynb"
            if not (md or nb or path.suffix.lower() == ".py"):
                continue
            self.report.files += 1
            try:
                with path.open("rb") as stream:
                    data = stream.read(SOURCE_LIMIT + 1)
                if len(data) > SOURCE_LIMIT:
                    self.skipped(name, "Source exceeds 8 MiB.")
                    continue
                text = data.decode("utf-8-sig")
            except (OSError, UnicodeError):
                self.skipped(name, "Could not read this file as UTF-8.")
                continue
            if md:
                for line, target in commands(text):
                    self.reference(name, 0, line, Value(target), command=True)
            else:
                def emit(cell, line, item):
                    self.reference(name, cell, line, item)
                visitor = Inputs(name, emit, notebook=nb)
                if nb:
                    self.notebook(name, text, visitor)
                else:
                    self.source(name, text, visitor)
        self.report.findings.sort()
        return self.report


def scan(root: str | Path = ".", *, tracked: bool = False, exclude=()) -> Report:
    """Audit a directory. Supply directory basenames in exclude to skip them."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("The scan target must be a directory.")
    return Project(root, tracked, exclude).run()
