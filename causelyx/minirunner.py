"""A tiny pytest-compatible test runner (fallback when pytest is not installed).

Supports the plain style used by most student projects: module-level
``test_*`` functions, ``Test*`` classes and ``unittest.TestCase`` subclasses.
It prints pytest-style output (``--tb=short`` frames, ``FAILED id - msg``,
``N failed, M passed in Xs``) and uses pytest's exit codes, so the
Verification Module can treat both runners identically.

Run:  python -m causelyx.minirunner      (from the repository root)
"""
from __future__ import annotations

import importlib.util
import inspect
import linecache
import os
import sys
import time
import traceback
import unittest

SKIP_DIRS = {".git", ".hg", "venv", ".venv", "env", "__pycache__", "node_modules",
             "site-packages", ".tox", "build", "dist", ".idea", ".vscode"}


def _testpaths(root, argv):
    if argv:
        return [os.path.join(root, a) for a in argv if not a.startswith("-")]
    ini = os.path.join(root, "pytest.ini")
    if os.path.isfile(ini):
        for line in open(ini, encoding="utf-8"):
            if line.strip().startswith("testpaths"):
                return [os.path.join(root, p) for p in line.split("=", 1)[1].split()]
    return [root]


def discover(root, argv=()):
    found = []
    for base in _testpaths(root, list(argv)):
        found.extend(_discover_in(base))
    return found


def _discover_in(root):
    found = []
    if os.path.isfile(root):
        return [root]
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.endswith(".egg-info"))
        for fn in sorted(filenames):
            if fn.endswith(".py") and (fn.startswith("test_") or fn.endswith("_test.py")):
                found.append(os.path.join(dirpath, fn))
    return found


def _basedir(path):
    d = os.path.dirname(os.path.abspath(path))
    while os.path.exists(os.path.join(d, "__init__.py")):
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return d


def _import(path, root):
    base = _basedir(path)
    if base not in sys.path:
        sys.path.insert(0, base)
    rel = os.path.relpath(path, base)[:-3].replace(os.sep, ".")
    spec = importlib.util.spec_from_file_location(rel, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[rel] = mod
    spec.loader.exec_module(mod)
    return mod


def _fmt_failure(exc, root):
    lines = []
    tb = traceback.extract_tb(exc.__traceback__)
    for fr in tb:
        fn = os.path.abspath(fr.filename)
        if not fn.startswith(os.path.abspath(root)) or "site-packages" in fn or \
                os.path.basename(fn) == "minirunner.py":
            continue
        rel = os.path.relpath(fn, root).replace(os.sep, "/")
        lines.append(f"{rel}:{fr.lineno}: in {fr.name}")
        src = (linecache.getline(fr.filename, fr.lineno) or "").rstrip()
        if src:
            lines.append("    " + src.strip())
    msg = str(exc)
    name = type(exc).__name__
    if isinstance(exc, AssertionError) and not msg and tb:
        last = [fr for fr in tb if os.path.basename(fr.filename) != "minirunner.py"]
        if last and last[-1].line:
            msg = last[-1].line.strip()
    lines.append(f"E   {name}: {msg}" if msg else f"E   {name}")
    return lines


def main(argv=None):
    root = os.getcwd()
    for extra in (root, os.path.join(root, "src")):
        if os.path.isdir(extra) and extra not in sys.path:
            sys.path.insert(0, extra)
    started = time.time()
    files = discover(root, argv if argv is not None else sys.argv[1:])
    passed, failed_ids, failures, collect_errors = 0, [], [], []
    progress = []

    def record_fail(tid, name, exc):
        failed_ids.append((tid, f"{type(exc).__name__}: {exc}".strip().rstrip(":") or type(exc).__name__))
        failures.append((name, _fmt_failure(exc, root)))
        progress.append("F")

    collected = 0
    for path in files:
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        try:
            mod = _import(path, root)
        except BaseException as exc:                       # noqa: BLE001 - collection error
            if isinstance(exc, KeyboardInterrupt):
                raise
            collect_errors.append((rel, exc))
            continue
        for name, obj in list(vars(mod).items()):
            if inspect.isfunction(obj) and name.startswith("test") and obj.__module__ == mod.__name__:
                collected += 1
                try:
                    obj()
                    passed += 1
                    progress.append(".")
                except BaseException as exc:               # noqa: BLE001
                    if isinstance(exc, KeyboardInterrupt):
                        raise
                    record_fail(f"{rel}::{name}", name, exc)
            elif inspect.isclass(obj) and obj.__module__ == mod.__name__:
                if issubclass(obj, unittest.TestCase):
                    for m in sorted(n for n in dir(obj) if n.startswith("test")):
                        collected += 1
                        res = unittest.TestResult()
                        obj(m).run(res)
                        bad = res.failures + res.errors
                        if not bad:
                            passed += 1
                            progress.append(".")
                        else:
                            progress.append("F")
                            failed_ids.append((f"{rel}::{name}::{m}", "unittest failure"))
                            failures.append((f"{name}.{m}", bad[0][1].splitlines()[-6:]))
                elif name.startswith("Test") and not hasattr(obj, "__init__") or \
                        (name.startswith("Test") and obj.__init__ is object.__init__):
                    for m in sorted(n for n in dir(obj) if n.startswith("test")):
                        collected += 1
                        inst = obj()
                        try:
                            if hasattr(inst, "setup_method"):
                                inst.setup_method(getattr(inst, m))
                            getattr(inst, m)()
                            if hasattr(inst, "teardown_method"):
                                inst.teardown_method(getattr(inst, m))
                            passed += 1
                            progress.append(".")
                        except BaseException as exc:       # noqa: BLE001
                            if isinstance(exc, KeyboardInterrupt):
                                raise
                            record_fail(f"{rel}::{name}::{m}", f"{name}.{m}", exc)

    out = []
    if progress:
        out.append("".join(progress))
    if collect_errors:
        out.append("")
        out.append("==================================== ERRORS ====================================")
        for rel, exc in collect_errors:
            out.append(f"_________________ ERROR collecting {rel} _________________")
            out.extend("    " + ln for ln in traceback.format_exception_only(type(exc), exc))
    if failures:
        out.append("")
        out.append("=================================== FAILURES ===================================")
        for name, body in failures:
            out.append(f"_______________________________ {name} _______________________________")
            out.append("")
            out.extend(body)
            out.append("")
    if failed_ids or collect_errors:
        out.append("=========================== short test summary info ============================")
        for tid, msg in failed_ids:
            out.append(f"FAILED {tid} - {msg}")
        for rel, exc in collect_errors:
            out.append(f"ERROR {rel} - {type(exc).__name__}: {exc}")
    parts = []
    if failed_ids:
        parts.append(f"{len(failed_ids)} failed")
    if passed:
        parts.append(f"{passed} passed")
    if collect_errors:
        parts.append(f"{len(collect_errors)} error" + ("s" if len(collect_errors) > 1 else ""))
    secs = time.time() - started
    if not parts:
        out.append(f"no tests ran in {secs:.2f}s")
    else:
        out.append(", ".join(parts) + f" in {secs:.2f}s")
    print("\n".join(out))
    if collect_errors:
        return 2
    if collected == 0:
        return 5
    return 1 if failed_ids else 0


if __name__ == "__main__":
    sys.exit(main())
