#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$ROOT/bin" "$ROOT/validation/build"
FLAGS='-std=c++23 -O2 -Wall -Wextra -Wpedantic'
LINK='-lboost_filesystem'
if command -v brew >/dev/null 2>&1; then
  BOOST_ROOT="$(brew --prefix boost 2>/dev/null || true)"
  if [[ -n "$BOOST_ROOT" ]]; then
    FLAGS="$FLAGS -I${BOOST_ROOT}/include"
    LINK="-L${BOOST_ROOT}/lib -lboost_filesystem"
  fi
elif [[ -e /usr/lib/x86_64-linux-gnu/libboost_filesystem.so.1.83.0 && ! -e /usr/lib/x86_64-linux-gnu/libboost_filesystem.so ]]; then
  LINK='/usr/lib/x86_64-linux-gnu/libboost_filesystem.so.1.83.0'
fi
for ENGINE in smtreach4tis smtreach4tiis; do
  echo "[BUILD] $ENGINE"
  (
    cd "$ROOT/src/$ENGINE"
    make clean >/dev/null
    make -j 4 CXXFLAGS="$FLAGS" LDFLAGS="$LINK" smtreach4tis
  ) 2>&1 | tee "$ROOT/validation/build/${ENGINE}.log"
  cp "$ROOT/src/$ENGINE/smtreach4tis" "$ROOT/bin/${ENGINE}-K"
done
printf '\n[PASS] Compiled both native C++ engines\n'
