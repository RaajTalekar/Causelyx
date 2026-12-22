# PySnooper real-bug demo (focused reproduction)

This is a small, self-contained reproduction of the real PySnooper file-output bug imported as `pysnooper-3` in `../../evaluation/cases_real/`. It keeps the faulty `get_write_function` behavior and the essential regression test, while omitting the full project's unrelated code and dependencies so it is easy to try in the Causelyx dashboard.

The original behavior is intentionally buggy: passing a file path creates a writer that refers to an undefined variable when called. The regression test should fail before repair with `NameError`. Causelyx should identify `get_write_function`, repair it, and make the test pass.

## Open it in Causelyx

1. From the project root, start the dashboard:

   ```bash
   venv/bin/python -m causelyx serve
   ```

2. In the browser panel, choose **My repository**.
3. Enter the absolute folder path to this directory (the folder containing `pysnooper/` and `tests/`).
4. Paste this bug report into the bug-report box:

   > When a file path is passed as the trace output, PySnooper should append trace text to that file. Instead, writing the trace crashes with a NameError.

5. Keep the backend on **Local model (Ollama)**, choose `qwen2.5-coder:7b`, enable **Failing-test evidence** and set **Repair attempts** to 5. Click **Run Causelyx**.

Causelyx runs in a temporary copy. The original reproduction remains buggy after the demo. A green result means the generated patch passed the test in that temporary copy.

## Provenance and scope

This is a focused teaching reproduction of PySnooper's BugsInPy bug 3, not a clone of the complete upstream repository. The broader imported case and its source commits are recorded in `../../evaluation/cases_real/pysnooper-3/meta.json`.
