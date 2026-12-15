#!/usr/bin/env bash
# Run in Ubuntu/WSL. Only the local output directory receives new data.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
export SINAI_OUT="${SINAI_OUT:-$here/../../sinai-live}"
export SINAI_MODE="${1:-inventory}"
case "$SINAI_MODE" in inventory|pilot|full) ;; *) echo "Use inventory, pilot or full" >&2; exit 2 ;; esac
mkdir -p "$SINAI_OUT"
export SINAI_OUT="$(cd "$SINAI_OUT" && pwd)"
export SINAI_SCRIPTS="$here"
cd "${ESCRIPTORIUM_ROOT:-$HOME/escriptorium-local}"
source scripts/common.sh
load_runtime_env
cd "$UPSTREAM_DIR/app"
export PGOPTIONS="-c default_transaction_read_only=on"
export PYTHONDONTWRITEBYTECODE=1
echo "Reading Sinai $SINAI_MODE from eScriptorium. Output in $SINAI_OUT"
"$ESCRIPTORIUM_VENV/bin/python" manage.py shell < "$here/sinai_inventory.py"
