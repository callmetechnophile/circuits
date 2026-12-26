#!/usr/bin/env sh
# CIRCUIT local MCP installer wrapper for Linux and macOS (stdlib Python).
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)"

if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PY="${REPO_ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PY="$(command -v python3)"
else
  PY="$(command -v python)"
fi

exec "$PY" "${SCRIPT_DIR}/install.py" "$@" --repo-root "$REPO_ROOT"
