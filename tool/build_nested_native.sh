#!/usr/bin/env bash
# Build experimental variant outside the archived source tree; baseline remains intact.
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
BUILD="$(mktemp -d "${TMPDIR:-/tmp}/timesec-nested.XXXXXX")"
trap 'rm -rf "$BUILD"' EXIT
cp "$ROOT/extended/smtreach4tiis/"*.cc "$ROOT/extended/smtreach4tiis/"*.h "$ROOT/extended/smtreach4tiis/Makefile" "$ROOT/extended/smtreach4tiis/makefile.dep" "$BUILD/"
(cd "$BUILD" && patch -s -p0 < "$HERE/nested_native/efotran.patch" && make -j 4 CXXFLAGS="$FLAGS" LDFLAGS="$LINK" smtreach4tis)
mkdir -p "$ROOT/bin"
cp "$BUILD/smtreach4tis" "$ROOT/bin/smtreach4tiis-K-nested"
printf 'Experimental translator: %s\n' "$ROOT/bin/smtreach4tiis-K-nested"
