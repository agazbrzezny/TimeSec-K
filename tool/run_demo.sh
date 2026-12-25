#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$(uname -s)" == Darwin ]]; then bash "$HERE/mac_prepare.sh"; fi
engine="$HERE/native/bin/smtreach4tis-K"
rebuild=0
if [[ ! -x "$engine" || ! -x "$HERE/native/bin/smtreach4tiis-K" ]]; then rebuild=1
elif ! command -v file >/dev/null 2>&1; then rebuild=1
else
  info="$(file -b "$engine" 2>/dev/null || true)"
  case "$(uname -s)" in
    Darwin) [[ "$info" == *Mach-O* ]] || rebuild=1 ;;
    Linux)
      [[ "$info" == *ELF* ]] || rebuild=1
      case "$(uname -m)" in
        x86_64) [[ "$info" == *x86-64* ]] || rebuild=1 ;;
        aarch64|arm64) [[ "$info" == *aarch64* || "$info" == *ARM* ]] || rebuild=1 ;;
        *) rebuild=1 ;;
      esac ;;
    *) rebuild=1 ;;
  esac
fi
if [[ "$rebuild" == 1 ]]; then
 echo '[TimeSec-K] Building native engines for this operating system/CPU...'
 bash "$HERE/native/BUILD_NATIVE.sh"
fi
archiver="$HERE/bmc_archive/bin/smtreach4tis-K-archive"
rebuildarchive=0
if [[ ! -x "$archiver" || ! -x "$HERE/bmc_archive/bin/smtreach4tiis-K-archive" || ! -x "$HERE/bmc_archive/bin/common-knowledge-exact" || ! -x "$HERE/bmc_archive/bin/auth-correspondence" ]]; then rebuildarchive=1
else
 info="$(file -b "$archiver" 2>/dev/null || true)"
 case "$(uname -s)" in
   Darwin) [[ "$info" == *Mach-O* ]] || rebuildarchive=1 ;;
   Linux)
     [[ "$info" == *ELF* ]] || rebuildarchive=1
     case "$(uname -m)" in
       x86_64) [[ "$info" == *x86-64* ]] || rebuildarchive=1 ;;
       aarch64|arm64) [[ "$info" == *aarch64* || "$info" == *ARM* ]] || rebuildarchive=1 ;;
       *) rebuildarchive=1 ;;
     esac ;;
   *) rebuildarchive=1 ;;
 esac
fi
if [[ "$rebuildarchive" == 1 ]]; then
 echo '[TimeSec-K] Building archived BMC TIS/TIIS engines with K/E/D...'
 bash "$HERE/bmc_archive/BUILD_ARCHIVE_EXTENDED.sh"
fi
python3 "$HERE/app.py" "$@"
