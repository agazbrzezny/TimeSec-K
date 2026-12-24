#!/usr/bin/env python3
"""V45 native ECTLK fragment: explicit named-agent endpoint projections.
Every expected result for the synthetic forced-action fixture is independent
of variable names in SMT, and was checked manually by exhaustive reachability.
This suite is NOT proof of protocol-level ECTLK fidelity for SP2SP.
"""

from __future__ import annotations
import ctypes, hashlib, json, shutil, subprocess, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "v45_agent"
OUT.mkdir(parents=True, exist_ok=True)
Z3 = shutil.which("z3")
LIB = "/lib/x86_64-linux-gnu/libz3.so.4"
FORCED = """network

automaton
location 0
end
valuation
end
end

automaton
location 0
end
location 1
end
transition 0 1 1
end
valuation
1 1
end
end
end
"""
INDEP = ROOT / "tests" / "fixtures" / "independent.nta"
SP2SP = ROOT / "tests" / "sp2sp" / "sp2sp.nta"
CASES = [
    (
        "forced_agent_hidden_shorter",
        FORCED,
        "A: 0",
        2,
        "EF(p1 & Kbar[A](~p1))",
        "sat",
        [],
    ),
    (
        "forced_component_equal_depth",
        FORCED,
        "A: 0",
        2,
        "EF(p1 & Kbar[0](~p1))",
        "unsat",
        [],
    ),
    ("forced_agent_negativeK", FORCED, "A: 0", 2, "EF(p1 & ~K[A](p1))", "sat", []),
    (
        "forced_agent_K_counterexample",
        FORCED,
        "A: 0",
        2,
        "EF(p1 & K[A](p1))",
        "unsat",
        [],
    ),
    (
        "forced_agent_self_possible",
        FORCED,
        "A: 0",
        2,
        "EF(p1 & Kbar[A](p1))",
        "sat",
        [],
    ),
    ("forced_full_observer_K", FORCED, "A: 0 1", 2, "EF(p1 & K[A](p1))", "sat", []),
    (
        "forced_full_observer_no_poss",
        FORCED,
        "A: 0 1",
        2,
        "EF(p1 & Kbar[A](~p1))",
        "unsat",
        [],
    ),
    ("indep_A_no_remote", INDEP, "A: 0\nB: 1", 2, "EF(p1 & Kbar[B](~p1))", "sat", []),
    ("indep_A_own_fact", INDEP, "A: 0\nB: 1", 2, "EF(p1 & Kbar[A](~p1))", "unsat", []),
    ("indep_join_all_K", INDEP, "A: 0 1", 2, "EF(p1 & K[A](p1))", "sat", []),
    (
        "forced_agent_timed",
        FORCED,
        "A: 0",
        2,
        "EF(p1 & Kbar[A](~p1))",
        "sat",
        ["--k-timed-observation"],
    ),
    (
        "forced_weak_time",
        FORCED,
        "A: 0",
        2,
        "EF(p1 & Kbar[A](~p1))",
        "sat",
        ["--weakly-monotonic"],
    ),
    ("forced_zero_bound", FORCED, "A: 0", 0, "EF(Kbar[A](~p1))", "sat", []),
    ("error_missing_map", FORCED, None, 2, "EF(p1 & Kbar[A](~p1))", "error", []),
    ("error_unknown_agent", FORCED, "A: 0", 2, "EF(p1 & Kbar[B](~p1))", "error", []),
    ("error_out_of_range", FORCED, "A: 2", 2, "EF(p1 & Kbar[A](~p1))", "error", []),
    (
        "error_duplicate_component",
        FORCED,
        "A: 0 0",
        2,
        "EF(p1 & Kbar[A](~p1))",
        "error",
        [],
    ),
    (
        "error_duplicate_agent",
        FORCED,
        "A: 0\nA: 1",
        2,
        "EF(p1 & Kbar[A](~p1))",
        "error",
        [],
    ),
    ("error_empty_agent", FORCED, "A: ", 2, "EF(p1 & Kbar[A](~p1))", "error", []),
    ("error_invalid_syntax", FORCED, "A: 0", 2, "EF(p1 & Kbar[AA](~p1))", "error", []),
    ("error_nested", FORCED, "A: 0", 2, "EF(p1 & Kbar[A](K[A](p1)))", "error", []),
    (
        "sp2sp_source_agent_projection",
        SP2SP,
        (ROOT / "tests/sp2sp/sp2sp_agents_generated.obs").read_text(),
        2,
        "EF(p1 & Kbar[A](p1))",
        "sat",
        [],
    ),
]


def solve(smt: str, timeout=35):
    if Z3:
        try:
            p = subprocess.run(
                [Z3, "-in"], input=smt, capture_output=True, text=True, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        if p.returncode:
            return "z3_error"
        return next(
            (
                s.strip()
                for s in p.stdout.splitlines()
                if s.strip() in {"sat", "unsat", "unknown"}
            ),
            "solver_no_result",
        )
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
        out = z.Z3_eval_smtlib2_string(ctx, smt.encode()).decode().strip()
        return out.splitlines()[0] if out else "solver_no_result"
    finally:
        z.Z3_del_context(ctx)
        z.Z3_del_config(cfg)


results = []
for engine in ["smtreach4tis", "smtreach4tiis"]:
    for name, fixture, obs, bound, formula, expect, flags in CASES:
        start = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="tisk-v45-") as tmp:
            d = Path(tmp)
            (d / "model.nta").write_text(
                fixture if isinstance(fixture, str) else fixture.read_text()
            )
            (d / "query.efo").write_text(formula + "\nend\n")
            cmd = [str(ROOT / "bin" / f"{engine}-K")]
            if obs is not None:
                (d / "agents.obs").write_text(obs + "\n")
                cmd += ["--k-agent-map", str(d / "agents.obs")]
            cmd += flags + [str(d / "model"), str(d / "query"), str(bound)]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            except subprocess.TimeoutExpired:
                p = None
            if p is None:
                got = "timeout"
                smt = ""
                err = "generator timeout"
            elif p.returncode:
                got = "error"
                smt = ""
                err = p.stderr
            else:
                path = d / f"model-k{bound}.smt"
                smt = path.read_text() if path.exists() else ""
                got = solve(smt) if smt else "missing_smt"
                err = p.stderr
            (OUT / f"{engine}_{name}.log").write_text(
                f"formula={formula}\nresult={got}\n" + err[-1600:]
            )
            if smt and name in {
                "forced_agent_hidden_shorter",
                "forced_component_equal_depth",
                "sp2sp_source_agent_projection",
            }:
                (OUT / f"{engine}_{name}.smt2").write_text(smt)
            passed = got == expect
            results.append(
                {
                    "engine": engine,
                    "case": name,
                    "expected": expect,
                    "actual": got,
                    "pass": passed,
                    "wall_s": round(time.perf_counter() - start, 3),
                    "sha256_smt": (
                        hashlib.sha256(smt.encode()).hexdigest() if smt else None
                    ),
                }
            )
            print(
                ("PASS" if passed else "FAIL")
                + f" {engine}/{name}: {got} (expected {expect})",
                flush=True,
            )
summary = {
    "passed": sum(x["pass"] for x in results),
    "total": len(results),
    "cases": results,
    "caution": "Agent maps on SP2SP include message-acquisition automata only; not complete protocol-agent local state.",
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
print(f'SUMMARY {summary["passed"]}/{summary["total"]}')
if summary["passed"] != summary["total"]:
    raise SystemExit(1)
