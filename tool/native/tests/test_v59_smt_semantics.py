#!/usr/bin/env python3
"""V59 fail-closed interpreter, guarded-age and native-mutation checks."""

from __future__ import annotations
from fractions import Fraction
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from audit_v59_smt_semantics import (
    parse,
    evaluate,
    observation,
    native_dp_tree,
    check_valuation,
    frame_copy,
)
from regression_local_recall_v54 import generate, obs_profile
from audit_v56_smt_structure import inspect_smt


def rejects(call, exc=(ValueError, AssertionError)):
    try:
        call()
    except exc:
        return
    raise AssertionError("a deliberately invalid input was accepted")


assert (
    evaluate(parse("(to_int (/ -1 2))"), {}) == -1
)  # mathematical floor, not truncation
assert evaluate(parse("(=> true false)"), {}) is False
assert evaluate(parse("(=> false false)"), {}) is True
assert evaluate(parse("(= 1.00 (/ 2.0 2.0))"), {}) is True
rejects(lambda: parse("(and true false"))
rejects(lambda: evaluate(parse("(wat true)"), {}))
rejects(lambda: evaluate(parse("(= true 1)"), {}))
rejects(lambda: evaluate(parse("(to_int (/ 1 0))"), {}))
rejects(lambda: evaluate(parse("missing_symbol"), {}))
rejects(lambda: evaluate(parse("(let ((abc true)) abc)"), {}))

comps, ages = obs_profile("minimal_send_age")
mon, clk = ages[0]
a = {"w": {c: 0 for c in comps}, "x": {clk: Fraction(9)}}
b = frame_copy(a)
b["x"][clk] = Fraction(90)
assert observation(a, comps, ages, "exact") == observation(b, comps, ages, "exact")
a["w"][mon] = b["w"][mon] = 1
assert observation(a, comps, ages, "exact") != observation(b, comps, ages, "exact")
b["x"][clk] = Fraction(9) + Fraction(1, 1000001)
assert observation(a, comps, ages, "1/1000000") == observation(
    b, comps, ages, "1/1000000"
)
assert observation(a, comps, ages, "exact") != observation(b, comps, ages, "exact")
b["x"][clk] = Fraction(9) + Fraction(1, 1000000)
assert observation(a, comps, ages, "1/1000000") != observation(
    b, comps, ages, "1/1000000"
)

smt = generate("smtreach4tis", "EF(p62 & Kbar[A](p61))", "minimal_flags", "exact")
body = inspect_smt(smt)["branches"][0]["body"]
tree, _ = native_dp_tree(body)
flags, _ = obs_profile("minimal_flags")
t0 = {"w": {c: 0 for c in flags}, "x": {}}
a = [frame_copy(t0) for _ in range(9)]
b = [frame_copy(t0)]
bindings, truth = check_valuation(tree, a, b, flags, [], "exact", 8, 0)
assert bindings == 17 and truth == 9
# An intentionally inverted native 'skip left on unchanged observation' must
# fail independently of the structural verifier, on actual emitted SMT.
from audit_v56_smt_structure import end_expr
import re

m = re.search(r"\(let \(\(__v54_ch0_1\s", body)
term = body[m.start() : end_expr(body, m.start())]
mutated = term.replace("(not __v54_ch0_1)", "__v54_ch0_1", 1)
assert mutated != term
rejects(lambda: check_valuation(parse(mutated), a, b, flags, [], "exact", 8, 0))
# Another mutation changes the very first equality; the native term must reject.
mutated2 = term.replace(
    "(= w_0_0_" + str(flags[0]) + " w_1_0_" + str(flags[0]) + ")", "false", 1
)
assert mutated2 != term
rejects(lambda: check_valuation(parse(mutated2), a, b, flags, [], "exact", 8, 0))
print(
    "PASS V59 parser and exact SMT term mutation tests: 2 native mutants rejected, guarded ages / rational-floor boundaries checked"
)
