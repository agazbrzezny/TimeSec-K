"""Reachable discrete-world quotient and exact rational execution evidence.
Clocks hidden; observations are term sets and decision memory. A positive
modal explanation is a checked summary, not a standalone proof certificate.
"""

from collections import defaultdict
from fractions import Fraction as Q
from math import lcm
from kp_source_interpreter import atom, phase
from kp_source_normalization import render
from kp_epistemic_partitions import (
    PartitionIndex,
    parse,
    MAX_WORLDS,
    MAX_ALLOWED_WORLDS,
)


def vocabulary(src):
    out = {
        0: "Intruder derives " + src.policy["target_term"],
        1: "All sessions completed normally",
    }
    for i, slot in enumerate(
        sorted(src.checks, key=lambda s: tuple(map(int, s.split(":"))))
    ):
        for j, label in enumerate(
            (
                "foreign ciphertext accepted",
                "foreign ciphertext rejected for age",
                "normal response accepted",
                "foreign ciphertext rejected for deadline",
            )
        ):
            out[2 + 4 * i + j] = f"Session/step {slot}: {label}"
    for p, label, _, _ in binding_atoms(src):
        out[p] = label
    return out


def binding_atoms(src):
    start = 2 + 4 * len(src.checks)
    rows = []
    # Allocate completion atoms before variable-size memory inventories so
    # these IDs remain aligned across shape/nonce variants of the same model.
    for sid in sorted({i for i, j in src.bindings}):
        rows.append(
            (
                start + len(rows),
                f"Session {sid}: bound suffix completed with foreign payload",
                None,
                sid,
            )
        )
    if "binding_ends" in src.policy:
        for sid, st in src.bindings:
            end = src.binding_ends[sid, st]
            rows.append(
                (
                    start + len(rows),
                    f"Session {sid}: binding {st}-{end} completed with foreign payload",
                    None,
                    (sid, st),
                )
            )
    for sid, st, old in src.bindings.values():
        vals = sorted(set(src.binding_variants[sid, st].values()))
        for j in range(st, src.binding_ends[sid, st]):
            a = src.rows[sid, j]["receiver"]
            slot = f"{sid}:{j}:binding"
            for v in vals:
                rows.append(
                    (
                        start + len(rows),
                        f"{a} records binding {slot} = {v}",
                        a,
                        (slot, v),
                    )
                )
    return rows


def atoms(src, s, rows=None):
    result = []
    target = atom(src.policy["target_term"])
    if target not in src.universe:
        raise ValueError("Unknown target")
    if target in s.terms[src.ai["I"]]:
        result.append(0)
    if all(p == phase("ready", src.m + 1) for p in s.phases) and not any(
        src.foreign_binding(s, i, j) for i, j in src.bindings
    ):
        result.append(1)
    for i, slot in enumerate(
        sorted(src.checks, key=lambda s: tuple(map(int, s.split(":"))))
    ):
        sid, st = map(int, slot.split(":"))
        stage, step, branch, reason = s.phases[sid - 1]
        if step > st:
            # In a bound suffix the original acceptance remains observable
            # as a persistent execution fact, with correct vs foreign value.
            result.append(
                2
                + 4 * i
                + (
                    0
                    if src.is_binding(sid, st) and src.foreign_binding(s, sid, st)
                    else 2
                )
            )
        if (
            stage == "terminal"
            and step == st
            and branch >= 0
            and src.term(sid, st, branch) != src.rows[sid, st]["term"]
        ):
            if reason in ("accept", "age", "timeout"):
                result.append(2 + 4 * i + {"accept": 0, "age": 1, "timeout": 3}[reason])
    for p, _, a, fact in (binding_atoms(src) if rows is None else rows):
        if a is None:
            if isinstance(fact, tuple):
                sid, st = fact
                step = s.phases[sid - 1][1]
                if step > src.binding_ends[sid, st] and src.foreign_binding(s, sid, st):
                    result.append(p)
            else:
                sid = fact
                stage, step, branch, _ = s.phases[sid - 1]
                if (
                    stage == "ready"
                    and step == src.m + 1
                    and any(
                        src.foreign_binding(s, i, j)
                        for i, j in src.bindings
                        if i == sid
                    )
                ):
                    result.append(p)
        elif fact in s.memory[src.ai[a]]:
            result.append(p)
    return result


def state_key(s):
    return (
        s.phases,
        tuple(tuple(sorted(map(render, t))) for t in s.terms),
        tuple(tuple(sorted(m)) for m in s.memory),
    )


def describe(src, s):
    return {
        "phases": [list(p) for p in s.phases],
        "atoms": ["p" + str(x) for x in atoms(src, s)],
        "observations": {
            a: {
                "terms": sorted(map(render, s.terms[j])),
                "decisions": dict(sorted(s.memory[j])),
            }
            for j, a in enumerate(src.agents)
        },
    }


def path_for(graph, k, state):
    node = graph["representatives"][k, state]
    path = []
    while graph["parents"][node] is not None:
        node, ev = graph["parents"][node]
        path.append(ev)
    return tuple(reversed(path))


def collect(src, path):
    s = src.initial
    origins = {}
    constraints = []
    steps = []
    for k, ev in enumerate(path, 1):
        matches = [a for a in src.actions(s) if a[0] == ev]
        if len(matches) != 1:
            raise ValueError("Ambiguous or invalid witness event")
        _, dst, gs, gen = matches[0]
        for name, op, b in gs:
            if name not in origins or op not in ("<=", ">"):
                raise ValueError("Invalid witness guard")
            j = origins[name]
            constraints.append(
                (j, k, Q(b), False) if op == "<=" else (k, j, -Q(b), True)
            )
        if set(gen) & origins.keys():
            raise ValueError("Repeated generation")
        origins.update({name: k for name in gen})
        steps.append((ev, dst, gs, gen))
        s = dst
    return steps, constraints


def schedule(src, path):
    """Independent timestamp Bellman-Ford, strict rational constraints.
    Scale by denominator LCM, then perturb strict edges by 1/(n+2).
    """
    steps, cs = collect(src, path)
    n = len(path)
    den = lcm(*(b.denominator for _, _, b, _ in cs)) * (n + 2)
    edges = [(j, j - 1, -1) for j in range(1, n + 1)] + [
        (u, v, int(b * den) - int(strict)) for u, v, b, strict in cs
    ]
    d = [0] * (n + 1)
    for _ in range(n + 1):
        changed = False
        for u, v, b in edges:
            if d[v] > d[u] + b:
                d[v] = d[u] + b
                changed = True
        if not changed:
            break
    else:
        raise ValueError("Infeasible witness path")
    times = [Q(t - d[0], den) for t in d]
    rows = []
    origins = {}
    for k, (ev, dst, gs, gen) in enumerate(steps, 1):
        guards = [
            {
                "clock": name,
                "age": str(times[k] - origins[name]),
                "operator": op,
                "limit": str(b),
            }
            for name, op, b in gs
        ]
        rows.append(
            {
                "event": list(ev),
                "time": str(times[k]),
                "delay": str(times[k] - times[k - 1]),
                "guards": guards,
                "generated": list(gen),
            }
        )
        if src.bindings and ev[2] in ("send", "receive", "inject"):
            rows[-1]["message"] = render(src.term(ev[0], ev[1], ev[3]))
        origins.update({name: times[k] for name in gen})
    final = verify_schedule(src, rows)
    if final != (steps[-1][1] if steps else src.initial):
        raise RuntimeError("Witness final state mismatch")
    return rows, final


def verify_schedule(src, rows):
    """Replay exported certificate from scratch; never use DBM or BF."""
    s = src.initial
    prev = Q(0)
    origins = {}
    for row in rows:
        ev = tuple(row["event"])
        t = Q(row["time"])
        d = Q(row["delay"])
        if t <= prev or t - prev != d:
            raise ValueError("Nonpositive or inconsistent delay")
        matches = [a for a in src.actions(s) if a[0] == ev]
        if len(matches) != 1:
            raise ValueError("Invalid event")
        _, s, gs, gen = matches[0]
        checks = []
        for name, op, b in gs:
            age = t - origins[name]
            if not ((op == "<=" and age <= b) or (op == ">" and age > b)):
                raise ValueError("Guard violated")
            checks.append(
                {"clock": name, "age": str(age), "operator": op, "limit": str(b)}
            )
        if (
            row["guards"] != checks
            or row["generated"] != list(gen)
            or set(gen) & origins.keys()
        ):
            raise ValueError("Certificate metadata mismatch")
        if (
            src.bindings
            and ev[2] in ("send", "receive", "inject")
            and row.get("message") != render(src.term(ev[0], ev[1], ev[3]))
        ):
            raise ValueError("Certificate message mismatch")
        origins.update({name: t for name in gen})
        prev = t
    return s


class Analysis:
    def __init__(self, src, layers, depth=None, *, max_worlds=MAX_WORLDS):
        if depth is not None and (type(depth) is not int or depth < 0):
            raise ValueError("Invalid action cut")
        if type(max_worlds) is not int or not 1 <= max_worlds <= MAX_ALLOWED_WORLDS:
            raise ValueError("Invalid modal world cap")
        self.src = src
        self.depth = depth
        self.vocabulary = vocabulary(src)
        self.cuts = defaultdict(list)
        for k, ss in sorted(layers.items()):
            if depth is None or k <= depth:
                for s in ss:
                    self.cuts[s].append(k)
        if len(self.cuts) > max_worlds:
            raise ValueError("Modal world cap exceeded; no verdict")
        self.states = sorted(self.cuts, key=state_key)
        self.roots = frozenset(
            i
            for i, s in enumerate(self.states)
            if depth is None or depth in self.cuts[s]
        )
        rows = binding_atoms(src)
        self.worlds = [
            {
                "observations": {
                    a: (s.terms[j], s.memory[j]) for j, a in enumerate(src.agents)
                },
                "atoms": atoms(src, s, rows),
            }
            for s in self.states
        ]
        self.index = PartitionIndex(
            self.worlds, src.agents, self.vocabulary, max_worlds, extended_cap=True
        )

    def query(self, formula, graph=None):
        ast = parse(formula)
        truth = self.index.evaluate(ast)
        hits = self.roots & truth
        r = {
            "status": "reachable" if hits else "unreachable",
            "worlds": len(self.states),
            "roots": len(self.roots),
            "satisfying_roots": len(hits),
        }
        if graph is not None and hits:
            root = min(
                hits,
                key=lambda i: (
                    (
                        self.depth
                        if self.depth is not None
                        else self.cuts[self.states[i]][0]
                    ),
                    i,
                ),
            )
            r["witness"] = self.explain(root, ast, graph)
        return r

    def explain(self, root, ast, graph):
        idx = self.index
        worlds = {}
        budget = 256
        truncated = False

        def materialize(i):
            if i in worlds:
                return
            s = self.states[i]
            k = self.depth if i == root and self.depth is not None else self.cuts[s][0]
            rows, final = schedule(self.src, path_for(graph, k, s))
            if final != s:
                raise RuntimeError("Witness does not reach epistemic world")
            worlds[i] = {
                "id": i,
                "action_cut": k,
                **describe(self.src, s),
                "execution": rows,
                "schedule_verified": True,
            }

        def visit(i, a):
            nonlocal budget, truncated
            if budget <= 0:
                truncated = True
                return {"omitted": True}
            budget -= 1
            materialize(i)
            yes = i in idx.evaluate(a)
            kind = a[0]
            r = {"world": i, "truth": yes, "kind": kind}
            if kind == "atom":
                r["atom"] = "p" + str(a[1])
            elif kind == "not":
                r["children"] = [visit(i, a[1])]
            elif kind in ("and", "or"):
                r["children"] = [visit(i, a[1]), visit(i, a[2])]
            else:
                op, group, child = a[1:]
                ct = idx.evaluate(child)
                r.update(operator=op, group=list(group))
                if yes:
                    if op == "C":
                        ids = idx.components(tuple(sorted(group)))
                        alts = {j for j, x in enumerate(ids) if x == ids[i]}
                    elif op == "E":
                        alts = set().union(
                            *(
                                set(idx.partition((a,))[0][idx.partition((a,))[1][i]])
                                for a in group
                            )
                        )
                    else:
                        cl, keys = idx.partition(tuple(sorted(group)))
                        alts = set(cl[keys[i]])
                    r.update(
                        alternatives_checked=len(alts),
                        falsifying_alternatives=0,
                        summary_only=True,
                    )
                    r["children"] = [visit(i, child)]
                else:
                    path = idx.counterexample(op, group, i, ct)
                    links = []
                    for u, v in zip(path, path[1:]):
                        same = [
                            a
                            for a in group
                            if self.worlds[u]["observations"][a]
                            == self.worlds[v]["observations"][a]
                        ]
                        if not same or (op == "D" and len(same) != len(group)):
                            raise RuntimeError("Invalid epistemic edge")
                        links.append({"from": u, "to": v, "agents": same})
                    # No silent truncation of a path. Explicitly omit if too large.
                    if (
                        len(path) > 256
                        or len(set(path) - worlds.keys()) + len(worlds) > 256
                    ):
                        truncated = True
                        r["path_omitted"] = len(path)
                    else:
                        for j in path:
                            materialize(j)
                        r.update(path=path, links=links)
                    r["children"] = [visit(path[-1], child)]
            return r

        tree = visit(root, ast)
        return {
            "root": root,
            "worlds": list(worlds.values()),
            "explanation": tree,
            "truncated": truncated,
            "scope": "Checked execution witnesses and modal counterexample paths; positive universal claims summarize the complete quotient, not standalone proof certificates.",
        }
