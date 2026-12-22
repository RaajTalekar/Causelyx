"""Test-suite for Causelyx itself. Run:  python -m pytest tests -q   (or  python -m causelyx.minirunner)."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from causelyx.config import Config
from causelyx.llm.mutator import generate_mutants
from causelyx.localize.retriever import StaticAnalysisRetriever, extract_keywords, extract_units_from_text
from causelyx.models import FunctionUnit, PatchRecord
from causelyx.pipeline import Pipeline, sandbox_copy
from causelyx.prompts import parse_select_reply
from causelyx.repair.applier import PatchApplier, PatchConflict
from causelyx.repair.normaliser import NormaliseError, normalise
from causelyx.rootcause import classify_change
from causelyx.verify import VerificationModule

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CFG = dict(runner="builtin", backend="baseline")


def make_repo(files):
    d = tempfile.mkdtemp(prefix="cx-test-")
    for rel, text in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", newline="") as fh:
            fh.write(text)
    return d


def read(d, rel):
    with open(os.path.join(d, rel), "rb") as fh:
        return fh.read()


SHOP = {
    "shop.py": "def compute_total(items):\n    return sum(items) - 1\n\n\ndef show_total(total):\n    return 'Total: ' + str(total)\n",
    "tests/test_shop.py": "from shop import compute_total, show_total\n\n\ndef test_total():\n    assert compute_total([10, 20]) == 30\n\n\ndef test_show():\n    assert show_total(30) == 'Total: 30'\n",
}


# ---------------------------------------------------------------- retriever ----
def test_keywords_drop_stopwords_and_split_identifiers():
    kws = extract_keywords("The computeTotal helper is wrong when a user_name is empty")
    assert "computetotal" in kws and "compute" in kws and "total" in kws and "user_name" in kws
    assert "the" not in kws and "when" not in kws


def test_unit_extraction_covers_methods_and_decorators():
    text = "class A:\n    @staticmethod\n    def f(x):\n        return x\n\n    async def g(self):\n        pass\n\n\ndef h():\n    pass\n"
    units = extract_units_from_text(text, "m.py")
    assert [u.qualname for u in units] == ["A.f", "A.g", "h"]
    assert units[0].start == 2 and units[0].end == 4          # decorator line is included


def test_test_files_are_never_candidates():
    d = make_repo({**SHOP, "tests/helpers.py": "def total_helper():\n    return 1\n", "test_extra.py": "def total_x():\n    pass\n"})
    loc = StaticAnalysisRetriever(Config(**CFG, use_test_signal=False)).localize(d, "the total is wrong")
    assert all("test" not in u.file for u in loc.all_units)
    shutil.rmtree(d)


def test_callee_is_added_even_without_keyword_overlap():
    files = {"v.py": "def is_adult(age):\n    return age > 18\n\n\ndef can_vote(age, registered):\n    return is_adult(age) and registered\n\n\n" + "".join("def pad%d():\n    return %d\n\n\n" % (i, i) for i in range(14))}
    d = make_repo(files)
    cfg = Config(**CFG, use_test_signal=False)
    loc = StaticAnalysisRetriever(cfg).localize(d, "a registered voter can not vote")
    names = [u.name for u in loc.shortlist]
    assert "can_vote" in names and "is_adult" in names
    assert [u.origin for u in loc.shortlist if u.name == "is_adult"] == ["callee"]
    off = StaticAnalysisRetriever(Config(**CFG, use_test_signal=False, use_callee_expansion=False)).localize(d, "a registered voter can not vote")
    assert "is_adult" not in [u.name for u in off.shortlist]
    shutil.rmtree(d)


def test_small_repo_fallback_and_big_repo_empty():
    small = make_repo({"a.py": "def one():\n    return 1\n\n\ndef two():\n    return 2\n"})
    loc = StaticAnalysisRetriever(Config(**CFG, use_test_signal=False)).localize(small, "zzz qqq")
    assert loc.fallback and len(loc.shortlist) == 2
    big = make_repo({"a.py": "".join("def f%d():\n    return %d\n\n\n" % (i, i) for i in range(20))})
    loc = StaticAnalysisRetriever(Config(**CFG, use_test_signal=False)).localize(big, "zzz qqq")
    assert loc.shortlist == [] and "could not be narrowed" in loc.empty_reason
    shutil.rmtree(small); shutil.rmtree(big)


def test_unparsable_files_are_skipped():
    d = make_repo({"ok.py": "def fine():\n    return 1\n", "broken.py": "def oops(:\n"})
    _files, units, _chars = StaticAnalysisRetriever(Config(**CFG)).index(d)
    assert [u.name for u in units] == ["fine"]
    shutil.rmtree(d)


def test_select_reply_parsing_is_forgiving():
    assert parse_select_reply("INDEX: 2\nREASON: because", 3)[0] == 1
    assert parse_select_reply("index = [3]", 3)[0] == 2
    assert parse_select_reply("2", 3)[0] == 1
    assert parse_select_reply("INDEX: 9", 3)[0] is None
    assert parse_select_reply("no idea", 3)[0] is None


# --------------------------------------------------------------- normaliser ----
def _unit(src, name="f"):
    return FunctionUnit(uid="a::f", name=name, qualname=name, file="a.py", start=1, end=len(src.splitlines()), source=src)


def test_normaliser_strips_fences_and_commentary():
    u = _unit("def f(x):\n    return x - 1")
    out = normalise("Here you go:\n```python\ndef f(x):\n    return x\n```\nHope it helps!", u)
    assert out == "def f(x):\n    return x"


def test_normaliser_reindents_methods():
    u = _unit("    def count(self):\n        return len(self.lines)", "count")
    out = normalise("```python\ndef count(self):\n    return 1\n```", u)
    assert out == "    def count(self):\n        return 1"


def test_normaliser_extracts_method_from_whole_class():
    u = _unit("    def count(self):\n        return 0", "count")
    reply = "```python\nclass Cart:\n    def other(self):\n        pass\n\n    def count(self):\n        return 5\n```"
    assert normalise(reply, u) == "    def count(self):\n        return 5"


def test_normaliser_rejects_garbage():
    u = _unit("def f():\n    pass")
    for bad in ["", "I cannot fix this.", "```python\ndef f(:\n```"]:
        try:
            normalise(bad, u)
        except NormaliseError:
            continue
        raise AssertionError("should have rejected: %r" % bad)


# ------------------------------------------------------------------ applier ----
def test_applier_restores_byte_for_byte_and_keeps_crlf():
    text = "def a():\r\n    return 1\r\n\r\n\r\ndef b():\r\n    return 2\r\n"
    d = make_repo({"m.py": text})
    ap = PatchApplier(d)
    ap.apply(PatchRecord("m.py", "def a():\n    return 1", "def a():\n    return 99", 1, 2))
    now = read(d, "m.py")
    assert b"return 99\r\n" in now and b"\r\n\r\n\r\ndef b" in now
    ap.restore(); ap.close()
    assert read(d, "m.py") == text.encode()
    shutil.rmtree(d)


def test_applier_refuses_when_file_changed():
    d = make_repo({"m.py": "def a():\n    return 1\n"})
    ap = PatchApplier(d)
    try:
        ap.apply(PatchRecord("m.py", "def a():\n    return 2", "def a():\n    return 3", 1, 2))
    except PatchConflict:
        assert read(d, "m.py") == b"def a():\n    return 1\n"
        ap.close(); shutil.rmtree(d)
        return
    raise AssertionError("expected PatchConflict")


def test_applier_keeps_missing_final_newline():
    d = make_repo({"m.py": "def a():\n    return 1"})
    ap = PatchApplier(d)
    ap.apply(PatchRecord("m.py", "def a():\n    return 1", "def a():\n    return 2", 1, 2))
    assert read(d, "m.py") == b"def a():\n    return 2"
    ap.close(); shutil.rmtree(d)


# ------------------------------------------------------------------- verify ----
def test_verification_classifies_runs():
    d = make_repo(SHOP)
    run = VerificationModule(d, Config(**CFG)).run()
    assert run.clean and run.failed == 1 and run.passed == 1
    assert run.failed_tests == ["tests/test_shop.py::test_total"]
    shutil.rmtree(d)
    d = make_repo({"a.py": "def f(:\n", "tests/test_a.py": "import a\n\n\ndef test_x():\n    assert a.f\n"})
    bad = VerificationModule(d, Config(**CFG)).run()
    assert not bad.clean                                    # collection error is unclean
    shutil.rmtree(d)
    d = make_repo({"a.py": "x = 1\n"})
    none = VerificationModule(d, Config(**CFG)).run()
    assert not none.clean and "no tests" in none.reason
    shutil.rmtree(d)


def test_verification_timeout_is_unclean():
    d = make_repo({"a.py": "def f():\n    return 1\n", "tests/test_a.py": "import time\n\n\ndef test_slow():\n    time.sleep(30)\n"})
    run = VerificationModule(d, Config(**CFG, test_timeout=1.5)).run()
    assert not run.clean and "time limit" in run.reason
    shutil.rmtree(d)


def test_no_bytecode_residue_left_in_repo():
    d = make_repo(SHOP)
    VerificationModule(d, Config(**CFG)).run()
    leftovers = [n for _r, ds, fs in os.walk(d) for n in ds + fs if n in ("__pycache__", ".pytest_cache") or n.endswith(".pyc")]
    assert leftovers == []
    shutil.rmtree(d)


# ----------------------------------------------------------------- pipeline ----
def test_pipeline_verifies_and_explains():
    d = make_repo(SHOP)
    rep = Pipeline(Config(**CFG)).run(d, "The total shown to the customer is always one too low.")
    assert rep.status == "verified" and rep.repo_state == "modified"
    assert b"return sum(items)\n" in read(d, "shop.py") and b"- 1" not in read(d, "shop.py")
    assert rep.root_cause.category == "off-by-one"
    shutil.rmtree(d)


def test_failed_run_leaves_repo_byte_identical():
    files = dict(SHOP)
    files["shop.py"] = "def compute_total(items):\n    return sum(items) * 2 + 7\n\n\ndef show_total(total):\n    return 'Total: ' + str(total)\n"
    d = make_repo(files)
    before = read(d, "shop.py")
    rep = Pipeline(Config(**CFG, max_attempts=3)).run(d, "The total shown to the customer is wrong.")
    assert rep.status == "not_fixed" and rep.repo_state == "unchanged"
    assert read(d, "shop.py") == before
    shutil.rmtree(d)


def test_gate_when_all_tests_already_pass():
    files = dict(SHOP)
    files["shop.py"] = files["shop.py"].replace(" - 1", "")
    d = make_repo(files)
    rep = Pipeline(Config(**CFG)).run(d, "something is wrong with the total")
    assert rep.status == "could_not_run" and "no failing test" in rep.message
    assert rep.attempts == []                               # model never invoked
    shutil.rmtree(d)


def test_gate_when_baseline_is_unclean():
    d = make_repo({"a.py": "def f(:\n", "tests/test_a.py": "import a\n\n\ndef test_x():\n    assert a.f\n"})
    rep = Pipeline(Config(**CFG)).run(d, "f is broken")
    assert rep.status == "could_not_run" and "cannot be verified" in rep.message
    shutil.rmtree(d)


def test_gate_when_backend_unreachable_repo_untouched():
    d = make_repo(SHOP)
    before = read(d, "shop.py")
    rep = Pipeline(Config(backend="ollama", host="http://127.0.0.1:9", runner="builtin")).run(d, "total is wrong")
    assert rep.status == "could_not_run" and "Cannot reach Ollama" in rep.message
    assert read(d, "shop.py") == before and rep.baseline is None   # not even the tests were run
    shutil.rmtree(d)


def test_partial_fix_is_rejected_in_strict_mode():
    files = {"m.py": "def f(x):\n    return x + 1\n\n\ndef g(x):\n    return x + 1\n",
             "tests/test_m.py": "from m import f, g\n\n\ndef test_f():\n    assert f(1) == 1\n\n\ndef test_g():\n    assert g(1) == 1\n"}
    d = make_repo(files)
    rep = Pipeline(Config(**CFG, max_attempts=2)).run(d, "f and g both wrong")
    assert rep.status == "not_fixed"          # fixing only one of the two functions must not be accepted
    shutil.rmtree(d)


def test_switches_to_callee_after_failures():
    d, cleanup = sandbox_copy(os.path.join(ROOT, "demo", "library"))
    cfg = Config(**CFG, max_attempts=4)
    events = []
    rep = Pipeline(cfg, on_event=events.append).run(d, "Readers are undercharged for late returns of library books - the penalty is always a little short.")
    assert rep.status == "verified" and rep.selected["name"] == "days_between"
    assert any(e["type"] == "switch_unit" for e in events)
    cleanup()


# ------------------------------------------------------------- ollama (fake) ----
def test_real_ollama_client_against_fake_server():
    from fake_ollama import make_server

    def responder(system, user):
        if "SELECT_UNIT" in system:
            return "INDEX: 1\nREASON: x"
        if "REPAIR_FUNCTION" in system:
            return "Sure!\n```python\ndef compute_total(items):\n    return sum(items)\n```\nDone."
        return "ROOT CAUSE: stray minus one.\nWHY TESTS FAILED: 29 != 30.\nPREVENTION: test totals."

    srv, url = make_server(responder)
    d = make_repo(SHOP)
    rep = Pipeline(Config(backend="ollama", host=url, model="qwen2.5-coder:7b", runner="builtin")).run(d, "The total is always one too low.")
    assert rep.status == "verified" and rep.tokens_total > 0 and rep.root_cause.source == "llm"
    srv.shutdown(); shutil.rmtree(d)


# ---------------------------------------------------------- mutator / rca ----
def test_mutator_and_classifier_agree():
    ms = generate_mutants("def f(a):\n    return a > 18\n")
    assert any("return a >= 18" in m.source for m in ms)
    assert classify_change("def f(a):\n    return a > 18", "def f(a):\n    return a >= 18")[0] == "boundary-condition"
    assert classify_change("def f(x):\n    return x - 1", "def f(x):\n    return x")[0] == "off-by-one"
    assert classify_change("def f(x):\n    return sorted(x)", "def f(x):\n    return sorted(x, reverse=True)")[0] == "sort-order"
    assert classify_change("def f(d):\n    d.update(1)\n    return d", "def f(d):\n    d = dict(d)\n    d.update(1)\n    return d")[0] == "shared-state-mutation"


# ------------------------------------------------------------------ dataset ----
def test_every_dataset_case_is_valid():
    from evaluation.dataset import apply_reference_fix, load_cases
    cases = load_cases()
    assert len(cases) == 17
    for case in cases:
        work, cleanup = sandbox_copy(case.repo)
        cfg = Config(**CFG)
        base = VerificationModule(work, cfg).run()
        assert base.clean and base.failed > 0, case.id
        apply_reference_fix(work, case)
        assert VerificationModule(work, cfg).run().all_passed, case.id
        cleanup()


def test_localization_ablation_improves_with_each_idea():
    from evaluation.benchmark import localization_ablation
    from evaluation.dataset import load_cases
    ab = localization_ablation(load_cases(), Config(**CFG))["summary"]
    assert ab["v1"]["recall"] < ab["v2"]["recall"] <= ab["v3"]["recall"]
    assert ab["v3"]["mrr"] >= ab["v2"]["mrr"]


# ------------------------------------------- real pytest output formats ----
def _classify(output, code):
    from causelyx.models import TestRun
    vm = VerificationModule(tempfile.gettempdir(), Config(**CFG))
    run = TestRun(exit_code=code, output=output)
    vm._classify(run)
    return run


def test_parses_real_pytest_failure_output():
    out = (".F" + " " * 60 + "[100%]\n"
           "=================================== FAILURES ===================================\n"
           "_________________________________ test_total ___________________________________\n"
           "tests/test_shop.py:5: in test_total\n    assert compute_total([10, 20]) == 30\n"
           "E   assert 29 == 30\nE    +  where 29 = compute_total([10, 20])\n"
           "=========================== short test summary info ============================\n"
           "FAILED tests/test_shop.py::test_total - assert 29 == 30\n"
           "1 failed, 1 passed, 1 warning in 0.02s\n")
    r = _classify(out, 1)
    assert r.clean and r.failed == 1 and r.passed == 1 and r.total == 2
    assert r.failed_tests == ["tests/test_shop.py::test_total"]
    assert r.frames[0] == {"file": "tests/test_shop.py", "line": 5, "func": "test_total"}


def test_parses_real_pytest_crash_traceback_into_source_frame():
    out = ("F\n=================================== FAILURES ===================================\n"
           "tests/test_stats.py:5: in test_largest_empty\n    assert largest([]) is None\n"
           "stats.py:2: in largest\n    best = items[0]\nE   IndexError: list index out of range\n"
           "=========================== short test summary info ============================\n"
           "FAILED tests/test_stats.py::test_largest_empty - IndexError: list index out of range\n"
           "1 failed in 0.01s\n")
    r = _classify(out, 1)
    assert any(f["file"] == "stats.py" and f["func"] == "largest" for f in r.frames)


def test_parses_real_pytest_all_pass_collection_error_and_no_tests():
    ok = _classify("..\n2 passed in 0.01s\n", 0)
    assert ok.clean and ok.all_passed
    coll = _classify("==== ERRORS ====\nERROR tests/test_a.py\n!!!! Interrupted: 1 error during collection !!!!\n1 error in 0.05s\n", 2)
    assert not coll.clean and "collection" in coll.reason
    none = _classify("no tests ran in 0.01s\n", 5)
    assert not none.clean and "no tests" in none.reason


# ------------------------------------------------------- class context ----
def test_class_context_shows_attribute_definitions_only_for_methods():
    from causelyx.repair.context import class_context
    from causelyx.prompts import build_repair_prompt
    root = os.path.join(ROOT, "evaluation", "cases", "cart-count-sibling", "repo")
    text = open(os.path.join(root, "cart.py")).read()
    units = {u.name: u for u in extract_units_from_text(text, "cart.py")}
    ctx = class_context(root, units["count"])
    assert "self.lines = {}" in ctx and "(price, qty)" in ctx          # __init__ and add() explain the structure
    assert "def total" not in ctx and "other methods: total, is_empty" in ctx
    assert "RELATED CODE FROM THE SAME CLASS" in build_repair_prompt("x", units["count"], 1, 3, 1, None, None, ctx)
    plain = extract_units_from_text("def f():\n    return 1\n", "m.py")[0]
    assert class_context(root, plain) == ""


def test_pipeline_runs_with_class_context_enabled():
    d, cleanup = sandbox_copy(os.path.join(ROOT, "evaluation", "cases", "sum-range-off-by-one", "repo"))
    rep = Pipeline(Config(**CFG, class_context=True)).run(d, "sum_range(1, 5) returns 10 but should include the last number.")
    assert rep.status == "verified"
    cleanup()


def test_strict_metric_separates_plausible_from_correct_fixes():
    from evaluation.benchmark import run_case
    from evaluation.dataset import load_cases
    cfg = Config(**CFG, max_attempts=4)
    cases = {c.id: c for c in load_cases()}
    good = run_case(cases["top-scores-order"], cfg)
    assert good["fixed"] and good["fix_at_fault"] and good["patched"].endswith("top_scores")
    # keyword-only localization cannot see the faulty helper in this case
    off = Config(**CFG, max_attempts=4, use_callee_expansion=False, use_test_signal=False)
    res = run_case(cases["adult-boundary"], off)
    assert res["shortlist_hit"] is False and res["fix_at_fault"] is False


# ------------------------------------------- regression acceptance + importer ----
def _git(cwd, *args):
    import subprocess
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True, capture_output=True)


def make_fake_bugsinpy():
    """A local git repo with a buggy and a fixed commit, plus the BugsInPy metadata layout."""
    import subprocess
    root = tempfile.mkdtemp(prefix="cx-bip-")
    proj = os.path.join(root, "upstream")
    os.makedirs(os.path.join(proj, "pkg"))
    os.makedirs(os.path.join(proj, "tests"))
    buggy = ("def span_total(a, b):\n    total = 0\n    for i in range(a, b):\n        total += i\n    return total\n\n\n"
             "def other():\n    return 1\n")
    open(os.path.join(proj, "pkg", "__init__.py"), "w").write("")
    open(os.path.join(proj, "pkg", "mod.py"), "w").write(buggy)
    tests = ("from pkg.mod import span_total, other\n\n\ndef test_span():\n    assert span_total(1, 3) == 6\n\n\n"
             "def test_other():\n    assert other() == 1\n\n\ndef test_unrelated_always_fails():\n    assert 1 == 2\n")
    _git(proj, "init", "-q")
    open(os.path.join(proj, "tests", "test_mod.py"), "w").write("def test_placeholder():\n    assert True\n")
    _git(proj, "add", "-A"); _git(proj, "commit", "-q", "-m", "buggy")
    buggy_id = subprocess.run(["git", "rev-parse", "HEAD"], cwd=proj, capture_output=True, text=True).stdout.strip()
    open(os.path.join(proj, "pkg", "mod.py"), "w").write(buggy.replace("range(a, b)", "range(a, b + 1)"))
    open(os.path.join(proj, "tests", "test_mod.py"), "w").write(tests)
    _git(proj, "add", "-A"); _git(proj, "commit", "-q", "-m", "fix")
    fixed_id = subprocess.run(["git", "rev-parse", "HEAD"], cwd=proj, capture_output=True, text=True).stdout.strip()
    bip = os.path.join(root, "BugsInPy", "projects", "Demo")
    os.makedirs(os.path.join(bip, "bugs", "1"))
    open(os.path.join(bip, "project.info"), "w").write('github_url="%s"\n' % proj)
    open(os.path.join(bip, "bugs", "1", "bug.info"), "w").write(
        'python_version="3.8.1"\nbuggy_commit_id="%s"\nfixed_commit_id="%s"\ntest_file="tests/test_mod.py"\n' % (buggy_id, fixed_id))
    patch = subprocess.run(["git", "diff", buggy_id, fixed_id, "--", "pkg/mod.py"], cwd=proj, capture_output=True, text=True).stdout
    open(os.path.join(bip, "bugs", "1", "bug_patch.txt"), "w").write(patch)
    return root


def test_importer_builds_validated_case_and_regression_acceptance_repairs_it():
    from evaluation import import_bugsinpy
    from evaluation.dataset import load_cases
    root = make_fake_bugsinpy()
    out = os.path.join(root, "cases")
    rc = import_bugsinpy.main(["--bugsinpy", os.path.join(root, "BugsInPy"), "--project", "Demo", "--bug", "1",
                               "--report", "Totals over a range leave out the last number.",
                               "--workdir", os.path.join(root, "work"), "--out", out])
    assert rc == 0
    case = load_cases(out)[0]
    assert case.id == "demo-1" and case.faulty == [{"file": "pkg/mod.py", "function": "span_total"}]
    assert case.env["acceptance"] == "regression"
    assert case.env["known_failing"] == ["tests/test_mod.py::test_unrelated_always_fails"]
    # the strict rule can never accept a fix here (an unrelated test always fails) ...
    work, cleanup = sandbox_copy(case.repo)
    strict = Pipeline(Config(**CFG, test_targets=case.env["test_targets"], max_attempts=4)).run(work, case.bug_report)
    assert strict.status == "not_fixed"
    cleanup()
    # ... the regression rule accepts the real fix because only the target test must flip
    rep = None
    work, cleanup = sandbox_copy(case.repo)
    rep = Pipeline(case.config_for(Config(**CFG, max_attempts=4))).run(work, case.bug_report)
    assert rep.status == "verified" and rep.selected["name"] == "span_total"
    assert "unrelated test(s) fail as before" in rep.attempts[-1].note
    cleanup(); shutil.rmtree(root, ignore_errors=True)


def test_importer_rejects_an_inconsistent_bug():
    from evaluation import import_bugsinpy
    root = make_fake_bugsinpy()
    info = os.path.join(root, "BugsInPy", "projects", "Demo", "bugs", "1", "bug.info")
    fixed = [l for l in open(info) if "fixed_commit_id" in l][0]
    text = open(info).read().replace([l for l in open(info) if "buggy_commit_id" in l][0], fixed.replace("fixed", "buggy"))
    open(info, "w").write(text)                       # buggy == fixed -> nothing flips from fail to pass
    rc = import_bugsinpy.main(["--bugsinpy", os.path.join(root, "BugsInPy"), "--project", "Demo", "--bug", "1",
                               "--report", "x", "--workdir", os.path.join(root, "work"), "--out", os.path.join(root, "cases")])
    assert rc == 2 and not os.path.exists(os.path.join(root, "cases", "demo-1"))
    shutil.rmtree(root, ignore_errors=True)


def test_changed_line_to_function_mapping():
    from evaluation.import_bugsinpy import changed_old_lines
    patch = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -3,4 +3,5 @@ def f():\n a\n-b\n+c\n+d\n e\n"
    assert changed_old_lines(patch) == {"m.py": {4}}


def test_parses_old_pytest_3x_output_with_parametrised_ids():
    out = ("=== test session starts ===\n"
           "tests/rules/test_mkdir_p.py:30: in test_get_new_command\n"
           "    assert get_new_command(command, None) == new_command\n"
           "E   AssertionError: assert 'a' == 'b'\n"
           "=== short test summary info ===\n"
           "FAIL tests/rules/test_mkdir_p.py::test_get_new_command[command1-hdfs dfs -mkdir -p foo/bar/baz]\n"
           "FAIL tests/rules/test_mkdir_p.py::test_get_new_command[command2-./bin/hdfs dfs -mkdir -p foo/bar/baz]\n"
           "=== 2 failed, 9 passed in 0.04 seconds ===\n")
    r = _classify(out, 1)
    assert r.clean and r.failed == 2 and r.passed == 9 and r.total == 11
    assert r.failed_tests == ["tests/rules/test_mkdir_p.py::test_get_new_command[command1-hdfs dfs -mkdir -p foo/bar/baz]",
                              "tests/rules/test_mkdir_p.py::test_get_new_command[command2-./bin/hdfs dfs -mkdir -p foo/bar/baz]"]


def test_test_signal_handles_parametrised_failing_tests():
    from causelyx.localize.retriever import build_test_signal
    from causelyx.models import TestRun
    d = make_repo({"rule.py": "def get_new_command(c):\n    return c\n",
                   "tests/test_rule.py": "from rule import get_new_command\n\n\ndef test_cmd(x=1):\n    assert get_new_command('a') == 'b'\n"})
    sig = build_test_signal(d, TestRun(failed_tests=["tests/test_rule.py::test_cmd[case1-a b c]"]))
    assert "get_new_command" in sig.called_names
    shutil.rmtree(d)


def test_benchmark_refuses_placeholder_bug_reports():
    from evaluation.benchmark import placeholder_cases

    class C:
        def __init__(self, i, r):
            self.id, self.bug_report = i, r
    cases = [C("a", "temporary"), C("b", "x"), C("c", "Totals are always one too low for every order."), C("d", "too short")]
    assert placeholder_cases(cases) == ["a", "b", "d"]
