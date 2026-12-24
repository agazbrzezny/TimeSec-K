#!/usr/bin/env python3
"""V52: new nonnested clock resolutions checked against native C++ + Z3.

Independent of the exact-rational construction in regression_parametric_boundary_v52.
This is finite evidence only: samples are NOT a universal proof for all delta.
"""

from __future__ import annotations
import argparse
import concurrent.futures
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from regression_native_quantization_v51 import (
    solve_case,
    translate,
    read_value,
    read_num,
    ENGINES,
    FORMULAS,
    PROFILES,
)
from fixed_cut_witness_v47 import make_pair
from regression_native_epistemic_sp2sp_v47 import z3_solve

OUT = ROOT / "validation/v52_parametric"
QUANTA = ("1/999983", "1/997", "1/7", "2/3", "3/2", "7/3", "11")
EXTENDED = (
    "1/1000000",
    "1/999983",
    "1/997",
    "1/257",
    "1/7",
    "1/3",
    "2/3",
    "3/5",
    "1",
    "3/2",
    "2",
    "7/3",
    "4",
    "11",
)


def dynamic_fixed_witness(engine, quantum):
    formula = FORMULAS[0]
    smt = translate(engine, "minimal_send_age", formula, quantum)
    fixed, meta = make_pair(smt, formula, 8)
    expr = "(get-value (x_0_8_6 x_1_8_6 w_0_8_28 w_1_8_28))\n"
    if "(get-value (" not in fixed:
        raise AssertionError("Missing native witness model query")
    fixed = fixed.replace("(get-value (", expr + "(get-value (", 1)
    status, output = z3_solve(fixed, 20000)
    if status != "sat":
        raise AssertionError(
            f"Fixed native witness not SAT: {engine} {quantum} {status}"
        )
    a, b = (read_num(read_value(output, x)) for x in ("x_0_8_6", "x_1_8_6"))
    q = Fraction(quantum)
    assert a != b and a // q == b // q and a > b
    for name, want in (
        ("w_0_8_24", "2"),
        ("w_1_8_24", "1"),
        ("w_0_8_28", "1"),
        ("w_1_8_28", "1"),
    ):
        assert read_value(output, name) == want, (name, engine, quantum)
    path = OUT / f'fixed_cut8_{engine}_delta_{quantum.replace("/","_")}.txt'
    path.write_text(output)
    # Avoid huge redundant SMT in the zip; reproducible by the source script.
    return {
        "engine": engine,
        "quantum": quantum,
        "cut": 8,
        "status": status,
        "age_FAIL": str(a),
        "age_GOOD": str(b),
        "bucket": int(a // q),
        "smt_sha256": hashlib.sha256(fixed.encode()).hexdigest(),
        "z3_output_sha256": hashlib.sha256(output.encode()).hexdigest(),
        "output": str(path.relative_to(ROOT)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extended", action="store_true")
    ap.add_argument("--jobs", type=int, default=2)
    args = ap.parse_args()
    if args.jobs < 1 or args.jobs > 8:
        ap.error("jobs must be in 1..8")
    OUT.mkdir(parents=True, exist_ok=True)
    qs = EXTENDED if args.extended else QUANTA
    profiles = PROFILES if args.extended else ("minimal_send_age",)
    cases = [
        (e, p, f, q) for e in ENGINES for p in profiles for f in FORMULAS for q in qs
    ]
    start = time.monotonic()
    rows = []
    # Avoid building an unbounded set of native Z3 instances.
    for i in range(0, len(cases), 24):
        batch = cases[i : i + 24]
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=min(args.jobs, 4)
        ) as pool:
            futures = {pool.submit(solve_case, c): c for c in batch}
            for future in concurrent.futures.as_completed(futures):
                result = future.result()
                rows.append(result)
                print(
                    result["status"].upper(),
                    result["engine"],
                    result["profile"],
                    result["quantum"],
                    result["formula"],
                    flush=True,
                )
    if len(rows) != len(cases):
        raise AssertionError("Incomplete native run")
    bad = [r for r in rows if r["status"] != "sat"]
    idx = {
        (r["engine"], r["profile"], r["formula"], r["quantum"]): r["status"]
        for r in rows
    }
    cross = [
        {
            "profile": p,
            "formula": f,
            "quantum": q,
            "same": idx[(ENGINES[0], p, f, q)] == idx[(ENGINES[1], p, f, q)],
        }
        for p in profiles
        for f in FORMULAS
        for q in qs
    ]
    if not all(x["same"] for x in cross):
        bad.append({"error": "TIS/TIIS sign divergence"})
    witnesses = [
        dynamic_fixed_witness(e, q) for e in ENGINES for q in ("1/999983", "2/3")
    ]
    if bad:
        raise AssertionError("Unexpected native findings; inspect details " + str(bad))
    report = {
        "version": "V52",
        "scope": "Actual C++ SMT translation and Z3 for finite nonnested quantum grid, LF9 k=8; NOT a universal solver theorem",
        "extended": args.extended,
        "profiles": list(profiles),
        "quanta": list(qs),
        "cases_count": len(rows),
        "cross_engine_agreements": len(cross),
        "fixed_cut8_sat_witnesses": len(witnesses),
        "elapsed_s": round(time.monotonic() - start, 3),
        "cases": sorted(
            rows,
            key=lambda r: (
                r["engine"],
                r["profile"],
                r["formula"],
                qs.index(r["quantum"]),
            ),
        ),
        "witnesses": witnesses,
        "problems": [],
    }
    (OUT / "native_sampling_summary.json").write_text(json.dumps(report, indent=2))
    print(
        "PASS V52 native SMT+Z3:",
        len(rows),
        "SAT cases;",
        len(cross),
        "cross-engine agreements;",
        len(witnesses),
        "fixed-cut8 SAT witness checks",
        flush=True,
    )


if __name__ == "__main__":
    main()
