#!/usr/bin/env python3
from pathlib import Path
import tempfile, sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from audit_v61_lean import audit, TARGETS

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    a = d / "lean.log"
    s = d / "status.log"
    status = "".join(
        "PASS lean/" + x + ".lean\n"
        for x in ("TISKDPAlignmentV57", "TISKDPCompletenessV58", "TISKTypedIRV61")
    )
    good = "".join("'" + t + "' does not depend on any axioms\n" for t in TARGETS)
    a.write_text(good)
    s.write_text(status)
    assert audit(a, s) == 3
    variants = [
        good.replace(
            "does not depend on any axioms", "depends on axioms: [sorryAx]", 1
        ),
        good.replace(
            "does not depend on any axioms", "depends on axioms: [extraAx]", 1
        ),
        good + "error: unknown identifier\n",
        good + "unsolved goals: x\n",
        good.replace(TARGETS[0], "something_else", 1),
        good + "'" + TARGETS[0] + "' does not depend on any axioms\n",
        good.replace("does not depend on any axioms", "depends on axioms: [sorryAx", 1),
    ]
    for i, data in enumerate(variants):
        a.write_text(data)
        try:
            audit(a, s)
        except (AssertionError, ValueError):
            pass
        else:
            raise AssertionError(f"forgery {i} accepted")
    a.write_text(good)
    s.write_text(
        status.replace("PASS lean/TISKTypedIRV61.lean", "FAIL lean/TISKTypedIRV61.lean")
    )
    try:
        audit(a, s)
    except AssertionError:
        pass
    else:
        raise AssertionError("missing Lean compile detected incorrectly")
print("PASS V61 lean auditor: 8 invalid logs rejected")
