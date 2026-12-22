# Architecture

```
 bug report + repo
        |
  [1 Input] --- backend reachable? repo exists? ------------------ no -> stop, repo untouched
        |
  [Baseline tests] --- clean run AND >=1 failing test? ------------ no -> stop, no model called
        |
  [2 Localization]
        |  Static-Analysis Retriever  (0 tokens)
        |     enumerate non-test .py files (sorted) -> ast -> function units
        |     keywords from report -> score units -> top-K
        |     + functions called by top-N (call-aware, +limit)
        |     + failing-test evidence (called by failing tests / traceback frames)
        |     none matched? small repo -> all units, big repo -> stop
        |  LLM Re-Ranker  (report + shortlist only)  -> one unit
        |
  [3 Repair]  <----------------------------------------------+
        |  Patch Generator (report + that ONE unit)           |
        |  Output Normaliser (fences, AST, re-indent, syntax) |  retry (<= max attempts)
        |  Patch Applier (precondition, backup, write)        |  after 2 failures on a unit:
        |                                                     |  switch suspect (callees first)
  [4 Verification]  run the project's own tests               |
        |  all pass? ----- no -> restore backup ---------------+
        |  yes
  [5 Output]  diff + token ledger + root-cause analysis
```

## Safety invariants (each has a test in `tests/test_causelyx.py`)

| Invariant | Where enforced |
|---|---|
| Tests are never candidates and never modified | `retriever.iter_source_files` excludes test files/dirs |
| Nothing runs if the baseline is unreliable or nothing fails | `pipeline._run` gate |
| Backend failure stops before the repository is touched | `pipeline._run` (before baseline) |
| Patch only applies if the target lines are unchanged | `applier.apply` -> `PatchConflict` |
| Backup lives outside the repo; restore is byte-exact; CRLF preserved | `applier` |
| Failed attempt, exception or cancel -> original restored | `pipeline` try/finally |
| Accept only if the run is clean and **all** tests pass | `pipeline` (strict mode) |
| Infinite loops cannot hang a run | `verify` timeout + process-group kill |
| No `.pyc` / `.pytest_cache` residue | `verify` (`-B`, `-p no:cacheprovider`) |

## Localization scoring

`score(unit) = #keywords found in the unit (identifiers split on _ and camelCase, light stemming)`
`            + 2  if a failing test calls the unit by name`
`            + 3  if the unit contains a traceback frame of the baseline run`

Ties are broken by name hits, then shorter source, then path/line (deterministic). With `--no-test-signal` the
score is exactly the specification's keyword count.

## Event stream

`Pipeline` emits plain dicts (`run_start, stage, baseline, index, shortlist, llm_token, selected, attempt_start,
patch, verify_result, rollback, switch_unit, attempt_end, root_cause, run_end`). The CLI prints them, the dashboard
streams them over Server-Sent Events. Nothing in the engine knows about either.

## Root-cause analysis

1. `classify_change` tokenises the buggy and fixed function, diffs the tokens and labels the defect
   (off-by-one, boundary condition, wrong operator/constant, sort order, case sensitivity, shared-state mutation,
   missing edge case, ...). Deterministic, no model.
2. The model writes a three-line explanation (root cause / why the test failed / prevention) from the report, the
   diff and the failing output.
3. If the model is unavailable or its reply is unusable, a template from step 1 is used - the UI says which.

## Backends

`LLMBackend.complete(system, prompt, max_tokens, on_token) -> Completion(text, tokens_in, tokens_out)`.
`ollama` (streaming, `/api/chat`), `openai` (any OpenAI-compatible server), `baseline` (mutation engine, no model).
Add a backend by subclassing and registering it in `llm/factory.py`.
