#!/usr/bin/env python3
"""Negative tests for the independent Lean-kernel-report checker."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from audit_v571_lean import audit

STATUS = "PASS lean/TISKDPAlignmentV57.lean\nPASS lean/TISKObservedEventV57.lean\n"
GOOD = "'TISK.V57.align_sound' depends on axioms: [propext]\n'TISK.V57.guarded_eq_iff_visible' depends on axioms: [propext]\n"
audit(GOOD, STATUS)
mutants = [
    (GOOD.replace("[propext]", "[propext, sorryAx]", 1), STATUS),
    (GOOD + "foo:1:1: error: a goal was not solved\n", STATUS),
    (GOOD.replace("TISK.V57.align_sound", "TISK.V57.align_soun"), STATUS),
    (
        GOOD,
        STATUS.replace(
            "PASS lean/TISKDPAlignmentV57.lean", "FAIL lean/TISKDPAlignmentV57.lean"
        ),
    ),
    (GOOD.replace("propext", "dangerousExtraAxiom", 1), STATUS),
    ("SKIPPED: lean unavailable\n" + GOOD, STATUS),
    (
        GOOD.replace(
            "'TISK.V57.guarded_eq_iff_visible' depends on axioms: [propext]", ""
        ),
        STATUS,
    ),
    (GOOD + "unsolved goals", STATUS),
]
for i, (log, stat) in enumerate(mutants):
    try:
        audit(log, stat)
    except ValueError:
        pass
    else:
        raise AssertionError(f"forged kernel report {i} accepted")
# The real macOS report must fail (its Lean step does not compile).
FAILLOG = "lean/TISKDPAlignmentV57.lean:43:6: error: Type mismatch\n'TISK.V57.align_sound' depends on axioms: [propext, sorryAx]"
try:
    audit(
        FAILLOG,
        "FAIL lean/TISKDPAlignmentV57.lean\nPASS lean/TISKObservedEventV57.lean",
    )
except ValueError:
    pass
else:
    raise AssertionError("Mac fail log was accepted")
print("PASS V57.1 audit tests: 9 corrupted or incomplete reports rejected")
