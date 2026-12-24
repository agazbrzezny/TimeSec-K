#!/usr/bin/env python3
"""Nontrivial E-versus-C witnesses in the complete three-session KP model."""

import _paths  # noqa: F401
import argparse, json
from pathlib import Path
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration
from kp_epistemic_partitions import PartitionAnalysis
from reproduce_kp_epistemic_partitions import (
    MatrixReference,
    compare_matrix,
    verify_hashes,
)
from reproduce_kp_clock_zones import ROOT


def reproduce():
    prior = ROOT / "evidence/kp_live_clocks_2026-12-05"
    m = Model(prior / "large_shape")
    arch = json.loads((prior / "verified_results.json").read_text())
    verify_hashes(
        m, next(r["analysis"] for r in arch["large"] if r["case"] == "large_shape")
    )
    e = LiveClockExploration(m)
    a = PartitionAnalysis(e)
    ref = MatrixReference(a.worlds, m.agents, m.declared)
    props = m.meta["kp_knowledge"]["properties"]
    rows = []
    for key in (
        "A:binding:3:2:Nonce#1",
        "A:binding:3:2:Nonce#2",
        "A:decision:3:2:accept",
    ):
        p = props[key]
        f = f"EF(E[A,B]({p}) & ~C[A,B]({p}))"
        r = a.query(f)
        assert r["status"] == "reachable"
        n = compare_matrix(a, ref, f, r)
        counter = r["epistemic_counterexamples"][0]
        path = counter["world_path"]
        assert len(path) >= 3
        step_worlds = []
        for i in path:
            w = a.worlds[i]
            execution = e.witness(a.nodes[i])
            assert execution["audit"]["status"] == "validated"
            step_worlds.append(
                {
                    "world": w,
                    "execution": execution,
                    "proposition_truth": int(p[1:]) in w["atoms"],
                }
            )
        rows.append(
            dict(
                property=key,
                atom=p,
                world_values_checked=n,
                result=r,
                epistemic_path_worlds=step_worlds,
            )
        )
        print(key, r["satisfying_root_count"], "worlds; path", path, flush=True)
    return dict(
        status="validated",
        model_sha256=m.digest,
        world_count=len(a.worlds),
        queries=rows,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.write_text(
        json.dumps(reproduce(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
