#!/usr/bin/env python3
"""Exact backward clock liveness and projected DBM antichains.

Only guards read clocks; local states and propositions do not. Local liveness
is conservative about synchronization. A clock dropped at a location must
be reset before it can become live again. No extrapolation or widening.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
from kp_clock_zones import (
    Model,
    Exploration,
    ZERO,
    INF,
    delay_positive,
    constrain,
    guard_constraints,
    rational_schedule,
)
from kp_zone_antichain import included, insert_maximal


def local_liveness(model):
    """Least fixed point: live(s) includes reads and live(t) minus resets.

    Compute independently on each component, then union at global location.
    Ignoring other components' simultaneous resets is conservative.
    """
    live = defaultdict(set)
    edges = []
    for (c, src), outgoing in model.out.items():
        for dst, guards, resets in outgoing.values():
            edges.append(((c, src), (c, dst), {g[0] for g in guards}, set(resets)))
    changed = True
    while changed:
        changed = False
        for src, dst, reads, writes in edges:
            required = reads | (live[dst] - writes)
            if not required <= live[src]:
                live[src].update(required)
                changed = True
    return {k: frozenset(v) for k, v in live.items()}


def project(zone, indices):
    """Exact existential projection of a nonempty canonical DBM."""
    return tuple(tuple(zone[i][j] for j in indices) for i in indices)


def successor(zone, before, after, move, pre=None):
    """Apply positive delay, guards and resets, then project onto live clocks.

    A newly live clock is initialized by a reset on this very action. Use
    row/column zero directly for reset clocks and the auxiliary clock.
    """
    idx = {c: i + 1 for i, c in enumerate(before)}
    writes = set(move.resets)
    if not {c for c, _, _ in move.guards} <= idx.keys():
        raise RuntimeError("Guard reads a forgotten clock")
    if not set(after) <= idx.keys() | writes:
        raise RuntimeError("Forgotten clock becomes live without reset")
    if pre is None:
        pre = delay_positive(zone)
    if pre is None:
        raise RuntimeError("Positive delay unavailable")
    guards = [
        g for c, op, b in move.guards for g in guard_constraints(idx[c] - 1, op, b)
    ]
    enabled = constrain(pre, guards) if guards else pre
    if enabled is None:
        return None
    # Reset maps a clock's value to zero; duplicated zero row/column imposes
    # equality to zero. A canonical matrix restricted to these indices is
    # canonical and represents the exact image of this assignment.
    mapping = [0] + [0 if c in writes else idx[c] for c in after] + [0]
    return project(enabled, mapping)


class LiveClockExploration(Exploration):
    def __init__(self, model, max_zones=20000):
        if type(max_zones) is not int or not 1 <= max_zones <= 100000:
            raise ValueError("Invalid symbolic state cap")
        self.model = model
        self.local_live = local_liveness(model)
        self._live_cache = {}
        self._move_cache = {}
        loc = (0,) * model.components
        dim = len(self.live(loc)) + 2
        self.nodes = [(loc, tuple((ZERO,) * dim for _ in range(dim)), 0)]
        self.parent = [None]
        self.edges = []
        self.representatives = {loc: 0}
        self.by_count = defaultdict(dict, {0: {loc: 0}})
        self.blocked = 0
        self.feasible_successors = 0
        self.peak_layer_zones = 1
        current = [0]
        while current:
            buckets = defaultdict(list)
            outgoing = []
            for i in current:
                loc, zone, count = self.nodes[i]
                before = self.live(loc)
                pre = delay_positive(zone)
                if loc not in self._move_cache:
                    self._move_cache[loc] = tuple(model.moves(loc))
                for move in self._move_cache[loc]:
                    after = successor(
                        zone, before, self.live(move.destination), move, pre
                    )
                    if after is None:
                        self.blocked += 1
                        continue
                    self.feasible_successors += 1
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

    def live(self, loc):
        if loc not in self._live_cache:
            self._live_cache[loc] = tuple(
                sorted(
                    set().union(
                        *(self.local_live.get((c, s), ()) for c, s in enumerate(loc))
                    )
                )
            )
        return self._live_cache[loc]

    def point_witness(self, node):
        m = self.model
        moves = self.path(node)
        delays = rational_schedule(m.clocks, moves)
        values = [Fraction(0)] * m.clocks
        for dt, move in zip(delays, moves):
            if dt <= 0:
                raise RuntimeError("Nonpositive reconstructed delay")
            values = [v + dt for v in values]
            for c, op, b in move.guards:
                x = values[c]
                if not {
                    "<": x < b,
                    "<=": x <= b,
                    ">": x > b,
                    ">=": x >= b,
                    "=": x == b,
                    "==": x == b,
                }[op]:
                    raise RuntimeError("Reconstructed guard failed")
            for c in move.resets:
                values[c] = Fraction(0)
        loc, zone, _ = self.nodes[node]
        point = [Fraction(0), *(values[c] for c in self.live(loc)), Fraction(0)]
        for i, row in enumerate(zone):
            for j, b in enumerate(row):
                if b == INF:
                    continue
                diff = point[i] - point[j]
                if diff > b // 2 or (diff == b // 2 and not b & 1):
                    raise RuntimeError("Reconstructed point outside projected zone")
        return moves, delays

    def summary(self):
        r = super().summary()
        counts = [len(self.live(loc)) for loc, _, _ in self.nodes]
        r.update(
            reduction="backward_live_clock_projection_and_layered_exact_inclusion",
            initial_live_clocks=list(self.live(self.nodes[0][0])),
            live_clock_histogram={str(i): counts.count(i) for i in sorted(set(counts))},
            max_live_clocks=max(counts),
            mean_live_clocks=sum(counts) / len(counts),
            stored_dbm_cells=sum(len(z) ** 2 for _, z, _ in self.nodes),
            feasible_successors=self.feasible_successors,
            peak_layer_zones=self.peak_layer_zones,
            symbolic_edge_semantics="existential cover edges; generating parents used for witnesses",
        )
        return r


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
    e = LiveClockExploration(Model(a.model_folder), a.max_zones)
    if a.operator:
        r = e.modal(a.root, a.target, a.operator, tuple(a.group), a.negated, a.depth)
    else:
        if a.target is not None or a.group or a.negated:
            p.error("Modal arguments require an operator")
        r = e.reach(a.root, a.depth)
    data = {"analysis": e.summary(), "result": r}
    if a.output:
        a.output.write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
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
