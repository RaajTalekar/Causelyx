# Causelyx

**An AI-assisted framework for repository-level bug localization, repair and root-cause analysis.**

Give Causelyx a Python repository (with tests) and a bug report written in plain English. It will

1. **run your tests first** to prove there is a real, reproducible failure;
2. **locate** the faulty function without sending the whole repository to a model
   (AST + keywords + call graph + failing-test evidence, then a model picks one function);
3. **repair** only that function using a **local** model (Ollama + Qwen2.5-Coder 7B) - code never leaves the machine;
4. **verify** the patch with your own tests - *every* test must pass, otherwise the file is rolled back and it retries;
5. **explain the root cause** - what was wrong, why the test failed, how to prevent it.

It ships with a CLI, a live web dashboard, an evaluation dataset of 17 seeded bugs, and a benchmark harness.
Zero third-party dependencies (pytest is only needed to run the *target's* tests, and has a built-in fallback).

---------------------------------------------------------------------------------------------------

## Quick start

```bash
# 1. local model (once)
ollama pull qwen2.5-coder:7b          # then keep the Ollama app / `ollama serve` running

# 2. project
pip install -r requirements.txt       # just pytest
python -m causelyx doctor             # checks Python, pytest and the model

# 3. dashboard (opens http://127.0.0.1:8765)
python -m causelyx serve
```

No model available? Choose **Rule-based baseline** in the dashboard (or `--backend baseline`). It runs the *entire*
pipeline with a model-free mutation repairer. It is deliberately weak (it is the reference point for the evaluation),
and the UI labels it clearly - it is a safety net for demos, not "the AI".

### Command line

```bash
# fix a bug (works in place; add --sandbox to work on a temp copy)
python -m causelyx fix demo/library --bug-file demo/library/BUG_REPORT.txt --sandbox

python -m causelyx fix path/to/repo --bug "Totals are one too low" --json report.json --markdown report.md

# localization only (no model): see the call-aware shortlist
python -m causelyx localize demo/library --bug "Readers are undercharged for late returns"

# evaluation
python -m causelyx bench --repeats 3                       # full pipeline on the 17 bugs, saves JSON + CSV
python -m causelyx bench --localization-only               # instant ablation, no model
python -m evaluation.compare evaluation/results/a.csv evaluation/results/b.csv
```

Exit codes: `0` verified fix - `1` no verified fix - `2` run could not be performed.

Useful switches: `--attempts N`, `--top-k K`, `--no-callee`, `--no-test-signal` (paper-exact Phase-I localization),
`--no-explain`, `--evidence` (show failing-test output on the first attempt), `--class-context` (for methods, also show the code that defines the attributes they use), `--runner pytest|builtin`,
`--backend openai --host <url> --api-key <key>` (any OpenAI-compatible server).

---------------------------------------------------------------------------------------------------

## How it maps to the specification

| Spec element | File |
|---|---|
| 102 Input Interface (validation, backend check, 3 exit statuses) | `causelyx/cli.py`, `causelyx/pipeline.py` |
| 104 Pipeline Orchestrator (gates, retry loop, rollback) | `causelyx/pipeline.py` |
| 110 Verification Module (clean/unclean, timeout, no bytecode residue) | `causelyx/verify.py`, `causelyx/minirunner.py` |
| 114 Static-Analysis Retriever (S302-S326, call-aware shortlist, fallback) | `causelyx/localize/retriever.py` |
| 116 LLM Re-Ranker (graceful fallback to top rank) | `causelyx/localize/reranker.py`, `causelyx/prompts.py` |
| 120 Patch Generator | `causelyx/repair/generator.py` |
| 122 Output Normaliser (fences, AST isolation, re-indent) | `causelyx/repair/normaliser.py` |
| 124 Patch Applier (precondition, backup, restore, discard) | `causelyx/repair/applier.py` |
| 126/128/130 Backend interface, Local (Ollama), Hosted | `causelyx/llm/` |
| 132 Token Accounting | `causelyx/tokens.py` |
| 134 Report and Diff Output | `causelyx/report.py`, dashboard |

**Phase-II additions** (each can be switched off): root-cause analysis (`rootcause.py`), failing-test evidence in
localization, retries that show the model its rejected patch, callee-first suspect switching, rule-based baseline,
evaluation harness, web dashboard. Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---------------------------------------------------------------------------------------------------

## Evaluation

`evaluation/cases/` holds 17 small repositories, each with one seeded bug, a test suite, a plain-English bug report
and a reference fix (the same case names as the Phase-I report). `python -m pytest tests` verifies that every case
fails before the reference fix and passes after it.

Two experiments:

* **End-to-end repair** - repair rate, tokens, seconds, tokens per verified fix, whether the fault was in the
  shortlist and whether the re-ranker picked it. Needs a model: `python -m causelyx bench --repeats 3`.
* **Localization ablation** - keyword only (Phase-I v1) vs + call-aware expansion (v2) vs + failing-test evidence.
  Deterministic and model-free. Measured on this dataset:

| Variant | Fault in shortlist | MRR |
|---|---|---|
| Keyword only (v1) | 88.2 % | 0.745 |
| + call-aware expansion (v2) | 100 % | 0.784 |
| + failing-test evidence (final) | 100 % | 0.804 |

`evaluation/results/` contains one **rule-based baseline** run (no model: 3/17 repaired). **Run the benchmark with
your own model before the review and use those numbers** - this repository does not contain Qwen results.

## Tests

```bash
python -m pytest tests -q          # or, without pytest:  python -m causelyx.minirunner
```

31 tests cover: retriever (stop-words, test-file exclusion, call-aware shortlist, fallback), normaliser (fences,
commentary, whole-class replies, re-indent), applier (byte-exact restore, CRLF, conflict refusal), verifier
(clean/unclean, timeout, no residue, real pytest output formats), pipeline safety gates, the Ollama client against a
fake streaming server, dataset validity, and the ablation.

## Honest limitations

* Python only; one function per patch (multi-function / multi-file repairs are future work).
* Verification is only as strong as the repository's tests - weak tests can accept a wrong fix.
* A 7B model will not repair every bug; the pipeline's job is to never *claim* a fix it has not verified.
* The 17-case dataset is small and synthetic. Treat results as a controlled study, not a SWE-bench claim.
* Tests execute with the target's own code (as pytest always does) - run untrusted repositories in a container.

## Project layout

```
causelyx/            engine (pipeline, localize/, repair/, llm/, verify, rootcause, server/)
  server/static/     dashboard (index.html, app.css, app.js)
evaluation/          dataset (cases/), benchmark, compare, results/
demo/                shop/ (spec example) and library/ (7 modules, bug found via call graph)
tests/               test-suite + fake Ollama server
docs/                ARCHITECTURE.md, DEMO_SCRIPT.md, VIVA_QA.md
```
AI-Assisted Bug Localization and Root-Cause Analysis
