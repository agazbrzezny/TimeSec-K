#!/usr/bin/env python3
"""V54.1 mock Z3 process control tests (no solver needed)."""

import contextlib, io, json, subprocess, sys, tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import regression_local_recall_v54 as m
from regression_local_recall_v54 import solve_with_retry


def timeout(*args):
    raise subprocess.TimeoutExpired(cmd=["z3", "-in"], timeout=18)


with patch(
    "regression_local_recall_v54.z3_solve",
    side_effect=[subprocess.TimeoutExpired(["z3", "-in"], 18), ("sat", "sat\n")],
) as fn:
    status, out, attempts = solve_with_retry("(check-sat)", 12000, 60000)
    assert (
        status == "sat"
        and len(attempts) == 2
        and [a["budget_ms"] for a in attempts] == [12000, 60000]
    )
with patch("regression_local_recall_v54.z3_solve", side_effect=timeout):
    status, out, attempts = solve_with_retry("(check-sat)", 12000, 60000)
    assert status == "timeout" and len(attempts) == 2 and "wall-clock" in out
with patch(
    "regression_local_recall_v54.z3_solve",
    side_effect=[("unknown", "unknown"), ("unsat", "unsat")],
):
    status, out, attempts = solve_with_retry("(check-sat)", 12000, 60000)
    assert status == "unsat" and len(attempts) == 2
with patch("regression_local_recall_v54.z3_solve", return_value=("sat", "sat")):
    status, out, attempts = solve_with_retry("(check-sat)", 12000, 60000)
    assert status == "sat" and len(attempts) == 1
# Exercise the actual report aggregation on a fake, timed-out two-engine matrix.
# Important: an incomplete solver result must leave an auditable summary and exit nonzero.
with tempfile.TemporaryDirectory(prefix="v541-report-test-") as tmp:
    fake_smt = "(exists (" * 9 + "(let (("
    with (
        patch.object(m, "OUT", Path(tmp)),
        patch.object(m, "oracle", return_value=(1, 1)),
        patch.object(m, "separating_native_example", return_value=[]),
        patch.object(m, "ENGINES", ("smtreach4tis", "smtreach4tiis")),
        patch.object(m, "FORMULAS", ("EF(p62 & Kbar[A](p61))",)),
        patch.object(m, "CORE", (("minimal_flags", "exact", "sat"),)),
        patch.object(m, "invalid_options", return_value=None),
        patch.object(m, "generate", return_value=fake_smt),
        patch.object(
            m,
            "solve_with_retry",
            return_value=(
                "timeout",
                "test timeout",
                [{"budget_ms": 1000, "status": "timeout", "elapsed_s": 0.001}],
            ),
        ),
        patch.object(
            m, "witness", side_effect=AssertionError("test fake witness unavailable")
        ),
    ):
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                m.run(False, 1000, 2000)
                assert False, "An incomplete run must exit nonzero"
            except SystemExit as exc:
                assert exc.code == 1
    summary = json.loads((Path(tmp) / "summary.json").read_text())
    progress = json.loads((Path(tmp) / "progress_v541.json").read_text())
    assert summary["complete"] is False and summary["decisive_cases"] == 0
    assert summary["case_count"] == 2 and len(summary["problems"]) >= 2
    assert progress["completed"] == 2 and all(
        row["status"] == "timeout" for row in progress["cases"]
    )
print("PASS V54.1: retry, timeout/unknown separation, partial report, nonzero exit")
