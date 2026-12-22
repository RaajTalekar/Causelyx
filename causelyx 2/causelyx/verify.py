"""Verification Module (spec element 110).

Executes the repository's own test suite as a separate OS process, subject to
a time limit, and classifies the execution:

* CLEAN   - all tests passed (exit 0) or some tests failed (exit 1)
* UNCLEAN - collection error (syntax error in a source file), no tests found,
            internal error or timeout - the result cannot be relied upon

Bytecode caching and pytest's cache directory are disabled so that a patch
written within the timestamp resolution of the original file is never shadowed
by stale ``.pyc`` files and no residue is left in the user's repository.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from typing import Dict, List, Optional

from .models import TestRun

PKG_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_OUTPUT = 40_000


class VerificationModule:
    def __init__(self, root: str, cfg) -> None:
        self.root = os.path.abspath(root)
        self.cfg = cfg
        self.python = cfg.python or sys.executable
        self._runner: Optional[str] = None

    # -- runner selection ----------------------------------------------------------
    def runner(self) -> str:
        if self._runner:
            return self._runner
        pref = (self.cfg.runner or "auto").lower()
        if pref in ("pytest", "builtin"):
            self._runner = pref
        else:
            try:
                ok = subprocess.run([self.python, "-c", "import pytest"], capture_output=True,
                                    timeout=30).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
            self._runner = "pytest" if ok else "builtin"
        return self._runner

    def _command(self) -> List[str]:
        if self.runner() == "pytest":
            return [self.python, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                    "--tb=short", "-rfE", "--color=no"] + list(self.cfg.test_targets)
        return [self.python, "-B", "-m", "causelyx.minirunner"] + list(self.cfg.test_targets)

    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        paths = [self.root]
        src = os.path.join(self.root, "src")
        if os.path.isdir(src):
            paths.append(src)
        if self.runner() == "builtin":
            paths.append(PKG_PARENT)
        if env.get("PYTHONPATH"):
            paths.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(paths)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["NO_COLOR"] = "1"
        return env

    # -- execution -----------------------------------------------------------------------
    def run(self) -> TestRun:
        started = time.time()
        run = TestRun(runner=self.runner())
        popen_kwargs = {}
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(self._command(), cwd=self.root, env=self._env(),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", **popen_kwargs)
        except OSError as exc:
            run.reason = f"could not start the test runner: {exc}"
            run.duration = time.time() - started
            return run
        try:
            out, _ = proc.communicate(timeout=self.cfg.test_timeout)
            run.exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            self._kill(proc)
            out, _ = proc.communicate()
            run.exit_code = -9
            run.reason = f"test run exceeded the {self.cfg.test_timeout:.0f}s time limit"
        run.duration = time.time() - started
        run.output = (out or "")[-MAX_OUTPUT:]
        self._classify(run)
        return run

    @staticmethod
    def _kill(proc: "subprocess.Popen") -> None:
        try:
            if os.name == "posix":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except (OSError, ProcessLookupError):
            pass

    # -- output parsing ---------------------------------------------------------------------
    def _classify(self, run: TestRun) -> None:
        out = run.output
        counts = {"passed": 0, "failed": 0, "error": 0}
        for line in reversed(out.strip().splitlines()):
            if re.search(r"\b(passed|failed|error|errors|no tests ran)\b", line) and re.search(r" in [\d.]+\s*(s|seconds?)\b", line):
                for n, word in re.findall(r"(\d+) (passed|failed|errors?)", line):
                    counts["error" if word.startswith("error") else word] = int(n)
                break
        run.passed, run.failed, run.errors = counts["passed"], counts["failed"], counts["error"]
        run.total = run.passed + run.failed + run.errors

        ids = []
        # new pytest prints "FAILED id - message", old pytest (3.x) prints "FAIL id"; ids of parametrised
        # tests may contain spaces, so take everything up to " - " or the end of the line
        for m in re.finditer(r"^(FAILED|FAIL|ERROR) (.+?)(?: - .*)?[ \t]*$", out, re.M):
            if "::" in m.group(2) or m.group(1) in ("FAILED", "FAIL"):
                ids.append(m.group(2).strip())
        run.failed_tests = list(dict.fromkeys(ids))
        run.frames = [{"file": m.group(1), "line": int(m.group(2)), "func": m.group(3)}
                      for m in re.finditer(r"^(\S+\.py):(\d+): in (\S+)", out, re.M)]

        if run.reason:                      # timeout already recorded
            return
        code = run.exit_code
        if code == 0:
            run.clean = True
        elif code == 1:
            run.clean = True
        elif code == 2:
            run.reason = "collection error - a file could not be imported (syntax error?)"
        elif code == 5:
            run.reason = "no tests were discovered"
        else:
            run.reason = f"the test runner stopped abnormally (exit code {code})"
        if run.clean and run.total == 0:
            run.clean = False
            run.reason = "no tests were discovered"


def failure_text(run: TestRun, limit: int = 1400) -> str:
    """The part of the output that explains *why* tests failed (for the prompts/UI)."""
    out = run.output or ""
    m = re.search(r"=+ FAILURES =+\n(.*?)(?:\n=+ short test summary|\Z)", out, re.S)
    text = m.group(1) if m else out
    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "\n..."
    return text
