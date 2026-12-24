"""Exact source-level dense-time zones, with asynchronous epistemic queries.
Experimental finite fragment; no widening or unbounded-session claim.
"""

from collections import defaultdict, deque
from fractions import Fraction
from math import lcm
from functools import lru_cache
from kp_clock_zones import ZERO, delay_positive, constrain, reset, guard_constraints
from kp_source_interpreter import source_from_request
from kp_epistemic_partitions import MAX_WORLDS


def explore(
    src,
    max_nodes=50000,
    max_edges=500000,
    *,
    project_clocks=True,
    forget_dead=None,
    cache_actions=False,
):
    if (
        type(max_nodes) is not int
        or max_nodes < 1
        or type(max_edges) is not int
        or max_edges < 1
    ):
        raise ValueError("Invalid caps")
    # Clocks never read by any declared guard are semantically irrelevant.
    # Keep generation history separately; do not identify histories by clock order.
    if forget_dead is None:
        forget_dead = project_clocks
    relevant = set()
    readers = defaultdict(set)
    for slot, rule in src.checks.items():
        sid, st = map(int, slot.split(":"))
        expected = src.rows[sid, st]["term"]
        if slot in src.deadlines:
            relevant.add(expected[2][1])
            readers[expected[2][1]].add((sid, st))
        if slot in src.ages:
            for t in (expected, *src.choices[sid, st][1]):
                if (
                    t[0] == "e"
                    and t[1] == expected[1]
                    and t[2][0] == "a"
                    and (rule == "ciphertext_shape" or t == expected)
                ):
                    relevant.add(t[2][1])
                    readers[t[2][1]].add((sid, st))
    names = sorted(relevant if project_clocks else src.generated)
    clocks = {name: i for i, name in enumerate(names)}
    # DBM bounds use integer parity encoding. Scale rational thresholds once.
    scale = lcm(
        *(
            Fraction(v).denominator
            for v in (*src.deadlines.values(), *src.ages.values())
        )
    )
    n = len(names) + 2
    initial = (0, src.initial, frozenset(), tuple((ZERO,) * n for _ in range(n)))
    seen = {initial}
    queue = deque([initial])
    layers = defaultdict(set, {0: {src.initial}})
    edges = set()
    parents = {initial: None}
    representatives = {(0, src.initial): initial}
    # Actions depend on the discrete state, not on the zone. Keep a bounded
    # cache for repeated visits with different timing histories.
    actions = (
        lru_cache(maxsize=8192)(lambda state: tuple(src.actions(state)))
        if cache_actions
        else src.actions
    )
    while queue:
        node = queue.popleft()
        k, s, generated, z = node
        up = delay_positive(z)
        for ev, t, guards, gen in actions(s):
            if any(
                name not in generated for name, _, _ in guards
            ) or generated.intersection(gen):
                raise ValueError("Invalid generation history")
            cs = [
                c
                for name, op, b in guards
                for c in guard_constraints(clocks[name], op, int(Fraction(b) * scale))
            ]
            zz = constrain(up, cs) if cs else up
            if zz is None:
                continue
            zz = reset(zz, [clocks[g] + 1 for g in gen if g in clocks] + [n - 1])
            history = generated.union(gen)
            if forget_dead:
                # No future guard can read a clock if all its possible reader
                # slots have terminated or passed. Unborn clocks reset on birth.
                # Reset is exact existential projection onto remaining clocks.
                dead = [
                    clocks[name] + 1
                    for name in names
                    if name not in history
                    or not any(
                        t.phases[i - 1][0] != "terminal" and t.phases[i - 1][1] <= j
                        for i, j in readers[name]
                    )
                ]
                zz = reset(zz, dead)
            dst = (k + 1, t, history, zz)
            edges.add((k, s, ev, t))
            layers[k + 1].add(t)
            if len(edges) > max_edges:
                raise ValueError("Edge cap exceeded; no verdict")
            if dst not in seen:
                if len(seen) >= max_nodes:
                    raise ValueError("Zone cap exceeded; no verdict")
                seen.add(dst)
                queue.append(dst)
                parents[dst] = (node, ev)
                representatives.setdefault((k + 1, t), dst)
    return {
        "layers": dict(layers),
        "edges": edges,
        "zone_nodes": len(seen),
        "parents": parents,
        "representatives": representatives,
        "scale": scale,
        "tracked_clocks": names,
        "projected_clocks": project_clocks,
        "forget_dead": forget_dead,
        "action_cache": actions.cache_info()._asdict() if cache_actions else None,
    }


def query(src, g, formula, depth=None, *, witness=False, max_worlds=MAX_WORLDS):
    from kp_timed_evidence import Analysis

    return Analysis(src, g["layers"], depth, max_worlds=max_worlds).query(
        formula, g if witness else None
    )


def main():
    import argparse, json
    from pathlib import Path
    from kp_source_normalization import strict_json

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request", type=Path)
    p.add_argument("--formula", default="EF(p0)")
    p.add_argument("--depth", type=int)
    p.add_argument("--witness", action="store_true")
    p.add_argument("--max-nodes", type=int, default=50000)
    p.add_argument("--max-edges", type=int, default=500000)
    p.add_argument("--max-worlds", type=int, default=MAX_WORLDS)
    a = p.parse_args()
    try:
        src = source_from_request(
            strict_json(a.request.read_text()),
            max_sessions=100,
            max_session_steps=100,
            allow_bindings=True,
        )
        g = explore(src, a.max_nodes, a.max_edges)
        r = query(
            src, g, a.formula, a.depth, witness=a.witness, max_worlds=a.max_worlds
        )
        r.update(
            zone_nodes=g["zone_nodes"],
            edges=len(g["edges"]),
            formula=a.formula,
            action_cut=a.depth,
        )
    except (ValueError, RuntimeError, KeyError, OSError) as exc:
        r = {"status": "unknown", "error": str(exc)}
    print(json.dumps(r, indent=2))
    return 2 if r["status"] == "unknown" else 0


if __name__ == "__main__":
    raise SystemExit(main())
