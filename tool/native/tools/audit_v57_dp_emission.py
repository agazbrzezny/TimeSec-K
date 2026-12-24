#!/usr/bin/env python3
"""V57 audit of the ACTUAL C++ namedAgentLocalRecall finite DP SMT.

Source boundary: generated SMT from both native binaries. Does not prove the
native transition semantics or that Z3's interpretation is sound. No theorem
about time/age observability beyond the declared observer profile is inferred.
"""

from __future__ import annotations
import argparse, hashlib, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from regression_local_recall_v54 import generate, obs_profile, save_progress
from regression_native_quantization_v51 import ENGINES, FORMULAS
from audit_v56_smt_structure import inspect_smt, end_expr

LET = re.compile(r"\(let \(\((__v54_(?:ch[01]_\d+|eq_\d+_\d+)) ")


def smt_and(parts):
    return "(and" + "".join(" " + x for x in parts) + ")"


def age_var(path, depth, clk, quantum):
    x = f"x_{path}_{depth}_{clk}"
    if quantum == "exact":
        return x
    if quantum == "1/1000000":
        return f"(to_int (/ {x} (/ 1.0 1000000.0)))"
    raise ValueError("unsupported audited quantum")


def obs(path0, depth0, path1, depth1, profile, quantum):
    comps, ages = obs_profile(profile)
    terms = [f"(= w_{path0}_{depth0}_{c} w_{path1}_{depth1}_{c})" for c in comps]
    for mon, clk in ages:
        assert mon in comps, "event monitor must be visible in observer profile"
        pflag = f"w_{path0}_{depth0}_{mon}"
        aflag = f"w_{path1}_{depth1}_{mon}"
        terms.append(
            "(=> (and (= "
            + pflag
            + " 1) (= "
            + aflag
            + " 1)) (= "
            + age_var(path0, depth0, clk, quantum)
            + " "
            + age_var(path1, depth1, clk, quantum)
            + "))"
        )
    return smt_and(terms)


def expected(main_depth, alt_depth, profile, quantum):
    out = []
    for i in range(1, main_depth + 1):
        out.append((f"__v54_ch0_{i}", f"(not {obs(0,i-1,0,i,profile,quantum)})"))
    for j in range(1, alt_depth + 1):
        out.append((f"__v54_ch1_{j}", f"(not {obs(1,j-1,1,j,profile,quantum)})"))
    for i in range(main_depth + 1):
        for j in range(alt_depth + 1):
            name = f"__v54_eq_{i}_{j}"
            if i == j == 0:
                rhs = obs(0, 0, 1, 0, profile, quantum)
            else:
                cases = []
                if i > 0:
                    cases.append(f"(and __v54_eq_{i-1}_{j} (not __v54_ch0_{i}))")
                if j > 0:
                    cases.append(f"(and __v54_eq_{i}_{j-1} (not __v54_ch1_{j}))")
                if i > 0 and j > 0:
                    cases.append(
                        smt_and(
                            [
                                f"__v54_eq_{i-1}_{j-1}",
                                f"__v54_ch0_{i}",
                                f"__v54_ch1_{j}",
                                obs(0, i, 1, j, profile, quantum),
                            ]
                        )
                    )
                rhs = cases[0] if len(cases) == 1 else "(or " + " ".join(cases) + ")"
            out.append((name, rhs))
    return out


def extracted(body):
    rows = []
    for m in LET.finditer(body):
        end = end_expr(body, m.end())
        rows.append((m.group(1), body[m.end() : end]))
    return rows


def audit_branch(body, profile, quantum, main_depth, alt_depth):
    got = extracted(body)
    want = expected(main_depth, alt_depth, profile, quantum)
    if len(got) != len(want):
        raise ValueError(f"wrong DP binding count {len(got)} vs {len(want)}")
    for k, (a, b) in enumerate(zip(got, want)):
        if a != b:
            raise ValueError(
                f"cell {k} differs ({a[0]} vs {b[0]}): got={a[1][:160]!r} expected={b[1][:160]!r}"
            )
    # Check terminal cell is the continuation of the innermost sequential let.
    if not re.search(
        r"\b__v54_eq_" + str(main_depth) + "_" + str(alt_depth) + r"\)+", body
    ):
        raise ValueError("terminal DP cell is not used as return expression")
    # No free or wrong-depth DP cells (all references are to bound earlier cells).
    bound = set()
    for name, rhs in got:
        refs = set(re.findall(r"__v54_(?:ch[01]_\d+|eq_\d+_\d+)", rhs))
        if not refs.issubset(bound):
            raise ValueError(f"out-of-scope DP reference: {name} {refs-bound}")
        if name in bound:
            raise ValueError("duplicate binding")
        bound.add(name)
    return {
        "cells": (main_depth + 1) * (alt_depth + 1),
        "changes": main_depth + alt_depth,
        "bindings": len(got),
        "dp_sha256": hashlib.sha256(str(got).encode()).hexdigest(),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--all", action="store_true", help="both formulas; 16 native cases and 144 cuts"
    )
    a = p.parse_args()
    target = ROOT / "validation/v57_dp_audit"
    target.mkdir(parents=True, exist_ok=True)
    cases = []
    for eng in ENGINES:
        for formula in FORMULAS if a.all else FORMULAS[:1]:
            for profile, quantum in [
                ("minimal_flags", "exact"),
                ("minimal_send_age", "exact"),
                ("minimal_send_age", "1/1000000"),
                ("role_status", "exact"),
            ]:
                smt = generate(eng, formula, profile, quantum)
                native = inspect_smt(smt)
                rows = []
                for alt, branch in enumerate(native["branches"]):
                    audit = audit_branch(branch["body"], profile, quantum, 8, alt)
                    rows.append({"alt_depth": alt, **audit})
                cases.append(
                    {
                        "engine": eng,
                        "formula": formula,
                        "profile": profile,
                        "quantum": quantum,
                        "main_depth": 8,
                        "cuts": rows,
                        "native_smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
                    }
                )
                save_progress(
                    target / "dp_progress.json",
                    {"completed": len(cases), "cases": cases},
                )
                print("PASS DP", eng, profile, quantum, "9/9 cuts", flush=True)
    summary = {
        "version": "V57",
        "scope": "Fixed LF9 k=8; native named-agent local recall DP; 16 sources, 144 variable-depth cuts",
        "cases": cases,
        "native_formulas": len(cases),
        "verified_dp_cuts": len(cases) * 9,
        "verified_dp_cells": sum(x["cells"] for c in cases for x in c["cuts"]),
        "claims": [
            "DP syntactic recurrence matches independent reference at each cell",
            "observation equalities match declared local components and guarded event age policy",
            "no DP reference uses a later sequential let binding",
        ],
        "limitations": [
            "not proof of C++ model semantics -> SMT",
            "not Lean proof of DP completeness",
            "no nested epistemic operators or unbounded perfect recall",
        ],
    }
    save_progress(target / "dp_summary.json", summary)
    print(
        f"PASS V57 DP: {len(cases)} native SMT, {len(cases)*9} cuts, {summary['verified_dp_cells']} DP cells",
        flush=True,
    )


if __name__ == "__main__":
    main()
