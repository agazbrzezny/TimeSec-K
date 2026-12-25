#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -x "$HERE/bmc_archive/bin/smtreach4tis-K-archive" || ! -x "$HERE/bmc_archive/bin/smtreach4tiis-K-archive" ]]; then
 bash "$HERE/bmc_archive/BUILD_ARCHIVE_EXTENDED.sh"
fi
cd "$HERE"
python3 -m unittest tests.test_archive_integration -v
bash QUICK_CHECK.sh
