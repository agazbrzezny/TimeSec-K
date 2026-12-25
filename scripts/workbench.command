#!/bin/bash
# macOS: double-click to start the full workbench. Builds the C++ engines on first use.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec bash "$ROOT/tool/run_workbench.sh" "$@"
