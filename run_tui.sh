#!/usr/bin/env bash
set -euo pipefail

FANFILM_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null 2>&1 && pwd )"
cd "$FANFILM_DIR"

if command -v uv >/dev/null 2>&1; then
    exec uv run --frozen fanfilm-tui "$@"
fi

if [ -x .venv/bin/python ]; then
    exec .venv/bin/python fanfilm_tui.py "$@"
fi

echo "Install uv and run 'uv sync --frozen', or install fanfilm-tui with Python 3.12+." >&2
exit 1
