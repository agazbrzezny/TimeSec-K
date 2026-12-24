#!/usr/bin/env python3
"""Mutant and finite-trace checks for V56 independent structural auditor."""

from pathlib import Path
import sys

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1] / "tools"),
    str(Path(__file__).resolve().parent),
]
from audit_v56_smt_structure import audit_one, inspect_smt
from regression_local_recall_v54 import generate, compressed, dp_equal
from regression_cut_decomposition_v55 import classify_depths

f = "EF(p62 & Kbar[A](p61))"
s = generate("smtreach4tis", f, "minimal_send_age", "1/1000000")
r = audit_one(s, f)
assert len(r["cuts"]) == 9 and all(x["exact_byte_preservation"] for x in r["cuts"])
info = inspect_smt(s)
a, b = info["or_span"]
mutations = [
    s.replace("(check-sat)", "(check-sat)\n(check-sat)"),
    s.replace("(exists (", "(exists ( (w_1_0_0 Int)", 1),
    s[:a] + s[a:b].replace("(exists (", "(and (", 1) + s[b:],
    s[:a] + s[a:b].replace("(or ", "(and ", 1) + s[b:],
    s[:a]
    + s[a:b].replace("w_1_0_24 1", "w_1_0_24 99").replace("w_1_0_24 2", "w_1_0_24 99")
    + s[b:],
    s[:a] + s[a : b - 1] + s[b:],
]
rejected = 0
for mutant in mutations:
    try:
        audit_one(mutant, f)
    except (ValueError, IndexError):
        rejected += 1
    else:
        raise AssertionError("Structural mutation was accepted")
assert rejected == len(mutations)
assert classify_depths([{"status": "unsat"}] * 9) == "unsat"
assert (
    classify_depths([{"status": "unsat"}] * 8 + [{"status": "unknown"}])
    == "inconclusive"
)
assert classify_depths([{"status": "timeout"}, {"status": "sat"}]) == "sat"
# Independent stutter oracle checks a case where unequal GLOBAL lengths
# still correspond to the same sequence of LOCAL changes.
assert compressed([0, 0, 1, 1]) == compressed([0, 1])
assert dp_equal([0, 0, 1, 1], [0, 1])
assert compressed([0, 1, 0]) != compressed([0, 1])
assert not dp_equal([0, 1, 0], [0, 1])
print(
    "PASS V56: 9 exact-byte cuts,",
    rejected,
    "rejected structural mutants, stutter-oracle controls",
)
