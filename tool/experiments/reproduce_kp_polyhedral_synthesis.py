#!/usr/bin/env python3
"""Independent scaled recompilation, full DBM, matrix and geometry verification."""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, copy, csv, itertools, json, tempfile
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as Q
from math import lcm
from pathlib import Path
from kp_polyhedral_synthesis import (
    NAMES,
    UNITS,
    KINDS,
    Model,
    template,
    synthesize,
    locate,
    point,
    signature,
)
from kp_affine_synthesis import (
    digest,
    synthesize as affine_synthesize,
    locate as affine_locate,
)
from kp_parameter_sweep import compile_point
from kp_clock_zones import Exploration
from kp_epistemic_partitions import PartitionAnalysis
from reproduce_kp_epistemic_partitions import MatrixReference, compare_matrix

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "evidence/kp_affine_synthesis_2026-12-06/cross_model"
REQUEST = ROOT / "examples/kp_polyhedral_synthesis/three_parameter_request.json"


def solve3(rows):
    a = [[Q(x) for x in r[:3]] + [-Q(r[3])] for r in rows]
    for i in range(3):
        pivot = next((j for j in range(i, 3) if a[j][i]), None)
        if pivot is None:
            return None
        a[i], a[pivot] = a[pivot], a[i]
        v = a[i][i]
        a[i] = [x / v for x in a[i]]
        for j in range(3):
            if i != j:
                v = a[j][i]
                a[j] = [x - v * y for x, y in zip(a[j], a[i])]
    return tuple(r[3] for r in a)


def validate_geometry(r):
    planes = r["certificate"]["classification_planes"]
    box = r["request"]["box"]
    vs = set()
    for rows in itertools.combinations(planes, 3):
        p = solve3(rows)
        if p is not None and all(0 <= x <= box[k] for k, x in zip(NAMES, p)):
            vs.add(p)
    pairs = [(p, signature(planes, p)) for p in vs]
    for c in r["cells"]:
        s = c["signs"]
        expected = {p for p, t in pairs if all(y == 0 or y == x for x, y in zip(s, t))}
        assert expected == set(map(point, c["closure_vertices"])), (
            c["id"],
            expected - set(map(point, c["closure_vertices"])),
        )
        assert locate(r, c["representative"])["id"] == c["id"]
        for p in expected:
            locate(r, p)
    for i, j, k in itertools.product(range(11), repeat=3):
        locate(r, tuple(Q(n * box[name], 10) for n, name in zip((i, j, k), NAMES)))
    return {
        "reconstructed_cells": len(r["cells"]),
        "distinct_vertices": len(vs),
        "rational_mesh_points": 1331,
        "method": "independent exact Gaussian intersection of plane triples",
    }


def expected(name, d, f, g):
    return {
        "both_wrong_accept": d > 0 and f > 0 and g > 0,
        "both_cross_age_rejections": d > 0 and f + g < d + 2,
        "first_cross_accept_second_cross_age_reject": d > 0 and f < d + 2 and g > 0,
        "second_age_origin_unknown": d > f,
        "normal_both": d > 0 and f > 0 and g > 0,
        "common_report_unknown": d > 0,
        "distributed_report_unknown": False,
        "nested_report_unknown": d > 0,
    }[name]


def scaled_policy(base, req, p):
    scale = lcm(*(x.denominator for x in p))
    policy = copy.deepcopy(base.meta["kp_knowledge"]["key_policy"])
    params = dict(zip(NAMES, p))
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
    return scale, policy


def check_task(args):
    folder, req, c, odd, p = args
    p = point(p)
    base = Model(folder)
    scale, policy = scaled_policy(base, req, p)
    with tempfile.TemporaryDirectory(prefix="timesec-poly-ref-") as td:
        m = compile_point(folder, policy, Path(td))
        assert (
            template(m, req["assignments"], scale=scale, units=UNITS)[0]
            == template(base, req["assignments"], units=UNITS)[0]
        )
        e = Exploration(m, 100000)
        ld = {(l, n) for l, _, n in e.nodes}
        ed = {
            (e.nodes[i][0], e.nodes[i][2], lab, e.nodes[j][0], e.nodes[j][2])
            for i, lab, j in e.edges
        }
        checked = 0
        world_values = 0
        odd_count = 0
        for cell, depth in [(c, None)] + ([(odd, 25)] if odd else []):
            assert (
                cell["status"] == "complete"
                and digest(ld) == cell["location_depth_sha256"]
                and digest(ed) == cell["edge_sha256"]
            ), (p, "structure")
            a = PartitionAnalysis(e, depth)
            ref = MatrixReference(a.worlds, m.agents, m.declared)
            assert cell["worlds"] == len(a.worlds) and cell[
                "eligible_sha256"
            ] == digest({a.locs[i] for i in a.eligible})
            for q in cell["queries"]:
                r = a.query(q["formula"], include_witness=False)
                world_values += compare_matrix(a, ref, q["formula"], r)
                checked += 1
                odd_count += depth is not None
                assert (
                    digest({l for l, t in zip(a.locs, r["truth_values"]) if t})
                    == q["truth_sha256"]
                ), (p, q["name"], "truth sets")
                assert ("sat" if r["status"] == "reachable" else "unsat") == q[
                    "status"
                ] and r["satisfying_root_count"] == q["satisfying_roots"]
        return {
            "cell": c["id"],
            "point": [str(x) for x in p],
            "time_scale": scale,
            "model_sha256": m.digest,
            "metadata_sha256": m.meta_digest,
            "full_zones": len(e.nodes),
            "location_depth_sha256": digest(ld),
            "edge_sha256": digest(ed),
            "queries_checked": checked,
            "odd_queries_checked": odd_count,
            "world_values_checked": world_values,
            "typed_correspondence": "validated",
        }


def compare_slice(r, folder, req):
    old = affine_synthesize(
        folder,
        {
            **req,
            "assignments": {**req["assignments"], "max_age": {"2:2": "f"}},
            "box": {k: req["box"][k] for k in ("d", "f")},
            "max_cells": 1000,
        },
    )
    assert old["status"] == "complete"
    keys = (
        "location_depth_sha256",
        "edge_sha256",
        "eligible_sha256",
        "worlds",
        "eligible_roots",
        "goals",
    )

    def compare(a, b):
        assert all(a[k] == b[k] for k in keys)
        assert [
            {k: v for k, v in q.items() if k != "witness"} for q in a["queries"]
        ] == [{k: v for k, v in q.items() if k != "witness"} for q in b["queries"]]

    for c in old["cells"]:
        compare(c, locate(r, [*c["representative"], "1"]))
    hits = set()
    for i, j in itertools.product(range(21), repeat=2):
        p = (Q(i, 4), Q(j, 4))
        c = locate(r, [*p, Q(1)])
        compare(c, affine_locate(old["cells"], p))
        hits.add(c["id"])
    return {
        "old_cells": len(old["cells"]),
        "mesh_points": 441,
        "distinct_new_cells_on_mesh": len(hits),
        "queries_checked": (len(old["cells"]) + 441) * len(req["queries"]),
    }


def prepare_evidence(folder, req, out):
    out.mkdir(parents=True, exist_ok=True)
    results = {"status": "running", "reference_checks": []}
    r = synthesize(folder, req)
    assert r["status"] == "complete"
    results["synthesis"] = r
    results["geometry"] = validate_geometry(r)
    for c in r["cells"]:
        p = point(c["representative"])
        for q in c["queries"]:
            assert (q["status"] == "sat") == expected(q["name"], *p), (p, q["name"])
        assert (
            c["goals"]["known_origin_when_common_age_rejection_possible"] == "meets"
        ) == (0 < p[0] <= p[1] and p[1] + p[2] < p[0] + 2)
    results["analytic_checks"] = len(r["cells"]) * (len(req["queries"]) + 1)
    results["slice"] = compare_slice(r, folder, req)
    odd = synthesize(folder, {**req, "depth_mode": "exact", "depth": 25, "trace": True})
    assert odd["status"] == "complete"
    assert odd["certificate"] == r["certificate"]
    results["exact25"] = odd
    save(out, results)
    print(
        "Geometry, conditions and g=1 slice validated;",
        len(r["cells"]),
        "cells.",
        flush=True,
    )
    with (out / "cells.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "cell",
                "dimension",
                "d",
                "f",
                "g",
                "query",
                "status",
                "worlds",
                "satisfying_roots",
            ]
        )
        for c in r["cells"]:
            for q in c["queries"]:
                w.writerow(
                    [
                        c["id"],
                        c["dimension"],
                        *c["representative"],
                        q["name"],
                        q["status"],
                        c["worlds"],
                        q["satisfying_roots"],
                    ]
                )
    return results


def save(out, results):
    (out / "verified_results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n"
    )


def reference_batch(folder, req, out, workers, limit, start, stop):
    results = json.loads((out / "verified_results.json").read_text())
    r = results["synthesis"]
    odd = results["exact25"]
    cells = r["cells"]
    tasks = []
    if limit:
        chosen = []
        for d in range(4):
            cs = [c for c in cells if c["dimension"] == d]
            n = min(limit, len(cs))
            chosen.extend(cs[i * (len(cs) - 1) // max(n - 1, 1)] for i in range(n))
    else:
        chosen = cells
    for c in chosen:
        tasks.append(
            (folder, req, c, locate(odd, c["representative"]), c["representative"])
        )
    for p in [
        ("3/2", "5/2", "1"),
        ("3/2", "12/5", "1"),
        ("3/2", "13/5", "1"),
        ("5/2", "3/2", "3"),
        ("4/3", "5/3", "5/3"),
        ("0", "0", "0"),
    ]:
        tasks.append((folder, req, locate(r, p), locate(odd, p), p))
    assert r["request"] == req, "Resume request mismatch"
    done = {x["task_index"] for x in results["reference_checks"]}
    assert results.get("reference_total", len(tasks)) == len(tasks)
    assert all(
        point(x["point"]) == point(tasks[x["task_index"]][-1])
        for x in results["reference_checks"]
    ), "Resume task mismatch"
    results["reference_total"] = len(tasks)
    results["reference_scope"] = (
        "all cell representatives plus six extra points"
        if not limit
        else "stratified sample plus six extra points"
    )
    indexes = [i for i in range(start, min(stop, len(tasks))) if i not in done]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, check in zip(indexes, pool.map(check_task, [tasks[i] for i in indexes])):
            results["reference_checks"].append({**check, "task_index": i})
    results["reference_checks"].sort(key=lambda x: x["task_index"])
    results["status"] = (
        "validated"
        if len(results["reference_checks"]) == len(tasks)
        else "reference_incomplete"
    )
    save(out, results)
    print(
        "Reference points validated:",
        len(results["reference_checks"]),
        "/",
        len(tasks),
        "queries",
        sum(c["queries_checked"] for c in results["reference_checks"]),
        flush=True,
    )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=BASE)
    p.add_argument("--request", type=Path, default=REQUEST)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument(
        "--per-dimension", type=int, default=0, help="0: all cell representatives"
    )
    p.add_argument("--prepare-only", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int, default=100000)
    a = p.parse_args()
    req = json.loads(a.request.read_text())
    if not a.resume:
        prepare_evidence(a.folder, req, a.output)
    if not a.prepare_only:
        reference_batch(
            a.folder, req, a.output, a.workers, a.per_dimension, a.start, a.stop
        )
