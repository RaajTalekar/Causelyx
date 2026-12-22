"""Output Normaliser (spec element 122).

Turns a raw model reply into a clean replacement for the localized unit:
keeps only the code inside markup delimiters, isolates the target function with
the AST (so stray commentary or extra classes are dropped), removes the common
indentation and re-applies the indentation of the original unit.
"""
from __future__ import annotations

import ast
import re
import textwrap
from typing import Optional

from ..models import FunctionUnit

FENCE_RE = re.compile(r"```[ \t]*([A-Za-z0-9_+.-]*)[ \t]*\r?\n(.*?)\r?\n?```", re.S)
DEF_RE = re.compile(r"^[ \t]*(@|async\s+def\s|def\s)", re.M)


class NormaliseError(ValueError):
    """The reply did not contain a usable function."""


def extract_code(reply: str, func_name: str) -> str:
    blocks = [m.group(2) for m in FENCE_RE.finditer(reply)]
    if blocks:
        for b in blocks:
            if re.search(rf"\bdef\s+{re.escape(func_name)}\b", b):
                return b
        for b in blocks:
            if re.search(r"^\s*(async\s+)?def\s", b, re.M):
                return b
        return blocks[0]
    m = re.search(r"```[A-Za-z0-9_+.-]*[ \t]*\r?\n(.*)", reply, re.S)   # unterminated fence
    if m:
        return m.group(1)
    return reply


def _pick_function(code: str, name: str) -> Optional[str]:
    """Return the source of the function ``name`` (or the first one) from ``code``."""
    lines = code.splitlines()
    for trim in range(0, min(16, len(lines))):          # drop trailing prose line by line
        chunk = "\n".join(lines[: len(lines) - trim])
        try:
            tree = ast.parse(textwrap.dedent(chunk))
        except SyntaxError:
            continue
        funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if not funcs:
            return None
        target = next((f for f in funcs if f.name == name), None)
        if target is None:
            tops = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            target = tops[0] if tops else funcs[0]
        start = min([target.lineno] + [d.lineno for d in target.decorator_list])
        ded = textwrap.dedent(chunk).splitlines()
        return "\n".join(ded[start - 1:target.end_lineno])
    return None


def normalise(reply: str, unit: FunctionUnit) -> str:
    code = extract_code(reply, unit.name)
    code = code.strip("\r\n")
    if not code.strip():
        raise NormaliseError("empty reply")
    # without fences the reply may start with prose - cut to the first def/decorator
    m = DEF_RE.search(code)
    if m and m.start() > 0:
        code = code[m.start():]
    picked = _pick_function(code, unit.name)
    if picked is None:
        raise NormaliseError("no parsable function in the model reply")
    first = unit.source.splitlines()[0] if unit.source else ""
    indent = first[: len(first) - len(first.lstrip())]
    body = textwrap.indent(textwrap.dedent(picked), indent) if indent else textwrap.dedent(picked)
    body = "\n".join(line.rstrip() for line in body.splitlines()).strip("\n")
    try:
        ast.parse(textwrap.dedent(body))
    except SyntaxError as exc:
        raise NormaliseError(f"replacement is not valid Python ({exc.msg})") from exc
    return body
