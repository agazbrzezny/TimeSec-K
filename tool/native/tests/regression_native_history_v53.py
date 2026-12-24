#!/usr/bin/env python3
"""V53: native C++/Z3 tests for explicitly OPT-IN aligned prefix observation.

Equality is index-aligned and compares local snapshots on every global prefix
state; it is not asynchronous, stutter-insensitive perfect recall. The tests
limit claims to LF9 k=8, named A and positive bounded Kbar.
"""

from __future__ import annotations
import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
from regression_native_epistemic_sp2sp_v47 import z3_solve
from regression_native_quantization_v51 import ENGINES, FORMULAS, read_value, read_num
from fixed_aligned_history_v53 import unroll

OUT = ROOT / "validation/v53_aligned_history"
MODEL = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
CASES = (
    ("minimal_flags", "exact", "sat"),
    ("minimal_send_age", "exact", "unsat"),
    ("minimal_send_age", "1/1000000", "sat"),
    ("role_status", "exact", "unsat"),
)
EXTRA = (("role_ages", "exact", "unsat"), ("role_ages", "1/1000000", "sat"))


def obs_info(profile):
    p = ROOT / "tests/sp2sp" / f"sp2sp_v48_lf9_{profile}.obs"
    lines = [
        x.split("#")[0].strip()
        for x in p.read_text().splitlines()
        if x.split("#")[0].strip().startswith("A:")
    ]
    if len(lines) != 1:
        raise AssertionError("Expected exactly one A profile")
    lhs, *right = lines[0].split("|")
    comps = tuple(map(int, lhs.split(":", 1)[1].split()))
    ages = ()
    if right:
        toks = right[0].strip().split()
        if toks[0] != "ages":
            raise AssertionError("Unknown age map syntax")
        ages = tuple(tuple(map(int, v.split("@"))) for v in toks[1:])
    return p, comps, ages


def generate(engine, formula, profile, quantum, history):
    observer, _, _ = obs_info(profile)
    with tempfile.TemporaryDirectory(prefix="tis-k-v53-") as td:
        d = Path(td)
        (d / "net.nta").write_bytes(MODEL.read_bytes())
        (d / "f.efo").write_text(formula + "\nend\n")
        cmd = [
            str(ROOT / "bin" / (engine + "-K")),
            "--only-last",
            "--k-agent-map",
            str(observer),
        ]
        if quantum != "exact":
            cmd.extend(["--k-age-quantum", quantum])
        if history:
            cmd.append("--k-agent-history")
        cmd.extend([str(d / "net"), str(d / "f"), "8"])
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=75)
        if p.returncode:
            raise RuntimeError(
                f"Generator failed: {engine} {profile} {quantum} history={history}: {p.stderr}"
            )
        smt = (d / "net-k8.smt").read_text()
    return smt


def test_invalid_option(engine):
    with tempfile.TemporaryDirectory(prefix="tis-k-v53-bad-") as td:
        d = Path(td)
        (d / "net.nta").write_bytes(MODEL.read_bytes())
        (d / "f.efo").write_text(FORMULAS[0] + "\nend\n")
        p = subprocess.run(
            [
                str(ROOT / "bin" / (engine + "-K")),
                "--only-last",
                "--k-agent-history",
                str(d / "net"),
                str(d / "f"),
                "8",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    assert p.returncode and "--k-agent-history requires --k-agent-map" in p.stderr, (
        p.returncode,
        p.stderr,
    )


def parse_profile_witness(output, comps, ages, depth=8):
    status = {
        "FAIL": read_value(output, "w_0_8_24"),
        "GOOD": read_value(output, "w_1_8_24"),
    }
    if status != {"FAIL": "2", "GOOD": "1"}:
        raise AssertionError("Expected end-state GOOD/FAIL pair: " + repr(status))
    counters = 0
    for j in range(depth + 1):
        for comp in comps:
            a = read_value(output, f"w_0_{j}_{comp}")
            b = read_value(output, f"w_1_{j}_{comp}")
            assert a == b, (j, comp, a, b)
            counters += 1
        for mon, clk in ages:
            flag_a = read_value(output, f"w_0_{j}_{mon}")
            flag_b = read_value(output, f"w_1_{j}_{mon}")
            assert flag_a == flag_b
            if flag_a == "1":
                x = read_num(read_value(output, f"x_0_{j}_{clk}"))
                y = read_num(read_value(output, f"x_1_{j}_{clk}"))
                assert x // Fraction(1, 1000000) == y // Fraction(1, 1000000), (
                    j,
                    mon,
                    x,
                    y,
                )
                counters += 1
    return {
        "aligned_equalities_checked": counters,
        "status": status,
        "age_end_FAIL": str(read_num(read_value(output, "x_0_8_6"))),
        "age_end_GOOD": str(read_num(read_value(output, "x_1_8_6"))),
    }


def witness(engine):
    profile = "minimal_send_age"
    obs, comps, ages = obs_info(profile)
    smt = generate(engine, FORMULAS[0], profile, "1/1000000", True)
    qf, meta = unroll(smt, FORMULAS[0], 8, comps, ages)
    status, output = z3_solve(qf, 20000)
    if status != "sat":
        raise AssertionError(
            f"QF history witness unavailable: {engine} {status}\n{output[-1000:]}"
        )
    independent = parse_profile_witness(output, comps, ages)
    (OUT / f"aligned_fixed8_{engine}.smt2").write_text(qf)
    (OUT / f"aligned_fixed8_{engine}.txt").write_text(output)
    return {
        "engine": engine,
        "qf_result": status,
        "validation": independent,
        "qf_sha256": hashlib.sha256(qf.encode()).hexdigest(),
        "meta": meta,
    }


def run(args):
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    rows = []
    problem = []
    selected = list(CASES) + (list(EXTRA) if args.extended else [])
    for eng in ENGINES:
        test_invalid_option(eng)
        for f in FORMULAS:
            for profile, quantum, expected in selected:
                endpoint_smt = generate(eng, f, profile, quantum, False)
                aligned_smt = generate(eng, f, profile, quantum, True)
                # Independent parser-level distinction: default variable-length
                # alternative versus one equal-length quantified alternate.
                endpoint_counts = endpoint_smt.count("(exists (")
                aligned_counts = aligned_smt.count("(exists (")
                if endpoint_counts != 9 or aligned_counts != 1:
                    raise AssertionError(
                        (eng, profile, quantum, endpoint_counts, aligned_counts)
                    )
                old, old_out = z3_solve(endpoint_smt, 20000)
                cur, cur_out = z3_solve(aligned_smt, 20000 if args.extended else 10000)
                row = {
                    "engine": eng,
                    "formula": f,
                    "profile": profile,
                    "quantum": quantum,
                    "endpoint_status": old,
                    "aligned_status": cur,
                    "expected_aligned": expected,
                    "endpoint_existentials": endpoint_counts,
                    "aligned_existentials": aligned_counts,
                    "aligned_smt_sha256": hashlib.sha256(
                        aligned_smt.encode()
                    ).hexdigest(),
                    "old_smt_sha256": hashlib.sha256(endpoint_smt.encode()).hexdigest(),
                }
                rows.append(row)
                if cur != expected or old not in ("sat", "unsat"):
                    problem.append(row)
                if (old == "unsat" and cur == "sat") or (
                    cur == "sat" and old == "unsat"
                ):
                    problem.append({"subset_violation": row})
                print(
                    cur.upper(), eng, profile, quantum, f, "endpoint=" + old, flush=True
                )
    for f in FORMULAS:
        for prof, quant, expected in selected:
            x = [
                r
                for r in rows
                if r["formula"] == f and r["profile"] == prof and r["quantum"] == quant
            ]
            if len(x) != 2 or x[0]["aligned_status"] != x[1]["aligned_status"]:
                problem.append({"cross_engine_mismatch": (f, prof, quant)})
    wit = [witness(eng) for eng in ENGINES]
    report = {
        "version": "V53",
        "semantics": "optional index-aligned local-history projections (at every global prefix index), same-depth alternate; NOT stutter-insensitive perfect recall or unrestricted ECTLK",
        "baseline": "V52 unchanged when --k-agent-history omitted",
        "model": "LF9 controlled SP2SP NTA, k=8",
        "cases": rows,
        "cases_count": len(rows),
        "cross_engine_agreements": len(rows) // 2,
        "qf_witnesses": wit,
        "option_validation": {"no_agent_map_rejected_in_engines": list(ENGINES)},
        "elapsed_s": round(time.monotonic() - start, 2),
        "problems": problem,
        "limitations": [
            "Synchronous equal-depth alignment is more restrictive than traditional asynchronous local perfect recall",
            "Positive one-shot Kbar only in tested formulas",
            "Not a Lean proof or SMT emitter refinement",
            "Timed observation mode was not evaluated here",
        ],
    }
    (OUT / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    if problem:
        raise AssertionError(
            "V53 problems: " + json.dumps(problem, ensure_ascii=False)[:3000]
        )
    print(
        f"PASS V53: {len(rows)}/{len(rows)} native endpoint+history comparisons; {len(rows)//2} cross-engine agreements; {len(wit)} QF history witnesses; bad-option controls PASS",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--extended", action="store_true")
    run(p.parse_args())
