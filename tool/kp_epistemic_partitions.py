#!/usr/bin/env python3
"""Exact partition-indexed K/E/D/C over complete reachable KP locations.

Supports EF(phi) with propositional and nested epistemic phi, not temporal
nesting. Uses the existing audited LiveClockExploration. No relation matrix.
"""

from __future__ import annotations
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import re
from kp_clock_zones import Model, SCOPE
from kp_live_clocks import LiveClockExploration

MAX_WORLDS = 20000
MAX_ALLOWED_WORLDS = 50000  # explicit opt-in; legacy default unchanged
TOKEN = re.compile(r"\s*(p[0-9]+|EF|[KEDC]|[A-Za-z][A-Za-z0-9_]*|[~&|(),\[\]])")


def parse(formula):
    """Strict grammar; ~ > & > |. A single outer EF is required."""
    if not isinstance(formula, str) or len(formula) > 8192:
        raise ValueError("Formula size outside limit")
    formula = formula.strip()
    ts = []
    pos = 0
    while pos < len(formula):
        match = TOKEN.match(formula, pos)
        if not match:
            raise ValueError(f"Unexpected formula character at {pos}")
        ts.append(match[1])
        pos = match.end()
        if len(ts) > 256:
            raise ValueError("Formula token cap exceeded; no verdict")
    i = 0

    def peek():
        return ts[i] if i < len(ts) else None

    def take(expected=None):
        nonlocal i
        t = peek()
        if t is None or (expected is not None and t != expected):
            raise ValueError(f'Expected {expected or "token"}, got {t}')
        i += 1
        return t

    def unary():
        t = take()
        if t == "~":
            return ("not", unary())
        if t == "(":
            x = disj()
            take(")")
            return x
        if re.fullmatch(r"p[0-9]+", t):
            return ("atom", int(t[1:]))
        if t in ("K", "E", "D", "C"):
            take("[")
            group = [take()]
            while peek() == ",":
                take(",")
                group.append(take())
            take("]")
            take("(")
            x = disj()
            take(")")
            return ("modal", t, tuple(group), x)
        raise ValueError("Expected atom, Boolean or epistemic expression")

    def conj():
        x = unary()
        while peek() == "&":
            take("&")
            x = ("and", x, unary())
        return x

    def disj():
        x = conj()
        while peek() == "|":
            take("|")
            x = ("or", x, conj())
        return x

    try:
        take("EF")
        take("(")
        ast = disj()
        take(")")
    except RecursionError as exc:
        raise ValueError("Formula nesting limit exceeded; no verdict") from exc
    if peek() is not None:
        raise ValueError("Trailing formula tokens")
    return ast


class PartitionIndex:
    def __init__(
        self, worlds, agents, declared, max_worlds=MAX_WORLDS, *, extended_cap=False
    ):
        if type(max_worlds) is not int or not 1 <= max_worlds <= (
            MAX_ALLOWED_WORLDS if extended_cap else MAX_WORLDS
        ):
            raise ValueError("Invalid modal world cap")
        if not 1 <= len(worlds) <= max_worlds:
            raise ValueError("Modal world cap exceeded or empty universe; no verdict")
        self.worlds = worlds
        self.agents = tuple(agents)
        self.declared = frozenset(declared)
        if not self.agents or len(set(self.agents)) != len(self.agents):
            raise ValueError("Invalid agents")
        self.universe = frozenset(range(len(worlds)))
        self.classes = {}
        self.keys = {}
        self.memo = {}
        self.cc = {}
        self.atoms = defaultdict(set)
        for i, w in enumerate(worlds):
            if set(w["observations"]) != set(self.agents):
                raise ValueError("Incomplete observation map")
            if not set(w["atoms"]) <= self.declared:
                raise ValueError("Undeclared world atom")
            for p in w["atoms"]:
                self.atoms[p].add(i)
        for a in self.agents:
            self.partition((a,))

    def group(self, op, members):
        if (
            op not in ("K", "E", "D", "C")
            or not members
            or len(set(members)) != len(members)
            or not set(members) <= set(self.agents)
            or (op == "K" and len(members) != 1)
        ):
            raise ValueError("Invalid epistemic operator or group")
        return tuple(sorted(members))

    def partition(self, group):
        group = tuple(group)
        if group not in self.classes:
            keys = tuple(
                tuple(w["observations"][a] for a in group) for w in self.worlds
            )
            classes = defaultdict(list)
            for i, k in enumerate(keys):
                classes[k].append(i)
            self.classes[group] = dict(classes)
            self.keys[group] = keys
        return self.classes[group], self.keys[group]

    def components(self, group):
        if group not in self.cc:
            parent = list(range(len(self.worlds)))
            size = [1] * len(parent)

            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            for a in group:
                for bucket in self.partition((a,))[0].values():
                    for i in bucket[1:]:
                        x, y = find(bucket[0]), find(i)
                        if x == y:
                            continue
                        if size[x] < size[y]:
                            x, y = y, x
                        parent[y] = x
                        size[x] += size[y]
            self.cc[group] = tuple(find(i) for i in range(len(parent)))
        return self.cc[group]

    def modal_truth(self, op, members, truth):
        group = self.group(op, members)
        bad = self.universe - truth
        if op == "C":
            ids = self.components(group)
            failed = {ids[i] for i in bad}
            return frozenset(i for i, k in enumerate(ids) if k not in failed)
        if op == "E":
            good = self.universe
            for a in group:
                good = good & self.modal_truth("K", (a,), truth)
            return good
        _, keys = self.partition(group)
        failed = {keys[i] for i in bad}
        return frozenset(i for i, k in enumerate(keys) if k not in failed)

    def evaluate(self, ast):
        if ast not in self.memo:
            kind = ast[0]
            if kind == "atom":
                if ast[1] not in self.declared:
                    raise ValueError(f"Unknown proposition p{ast[1]}")
                truth = frozenset(self.atoms[ast[1]])
            elif kind == "not":
                truth = self.universe - self.evaluate(ast[1])
            elif kind == "and":
                truth = self.evaluate(ast[1]) & self.evaluate(ast[2])
            elif kind == "or":
                truth = self.evaluate(ast[1]) | self.evaluate(ast[2])
            elif kind == "modal":
                truth = self.modal_truth(ast[1], ast[2], self.evaluate(ast[3]))
            else:
                raise ValueError("Unknown syntax node")
            self.memo[ast] = truth
        return self.memo[ast]

    def counterexample(self, op, members, start, child_truth):
        """One shortest epistemic path, expanding each class at most once."""
        group = self.group(op, members)
        if start in self.modal_truth(op, group, child_truth):
            raise ValueError("Knowledge holds at start")
        if start not in child_truth:
            return [start]
        if op in ("K", "D"):
            groups = [group]
        else:
            groups = [(a,) for a in group]
        prev = {start: None}
        expanded = set()
        todo = deque([start])
        end = None
        while todo:
            j = todo.popleft()
            if j not in child_truth:
                end = j
                break
            if op != "C" and j != start:
                continue
            for g in groups:
                classes, keys = self.partition(g)
                key = keys[j]
                tag = (g, key)
                if tag in expanded:
                    continue
                expanded.add(tag)
                for nxt in classes[key]:
                    if nxt not in prev:
                        prev[nxt] = j
                        todo.append(nxt)
        if end is None:
            raise RuntimeError("No falsifying world for failed knowledge")
        path = [end]
        while prev[path[-1]] is not None:
            path.append(prev[path[-1]])
        return list(reversed(path))

    def stats(self):
        return {
            "worlds": len(self.worlds),
            "agents": len(self.agents),
            "class_memberships": sum(
                sum(map(len, c.values())) for c in self.classes.values()
            ),
            "partition_count": len(self.classes),
            "common_component_vectors": len(self.cc),
            "common_component_entries": sum(map(len, self.cc.values())),
            "cached_subformulas": len(self.memo),
        }


class PartitionAnalysis:
    """One complete or exact-cut alternative universe, reusable across queries."""

    def __init__(self, exploration, depth=None, max_worlds=MAX_WORLDS):
        if depth is not None and (type(depth) is not int or depth < 0):
            raise ValueError("Invalid exact cut depth")
        self.exploration = exploration
        self.depth = depth
        m = exploration.model
        alternatives = (
            exploration.representatives
            if depth is None
            else {
                loc: i
                for loc, i in exploration.representatives.items()
                if exploration.nodes[i][2] <= depth // 2
            }
        )
        self.roots = (
            alternatives if depth is None else exploration.by_count.get(depth // 2, {})
        )
        self.locs = list(alternatives)
        self.nodes = list(alternatives.values())
        self.eligible = frozenset(
            i for i, loc in enumerate(self.locs) if loc in self.roots
        )
        self.worlds = [
            dict(
                id=i,
                locations=list(loc),
                atoms=m.atoms(loc),
                observations={a: loc[c] for a, c in m.agents.items()},
            )
            for i, loc in enumerate(self.locs)
        ]
        self.index = PartitionIndex(self.worlds, m.agents, m.declared, max_worlds)

    def query(self, formula, *, include_witness=True, include_worlds=False):
        ast = parse(formula)
        idx = self.index
        e = self.exploration
        truth = idx.evaluate(ast)
        eligible = self.eligible & truth
        r = dict(
            scope=SCOPE,
            method="observation_partitions",
            formula=formula,
            depth=self.depth,
            depth_mode="all" if self.depth is None else "exact",
            status="reachable" if eligible else "unreachable",
            world_count=len(self.worlds),
            eligible_root_count=len(self.eligible),
            satisfying_root_count=len(eligible),
            truth_values=[i in truth for i in range(len(self.worlds))],
            stats=idx.stats(),
        )
        if include_worlds:
            r["worlds"] = [
                {**w, "root_eligible": i in self.eligible}
                for i, w in enumerate(self.worlds)
            ]
        if not eligible:
            return r
        root = min(eligible, key=lambda i: (e.nodes[self.roots[self.locs[i]]][2], i))
        r["root_world"] = root
        if include_witness:
            # The audit validates execution; formula truth is evaluated separately above.
            r["root_witness"] = e.witness(
                self.roots[self.locs[root]],
                odd=self.depth is not None and self.depth % 2 == 1,
            )
            if r["root_witness"]["audit"]["status"] != "validated":
                raise RuntimeError("Root witness audit failed; no verdict")

        def negated_modal_conjuncts(x):
            if x[0] == "and":
                yield from negated_modal_conjuncts(x[1])
                yield from negated_modal_conjuncts(x[2])
            elif x[0] == "not" and x[1][0] == "modal":
                yield x[1]

        witnesses = []
        for _, op, group, child in negated_modal_conjuncts(ast):
            child_truth = idx.evaluate(child)
            path = idx.counterexample(op, group, root, child_truth)
            end = path[-1]
            links = [
                [
                    a
                    for a in group
                    if self.worlds[x]["observations"][a]
                    == self.worlds[y]["observations"][a]
                ]
                for x, y in zip(path, path[1:])
            ]
            if (
                end in child_truth
                or any(not l or (op == "D" and len(l) != len(group)) for l in links)
                or (op != "C" and len(path) > 2)
            ):
                raise RuntimeError("Invalid epistemic witness; no verdict")
            w = dict(
                operator=op,
                group=list(group),
                world_path=path,
                equal_observers=links,
                falsifying_world=end,
                child_ast=child,
            )
            if include_witness:
                w["falsifying_witness"] = e.witness(self.nodes[end])
                if w["falsifying_witness"]["audit"]["status"] != "validated":
                    raise RuntimeError("Alternative witness audit failed; no verdict")
            witnesses.append(w)
        if witnesses:
            r["epistemic_counterexamples"] = witnesses
        return r


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model_folder", type=Path)
    p.add_argument("--formula", required=True)
    p.add_argument("--depth", type=int)
    p.add_argument("--max-zones", type=int, default=20000)
    p.add_argument("--max-worlds", type=int, default=MAX_WORLDS)
    p.add_argument("--output", type=Path)
    p.add_argument("--no-witness", action="store_true")
    a = p.parse_args()
    e = LiveClockExploration(Model(a.model_folder), a.max_zones)
    result = PartitionAnalysis(e, a.depth, a.max_worlds).query(
        a.formula, include_witness=not a.no_witness, include_worlds=bool(a.output)
    )
    data = {"analysis": e.summary(), "result": result}
    if a.output:
        a.output.write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k
                not in (
                    "worlds",
                    "truth_values",
                    "root_witness",
                    "epistemic_counterexamples",
                )
            },
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
