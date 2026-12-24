#!/usr/bin/env bash
# Install what the native C++/SMT mode needs: a C++23 compiler, make, patch,
# Boost.Filesystem and Z3. The guided demo needs none of this, only Python 3.10+.
#
#   bash scripts/install-deps.sh           install with apt, dnf or Homebrew
#   bash scripts/install-deps.sh --check   only report what is present
set -euo pipefail

mode=install
if [[ "${1:-}" == "--check" ]]; then mode=check
elif [[ $# -gt 0 ]]; then echo 'Usage: install-deps.sh [--check]' >&2; exit 2; fi

missing=0
have() { command -v "$1" >/dev/null 2>&1; }
report() {  # report NAME OK|MISSING [detail]
  printf '  %-22s %s %s\n' "$1" "$2" "${3:-}"
  if [[ "$2" == MISSING ]]; then missing=1; fi
}

check() {
  missing=0
  echo 'Guided demo:'
  if have python3 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    report 'Python 3.10+' OK "$(python3 -V 2>&1)"
  else
    report 'Python 3.10+' MISSING
  fi
  echo 'Native C++/SMT mode:'
  local cxx="${CXX:-c++}" tmp
  tmp="$(mktemp -d)"
  if have "$cxx" && echo 'int main(){}' | "$cxx" -std=c++23 -x c++ -c - -o "$tmp/a.o" 2>/dev/null; then
    report 'C++23 compiler' OK "$("$cxx" --version | head -n 1)"
  else
    report 'C++23 compiler' MISSING
  fi
  for tool in make patch; do
    if have "$tool"; then report "$tool" OK; else report "$tool" MISSING; fi
  done
  local flags=''
  if have brew && brew --prefix boost >/dev/null 2>&1; then flags="-I$(brew --prefix boost)/include"; fi
  # shellcheck disable=SC2086
  if have "$cxx" && echo '#include <boost/filesystem.hpp>' | "$cxx" -std=c++23 $flags -x c++ -fsyntax-only - 2>/dev/null; then
    report 'Boost.Filesystem' OK
  else
    report 'Boost.Filesystem' MISSING
  fi
  if have z3; then report 'Z3' OK "$(z3 --version)"; else report 'Z3' MISSING; fi
  rm -rf "$tmp"
  return "$missing"
}

if [[ "$mode" == check ]]; then
  check && echo 'Everything needed is installed.'
  exit $?
fi

sudo=''
if [[ "$(id -u)" != 0 ]]; then sudo='sudo'; fi

case "$(uname -s)" in
  Darwin)
    if ! xcode-select -p >/dev/null 2>&1; then
      echo 'Install the Apple command-line developer tools first: xcode-select --install' >&2
      exit 1
    fi
    if ! have brew; then
      echo 'Homebrew is required (https://brew.sh). Then run this script again.' >&2
      exit 1
    fi
    brew install boost z3
    ;;
  Linux)
    if have apt-get; then
      $sudo apt-get update
      $sudo apt-get install -y --no-install-recommends \
        g++ make patch libboost-filesystem-dev z3 libz3-dev
    elif have dnf; then
      $sudo dnf install -y gcc-c++ make patch boost-devel z3 z3-devel
    else
      echo 'No supported package manager found. Install by hand: a C++23 compiler,' >&2
      echo 'make, patch, the Boost.Filesystem development files and Z3.' >&2
      exit 1
    fi
    ;;
  *)
    echo "Unsupported system: $(uname -s). See README.md for the list of dependencies." >&2
    exit 1
    ;;
esac

echo
if check; then
  echo 'Done. Build the engines with: make native'
else
  echo 'Something is still missing; see the list above.' >&2
  exit 1
fi
