# Demo script (about 10 minutes)

## Before the panel arrives (do this once, the day before)

1. `ollama pull qwen2.5-coder:7b`, then `python -m causelyx doctor` - all green.
2. **Run the real benchmark and keep the numbers:** `python -m causelyx bench --repeats 3` (takes a while on a laptop).
   Your results appear in the dashboard's *Benchmark -> Saved results* list. Quote *your* numbers, not mine.
3. Warm the model right before presenting: `ollama run qwen2.5-coder:7b "hi"` (first load is slow).
4. Start `python -m causelyx serve`. Keep a second terminal open for the CLI.
5. Backup plan if the model misbehaves live: switch Backend to *Rule-based baseline* - the pipeline still runs, and
   you can say so honestly ("this is the model-free reference engine").

## Flow

| Min | Do | Say |
|---|---|---|
| 0:00 | **How it works** tab | "Locate, repair, verify - plus a Phase-II stage that explains why the bug happened. Six safety gates make a green result trustworthy." |
| 1:00 | Debug tab, case `sum-range-off-by-one`, **Run** | "First it runs our tests to prove the bug is real. Only functions are shown to the model - see the funnel: X% of the repository never reaches it." Point at the diff, then the green verdict and the root-cause card. |
| 3:00 | Case `shipping-callee` (or `adult-boundary`), **Preview localization** first | "The report says *order total* - nothing about shipping. The faulty function shares no word with the report. It is on the list only because `order_total` **calls** it (arrow on the map). Keyword-only search - our Phase-I v1 - misses it." |
| 4:30 | **Run** the same case | Show the model's reason in the shortlist box, the attempt cards, a rejected patch being **rolled back** (loop arrow turns red), the retry that sees the previous failure. |
| 6:00 | Pick a hard case the model fails (or lower *Repair attempts* to 1) | "When it cannot fix a bug it says so and leaves the repository untouched - it never claims an unverified fix." |
| 7:00 | **My repository** -> `demo/library` with `BUG_REPORT.txt` | "32 functions across 8 files. The fault is in `days_between`; the report mentions *late returns*." Run; open the map. |
| 8:30 | **Benchmark** tab | Ablation table (recall 88% -> 100%), your saved real run: repair rate, tokens per verified fix, per-category chart. |
| 9:30 | Close | Limitations (Python, one function, test-dependent) and future work (multi-file, other languages, IDE plugin). |

## Things that impress

* The **function map** lighting up as the search narrows - say "this is what the model *doesn't* see".
* The **ground-truth** line after a demo-case run: where the seeded bug really was, and whether the shortlist had it.
* Pull the plug on Ollama mid-demo -> clear error, repository untouched (gate 1).
* `python -m causelyx fix ... --no-test-signal --no-callee` reproduces the Phase-I behaviour for a live A/B.
