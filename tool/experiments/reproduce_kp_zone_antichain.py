#!/usr/bin/env python3
"""Validate inclusion reduction against exact, unreduced DBM exploration.

Checks cover both directions at every location and action count, projected
labelled edges, every retained path witness, all archived query decisions
and every modal truth value. Timings are warm-process exploration only;
validation, witnesses and formula evaluation are not included.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, csv, hashlib, json, os, platform, statistics, time
from collections import defaultdict
from pathlib import Path
from kp_clock_zones import Exploration, Model
from kp_zone_antichain import AntichainExploration, included
from reproduce_kp_clock_zones import ROOT, SUITES, REACH, MODAL


def verify_cover(full, reduced):
    groups = defaultdict(list)
    for loc, zone, count in reduced.nodes:
        groups[loc, count].append(zone)
    original = set(full.nodes)
    if not set(reduced.nodes) <= original:
        raise AssertionError("Reduced zone is not an original exact path zone")
    if not all(
        any(included(zone, cover) for cover in groups[loc, count])
        for loc, zone, count in full.nodes
    ):
        raise AssertionError("Original reachable valuation is not covered")
    for zones in groups.values():
        if any(
            included(a, b)
            for i, a in enumerate(zones)
            for j, b in enumerate(zones)
            if i != j
        ):
            raise AssertionError("Non-maximal retained zone")

    def projected(e):
        return {
            (e.nodes[i][0], e.nodes[i][2], label, e.nodes[j][0], e.nodes[j][2])
            for i, label, j in e.edges
        }

    edges = projected(full)
    if edges != projected(reduced):
        raise AssertionError("Projected labelled transition mismatch")
    if set(full.representatives) != set(reduced.representatives):
        raise AssertionError("Reachable location mismatch")
    if {n: set(d) for n, d in full.by_count.items()} != {
        n: set(d) for n, d in reduced.by_count.items()
    }:
        raise AssertionError("Exact-cut location mismatch")
    for i in range(len(reduced.nodes)):
        reduced.point_witness(i)
    return {
        "status": "validated",
        "original_zones_covered": len(full.nodes),
        "retained_exact_zones": len(reduced.nodes),
        "retained_witnesses_checked": len(reduced.nodes),
        "location_depth_pairs": len(groups),
        "projected_label_edges": len(edges),
    }


def query(e, formula, depth, witness=False):
    if a := REACH.fullmatch(formula):
        return e.reach(int(a[1]), depth, include_witness=witness)
    if a := MODAL.fullmatch(formula):
        return e.modal(
            int(a[1]),
            int(a[5]),
            a[3],
            tuple(a[4].split(",")),
            bool(a[2]),
            depth,
            include_witness=witness,
        )
    raise ValueError("Unsupported formula " + formula)


def verify_query(full, reduced, formula, depth, expected=None):
    a = query(full, formula, depth)
    b = query(reduced, formula, depth, True)
    for key in (
        "status",
        "eligible_root_count",
        "satisfying_root_count",
        "world_count",
    ):
        if a.get(key) != b.get(key):
            raise AssertionError(f"Query mismatch {formula} {depth} {key}")
    if (
        expected is not None
        and b["status"] != {"sat": "reachable", "unsat": "unreachable"}[expected]
    ):
        raise AssertionError("Archived SSTIIS verdict mismatch")
    n = 0
    if "worlds" in a:

        def signature(r):
            return {
                tuple(w["locations"]): (
                    tuple(w["atoms"]),
                    w["observations"],
                    w["root_eligible"],
                    t,
                )
                for w, t in zip(r["worlds"], r["truth_values"])
            }

        if signature(a) != signature(b):
            raise AssertionError("Modal world truth-value mismatch")
        n = len(a["worlds"])
    witnesses = 0
    for name in ("witness", "root_witness", "falsifying_witness"):
        if name in b:
            if b[name]["audit"]["status"] != "validated":
                raise AssertionError("Witness audit failed")
            witnesses += 1
    if "epistemic_world_path" in b:
        path = b["epistemic_world_path"]
        ws = b["worlds"]
        if int(b["target"][1:]) in ws[path[-1]]["atoms"]:
            raise AssertionError("Counterexample endpoint satisfies target")
        for x, y in zip(path, path[1:]):
            equal = [
                i
                for i in b["group"]
                if ws[x]["observations"][i] == ws[y]["observations"][i]
            ]
            if not equal or (b["operator"] == "D" and len(equal) != len(b["group"])):
                raise AssertionError("Invalid epistemic edge")
    return {
        "formula": formula,
        "depth": depth,
        "status": b["status"],
        "matched": True,
        "modal_world_values_checked": n,
        "query_witnesses_checked": witnesses,
        "result": b,
    }


def measure(m, repeats):
    records = []
    methods = (("original", Exploration), ("antichain", AntichainExploration))
    for r in range(repeats):
        for name, cls in methods if r % 2 == 0 else methods[::-1]:
            t = time.perf_counter()
            e = cls(m)
            dt = time.perf_counter() - t
            records.append(
                {
                    "repeat": r + 1,
                    "method": name,
                    "exploration_s": dt,
                    "zones": len(e.nodes),
                }
            )
            del e
    return {
        "trials": records,
        **{
            name
            + "_median_s": statistics.median(
                r["exploration_s"] for r in records if r["method"] == name
            )
            for name, _ in methods
        },
    }


def reproduce(out, repeats=5):
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "status": "running",
        "scope": "Audited finite acyclic KP models; exact canonical inclusion at equal location and action count. No extrapolation. Timings measure exploration only in one warm Python process with a prevalidated model, alternating order.",
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "logical_cpu_count": os.cpu_count(),
            "antichain_sha256": hashlib.sha256(
                (
                    Path(__file__).resolve().parents[1] / "kp_zone_antichain.py"
                ).read_bytes()
            ).hexdigest(),
        },
        "models": [],
        "queries": [],
        "scaling": [],
        "repeats": repeats,
    }

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    def model_row(m, name, full, reduced):
        return {
            "model": name,
            "model_sha256": m.digest,
            "source_sha256": m.source_digest,
            "observation_sha256": m.obs_digest,
            "metadata_sha256": m.meta_digest,
            "original_zones": len(full.nodes),
            "reduced_zones": len(reduced.nodes),
            "reduction_pct": 100 * (1 - len(reduced.nodes) / len(full.nodes)),
            "locations": len(full.representatives),
            "max_action_count": full.max_count,
            "coverage": verify_cover(full, reduced),
        }

    for suite in SUITES:
        folder = ROOT / "evidence" / suite
        arch = json.loads((folder / "verified_results.json").read_text())
        if arch["status"] != "validated":
            raise ValueError("Historical report incomplete")
        for case, info in arch["models"].items():
            m = Model(folder / case)
            if m.digest != info["model_sha256"]:
                raise ValueError("Archived model hash mismatch")
            name = suite.split("/")[0] + "/" + case
            full = Exploration(m)
            reduced = AntichainExploration(m)
            row = model_row(m, name, full, reduced)
            report["models"].append(row)
            for q in (q for q in arch["queries"] if q["case"] == case):
                if q.get("model_sha256") and q["model_sha256"] != m.digest:
                    raise ValueError("Archived query hash mismatch")
                for depth, expected in ((q["bound"], q["status"]), (None, None)):
                    r = verify_query(full, reduced, q["formula"], depth, expected)
                    report["queries"].append(
                        {
                            "model": name,
                            "test": q["test"],
                            "archived_native": expected,
                            **r,
                        }
                    )
            print(name, row["original_zones"], "->", row["reduced_zones"], flush=True)
            save()
    scaling = ROOT / "evidence/kp_benchmark_2026-12-05/scaling"
    archive = json.loads((scaling / "benchmark.json").read_text())
    for q in archive["queries"]:
        m = Model(ROOT / q["folder"])
        for f, digest in q["hashes"].items():
            if (
                hashlib.sha256((ROOT / q["folder"] / f).read_bytes()).hexdigest()
                != digest
            ):
                raise ValueError("Scaling input hash mismatch")
        full = Exploration(m)
        reduced = AntichainExploration(m)
        row = model_row(m, q["id"], full, reduced)
        row.update(
            steps_per_session=q["steps_per_session"],
            depth=q["bound"],
            query=verify_query(full, reduced, q["formula"], q["bound"], q["expected"]),
            timing=measure(m, repeats),
        )
        report["scaling"].append(row)
        print(
            q["id"],
            row["original_zones"],
            "->",
            row["reduced_zones"],
            row["timing"]["original_median_s"],
            row["timing"]["antichain_median_s"],
            flush=True,
        )
        save()
    report["status"] = "validated"
    save()
    fields = [
        "model",
        "steps_per_session",
        "depth",
        "original_zones",
        "reduced_zones",
        "reduction_pct",
        "locations",
        "original_median_s",
        "antichain_median_s",
    ]
    with (out / "scaling.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in report["scaling"]:
            w.writerow({k: ({**r, **r["timing"]})[k] for k in fields})
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=5)
    a = p.parse_args()
    if not 1 <= a.repeats <= 20:
        p.error("Repetitions outside 1..20")
    r = reproduce(a.output, a.repeats)
    print(
        "Validated",
        len(r["models"]),
        "models and",
        len(r["queries"]),
        "queries; scaling:",
        len(r["scaling"]),
    )
