#!/usr/bin/env python3
"""V51 native C++ SMT+Z3 test of quantized role-local event-age observations.

Model and k=8 semantics inherited unchanged from V48/V50. This checks
bounded existential epistemic possibility, not unbounded ECTLK or perfect recall.
The fixed-cut model is a satisfying native SMT witness, not a protocol theorem.
"""

from __future__ import annotations
import argparse
import concurrent.futures
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools"))
from regression_native_epistemic_sp2sp_v47 import z3_solve
from fixed_cut_witness_v47 import make_pair

ENGINES = ("smtreach4tis", "smtreach4tiis")
FORMULAS = ("EF(p62 & Kbar[A](p61))", "EF(p61 & Kbar[A](p62))")
PROFILES = ("minimal_send_age", "minimal_pair", "role_ages")
CONTROLS = ("minimal_flags", "role_status")
K = 8
QUANTA = ("exact", "1/1000000", "1/2", "1", "2")
OUT = ROOT / "validation/v51_quantum"


def translate(engine, profile, formula, quantum):
    model = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
    obs = ROOT / "tests/sp2sp" / f"sp2sp_v48_lf9_{profile}.obs"
    assert (
        model.exists() and obs.exists()
    ), f"Missing real v48 source artifact: {model} {obs}"
    with tempfile.TemporaryDirectory(prefix="tis-k-v51-") as td:
        d = Path(td)
        (d / "model.nta").write_bytes(model.read_bytes())
        (d / "formula.efo").write_text(formula + "\nend\n")
        cmd = [
            str(ROOT / "bin" / (engine + "-K")),
            "--only-last",
            "--k-agent-map",
            str(obs),
        ]
        if quantum != "exact":
            cmd += ["--k-age-quantum", quantum]
        cmd += [str(d / "model"), str(d / "formula"), str(K)]
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=90)
        if p.returncode:
            raise RuntimeError(
                f"Native generator failure {engine} {profile} {quantum}: {p.stderr[-1400:]}"
            )
        smt = (d / f"model-k{K}.smt").read_text()
    if quantum != "exact" and "(to_int (/ " not in smt:
        raise AssertionError("Quantum requested but absent from native SMT")
    if quantum == "exact" and "(to_int (/ " in smt:
        raise AssertionError("Unrequested quantum appeared in exact native SMT")
    return smt


def solve_case(case):
    engine, profile, formula, quantum = case
    st = time.monotonic()
    smt = translate(engine, profile, formula, quantum)
    status, raw = z3_solve(smt, 20000)
    result = {
        "engine": engine,
        "profile": profile,
        "formula": formula,
        "quantum": quantum,
        "status": status,
        "sha256_smt": hashlib.sha256(smt.encode()).hexdigest(),
        "smt_bytes": len(smt),
        "elapsed_s": round(time.monotonic() - st, 3),
    }
    if status not in ("sat", "unsat"):
        result["solver_diagnostic"] = raw[-1000:]
    return result


def read_num(s):
    s = s.strip()
    m = re.fullmatch(r"\(/\s+(\d+)\.0\s+(\d+)\.0\)", s)
    if m:
        return Fraction(int(m.group(1)), int(m.group(2)))
    m = re.fullmatch(r"(\d+)\.0", s)
    if m:
        return Fraction(int(m.group(1)))
    raise ValueError("Unexpected Z3 rational value: " + s)


def read_value(output, name):
    pat = r"\(" + re.escape(name) + r"\s+(\(/\s+\d+\.0\s+\d+\.0\)|\d+\.0|\d+)\)"
    m = re.search(pat, output)
    if not m:
        raise AssertionError("Missing witness variable " + name)
    return m.group(1)


def fixed_cut_witness(engine):
    formula = FORMULAS[0]
    quantum = "1/1000000"
    smt = translate(engine, "minimal_send_age", formula, quantum)
    fixed, meta = make_pair(smt, formula, 8)
    # Values of the *observed event-age clock* are requested from Z3, not
    # independently reconstructed from path times. Monitor 28 = A SEND1.
    fixed = fixed.replace(
        "(get-value (",
        "(get-value (x_0_8_6 x_1_8_6 w_0_8_28 w_1_8_28))\n(get-value (",
        1,
    )
    answer, output = z3_solve(fixed, 20000)
    if answer != "sat":
        raise AssertionError(
            f"Fixed alt-cut8 failed for {engine}: {answer}\n{output[-1200:]}"
        )
    wanted = {"w_0_8_24": "2", "w_1_8_24": "1", "w_0_8_28": "1", "w_1_8_28": "1"}
    for name, expected in wanted.items():
        got = read_value(output, name)
        if got != expected:
            raise AssertionError(f"{engine} {name} got {got} expected {expected}")
    age_main = read_num(read_value(output, "x_0_8_6"))
    age_alt = read_num(read_value(output, "x_1_8_6"))
    quantum_frac = Fraction(1, 1000000)
    if not (age_main != age_alt and abs(age_main - age_alt) < quantum_frac):
        raise AssertionError(
            f"{engine} no strict < quantum age difference: {age_main} {age_alt}"
        )
    if age_main // quantum_frac != age_alt // quantum_frac:
        raise AssertionError(f"{engine} quantized floors disagree")
    path = OUT / f"fixed_cut8_{engine}_delta_1e-6.txt"
    path.write_text(output)
    (OUT / f"fixed_cut8_{engine}_delta_1e-6.smt2").write_text(fixed)
    return {
        "engine": engine,
        "formula": formula,
        "cut_main": 8,
        "cut_alt": 8,
        "profile": "minimal_send_age",
        "quantum": "1/1000000",
        "result": "sat",
        "main_status": "FAIL (monitor 24 = 2)",
        "alt_status": "GOOD (monitor 24 = 1)",
        "main_send_monitor": 1,
        "alt_send_monitor": 1,
        "age_main": str(age_main),
        "age_alt": str(age_alt),
        "age_difference": str(abs(age_main - age_alt)),
        "observed_quantum_bucket": int(age_main // quantum_frac),
        "smt_sha256": hashlib.sha256(fixed.encode()).hexdigest(),
        "solver_output_sha256": hashlib.sha256(output.encode()).hexdigest(),
        "witness_file": str(path.relative_to(ROOT)),
        "claim": "A SAT fixed-cut QF witness implies the original bounded positive Kbar formula is SAT; no converse for UNSAT.",
    }


def negative_control(engine, profile):
    assert profile in CONTROLS
    model = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
    obs = ROOT / "tests/sp2sp" / f"sp2sp_v48_lf9_{profile}.obs"
    with tempfile.TemporaryDirectory(prefix="tis-k-v51-neg-") as td:
        d = Path(td)
        (d / "model.nta").write_bytes(model.read_bytes())
        (d / "formula.efo").write_text(FORMULAS[0] + "\nend\n")
        cmd = [
            str(ROOT / "bin" / (engine + "-K")),
            "--only-last",
            "--k-agent-map",
            str(obs),
            "--k-age-quantum",
            "1",
            str(d / "model"),
            str(d / "formula"),
            str(K),
        ]
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=90)
        ok = p.returncode != 0 and "requires --k-agent-map with | ages" in (
            p.stderr + p.stdout
        )
        return {
            "engine": engine,
            "profile": profile,
            "quantum": "1",
            "rejected": ok,
            "reason": "Profile has no event-age clock to quantize",
        }


def verify_table(rows, quick):
    problems = []
    idx = {
        (x["engine"], x["profile"], x["formula"], x["quantum"]): x["status"]
        for x in rows
    }
    cross = []
    monotone = []
    for (e, p, f, q), s in idx.items():
        if s not in ("sat", "unsat"):
            problems.append(f"Unexpected solver answer: {e} {p} {f} {q} {s}")
    for (e, p, f, q), s in idx.items():
        if e == "smtreach4tis" and ("smtreach4tiis", p, f, q) in idx:
            other = idx[("smtreach4tiis", p, f, q)]
            cross.append(
                {
                    "profile": p,
                    "formula": f,
                    "quantum": q,
                    "tis": s,
                    "tiis": other,
                    "same": s == other,
                }
            )
    for e in ENGINES:
        for p in PROFILES:
            for f in FORMULAS:
                available = [
                    (q, idx[(e, p, f, q)]) for q in QUANTA if (e, p, f, q) in idx
                ]
                for (qsmall, ssmall), (qbig, sbig) in zip(available, available[1:]):
                    # Nested partitions: exact refines every partition; 1/1e6 divides
                    # 1/2, then 1, then 2. SAT at the finer resolution must remain SAT.
                    holds = not (ssmall == "sat" and sbig == "unsat")
                    monotone.append(
                        {
                            "engine": e,
                            "profile": p,
                            "formula": f,
                            "finer": qsmall,
                            "coarser": qbig,
                            "status_finer": ssmall,
                            "status_coarser": sbig,
                            "holds": holds,
                        }
                    )
                    if not holds:
                        problems.append(
                            f"Monotonicity violation: {e} {p} {f} {qsmall}->{qbig}"
                        )
    # All three forward exact profiles were independently confirmed in the
    # user's V48 native output. Do not assert unverified reverse expectations.
    for e in ENGINES:
        for p in PROFILES:
            for q, expected in [("exact", "unsat"), ("1/1000000", "sat")]:
                actual = idx.get((e, p, FORMULAS[0], q))
                if actual != expected:
                    problems.append(
                        f"Changed forward V48/V51 observation: {e} {p} {q} {actual} expected {expected}"
                    )
        for p, expected in [("minimal_flags", "sat"), ("role_status", "unsat")]:
            actual = idx.get((e, p, FORMULAS[0], "exact"))
            if not quick and actual != expected:
                problems.append(
                    f"Control mismatch {e} {p} {actual} expected {expected}"
                )
    # Cross-engine disagreement is reported for review, rather than secretly
    # forced to equal: TIS and TIIS are not assumed generally equivalent.
    return {
        "cross_engine_checks": cross,
        "nested_partition_checks": monotone,
        "problems": problems,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--quick",
        action="store_true",
        help="12 cases: forward profiles, two precisions, plus fixed-cut witnesses",
    )
    ap.add_argument(
        "--extended",
        action="store_true",
        help="68 cases: two directions, five nested resolutions, exact controls",
    )
    ap.add_argument(
        "--jobs",
        type=int,
        default=2,
        help="isolated Python processes for Z3 (default 2)",
    )
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.quick and args.extended:
        ap.error("Choose at most one of --quick and --extended")
    quantum_set = QUANTA if args.extended else ("exact", "1/1000000")
    directions = (FORMULAS[0],) if args.quick else FORMULAS
    cases = [
        (e, p, f, q)
        for e in ENGINES
        for f in directions
        for p in PROFILES
        for q in quantum_set
    ]
    if not args.quick:
        cases += [
            (e, p, f, "exact") for e in ENGINES for f in FORMULAS for p in CONTROLS
        ]
    t0 = time.monotonic()
    rows = []
    # Spawn isolates the native libz3 C API between processes; each job builds
    # its own temporary SMT files, so there is no shared file corruption.
    batches = [cases[i : i + 24] for i in range(0, len(cases), 24)]
    for bn, batch in enumerate(batches, 1):
        # Retire worker processes between batches to avoid accumulating native
        # libz3 allocations across dozens of independent SMT problems.
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=max(1, min(args.jobs, 4))
        ) as executor:
            futures = {executor.submit(solve_case, c): c for c in batch}
            for fut in concurrent.futures.as_completed(futures):
                res = fut.result()
                rows.append(res)
                print(
                    res["status"].upper(),
                    res["engine"],
                    res["profile"],
                    res["quantum"],
                    res["formula"],
                    res["elapsed_s"],
                    flush=True,
                )
        (OUT / "partial_progress.json").write_text(
            json.dumps({"completed_batches": bn, "cases": rows}, indent=2)
        )
    rows.sort(
        key=lambda r: (
            r["engine"],
            r["formula"],
            r["profile"],
            QUANTA.index(r["quantum"]),
        )
    )
    checks = verify_table(rows, args.quick)
    rejects = [negative_control(e, p) for e in ENGINES for p in CONTROLS]
    if not all(x["rejected"] for x in rejects):
        checks["problems"].append(
            "A profile without ages unexpectedly accepted quantization"
        )
    witnesses = [fixed_cut_witness(e) for e in ENGINES]
    report = {
        "version": "V51",
        "scope": "native C++ SMT translation + actual Z3 k=8, LF9 controlled SP2SP model; state-based one-shot local event ages; bounded positive Kbar only",
        "quick": args.quick,
        "extended": args.extended,
        "cases_count": len(rows),
        "elapsed_s": round(time.monotonic() - t0, 3),
        "cases": rows,
        "negative_controls": rejects,
        "checks": checks,
        "witnesses": witnesses,
        "limitations": [
            "Not a proof of K for all runs / unbounded ECTLK",
            "Not perfect-recall observation equivalence",
            "LF9 modifies a guard in the exported NTA, not original Alice–Bob source",
            "Only quantified local event ages, not globally quantized network clocks",
            "Results for non-nested quantum grids do not inherit monotonicity",
        ],
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(
        "V51 SUMMARY cases",
        len(rows),
        "cross",
        len(checks["cross_engine_checks"]),
        "monotonic",
        len(checks["nested_partition_checks"]),
        "fixed witnesses",
        len(witnesses),
        "problems",
        len(checks["problems"]),
        "elapsed",
        report["elapsed_s"],
        flush=True,
    )
    if checks["problems"]:
        for p in checks["problems"]:
            print("FAIL", p, flush=True)
        raise SystemExit(1)
    print("PASS V51 native bounded quantization experiment", flush=True)


if __name__ == "__main__":
    main()
