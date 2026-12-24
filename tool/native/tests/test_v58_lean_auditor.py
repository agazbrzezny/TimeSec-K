#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from audit_v58_lean import validate

LOG = """'TISK.V57.align_sound' depends on axioms: [propext]
'TISK.V58.align_complete' depends on axioms: [propext]
'TISK.V58.align_iff_history_eq' depends on axioms: [propext]
"""
STATUS = "PASS lean/TISKDPAlignmentV57.lean\nPASS lean/TISKDPCompletenessV58.lean\n"
assert len(validate(LOG, STATUS)) == 3
BAD = [
    (LOG.replace("align_complete", "typo_complete"), STATUS),
    (
        LOG.replace("align_complete' depends", "align_complete' depends").replace(
            "[propext]", "[sorryAx]"
        ),
        STATUS,
    ),
    (LOG + "error: unresolved goals\n", STATUS),
    (LOG.replace("propext", "unapprovedPostulate"), STATUS),
    (LOG + "'TISK.V58.align_complete' depends on axioms: [propext]\n", STATUS),
    (
        LOG,
        STATUS.replace(
            "PASS lean/TISKDPCompletenessV58.lean",
            "FAIL lean/TISKDPCompletenessV58.lean",
        ),
    ),
    (LOG, "PASS lean/TISKDPCompletenessV58.lean"),
    (LOG + "sorry\n", STATUS),
    (
        LOG.replace("TISK.V58.align_iff_history_eq", "TISK.V58.some_other_theorem"),
        STATUS,
    ),
    (LOG, STATUS + "PASS fabricated/other.lean\n"),
]
for n, (a, b) in enumerate(BAD):
    try:
        validate(a, b)
    except ValueError:
        pass
    else:
        raise AssertionError("false audit acceptance of mutant " + str(n))
print("PASS V58 fail-closed Lean audit tests: 10 corrupted reports rejected")
