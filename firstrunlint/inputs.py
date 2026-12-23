"""Resolve a small, deliberately bounded subset of Python without importing it."""
from __future__ import annotations

import ast
import posixpath
import re
from dataclasses import dataclass
from typing import Callable

READERS = {
    "read_csv": "filepath_or_buffer", "read_table": "filepath_or_buffer",
    "read_excel": "io", "read_parquet": "path", "read_json": "path_or_buf",
    "read_feather": "path", "read_pickle": "filepath_or_buffer",
    "read_fwf": "filepath_or_buffer", "loadtxt": "fname", "genfromtxt": "fname",
    "imread": "filename",
}
MAX_PATH = 4096


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted(node.value)
        return parent + "." + node.attr if parent else ""
    return ""


def arg(call: ast.Call, position: int, name: str) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return call.args[position] if len(call.args) > position else None


def join(left: str, right: str) -> str:
    if re.match(r"^(?:[a-zA-Z]:[\\/]|[\\/]|~[\\/])", right):
        return right
    return posixpath.join(left, right)


@dataclass(frozen=True)
class Value:
    text: str
    line: int = 0
    cell: int = 0


class Inputs(ast.NodeVisitor):
    """Follow simple assignments in source order. Do not evaluate arbitrary code."""

    def __init__(self, filename: str, emit: Callable, notebook: bool = False):
        self.emit = emit
        self.cell = 0
        self.env = {} if notebook else {"__file__": Value(filename)}
        self.aliases: dict[str, str] = {}

    def name(self, node: ast.AST) -> str:
        head, dot, tail = dotted(node).partition(".")
        return self.aliases.get(head, head) + dot + tail

    def value(self, node: ast.AST | None, depth: int = 0) -> Value | None:
        if node is None or depth > 24:
            return None

        def resolve(child):
            return self.value(child, depth + 1)

        if isinstance(node, ast.Name):
            return self.env.get(node.id)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if len(node.value) <= MAX_PATH:
                return Value(node.value)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            a, b = resolve(node.left), resolve(node.right)
            if a and b and len(a.text) + len(b.text) < MAX_PATH:
                return Value(join(a.text, b.text) if isinstance(node.op, ast.Div)
                             else a.text + b.text)
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            base = resolve(node.value)
            if base:
                return Value(posixpath.dirname(base.text) or ".")
        if isinstance(node, ast.Call):
            name = self.name(node.func)
            if name in ("Path", "pathlib.Path", "os.path.join") and not node.keywords:
                result = ""
                for x in node.args:
                    item = resolve(x)
                    if not item or len(result) + len(item.text) >= MAX_PATH:
                        return None
                    result = join(result, item.text)
                return Value(result or ".")
            if isinstance(node.func, ast.Attribute):
                base = resolve(node.func.value)
                if base and node.func.attr in ("resolve", "absolute") and not node.args:
                    return base
                if base and node.func.attr == "with_name" and len(node.args) == 1:
                    new = resolve(node.args[0])
                    if new and len(base.text) + len(new.text) < MAX_PATH:
                        return Value(join(posixpath.dirname(base.text), new.text))
            if name == "os.path.dirname" and len(node.args) == 1:
                item = resolve(node.args[0])
                if item:
                    return Value(posixpath.dirname(item.text) or ".")
        return None

    def visit_Import(self, node):
        for alias in node.names:
            key = alias.asname or alias.name.split(".")[0]
            self.aliases[key] = alias.name if alias.asname else key
            self.env.pop(key, None)

    def visit_ImportFrom(self, node):
        for alias in node.names:
            key = alias.asname or alias.name
            self.aliases[key] = (node.module or "") + "." + alias.name
            self.env.pop(key, None)

    def bind(self, target, value, line):
        if isinstance(target, ast.Name):
            self.aliases.pop(target.id, None)
            if value is None:
                self.env.pop(target.id, None)
            else:
                self.env[target.id] = Value(value.text, line, self.cell)
        elif isinstance(target, (ast.List, ast.Tuple)):
            for child in target.elts:
                self.bind(child, None, line)

    def visit_Assign(self, node):
        self.visit(node.value)
        item = self.value(node.value)
        for target in node.targets:
            self.bind(target, item, node.lineno)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit(node.value)
            self.bind(node.target, self.value(node.value), node.lineno)

    def visit_AugAssign(self, node):
        self.visit(node.value)
        self.bind(node.target, None, node.lineno)

    def visit_FunctionDef(self, node):
        original, aliases = self.env.copy(), self.aliases.copy()
        args = node.args
        for param in (*args.args, *args.kwonlyargs, *args.posonlyargs, args.kwarg, args.vararg):
            if param:
                self.env.pop(param.arg, None)
                self.aliases.pop(param.arg, None)
        for statement in node.body:
            self.visit(statement)
        self.env, self.aliases = original, aliases

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        name = self.name(node.func)
        short = name.split(".")[-1]
        target = None
        if short in READERS:
            target = arg(node, 0, READERS[short])
        elif name in ("open", "builtins.open", "io.open") or (
                isinstance(node.func, ast.Attribute) and node.func.attr == "open"
                and self.value(node.func.value) is not None):
            method = name not in ("open", "builtins.open", "io.open")
            mode = arg(node, 0 if method else 1, "mode")
            mode_value = self.value(mode) if mode is not None else Value("r")
            if mode_value and mode_value.text in ("r", "rt", "rb", "r+", "r+b", "rb+", "r+t", "rt+"):
                target = node.func.value if method else arg(node, 0, "file")
        elif isinstance(node.func, ast.Attribute) and node.func.attr in ("read_text", "read_bytes"):
            target = node.func.value
        elif name in ("numpy.load", "np.load"):
            target = arg(node, 0, "file")
        if target is not None:
            value = self.value(target)
            self.emit(self.cell, node.lineno, value)
        self.generic_visit(node)
