#!/bin/bash
# macOS: double-click to start the guided demonstration (needs Python 3.10+ only).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TIMESEC_OPEN=1 exec bash "$ROOT/tool/run_aamas_demo.sh" "$@"
