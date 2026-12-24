#!/usr/bin/env python3
"""Deterministic native C++/SMT smoke and regression suite for the bounded K fragment.
Mac: uses `z3` CLI from PATH; Linux: optionally the libz3.so.4 C API.
"""

from __future__ import annotations
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "validation" / "runs"
RESULTS.mkdir(parents=True, exist_ok=True)
SOLVER = shutil.which(os.environ.get("Z3_BIN", "z3"))
LIB = "/lib/x86_64-linux-gnu/libz3.so.4"
if not SOLVER and not Path(LIB).exists():
    raise SystemExit("ERROR: z3 not found in PATH (install z3; macOS: brew install z3)")

CASE_LIST = [
    ("passive_knows", "passive", "EF(p1 & K[0](p1))", "sat", []),
    ("passive_not_know", "passive", "EF(p1 & ~K[1](p1))", "sat", []),
    ("ef_legacy", "sync", "EF p1", "sat", []),
    ("ef_legacy_neg", "independent", "EF(p1 & ~p2)", "sat", []),
    ("alice_knows", "independent", "EF(p1 & K[0](p1))", "sat", []),
    ("alice_notknow", "independent", "EF(p1 & ~K[0](p1))", "unsat", []),
    ("bob_does_not_know", "independent", "EF(p1 & ~K[1](p1))", "sat", []),
    ("bob_knows", "independent", "EF(p1 & K[1](p1))", "unsat", []),
    ("initial_knows", "independent", "EF(~p1 & K[1](~p1))", "sat", []),
    ("timed_missing", "timing", "EF(p1 & ~p2 & K[1](p1))", "unsat", []),
    (
        "timed_visible",
        "timing",
        "EF(p1 & ~p2 & K[1](p1))",
        "sat",
        ["--k-timed-observation"],
    ),
    ("timed_counterexample", "timing", "EF(p1 & ~p2 & ~K[1](p1))", "sat", []),
    ("weak_false", "zero_delay", "EF p1", "unsat", []),
    ("weak_true", "zero_delay", "EF p1", "sat", ["--weakly-monotonic"]),
    ("invalid_nested", "independent", "EF(K[0](K[1](p1)))", "error", []),
    ("invalid_agent", "independent", "EF(K[5](p1))", "error", []),
    ("invalid_free", "independent", "EF(K[0](p1))", "error", ["--free-path"]),
    (
        "invalid_action_first",
        "independent",
        "EF(K[0](p1))",
        "error",
        ["--action-first"],
    ),
    ("disjunction", "independent", "EF(p1 & K[0](p1 + ~p1))", "sat", []),
    ("bad_epistemic", "independent", "EF(p1 & K[0](~p1))", "unsat", []),
    ("depth_zero", "passive", "EF(K[0](~p1))", "sat", []),
]


def solve(smt: str, timeout: int = 35) -> str:
    if SOLVER:
        try:
            p = subprocess.run(
                [SOLVER, "-in"],
                input=smt,
                text=True,
                capture_output=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        if p.returncode:
            return f"solver_error({p.returncode})"
        statuses = [
            x.strip()
            for x in p.stdout.splitlines()
            if x.strip() in ("sat", "unsat", "unknown")
        ]
        return statuses[0] if statuses else "missing_status"
    z = ctypes.CDLL(LIB)
    z.Z3_mk_config.restype = ctypes.c_void_p
    z.Z3_mk_context.argtypes = [ctypes.c_void_p]
    z.Z3_mk_context.restype = ctypes.c_void_p
    z.Z3_eval_smtlib2_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    z.Z3_eval_smtlib2_string.restype = ctypes.c_char_p
    z.Z3_del_context.argtypes = [ctypes.c_void_p]
    z.Z3_del_config.argtypes = [ctypes.c_void_p]
    cfg = z.Z3_mk_config()
    ctx = z.Z3_mk_context(cfg)
    try:
        output = z.Z3_eval_smtlib2_string(ctx, smt.encode()).decode().strip()
        return output.splitlines()[0] if output else "missing_status"
    finally:
        z.Z3_del_context(ctx)
        z.Z3_del_config(cfg)


results = []


def run_case(
    engine: str,
    name: str,
    fixture: Path,
    formula: str,
    bound: int,
    flags: list[str],
    expected: str | None,
    extra_assert: str | None = None,
):
    out = RESULTS / engine / name
    out.mkdir(parents=True, exist_ok=True)
    target = out / "model.nta"
    target.write_bytes(fixture.read_bytes())
    (out / "claim.efo").write_text(formula + "\nend\n")
    t0 = time.perf_counter()
    try:
        cmd = [
            str(ROOT / "bin" / f"{engine}-K"),
            *flags,
            str(out / "model"),
            str(out / "claim"),
            str(bound),
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=35)
        code = p.returncode
        logs = p.stdout + "\n" + p.stderr
    except subprocess.TimeoutExpired:
        code = 124
        logs = "generator timeout"
    (out / "generator.log").write_text(logs)
    path = out / f"model-k{bound}.smt"
    got = (
        "error"
        if code
        else (
            "no_smt"
            if not path.exists()
            else solve(
                path.read_text()
                if not extra_assert
                else path.read_text().replace(
                    "(check-sat)", f"(assert {extra_assert})\n(check-sat)"
                )
            )
        )
    )
    elapsed = round(time.perf_counter() - t0, 3)
    passed = (got == expected) if expected else got in ("sat", "unsat")
    rec = {
        "engine": engine,
        "name": name,
        "formula": formula,
        "k": bound,
        "flags": flags,
        "expected": expected,
        "actual": got,
        "passed": passed,
        "time_s": elapsed,
        "sha256_smt": (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        ),
        "extra_assert": extra_assert,
    }
    results.append(rec)
    print(
        ("[PASS] " if passed else "[FAIL] ")
        + f'{engine}/{name}: {got} (expected {expected or "decidable"})',
        flush=True,
    )
    return passed


for engine in ("smtreach4tis", "smtreach4tiis"):
    for name, fixture, formula, expected, flags in CASE_LIST:
        bound = 0 if name == "depth_zero" else 2
        run_case(
            engine,
            name,
            ROOT / "tests" / "fixtures" / (fixture + ".nta"),
            formula,
            bound,
            flags,
            expected,
        )
    # Existing real v42 SPLIT model; synchronous-depth smoke, not a full K_A result.
    model = ROOT / "tests" / "sp2sp" / "sp2sp.nta"
    run_case(engine, "sp2sp_ef", model, "EF p1", 2, [], "sat")
    run_case(engine, "sp2sp_K_component0", model, "EF(p1 & K[0](p1))", 2, [], "sat")
    run_case(
        engine, "sp2sp_notK_component0", model, "EF(p1 & ~K[0](p1))", 2, [], "unsat"
    )
    run_case(
        engine,
        "sp2sp_reset_invariance",
        model,
        "EF p1",
        2,
        [],
        "unsat",
        extra_assert="(> x_0_2_0 0)",
    )
    run_case(
        engine,
        "sp2sp_remote_component1_diagnostic",
        model,
        "EF(p1 & ~K[1](p1))",
        2,
        [],
        None,
    )

summary = {
    "total": len(results),
    "passed": sum(x["passed"] for x in results),
    "failed": sum(not x["passed"] for x in results),
    "solver": SOLVER or LIB,
    "cases": results,
    "interpretation": "Equal-depth bounded knowledge of NTA component, not named protocol actor; no nested K.",
}
(ROOT / "validation" / "V43_RUN_REPORT.json").write_text(
    json.dumps(summary, indent=2, ensure_ascii=False)
)
(ROOT / "validation" / "V43_RUN_SUMMARY.tsv").write_text(
    "engine\tcase\texpected\tactual\tpassed\tseconds\n"
    + "".join(
        f"{r['engine']}\t{r['name']}\t{r['expected']}\t{r['actual']}\t{r['passed']}\t{r['time_s']}\n"
        for r in results
    )
)
print(f'SUMMARY {summary["passed"]}/{summary["total"]} PASS')
if summary["failed"]:
    raise SystemExit(1)
