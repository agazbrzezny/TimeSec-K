#!/usr/bin/env python3
"""Compare exact DBM results against archived native SSTIIS experiments.

Every source/policy is reproduced and audited; model hashes must agree.
The archived native results are not silently represented as freshly run.
"""

import _paths  # noqa: F401
import argparse
import json
from pathlib import Path
import re
from kp_clock_zones import Exploration, Model, rational_schedule, SCOPE

ROOT = Path(__file__).resolve().parents[2]
SUITES = (
    "kp_deadlines_2026-12-05/reproduction",
    "kp_received_age_2026-12-05/reproduction",
    "kp_timing_observations_2026-12-05/reproduction",
    "kp_multibinding_2026-12-05",
)
REACH = re.compile(r"EF\(p(\d+)\)")
MODAL = re.compile(r"EF\(p(\d+)\s*&\s*(~?)([KEDC])\[([ABIS,]+)\]\(p(\d+)\)\)")


def independent_paths(model, cap=250000):
    """Enumerate feasible action prefixes without any DBM or zone merging.

    This independent (exponential) algorithm solves each path in action
    timestamp variables using exact rational difference constraints.
    """
    start = (0,) * model.components
    todo = [(start, ())]
    loc_depth = {(start, 0)}
    paths = 0
    bad = 0
    edges = set()
    while todo:
        loc, path = todo.pop()
        paths += 1
        if paths + bad > cap:
            raise ValueError("Independent path cap exceeded; no comparison verdict")
        for move in model.moves(loc):
            new = path + (move,)
            try:
                rational_schedule(model.clocks, new)
            except ValueError:
                bad += 1
                continue
            edges.add((loc, len(path), move.label, move.destination, len(new)))
            loc_depth.add((move.destination, len(new)))
            todo.append((move.destination, new))
    return loc_depth, edges, paths, bad


def compare_paths(e, cap=250000):
    expected, edges, paths, bad = independent_paths(e.model, cap)
    actual = {(loc, n) for loc, _, n in e.nodes}
    actual_edges = {
        (e.nodes[i][0], e.nodes[i][2], lab, e.nodes[j][0], e.nodes[j][2])
        for i, lab, j in e.edges
    }
    if actual != expected or actual_edges != edges:
        raise AssertionError("DBM and independent path enumeration disagree")
    return {
        "status": "validated",
        "feasible_action_prefixes": paths,
        "infeasible_extensions": bad,
        "location_depth_pairs": len(actual),
        "location_depth_label_edges": len(edges),
    }


def run_query(e, q, exact):
    f = q["formula"]
    bound = q["bound"] if exact else None
    if m := REACH.fullmatch(f):
        return e.reach(int(m[1]), bound)
    if m := MODAL.fullmatch(f):
        return e.modal(
            int(m[1]), int(m[5]), m[3], tuple(m[4].split(",")), bool(m[2]), bound
        )
    raise ValueError("Unrecognised archived formula " + f)


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    results = {
        "scope": SCOPE,
        "status": "running",
        "comparison": "Archived native exact-cut results, matched by SHA-256 of NTA; new DBM checks recomputed. Not a fresh native run.",
        "models": {},
        "queries": [],
    }

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(results, indent=2, allow_nan=False, sort_keys=True) + "\n"
        )

    for suite in SUITES:
        folder = ROOT / "evidence" / suite
        arch = json.loads((folder / "verified_results.json").read_text())
        if arch["status"] != "validated":
            raise ValueError("Historical report incomplete")
        for case, info in arch["models"].items():
            name = suite.split("/")[0] + "/" + case
            e = Exploration(Model(folder / case))
            if info["model_sha256"] != e.model.digest:
                raise ValueError("Archived model hash mismatch: " + name)
            row = e.summary()
            if e.max_count <= 10:
                row["independent_paths"] = compare_paths(e)
            else:
                row["independent_paths"] = {
                    "status": "not_run_to_completion",
                    "reason": "Exhaustive action-prefix enumeration exceeded 250000 cap in pilot Multi-Binding case; all symbolic zone representatives checked instead.",
                }
            for node in range(len(e.nodes)):
                e.point_witness(node)
            row["zone_representative_checks"] = len(e.nodes)
            results["models"][name] = row
            for q in (q for q in arch["queries"] if q["case"] == case):
                if q.get("model_sha256") and q["model_sha256"] != e.model.digest:
                    raise ValueError("Archived query hash mismatch")
                exact = run_query(e, q, True)
                complete = run_query(e, q, False)
                verdict = "sat" if exact["status"] == "reachable" else "unsat"
                if verdict != q["status"]:
                    raise AssertionError(
                        f'DBM vs native mismatch {name} {q["test"]}: {verdict} != {q["status"]}'
                    )
                results["queries"].append(
                    {
                        "model": name,
                        "test": q["test"],
                        "formula": q["formula"],
                        "bound": q["bound"],
                        "archived_native": q["status"],
                        "dbm_exact": verdict,
                        "complete": complete["status"],
                        "exact_result": exact,
                        "complete_result": complete,
                    }
                )
            print(
                name,
                "zones",
                row["symbolic_nodes"],
                "locations",
                row["reachable_location_tuples"],
                "prefixes",
                row["independent_paths"].get(
                    "feasible_action_prefixes", "not exhaustively checked"
                ),
                flush=True,
            )
            save()
    results["status"] = "validated"
    results["matched_exact_queries"] = len(results["queries"])
    save()
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = reproduce(a.output.resolve())
    print("Matched archived native queries:", len(r["queries"]), flush=True)
