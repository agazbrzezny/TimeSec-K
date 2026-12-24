#!/usr/bin/env python3
"""Check real Lean stdout/stderr and exit statuses; no false PASS on sorryAx.

Only accepts a successful kernel invocation, expected #print axioms output
for BOTH declarations, and no imported nonstandard axioms.
"""

from pathlib import Path
import argparse
import re
import sys

ALLOWED = {"propext", "Classical.choice", "Quot.sound"}
DECLARATIONS = {"TISK.V57.align_sound", "TISK.V57.guarded_eq_iff_visible"}


def audit(log: str, statuses: str) -> None:
    for name in ("lean/TISKDPAlignmentV57.lean", "lean/TISKObservedEventV57.lean"):
        if f"PASS {name}" not in statuses.splitlines():
            raise ValueError(f"Lean kernel did not PASS {name}")
    forbidden = (
        "error:",
        "sorryAx",
        "unsolved goals",
        "declaration uses 'sorry'",
        "SKIPPED:",
    )
    if any(x in log for x in forbidden):
        raise ValueError("Lean errors or untrusted proof placeholders in log")
    for name in DECLARATIONS:
        pattern = (
            re.escape("'" + name + "'")
            + r"\s+(?:depends on axioms:\s*\[([^\]]*)\]|does not depend on any axioms)"
        )
        match = re.search(pattern, log, re.MULTILINE)
        if match is None:
            raise ValueError(f"Missing proof axiom audit for {name}")
        axioms = set(x.strip() for x in (match.group(1) or "").split(",") if x.strip())
        if not axioms.issubset(ALLOWED):
            raise ValueError(
                f"Nonstandard axiom(s) in {name}: {sorted(axioms - ALLOWED)}"
            )


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--log", type=Path, required=True)
    p.add_argument("--status", type=Path, required=True)
    a = p.parse_args()
    try:
        audit(a.log.read_text(), a.status.read_text())
    except (ValueError, OSError) as exc:
        print("FAIL Lean kernel audit:", exc, file=sys.stderr)
        return 1
    print("PASS V57.1 kernel audit: both targets, no sorryAx, standard axioms only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
