# Reproducing the real-bug evaluation

This package adds a full-repository BugsInPy Cookiecutter case from a project not
used in the earlier demo. The bug is Cookiecutter bug 3: Click displays the
choice list twice because `read_user_choice` already formats the options and
then leaves Click's `show_choices` enabled. The case contains the full buggy
repository snapshot, target regression tests, upstream buggy/fixed commit IDs,
and reference fix.

The case is prepared, but no 14B result is claimed yet. Run the command below
on the user's machine with Ollama available, then preserve its JSON and CSV as
the measured result. Do not add an unrun case to the paper's results table.

## Run Cookiecutter bug 3

From the Causelyx project root:

```sh
ollama pull qwen2.5-coder:14b
sh evaluation/reproducibility/validate_cookiecutter3.sh
sh evaluation/reproducibility/run_cookiecutter3.sh
```

Both scripts create `evaluation/.venv/cookiecutter3` and install the pinned
packages on first use. The benchmark writes JSON and CSV. Pass a date tag to
the run script to choose the output name, for example:

```sh
sh evaluation/reproducibility/run_cookiecutter3.sh 20261127
```

The JSON preserves each patch, test output, token count, model settings, and
runtime. Keep every failed run in the denominator.

## Case scope and interpretation

Cookiecutter bug 3 is one independent real bug instance from a full upstream
repository snapshot. It broadens project coverage beyond the previously used
PySnooper and focused HTTPie examples, but one added bug still does not support
a population-level real-world success claim. The case was selected after the
original study and is a follow-up case, not a preregistered benchmark. Repeats
are clustered within the same bug and must not be counted as independent bugs.

The pinned upstream revisions and target test are in
`evaluation/cases_real/cookiecutter-3/meta.json`. The Python test environment is
isolated from Causelyx's own virtual environment so Click 7.1.2 and the older
repository dependencies do not disturb the app. Results can vary with model
quantization, Ollama version, and runtime environment; include those details
when reporting the run.
