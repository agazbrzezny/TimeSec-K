#!/usr/bin/env python3
"""Reproduce exact sign regions and validate every representative independently."""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, copy, csv, hashlib, json, tempfile
from pathlib import Path
from kp_parameter_synthesis import Model, synthesize, locate, typed_template, D, F
from kp_parameter_sweep import compile_point
from kp_clock_zones import Exploration
from kp_live_clocks import LiveClockExploration
from kp_epistemic_partitions import PartitionAnalysis
from reproduce_kp_epistemic_partitions import MatrixReference, compare_matrix
from reproduce_kp_clock_zones import compare_paths
from reproduce_kp_parameter_sweep import BASE, REPORTS, suite

CASES = {
    "shape_both": BASE / "shape_both",
    "nonce_both": BASE / "nonce_both",
    "both_reports": REPORTS,
}


def request(folder, depth=None):
    queries = {name: f for name, f, _ in suite(folder)}
    goals = {
        "available_without_wrong_acceptance": {
            "normal_completion": "sat",
            "wrong_acceptance": "unsat",
        }
    }
    if folder == CASES["nonce_both"]:
        goals["available_replay_rejected_and_known"] = {
            **goals["available_without_wrong_acceptance"],
            "old_content_rejection": "sat",
            "own_rejection_unknown": "unsat",
        }
    else:
        goals["available_and_known_old_age_origin"] = {
            "normal_completion": "sat",
            "old_age_rejection": "sat",
            "old_age_origin_unknown": "unsat",
        }
        goals["combined"] = dict(
            goals["available_without_wrong_acceptance"],
            **goals["available_and_known_old_age_origin"],
        )
    return {
        "slot": "2:2",
        "queries": queries,
        "goals": goals,
        "depth_mode": "all" if depth is None else "exact",
        "depth": depth,
        "trace": True,
        "max_zones": 20000,
    }


def loc_depth(e):
    return {(loc, n) for loc, _, n in e.nodes}


def edges(e):
    return {
        (e.nodes[i][0], e.nodes[i][2], lab, e.nodes[j][0], e.nodes[j][2])
        for i, lab, j in e.edges
    }


def digest(data):
    return hashlib.sha256(
        json.dumps(sorted(data), separators=(",", ":")).encode()
    ).hexdigest()


def check_point(folder, cell, r, d, f, reference=None):
    base = Model(folder)
    policy = copy.deepcopy(base.meta["kp_knowledge"]["key_policy"])
    policy[D][r["slot"]] = d
    policy[F][r["slot"]] = f
    with tempfile.TemporaryDirectory() as td:
        m = compile_point(folder, policy, Path(td))
        assert typed_template(m, r["slot"]) == typed_template(base, r["slot"])
        representative = (d, f) == (
            cell["representative"]["deadline"],
            cell["representative"]["max_age"],
        )
        if representative:
            assert (
                m.digest == cell["model_sha256"]
                and m.meta_digest == cell["metadata_sha256"]
            )
        full = Exploration(m)
        live = LiveClockExploration(m)
        ld = loc_depth(full)
        ed = edges(full)
        assert ld == loc_depth(live) and ed == edges(live)
        independent = compare_paths(full)
        a = PartitionAnalysis(full, r["depth"])
        b = PartitionAnalysis(live, r["depth"])
        ref = MatrixReference(a.worlds, m.agents, m.declared)
        assert set(a.locs) == set(b.locs) and {a.locs[i] for i in a.eligible} == {
            b.locs[i] for i in b.eligible
        }
        truths = {}
        checked = 0
        audits = 0
        for q in cell["queries"]:
            x = a.query(q["formula"], include_witness=False)
            y = b.query(q["formula"], include_witness=False)
            checked += compare_matrix(a, ref, q["formula"], x)
            truth = {loc for loc, v in zip(a.locs, x["truth_values"]) if v}
            assert truth == {loc for loc, v in zip(b.locs, y["truth_values"]) if v}
            assert ("sat" if x["status"] == "reachable" else "unsat") == q["status"]
            assert x["satisfying_root_count"] == q["result"]["satisfying_root_count"]
            truths[q["name"]] = truth
            if representative and q["status"] == "sat" and r["trace"]:
                assert q["result"]["root_witness"]["audit"]["status"] == "validated"
                audits += 1
                if r["depth"] is not None:
                    assert q["result"]["root_witness"]["native_cut_depth"] == r["depth"]
                for w in q["result"].get("epistemic_counterexamples", []):
                    assert w["falsifying_witness"]["audit"]["status"] == "validated"
                    audits += 1
        snap = (ld, ed, set(a.locs), {a.locs[i] for i in a.eligible}, truths)
        if reference is not None:
            assert snap == reference, (
                "different snapshot within a sign cell",
                folder.name,
                d,
                f,
            )
        return {
            "deadline": d,
            "max_age": f,
            "region": cell["id"],
            "representative": representative,
            "model_sha256": m.digest,
            "metadata_sha256": m.meta_digest,
            "location_depth_sha256": digest(ld),
            "edge_sha256": digest(ed),
            "locations_depth_count": len(ld),
            "projected_edges": len(ed),
            "worlds": len(a.worlds),
            "truth_sha256": {k: digest(v) for k, v in truths.items()},
            "world_values_checked": checked,
            "queries_checked": len(cell["queries"]),
            "witness_audits": audits,
            "independent_paths": independent,
            "same_cell_snapshot": "identical" if reference is not None else "reference",
        }, snap


def reproduce(out, case_names=None):
    out.mkdir(parents=True, exist_ok=True)
    data = {"status": "running", "suites": {}, "independent": {}}

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    alternates = [(0, 10000), (10000, 0), (1, 10000), (10000, 10000), (10000, 1)]
    for name in case_names or list(CASES):
        folder = CASES[name]
        r = request(folder)
        v = synthesize(folder, r)
        assert v["status"] == "complete"
        assert v["certificate"]["region_count"] == 6
        cases = suite(folder)
        data["suites"][name] = v
        data["independent"][name] = []
        save()
        snapshots = {}
        for c in v["regions"]:
            d, f = c["representative"]["deadline"], c["representative"]["max_age"]
            assert locate(v["regions"], d, f)["id"] == c["id"]
            for q, (n, formula, expected) in zip(c["queries"], cases):
                assert (q["name"], q["formula"], q["status"]) == (
                    n,
                    formula,
                    "sat" if expected(d, f) else "unsat",
                )
            check, snapshots[c["id"]] = check_point(folder, c, r, d, f)
            data["independent"][name].append(check)
            save()
        for d, f in alternates:
            c = locate(v["regions"], d, f)
            check, _ = check_point(folder, c, r, d, f, snapshots[c["id"]])
            data["independent"][name].append(check)
            save()
        print(
            name,
            v["counts"],
            "goals",
            {k: len(g["meets"]) for k, g in v["goals"].items()},
            flush=True,
        )
    if not case_names or "both_reports" in case_names:
        r = request(REPORTS, 19)
        v = synthesize(REPORTS, r)
        assert v["status"] == "complete"
        data["suites"]["both_reports_exact19"] = v
        data["independent"]["both_reports_exact19"] = []
        snapshots = {}
        for c in v["regions"]:
            d, f = c["representative"]["deadline"], c["representative"]["max_age"]
            check, snapshots[c["id"]] = check_point(REPORTS, c, r, d, f)
            data["independent"]["both_reports_exact19"].append(check)
            save()
        for d, f in alternates:
            c = locate(v["regions"], d, f)
            check, _ = check_point(REPORTS, c, r, d, f, snapshots[c["id"]])
            data["independent"]["both_reports_exact19"].append(check)
            save()
        print("both_reports_exact19", v["counts"], flush=True)
    data["status"] = "validated"
    save()
    with (out / "regions.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "case",
                "depth",
                "region",
                "condition",
                "representative_d",
                "representative_f",
                "name",
                "formula",
                "status",
                "worlds",
                "eligible_roots",
                "satisfying_roots",
            ]
        )
        for name, v in data["suites"].items():
            for c in v["regions"]:
                for q in c["queries"]:
                    w.writerow(
                        [
                            name,
                            v["request"]["depth"],
                            c["id"],
                            c["condition"],
                            c["representative"]["deadline"],
                            c["representative"]["max_age"],
                            q["name"],
                            q["formula"],
                            q["status"],
                            c["worlds"],
                            c["eligible_roots"],
                            q["result"]["satisfying_root_count"],
                        ]
                    )
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--case", choices=CASES, action="append")
    a = p.parse_args()
    d = reproduce(a.output, a.case)
    print(
        "Validated",
        sum(len(c["queries"]) for s in d["suites"].values() for c in s["regions"]),
        "representative queries;",
        sum(len(v) for v in d["independent"].values()),
        "independent point checks",
        flush=True,
    )
