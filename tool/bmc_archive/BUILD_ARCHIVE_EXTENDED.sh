#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$ROOT/bin"
FLAGS='-std=c++23 -O2 -Wall -Wextra -Wpedantic'
LINK='-lboost_filesystem'
if command -v brew >/dev/null 2>&1; then
  BOOST_ROOT="$(brew --prefix boost 2>/dev/null || true)"
  if [[ -n "$BOOST_ROOT" ]]; then FLAGS="$FLAGS -I$BOOST_ROOT/include"; LINK="-L$BOOST_ROOT/lib -lboost_filesystem"; fi
elif [[ -e /usr/lib/x86_64-linux-gnu/libboost_filesystem.so.1.83.0 && ! -e /usr/lib/x86_64-linux-gnu/libboost_filesystem.so ]]; then
 LINK='/usr/lib/x86_64-linux-gnu/libboost_filesystem.so.1.83.0'
fi
for ENGINE in smtreach4tis smtreach4tiis; do
 echo "Building upgraded original archive: $ENGINE"
 (cd "$ROOT/extended/$ENGINE" && make clean >/dev/null && make -j 4 CXXFLAGS="$FLAGS" LDFLAGS="$LINK" smtreach4tis)
 cp "$ROOT/extended/$ENGINE/smtreach4tis" "$ROOT/bin/$ENGINE-K-archive"
done

# Exact C_G over exhaustive finite endpoint-observation quotients.
# This checker is separate from the C1/C2 SMT translator and refuses partial models.
echo "Building native exact finite C_G closure checker"
"${CXX:-c++}" -std=c++17 -O2 -Wall -Wextra -Wpedantic   "$ROOT/../native_exact/common_knowledge_exact.cpp"   -o "$ROOT/bin/common-knowledge-exact"
# Event-based bounded authentication (no changes to synchronisation semantics).
"${CXX:-c++}" -std=c++17 -O2 -Wall -Wextra -Wpedantic "$ROOT/../native_exact/auth_correspondence.cpp" -o "$ROOT/bin/auth-correspondence"
