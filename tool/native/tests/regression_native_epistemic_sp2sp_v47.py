#!/usr/bin/env python3
"""v47: repeatable *native C++* SP2SP branch-epistemic checks.

Fixed primary cut k=8 (--only-last), alternative 0..k. Current A observers
are intentionally incomplete (message states, optionally local outcome).
SAT gives a counterpair for this declared observation, *not an attack*.
The script extracts a fixed-depth-8 quantifier-free witness from one SAT
formula and checks its two paths independently on the exported NTA network.
"""

from pathlib import Path
from fractions import Fraction
import json, subprocess, time, hashlib, sys, ctypes, ctypes.util, re, shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation/v47_sp2sp"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "tools"))
from fixed_cut_witness_v47 import make_pair

sys.path.insert(0, str(ROOT / "tests"))
from regression_sstis_v46 import Product


def z3_solve(smt, timeout=12000):
    smt = smt.replace("(check-sat)", f"(set-option :timeout {timeout})\n(check-sat)", 1)
    z3exe = shutil.which("z3")
    if z3exe:
        p = subprocess.run(
            [z3exe, "-in"],
            input=smt,
            text=True,
            capture_output=True,
            timeout=timeout / 1000 + 6,
        )
        if p.returncode:
            raise RuntimeError("Z3 command failed: " + p.stderr[-2000:])
        output = p.stdout
    else:
        lib = ctypes.util.find_library("z3") or "/lib/x86_64-linux-gnu/libz3.so.4"
        z = ctypes.CDLL(lib)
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
            data = z.Z3_eval_smtlib2_string(ctx, smt.encode())
            output = data.decode() if data else ""
        finally:
            z.Z3_del_context(ctx)
            z.Z3_del_config(cfg)
    m = re.search(r"(?m)^(sat|unsat|unknown)\s*$", output)
    return m.group(1) if m else "no_result", output


def solve_case(engine, case, lf, formula, obs, timed, expect):
    d = OUT / (f"{engine}_{case}_{obs}" + ("_timed" if timed else ""))
    d.mkdir(exist_ok=True)
    model = (
        ROOT
        / "tests/sp2sp"
        / ("sp2sp_sstis_v46_lf9.nta" if lf == 9 else "sp2sp_sstis_v46.nta")
    )
    profile = (
        ROOT
        / "tests/sp2sp"
        / (
            "sp2sp_sstis_v46_lf9_message_only.obs"
            if obs == "message"
            else "sp2sp_sstis_v46_lf9.obs"
        )
    )
    (d / "network.nta").write_bytes(model.read_bytes())
    (d / "obs.map").write_bytes(profile.read_bytes())
    (d / "query.efo").write_text(formula + "\nend\n")
    cmd = [
        str(ROOT / "bin" / (engine + "-K")),
        "--only-last",
        "--k-agent-map",
        str(d / "obs.map"),
    ]
    if timed:
        cmd += ["--k-timed-observation"]
    cmd.extend([str(d / "network"), str(d / "query"), "8"])
    started = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    (d / "generator.log").write_text(p.stdout + "\n" + p.stderr)
    if p.returncode:
        raise RuntimeError(f"Native generator {engine} failed: {p.stderr[-1000:]}")
    s = (d / "network-k8.smt").read_text()
    got, answer = z3_solve(s)
    (d / "solver.log").write_text(answer)
    passed = got == expect
    r = {
        "engine": engine,
        "case": case,
        "LF": lf,
        "observer": obs,
        "timed": timed,
        "formula": formula,
        "primary_cut": 8,
        "alternative_depths": "0..8",
        "expected": expect,
        "actual": got,
        "pass": passed,
        "elapsed_s": round(time.perf_counter() - started, 3),
        "sha256_smt": hashlib.sha256(s.encode()).hexdigest(),
    }
    print(
        ("PASS" if passed else "FAIL"),
        engine,
        case,
        obs,
        ("timed" if timed else "untimed"),
        got,
        "expected",
        expect,
        flush=True,
    )
    if not passed:
        raise AssertionError(json.dumps(r))
    return r, d, s


def main():
    cases = []
    for engine in ["smtreach4tis", "smtreach4tiis"]:
        for obs in ["message", "status"]:
            cases.append(
                (
                    engine,
                    "lf9_fail_alt_good",
                    9,
                    "EF(p62 & Kbar[A](p61))",
                    obs,
                    False,
                    "sat" if obs == "message" else "unsat",
                )
            )
            cases.append(
                (
                    engine,
                    "lf9_good_alt_fail",
                    9,
                    "EF(p61 & Kbar[A](p62))",
                    obs,
                    False,
                    "sat" if obs == "message" else "unsat",
                )
            )
            cases.append(
                (
                    engine,
                    "lf7_fail_alt_good",
                    7,
                    "EF(p62 & Kbar[A](p61))",
                    obs,
                    False,
                    "unsat",
                )
            )
            cases.append(
                (
                    engine,
                    "lf9_fail_alt_good",
                    9,
                    "EF(p62 & Kbar[A](p61))",
                    obs,
                    True,
                    "sat" if obs == "message" else "unsat",
                )
            )
    results = []
    qfs = []
    for case in cases:
        rec, d, smt = solve_case(*case)
        results.append(rec)
        if (
            rec["case"] == "lf9_fail_alt_good"
            and rec["observer"] == "message"
            and not rec["timed"]
        ):
            qf, info = make_pair(smt, rec["formula"], 8)
            (d / "fixed_alt8_qf.smt2").write_text(qf)
            qf_result, model = z3_solve(qf)
            (d / "fixed_alt8_witness.txt").write_text(model)
            assert qf_result == "sat", f"Native witness extraction failed ({qf_result})"
            assert "(w_0_8_24 2)" in model and "(w_1_8_24 1)" in model
            qfs.append(
                {
                    "engine": rec["engine"],
                    "cut": 8,
                    "alt_cut": 8,
                    "result": qf_result,
                    "witness_model_hash": hashlib.sha256(model.encode()).hexdigest(),
                    "qf_formula_hash": hashlib.sha256(qf.encode()).hexdigest(),
                    "info": info,
                }
            )
    # Independent (non-SMT) replay of the witness from the native TIS engine,
    # with timestamp fractions, on the actual transformed NTA network.
    model = (ROOT / "tests/sp2sp/sp2sp_sstis_v46_lf9.nta").read_text()
    sequences = [
        {
            "name": "FAIL",
            "events": [7, 1, 8, 14],
            "times": ["1/2", "7/2", "13/2", "23/2"],
            "expected_exec_loc": 7,
            "expected_mon": 2,
        },
        {
            "name": "GOOD",
            "events": [7, 1, 8, 13],
            "times": ["1/2", "7/2", "9/2", "19/2"],
            "expected_exec_loc": 4,
            "expected_mon": 1,
        },
    ]
    snapshots = []
    for seq in sequences:
        product = Product(model)
        for label, tm in zip(seq["events"], seq["times"]):
            if not product.step(label, Fraction(tm)):
                raise AssertionError(f"Independent replay rejected {seq}")
        assert (
            product.states[0] == seq["expected_exec_loc"]
            and product.states[24] == seq["expected_mon"]
        )
        snapshots.append(
            {
                "name": seq["name"],
                "events": seq["events"],
                "times": seq["times"],
                "component0": product.states[0],
                "monitor24": product.states[24],
                "A_message_states": product.states[2:10],
            }
        )
    assert snapshots[0]["A_message_states"] == snapshots[1]["A_message_states"]
    assert snapshots[0]["monitor24"] != snapshots[1]["monitor24"]
    (OUT / "replay_witness.json").write_text(json.dumps(snapshots, indent=2))
    report = {
        "passed": sum(r["pass"] for r in results),
        "total": len(results),
        "cases": results,
        "fixed_pair_witnesses": qfs,
        "replay_pass": True,
        "notes": {
            "primary": "All main paths are at exactly k=8 native transitions; alternatives may have lengths 0..8",
            "profile": "Agent A projection of message states alone vs message and local status; neither is a complete protocol-agent observer",
            "LF": "LF=9 is a controlled exported-NTA guard mutation, not a recompiled Alice-Bob scenario",
            "qualification": "Results demonstrate observation-policy sensitivity, not protocol insecurity. Some general K formulas remain solver-unknown.",
        },
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2))
    print(
        "SUMMARY",
        report["passed"],
        "/",
        report["total"],
        "QF",
        len(qfs),
        "independent replay PASS",
        flush=True,
    )
    if report["passed"] != report["total"] or len(qfs) != 2:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
