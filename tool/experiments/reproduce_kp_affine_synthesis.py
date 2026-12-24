#!/usr/bin/env python3
"""Reproduce affine cells, independent scaled compilations, full DBM, and matrices."""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, copy, csv, json, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from kp_affine_synthesis import (
    Model,
    Q,
    KINDS,
    UNITS,
    lcm,
    template,
    synthesize,
    locate,
    digest,
    point,
    value,
)
from kp_parameter_sweep import compile_point
from kp_clock_zones import Exploration
from kp_epistemic_partitions import PartitionAnalysis
from reproduce_kp_epistemic_partitions import MatrixReference, compare_matrix
from reproduce_kp_clock_zones import compare_paths
from reproduce_kp_parameter_sweep import REPORTS

ROOT = Path(__file__).resolve().parents[2]
CASE_ASSIGNMENTS = {
    "fixed": {"deadline": {"2:2": "d"}, "max_age": {"2:2": "f"}},
    "linked": {
        "deadline": {"1:2": "d", "2:2": "d"},
        "max_age": {"1:2": "f", "2:2": "f"},
    },
    "mixed": {"deadline": {"1:2": "d", "2:2": "d"}, "max_age": {"2:2": "f"}},
}


def make_model(folder):
    p = copy.deepcopy(Model(REPORTS).meta["kp_knowledge"]["key_policy"])
    p["description"] = (
        "Two controlled responses and reciprocal replay; session 1 baseline deadline 2, actual-age limit 1; both local reports."
    )
    p["delivery_choices"]["1:2"] = {"drop": True, "inject": ["<KA,Nonce#2>"]}
    p["receiver_checks"]["1:2"] = "ciphertext_shape"
    p["receiver_deadlines"]["1:2"] = 2
    p["received_term_max_age"]["1:2"] = 1
    p["receiver_timing_observations"]["1:2"] = ["deadline", "received_age"]
    folder.mkdir(parents=True, exist_ok=True)
    m = compile_point(REPORTS, p, folder)
    (folder / "policy.json").write_text(json.dumps(p, indent=2, sort_keys=True) + "\n")
    return m


def request(m, case, depth=None):
    dec = m.meta["active_delivery"]["decisions"]
    p = m.meta["kp_knowledge"]["properties"]
    a, b = [
        next(
            x
            for x in dec
            if x["session"] == i
            and not x["match"]
            and x["message"] == f"<KA,Nonce#{3-i}>"
        )
        for i in (1, 2)
    ]
    r, s = a["age_reject_atom"], b["age_reject_atom"]
    aa, bb = a["accepted_atom"], b["accepted_atom"]
    report = p["A:timing:2:2:received_age:fail"]
    queries = {
        "both_wrong_accept": f"EF({aa} & {bb})",
        "both_cross_age_rejections": f"EF({r} & {s})",
        "first_cross_accept_second_cross_age_reject": f"EF({aa} & {s})",
        "second_age_origin_unknown": f"EF({s} & ~K[A]({s}))",
        "normal_both": "EF(p4 & p9)",
        "common_report_unknown": f"EF({s} & ~C[A,B]({report}))",
        "distributed_report_unknown": f"EF({s} & ~D[A,B]({report}))",
        "nested_report_unknown": f"EF({s} & ~K[B](K[A]({report})))",
    }
    return {
        "assignments": CASE_ASSIGNMENTS[case],
        "box": {"d": 5, "f": 5},
        "queries": queries,
        "goals": {
            "available_no_both_wrong": {
                "normal_both": "sat",
                "both_wrong_accept": "unsat",
            },
            "known_origin_when_common_age_rejection_possible": {
                "both_cross_age_rejections": "sat",
                "second_age_origin_unknown": "unsat",
            },
        },
        "depth_mode": "all" if depth is None else "exact",
        "depth": depth,
        "trace": True,
        "max_prefixes": 250000,
        "max_cells": 1000,
    }


def scaled_policy(m, req, p):
    scale = lcm(*(x.denominator for x in p))
    policy = copy.deepcopy(m.meta["kp_knowledge"]["key_policy"])
    params = dict(zip(UNITS, p))
    for kind, field in KINDS.items():
        for slot, v in policy.get(field, {}).items():
            v = (
                Q(
                    params[req["assignments"][kind][slot]]
                    if slot in req["assignments"][kind]
                    else v
                )
                * scale
            )
            assert v.denominator == 1 and 0 <= v <= 10000
            policy[field][slot] = int(v)
    return scale, policy


def check_task(args):
    folder, req, cell, p, extra, odd_cell, paths = args
    p = point(p)
    base = Model(folder)
    scale, policy = scaled_policy(base, req, p)
    with tempfile.TemporaryDirectory(prefix="timesec-affine-reference-") as td:
        m = compile_point(folder, policy, Path(td))
        assert (
            template(m, req["assignments"], scale=scale)[0]
            == template(base, req["assignments"])[0]
        ), "typed structural correspondence"
        e = Exploration(m, 100000)
        ld = {(l, n) for l, _, n in e.nodes}
        ed = {
            (e.nodes[i][0], e.nodes[i][2], lab, e.nodes[j][0], e.nodes[j][2])
            for i, lab, j in e.edges
        }
        checks = 0
        query_count = 0
        odd_checks = 0
        for c, depth in [(cell, req["depth"])] + ([(odd_cell, 25)] if odd_cell else []):
            assert c["status"] == "complete"
            assert (
                digest(ld) == c["location_depth_sha256"]
                and digest(ed) == c["edge_sha256"]
            ), (p, c["id"], "locations and edges")
            a = PartitionAnalysis(e, depth)
            ref = MatrixReference(a.worlds, m.agents, m.declared)
            assert c["worlds"] == len(a.worlds)
            assert c["eligible_sha256"] == digest({a.locs[i] for i in a.eligible})
            for q in c["queries"]:
                r = a.query(q["formula"], include_witness=False)
                checks += compare_matrix(a, ref, q["formula"], r)
                query_count += 1
                odd_checks += depth == 25
                assert (
                    digest({l for l, t in zip(a.locs, r["truth_values"]) if t})
                    == q["truth_sha256"]
                ), (p, q["name"], "truth sets")
                assert ("sat" if r["status"] == "reachable" else "unsat") == q[
                    "status"
                ] and r["satisfying_root_count"] == q["satisfying_roots"]
        independent = compare_paths(e) if paths else None
        return {
            "cell": cell["id"],
            "point": [str(x) for x in p],
            "extra": extra,
            "time_scale": scale,
            "model_sha256": m.digest,
            "metadata_sha256": m.meta_digest,
            "typed_correspondence": "validated",
            "full_zones": len(e.nodes),
            "location_depth_sha256": digest(ld),
            "edge_sha256": digest(ed),
            "queries_checked": query_count,
            "odd_queries_checked": odd_checks,
            "world_values_checked": checks,
            "independent_paths": independent,
        }


def validate_geometry(result):
    lines = result["certificate"]["lines"]
    cells = result["cells"]
    box = result["request"]["box"]
    area = Q(0)
    sign = lambda x: (x > 0) - (x < 0)
    for c in cells:
        p = point(c["representative"])
        v = tuple(map(point, c["closure_vertices"]))
        assert locate(cells, p)["id"] == c["id"]
        for a in lines:
            vals = [sign(value(a, w)) for w in v]
            s = sign(value(a, p))
            assert all(t in (0, s) for t in vals)
        if c["dimension"] == 2:
            area += sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(v, v[1:] + v[:1])) / 2
        for w in v:
            locate(cells, w)
    assert area == box["d"] * box["f"]
    for i in range(31):
        for j in range(31):
            locate(cells, (Q(i * box["d"], 30), Q(j * box["f"], 30)))
    return {
        "cell_representatives": len(cells),
        "area": str(area),
        "rational_mesh_points": 961,
        "closure_vertices_located": sum(len(c["closure_vertices"]) for c in cells),
    }


def expected_fixed(q, p):
    d, f = p
    return {
        "both_wrong_accept": d > 0 and f > 0,
        "both_cross_age_rejections": d > 0 and f < d + 1,
        "first_cross_accept_second_cross_age_reject": d > 0 and f < d + 2,
        "second_age_origin_unknown": d > f,
        "normal_both": d > 0 and f > 0,
        "common_report_unknown": d > 0,
        "distributed_report_unknown": False,
        "nested_report_unknown": d > 0,
    }[q]


def compact_checks(results):
    data = {}
    for case in ("fixed", "linked", "mixed"):
        if case not in results["suites"]:
            continue
        s = results["suites"][case]
        age = (
            ("d>0 and f<d+1", lambda d, f: d > 0 and f < d + 1)
            if case == "fixed"
            else (
                ("d>f", lambda d, f: d > f)
                if case == "linked"
                else ("d>0 and f<2*d-1", lambda d, f: d > 0 and f < 2 * d - 1)
            )
        )
        accept = (
            ("d>0 and f<d+2", lambda d, f: d > 0 and f < d + 2)
            if case == "fixed"
            else (
                ("d>0 and 0<f<2*d", lambda d, f: d > 0 and 0 < f < 2 * d)
                if case == "linked"
                else ("d>0 and f<2*d", lambda d, f: d > 0 and f < 2 * d)
            )
        )
        fns = {
            "both_cross_age_rejections": age,
            "first_cross_accept_second_cross_age_reject": accept,
            "second_age_origin_unknown": ("d>f", lambda d, f: d > f),
        }
        goal = (
            ("0<d<=f<d+1", lambda d, f: 0 < d <= f < d + 1)
            if case == "fixed"
            else (
                ("empty", lambda d, f: False)
                if case == "linked"
                else ("1<d<=f<2*d-1", lambda d, f: 1 < d <= f < 2 * d - 1)
            )
        )
        for c in s["cells"]:
            p = point(c["representative"])
            qs = {q["name"]: q["status"] for q in c["queries"]}
            for name, (_, fn) in fns.items():
                assert (qs[name] == "sat") == fn(*p)
            assert (
                c["goals"]["known_origin_when_common_age_rejection_possible"] == "meets"
            ) == goal[1](*p)
        data[case] = {
            "box": s["request"]["box"],
            "conditions": {k: x[0] for k, x in fns.items()},
            "joint_goal": goal[0],
            "cells_checked": len(s["cells"]),
            "formula_and_goal_checks": 4 * len(s["cells"]),
            "status": "validated",
        }
    return data


def reproduce(out, cases, workers):
    out.mkdir(parents=True, exist_ok=True)
    folder = out / "cross_model"
    m = make_model(folder)
    results = {"status": "running", "suites": {}, "independent": {}}

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(results, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    for case in cases:
        r = request(m, case)
        v = synthesize(folder, r)
        assert v["status"] == "complete"
        v["geometry_checks"] = validate_geometry(v)
        results["suites"][case] = v
        (out / (case + "_request.json")).write_text(
            json.dumps(r, indent=2, sort_keys=True) + "\n"
        )
        odd = None
        if case == "fixed":
            oddreq = request(m, case, 25)
            odd = synthesize(folder, oddreq)
            assert odd["status"] == "complete"
            results["suites"]["fixed_exact25"] = odd
            for c in v["cells"]:
                p = point(c["representative"])
                for q in c["queries"]:
                    assert (q["status"] == "sat") == expected_fixed(q["name"], p), (
                        p,
                        q["name"],
                        q["status"],
                    )
            (out / "fixed_exact25_request.json").write_text(
                json.dumps(oddreq, indent=2, sort_keys=True) + "\n"
            )
        save()
        print(
            case,
            len(v["cells"]),
            "cells",
            v["counts"],
            "geometry validated; reference checks starting",
            flush=True,
        )
        tasks = []
        for c in v["cells"]:
            p = c["representative"]
            other = locate(odd["cells"], p) if odd else None
            tasks.append((folder, r, c, p, False, other, False))
        for idx, p in enumerate(
            [
                ("1/2", "3/2"),
                ("1/2", "5/2"),
                ("1", "2"),
                ("1", "3"),
                ("4/3", "17/6"),
                ("9/4", "7/3"),
            ]
        ):
            c = locate(v["cells"], p)
            other = locate(odd["cells"], p) if odd else None
            tasks.append(
                (folder, r, c, p, True, other, idx in (0, 1) and case == "fixed")
            )
        results["independent"][case] = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for check in pool.map(check_task, tasks):
                results["independent"][case].append(check)
                if len(results["independent"][case]) % 10 == 0:
                    print(
                        case,
                        len(results["independent"][case]),
                        "reference points validated",
                        flush=True,
                    )
                    save()
        save()
        print(case, "complete", len(tasks), "reference points", flush=True)
    (out / "analytic_conditions.json").write_text(
        json.dumps(compact_checks(results), indent=2, sort_keys=True) + "\n"
    )
    results["status"] = "validated"
    save()
    with (out / "cells.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "case",
                "cell",
                "dimension",
                "d",
                "f",
                "closure_vertices",
                "query",
                "formula",
                "status",
                "worlds",
                "eligible_roots",
                "satisfying_roots",
            ]
        )
        for case, v in results["suites"].items():
            for c in v["cells"]:
                for q in c["queries"]:
                    w.writerow(
                        [
                            case,
                            c["id"],
                            c["dimension"],
                            *c["representative"],
                            json.dumps(c["closure_vertices"]),
                            q["name"],
                            q["formula"],
                            q["status"],
                            c["worlds"],
                            c["eligible_roots"],
                            q["satisfying_roots"],
                        ]
                    )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--case", choices=CASE_ASSIGNMENTS, action="append")
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    d = reproduce(a.output, a.case or list(CASE_ASSIGNMENTS), a.workers)
    print(
        "validated",
        sum(len(v) for v in d["independent"].values()),
        "points;",
        sum(c["queries_checked"] for v in d["independent"].values() for c in v),
        "reference queries",
        flush=True,
    )
