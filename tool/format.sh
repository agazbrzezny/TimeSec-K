#!/usr/bin/env bash
# Format the TimeSec-K sources. Run from anywhere:
#
#   bash tool/format.sh           rewrite files in place
#   bash tool/format.sh --check   report files that would change; exit 1 if any
#
# Scope: all Python under tool/, the browser JavaScript and CSS, the JavaScript
# tests, and the C++ checkers in tool/native_exact/. Not formatted on purpose:
# the engine sources (tool/native/src, tool/bmc_archive), which keep their
# archive layout, and the HTML pages, whose exact tags the browser check
# scripts match as text.
#
# Developer tools, pinned so that every run gives the same result:
#   python3 -m pip install black==26.5.1 clang-format==23.1.5
#   Node.js with npx (Prettier 3.10.2 is fetched on first use)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BLACK_VERSION=26.5.1
PRETTIER_VERSION=3.10.2
CLANG_FORMAT_VERSION=23.1.5

mode=write
if [[ "${1:-}" == "--check" ]]; then mode=check
elif [[ $# -gt 0 ]]; then echo 'Usage: format.sh [--check]' >&2; exit 2; fi

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing $1. $2" >&2; exit 1; }; }
need black "Install: python3 -m pip install black==$BLACK_VERSION"
need clang-format "Install: python3 -m pip install clang-format==$CLANG_FORMAT_VERSION"
need npx 'Install Node.js (npx is part of npm).'
black --version | grep -q "$BLACK_VERSION" || { echo "black $BLACK_VERSION is required." >&2; exit 1; }
clang-format --version | grep -q "$CLANG_FORMAT_VERSION" || { echo "clang-format $CLANG_FORMAT_VERSION is required." >&2; exit 1; }

web=('tool/web/*.js' 'tool/web/*.css' 'tool/tests/*.js')
status=0
if [[ "$mode" == check ]]; then
  black --check --quiet tool || status=1
  npx --yes "prettier@$PRETTIER_VERSION" --check "${web[@]}" || status=1
  clang-format --dry-run --Werror tool/native_exact/*.cpp || status=1
  [[ "$status" == 0 ]] && echo 'All formatted sources are up to date.'
else
  # Black refuses to write a file unless the result has the same syntax tree.
  black --quiet tool
  npx --yes "prettier@$PRETTIER_VERSION" --log-level warn --write "${web[@]}"
  clang-format -i tool/native_exact/*.cpp
  echo 'Formatted Python, JavaScript, CSS and the native_exact C++ sources.'
fi
exit "$status"
