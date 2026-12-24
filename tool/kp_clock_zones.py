#!/usr/bin/env python3
"""Exact DBM exploration for audited, finite, interleaved KP models.

No extrapolation, no widening, no invariants, no joint actions. Each action
is preceded by a strictly positive delay, as in the declared SSTIIS profile.
Acyclic execution components guarantee finitely many action paths. A resource
cap raises an exception instead of producing an incomplete negative verdict.
"""

from __future__ import annotations
import argparse
import copy
from collections import defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re

from kp_finite_knowledge import build
from kp_joint_oracle import audit_singleton
from scenario_tools import parse_nta
from trace_audit import replay
from kp_complete_graph import analyze as analyze_locations, MAX_MODAL_WORLDS

SCOPE = (
    "Exact finite symbolic reachability of the declared acyclic KP "
    "interleaved NTA, with positive delay before each action, "
    "zero initial clocks and empty invariants; no extrapolation. "
    "Epistemic analysis, if requested, uses location observations over "
    "reachable states (asynchronous, clocks hidden). The optional exact "
    "modal cut uses roots at k and alternatives at all cuts 0..k. "
    "No unbounded-session security claim."
)
INF = float("inf")
ZERO = 1  # 2*c + 1 encodes <= c; 2*c encodes < c


def bound(c, strict=False):
    return 2 * c + int(not strict)


def plus(a, b):
    if a == INF or b == INF:
        return INF
    return a + b - ((a & 1) | (b & 1))


def canonical(matrix):
    """Floyd-Warshall closure; None represents an empty zone."""
    m = [list(row) for row in matrix]
    for k in range(len(m)):
        for i in range(len(m)):
            if m[i][k] == INF:
                continue
            for j in range(len(m)):
                v = plus(m[i][k], m[k][j])
                if v < m[i][j]:
                    m[i][j] = v
        if any(m[i][i] < ZERO for i in range(len(m))):
            return None
    return tuple(tuple(r) for r in m)


def constrain(zone, constraints):
    m = [list(row) for row in zone]
    for i, j, b in constraints:
        m[i][j] = min(m[i][j], b)
    return canonical(m)


def delay_positive(zone):
    # Last DBM dimension is an auxiliary clock, reset after every action.
    # Up closure permits delay >= 0; aux > 0 restricts to positive delays.
    m = [list(row) for row in zone]
    for i in range(1, len(m)):
        m[i][0] = INF
    m[0][-1] = min(m[0][-1], bound(0, True))
    return canonical(m)


def reset(zone, indices):
    m = [list(row) for row in zone]
    for i in sorted(indices):
        m[i] = m[0][:]
        for j in range(len(m)):
            m[j][i] = m[j][0]
        m[i][i] = ZERO
    return tuple(tuple(r) for r in m)


def guard_constraints(clock, op, value):
    # source clocks x0,...; DBM index 0 is the constant zero.
    i = clock + 1
    if op in ("<", "<="):
        return [(i, 0, bound(value, op == "<"))]
    if op in (">", ">="):
        return [(0, i, bound(-value, op == ">"))]
    if op in ("=", "=="):
        return [(i, 0, bound(value)), (0, i, bound(-value))]
    raise ValueError("Unsupported operator")


@dataclass(frozen=True)
class Move:
    destination: tuple
    label: int
    participants: tuple
    guards: tuple
    resets: tuple


class Model:
    def __init__(self, folder):
        folder = Path(folder)
        self.text = (folder / "model.nta").read_text()
        obs = (folder / "kp_message.obs").read_text()
        self.meta = json.loads((folder / "observer_metadata.json").read_text())
        if (
            not self.meta.get("active_delivery")
            or self.meta.get("joint_experiment")
            or self.meta.get("joint_steps")
        ):
            raise ValueError("Requires singleton active-delivery KP model")
        kp = self.meta["kp_knowledge"]
        policy = kp.get("key_policy")
        if not isinstance(policy, dict):
            raise ValueError("Explicit finite key policy required")
        expected = build(folder / "model.protoc", policy=policy)

        def semantic_metadata(meta):
            # Two documented prose fields have changed across releases.
            m = copy.deepcopy(meta)
            for k in ("active_delivery", "kp_knowledge"):
                m[k].pop("scope", None)
            return m

        if expected[:2] != (self.text, obs) or semantic_metadata(
            expected[2]
        ) != semantic_metadata(self.meta):
            raise ValueError(
                "Source/policy does not reproduce NTA, observation and semantic metadata"
            )
        self.prose_scope_changed = expected[2] != self.meta
        self.audit = audit_singleton(self.text, obs, self.meta, folder / "model.protoc")
        if self.audit["status"] != "validated":
            raise ValueError("Independent compilation audit failed")
        match = re.findall(r"(?m)^clocks\s+(\d+)\s*$", self.text)
        if len(match) != 1:
            raise ValueError("Requires shared clocks")
        self.clocks = int(match[0])
        if not 1 <= self.clocks <= 16:
            raise ValueError("Clock count outside audited resource limits")
        _, blocks, _ = parse_nta(self.text)
        self.components = len(blocks)
        self.agents = {a: d["component"] for a, d in kp["components"].items()}
        self.env = set(range(self.components)) - set(self.agents.values())
        self.out = defaultdict(dict)
        self.participants = defaultdict(set)
        self.values = []
        self.declared = set()
        for c, (block, edges) in enumerate(blocks):
            locations = re.findall(
                r"(?m)^location\s+(\d+)\s*\n(.*?)^end\s*$", block, re.S | re.M
            )
            if not locations or any(body.strip() for _, body in locations):
                raise ValueError("Nonempty or missing invariants outside scope")
            locs = {int(l) for l, _ in locations}
            if 0 not in locs:
                raise ValueError("Missing initial location")
            v = re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)
            if not v:
                raise ValueError("Missing valuation")
            vals = defaultdict(set)
            for line in v[1].splitlines():
                if line.strip():
                    loc, *ps = map(int, line.split())
                    if loc not in locs:
                        raise ValueError("Unknown valuation location")
                    vals[loc].update(ps)
                    self.declared.update(ps)
            self.values.append(vals)
            for e in edges:
                if (
                    e.src not in locs
                    or e.dst not in locs
                    or e.label <= 0
                    or e.label in self.out[c, e.src]
                ):
                    raise ValueError("Unsupported local edge or nondeterministic label")
                guards = []
                resets = set()
                for line in e.body.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if re.fullmatch(r"reset(?: x\d+)+", line):
                        resets.update(int(t[1:]) for t in line.split()[1:])
                    else:
                        g = re.fullmatch(r"x(\d+)\s*(<=|>=|<|>|==|=)\s*(-?\d+)", line)
                        if not g:
                            raise ValueError("Unsupported clock guard: " + line)
                        guards.append((int(g[1]), g[2], int(g[3])))
                if any(
                    not 0 <= i < self.clocks for i in resets | {g[0] for g in guards}
                ):
                    raise ValueError("Unknown clock")
                self.out[c, e.src][e.label] = (
                    e.dst,
                    tuple(guards),
                    tuple(sorted(resets)),
                )
                self.participants[e.label].add(c)
            if c in self.env:
                # Kahn's algorithm; includes unreachable locations, fail closed.
                succ = defaultdict(set)
                indeg = {i: 0 for i in locs}
                for e in edges:
                    if e.dst not in succ[e.src]:
                        succ[e.src].add(e.dst)
                        indeg[e.dst] += 1
                q = deque(i for i in locs if not indeg[i])
                n = 0
                while q:
                    i = q.popleft()
                    n += 1
                    for j in succ[i]:
                        indeg[j] -= 1
                        if not indeg[j]:
                            q.append(j)
                if n != len(locs):
                    raise ValueError(
                        "Cyclic execution component outside complete exploration scope"
                    )
        if any(len(cs & self.env) != 1 for cs in self.participants.values()):
            raise ValueError(
                "Every action must advance exactly one execution component"
            )
        self.digest = hashlib.sha256(self.text.encode()).hexdigest()
        self.source_digest = hashlib.sha256(
            (folder / "model.protoc").read_bytes()
        ).hexdigest()
        self.obs_digest = hashlib.sha256(obs.encode()).hexdigest()
        self.meta_digest = hashlib.sha256(
            (folder / "observer_metadata.json").read_bytes()
        ).hexdigest()

    def atoms(self, locations):
        return sorted(
            set().union(*(self.values[i][loc] for i, loc in enumerate(locations)))
        )

    def moves(self, locations):
        for label, cs in sorted(self.participants.items()):
            dest = list(locations)
            guards = []
            resets = set()
            for c in sorted(cs):
                t = self.out[c, locations[c]].get(label)
                if t is None:
                    break
                d, g, r = t
                dest[c] = d
                guards.extend(g)
                resets.update(r)
            else:
                yield Move(
                    tuple(dest),
                    label,
                    tuple(sorted(cs)),
                    tuple(guards),
                    tuple(sorted(resets)),
                )


def rational_schedule(clocks, moves):
    """Independent difference-constraint witness in action timestamps.

    For integer bounds and n+1 timestamps, subtract epsilon=1/(n+2) from
    every strict bound. A feasible strict system has no negative integer
    cycle or zero-sum cycle containing a strict edge. Every simple cycle
    has at most n+1 edges, so this rational perturbation preserves feasibility.
    Solve the resulting nonstrict constraints with Bellman-Ford.
    """
    n = len(moves)
    scale = n + 2
    last = [0] * clocks
    edges = []

    def add(i, j, c, strict=False):  # timestamp_i - timestamp_j <= c
        edges.append((j, i, c * scale - int(strict)))

    for t, move in enumerate(moves, 1):
        add(t - 1, t, 0, True)
        for c, op, b in move.guards:
            r = last[c]
            if op in ("<", "<=", "=", "=="):
                add(t, r, b, op == "<")
            if op in (">", ">=", "=", "=="):
                add(r, t, -b, op == ">")
        for c in move.resets:
            last[c] = t
    dist = [0] * (n + 1)
    for _ in range(n + 1):
        changed = False
        for i, j, w in edges:
            if dist[j] > dist[i] + w:
                dist[j] = dist[i] + w
                changed = True
        if not changed:
            break
    else:
        raise ValueError("Infeasible action timestamp constraints")
    return [Fraction(dist[i] - dist[i - 1], scale) for i in range(1, n + 1)]


class Exploration:
    def __init__(self, model, max_zones=20000):
        if type(max_zones) is not int or not 1 <= max_zones <= 100000:
            raise ValueError("Invalid symbolic state cap")
        self.model = model
        dim = model.clocks + 2
        initial = ((0,) * model.components, tuple((ZERO,) * dim for _ in range(dim)), 0)
        self.nodes = [initial]
        self.parent = [None]
        seen = {initial: 0}
        self.edges = []
        self.representatives = {initial[0]: 0}
        self.by_count = defaultdict(dict)
        self.by_count[0][initial[0]] = 0
        self.blocked = 0
        for i, (loc, zone, count) in enumerate(self.nodes):
            pre = delay_positive(zone)
            if pre is None:
                raise RuntimeError("Positive delay unavailable in invariant-free model")
            for move in model.moves(loc):
                guards = [
                    g for c, op, b in move.guards for g in guard_constraints(c, op, b)
                ]
                enabled = constrain(pre, guards)
                if enabled is None:
                    self.blocked += 1
                    continue
                after = reset(enabled, {c + 1 for c in move.resets} | {dim - 1})
                key = (move.destination, after, count + 1)
                if key not in seen:
                    if len(self.nodes) >= max_zones:
                        raise ValueError("Symbolic zone cap exceeded; no verdict")
                    seen[key] = len(self.nodes)
                    self.nodes.append(key)
                    self.parent.append((i, move))
                j = seen[key]
                self.edges.append((i, move.label, j))
                self.representatives.setdefault(move.destination, j)
                self.by_count[count + 1].setdefault(move.destination, j)
        self.max_count = max(self.by_count)

    def path(self, node):
        moves = []
        while self.parent[node] is not None:
            node, move = self.parent[node]
            moves.append(move)
        return list(reversed(moves))

    def point_witness(self, node):
        """Independent timestamp witness for one exact canonical zone."""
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
        point = [Fraction(0), *values, Fraction(0)]
        zone = self.nodes[node][1]
        for i, r in enumerate(zone):
            for j, b in enumerate(r):
                if b == INF:
                    continue
                diff = point[i] - point[j]
                if diff > b // 2 or (diff == b // 2 and not b & 1):
                    raise RuntimeError(
                        "Reconstructed clock point outside symbolic zone"
                    )
        return moves, delays

    def witness(self, node, root=None, odd=False):
        m = self.model
        moves, delays = self.point_witness(node)
        loc = (0,) * m.components

        def row(depth, loc, dt, move=None):
            value = (
                str(dt.numerator)
                if dt.denominator == 1
                else f"(/ {dt.numerator} {dt.denominator})"
            )
            return dict(
                depth=depth,
                locations={str(i + 1): v for i, v in enumerate(loc)},
                actions={
                    str(i + 1): move.label if move and i in move.participants else 0
                    for i in range(m.components)
                },
                time_value=value,
            )

        rows = [row(0, loc, Fraction(0))]
        for dt, move in zip(delays, moves):
            rows.append(row(len(rows), loc, dt))
            loc = move.destination
            rows.append(row(len(rows), loc, Fraction(0), move))
        if odd:
            rows.append(row(len(rows), loc, Fraction(1)))
        if loc != self.nodes[node][0]:
            raise RuntimeError("Witness endpoint mismatch")
        audit = replay(m.text, rows, "sstiis", root, m.meta)
        return {
            "actions": [x.label for x in moves],
            "native_cut_depth": len(rows) - 1,
            "trace": rows,
            "audit": audit,
        }

    def summary(self):
        m = self.model
        return {
            "scope": SCOPE,
            "status": "complete",
            "model_sha256": m.digest,
            "source_sha256": m.source_digest,
            "observation_sha256": m.obs_digest,
            "metadata_sha256": m.meta_digest,
            "local_audit": m.audit,
            "legacy_prose_scope_changed": m.prose_scope_changed,
            "clock_count": m.clocks,
            "symbolic_nodes": len(self.nodes),
            "symbolic_edges": len(self.edges),
            "infeasible_guard_attempts": self.blocked,
            "reachable_location_tuples": len(self.representatives),
            "max_action_count": self.max_count,
            "location_counts_by_action_count": {
                str(k): len(v) for k, v in sorted(self.by_count.items())
            },
        }

    def reach(self, root, depth=None, *, include_witness=True):
        if type(root) is not int or root not in self.model.declared:
            raise ValueError("Unknown proposition")
        if depth is not None and (type(depth) is not int or depth < 0):
            raise ValueError("Invalid exact cut depth")
        candidates = (
            self.representatives if depth is None else self.by_count.get(depth // 2, {})
        )
        node = next(
            (i for loc, i in candidates.items() if root in self.model.atoms(loc)), None
        )
        r = {
            "scope": SCOPE,
            "root": f"p{root}",
            "depth_mode": "all" if depth is None else "exact",
            "depth": depth,
            "status": "reachable" if node is not None else "unreachable",
        }
        if node is not None and include_witness:
            r["witness"] = self.witness(
                node, root, odd=depth is not None and depth % 2 == 1
            )
        return r

    def modal(
        self,
        root,
        target,
        operator,
        members,
        negated=False,
        depth=None,
        *,
        include_witness=True,
    ):
        # For exact modal roots, alternatives include all cuts <= depth.
        # Without depth, all reachable timed states are represented by location.
        m = self.model
        if (
            type(root) is not int
            or root not in m.declared
            or type(target) is not int
            or target not in m.declared
        ):
            raise ValueError("Unknown proposition")
        if depth is not None and (type(depth) is not int or depth < 0):
            raise ValueError("Invalid cut depth")
        if depth is None:
            alternatives = self.representatives
            roots = alternatives
        else:
            alternatives = {
                loc: i
                for loc, i in self.representatives.items()
                if self.nodes[i][2] <= depth // 2
            }
            roots = self.by_count.get(depth // 2, {})
        if len(alternatives) > MAX_MODAL_WORLDS:
            raise ValueError("Modal world cap exceeded; no verdict")
        locs = list(alternatives)
        nodes = list(alternatives.values())
        # A fresh marker encodes root eligibility only, never the target or an observation.
        marker = max(m.declared) + 1
        worlds = []
        for i, loc in enumerate(locs):
            atoms = m.atoms(loc)
            if loc in roots and root in atoms:
                atoms.append(marker)
            worlds.append(
                dict(
                    id=i,
                    locations=list(loc),
                    atoms=atoms,
                    observations={a: loc[c] for a, c in m.agents.items()},
                    shortest_actions=[
                        v.label for v in self.path(roots.get(loc, nodes[i]))
                    ],
                )
            )
        graph = {
            "worlds": worlds,
            "agents": list(m.agents),
            "declared_atoms": sorted(m.declared | {marker}),
        }
        r = analyze_locations(
            graph,
            marker,
            target=target,
            operator=operator,
            members=members,
            negated=negated,
        )
        r.update(
            scope=SCOPE,
            root=f"p{root}",
            depth_mode="all" if depth is None else "exact",
            depth=depth,
            worlds=[
                {
                    **w,
                    "atoms": [p for p in w["atoms"] if p != marker],
                    "root_eligible": marker in w["atoms"],
                    "shortest_actions": [v.label for v in self.path(nodes[i])],
                }
                for i, w in enumerate(worlds)
            ],
        )
        if r["status"] == "reachable" and include_witness:
            r["root_witness"] = self.witness(
                roots[locs[r["root_world"]]],
                root,
                odd=depth is not None and depth % 2 == 1,
            )
            if negated:
                r["falsifying_witness"] = self.witness(nodes[r["falsifying_world"]])
                r["falsifying_actions"] = r["falsifying_witness"]["actions"]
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
    e = Exploration(Model(a.model_folder), a.max_zones)
    if a.operator:
        r = e.modal(a.root, a.target, a.operator, tuple(a.group), a.negated, a.depth)
    else:
        if a.target is not None or a.group or a.negated:
            p.error("Modal arguments require an operator")
        r = e.reach(a.root, a.depth)
    data = {"analysis": e.summary(), "result": r}
    if a.output:
        a.output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print(
        json.dumps(
            {
                "analysis": e.summary(),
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
        )
    )


if __name__ == "__main__":
    main()
