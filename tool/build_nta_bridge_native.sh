#!/usr/bin/env bash
# Build only the unchanged archived TIIS translator used by the NTA bridge.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/bmc_archive"
FLAGS='-std=c++23 -O2'
LINK='-lboost_filesystem'
if command -v brew >/dev/null 2>&1; then
  BOOST_ROOT="$(brew --prefix boost 2>/dev/null || true)"
  if [[ -n "$BOOST_ROOT" ]]; then FLAGS="$FLAGS -I$BOOST_ROOT/include"; LINK="-L$BOOST_ROOT/lib -lboost_filesystem"; fi
elif [[ -e /usr/lib/x86_64-linux-gnu/libboost_filesystem.so.1.83.0 && ! -e /usr/lib/x86_64-linux-gnu/libboost_filesystem.so ]]; then
  LINK='/usr/lib/x86_64-linux-gnu/libboost_filesystem.so.1.83.0'
fi
(cd "$ROOT/extended/smtreach4tiis" && make -j 4 CXXFLAGS="$FLAGS" LDFLAGS="$LINK" smtreach4tis)
mkdir -p "$ROOT/bin"
cp "$ROOT/extended/smtreach4tiis/smtreach4tis" "$ROOT/bin/smtreach4tiis-K-archive"
printf 'Native translator: %s\n' "$ROOT/bin/smtreach4tiis-K-archive"
if ! command -v z3 >/dev/null 2>&1; then printf '%s\n' 'Z3 executable absent; solver_worker.py can use a compatible installed libz3 on Linux. On macOS install Z3.'; fi
