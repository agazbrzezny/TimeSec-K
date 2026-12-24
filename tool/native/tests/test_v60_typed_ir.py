#!/usr/bin/env python3
"""V60 type safety and exact evaluation negative tests."""

from __future__ import annotations
import sys
from pathlib import Path
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools")]
from v60_typed_ir import lower, evaluate, TypeErrorSMT
from audit_v59_smt_semantics import parse


def rejects(expr, env=None):
    try:
        term = lower(parse(expr))
        evaluate(term, env or {})
    except (TypeErrorSMT, ValueError, ZeroDivisionError):
        return
    raise AssertionError("accepted invalid input " + expr)


assert evaluate(lower(parse("(to_int (/ 0.0 1000000.0))")), {}) == 0
assert evaluate(lower(parse("(to_int (/ 1.0 0.5))")), {}) == 2
assert evaluate(lower(parse("(to_int x_0_0_1)")), {"x_0_0_1": Fraction(-1, 3)}) == -1
assert (
    evaluate(
        lower(parse("(= (to_int (/ x_0_0_2 (/ 1.0 1000000.0))) 9)")),
        {"x_0_0_2": Fraction(9, 1000000)},
    )
    is True
)
assert (
    evaluate(
        lower(parse("(= (to_int (/ x_0_0_2 (/ 1.0 1000000.0))) 9)")),
        {"x_0_0_2": Fraction(10000001, 1000000)},
    )
    is False
)
assert evaluate(lower(parse("(not (=> false true))")), {}) is False
assert (
    evaluate(
        lower(parse("(let ((__v54_eq_0_0 (= w_0_0_1 w_1_0_1))) __v54_eq_0_0)")),
        {"w_0_0_1": 1, "w_1_0_1": 1},
        {},
    )
    is True
)
for expr in (
    "(wat true)",
    "(= true 0)",
    "(not 1)",
    "(and true 2)",
    "(to_int w_0_0_1)",
    "(to_int true)",
    "(= x_0_0_1 true)",
    "(= __v54_eq_0_0 true)",
    "(let ((oops true)) oops)",
    "(let ((__v54_eq_0_0 1)) true)",
    "(let ((__v54_eq_0_0 true)) (let ((__v54_eq_0_0 false)) __v54_eq_0_0))",
    "(let ((__v54_eq_0_0 __v54_eq_0_0)) __v54_eq_0_0)",
    "(let ((__v54_eq_0_0 true) (__v54_eq_0_1 false)) __v54_eq_0_0)",
    "(/ 1 0)",
):
    rejects(expr)
rejects("x_0_0_1", {"x_0_0_1": True})
rejects("w_0_0_1", {"w_0_0_1": Fraction(1, 2)})
# Native-parser and semantic-mutation checks are mandatory when binaries exist.
from regression_local_recall_v54 import generate
from audit_v59_smt_semantics import native_dp_tree, frame_copy
from audit_v56_smt_structure import inspect_smt
from regression_local_recall_v54 import obs_profile
from audit_v59_smt_semantics import parse as parse_legacy

native = generate("smtreach4tis", "EF(p62 & Kbar[A](p61))", "minimal_flags", "exact")
body = inspect_smt(native)["branches"][0]["body"]
tree, _ = native_dp_tree(body)
typed = lower(tree)
flags, _ = obs_profile("minimal_flags")
s0 = {"w": {c: 0 for c in flags}, "x": {}}
a = [frame_copy(s0) for _ in range(9)]
b = [frame_copy(s0)]
assert (
    evaluate(
        typed,
        {
            **{f"w_0_{i}_{c}": 0 for i in range(9) for c in flags},
            **{f"w_1_0_{c}": 0 for c in flags},
        },
        {},
    )
    is True
)
from audit_v56_smt_structure import end_expr
import re

m = re.search(r"\(let \(\(__v54_ch0_1\s", body)
term = body[m.start() : end_expr(body, m.start())]
# A sort-invalid mutation of a REAL emitted SMT fragment must be rejected.
bad = term.replace("(not ", "(not 1 ", 1)
assert bad != term
rejects(bad)
# A well-typed but semantically wrong mutation must be caught by comparison.
bad_sem = term.replace("(not __v54_ch0_1)", "__v54_ch0_1", 1)
assert bad_sem != term
from audit_v59_smt_semantics import native_environment, history_prefixes

wrong = lower(parse_legacy(bad_sem))
w_env = native_environment(a, b)
assert evaluate(wrong, w_env) != (
    history_prefixes(a, flags, [], "exact")[-1]
    == history_prefixes(b, flags, [], "exact")[-1]
)
print(
    "PASS V60 typed IR: exact arithmetic, 16 negative synthetic checks, 2 native SMT mutants (sort + semantics)"
)
