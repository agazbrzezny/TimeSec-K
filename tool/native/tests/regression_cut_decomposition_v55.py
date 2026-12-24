#!/usr/bin/env python3
"""V55 independent depth-cut decomposition for *positive single* named Kbar.

Restricted to the native k=8 formula EF(pN & Kbar[A](pM)), with --only-last.
No C++ source modifications. For SAT any satisfiable individual cut suffices;
for UNSAT *all nine* cuts must be UNSAT. Solver unknown/timeout never counts.
The QF reduction uses the existing V47 fixed-cut extractor, but strips its
witness-only get-value list (invalid for alternative depths <8). Assertions
below verify that the input and output satisfy the supported syntactic shape.
"""

from __future__ import annotations
import argparse, hashlib, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from fixed_cut_witness_v47 import make_pair
from regression_local_recall_v54 import CORE, generate, solve_with_retry, save_progress
from regression_native_quantization_v51 import ENGINES, FORMULAS

OUT = ROOT / "validation/v55_cut_decomposition"
DEPTHS = tuple(range(8, -1, -1))


def make_decision_query(native_smt: str, formula: str, depth: int) -> str:
    if native_smt.count("(check-sat)") != 1 or "(get-value" in native_smt:
        raise ValueError(
            "V55 only supports native one-query SMT without model requests"
        )
    if native_smt.count("(exists (") != 9 or native_smt.count("(forall ("):
        raise ValueError(
            "V55 requires exactly nine positive existential alternative cuts"
        )
    if not 0 <= depth <= 8:
        raise ValueError("Alternate depth must be in [0,8]")
    fixed, meta = make_pair(native_smt, formula, depth)
    # V47 witness extractor always asks for values at steps 1..8, even for
    # shorter cuts where those variables do not exist. Keep only check-sat.
    if fixed.count("(check-sat)") != 1:
        raise ValueError("Fixed-cut extractor emitted an invalid check-sat count")
    qf = fixed.split("(check-sat)", 1)[0] + "(check-sat)\n"
    if "(exists (" in qf or "(forall (" in qf or "(get-value" in qf:
        raise ValueError("QF decision query still quantified or contains get-value")
    if not qf or meta.get("binders", 0) < 8:
        raise ValueError("Fixed-cut extractor lost bound variables")
    # Bindings for the main path are unchanged by the replacement.
    return qf


def classify_depths(results: list[dict], total_depths: int = 9) -> str:
    if any(r["status"] == "sat" for r in results):
        return "sat"
    if len(results) == total_depths and all(r["status"] == "unsat" for r in results):
        return "unsat"
    return "inconclusive"


def run_case(
    eng,
    formula,
    profile,
    quantum,
    expected,
    timeout_ms,
    retry_ms,
    all_cuts,
    benchmark_full,
):
    native = generate(eng, formula, profile, quantum)
    original_sha = hashlib.sha256(native.encode()).hexdigest()
    branches = []
    for d in DEPTHS:
        smt = make_decision_query(native, formula, d)
        start = time.monotonic()
        status, output, attempts = solve_with_retry(smt, timeout_ms, retry_ms)
        row = {
            "cut": d,
            "status": status,
            "elapsed_s": round(time.monotonic() - start, 3),
            "bytes": len(smt),
            "sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "attempts": attempts,
        }
        if status not in ("sat", "unsat"):
            row["diagnostic"] = output[-600:]
        branches.append(row)
        if status == "sat" and not all_cuts:
            break
    verdict = classify_depths(branches)
    ref = None
    if benchmark_full:
        start = time.monotonic()
        full_status, full_output, full_attempts = solve_with_retry(
            native, timeout_ms, retry_ms
        )
        ref = {
            "status": full_status,
            "elapsed_s": round(time.monotonic() - start, 3),
            "solver_attempts": full_attempts,
            "agrees": (
                full_status == verdict
                if full_status in ("sat", "unsat") and verdict in ("sat", "unsat")
                else None
            ),
        }
        if full_status not in ("sat", "unsat"):
            ref["diagnostic"] = full_output[-600:]
    return {
        "engine": eng,
        "formula": formula,
        "profile": profile,
        "quantum": quantum,
        "expected": expected,
        "status": verdict,
        "complete": verdict in ("sat", "unsat"),
        "matches_v541": verdict == expected,
        "original_smt_bytes": len(native),
        "original_smt_sha256": original_sha,
        "branches_checked": len(branches),
        "branch_bytes_sum": sum(r["bytes"] for r in branches),
        "total_cut_solver_s": round(sum(r["elapsed_s"] for r in branches), 3),
        "full_benchmark": ref,
        "cuts": branches,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--all-cuts",
        action="store_true",
        help="Solve all 9 cuts also after an early SAT",
    )
    p.add_argument(
        "--quick",
        action="store_true",
        help="Only forward EF(p62 & Kbar[A](p61)) for TIS and TIIS: 8 cases",
    )
    p.add_argument(
        "--benchmark-full",
        action="store_true",
        help="Also solve complete native quantified formula to compare results and timing",
    )
    p.add_argument(
        "--timeout-ms", type=int, default=int(os.getenv("TISK_V55_TIMEOUT_MS", "30000"))
    )
    p.add_argument(
        "--retry-timeout-ms",
        type=int,
        default=int(os.getenv("TISK_V55_RETRY_TIMEOUT_MS", "60000")),
    )
    a = p.parse_args()
    if a.timeout_ms < 1000 or a.retry_timeout_ms < 1000:
        p.error("Timeouts must be >= 1000 ms")
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    rows = []
    problems = []
    for engine in ENGINES:
        for f in FORMULAS[:1] if a.quick else FORMULAS:
            for profile, q, expected in CORE:
                row = run_case(
                    engine,
                    f,
                    profile,
                    q,
                    expected,
                    a.timeout_ms,
                    a.retry_timeout_ms,
                    a.all_cuts,
                    a.benchmark_full,
                )
                rows.append(row)
                if row["full_benchmark"] and row["full_benchmark"]["agrees"] is False:
                    problems.append(
                        f"Native/decomposed disagreement: {engine}: {f}: {profile}/{q}"
                    )
                if not row["matches_v541"]:
                    problems.append(
                        f"{engine}: {f}: {profile}/{q}: {row['status']} != {expected}"
                    )
                save_progress(
                    OUT / "progress_v55.json",
                    {
                        "completed": len(rows),
                        "total": 8 if a.quick else 16,
                        "cases": rows,
                        "problems": problems,
                    },
                )
                print(
                    row["status"].upper(),
                    engine,
                    profile,
                    q,
                    f,
                    "cuts=" + str(row["branches_checked"]),
                    "solver_s=" + str(row["total_cut_solver_s"]),
                    flush=True,
                )
    checks = []
    for f in FORMULAS[:1] if a.quick else FORMULAS:
        for profile, q, _ in CORE:
            rr = [
                x
                for x in rows
                if x["formula"] == f and x["profile"] == profile and x["quantum"] == q
            ]
            agrees = (
                len(rr) == 2
                and rr[0]["status"] == rr[1]["status"]
                and rr[0]["complete"]
                and rr[1]["complete"]
            )
            checks.append(
                {"formula": f, "profile": profile, "quantum": q, "agrees": agrees}
            )
            if not agrees:
                problems.append(f"Cross-engine mismatch or unknown: {f} {profile} {q}")
    summary = {
        "version": "V55",
        "scope": "Positive single Kbar in EF(pN & Kbar[A](pM)), main-depth 8, named agent local recall, LF9",
        "equivalence": "SAT(full formula) iff SAT(at least one fixed alternative cut); UNSAT(full formula) iff all cuts UNSAT",
        "limitations": [
            "Restricted EF positive Kbar fragment, not K or nested modalities",
            "Conditional on the source SMT and extractor correctly representing each branch",
            "Independent decomposition test, not a C++->SMT or Lean proof",
            "Timeout or unknown is inconclusive unless another cut is SAT",
        ],
        "cases": rows,
        "cases_count": len(rows),
        "decisive": sum(x["complete"] for x in rows),
        "cross_engine": checks,
        "elapsed_s": round(time.monotonic() - start, 3),
        "all_cuts": a.all_cuts,
        "quick": a.quick,
        "benchmark_full": a.benchmark_full,
        "problems": problems,
        "complete": not problems,
    }
    save_progress(OUT / "summary.json", summary)
    print(
        "PASS V55" if not problems else "INCOMPLETE V55",
        f"{summary['decisive']}/{len(rows)} results, {sum(x['agrees'] for x in checks)}/{len(checks)} cross-engine pairs, {summary['elapsed_s']}s",
        flush=True,
    )
    if problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
