# Likely panel questions

**Why not just paste the repository into ChatGPT?**
Context cost and privacy. Causelyx shows the model a shortlist, then one function - typically a small fraction of the
repository (the dashboard shows the exact figure) - and the model runs locally, so source never leaves the machine.
A chat assistant also cannot run your tests; Causelyx accepts a patch only when they pass.

**How is this different from SWE-agent / agentic repair?**
Agents explore with many model calls and usually need large hosted models. Causelyx's retrieval is deterministic and
costs zero tokens; the model is called once to pick a function and once to repair it (plus retries). Trade-off: it is
less flexible (one function, Python).

**What stops it from "fixing" a bug by editing the tests?**
Test files and directories are excluded from the candidates, and acceptance requires the *unmodified* suite to pass.

**What if the model's patch fixes one failing test but breaks another?**
Rejected and rolled back. Acceptance requires every test to pass - a reduced failure count is not enough (an
alternative non-strict mode exists but is off by default).

**What if the tests are weak?**
Then a wrong fix can pass. That is the main threat to validity; we state it. The root-cause card and diff let a human
review the change. Future work: mutation-testing the suite, or generating extra tests.

**Why AST and keywords instead of embeddings?**
Deterministic, explainable, zero-cost and runs on a laptop. Embeddings are listed as an alternative embodiment; the
retrieval stage is isolated, so it can be swapped. The ablation shows each cheap signal's value.

**What does "call-aware" buy you?**
Bug reports describe symptoms; the fault is often in a helper the matching function calls. Adding callees raised the
fault-in-shortlist rate from 88.2% to 100% on our dataset (Phase-I v1 -> v2).

**How do you evaluate localization separately from repair?**
Two metrics independent of the model: fault-in-shortlist (recall) and rank (MRR), plus whether the re-ranker selected
the right unit. This answers the Phase-I gap "localization is the weak link".

**How do you know the root cause is right?**
The *category* is computed deterministically from the AST/token diff of a verified fix. The prose is model-written
and labelled as such; if no model is available a template is used and the UI says so.

**Why include a rule-based baseline?**
A research control: it shows how much the language model adds over blind mutation, and it keeps the demo alive
offline. It is never presented as AI.

**Threats to validity?**
Small synthetic dataset; single-function bugs; non-determinism of LLMs (hence `--repeats`); weak tests; localization
metrics depend on dataset design. We report them rather than hide them.

**How do you handle failures safely?**
Backup outside the repo, precondition check, restore after every failure/exception/cancel, test timeout with
process-group kill, no bytecode/cache residue. Each invariant has an automated test.

**Scalability?**
Parsing is linear in repository size; model cost depends on the shortlist, not the repository. The limit is the
test-suite runtime (run once per attempt) - future work: run only relevant tests.

**SDG alignment?**
SDG 9 (industry, innovation, infrastructure): an offline, free tool lowers the barrier for students and small teams.

**Future work?**
Multi-function/multi-file patches, other languages (swap parser + runner), embedding retrieval, selective test
execution, container isolation, IDE/CI integration, larger benchmarks (BugsInPy).
