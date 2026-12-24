#!/usr/bin/env python3
"""V59: differential semantic audit of ACTUAL native C++-emitted local-recall SMT lets.

Concrete valuations are substituted into the exact native let term (not a
reimplemented recurrence). We compare every emitted DP cell to an independent
compressed-history interpretation of the observer map. Synthetic assignments
need not satisfy NTA transition constraints: this checks the pure observation/DP
subformula over a larger input domain. This is neither a Lean refinement proof
nor a general SMT evaluator, and cannot certify the entire generated formula.
"""

from __future__ import annotations
import argparse
from fractions import Fraction
from math import floor
import hashlib
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from regression_local_recall_v54 import generate, obs_profile, save_progress
from regression_native_quantization_v51 import ENGINES, FORMULAS
from audit_v56_smt_structure import inspect_smt, end_expr
from audit_v57_dp_emission import audit_branch

# Only the operators used in the native local-history DP are intentionally
# supported. Unknown operators, symbols, and ill-typed terms fail closed.
TOKEN = re.compile(r"\(|\)|[^\s()]+")
NATIVE_LET = re.compile(r"\(let \(\(__v54_ch0_1\s")
DP_NAME = re.compile(r"__v54_(?:eq_\d+_\d+|ch[01]_\d+)")
NUMERIC = re.compile(r"-?(?:\d+(?:\.\d*)?|\.\d+)")


def parse(source):
    tokens = TOKEN.findall(source)

    def step(pos):
        if pos >= len(tokens):
            raise ValueError("truncated term")
        tok = tokens[pos]
        if tok == ")":
            raise ValueError("unexpected )")
        if tok != "(":
            return tok, pos + 1
        out = []
        pos += 1
        while True:
            if pos >= len(tokens):
                raise ValueError("missing )")
            if tokens[pos] == ")":
                return out, pos + 1
            item, pos = step(pos)
            out.append(item)

    val, pos = step(0)
    if pos != len(tokens):
        raise ValueError("trailing tokens")
    return val


def _is_numeric(x):
    return type(x) in (int, Fraction)


def evaluate(tree, env, trace=None):
    if isinstance(tree, str):
        if tree == "true":
            return True
        if tree == "false":
            return False
        if NUMERIC.fullmatch(tree):
            return Fraction(tree)
        if tree not in env:
            raise ValueError("unbound SMT symbol " + tree)
        return env[tree]
    if not isinstance(tree, list) or not tree or not isinstance(tree[0], str):
        raise ValueError("unsupported SMT expression")
    op = tree[0]
    args = tree[1:]
    if op == "let":
        if len(args) != 2 or not isinstance(args[0], list) or len(args[0]) != 1:
            raise ValueError("expected one sequential let binding")
        b = args[0][0]
        if not isinstance(b, list) or len(b) != 2 or not isinstance(b[0], str):
            raise ValueError("malformed let binding")
        name = b[0]
        if not DP_NAME.fullmatch(name) or name in env:
            raise ValueError("invalid or duplicate DP let " + name)
        value = evaluate(b[1], env, trace)
        if type(value) != bool:
            raise ValueError("non-Boolean DP let " + name)
        if trace is not None:
            if name in trace:
                raise ValueError("duplicate trace entry " + name)
            trace[name] = value
        # Sequential bindings: the body sees the just-bound name; the value
        # expression itself never sees it.
        env[name] = value
        try:
            return evaluate(args[1], env, trace)
        finally:
            del env[name]
    if op == "not":
        if len(args) != 1:
            raise ValueError("not arity")
        a = evaluate(args[0], env, trace)
        if type(a) != bool:
            raise ValueError("not sort")
        return not a
    if op in ("and", "or", "=>"):
        if op == "=>" and len(args) != 2:
            raise ValueError("implies arity")
        vals = [evaluate(a, env, trace) for a in args]
        if any(type(x) != bool for x in vals):
            raise ValueError("Boolean connective sort")
        if op == "and":
            return all(vals)
        if op == "or":
            return any(vals)
        return not vals[0] or vals[1]
    if op == "=":
        if len(args) < 2:
            raise ValueError("equality arity")
        vals = [evaluate(a, env, trace) for a in args]
        if any(type(x) == bool for x in vals) and not all(
            type(x) == bool for x in vals
        ):
            raise ValueError("mixed Boolean/numeric equality")
        return all(x == vals[0] for x in vals[1:])
    if op == "/":
        if len(args) != 2:
            raise ValueError("division arity")
        aa, bb = (evaluate(a, env, trace) for a in args)
        if not _is_numeric(aa) or not _is_numeric(bb) or bb == 0:
            raise ValueError("arithmetic sort/division zero")
        return Fraction(aa) / Fraction(bb)
    if op == "to_int":
        if len(args) != 1:
            raise ValueError("to_int arity")
        value = evaluate(args[0], env, trace)
        if not _is_numeric(value):
            raise ValueError("to_int sort")
        return floor(value)
    raise ValueError("unsupported SMT operator " + op)


def native_dp_tree(body):
    m = NATIVE_LET.search(body)
    if not m:
        raise ValueError("missing native V54 DP let term")
    term = body[m.start() : end_expr(body, m.start())]
    return parse(term), hashlib.sha256(term.encode()).hexdigest()


def frame_copy(s):
    return {"w": dict(s["w"]), "x": dict(s["x"])}


def initial(rng, comps, ages):
    vals = {c: rng.choice([0, 0, 0, 1, 1, 2]) for c in comps}
    # Make event monitors more likely to exercise the conditional age guard.
    for mon, clk in ages:
        vals[mon] = rng.choice([0, 1, 1, 1])
    clocks = {
        clk: rng.choice(
            [
                Fraction(0),
                Fraction(1, 2),
                Fraction(9),
                Fraction(90000001, 10000000),
                Fraction(10),
            ]
        )
        for _, clk in ages
    }
    return {"w": vals, "x": clocks}


def mutate(rng, s, comps, ages):
    t = frame_copy(s)
    k = rng.randrange(6)
    if k == 0 and comps:
        c = rng.choice(comps)
        t["w"][c] = (t["w"][c] + rng.choice([1, 2])) % 3
    elif k in (1, 2) and ages:
        mon, clk = rng.choice(ages)
        t["w"][mon] = 1
        t["x"][clk] = rng.choice(
            [
                Fraction(9),
                Fraction(9) + Fraction(1, 1000001),
                Fraction(9) + Fraction(1, 2000000),
                Fraction(10),
            ]
        )
    elif k == 3 and ages:
        mon, clk = rng.choice(ages)
        # Invisible age can change freely if the monitor flag is absent.
        t["w"][mon] = 0
        t["x"][clk] += Fraction(rng.randint(1, 10), 3)
    elif k == 4:
        for c in rng.sample(comps, min(len(comps), max(1, len(comps) // 4))):
            t["w"][c] = rng.choice([0, 1, 2])
    return t


def make_frames(rng, comps, ages, main_depth, alt_depth, mode):
    a = [initial(rng, comps, ages)]
    for _ in range(main_depth):
        a.append(mutate(rng, a[-1], comps, ages))
    if mode in ("constant", "quantum-near", "guard-off"):
        a = [frame_copy(a[0]) for _ in range(main_depth + 1)]
        if ages:
            mon, clk = ages[0]
            for s in a:
                s["w"][mon] = 0 if mode == "guard-off" else 1
                s["x"][clk] = Fraction(9)
    if mode == "independent":
        b = [initial(rng, comps, ages)]
    elif mode == "diverge":
        b = [frame_copy(a[0])]
        if comps:
            b[0]["w"][comps[0]] = (b[0]["w"][comps[0]] + 1) % 3
    else:
        b = [frame_copy(a[0])]
    if mode in ("constant", "quantum-near", "guard-off"):
        b = [frame_copy(b[0]) for _ in range(alt_depth + 1)]
        if ages:
            mon, clk = ages[0]
            for s in b:
                s["w"][mon] = 0 if mode == "guard-off" else 1
                s["x"][clk] = Fraction(9) + Fraction(1, 1000001)
    else:
        for j in range(1, alt_depth + 1):
            if mode == "aligned" and j < len(a):
                b.append(frame_copy(a[j]))
            elif mode == "stutter" and j % 2 == 0:
                b.append(frame_copy(b[-1]))
            else:
                b.append(mutate(rng, b[-1], comps, ages))
    return a, b


def observation(s, comps, ages, quantum):
    vals = tuple(s["w"][c] for c in comps)
    for mon, clk in ages:
        age = s["x"][clk]
        # Guarded event-age comparison: no event -> clock not observed.
        vals += (
            (floor(age / Fraction(1, 1000000)) if quantum == "1/1000000" else age,)
            if s["w"][mon] == 1
            else (None,)
        )
    return vals


def history_prefixes(frames, comps, ages, quantum):
    h = []
    out = []
    for s in frames:
        o = observation(s, comps, ages, quantum)
        if not h or h[-1] != o:
            h.append(o)
        out.append(tuple(h))
    return out


def native_environment(a, b):
    env = {}
    for path, frames in ((0, a), (1, b)):
        for idx, s in enumerate(frames):
            for c, v in s["w"].items():
                env[f"w_{path}_{idx}_{c}"] = v
            for clk, v in s["x"].items():
                env[f"x_{path}_{idx}_{clk}"] = v
    return env


def check_valuation(tree, a, b, comps, ages, quantum, main_depth, alt_depth):
    ha = history_prefixes(a, comps, ages, quantum)
    hb = history_prefixes(b, comps, ages, quantum)
    trace = {}
    terminal = evaluate(tree, native_environment(a, b), trace)
    expected_names = set()
    for i in range(1, main_depth + 1):
        name = f"__v54_ch0_{i}"
        expected_names.add(name)
        want = observation(a[i], comps, ages, quantum) != observation(
            a[i - 1], comps, ages, quantum
        )
        if trace.get(name) != want:
            raise AssertionError(f"{name}: SMT={trace.get(name)}, independent={want}")
    for j in range(1, alt_depth + 1):
        name = f"__v54_ch1_{j}"
        expected_names.add(name)
        want = observation(b[j], comps, ages, quantum) != observation(
            b[j - 1], comps, ages, quantum
        )
        if trace.get(name) != want:
            raise AssertionError(f"{name}: SMT={trace.get(name)}, independent={want}")
    for i in range(main_depth + 1):
        for j in range(alt_depth + 1):
            name = f"__v54_eq_{i}_{j}"
            expected_names.add(name)
            want = ha[i] == hb[j]
            if trace.get(name) != want:
                raise AssertionError(
                    f"{name}: SMT={trace.get(name)}, independent={want}"
                )
    if set(trace) != expected_names:
        raise AssertionError("native let binding set differs from audited DP cells")
    if terminal != (ha[-1] == hb[-1]):
        raise AssertionError(
            "native terminal does not equal independent history equality"
        )
    return len(trace), sum(
        1 for k, v in trace.items() if k.startswith("__v54_eq_") and v
    )


def audit(engines=None, formulas=None, profiles=None, per_branch=18, output=None):
    engines = engines or ENGINES
    formulas = formulas or FORMULAS
    profiles = profiles or [
        ("minimal_flags", "exact"),
        ("minimal_send_age", "exact"),
        ("minimal_send_age", "1/1000000"),
        ("role_status", "exact"),
    ]
    rng = random.Random(590327)
    modes = (
        "constant",
        "quantum-near",
        "guard-off",
        "aligned",
        "stutter",
        "diverge",
        "independent",
    )
    result = {
        "version": "V59",
        "scope": "synthetic concrete valuations of extracted native SMT local-recall let terms, LF9 k=8",
        "native_formulas": 0,
        "cuts": 0,
        "evaluations": 0,
        "checked_bindings": 0,
        "dp_cell_comparisons": 0,
        "true_dp_cells": 0,
        "rows": [],
        "limitations": [
            "synthetic valuation checks do not establish C++→SMT semantic refinement",
            "concrete valuations need not satisfy source NTA transition relation",
            "no new Lean theorem or complete ECTLK model checker proof",
            "not a general-purpose SMT-LIB interpreter",
        ],
    }
    for engine in engines:
        for f in formulas:
            for profile, quantum in profiles:
                smt = generate(engine, f, profile, quantum)
                branches = inspect_smt(smt)["branches"]
                comps, ages = obs_profile(profile)
                cuts = []
                for depth, branch in enumerate(branches):
                    # Independently validate that the native program's binding
                    # structure matches the intended recurrence before testing.
                    check = audit_branch(branch["body"], profile, quantum, 8, depth)
                    tree, h = native_dp_tree(branch["body"])
                    count = 0
                    true_cells = 0
                    for n in range(per_branch):
                        mode = modes[n % len(modes)]
                        a, b = make_frames(rng, comps, ages, 8, depth, mode)
                        bindings, truth = check_valuation(
                            tree, a, b, comps, ages, quantum, 8, depth
                        )
                        if bindings != check["bindings"]:
                            raise AssertionError("unexpected number of native bindings")
                        result["checked_bindings"] += bindings
                        result["dp_cell_comparisons"] += check["cells"]
                        result["evaluations"] += 1
                        count += 1
                        true_cells += truth
                    result["true_dp_cells"] += true_cells
                    cuts.append(
                        {
                            "cut": depth,
                            "term_sha256": h,
                            "concrete_valuations": count,
                            "dp_cells": check["cells"],
                            "bindings": check["bindings"],
                            "true_dp_cells": true_cells,
                        }
                    )
                    result["cuts"] += 1
                result["rows"].append(
                    {
                        "engine": engine,
                        "formula": f,
                        "profile": profile,
                        "quantum": quantum,
                        "native_smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
                        "cuts": cuts,
                    }
                )
                result["native_formulas"] += 1
                if output:
                    save_progress(output, result)
                print(
                    f"PASS V59 {engine} {profile} {quantum}: {len(cuts)} cuts x {per_branch} valuations",
                    flush=True,
                )
    if result["native_formulas"] != len(engines) * len(formulas) * len(profiles):
        raise AssertionError("case count")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--samples", type=int, default=18)
    p.add_argument(
        "--out",
        default=str(ROOT / "validation/v59_smt_semantics/native_semantic_audit.json"),
    )
    a = p.parse_args()
    if a.samples < 7:
        raise SystemExit("--samples requires >=7 to cover all targeted modes")
    path = Path(a.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    r = audit(per_branch=a.samples, output=path)
    print(
        "PASS V59 semantic differential:",
        r["native_formulas"],
        "native formulas,",
        r["cuts"],
        "cuts,",
        r["evaluations"],
        "concrete valuations,",
        r["dp_cell_comparisons"],
        "DP cell comparisons,",
        r["checked_bindings"],
        "SMT let bindings",
        flush=True,
    )


if __name__ == "__main__":
    main()
