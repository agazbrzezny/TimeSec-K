#!/usr/bin/env python3
"""Fail-closed audit for the *candidate* V61 Lean module after real compilation."""

from __future__ import annotations
import argparse, re
from pathlib import Path

TARGETS = (
    "TISK.V61.eval_letBool",
    "TISK.V61.eval_bound_here",
    "TISK.V61.eval_guardedAgeEq",
)


def audit(log, status):
    content = Path(log).read_text()
    st = Path(status).read_text()
    if "FAIL" in st or not all(
        "PASS lean/" + x + ".lean" in st
        for x in ("TISKDPAlignmentV57", "TISKDPCompletenessV58", "TISKTypedIRV61")
    ):
        raise AssertionError("missing successful Lean compile markers")
    if re.search(r"\bsorryAx\b|\b(?:error|unsolved goals)\b\s*:", content, re.I):
        raise AssertionError("Lean reported sorryAx/error")
    for t in TARGETS:
        lines = [l for l in content.splitlines() if ("'" + t + "'") in l]
        if len(lines) != 1:
            raise AssertionError("missing or duplicate axiom audit " + t)
        if not (
            "does not depend on any axioms" in lines[0]
            or "depends on axioms:" in lines[0]
        ):
            raise AssertionError("unrecognized axioms record " + t)
        if "depends on axioms:" in lines[0]:
            match = re.search(r"depends on axioms:\s*\[([^]]*)\]", lines[0])
            if match is None:
                raise AssertionError("unparsed axiom list for " + t)
            axioms = {x.strip() for x in match.group(1).split(",") if x.strip()}
            if not axioms.issubset({"propext", "Classical.choice", "Quot.sound"}):
                raise AssertionError("nonstandard axioms: " + str(axioms))
    return len(TARGETS)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", required=True)
    p.add_argument("--status", required=True)
    a = p.parse_args()
    print("PASS V61 Lean axioms:", audit(a.kernel, a.status), "targets; no sorryAx")


if __name__ == "__main__":
    main()
