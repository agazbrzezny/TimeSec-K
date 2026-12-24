#!/usr/bin/env python3
"""v44 limited ECTLK-dual regression: Kbar[i] phi iff not K[i] not phi.
This test intentionally DOES NOT claim named-agent or unequal-length epistemic semantics.
"""

from __future__ import annotations
import ctypes, json, shutil, subprocess, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "kbar"
OUT.mkdir(parents=True, exist_ok=True)
Z3 = shutil.which("z3")
LIB = "/lib/x86_64-linux-gnu/libz3.so.4"
CASES = [
    (
        "indep_remote_possible",
        "independent",
        2,
        "EF(p1 & Kbar[1](~p1))",
        "EF(p1 & ~K[1](p1))",
        "sat",
        [],
    ),
    (
        "indep_local_impossible",
        "independent",
        2,
        "EF(p1 & Kbar[0](~p1))",
        "EF(p1 & ~K[0](p1))",
        "unsat",
        [],
    ),
    (
        "indep_local_possible",
        "independent",
        2,
        "EF(p1 & Kbar[0](p1))",
        "EF(p1 & ~K[0](~p1))",
        "sat",
        [],
    ),
    (
        "indep_remote_impossible",
        "independent",
        2,
        "EF(p1 & Kbar[1](p1))",
        "EF(p1 & ~K[1](~p1))",
        "sat",
        [],
    ),
    (
        "timing_without_clock_obs",
        "timing",
        2,
        "EF(p1 & ~p2 & Kbar[1](~p1))",
        "EF(p1 & ~p2 & ~K[1](p1))",
        "sat",
        [],
    ),
    (
        "timing_with_clock_obs",
        "timing",
        2,
        "EF(p1 & ~p2 & Kbar[1](~p1))",
        "EF(p1 & ~p2 & ~K[1](p1))",
        "unsat",
        ["--k-timed-observation"],
    ),
    (
        "weak_zero",
        "zero_delay",
        2,
        "EF Kbar[0](p1)",
        "EF ~K[0](~p1)",
        "sat",
        ["--weakly-monotonic"],
    ),
    ("strict_zero", "zero_delay", 2, "EF Kbar[0](p1)", "EF ~K[0](~p1)", "unsat", []),
    ("zero_depth_possible", "passive", 0, "EF Kbar[0](~p1)", "EF ~K[0](p1)", "sat", []),
    (
        "zero_depth_impossible",
        "passive",
        0,
        "EF Kbar[0](p1)",
        "EF ~K[0](~p1)",
        "unsat",
        [],
    ),
    (
        "sp2sp_component",
        "sp2sp",
        2,
        "EF(p1 & Kbar[1](~p1))",
        "EF(p1 & ~K[1](p1))",
        None,
        [],
    ),
]
INVALID = [
    ("invalid_component", "independent", "EF(Kbar[999](p1))"),
    ("invalid_nested", "independent", "EF(Kbar[0](K[1](p1)))"),
    ("invalid_future", "independent", "EF(Kbar[0](Kbar[1](p1)))"),
]


def solve(smt, timeout=45):
    if Z3:
        p = subprocess.run(
            [Z3, "-in"], input=smt, text=True, capture_output=True, timeout=timeout
        )
        if p.returncode:
            return f"z3error_{p.returncode}"
        return next(
            (
                x.strip()
                for x in p.stdout.splitlines()
                if x.strip() in ("sat", "unsat", "unknown")
            ),
            "nostatus",
        )
    z = ctypes.CDLL(LIB)
    z.Z3_mk_config.restype = ctypes.c_void_p
    z.Z3_mk_context.argtypes = [ctypes.c_void_p]
    z.Z3_mk_context.restype = ctypes.c_void_p
    z.Z3_eval_smtlib2_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    z.Z3_eval_smtlib2_string.restype = ctypes.c_char_p
    z.Z3_del_context.argtypes = [ctypes.c_void_p]
    z.Z3_del_config.argtypes = [ctypes.c_void_p]
    c = z.Z3_mk_config()
    ctx = z.Z3_mk_context(c)
    try:
        return (
            z.Z3_eval_smtlib2_string(ctx, smt.encode()).decode().splitlines()[0].strip()
        )
    finally:
        z.Z3_del_context(ctx)
        z.Z3_del_config(c)


def run(engine, fixture, name, formula, bound, flags):
    with tempfile.TemporaryDirectory(prefix="v44-ecltk-") as t:
        d = Path(t)
        m = d / "model.nta"
        m.write_bytes(fixture.read_bytes())
        (d / "claim.efo").write_text(formula + "\nend\n")
        cmd = [
            str(ROOT / "bin" / f"{engine}-K"),
            *flags,
            str(d / "model"),
            str(d / "claim"),
            str(bound),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        except subprocess.TimeoutExpired:
            return "timeout", ""
        if proc.returncode:
            return "error", ""
        smt = (d / f"model-k{bound}.smt").read_text()
        result = solve(smt)
        out = OUT / engine
        out.mkdir(parents=True, exist_ok=True)
        (out / (name + ".smt2")).write_text(smt)
        return result, smt


records = []
for engine in ("smtreach4tis", "smtreach4tiis"):
    for name, fixture, k, bar, dual, expected, flags in CASES:
        file = (
            (ROOT / "tests" / "sp2sp" / "sp2sp.nta")
            if fixture == "sp2sp"
            else (ROOT / "tests" / "fixtures" / (fixture + ".nta"))
        )
        t0 = time.perf_counter()
        a, sa = run(engine, file, name + "_Kbar", bar, k, flags)
        b, sb = run(engine, file, name + "_dual", dual, k, flags)
        ok = (
            a in ("sat", "unsat")
            and a == b
            and (expected is None or a == expected)
            and "(exists (" in sa
            and "(forall (" in sb
        )
        records.append(
            {
                "engine": engine,
                "case": name,
                "Kbar": a,
                "dual_notKnot": b,
                "expected": expected,
                "pass": ok,
                "elapsed_s": round(time.perf_counter() - t0, 3),
            }
        )
        print(
            ("PASS" if ok else "FAIL")
            + f" {engine}/{name}: Kbar={a}, dual={b}, expected={expected}",
            flush=True,
        )
    for name, fixture, form in INVALID:
        f = ROOT / "tests" / "fixtures" / (fixture + ".nta")
        status, _ = run(engine, f, name, form, 2, [])
        ok = status == "error"
        records.append(
            {
                "engine": engine,
                "case": name,
                "Kbar": status,
                "expected": "error",
                "pass": ok,
            }
        )
        print(("PASS" if ok else "FAIL") + f" {engine}/{name}: {status}", flush=True)
summary = {
    "passes": sum(r["pass"] for r in records),
    "total": len(records),
    "cases": records,
    "semantics": "Same-depth component-indexed epistemic possibility, not full ECTLK or named-agent semantics",
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
print(f"SUMMARY {summary['passes']}/{summary['total']}")
if summary["passes"] != summary["total"]:
    raise SystemExit(1)
