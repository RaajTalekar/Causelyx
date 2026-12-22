"""Class context for method repairs (Phase-II extension, off by default).

A method often depends on attributes whose structure is defined elsewhere in
its class (``self.lines = {}  # product -> (price, qty)``). Seeing only the
method forces the model to guess that structure. This module extracts the
*minimum* related code: ``__init__`` plus every sibling method that assigns to
an attribute the target method reads. Everything is shown read-only.
"""
from __future__ import annotations

import ast
import os
import re
from typing import List, Optional

from ..localize.retriever import read_text, split_lines
from ..models import FunctionUnit


def _find_class(tree: ast.Module, path: List[str]) -> Optional[ast.ClassDef]:
    body, node = tree.body, None
    for name in path:
        node = next((n for n in body if isinstance(n, ast.ClassDef) and n.name == name), None)
        if node is None:
            return None
        body = node.body
    return node


def _assigned_attrs(fn: ast.AST) -> set:
    out = set()
    for n in ast.walk(fn):
        targets = []
        if isinstance(n, ast.Assign):
            targets = n.targets
        elif isinstance(n, (ast.AugAssign, ast.AnnAssign)):
            targets = [n.target]
        for t in targets:
            while isinstance(t, ast.Subscript):
                t = t.value
            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                out.add(t.attr)
    return out


def class_context(root: str, unit: FunctionUnit, limit: int = 1400) -> str:
    """Related code from the unit's class, or '' for plain functions."""
    if "." not in unit.qualname:
        return ""
    *cls_path, _ = unit.qualname.split(".")
    try:
        text = read_text(os.path.join(root, unit.file.replace("/", os.sep)))
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError):
        return ""
    cls = _find_class(tree, cls_path)
    if cls is None:
        return ""
    lines = split_lines(text)
    used = set(re.findall(r"self\.(\w+)", unit.source))
    chosen = []
    for fn in cls.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or fn.name == unit.name:
            continue
        if fn.name == "__init__" or (_assigned_attrs(fn) & used):
            chosen.append(fn)
    chunks, size = [], 0
    for fn in chosen:
        start = min([fn.lineno] + [d.lineno for d in fn.decorator_list])
        src = "".join(lines[start - 1:fn.end_lineno]).rstrip()
        if size + len(src) > limit:
            break
        chunks.append(src)
        size += len(src)
    others = [f.name for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
              and f.name != unit.name and f not in chosen]
    if not chunks and not others:
        return ""
    head = f"class {cls.name}:\n"
    body = "\n\n".join(chunks)
    tail = f"\n\n    # other methods: {', '.join(others)}" if others else ""
    return head + body + tail
