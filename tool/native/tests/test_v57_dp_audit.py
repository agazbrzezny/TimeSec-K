#!/usr/bin/env python3
"""Fail-closed corruption controls for the V57 emitted-DP verifier."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from audit_v57_dp_emission import extracted, audit_branch
from audit_v56_smt_structure import inspect_smt
from regression_local_recall_v54 import generate, dp_equal, compressed
from itertools import product

s = generate("smtreach4tis", "EF(p62 & Kbar[A](p61))", "minimal_send_age", "1/1000000")
body = inspect_smt(s)["branches"][3]["body"]
result = audit_branch(body, "minimal_send_age", "1/1000000", 8, 3)
assert result["cells"] == 36 and result["bindings"] == 47
vars = extracted(body)
assert len(vars) == 47
# Mutate the REAL generator output, not a duplicated reference recurrence.
mutants = [
    body.replace("(not __v54_ch0_1)", "__v54_ch0_1", 1),
    body.replace("(not __v54_ch1_1)", "__v54_ch1_1", 1),
    body.replace("__v54_eq_0_0", "__v54_eq_8_3", 1),
    body.replace("w_0_0_28 1", "w_0_0_28 0", 1),
    body.replace("1000000.0", "1000001.0", 1),
    body.replace("__v54_ch0_8", "__v54_ch0_9", 1),
    body.replace("__v54_eq_8_3", "__v54_eq_7_3", 1),
    body.replace("x_0_0_6", "x_0_0_7", 1),
]
for i, body2 in enumerate(mutants):
    assert body2 != body, (i, "mutant not applied")
    try:
        audit_branch(body2, "minimal_send_age", "1/1000000", 8, 3)
    except ValueError:
        pass
    else:
        raise AssertionError(f"Mutant {i} was wrongly accepted")
# Cross-check finite reference DP with compressed histories, including repeats.
cnt = 0
for a_len in range(1, 5):
    for b_len in range(1, 5):
        for a in product(range(3), repeat=a_len):
            for b in product(range(3), repeat=b_len):
                assert dp_equal(a, b) == (compressed(a) == compressed(b))
                cnt += 1
print(
    "PASS V57: extracted native recurrence, 8 rejected mutants,",
    cnt,
    "finite DP/history comparisons",
)
