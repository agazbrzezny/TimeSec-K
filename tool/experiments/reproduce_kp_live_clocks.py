#!/usr/bin/env python3
"""Differential validation of live-clock projection on the full prior corpus.

Compare projected unions in both directions, location/depth labelled edges,
all modal truth values and exact-cut/full query answers. Larger newly compiled
cases are separately reported; native comparisons are optional and explicit.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, csv, hashlib, json, os, platform, statistics, time
from collections import defaultdict
from pathlib import Path
from kp_clock_zones import Model
from kp_zone_antichain import AntichainExploration, included
from kp_live_clocks import LiveClockExploration, project
from reproduce_kp_clock_zones import ROOT, SUITES
from reproduce_kp_zone_antichain import verify_query, query
from reproduce_kp_three_sessions import request, compile_case, native_reach


def verify_projected_cover(full, reduced):
    groups_a = defaultdict(list)
    groups_b = defaultdict(list)
    for loc, zone, n in full.nodes:
        indices = [0, *(c + 1 for c in reduced.live(loc)), full.model.clocks + 1]
        groups_a[loc, n].append(project(zone, indices))
    for loc, zone, n in reduced.nodes:
        groups_b[loc, n].append(zone)
    assert groups_a.keys() == groups_b.keys(), "Location/depth mismatch"
    for key, a in groups_a.items():
        b = groups_b[key]
        assert all(
            any(included(x, y) for y in b) for x in a
        ), "Uncovered original projection"
        assert all(
            any(included(y, x) for x in a) for y in b
        ), "Spurious reduced projection"
        assert not any(
            included(x, y) for i, x in enumerate(b) for j, y in enumerate(b) if i != j
        ), "Non-maximal retained zone"

    def edges(e):
        return {
            (e.nodes[i][0], e.nodes[i][2], lab, e.nodes[j][0], e.nodes[j][2])
            for i, lab, j in e.edges
        }

    ea = edges(full)
    assert ea == edges(reduced), "Projected edge mismatch"
    for i in range(len(reduced.nodes)):
        reduced.point_witness(i)
    return {
        "status": "validated",
        "baseline_zones": len(full.nodes),
        "retained_zones": len(reduced.nodes),
        "location_depth_pairs": len(groups_a),
        "projected_label_edges": len(ea),
        "point_witness_checks": len(reduced.nodes),
    }


def compare_case(folder, name, queries, repeats=0):
    m = Model(folder)
    runs = []
    old = new = None
    for rep in range(max(1, repeats)):
        methods = [("antichain", AntichainExploration), ("live", LiveClockExploration)]
        for method, cls in methods if rep % 2 == 0 else methods[::-1]:
            t = time.perf_counter()
            e = cls(m, 100000)
            dt = time.perf_counter() - t
            runs.append({"repeat": rep + 1, "method": method, "seconds": dt})
            if method == "live":
                new = e
            else:
                old = e
    checks = verify_projected_cover(old, new)
    answers = []
    for q in queries:
        v = verify_query(old, new, q["formula"], q["depth"], q.get("expected"))
        v.pop("result")
        answers.append({**q, **v})
    r = {
        "name": name,
        "model_sha256": m.digest,
        "source_sha256": m.source_digest,
        "observation_sha256": m.obs_digest,
        "metadata_sha256": m.meta_digest,
        "clocks": m.clocks,
        "old_zones": len(old.nodes),
        "new_zones": len(new.nodes),
        "locations": len(new.representatives),
        "old_dbm_cells": sum(len(z) ** 2 for _, z, _ in old.nodes),
        "new_dbm_cells": new.summary()["stored_dbm_cells"],
        "live_clock_histogram": new.summary()["live_clock_histogram"],
        "coverage": checks,
        "queries": answers,
        "timings": runs,
        "old_median_s": statistics.median(
            r["seconds"] for r in runs if r["method"] == "antichain"
        ),
        "new_median_s": statistics.median(
            r["seconds"] for r in runs if r["method"] == "live"
        ),
    }
    print(
        name,
        r["old_zones"],
        "->",
        r["new_zones"],
        "seconds",
        round(r["old_median_s"], 3),
        "->",
        round(r["new_median_s"], 3),
        flush=True,
    )
    return r


def large_case(out, rule, native=False):
    folder = out / ("large_shape" if rule == "ciphertext_shape" else "large_nonce")
    completion = compile_case(folder, request(4, True, rule))
    m = Model(folder)
    t = time.perf_counter()
    e = LiveClockExploration(m, 20000)
    dt = time.perf_counter() - t
    for i in range(len(e.nodes)):
        e.point_witness(i)
    a = m.meta["active_delivery"]
    p = m.meta["kp_knowledge"]["properties"]
    weak = rule == "ciphertext_shape"
    queries = []
    native_rows = []

    def check(name, formula, depth, expected, native_check=False):
        v = query(e, formula, depth, True)
        status = "sat" if v["status"] == "reachable" else "unsat"
        assert status == expected, (name, status, expected)
        for k in ("witness", "root_witness", "falsifying_witness"):
            if k in v:
                assert v[k]["audit"]["status"] == "validated"
        q = {
            "test": name,
            "formula": formula,
            "depth": depth,
            "expected": expected,
            "status": status,
            "result": v,
        }
        queries.append(q)
        if native and native_check:
            native_rows.append(
                {
                    "test": name,
                    "formula": formula,
                    "depth": depth,
                    "result": native_reach(folder, q),
                }
            )
        return v

    for sid, atom in completion.items():
        check("normal_completion_" + sid, f"EF({atom})", None, "sat")
    for sid in (1, 2):
        d = next(x for x in a["decisions"] if x["message"] == f"<KA,Nonce#{sid}>")
        old = d["accepted_atom"]
        check(
            f"origin{sid}_accept",
            f"EF({old})",
            18,
            "sat" if weak else "unsat",
            sid == 1,
        )
        if weak:
            path = next(
                x
                for x in a["binding_paths"]
                if x["bound_value"] == f"Nonce#{sid}" and x["next_step"] == 4
            )
            check(
                f"origin{sid}_propagation",
                f'EF({path["completion_atom"]})',
                26,
                "sat",
                sid == 1,
            )
            check(
                f"origin{sid}_age_reject",
                f'EF({d["age_reject_atom"]})',
                18,
                "sat",
                sid == 1,
            )
            check(
                f"origin{sid}_B_knows_binding",
                f'EF({path["completion_atom"]} & ~K[B]({p[f"B:binding:3:3:Nonce#{sid}"]}))',
                26,
                "unsat",
            )
            check(
                f"origin{sid}_A_may_not_know_binding",
                f'EF({path["completion_atom"]} & ~K[A]({p[f"B:binding:3:3:Nonce#{sid}"]}))',
                26,
                "sat",
            )
        else:
            check(
                f"origin{sid}_reject", f'EF({d["rejected_atom"]})', 18, "sat", sid == 1
            )
            assert not any(
                x["bound_value"] == f"Nonce#{sid}" for x in a.get("binding_paths", [])
            )
    print(folder.name, len(e.nodes), len(e.representatives), round(dt, 3), flush=True)
    return {
        "case": folder.name,
        "analysis": e.summary(),
        "exploration_s": dt,
        "point_witness_checks": len(e.nodes),
        "queries": queries,
        "native_queries": native_rows,
        "full_modal_status": "not_run: location cap 1500; bounded modal checks at k=26 only",
    }


def reproduce(out, repeats=3, native=False):
    out.mkdir(parents=True, exist_ok=False)
    r = {
        "status": "running",
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "models": [],
        "large": [],
    }

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(r, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    for suite in SUITES:
        folder = ROOT / "evidence" / suite
        arch = json.loads((folder / "verified_results.json").read_text())
        assert arch["status"] == "validated"
        for case, info in arch["models"].items():
            assert (
                hashlib.sha256((folder / case / "model.nta").read_bytes()).hexdigest()
                == info["model_sha256"]
            )
            qs = [
                {
                    "test": q["test"],
                    "formula": q["formula"],
                    "depth": d,
                    "expected": expected,
                }
                for q in arch["queries"]
                if q["case"] == case
                for d, expected in ((q["bound"], q["status"]), (None, None))
            ]
            r["models"].append(
                compare_case(folder / case, suite.split("/")[0] + "/" + case, qs)
            )
            save()
    three = ROOT / "evidence/kp_three_sessions_2026-12-05"
    arch = json.loads((three / "verified_results.json").read_text())
    assert arch["status"] == "validated"
    for case, info in arch["models"].items():
        assert (
            hashlib.sha256((three / case / "model.nta").read_bytes()).hexdigest()
            == info["analysis"]["model_sha256"]
        )
        qs = [
            {
                "test": q["test"],
                "formula": q["formula"],
                "depth": q["depth"],
                "expected": q["status"],
            }
            for q in arch["queries"]
            if q["case"] == case
        ]
        r["models"].append(compare_case(three / case, "three/" + case, qs, repeats))
        save()
    scale = ROOT / "evidence/kp_benchmark_2026-12-05/scaling"
    arch = json.loads((scale / "benchmark.json").read_text())
    for q in arch["queries"]:
        folder = ROOT / q["folder"]
        for f, d in q["hashes"].items():
            assert hashlib.sha256((folder / f).read_bytes()).hexdigest() == d
        r["models"].append(
            compare_case(
                folder,
                q["id"],
                [
                    {
                        "test": q["id"],
                        "formula": q["formula"],
                        "depth": q["bound"],
                        "expected": q["expected"],
                    }
                ],
                repeats,
            )
        )
        save()
    for rule in ("ciphertext_shape", "session_nonce"):
        r["large"].append(large_case(out, rule, native))
        save()
    r["status"] = "validated"
    save()
    fields = [
        "name",
        "clocks",
        "locations",
        "old_zones",
        "new_zones",
        "old_dbm_cells",
        "new_dbm_cells",
        "old_median_s",
        "new_median_s",
    ]
    with (out / "scaling.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(r["models"])
    return r


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--native", action="store_true")
    a = p.parse_args()
    if not 1 <= a.repeats <= 10:
        p.error("Repetitions outside 1..10")
    r = reproduce(a.output, a.repeats, a.native)
    print(
        "Validated",
        len(r["models"]),
        "baseline models;",
        sum(len(m["queries"]) for m in r["models"]),
        "comparisons;",
        sum(len(x["queries"]) for x in r["large"]),
        "new queries",
    )
