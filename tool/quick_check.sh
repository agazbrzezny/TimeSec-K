#!/usr/bin/env bash
# Short native regression run: archive integration, protocol formulas and the
# exact versus quantised SP2SP clock checks. Builds the engines when missing.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -x "$HERE/native/bin/smtreach4tis-K" || ! -x "$HERE/native/bin/smtreach4tiis-K" ]]; then
  bash "$HERE/native/BUILD_NATIVE.sh"
fi
if [[ ! -x "$HERE/bmc_archive/bin/smtreach4tis-K-archive" || ! -x "$HERE/bmc_archive/bin/smtreach4tiis-K-archive" ]]; then
  bash "$HERE/bmc_archive/BUILD_ARCHIVE_EXTENDED.sh"
fi
cd "$HERE"
python3 -m unittest tests.test_archive_integration -v
python3 -m unittest tests.test_protocol_knowledge.ProtocolFormulaTests -v
python3 -m unittest tests.test_demo.DemoTests.test_real_exact_unsat tests.test_demo.DemoTests.test_real_quantum_sat -v
echo 'Slower group checks: python3 -m unittest tests.test_protocol_knowledge.RealProtocolGroupVerification -v'
