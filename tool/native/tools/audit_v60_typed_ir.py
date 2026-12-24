#!/usr/bin/env python3
"""V60: fresh native C++ SMT -> scoped typed IR -> exact independent history check.

Strong semantic differential evidence for one extracted subterm, NOT end-to-end
formal verification and NOT a verified SMT-LIB parser or SMT solver.
"""

from __future__ import annotations
import argparse, hashlib, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from v60_typed_ir import lower, evaluate, size, count_ops
from audit_v59_smt_semantics import (
    native_dp_tree,
    make_frames,
    check_valuation,
    native_environment,
    history_prefixes,
    observation,
)
from regression_local_recall_v54 import generate, obs_profile, save_progress
from regression_native_quantization_v51 import ENGINES, FORMULAS
from audit_v56_smt_structure import inspect_smt
from audit_v57_dp_emission import audit_branch

PROFILES = [
    ("minimal_flags", "exact"),
    ("minimal_send_age", "exact"),
    ("minimal_send_age", "1/1000000"),
    ("role_status", "exact"),
]
MODES = (
    "constant",
    "quantum-near",
    "guard-off",
    "aligned",
    "stutter",
    "diverge",
    "independent",
)


def fingerprint(paths):
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(str(p.relative_to(ROOT)).encode() + b"\0")
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def audit(samples=7, output=None):
    if samples < 7:
        raise ValueError("need all 7 deterministic modes")
    rng = random.Random(600023)
    cpp = sorted(
        x
        for x in (ROOT / "src").rglob("*")
        if x.suffix in (".cc", ".h", ".hh", ".hpp", ".cpp")
    )
    report = {
        "version": "V60",
        "scope": "native local-recall let term, LF9 k=8; concrete arbitrary local observations",
        "cpp_source_files": len(cpp),
        "cpp_source_fingerprint_sha256": fingerprint(cpp),
        "engine_sha256": {},
        "formulas": 0,
        "cuts": 0,
        "valuations": 0,
        "typed_ir_nodes": 0,
        "compared_cells": 0,
        "compared_bindings": 0,
        "rows": [],
        "proof_boundary": [
            "types assigned by documented symbol naming, not verified C++ typed IR generation",
            "synthetic valuations not constrained by NTA transitions",
            "selected local-history SMT subterms, not complete SMT formulas",
            "no kernel theorem connecting generated SMT with NTA semantics",
        ],
    }
    for e in ENGINES:
        executable = ROOT / "bin" / (e + "-K")
        if not executable.is_file():
            raise RuntimeError("Missing native engine: " + str(executable))
        report["engine_sha256"][e] = hashlib.sha256(executable.read_bytes()).hexdigest()
        for formula in FORMULAS:
            for profile, quantum in PROFILES:
                smt = generate(e, formula, profile, quantum)
                branches = inspect_smt(smt)["branches"]
                if len(branches) != 9:
                    raise AssertionError("expected 9 cuts")
                comps, ages = obs_profile(profile)
                cuts = []
                for depth, branch in enumerate(branches):
                    body = branch["body"]
                    expected = audit_branch(body, profile, quantum, 8, depth)
                    original_tree, raw_hash = native_dp_tree(body)
                    typed = lower(original_tree)
                    if typed.sort != "Bool":
                        raise AssertionError("terminal term not Bool")
                    ops = count_ops(typed)
                    if ops.get("let") != expected["bindings"]:
                        raise AssertionError("unexpected typed let binding count")
                    node_count = size(typed)
                    for idx in range(samples):
                        a, b = make_frames(rng, comps, ages, 8, depth, MODES[idx % 7])
                        env = native_environment(a, b)
                        trace = {}
                        value = evaluate(typed, env, trace)
                        n, truth = check_valuation(
                            original_tree, a, b, comps, ages, quantum, 8, depth
                        )
                        ha = history_prefixes(a, comps, ages, quantum)
                        hb = history_prefixes(b, comps, ages, quantum)
                        if value != (ha[-1] == hb[-1]):
                            raise AssertionError("typed term != independent histories")
                        if n != len(trace):
                            raise AssertionError("different binding count")
                        for i in range(1, 9):
                            key = f"__v54_ch0_{i}"
                            expected_change = observation(
                                a[i], comps, ages, quantum
                            ) != observation(a[i - 1], comps, ages, quantum)
                            if trace.get(key) is not expected_change:
                                raise AssertionError("typed IR change mismatch: " + key)
                        for j in range(1, depth + 1):
                            key = f"__v54_ch1_{j}"
                            expected_change = observation(
                                b[j], comps, ages, quantum
                            ) != observation(b[j - 1], comps, ages, quantum)
                            if trace.get(key) is not expected_change:
                                raise AssertionError("typed IR change mismatch: " + key)
                        for i in range(9):
                            for j in range(depth + 1):
                                key = f"__v54_eq_{i}_{j}"
                                if trace.get(key) is not (ha[i] == hb[j]):
                                    raise AssertionError(
                                        "typed IR cell mismatch: " + key
                                    )
                        if any(type(t) is not bool for t in trace.values()):
                            raise AssertionError("non-Bool DP value")
                        report["compared_cells"] += expected["cells"]
                        report["compared_bindings"] += n
                        report["valuations"] += 1
                    cuts.append(
                        {
                            "cut": depth,
                            "native_term_sha256": raw_hash,
                            "typed_nodes": node_count,
                            "typed_lets": ops.get("let", 0),
                            "valuations": samples,
                            "dp_cells": expected["cells"],
                        }
                    )
                    report["cuts"] += 1
                    report["typed_ir_nodes"] += node_count
                report["rows"].append(
                    {
                        "engine": e,
                        "formula": formula,
                        "profile": profile,
                        "quantum": quantum,
                        "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
                        "cuts": cuts,
                    }
                )
                report["formulas"] += 1
                if output:
                    save_progress(output, report)
                print(
                    "PASS V60",
                    e,
                    profile,
                    quantum,
                    ": 9 typed cuts x",
                    samples,
                    "values",
                    flush=True,
                )
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--samples", type=int, default=7)
    p.add_argument(
        "--out", default=str(ROOT / "validation/v60_typed_ir/typed_native_audit.json")
    )
    a = p.parse_args()
    path = Path(a.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    r = audit(a.samples, path)
    print(
        "PASS V60:",
        r["formulas"],
        "native formulas,",
        r["cuts"],
        "cuts,",
        r["valuations"],
        "valuations,",
        r["compared_cells"],
        "DP cells,",
        r["compared_bindings"],
        "let checks",
        flush=True,
    )


if __name__ == "__main__":
    main()
