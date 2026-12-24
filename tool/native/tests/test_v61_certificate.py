#!/usr/bin/env python3
"""V61 tests: correct exact-rational replay plus deliberate tampering failures."""

from __future__ import annotations
import copy, sys
from pathlib import Path
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from v61_certificate import (
    pack_frames,
    unpack_frames,
    trace_sha,
    test_challenge,
    deterministic_frames,
)
from audit_v59_smt_semantics import native_dp_tree, native_environment
from regression_local_recall_v54 import generate, obs_profile
from audit_v56_smt_structure import inspect_smt
from v60_typed_ir import lower, evaluate

# One real, C++-emitted term with observed send age and a nonempty alternative.
smt = generate(
    "smtreach4tis", "EF(p62 & Kbar[A](p61))", "minimal_send_age", "1/1000000"
)
branch = inspect_smt(smt)["branches"][2]
tree, termhash = native_dp_tree(branch["body"])
typed = lower(tree)
comps, ages = obs_profile("minimal_send_age")
a, b = deterministic_frames(
    "smtreach4tis",
    "EF(p62 & Kbar[A](p61))",
    "minimal_send_age",
    "1/1000000",
    2,
    "stutter",
    comps,
    ages,
)
trace = {}
result = evaluate(typed, native_environment(a, b), trace)
ch = {
    "mode": "stutter",
    "a": pack_frames(a),
    "b": pack_frames(b),
    "result": result,
    "trace_sha256": trace_sha(trace),
}
assert test_challenge(tree, typed, comps, ages, "1/1000000", 8, 2, ch) == len(trace)

# Exact fractions survive repeated serialization; no floating point.
assert unpack_frames(
    pack_frames([{"w": {1: 0}, "x": {0: Fraction(9000001, 1000000)}}])
)[0]["x"][0] == Fraction(9000001, 1000000)


def rejects(mut):
    try:
        test_challenge(tree, typed, comps, ages, "1/1000000", 8, 2, mut)
    except (AssertionError, ValueError, TypeError, KeyError, ZeroDivisionError):
        return
    raise AssertionError("tampered certificate accepted")


bad = copy.deepcopy(ch)
bad["result"] = not bad["result"]
rejects(bad)
bad = copy.deepcopy(ch)
bad["trace_sha256"] = "0" * 64
rejects(bad)
bad = copy.deepcopy(ch)
bad["a"].pop()
rejects(bad)
bad = copy.deepcopy(ch)
bad["b"].pop()
rejects(bad)
bad = copy.deepcopy(ch)
bad["a"][0]["w"][str(comps[0])] = True
rejects(bad)
bad = copy.deepcopy(ch)
bad["a"][0]["x"] = {str(ages[0][1]): "not_a_rational"}
rejects(bad)
bad = copy.deepcopy(ch)
bad["extra_field"] = "untrusted"
rejects(bad)
print(
    "PASS V61: typed native subterm, exact rational roundtrip, 7 tampering attacks rejected"
)
