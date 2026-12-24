#!/usr/bin/env python3
from pathlib import Path

s = (Path(__file__).resolve().parents[1] / "lean/TISKDPAlignmentV57.lean").read_text()
branch = s.split("  | advance prev changeL changeR eqnow ih =>", 1)[1].split(
    "#print axioms", 1
)[0]
assert "simp only [hist, if_neg changeL, if_neg changeR]" in branch
assert "rw [ih, eqnow]" in branch
assert "calc\n" not in branch, "Regression: explicit i/j can refer to outer binders"
assert "sorry" not in branch and "admit" not in branch
print("PASS V57.2 static index-regression check (not a Lean proof)")
