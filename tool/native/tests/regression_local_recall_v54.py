#!/usr/bin/env python3
"""V54 bounded local-recall audit: stutter-reduced sampled observations.

Native SAT/UNSAT probes on both ORIGINAL C++ TIS/TIIS generators + Z3,
independent finite-trace oracle, selected QF witnesses. No Lean theorem or
full ECTLK completeness claim. The local observation map is declarative.
"""

from __future__ import annotations
import argparse
from fractions import Fraction
import hashlib, itertools, json, os, random, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from regression_native_epistemic_sp2sp_v47 import z3_solve
from regression_native_quantization_v51 import ENGINES, FORMULAS, read_value, read_num
from fixed_cut_witness_v47 import make_pair

MODEL = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
OUT = ROOT / "validation/v54_local_recall"
CORE = (
    ("minimal_flags", "exact", "sat"),
    ("minimal_send_age", "exact", "unsat"),
    ("minimal_send_age", "1/1000000", "sat"),
    ("role_status", "exact", "unsat"),
)
EXTRA = (("role_ages", "exact", "unsat"), ("role_ages", "1/1000000", None))


def solve_with_retry(smt, first_ms, retry_ms):
    """Keep a genuine Z3 outcome distinct from a wall-clock timeout.

    The exact same SMT text is sent again on retry. No timeout or 'unknown'
    answer may be reported as SAT, UNSAT, or a passing regression.
    """
    budgets = [first_ms]
    if retry_ms > first_ms:
        budgets.append(retry_ms)
    attempts = []
    for budget in budgets:
        started = time.monotonic()
        try:
            status, output = z3_solve(smt, budget)
        except subprocess.TimeoutExpired as exc:
            status = "timeout"
            output = (
                f"Z3 subprocess exceeded its wall-clock limit "
                f"({budget / 1000 + 6:.0f} s): {exc}"
            )
        elapsed = round(time.monotonic() - started, 3)
        attempts.append({"budget_ms": budget, "status": status, "elapsed_s": elapsed})
        if status in ("sat", "unsat"):
            return status, output, attempts
        if status not in ("unknown", "timeout", "no_result"):
            return status, output, attempts
    return status, output, attempts


def save_progress(path, payload):
    """Write a parseable checkpoint after each case, even if a later solve stalls."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def compressed(items):
    result = []
    for x in items:
        if not result or result[-1] != x:
            result.append(x)
    return result


def dp_equal(a, b):
    # An independently written finite-language recursion, not extracted from C++.
    aa = [i == 0 or a[i] != a[i - 1] for i in range(len(a))]
    bb = [j == 0 or b[j] != b[j - 1] for j in range(len(b))]
    mat = [[False] * len(b) for _ in a]
    for i in range(len(a)):
        for j in range(len(b)):
            if i == j == 0:
                mat[i][j] = a[0] == b[0]
                continue
            mat[i][j] = (
                (i > 0 and not aa[i] and mat[i - 1][j])
                or (j > 0 and not bb[j] and mat[i][j - 1])
                or (
                    i > 0
                    and j > 0
                    and aa[i]
                    and bb[j]
                    and a[i] == b[j]
                    and mat[i - 1][j - 1]
                )
            )
    return mat[-1][-1]


def oracle():
    # All pairs over three possible local valuations, lengths one through four.
    traces = [t for n in range(1, 5) for t in itertools.product(range(3), repeat=n)]
    comparisons = 0
    for a in traces:
        ca = compressed(a)
        for b in traces:
            assert dp_equal(a, b) == (ca == compressed(b)), (a, b)
            comparisons += 1
    # Additional arbitrary-length repetitions / missed unobservable steps.
    samples = [
        ((0, 0, 1, 1), (0, 1, 1, 1), True),
        ((0, 1, 1, 2), (0, 1, 2), True),
        ((0, 1, 2), (0, 2, 1), False),
        ((0, 0, 1), (0, 1, 0), False),
        ((0, 0, 0), (0,), True),
    ]
    for a, b, expected in samples:
        assert (
            dp_equal(a, b) == expected and (compressed(a) == compressed(b)) == expected
        )
    rng = random.Random(20261120)
    for _ in range(5000):
        a = tuple(rng.randrange(5) for _ in range(rng.randrange(1, 17)))
        b = tuple(rng.randrange(5) for _ in range(rng.randrange(1, 17)))
        assert dp_equal(a, b) == (compressed(a) == compressed(b))
        comparisons += 1
    return comparisons, len(samples)


def profile_path(profile):
    return ROOT / "tests/sp2sp" / f"sp2sp_v48_lf9_{profile}.obs"


def generate(eng, formula, profile, quantum="exact", mode="recall"):
    with tempfile.TemporaryDirectory(prefix="tis-k-v54-") as td:
        d = Path(td)
        (d / "n.nta").write_bytes(MODEL.read_bytes())
        (d / "f.efo").write_text(formula + "\nend\n")
        cmd = [
            str(ROOT / "bin" / (eng + "-K")),
            "--only-last",
            "--k-agent-map",
            str(profile_path(profile)),
        ]
        if quantum != "exact":
            cmd += ["--k-age-quantum", quantum]
        if mode == "recall":
            cmd += ["--k-agent-local-recall"]
        elif mode == "aligned":
            cmd += ["--k-agent-history"]
        elif mode != "endpoint":
            raise ValueError("unknown mode")
        cmd += [str(d / "n"), str(d / "f"), "8"]
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=40)
        if p.returncode:
            raise RuntimeError(
                f"{eng} {profile} {quantum} code={p.returncode}: {p.stderr}"
            )
        return (d / "n-k8.smt").read_text()


def invalid_options(eng):
    with tempfile.TemporaryDirectory(prefix="v54-bad-") as td:
        d = Path(td)
        (d / "n.nta").write_bytes(MODEL.read_bytes())
        (d / "f.efo").write_text(FORMULAS[0] + "\nend\n")
        base = [str(ROOT / "bin" / (eng + "-K")), "--only-last"]
        tests = [
            (
                ["--k-agent-local-recall"],
                "--k-agent-local-recall requires --k-agent-map",
            ),
            (
                [
                    "--k-agent-map",
                    str(profile_path("minimal_flags")),
                    "--k-agent-history",
                    "--k-agent-local-recall",
                ],
                "mutually exclusive",
            ),
        ]
        for args, needle in tests:
            p = subprocess.run(
                base + args + [str(d / "n"), str(d / "f"), "8"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert p.returncode != 0 and needle in p.stderr, (
                eng,
                args,
                p.returncode,
                p.stderr,
            )


def obs_profile(profile):
    a = [
        x
        for x in profile_path(profile).read_text().splitlines()
        if x.strip().startswith("A:")
    ]
    assert len(a) == 1
    lhs, *rest = a[0].split("|")
    components = [int(t) for t in lhs.split(":")[1].split()]
    ages = []
    if rest:
        toks = rest[0].split("#")[0].split()
        assert toks[0] == "ages"
        ages = [tuple(map(int, s.split("@"))) for s in toks[1:]]
    return components, ages


def witness(eng, timeout_ms, retry_ms):
    f = FORMULAS[0]
    profile = "minimal_send_age"
    quantum = Fraction(1, 1000000)
    smt = generate(eng, f, profile, "1/1000000")
    qf, meta = make_pair(smt, f, 8)
    # More values to verify *compressed* local observations independently.
    components, ages = obs_profile(profile)
    watch = []
    for p in (0, 1):
        for j in range(9):
            watch.extend(f"w_{p}_{j}_{comp}" for comp in components)
            watch.extend(f"x_{p}_{j}_{clk}" for mon, clk in ages)
    qf = qf.replace(
        "(check-sat)", "(check-sat)\n(get-value (" + " ".join(watch) + "))", 1
    )
    got, output, _ = solve_with_retry(qf, timeout_ms, retry_ms)
    if got != "sat":
        raise AssertionError(f"{eng} fixed-cut8 witness {got}: {output[-1000:]}")
    fail = read_value(output, "w_0_8_24")
    good = read_value(output, "w_1_8_24")
    assert (fail, good) == ("2", "1"), (eng, fail, good)
    seq = []
    for p in (0, 1):
        vals = []
        for j in range(9):
            flags = tuple(
                read_value(output, f"w_{p}_{j}_{comp}") for comp in components
            )
            observed = []
            for mon, clk in ages:
                v = read_value(output, f"w_{p}_{j}_{mon}")
                observed.append(
                    (
                        mon,
                        (
                            None
                            if v != "1"
                            else read_num(read_value(output, f"x_{p}_{j}_{clk}"))
                            // quantum
                        ),
                    )
                )
            vals.append((flags, tuple(observed)))
        seq.append(vals)
    assert compressed(seq[0]) == compressed(
        seq[1]
    ), "Unexpected recalled observations in SMT witness"
    assert dp_equal(seq[0], seq[1])
    out_file = OUT / f"local_recall_fixed8_{eng}.smt2"
    out_file.write_text(qf)
    (OUT / f"local_recall_fixed8_{eng}.txt").write_text(output)
    return {
        "engine": eng,
        "alt_depth": 8,
        "qf_status": got,
        "endpoint_status": {"main": "FAIL", "alternate": "GOOD"},
        "history_entries_before_reduction": [len(x) for x in seq],
        "compressed_length": [len(compressed(x)) for x in seq],
        "qf_sha256": hashlib.sha256(qf.encode()).hexdigest(),
    }


def separating_native_example(timeout_ms, retry_ms):
    """An actually executable 2-automaton example separating V53 and V54.

    A's only component is constant in location 0. A remote action changes p1;
    the local observations are identical modulo stuttering but histories have
    different global lengths (main=2, alternative=0). K and Kbar must switch.
    """
    fixture = """network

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
    formulas = (
        ("EF(p1 & Kbar[A](~p1))", "sat", "unsat"),
        ("EF(p1 & K[A](p1))", "unsat", "sat"),
    )
    results = []
    for engine in ENGINES:
        for mode in ("recall", "aligned"):
            for formula, expected_recall, expected_aligned in formulas:
                with tempfile.TemporaryDirectory(prefix="v54-sep-") as temp:
                    d = Path(temp)
                    (d / "n.nta").write_text(fixture)
                    (d / "f.efo").write_text(formula + "\nend\n")
                    (d / "a.obs").write_text("A: 0\n")
                    flag = (
                        "--k-agent-local-recall"
                        if mode == "recall"
                        else "--k-agent-history"
                    )
                    args = [
                        str(ROOT / "bin" / (engine + "-K")),
                        "--only-last",
                        "--k-agent-map",
                        str(d / "a.obs"),
                        flag,
                        str(d / "n"),
                        str(d / "f"),
                        "2",
                    ]
                    p = subprocess.run(args, capture_output=True, text=True, timeout=30)
                    if p.returncode:
                        raise RuntimeError(f"{engine} {mode} {p.stderr}")
                    smt = (d / "n-k2.smt").read_text()
                    status, out, _ = solve_with_retry(smt, timeout_ms, retry_ms)
                    expected = expected_recall if mode == "recall" else expected_aligned
                    assert status == expected, (
                        engine,
                        mode,
                        formula,
                        status,
                        expected,
                        out[-500:],
                    )
                    results.append(
                        {
                            "engine": engine,
                            "mode": mode,
                            "formula": formula,
                            "result": status,
                        }
                    )
                    print(
                        "SEPARATION", status.upper(), engine, mode, formula, flush=True
                    )
    return results


def run(extended=False, timeout_ms=60000, retry_ms=120000):
    OUT.mkdir(parents=True, exist_ok=True)
    if timeout_ms < 1000 or retry_ms < 1000:
        raise ValueError("Z3 timeouts must be at least 1000 ms")
    count, controls = oracle()
    sep = separating_native_example(timeout_ms, retry_ms)
    print(
        "PASS V54 independent finite stutter oracle:",
        count,
        "pairs,",
        controls,
        "targeted cases",
        flush=True,
    )
    start = time.monotonic()
    rows = []
    problems = []
    selected = list(CORE) + (list(EXTRA) if extended else [])
    cases_total = len(ENGINES) * len(FORMULAS) * len(selected)
    progress = OUT / "progress_v541.json"
    for eng in ENGINES:
        invalid_options(eng)
        for f in FORMULAS:
            for prof, q, expected in selected:
                smt = generate(eng, f, prof, q)
                if smt.count("(exists (") != 9:
                    raise AssertionError(
                        "V54 MUST preserve 9 variable-depth alternatives"
                    )
                if "(let ((" not in smt:
                    raise AssertionError("Missing V54 finite-DP let bindings")
                t = time.monotonic()
                status, out, attempts = solve_with_retry(smt, timeout_ms, retry_ms)
                row = {
                    "engine": eng,
                    "formula": f,
                    "profile": prof,
                    "quantum": q,
                    "status": status,
                    "expected": expected,
                    "time_s": round(time.monotonic() - t, 2),
                    "solver_attempts": attempts,
                    "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
                    "exists_count": smt.count("(exists ("),
                    "let_count": smt.count("(let (("),
                }
                rows.append(row)
                if status not in ("sat", "unsat"):
                    row["solver_diagnostic"] = out[-1500:]
                    problems.append(
                        {
                            "inconclusive": {
                                "engine": eng,
                                "formula": f,
                                "profile": prof,
                                "quantum": q,
                                "status": status,
                            }
                        }
                    )
                elif expected is not None and status != expected:
                    problems.append({"incorrect_result": row})
                save_progress(
                    progress,
                    {
                        "version": "V54.1",
                        "completed": len(rows),
                        "total": cases_total,
                        "cases": rows,
                        "problems": problems,
                        "note": "Only SAT/UNSAT results count as decisive; timeout/unknown are inconclusive.",
                    },
                )
                print(
                    status.upper(),
                    eng,
                    prof,
                    q,
                    f,
                    "attempts=" + str([a["budget_ms"] for a in attempts]),
                    flush=True,
                )
    for f in FORMULAS:
        for prof, q, _ in selected:
            v = [
                r
                for r in rows
                if r["formula"] == f and r["profile"] == prof and r["quantum"] == q
            ]
            if (
                len(v) != 2
                or v[0]["status"] != v[1]["status"]
                or v[0]["status"] not in ("sat", "unsat")
            ):
                problems.append({"engine_disagreement_or_inconclusive": (f, prof, q)})
    ws = []
    for eng in ENGINES:
        try:
            ws.append(witness(eng, timeout_ms, retry_ms))
        except (subprocess.TimeoutExpired, AssertionError, RuntimeError) as exc:
            problems.append(
                {"witness_failed": {"engine": eng, "reason": str(exc)[-1500:]}}
            )
            print("INCONCLUSIVE witness", eng, str(exc)[-300:], flush=True)
    decisive = sum(r["status"] in ("sat", "unsat") for r in rows)
    report = {
        "version": "V54.1",
        "model": "LF9, k=8",
        "mode": "finite stutter-reduced local observation recall relative to declared projections; multiple alternative depths",
        "scope_warnings": [
            "Not arbitrary asynchronous time semantics: only observation values at sampled time/action prefix points",
            "Local visible actions must be encoded by declared observable components",
            "Not a Lean proof or SMT emitter refinement",
            "Positive one-shot Kbar for tested formulas, not full ECTLK",
            "No unbounded/model-checking completeness claim",
        ],
        "oracle_pairs": count,
        "oracle_targeted": controls,
        "separating_cases": sep,
        "cases": rows,
        "case_count": len(rows),
        "decisive_cases": decisive,
        "cross_engine_pairs": len(rows) // 2,
        "fixed8_witnesses": ws,
        "elapsed_s": round(time.monotonic() - start, 2),
        "solver_timeout_ms": timeout_ms,
        "solver_retry_timeout_ms": retry_ms,
        "complete": not problems and len(ws) == len(ENGINES),
        "problems": problems,
    }
    save_progress(OUT / "summary.json", report)
    if problems or len(ws) != len(ENGINES):
        print(
            f"INCOMPLETE V54.1: {decisive}/{cases_total} decisive SMT results; "
            f"{len(ws)}/{len(ENGINES)} QF witnesses; "
            + str(len(problems))
            + " problems; "
            "results saved for inspection",
            flush=True,
        )
        raise SystemExit(1)
    print(
        f"PASS V54.1: {len(rows)}/{len(rows)} core + {len(sep)}/{len(sep)} separating native Z3 tests; "
        f"{len(rows)//2} cross-engine matches; {len(ws)} independently checked QF witnesses",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--extended", action="store_true")
    p.add_argument(
        "--z3-timeout-ms",
        type=int,
        default=int(os.environ.get("TISK_V54_Z3_TIMEOUT_MS", "60000")),
        help="First Z3 solver budget in milliseconds (default 60000)",
    )
    p.add_argument(
        "--z3-retry-timeout-ms",
        type=int,
        default=int(os.environ.get("TISK_V54_Z3_RETRY_TIMEOUT_MS", "120000")),
        help="Second Z3 budget on unknown/timeout (default 120000)",
    )
    a = p.parse_args()
    run(a.extended, a.z3_timeout_ms, a.z3_retry_timeout_ms)
