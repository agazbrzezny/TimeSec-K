#!/usr/bin/env python3
"""Reproduce sampled timing grids; compare with full DBM and matrix reference."""

import _paths  # noqa: F401
from pathlib import Path
import argparse, csv, json, tempfile
from kp_parameter_sweep import Model, compile_point, evaluate
from kp_clock_zones import Exploration
from kp_live_clocks import LiveClockExploration
from kp_epistemic_partitions import PartitionAnalysis
from reproduce_kp_epistemic_partitions import MatrixReference, compare_matrix
from reproduce_kp_clock_zones import compare_paths

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "evidence/kp_received_age_2026-12-05/reproduction"
REPORTS = ROOT / "evidence/kp_timing_observations_2026-12-05/reproduction/both_reports"
SLOT = "2:2"


def req(
    folder, queries, deadlines=(0, 1, 3, 5), ages=(0, 1, 3, 5), depth=None, trace=True
):
    return dict(
        model=folder.name,
        scenario="honest",
        slot=SLOT,
        deadlines=list(deadlines),
        ages=list(ages),
        queries=queries,
        depth_mode="all" if depth is None else "exact",
        depth=depth,
        trace=trace,
        max_zones=20000,
    )


def suite(folder):
    m = Model(folder)
    props = m.meta["kp_knowledge"]["properties"]
    record = json.loads((folder / "record.json").read_text())
    normal = record["kp_experiment"]["completion_atoms"]["2"]
    decisions = m.meta["active_delivery"]["decisions"]
    old = next(d for d in decisions if d["message"] == "<KA,Nonce#1>")
    honest = next(d for d in decisions if d["delivery_label"] == 4)
    reach = lambda p: f"EF({p})"
    ignorance = lambda p, a, q: f"EF({p} & ~K[{a}]({q}))"
    cases = [
        (
            "wrong_acceptance",
            reach(old["accepted_atom"]),
            lambda d, f: d > 0 and f > 0 and old["outcome"] == "accept",
        ),
        ("normal_completion", reach(normal), lambda d, f: d > 0 and f > 0),
        (
            "matching_age_rejection",
            reach(honest["age_reject_atom"]),
            lambda d, f: d > f,
        ),
    ]
    if old["outcome"] == "accept":
        p = old["age_reject_atom"]
        cases.extend([("old_age_rejection", reach(p), lambda d, f: d > 0)])
        if "A:timing:2:2:received_age:fail" in props:
            flag = props["A:timing:2:2:received_age:fail"]
            cases.extend(
                [
                    (
                        "old_age_origin_unknown",
                        ignorance(p, "A", p),
                        lambda d, f: d > f,
                    ),
                    (
                        "own_age_report_unknown",
                        ignorance(p, "A", flag),
                        lambda d, f: False,
                    ),
                    (
                        "other_age_report_unknown",
                        ignorance(p, "B", flag),
                        lambda d, f: d > 0,
                    ),
                    (
                        "common_age_report_unknown",
                        f"EF({p} & ~C[A,B]({flag}))",
                        lambda d, f: d > 0,
                    ),
                ]
            )
        else:
            flag = props["A:decision:2:2:reject"]
            cases.extend(
                [
                    (
                        "old_deadline_rejection",
                        reach(old["timeout_atom"]),
                        lambda d, f: True,
                    ),
                    (
                        "old_age_origin_unknown",
                        ignorance(p, "A", p),
                        lambda d, f: d > 0,
                    ),
                    (
                        "own_rejection_unknown",
                        ignorance(p, "A", flag),
                        lambda d, f: False,
                    ),
                ]
            )
    else:
        p = old["rejected_atom"]
        flag = props["A:decision:2:2:reject"]
        cases.extend(
            [
                ("old_content_rejection", reach(p), lambda d, f: True),
                ("old_raw_receipt", reach(old["receipt_atom"]), lambda d, f: True),
                ("own_rejection_unknown", ignorance(p, "A", flag), lambda d, f: False),
            ]
        )
    return cases


def compare_point(folder, cell, request, *, paths=False):
    with tempfile.TemporaryDirectory() as td:
        m = compile_point(folder, cell["policy"], Path(td))
        assert m.digest == cell["model_sha256"]
        assert m.meta_digest == cell["metadata_sha256"]
        full = Exploration(m)
        a = PartitionAnalysis(full, request["depth"])
        ref = MatrixReference(a.worlds, m.agents, m.declared)
        checks = 0
        live = LiveClockExploration(m)
        b = PartitionAnalysis(live, request["depth"])
        assert {(loc, n) for loc, _, n in full.nodes} == {
            (loc, n) for loc, _, n in live.nodes
        }
        assert {
            (
                full.nodes[i][0],
                full.nodes[i][2],
                lab,
                full.nodes[j][0],
                full.nodes[j][2],
            )
            for i, lab, j in full.edges
        } == {
            (
                live.nodes[i][0],
                live.nodes[i][2],
                lab,
                live.nodes[j][0],
                live.nodes[j][2],
            )
            for i, lab, j in live.edges
        }
        assert {a.locs[i] for i in a.eligible} == {b.locs[i] for i in b.eligible}
        assert len(a.worlds) == cell["worlds"]
        assert len(a.eligible) == cell["eligible_roots"]
        for q in cell["queries"]:
            r = a.query(q["formula"], include_witness=False)
            checks += compare_matrix(a, ref, q["formula"], r)
            live_truth = b.query(q["formula"], include_witness=False)["truth_values"]
            assert dict(zip(a.locs, r["truth_values"])) == dict(zip(b.locs, live_truth))
            assert ("sat" if r["status"] == "reachable" else "unsat") == q["status"]
            assert r["satisfying_root_count"] == q["result"]["satisfying_root_count"]
            if q["status"] == "sat" and request["trace"]:
                assert q["result"]["root_witness"]["audit"]["status"] == "validated"
                for w in q["result"].get("epistemic_counterexamples", []):
                    assert w["falsifying_witness"]["audit"]["status"] == "validated"
        result = {
            "deadline": cell["deadline"],
            "max_age": cell["max_age"],
            "full_zones": len(full.nodes),
            "location_depth_and_edges": "identical",
            "world_values_checked": checks,
            "queries": len(cell["queries"]),
        }
        if paths:
            result["path_enumeration"] = compare_paths(full)
        return result


def reproduce(out):
    out.mkdir(parents=True, exist_ok=True)
    data = {"status": "running", "suites": {}, "independent": {}}

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    for folder in (BASE / "shape_both", BASE / "nonce_both", REPORTS):
        cases = suite(folder)
        r = req(folder, [f for _, f, _ in cases])
        m = Model(folder)
        v = evaluate(folder, r, m.digest)
        assert v["status"] == "complete", v
        for cell in v["cells"]:
            for q, (name, formula, expected) in zip(cell["queries"], cases):
                assert q["formula"] == formula and q["status"] == (
                    "sat" if expected(cell["deadline"], cell["max_age"]) else "unsat"
                ), (folder.name, cell["deadline"], cell["max_age"], name, q["status"])
                q["name"] = name
        data["suites"][folder.name] = v
        data["independent"][folder.name] = []
        save()
        for cell in v["cells"]:
            paths = folder == REPORTS and (cell["deadline"], cell["max_age"]) in {
                (0, 0),
                (1, 1),
                (1, 3),
                (3, 1),
            }
            data["independent"][folder.name].append(
                compare_point(folder, cell, r, paths=paths)
            )
            save()
        print(folder.name, len(v["cells"]), v["counts"], flush=True)
    # Odd cut is a positive-delay endpoint after the corresponding action count.
    cases = suite(REPORTS)
    r = req(REPORTS, [cases[0][1], cases[4][1]], (1, 3), (1, 3), 19)
    v = evaluate(REPORTS, r, Model(REPORTS).digest)
    assert v["status"] == "complete"
    data["exact_odd"] = v
    data["independent"]["exact_odd"] = [
        compare_point(REPORTS, c, r) for c in v["cells"]
    ]
    for c in v["cells"]:
        for q in c["queries"]:
            if q["status"] == "sat":
                assert q["result"]["root_witness"]["native_cut_depth"] == 19
    data["status"] = "validated"
    save()
    with (out / "grid.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "case",
                "deadline",
                "max_age",
                "query",
                "formula",
                "status",
                "worlds",
                "eligible_roots",
                "satisfying_roots",
                "model_sha256",
            ]
        )
        for name, v in data["suites"].items():
            for c in v["cells"]:
                for q in c["queries"]:
                    w.writerow(
                        [
                            name,
                            c["deadline"],
                            c["max_age"],
                            q["name"],
                            q["formula"],
                            q["status"],
                            c["worlds"],
                            c["eligible_roots"],
                            q["result"]["satisfying_root_count"],
                            c["model_sha256"],
                        ]
                    )
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    d = reproduce(a.output)
    print(
        "Validated",
        sum(len(c["queries"]) for s in d["suites"].values() for c in s["cells"]),
        "full queries plus odd-cut checks",
    )
