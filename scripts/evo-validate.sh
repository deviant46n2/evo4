#!/usr/bin/env bash
# Canonical local validation entry point. Run from any working directory:
#   bash scripts/evo-validate.sh
#
# CI may skip one build domain while retaining repository hygiene checks:
#   EVO_SKIP_DESKTOP=1 EVO_PYTHON=python bash scripts/evo-validate.sh
#   EVO_SKIP_PYTHON=1 bash scripts/evo-validate.sh
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT_DIR"

step() {
  printf '\n==> %s\n' "$1"
}

fail() {
  printf 'ERROR: %s\n' "$1" >&2
  exit 2
}

if [[ "${EVO_SKIP_PYTHON:-0}" != "1" ]]; then
  PYTHON_BIN="${EVO_PYTHON:-}"
  if [[ -z "$PYTHON_BIN" ]]; then
    if [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then
      PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
    else
      PYTHON_BIN="$(command -v python3 || true)"
    fi
  fi
  [[ -n "$PYTHON_BIN" ]] || fail "Python was not found. Create .venv or set EVO_PYTHON."
  command -v "$PYTHON_BIN" >/dev/null 2>&1 || fail "Configured Python executable is unavailable: $PYTHON_BIN"

  step "Python test suite"
  PYTHONPATH=src "$PYTHON_BIN" -m unittest discover -s tests -v

  step "Compile Python source and tests"
  "$PYTHON_BIN" -m compileall -q src tests

  step "Architecture dependency contract"
  PYTHONPATH=src "$PYTHON_BIN" scripts/check_architecture.py
else
  printf '\n==> Python tests and compilation skipped (EVO_SKIP_PYTHON=1)\n'
fi

step "Shell syntax"
shell_script_count=0
while IFS= read -r -d '' shell_script; do
  bash -n "$shell_script"
  printf '  OK %s\n' "${shell_script#"$ROOT_DIR"/}"
  shell_script_count=$((shell_script_count + 1))
done < <(find "$ROOT_DIR/scripts" -maxdepth 1 -type f -name '*.sh' -print0)
printf '  Checked %s shell script(s)\n' "$shell_script_count"

if [[ "${EVO_SKIP_DESKTOP:-0}" != "1" ]]; then
  command -v npm >/dev/null 2>&1 || fail "npm is required for the desktop production build."
  [[ -d "$ROOT_DIR/desktop/node_modules" ]] || fail "Desktop dependencies are missing. Run: (cd desktop && npm ci --ignore-scripts --no-audit --no-fund)"

  step "Desktop production build"
  (cd "$ROOT_DIR/desktop" && npm run build)
else
  printf '\n==> Desktop build skipped (EVO_SKIP_DESKTOP=1)\n'
fi

step "Git whitespace/error check"
if [[ -n "${EVO_DIFF_BASE:-}" ]]; then
  git cat-file -e "${EVO_DIFF_BASE}^{commit}" 2>/dev/null || fail "EVO_DIFF_BASE is not an available commit: $EVO_DIFF_BASE"
  git diff --check "${EVO_DIFF_BASE}...HEAD"
else
  git diff --check
  git diff --cached --check
fi

printf '\nValidation completed successfully.\n'
