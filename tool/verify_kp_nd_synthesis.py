#!/usr/bin/env python3
"""Independent checks of ND result geometry and selected full-DBM points."""

from __future__ import annotations
import argparse, copy, itertools, json, random, tempfile, time
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as Q
from math import lcm
from pathlib import Path
from kp_nd_synthesis import (
    names_for,
    units,
    point,
    signature,
    locate,
    dimension,
    geometry,
    arrangement,
    synthesize,
    inspect_point,
)
from kp_affine_synthesis import Model, KINDS, baseline, template, digest, value
from kp_parameter_sweep import compile_point
from kp_clock_zones import Exploration
from kp_epistemic_partitions import PartitionAnalysis
from reproduce_kp_epistemic_partitions import MatrixReference, compare_matrix

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "evidence/kp_nd_synthesis_2026-12-07"
BASE = ROOT / "evidence/kp_affine_synthesis_2026-12-06/cross_model"


def solve(rows):
    # Independent rational Gaussian intersection of n hyperplanes.
    n = len(rows)
    a = [[Q(x) for x in r[:-1]] + [-Q(r[-1])] for r in rows]
    for i in range(n):
        pivot = next((j for j in range(i, n) if a[j][i]), None)
        if pivot is None:
            return None
        a[i], a[pivot] = a[pivot], a[i]
        v = a[i][i]
        a[i] = [x / v for x in a[i]]
        for j in range(n):
            if i != j:
                v = a[j][i]
                a[j] = [x - v * y for x, y in zip(a[j], a[i])]
    return tuple(r[n] for r in a)


def geometry_check(r, mesh=500):
    names = tuple(r["certificate"]["parameter_order"])
    planes = r["certificate"]["classification_planes"]
    box = r["request"]["box"]
    vs = set()
    for rows in itertools.combinations(planes, len(names)):
        p = solve(rows)
        if p is not None and all(0 <= x <= box[k] for k, x in zip(names, p)):
            vs.add(p)
    pairs = [(p, signature(planes, p)) for p in vs]
    by_sig = {tuple(c["signs"]): c for c in r["cells"]}
    assert len(by_sig) == len(r["cells"])
    for c in r["cells"]:
        s = c["signs"]
        expected = {p for p, t in pairs if all(y == 0 or y == x for x, y in zip(s, t))}
        assert expected == set(point(v, names) for v in c["closure_vertices"]), (
            c["id"],
            "closure vertices",
        )
        # Every vertex of every cell has its own relative-interior cell.
        for p in expected:
            assert signature(planes, p) in by_sig
        rep = point(c["representative"], names)
        assert by_sig[signature(planes, rep)]["id"] == c["id"]
    rng = random.Random(20261207 + len(names))
    for i in range(mesh):
        p = tuple(Q(rng.randrange(21) * box[k], 20) for k in names)
        assert signature(planes, p) in by_sig, ("uncovered mesh point", p)
    return {
        "reconstructed_cells": len(r["cells"]),
        "independent_vertices": len(vs),
        "mesh_points": mesh,
        "method": "exact Gaussian intersection of n independent hyperplanes and closure sign tests",
    }


def strip_witness(q):
    return {k: v for k, v in q.items() if k != "witness"}


def check_point(args):
    folder, req, c, raw = args
    names = names_for(req)
    p = point(raw, names)
    base = Model(folder)
    scale = lcm(*(x.denominator for x in p))
    policy = copy.deepcopy(base.meta["kp_knowledge"]["key_policy"])
    params = dict(zip(names, p))
    for kind, field in KINDS.items():
        for slot, v in policy.get(field, {}).items():
            x = (
                Q(
                    params[req["assignments"][kind][slot]]
                    if slot in req["assignments"][kind]
                    else v
                )
                * scale
            )
            assert x.denominator == 1 and 0 <= x <= 10000
            policy[field][slot] = int(x)
    with tempfile.TemporaryDirectory(prefix="timesec-nd-reference-") as td:
        m = compile_point(folder, policy, Path(td))
        assert (
            template(m, req["assignments"], scale=scale, units=units(names))[0]
            == template(base, req["assignments"], units=units(names))[0]
        )
        e = Exploration(m, 100000)
        ld = {(l, n) for l, _, n in e.nodes}
        ed = {
            (e.nodes[i][0], e.nodes[i][2], lab, e.nodes[j][0], e.nodes[j][2])
            for i, lab, j in e.edges
        }
        assert (
            digest(ld) == c["location_depth_sha256"] and digest(ed) == c["edge_sha256"]
        ), (raw, "graph")
        a = PartitionAnalysis(e, req["depth"])
        ref = MatrixReference(a.worlds, m.agents, m.declared)
        assert c["worlds"] == len(a.worlds) and c["eligible_sha256"] == digest(
            {a.locs[i] for i in a.eligible}
        )
        checked = values = 0
        for q in c["queries"]:
            r = a.query(q["formula"], include_witness=False)
            values += compare_matrix(a, ref, q["formula"], r)
            checked += 1
            assert (
                digest({l for l, t in zip(a.locs, r["truth_values"]) if t})
                == q["truth_sha256"]
            ), (raw, q["name"], "truth sets")
            assert ("sat" if r["status"] == "reachable" else "unsat") == q[
                "status"
            ] and r["satisfying_root_count"] == q["satisfying_roots"]
        return {
            "cell": c["id"],
            "point": [str(x) for x in p],
            "dimension": c["dimension"],
            "scale": scale,
            "zones": len(e.nodes),
            "queries_checked": checked,
            "world_values_checked": values,
            "typed_correspondence": "validated",
            "graph_and_epistemic_truth": "validated",
            "model_sha256": m.digest,
        }


def slice_check(r):
    old = json.loads(
        (
            ROOT / "evidence/kp_polyhedral_synthesis_2026-12-06/verified_results.json"
        ).read_text()
    )["synthesis"]
    assert old["baseline"] == r["baseline"]
    count = 0
    cells = set()
    for c in old["cells"]:
        new = locate(r, [*c["representative"], "2"])
        cells.add(new["id"])
        for k in (
            "location_depth_sha256",
            "edge_sha256",
            "eligible_sha256",
            "worlds",
            "eligible_roots",
            "goals",
        ):
            assert c[k] == new[k], (c["id"], k)
        by_name = {q["name"]: strip_witness(q) for q in c["queries"]}
        for q in new["queries"]:
            assert strip_witness(q) == by_name[q["name"]]
            count += 1
    return {
        "old_3d_representatives": len(old["cells"]),
        "distinct_4d_cells": len(cells),
        "queries_checked": count,
        "fixed_h": "2",
        "comparison": "saved previously verified 3D result, same baseline digest; no fresh 3D synthesis in this check",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--output", type=Path, default=EVID / "validation.json")
    p.add_argument("--per-dimension", type=int, default=2)
    p.add_argument("--fresh", action="store_true")
    a = p.parse_args()
    assert a.per_dimension >= 1
    report = {"status": "running", "models": {}, "reference_checks": []}
    tasks = []
    for name, folder in [("four", BASE), ("five", EVID / "five_parameter_model")]:
        request = ROOT / f"examples/kp_nd_synthesis/{name}_parameter_request.json"
        req = json.loads(request.read_text())
        dest = EVID / f"{name}_parameter_result.json"
        r = synthesize(folder, req) if a.fresh else json.loads(dest.read_text())
        assert (
            r["status"] == "complete"
            and baseline(Model(folder)) == r["baseline"]
            and r["request"] == req
        )
        if a.fresh:
            dest.write_text(json.dumps(r, sort_keys=True, indent=2) + "\n")
        g = geometry_check(r)
        report["models"][name] = {
            "geometry": g,
            "counts": r["counts"],
            "dimension_counts": r["certificate"]["dimension_counts"],
            "baseline": r["baseline"],
        }
        if name == "four":
            report["slice"] = slice_check(r)
        for d in range(len(req["box"]) + 1):
            cs = [c for c in r["cells"] if c["dimension"] == d]
            n = min(a.per_dimension, len(cs))
            for i in range(n):
                c = cs[i * (len(cs) - 1) // max(n - 1, 1)]
                tasks.append((folder, req, c, c["representative"]))
        extras = (
            [
                ["3/2", "5/2", "1", "2"],
                ["3/2", "12/5", "1", "2"],
                ["1/3", "2/3", "1/3", "2/3"],
            ]
            if name == "four"
            else [["1", "1", "1", "1", "1"], ["1/3", "2/3", "1", "1/3", "2/3"]]
        )
        for x in extras:
            tasks.append((folder, req, locate(r, x), x))
        print(name, g, flush=True)
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        for check in pool.map(check_point, tasks):
            report["reference_checks"].append(check)
    report["reference_scope"] = (
        "stratified representative points across every cell dimension, plus boundary and nonrepresentative rational points; not all cells independently recompiled"
    )
    report["status"] = "validated"
    a.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(
        "DBM points:",
        len(report["reference_checks"]),
        "queries:",
        sum(x["queries_checked"] for x in report["reference_checks"]),
        flush=True,
    )


if __name__ == "__main__":
    main()
