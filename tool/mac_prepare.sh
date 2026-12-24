#!/usr/bin/env bash
# Read-only checks. Does NOT modify Gatekeeper, download binaries or install software.
set -euo pipefail
if [[ "$(uname -s)" != Darwin ]]; then
  echo '[TimeSec-K] This preparation check is intended for macOS.'
  exit 0
fi
failed=0
check() {
 if command -v "$1" >/dev/null 2>&1; then
   printf '[OK] %s: %s\n' "$1" "$(command -v "$1")"
 else
   printf '[MISSING] %s\n' "$1"
   failed=1
 fi
}
check python3
check make
check clang++
check brew
if command -v brew >/dev/null 2>&1; then
  if brew --prefix boost >/dev/null 2>&1; then echo '[OK] Homebrew Boost found'; else echo '[MISSING] Homebrew boost (brew install boost)'; failed=1; fi
  if brew --prefix z3 >/dev/null 2>&1; then echo '[OK] Homebrew Z3 found'; else echo '[MISSING] Homebrew z3 (brew install z3)'; failed=1; fi
fi
if [[ "$failed" == 1 ]]; then
 echo 'Install prerequisites from trusted sources, then run: bash tool/run_workbench.sh'
 exit 1
fi
echo 'All detected. The launcher will compile native C++ locally for this Mac.'
echo 'No Gatekeeper preferences were modified.'
