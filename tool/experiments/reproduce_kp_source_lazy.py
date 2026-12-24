#!/usr/bin/env python3
"""Reproduce source-lazy scaling and compare small graphs with full compiled DBM."""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from kp_source_interpreter import source_from_request
from kp_source_lazy import explore, run
from reproduce_kp_source_interpreter import Adapter
from kp_clock_zones import Model, Exploration
from project_import import import_project, model_dir

ROOT = Path(__file__).resolve().parents[2]


def reproduce(output, large=False):
    report = {"cases": {}, "differential": {}, "compiled_dbm_differential": {}}

    def save():
        output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

    def request(name):
        return json.loads((ROOT / f"examples/kp_source_lazy/{name}.json").read_text())

    for n in (1, 2, 3):
        req = request(f"fresh_{n}")
        src = source_from_request(req)
        old = src.explore()
        g = explore(src)
        assert (
            old["layers"] == g["layers"]
            and old["edges"] == g["edges"]
            and set(old["paths"]) == set(g["first"])
        )
        report["differential"][str(n)] = {
            "prefixes": old["prefixes"],
            "worlds": len(g["first"]),
            "edges": len(g["edges"]),
            "status": "validated",
        }
        key = import_project({**req, "key_policy": json.dumps(req["key_policy"])}, {})[
            "model"
        ]
        folder = model_dir(key)
        try:
            m = Model(folder)
            e = Exploration(m, 20000)
            a = Adapter(src, m)
            expected = {
                (k, a.location(s), a.events[ev], a.location(t))
                for k, s, ev, t in g["edges"]
            }
            actual = {
                (e.nodes[i][2], e.nodes[i][0], lab, e.nodes[j][0])
                for i, lab, j in e.edges
            }
            assert expected == actual and {
                k: {a.location(s) for s in ss} for k, ss in g["layers"].items()
            } == {k: set(v) for k, v in e.by_count.items()}
            assert {a.location(s) for s in g["first"]} == set(e.representatives)
            for s in g["first"]:
                a.world(s)
            report["compiled_dbm_differential"][str(n)] = {
                "status": "validated",
                "states": len(g["first"]),
                "edges": len(expected),
                "dbm_zones": len(e.nodes),
                "source_model_sha256": m.digest,
            }
        finally:
            shutil.rmtree(folder)
        save()
    cases = [
        (name, name, 100000, 1000000)
        for name in (
            "fresh_4",
            "fresh_5",
            "fresh_6",
            "one_message_6",
            "one_message_8",
            "one_message_10",
        )
    ]
    if large:
        cases.append(("one_message_10_retry", "one_message_10", 180000, 2000000))
    for name, file, nodes, edges in cases:
        try:
            r = run(request(file), max_nodes=nodes, max_edges=edges)
        except ValueError as ex:
            r = {"status": "unknown", "error": str(ex)}
        report["cases"][name] = r
        save()
        print(name, r["status"], r.get("reachable_worlds", r.get("error")), flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--large",
        action="store_true",
        help="Also run 10-session retry with larger memory/work caps",
    )
    a = p.parse_args()
    reproduce(a.output, a.large)
