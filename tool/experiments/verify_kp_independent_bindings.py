"""Reproduce exact synthesis and check each relative-interior cell with DBM."""

import _paths  # noqa: F401
import argparse, json, time
from pathlib import Path
from fractions import Fraction
from kp_source_nd import synthesize
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis

BASE = Path(__file__).resolve().parents[2] / "examples/kp_independent_bindings"


def run(name, out):
    p = json.loads((BASE / f"{name}_request.json").read_text())
    q = json.loads((BASE / "four_parameter_request.json").read_text())
    r = synthesize(p, q)
    print(
        name,
        r["certificate"]["cell_count"],
        r["counts"],
        r["goals"],
        r["elapsed_s"],
        flush=True,
    )
    (out / f"synthesis_{name}.json").write_text(json.dumps(r, indent=2) + "\n")
    rows = []
    checked = 0
    started = time.monotonic()
    for c in r["cells"]:
        src = source_from_request(p, allow_bindings=True)
        params = dict(
            zip(r["certificate"]["parameter_order"], map(Fraction, c["representative"]))
        )
        for kind, slots in q["assignments"].items():
            limits = src.deadlines if kind == "deadline" else src.ages
            for slot, param in slots.items():
                limits[slot] = params[param]
        # Do not use any synthesis reachability predicates or caching here.
        g = explore(src, forget_dead=False)
        a = Analysis(src, g["layers"])
        actual = {
            n: "sat" if a.query(f)["status"] == "reachable" else "unsat"
            for n, f in q["queries"].items()
        }
        expected = {x["name"]: x["status"] for x in c["queries"]}
        if actual != expected:
            raise RuntimeError(f'{name} cell {c["id"]}: {actual} != {expected}')
        checked += len(actual)
        rows.append(
            {
                "id": c["id"],
                "dimension": c["dimension"],
                "representative": c["representative"],
                "verdicts": actual,
            }
        )
    print(
        name,
        "all representative verdicts checked",
        checked,
        "seconds",
        round(time.monotonic() - started, 3),
        flush=True,
    )
    (out / f"point_checks_{name}.json").write_text(json.dumps(rows, indent=2) + "\n")
    return {
        "certificate": r["certificate"],
        "counts": r["counts"],
        "goals": r["goals"],
        "checked": checked,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    ap.add_argument("--model", choices=["shape", "nonce", "both"], default="both")
    a = ap.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    models = ["shape", "nonce"] if a.model == "both" else [a.model]
    result = {n: run(n, a.output) for n in models}
    (a.output / ("synthesis_summary_" + a.model + ".json")).write_text(
        json.dumps(result, indent=2) + "\n"
    )
