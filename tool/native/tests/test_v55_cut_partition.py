#!/usr/bin/env python3
"""V55 fail-closed tests for the cut decomposition audit (not a Lean proof)."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regression_cut_decomposition_v55 import make_decision_query, classify_depths
from regression_local_recall_v54 import generate

assert classify_depths([{"status": "sat"}]) == "sat"
assert classify_depths([{"status": "unsat"}]) == "inconclusive"
assert classify_depths([{"status": "unsat"}] * 9) == "unsat"
assert (
    classify_depths([{"status": "unsat"}] * 8 + [{"status": "timeout"}])
    == "inconclusive"
)
assert classify_depths([{"status": "timeout"}, {"status": "sat"}]) == "sat"
assert classify_depths([{"status": "unknown"}] * 9) == "inconclusive"

formula = "EF(p62 & Kbar[A](p61))"
s = generate("smtreach4tis", formula, "minimal_send_age", "1/1000000")
for d in range(9):
    q = make_decision_query(s, formula, d)
    assert q.count("(check-sat)") == 1 and not q.count("(get-value")
    assert q.count("(exists (") == 0 and q.count("(forall (") == 0
    assert len(q) < len(s)
for mutant in (
    s.replace("(check-sat)", "(check-sat)\n(check-sat)"),
    s.replace("(exists (", "(and (", 1),
    s.replace("(check-sat)", "(get-value (x))\n(check-sat)"),
):
    try:
        make_decision_query(mutant, formula, 8)
    except ValueError:
        pass
    else:
        raise AssertionError("Mutated query incorrectly accepted")
for wrong in (-1, 9):
    try:
        make_decision_query(s, formula, wrong)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid cut incorrectly accepted")
print(
    "PASS V55 static/semantic harness: 9 QF cuts, 6 decision cases, 5 rejected invalid inputs"
)
