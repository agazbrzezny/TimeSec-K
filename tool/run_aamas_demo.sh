#!/usr/bin/env bash
# Offline guided demonstration: no compiler, Z3, API key or package installation.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
command -v python3 >/dev/null 2>&1 || { echo 'Python 3.10+ is required.' >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || { echo 'Python 3.10+ is required.' >&2; exit 1; }
port="${1:-8765}"
if [[ ! "$port" =~ ^[0-9]{1,5}$ ]]; then echo 'Usage: run_aamas_demo.sh [port]' >&2; exit 1; fi
printf '\nTimeSec-K guided demo: http://127.0.0.1:%s/demo\nOpen this address in your browser. Ctrl+C stops the local service.\n\n' "$port"
# TIMESEC_OPEN=1 also opens the page in the default browser.
exec python3 "$HERE/app.py" --host 127.0.0.1 --port "$port" ${TIMESEC_OPEN:+--open}
