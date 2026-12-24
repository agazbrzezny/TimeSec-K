#!/usr/bin/env python3
"""Native C++ SMT-BMC v46 regression: branch-aware SSTIS status.

Tests:
  * Synthetic 3-automaton model: K(A,cipher) knows received in GOOD and FAIL,
    but only the local status monitor separates both outcomes epistemically.
  * Actual exported SP2SP: EF status-good vs status-fail under lifetime 7/9.
No full, unbounded K_A property is asserted for the real protocol.
"""

import ctypes, ctypes.util, hashlib, json, re, shutil, subprocess, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "v46_native"
OUT.mkdir(parents=True, exist_ok=True)
Z3BIN = shutil.which("z3")


def solve(smt: str, timeout=14):
    smt = f"(set-option :timeout {timeout*1000})\n" + smt
    if Z3BIN:
        try:
            r = subprocess.run(
                [Z3BIN, "-in"],
                input=smt,
                capture_output=True,
                text=True,
                timeout=timeout + 4,
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        if r.returncode:
            return "z3_error"
        return next(
            (
                line.strip()
                for line in r.stdout.splitlines()
                if line.strip() in {"sat", "unsat", "unknown"}
            ),
            "solver_no_result",
        )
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
        out = z.Z3_eval_smtlib2_string(ctx, smt.encode())
        return (
            next(
                (
                    line.strip()
                    for line in out.decode().splitlines()
                    if line.strip() in {"sat", "unsat", "unknown"}
                ),
                "solver_no_result",
            )
            if out
            else "solver_no_result"
        )
    finally:
        z.Z3_del_context(ctx)
        z.Z3_del_config(cfg)


def model_status_prop(model: Path, component: int, loc: int) -> int:
    # No guessed numeric atom: derive value from the generated monitor's valuation block.
    s = model.read_text()
    blocks = re.findall(
        r"(?ms)^automaton(?:\s+#\d+)?\s*\n(.*?)^end\s+#automaton\s+\d+\s*$", s
    )
    src = blocks[component]
    m = re.search(r"(?ms)^valuation\s*\n(.*?)^end\s*$", src)
    if not m:
        raise ValueError("missing valuation")
    pairs = {
        int(x): int(y) for x, y in re.findall(r"(?m)^\s*(\d+)\s+(\d+)\s*$", m.group(1))
    }
    return pairs[loc]


def run(engine, model: Path, formula: str, k: int, obs: str | None):
    with tempfile.TemporaryDirectory(prefix="tisk-v46-") as tmp:
        t = Path(tmp)
        (t / "network.nta").write_bytes(model.read_bytes())
        (t / "formula.efo").write_text(formula + "\nend\n")
        cmd = [str(ROOT / "bin" / (engine + "-K"))]
        if obs is not None:
            (t / "observer.obs").write_text(obs + "\n")
            cmd += ["--k-agent-map", str(t / "observer.obs")]
        cmd += [str(t / "network"), str(t / "formula"), str(k)]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        except subprocess.TimeoutExpired:
            return "generator_timeout", "", "generation timed out"
        if p.returncode:
            return "generation_error", "", (p.stdout + "\n" + p.stderr)[-1200:]
        f = t / f"network-k{k}.smt"
        if not f.exists():
            return "missing_smt", "", p.stdout[-1200:]
        smt = f.read_text()
        result = solve(smt)
        return result, smt, p.stdout[-700:]


toy = ROOT / "tests/fixtures/sstis_receipt_status_toy.nta"
model7 = ROOT / "tests/sp2sp/sp2sp_sstis_v46.nta"
model9 = ROOT / "tests/sp2sp/sp2sp_sstis_v46_lf9.nta"
report = json.loads((ROOT / "tests/sp2sp/sp2sp_sstis_v46_branches.json").read_text())
p_good = model_status_prop(model7, report["branches"]["2"]["monitor_component"], 1)
p_fail = model_status_prop(model7, report["branches"]["2"]["monitor_component"], 2)
assert p_good != p_fail
cases = [
    ("toy_message_only_ambiguous", toy, "EF(p2 & Kbar[A](~p2))", 2, "sat", "A: 1"),
    ("toy_status_disambiguates", toy, "EF(p2 & Kbar[A](~p2))", 2, "unsat", "A: 1 2"),
    ("toy_message_only_not_know", toy, "EF(p2 & K[A](p2))", 2, "unsat", "A: 1"),
    ("toy_status_knows", toy, "EF(p2 & K[A](p2))", 2, "sat", "A: 1 2"),
    ("sp2sp_lf7_good_unreachable", model7, f"EF(p{p_good})", 8, "unsat", None),
    ("sp2sp_lf7_fail_reachable", model7, f"EF(p{p_fail})", 8, "sat", None),
    ("sp2sp_lf9_good_reachable", model9, f"EF(p{p_good})", 8, "sat", None),
    ("sp2sp_lf9_fail_reachable", model9, f"EF(p{p_fail})", 8, "sat", None),
]
rows = []
for engine in ("smtreach4tis", "smtreach4tiis"):
    for name, model, formula, k, expected, obs in cases:
        start = time.perf_counter()
        got, smt, log = run(engine, model, formula, k, obs)
        rec = {
            "engine": engine,
            "case": name,
            "formula": formula,
            "expected": expected,
            "actual": got,
            "pass": got == expected,
            "sec": round(time.perf_counter() - start, 3),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest() if smt else None,
        }
        rows.append(rec)
        print(
            ("PASS" if rec["pass"] else "FAIL")
            + f" {engine} {name}: {got}, expected {expected}",
            flush=True,
        )
        (OUT / f"{engine}_{name}.log").write_text(
            json.dumps(rec, indent=2) + "\n" + log
        )
        if smt and name in (
            "toy_message_only_ambiguous",
            "toy_status_disambiguates",
            "sp2sp_lf7_good_unreachable",
            "sp2sp_lf9_good_reachable",
        ):
            (OUT / f"{engine}_{name}.smt2").write_text(smt)
summary = {
    "passed": sum(r["pass"] for r in rows),
    "total": len(rows),
    "cases": rows,
    "scope": "Native bounded EF and Kbar/K on toy; on actual SP2SP native bounded EF reachability for monitors only. No claim of complete agent-level epistemic verification on SP2SP.",
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print("SUMMARY", summary["passed"], "/", summary["total"])
if summary["passed"] != summary["total"]:
    raise SystemExit(1)
