#!/usr/bin/env python3
"""Fail-closed V58 kernel-output audit, not a substitute for running Lean."""

import argparse, re
from pathlib import Path

EXPECTED = (
    "TISK.V57.align_sound",
    "TISK.V58.align_complete",
    "TISK.V58.align_iff_history_eq",
)
ALLOWED = {"propext", "Classical.choice", "Quot.sound"}
STATUS = ("PASS lean/TISKDPAlignmentV57.lean", "PASS lean/TISKDPCompletenessV58.lean")


def validate(log, status):
    low = log.lower()
    if (
        "sorryax" in low
        or "error:" in low
        or "error " in low
        or "unknown constant" in low
        or "sorry" in low
    ):
        raise ValueError("kernel log reports error or placeholder/sorry")
    lines = [x.strip() for x in status.splitlines() if x.strip()]
    if lines != list(STATUS):
        raise ValueError("unexpected/missing Lean module PASS lines")
    found = {}
    for m in re.finditer(
        r"'([^']+)'\s+(depends on axioms:\s*\[([^\]]*)\]|does not depend on any axioms)",
        log,
    ):
        name = m.group(1)
        if name in found:
            raise ValueError("repeated axiom declaration " + name)
        axioms = {a.strip() for a in (m.group(3) or "").split(",") if a.strip()}
        if not axioms.issubset(ALLOWED):
            raise ValueError("unexpected axioms " + str(axioms - ALLOWED))
        found[name] = axioms
    if any(x not in found for x in EXPECTED):
        raise ValueError(
            "missing target in #print axioms " + str(set(EXPECTED) - set(found))
        )
    return found


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", required=True)
    p.add_argument("--status", required=True)
    a = p.parse_args()
    z = validate(Path(a.kernel).read_text(), Path(a.status).read_text())
    print("PASS V58 Lean kernel audit: all 3 targets, no sorryAx, standard axioms only")
    for key in EXPECTED:
        print(key + ": " + (",".join(sorted(z[key])) or "no axioms"))


if __name__ == "__main__":
    main()
