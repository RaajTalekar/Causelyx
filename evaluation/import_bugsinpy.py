"""Import one BugsInPy bug as a Causelyx evaluation case.

    python -m evaluation.import_bugsinpy --bugsinpy ~/BugsInPy --project PySnooper --bug 3 \\
        --report "Passing a file path as the output argument crashes instead of writing the log." \\
        --create-venv

What it does (and checks, so a bad bug is rejected instead of silently polluting the results):

1. clones the project (cached) and extracts the *buggy* commit,
2. overlays the test files from the *fixed* commit (that is how BugsInPy defines a bug),
3. runs the tests on the buggy tree and again after applying the real fix,
4. keeps the bug only if at least one test fails before and passes after
   (FAIL_TO_PASS); tests that fail both times are recorded as unrelated known failures,
5. derives the faulty function from the patch (the function that contains the changed lines),
6. writes  <out>/<project>-<bug>/{repo/, meta.json}.

The bug report is yours: write it from the symptom, before you look at any results.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import Dict, List, Optional, Set, Tuple

from causelyx.config import Config
from causelyx.localize.retriever import extract_units_from_text, read_text
from causelyx.verify import VerificationModule


def run(cmd, cwd=None, check=True) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, cwd=cwd, capture_output=True)
    if check and res.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(map(str, cmd))}\n{res.stderr.decode('utf-8', 'replace')[-800:]}")
    return res


def read_kv(path: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8", errors="replace"):
            m = re.match(r'\s*([A-Za-z_]+)\s*=\s*"?(.*?)"?\s*$', line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def changed_old_lines(patch: str) -> Dict[str, Set[int]]:
    """Old-file line numbers touched by a unified diff, per file."""
    out: Dict[str, Set[int]] = {}
    cur: Optional[str] = None
    old, in_hunk = 0, False
    for line in patch.splitlines():
        m = re.match(r"diff --git a/(\S+) b/", line)
        if m:
            cur, in_hunk = m.group(1), False
            out.setdefault(cur, set())
            continue
        h = re.match(r"@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", line)
        if h:
            old, in_hunk = int(h.group(1)), True
            continue
        if cur is None or not in_hunk or line.startswith("\\"):
            continue
        if line.startswith("-") and not line.startswith("---"):
            out[cur].add(old)
            old += 1
        elif line.startswith("+") and not line.startswith("+++"):
            out[cur].add(max(old - 1, 1))          # insertion: the line before it
        else:
            old += 1
    return out


def faulty_units(repo: str, patch: str) -> Tuple[List[Dict[str, str]], List[str]]:
    faulty, notes = [], []
    for rel, lines in changed_old_lines(patch).items():
        path = os.path.join(repo, rel.replace("/", os.sep))
        if not os.path.isfile(path):
            notes.append(f"{rel}: not present in the buggy tree")
            continue
        units = extract_units_from_text(read_text(path), rel)
        for ln in sorted(lines):
            hit = [u for u in units if u.start <= ln <= u.end]
            if hit:
                u = min(hit, key=lambda x: x.end - x.start)
                entry = {"file": rel, "function": u.name, "qualname": u.qualname}
                if entry not in faulty:
                    faulty.append(entry)
            else:
                notes.append(f"{rel}:{ln} is outside any function (module-level change)")
    return faulty, notes


def run_tests(root: str, cfg: Config):
    return VerificationModule(root, cfg).run()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bugsinpy", required=True, help="path of the cloned BugsInPy repository")
    ap.add_argument("--project", required=True)
    ap.add_argument("--bug", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--report", help="bug report text, written by you from the symptom")
    g.add_argument("--report-file")
    ap.add_argument("--python", default="", help="interpreter with the project's dependencies installed")
    ap.add_argument("--create-venv", action="store_true", help="create a venv and install requirements")
    ap.add_argument("--pip", nargs="*", default=[], help="extra packages to install into the venv")
    ap.add_argument("--workdir", default=os.path.expanduser("~/bugs"))
    ap.add_argument("--out", default="evaluation/cases_real")
    ap.add_argument("--timeout", type=float, default=300.0)
    a = ap.parse_args(argv)

    base = os.path.join(os.path.expanduser(a.bugsinpy), "projects", a.project)
    bdir = os.path.join(base, "bugs", str(a.bug))
    pinfo, binfo = read_kv(os.path.join(base, "project.info")), read_kv(os.path.join(bdir, "bug.info"))
    for key in ("buggy_commit_id", "fixed_commit_id", "test_file"):
        if key not in binfo:
            raise SystemExit(f"{key} missing in {bdir}/bug.info")
    url = pinfo.get("github_url") or ""
    if not url:
        raise SystemExit(f"github_url missing in {base}/project.info")
    cid = f"{a.project.lower()}-{a.bug}"
    report = a.report if a.report else open(a.report_file, encoding="utf-8").read()
    patch = open(os.path.join(bdir, "bug_patch.txt"), encoding="utf-8", errors="replace").read()
    test_files = [t.strip() for t in binfo["test_file"].split(";") if t.strip()]

    # ---- python environment ---------------------------------------------------------
    python = a.python
    if a.create_venv:
        venv = os.path.join(os.path.expanduser(a.workdir), "venvs", cid)
        if not os.path.isdir(venv):
            run([sys.executable, "-m", "venv", venv])
        python = os.path.join(venv, "Scripts" if os.name == "nt" else "bin", "python")
        pkgs = ["pytest"] + a.pip
        print(f"installing into {venv}: {' '.join(pkgs)} + requirements.txt")
        res = run([python, "-m", "pip", "install", "-q"] + pkgs, check=False)
        print(res.stderr.decode()[-400:] if res.returncode else "  base packages installed")
        req = os.path.join(bdir, "requirements.txt")
        if os.path.isfile(req):
            res = run([python, "-m", "pip", "install", "-q", "-r", req], check=False)
            print(res.stderr.decode()[-600:] if res.returncode else "  requirements installed")
    python = python or sys.executable
    want = binfo.get("python_version", "")
    have = subprocess.run([python, "-c", "import sys;print('%d.%d' % sys.version_info[:2])"],
                          capture_output=True, text=True).stdout.strip()
    if want and have and want.split(".")[:2] != have.split(".")[:2]:
        print(f"note: the bug was recorded on Python {want}, you are using {have}; "
              "unrelated tests may fail (they will be treated as known failures).")

    # ---- clone + extract --------------------------------------------------------------------------
    clone = os.path.join(os.path.expanduser(a.workdir), "clones", a.project)
    if not os.path.isdir(clone):
        os.makedirs(os.path.dirname(clone), exist_ok=True)
        print(f"cloning {url} ...")
        run(["git", "clone", "-q", url, clone])
    out_dir = os.path.join(a.out, cid)
    repo = os.path.join(out_dir, "repo")
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(repo)
    tar = run(["git", "archive", "--format=tar", binfo["buggy_commit_id"]], cwd=clone).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(repo)
    for t in test_files:                                   # tests come from the fixed commit
        data = run(["git", "show", f"{binfo['fixed_commit_id']}:{t}"], cwd=clone).stdout
        dest = os.path.join(repo, t.replace("/", os.sep))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(data)

    # ---- validate: fails before the real fix, passes after ---------------------------------------------------
    cfg = Config(backend="baseline", python=python, runner="pytest" if python != sys.executable else "auto",
                 test_targets=test_files, test_timeout=a.timeout)
    print("running tests on the buggy version ...")
    before = run_tests(repo, cfg)
    if not before.clean:
        print(f"REJECTED: the test run is unreliable ({before.reason}). Last output:\n{before.output[-800:]}")
        shutil.rmtree(out_dir, ignore_errors=True)
        return 2
    tmp = tempfile.mkdtemp(prefix="cx-fixed-")
    fixed_tree = os.path.join(tmp, "repo")
    shutil.copytree(repo, fixed_tree)
    patch_path = os.path.join(tmp, "bug_patch.txt")
    with open(patch_path, "w", encoding="utf-8") as fh:
        fh.write(patch)
    res = run(["git", "apply", "--whitespace=nowarn", patch_path], cwd=fixed_tree, check=False)
    if res.returncode:
        print("REJECTED: the real patch does not apply:", res.stderr.decode()[-300:])
        shutil.rmtree(out_dir, ignore_errors=True)
        return 2
    print("running tests with the real fix applied ...")
    after = run_tests(fixed_tree, cfg)
    b_fail, a_fail = set(before.failed_tests), set(after.failed_tests)
    fail_to_pass = sorted(b_fail - a_fail)
    known_failing = sorted(b_fail & a_fail)
    new_failures = sorted(a_fail - b_fail)
    print(f"  before fix: {len(b_fail)} failing | after fix: {len(a_fail)} failing")
    if not after.clean or not fail_to_pass:
        why = "the test run after the fix is unreliable" if not after.clean else \
            "no test goes from failing to passing, so the bug does not reproduce here"
        print(f"REJECTED: {why}.")
        shutil.rmtree(out_dir, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)
        return 2

    # ---- faulty function from the patch -------------------------------------------------------------------------------------
    faulty, notes = faulty_units(repo, patch)
    ref_src = ""
    if len(faulty) == 1:
        fx = faulty[0]
        for u in extract_units_from_text(read_text(os.path.join(fixed_tree, fx["file"].replace("/", os.sep))), fx["file"]):
            if u.qualname == fx["qualname"]:
                ref_src = u.source
    shutil.rmtree(tmp, ignore_errors=True)
    meta = {
        "id": cid, "title": f"{a.project} bug {a.bug}", "category": "real-world", "difficulty": "real",
        "tags": ["bugsinpy", a.project.lower()], "bug_report": report.strip(),
        "faulty": [{"file": f["file"], "function": f["function"]} for f in faulty],
        "reference_fix": {"file": faulty[0]["file"] if faulty else "", "function": faulty[0]["qualname"] if faulty else "",
                          "source": ref_src},
        "source_files": [], "bugsinpy": {"project": a.project, "bug": a.bug, "python_version": want,
                                         "buggy": binfo["buggy_commit_id"], "fixed": binfo["fixed_commit_id"]},
        "env": {"python": python, "test_targets": test_files, "acceptance": "regression",
                "known_failing": known_failing, "test_timeout": a.timeout, "runner": cfg.runner},
        "fail_to_pass": fail_to_pass,
    }
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    print(f"\nIMPORTED {cid} -> {out_dir}")
    print(f"  faulty function : {', '.join(f['qualname'] for f in faulty) or '(none found)'}")
    print(f"  target tests    : {', '.join(fail_to_pass)}")
    print(f"  unrelated known failures: {len(known_failing)}" + (f"  {known_failing}" if known_failing else ""))
    for n in notes:
        print("  warning:", n)
    if new_failures:
        print("  warning: the real fix introduces new failures:", new_failures)
    if len(faulty) != 1:
        print("  warning: the fix is not confined to one function - Causelyx cannot fully repair it; "
              "keep it only as an out-of-scope example.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
