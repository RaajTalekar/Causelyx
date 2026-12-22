"""Single-site mutation engine.

This is *not* an LLM. It generates classic program-repair mutants of a
function (flip a comparison, drop a ``- 1``, add ``reverse=True`` ...) ordered
by how often each kind of mutation fixes real bugs. It powers the rule-based
baseline backend: a no-model reference point that lets the evaluation show how
much a language model adds, and that keeps the demo runnable if Ollama is down.
"""
from __future__ import annotations

import ast
import re
import textwrap
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class Mutant:
    source: str
    description: str
    priority: int


_CMP_FLIP = {">": ">=", ">=": ">", "<": "<=", "<=": "<", "==": "!=", "!=": "=="}
_CMP_PRIO = {">": 1, ">=": 1, "<": 1, "<=": 1, "==": 4, "!=": 4}
_BIN_FLIP = {"+": "-", "-": "+", "*": "/", "/": "*", "//": "/", "%": "//"}
_OP_RE = re.compile(r"(//|\*\*|>=|<=|==|!=|[+\-*/%<>])")


class _Src:
    """Byte-offset helper (ast col offsets are UTF-8 byte offsets)."""

    def __init__(self, text: str) -> None:
        self.b = text.encode("utf-8")
        self.line_starts = [0]
        for i, ch in enumerate(self.b):
            if ch == 10:
                self.line_starts.append(i + 1)

    def off(self, lineno: int, col: int) -> int:
        return self.line_starts[lineno - 1] + col

    def span(self, node: ast.AST) -> Tuple[int, int]:
        return (self.off(node.lineno, node.col_offset),
                self.off(node.end_lineno, node.end_col_offset))

    def text(self, a: int, b: int) -> str:
        return self.b[a:b].decode("utf-8")

    def replace(self, a: int, b: int, new: str) -> str:
        return (self.b[:a] + new.encode("utf-8") + self.b[b:]).decode("utf-8")


def _find_op(gap: str, wanted: List[str]) -> int:
    """Index of the first operator from ``wanted`` inside ``gap`` (skipping parens)."""
    for m in _OP_RE.finditer(gap):
        if m.group(1) in wanted:
            return m.start()
    return -1


def generate_mutants(source: str) -> List[Mutant]:
    src_text = textwrap.dedent(source)
    try:
        tree = ast.parse(src_text)
    except SyntaxError:
        return []
    s = _Src(src_text)
    out: List[Mutant] = []

    def add(a: int, b: int, new: str, desc: str, prio: int) -> None:
        mutated = s.replace(a, b, new)
        try:
            ast.parse(mutated)
        except SyntaxError:
            return
        if mutated != src_text:
            out.append(Mutant(mutated, desc, prio))

    for node in ast.walk(tree):
        # -- comparisons ----------------------------------------------------------
        if isinstance(node, ast.Compare):
            left = node.left
            for i, op in enumerate(node.ops):
                right = node.comparators[i]
                a = s.span(left)[1]
                b = s.span(right)[0]
                gap = s.text(a, b)
                idx = _find_op(gap, list(_CMP_FLIP))
                if idx < 0:
                    continue
                m = _OP_RE.match(gap, idx)
                sym = m.group(1)
                add(a + idx, a + idx + len(sym), _CMP_FLIP[sym],
                    f"comparison `{sym}` -> `{_CMP_FLIP[sym]}`", _CMP_PRIO[sym])
                left = right
        # -- arithmetic -------------------------------------------------------------
        elif isinstance(node, ast.BinOp):
            la, lb = s.span(node.left)
            ra, rb = s.span(node.right)
            gap = s.text(lb, ra)
            op_sym = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/",
                      ast.FloorDiv: "//", ast.Mod: "%"}.get(type(node.op))
            if not op_sym:
                continue
            # drop a trailing +/- constant  (off-by-one adjustment)
            if (isinstance(node.op, (ast.Add, ast.Sub)) and isinstance(node.right, ast.Constant)
                    and isinstance(node.right.value, (int, float))):
                a, b = s.span(node)
                add(a, b, s.text(la, lb), f"drop `{op_sym} {node.right.value}`", 1)
            idx = _find_op(gap, [op_sym])
            if idx >= 0 and op_sym in _BIN_FLIP:
                add(lb + idx, lb + idx + len(op_sym), _BIN_FLIP[op_sym],
                    f"operator `{op_sym}` -> `{_BIN_FLIP[op_sym]}`", 3)
        # -- constants ----------------------------------------------------------------
        elif isinstance(node, ast.Constant):
            a, b = s.span(node)
            v = node.value
            if isinstance(v, bool):
                add(a, b, str(not v), f"{v} -> {not v}", 3)
            elif isinstance(v, int):
                add(a, b, str(v + 1), f"constant {v} -> {v + 1}", 2)
                add(a, b, str(v - 1), f"constant {v} -> {v - 1}", 2)
        # -- boolean operators ----------------------------------------------------------
        if isinstance(node, ast.BoolOp):
            for i in range(len(node.values) - 1):
                a = s.span(node.values[i])[1]
                b = s.span(node.values[i + 1])[0]
                gap = s.text(a, b)
                word = "and" if isinstance(node.op, ast.And) else "or"
                j = gap.find(word)
                if j >= 0:
                    other = "or" if word == "and" else "and"
                    add(a + j, a + j + len(word), other, f"`{word}` -> `{other}`", 3)
        # -- calls --------------------------------------------------------------------------
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = node.func.id
            if fn == "range" and node.args:
                last = node.args[-1]
                a, b = s.span(last)
                add(a, b, s.text(a, b) + " + 1", "range upper bound + 1", 1)
            if fn in ("sorted", "sort") or (isinstance(node.func, ast.Name) and fn == "sorted"):
                kw = next((k for k in node.keywords if k.arg == "reverse"), None)
                if kw is not None and isinstance(kw.value, ast.Constant):
                    a, b = s.span(kw.value)
                    add(a, b, str(not kw.value.value), "flip reverse=", 1)
                elif kw is None:
                    a, b = s.span(node)
                    seg = s.text(a, b)
                    add(a, b, seg[:-1] + ", reverse=True)", "sort descending (reverse=True)", 1)
            if fn in ("min", "max"):
                a, b = s.span(node.func)
                other = "max" if fn == "min" else "min"
                add(a, b, other, f"`{fn}` -> `{other}`", 2)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "sort":
            kw = next((k for k in node.keywords if k.arg == "reverse"), None)
            if kw is None:
                a, b = s.span(node)
                seg = s.text(a, b)
                add(a, b, seg[:-1] + ("reverse=True)" if seg.endswith("()") else ", reverse=True)"),
                    "sort descending (reverse=True)", 1)
        # -- slices -----------------------------------------------------------------------------
        if isinstance(node, ast.Slice) and node.upper is not None:
            a, b = s.span(node.upper)
            add(a, b, s.text(a, b) + " + 1", "slice upper bound + 1", 3)
        # -- negation -----------------------------------------------------------------------------
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            a, b = s.span(node)
            oa, ob = s.span(node.operand)
            add(a, b, s.text(oa, ob), "remove `not`", 4)

    # de-duplicate, order by priority then by position of appearance
    seen = set()
    ordered: List[Mutant] = []
    for m in sorted(enumerate(out), key=lambda t: (t[1].priority, t[0])):
        if m[1].source not in seen:
            seen.add(m[1].source)
            ordered.append(m[1])
    return ordered
