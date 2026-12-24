#!/usr/bin/env python3
"""Isolated solver process; optionally recover concrete root valuations from Z3.
No model is requested for UNSAT/UNKNOWN. The separate witness replay uses the
same SMT constraints, not reconstructed transitions. Quantified alternatives
are NOT extracted, and independent validation of a trace is not claimed.
"""

import json, sys, re, subprocess
from time import perf_counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "native"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools"))
from regression_native_epistemic_sp2sp_v47 import z3_solve


def witness(smt):
    names = re.findall(
        r"\(declare-const (w_0_\d+_\d+|a_0_\d+_\d+|t_0_\d+) (?:Int|Real)\)", smt
    )
    if not names or len(names) > 3500:
        return None, "Root witness variable limit reached; SMT result unchanged."
    try:
        status, raw = z3_solve(
            smt.rstrip() + "\n(get-value (" + " ".join(names) + "))\n", timeout=5000
        )
        if status != "sat":
            return (
                None,
                "Second solver call did not yield a SAT witness; original result unchanged.",
            )
        # Values for locations/actions are integers. Time values can be rational S-expressions.
        values = {}
        pattern = re.compile(r"\((w_0_\d+_\d+|a_0_\d+_\d+|t_0_\d+)\s+")
        for m in pattern.finditer(raw):
            i = m.end()
            start = i
            if i < len(raw) and raw[i] == "(":
                balance = 0
                while i < len(raw):
                    if raw[i] == "(":
                        balance += 1
                    if raw[i] == ")":
                        balance -= 1
                        if balance == 0:
                            i += 1
                            break
                    i += 1
            else:
                while i < len(raw) and raw[i] not in " )\r\n\t":
                    i += 1
            values[m[1]] = raw[start:i].strip()
        if set(values) != set(names):
            return None, "Incomplete root valuation; not displayed."
        steps = {}
        for name, val in values.items():
            kind, _, depth, *comp = name.split("_")
            row = steps.setdefault(
                int(depth), {"depth": int(depth), "locations": {}, "actions": {}}
            )
            if kind == "t":
                row["time_value"] = val
            else:
                row["locations" if kind == "w" else "actions"][
                    str(int(comp[0]) + 1)
                ] = int(val)
        return (
            [steps[k] for k in sorted(steps)],
            "Root valuation from a second SAT solve of the same SMT formula. Actions and times are native variables; quantified alternatives are not extracted. Not independently replay-validated.",
        )
    except Exception as e:
        return None, "Root valuation unavailable: " + str(e)[:200]


if __name__ == "__main__":
    smt = Path(sys.argv[1]).read_text(encoding="utf-8")
    if "--witness-only" in sys.argv[3:]:
        rows, note = witness(smt)
        print(json.dumps({"root_witness": rows, "witness_note": note}))
        sys.exit(0)
    ms = 20000
    if "--timeout-ms" in sys.argv[3:]:
        i = sys.argv.index("--timeout-ms")
        ms = int(sys.argv[i + 1])
        if not 100 <= ms <= 20000:
            raise ValueError("Invalid timeout")
    start = perf_counter()
    status, raw = z3_solve(smt, timeout=ms)
    solver_s = perf_counter() - start
    Path(sys.argv[2]).write_text(raw, encoding="utf-8")
    result = {
        "status": status,
        "raw_characters": len(raw),
        "solver_s": round(solver_s, 6),
    }
    if "--witness" in sys.argv[3:] and status == "sat":
        # libz3's default error handler may terminate a process when get-value
        # follows UNKNOWN. Run optional witness recovery in its own subprocess,
        # preserving the ORIGINAL solver status even if that subprocess fails.
        try:
            p = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    sys.argv[1],
                    sys.argv[2],
                    "--witness-only",
                ],
                capture_output=True,
                text=True,
                timeout=13,
            )
            if p.returncode:
                raise RuntimeError("Witness solve did not complete")
            result.update(json.loads(p.stdout.strip().splitlines()[-1]))
        except (RuntimeError, ValueError, IndexError, subprocess.TimeoutExpired):
            result.update(
                root_witness=None,
                witness_note="Optional witness recovery did not complete; the original solver verdict is unchanged.",
            )
    print(json.dumps(result))
