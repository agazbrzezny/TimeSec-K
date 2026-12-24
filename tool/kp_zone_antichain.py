#!/usr/bin/env python3
"""Exact layered DBM inclusion reduction for the audited finite KP fragment.

The retained zones are real path zones, not widened or convex-hull zones.
Within each (location tuple, action count), retain maximal zones under
inclusion before expanding the next layer. Cover edges are existential
projected edges, not exact transitions into every point of the cover zone.
Concrete witnesses always follow the original generating parent.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
import json
from pathlib import Path
from kp_clock_zones import (
    Exploration,
    Model,
    ZERO,
    delay_positive,
    constrain,
    guard_constraints,
    reset,
)


def included(a, b):
    """For nonempty canonical DBMs, a subseteq b iff a_ij <= b_ij."""
    return all(x <= y for r, s in zip(a, b) for x, y in zip(r, s))


def insert_maximal(bucket, zone, parent):
    """Return False for a covered zone; otherwise remove covered entries."""
    if any(included(zone, old) for old, _ in bucket):
        return False
    bucket[:] = [(old, p) for old, p in bucket if not included(old, zone)]
    bucket.append((zone, parent))
    return True


class AntichainExploration(Exploration):
    def __init__(self, model, max_zones=20000):
        if type(max_zones) is not int or not 1 <= max_zones <= 100000:
            raise ValueError("Invalid symbolic state cap")
        self.model = model
        dim = model.clocks + 2
        initial = ((0,) * model.components, tuple((ZERO,) * dim for _ in range(dim)), 0)
        self.nodes = [initial]
        self.parent = [None]
        self.edges = []
        self.representatives = {initial[0]: 0}
        self.by_count = defaultdict(dict, {0: {initial[0]: 0}})
        self.blocked = 0
        self.feasible_successors = 0
        self.peak_layer_zones = 1
        current = [0]
        while current:
            buckets = defaultdict(list)
            # Keep the original feasible successor zones until coverage is
            # resolved; never use cover edges to reconstruct a timed witness.
            outgoing = []
            for i in current:
                loc, zone, count = self.nodes[i]
                pre = delay_positive(zone)
                if pre is None:
                    raise RuntimeError(
                        "Positive delay unavailable in invariant-free model"
                    )
                for move in model.moves(loc):
                    enabled = constrain(
                        pre,
                        [
                            g
                            for c, op, b in move.guards
                            for g in guard_constraints(c, op, b)
                        ],
                    )
                    if enabled is None:
                        self.blocked += 1
                        continue
                    after = reset(enabled, {c + 1 for c in move.resets} | {dim - 1})
                    self.feasible_successors += 1
                    # Explicit work cap, in addition to retained-node cap.
                    if len(outgoing) >= max(100000, 20 * max_zones):
                        raise ValueError(
                            "Symbolic successor work cap exceeded; no verdict"
                        )
                    outgoing.append((i, move, after))
                    insert_maximal(buckets[move.destination], after, (i, move))
            size = sum(map(len, buckets.values()))
            if len(self.nodes) + size > max_zones:
                raise ValueError("Symbolic zone cap exceeded; no verdict")
            self.peak_layer_zones = max(self.peak_layer_zones, size)
            current = []
            covers = defaultdict(list)
            for loc, bucket in buckets.items():
                for zone, parent in bucket:
                    j = len(self.nodes)
                    depth = self.nodes[parent[0]][2] + 1
                    self.nodes.append((loc, zone, depth))
                    self.parent.append(parent)
                    current.append(j)
                    covers[loc].append(j)
                    self.representatives.setdefault(loc, j)
                    self.by_count[depth].setdefault(loc, j)
            for i, move, after in outgoing:
                j = next(
                    j
                    for j in covers[move.destination]
                    if included(after, self.nodes[j][1])
                )
                self.edges.append((i, move.label, j))
        self.max_count = max(self.by_count)

    def summary(self):
        result = super().summary()
        result.update(
            reduction="layered_exact_dbm_inclusion",
            symbolic_edge_semantics="existential cover edges; generating parents used for witnesses",
            feasible_successors=self.feasible_successors,
            covered_successors=self.feasible_successors - len(self.nodes) + 1,
            peak_layer_zones=self.peak_layer_zones,
        )
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model_folder", type=Path)
    p.add_argument("--root", type=int, required=True)
    p.add_argument("--depth", type=int)
    p.add_argument("--target", type=int)
    p.add_argument("--operator", choices=["K", "E", "D", "C"])
    p.add_argument("--group", default="")
    p.add_argument("--negated", action="store_true")
    p.add_argument("--max-zones", type=int, default=20000)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    e = AntichainExploration(Model(a.model_folder), a.max_zones)
    if a.operator:
        r = e.modal(a.root, a.target, a.operator, tuple(a.group), a.negated, a.depth)
    else:
        if a.target is not None or a.group or a.negated:
            p.error("Modal arguments require an operator")
        r = e.reach(a.root, a.depth)
    data = {"analysis": e.summary(), "result": r}
    if a.output:
        a.output.write_text(
            json.dumps(data, indent=2, allow_nan=False, sort_keys=True) + "\n"
        )
    print(
        json.dumps(
            {
                "analysis": data["analysis"],
                "result": {
                    k: v
                    for k, v in r.items()
                    if k
                    not in (
                        "witness",
                        "root_witness",
                        "falsifying_witness",
                        "truth_values",
                        "worlds",
                    )
                },
            },
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
