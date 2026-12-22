#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$ROOT"
DATE_TAG=${1:-$(date +%Y%m%d_%H%M%S)}
APP_PYTHON=${CAUSELYX_PYTHON:-venv/bin/python}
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
MODEL=${CAUSELYX_MODEL:-qwen2.5-coder:14b}
OUT="evaluation/results/cookiecutter3_14b_${DATE_TAG}.json"

"$APP_PYTHON" -m causelyx doctor --model "$MODEL"
"$APP_PYTHON" -m causelyx bench \
  --cases evaluation/cases_real \
  --only cookiecutter-3 \
  --repeats 3 \
  --model "$MODEL" \
  --python "$PYTHON" \
  --evidence --attempts 5 \
  --out "$OUT"

printf 'Saved run record: %s\n' "$OUT"
