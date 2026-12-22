#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$ROOT"
if [ -n "${COOKIECUTTER_PYTHON:-}" ]; then
  PYTHON=$COOKIECUTTER_PYTHON
  case "$PYTHON" in /*) ;; *) PYTHON="$ROOT/$PYTHON" ;; esac
else
  CASE_ENV=${COOKIECUTTER_ENV:-$ROOT/evaluation/.venv/cookiecutter3}
  case "$CASE_ENV" in /*) ;; *) CASE_ENV="$ROOT/$CASE_ENV" ;; esac
  PYTHON="$CASE_ENV/bin/python"
  if [ ! -x "$PYTHON" ]; then
    echo "Creating the Cookiecutter test environment at $CASE_ENV"
    python3 -m venv "$CASE_ENV"
    "$CASE_ENV/bin/pip" install -r "$ROOT/evaluation/reproducibility/cookiecutter3-requirements.txt"
  fi
fi
if [ ! -x "$PYTHON" ]; then
  echo "Cookiecutter interpreter not found: $PYTHON" >&2
  exit 2
fi
TMP_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/causelyx-cookiecutter3.XXXXXX")
trap 'rm -rf "$TMP_ROOT"' EXIT HUP INT TERM
cp -R evaluation/cases_real/cookiecutter-3/repo "$TMP_ROOT/repo"

cd "$TMP_ROOT/repo"
printf '%s\n' 'Checking the unmodified buggy snapshot (expected: regression test fails).'
if "$PYTHON" -m pytest -q --no-cov tests/test_read_user_choice.py > "$TMP_ROOT/buggy.log" 2>&1; then
  cat "$TMP_ROOT/buggy.log"
  echo 'ERROR: the selected test passed on the buggy snapshot.' >&2
  exit 1
fi
if ! grep -Eq '[0-9]+ failed' "$TMP_ROOT/buggy.log"; then
  cat "$TMP_ROOT/buggy.log"
  echo 'ERROR: the buggy test run did not reach a normal failing-test result.' >&2
  exit 1
fi
grep -E '[0-9]+ failed' "$TMP_ROOT/buggy.log" | tail -1

python3 - <<'PY'
from pathlib import Path
p = Path('cookiecutter/prompt.py')
s = p.read_text()
old = 'prompt, type=click.Choice(choices), default=default\n'
new = 'prompt, type=click.Choice(choices), default=default, show_choices=False\n'
if s.count(old) != 1:
    raise SystemExit('Could not apply the pinned one-line reference fix exactly once.')
p.write_text(s.replace(old, new))
PY

printf '%s\n' 'Checking the reference-fixed snapshot (expected: all selected tests pass).'
"$PYTHON" -m pytest -q --no-cov tests/test_read_user_choice.py
