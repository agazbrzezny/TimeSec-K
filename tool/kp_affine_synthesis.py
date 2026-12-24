#!/usr/bin/env python3
"""Exact bounded affine two-parameter synthesis via timestamp elimination.

Research CLI for audited singleton KP models. A parameter may be shared by
several pre-existing timing checks; all other thresholds remain fixed.
No approximation, no integer grid, no change to the original compiler.
"""

from __future__ import annotations
import argparse
import copy
from collections import defaultdict
from fractions import Fraction as Q
from functools import lru_cache
import hashlib
import itertools
import json
from math import gcd, lcm
from pathlib import Path
import time

from kp_clock_zones import Model, Move, rational_schedule
from kp_epistemic_partitions import PartitionIndex, parse, MAX_WORLDS
from kp_parameter_synthesis import options as old_options, goal_status, strict_json
from kp_parameter_sweep import D, F, validate_formulas

MAX_PREFIXES = 250000
MAX_CELLS = 1000
MAX_LINES = 128
MAX_INEQUALITIES = 20000
SCOPE = (
    "Exact bounded real affine synthesis for audited acyclic singleton KP "
    "NTAs, empty invariants, positive delays, hidden clocks and fixed "
    "observations; two shared parameters assigned to existing thresholds. "
    "Exact rational relative interiors of convex cells, including edges "
    "and points; EF(Boolean/nested epistemic expression), all or exact cut. "
    "Not general PTA synthesis or a claim beyond the supplied box."
)
ZERO = (0, 0, 0)
UNITS = {"d": (1, 0, 0), "f": (0, 1, 0)}
KINDS = {"deadline": D, "max_age": F}


def require_int(x, lo, hi, name):
    if type(x) is not int or not lo <= x <= hi:
        raise ValueError(f"Invalid {name}: require integer in {lo}..{hi}")


def validate_request(req):
    fields = {
        "assignments",
        "box",
        "queries",
        "goals",
        "depth_mode",
        "depth",
        "trace",
        "max_prefixes",
        "max_cells",
    }
    if not isinstance(req, dict) or set(req) != fields:
        raise ValueError(
            "Explicit assignments, box, queries, goals, scope, trace and resource caps required"
        )
    if not isinstance(req["assignments"], dict) or set(req["assignments"]) != set(
        KINDS
    ):
        raise ValueError("Assignments must contain deadline and max_age maps")
    names = set()
    for mapping in req["assignments"].values():
        if not isinstance(mapping, dict) or any(
            not isinstance(s, str) or not isinstance(p, str) or p not in UNITS
            for s, p in mapping.items()
        ):
            raise ValueError("Assignments must map existing slots to d or f")
        names.update(mapping.values())
    if names != set(UNITS):
        raise ValueError("Both d and f must be assigned")
    if not isinstance(req["box"], dict) or set(req["box"]) != set(UNITS):
        raise ValueError("Box must have d and f upper bounds")
    for k, v in req["box"].items():
        require_int(v, 1, 10000, k + " upper bound")
    require_int(req["max_prefixes"], 1, MAX_PREFIXES, "prefix cap")
    require_int(req["max_cells"], 1, MAX_CELLS, "cell cap")
    # Reuse the existing validated named-query and exact-cut request contract.
    old_options(
        {k: req[k] for k in ("queries", "goals", "depth_mode", "depth", "trace")}
        | {"slot": "1:1", "max_zones": 20000}
    )


def template(model, assignments, *, scale=1, units=UNITS):
    """Typed affine rows + normalized metadata. Only audited guard occurrences vary.

    scale is for independently recompiling rational representatives after uniform
    time rescaling; fixed constants normalize back to the original units.
    """
    require_int(scale, 1, 1000000000, "scale")
    fixed = (0,) * len(units)
    meta = copy.deepcopy(model.meta)
    kp, active = meta["kp_knowledge"], meta["active_delivery"]
    policy = kp["key_policy"]
    for kind, field in KINDS.items():
        if not set(assignments[kind]) <= set(policy.get(field, {})):
            raise ValueError("Assignment targets a missing existing " + kind + " check")
    selected = {}
    seen_params = set()

    def add(dec, label_field, info, op, kind):
        slot = f'{dec["session"]}:{dec["step"]}'
        param = assignments[kind].get(slot)
        key = (dec["component"], dec[label_field], int(info["clock"][1:]))
        if key in selected:
            raise ValueError("Ambiguous typed guard")
        value = info["limit"]
        if policy[KINDS[kind]][slot] != value:
            raise ValueError("Guard metadata mismatch")
        aff = units[param] if param else fixed + (Q(value, scale),)
        selected[key] = (op, value, aff)
        if param:
            seen_params.add((kind, slot))

    for dec in active["decisions"]:
        if dec["outcome"] != "accept":
            continue
        d, f = dec.get("deadline"), dec.get("received_age")
        if d:
            add(dec, "decision_label", d, "<=", "deadline")
            add(dec, "timeout_label", d, ">", "deadline")
            if f:
                add(dec, "age_reject_label", d, "<=", "deadline")
        if f:
            add(dec, "decision_label", f, "<=", "max_age")
            add(dec, "age_reject_label", f, ">", "max_age")
    if seen_params != {(kind, slot) for kind, mp in assignments.items() for slot in mp}:
        raise ValueError("Assignment has no content-valid timed decision")
    rows = []
    seen = set()
    label_guards = defaultdict(list)
    env_labels = set()
    for (c, src), outgoing in sorted(model.out.items()):
        for label, (dst, guards, resets) in sorted(outgoing.items()):
            if c in model.env:
                if label in env_labels:
                    raise ValueError(
                        "Multiple execution edges for one label outside scope"
                    )
                env_labels.add(label)
            terms = []
            for clock, op, value in guards:
                key = (c, label, clock)
                if key in selected:
                    want_op, want_value, aff = selected[key]
                    if (
                        key in seen
                        or c not in model.env
                        or (op, value) != (want_op, want_value)
                    ):
                        raise ValueError("Typed guard mismatch")
                    seen.add(key)
                else:
                    aff = fixed + (Q(value, scale),)
                # A guard in an observation automaton could depend on its local
                # source; this compiler has none. Refuse rather than merge it.
                if c not in model.env:
                    raise ValueError("Guard in observation component outside scope")
                if Q(aff[-1]).denominator != 1:
                    raise ValueError("Fixed constant does not normalize to integer")
                aff = tuple(map(int, aff))
                terms.append((clock, op, aff))
                label_guards[label].append((clock, op, aff))
            rows.append((c, src, label, dst, tuple(terms), resets))
    if seen != set(selected):
        raise ValueError("Missing expected typed guard")

    # Normalize only explicitly known limit fields; all other metadata is retained.
    def normal(kind, slot, value):
        param = assignments[kind].get(slot)
        if param:
            return param
        x = Q(value, scale)
        if x.denominator != 1:
            raise ValueError("Fixed limit does not normalize to integer")
        return int(x)

    for kind, field in KINDS.items():
        for slot, value in list(policy.get(field, {}).items()):
            v = normal(kind, slot, value)
            policy[field][slot] = v
            if kind == "deadline":
                active[field][slot]["limit"] = v
            else:
                active[field][slot] = v
    for dec in active["decisions"]:
        slot = f'{dec["session"]}:{dec["step"]}'
        for kind, key in [("deadline", "deadline"), ("max_age", "received_age")]:
            if key in dec:
                dec[key]["limit"] = normal(kind, slot, dec[key]["limit"])
    for section in (kp, active):
        section.pop("scope", None)
    identity = (
        model.source_digest,
        model.obs_digest,
        model.clocks,
        tuple(rows),
        meta,
        [dict(v) for v in model.values],
        model.agents,
        model.declared,
    )
    return identity, dict(label_guards)


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def neg(a):
    return tuple(-x for x in a)


def norm(a):
    g = gcd(*a) or 1
    return tuple(x // g for x in a)


def value(a, p):
    if len(a) != len(p) + 1:
        raise ValueError("Affine dimension mismatch")
    return sum(x * y for x, y in zip(a[:-1], p)) + a[-1]


def canonical_line(a):
    a = norm(a)
    return a if next(x for x in a if x) > 0 else neg(a)


def timestamp_constraints(history, guards, resets, t, zero=ZERO):
    """Nontrivial guards only; strict chronological order is implicit.

    Clocks equal a positive difference t_i-t_last before every action.
    x>=0, x>0 are tautologies. Reset happens after the guards.
    """
    edges = []
    for clock, op, aff in guards:
        j = history[clock]
        if not j < t:
            raise ValueError("Guard timestamp is not before action")
        if aff == zero and op in (">=", ">"):
            continue
        if op in ("<", "<=", "==", "="):
            edges.append((j, t, aff, op == "<"))
        if op in (">", ">=", "==", "="):
            edges.append((t, j, neg(aff), op == ">"))
    last = list(history)
    for clock in resets:
        last[clock] = t
    return tuple(edges), tuple(last)


@lru_cache(maxsize=16384)
def project(edges):
    """Eliminate all timestamp variables exactly by pairwise difference bounds.

    Edge u->v means t_v-t_u <= w (or <). Parallel affine bounds retained,
    except dominance at identical coefficients. A self-edge is a parameter
    inequality w>=0 (or w>0). Missing clock-free times can be interpolated
    between strict ordered endpoints, before or after them.
    """
    if not edges:
        return ()
    zero = (0,) * len(edges[0][2])
    n = len(zero) - 1
    if any(len(a) != n + 1 for _, _, a, _ in edges):
        raise ValueError("Affine dimension mismatch")
    vertices = sorted({x for u, v, _, _ in edges for x in (u, v)})
    graph = {}
    conditions = {}
    impossible = False

    def insert(u, v, a, s):
        nonlocal impossible
        if u == v:
            a = norm(a)
            if a[:-1] == zero[:-1]:
                if a[-1] < 0 or (a[-1] == 0 and s):
                    impossible = True
            else:
                conditions[a] = conditions.get(a, False) or s
            return
        mp = graph.setdefault((u, v), {})
        k = a[:-1]
        old = mp.get(k)
        if old is None or a[-1] < old[0] or (a[-1] == old[0] and s and not old[1]):
            mp[k] = (a[-1], s)

    for u, v, a, s in edges:
        insert(u, v, a, s)
    for u, v in zip(vertices, vertices[1:]):
        insert(v, u, zero, True)
    for k in vertices:
        inc = [
            (u, tuple((ab + (c,), s) for ab, (c, s) in mp.items()))
            for (u, v), mp in graph.items()
            if v == k
        ]
        out = [
            (v, tuple((ab + (c,), s) for ab, (c, s) in mp.items()))
            for (u, v), mp in graph.items()
            if u == k
        ]
        graph = {p: mp for p, mp in graph.items() if k not in p}
        if sum(len(x[1]) for x in inc) * sum(len(x[1]) for x in out) > MAX_INEQUALITIES:
            raise ValueError("Timestamp elimination budget exceeded")
        for u, ins in inc:
            for v, outs in out:
                for (a, s), (b, t) in itertools.product(ins, outs):
                    insert(u, v, add(a, b), s or t)
        if impossible:
            return None
        if len(conditions) + sum(map(len, graph.values())) > MAX_INEQUALITIES:
            raise ValueError("Affine inequality cap exceeded")
    return tuple(sorted(conditions.items()))


def hull(points):
    pts = sorted(set(points))
    if len(pts) < 3:
        return tuple(pts)

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def half(ps):
        h = []
        for p in ps:
            while len(h) > 1 and cross(h[-2], h[-1], p) <= 0:
                h.pop()
            h.append(p)
        return h

    return tuple(half(pts)[:-1] + half(reversed(pts))[:-1])


def clip(vertices, a, side):
    vals = [value(a, p) for p in vertices]
    result = (
        [p for p, v in zip(vertices, vals) if side * v >= 0]
        if side
        else [p for p, v in zip(vertices, vals) if v == 0]
    )
    for i, j in itertools.combinations(range(len(vertices)), 2):
        x, y = vals[i], vals[j]
        if x * y < 0:
            r = x / (x - y)
            p, q = vertices[i], vertices[j]
            result.append(tuple(u + r * (v - u) for u, v in zip(p, q)))
    return hull(result)


def center(vertices):
    return tuple(sum(p[i] for p in vertices) / len(vertices) for i in (0, 1))


def holds(conditions, p):
    return all(value(a, p) > 0 if s else value(a, p) >= 0 for a, s in conditions)


def feasible(conditions, box):
    """Intersect closed halfspaces, then test strict inequalities at a relative-interior point."""
    v = hull([(Q(d), Q(f)) for d in (0, box["d"]) for f in (0, box["f"])])
    for a, _ in conditions:
        v = clip(v, a, 1)
        if not v:
            return False
    return holds(conditions, center(v))


def arrangement(lines, box, cap):
    """Disjoint relative interiors of convex rational cells; include boundaries.

    Start with the open box, four open edges and four vertices. A line crossing
    the relative interior splits a cell into negative, zero, positive strata.
    A supporting line does NOT create duplicate boundary cells.
    """
    dx, fy = Q(box["d"]), Q(box["f"])
    corners = [(Q(0), Q(0)), (dx, Q(0)), (dx, fy), (Q(0), fy)]
    cells = (
        [tuple(corners)]
        + [(corners[i], corners[(i + 1) % 4]) for i in range(4)]
        + [(p,) for p in corners]
    )
    if len(cells) > cap:
        raise ValueError("Affine cell cap exceeded; no verdict")
    for a in lines:
        out = []
        for v in cells:
            vals = [value(a, p) for p in v]
            if min(vals) < 0 < max(vals):
                out.extend(clip(v, a, side) for side in (-1, 0, 1))
            else:
                out.append(v)
        if any(not v for v in out) or len(out) > cap:
            raise ValueError("Affine cell cap exceeded; no verdict")
        cells = out
    return sorted(cells, key=lambda v: (len(v), center(v), v))


def contains(vertices, p):
    """Membership in relative interior (not closure)."""
    if len(vertices) == 1:
        return p == vertices[0]
    if len(vertices) == 2:
        a, b = vertices
        d = (b[0] - a[0], b[1] - a[1])
        r = (p[0] - a[0], p[1] - a[1])
        return d[0] * r[1] == d[1] * r[0] and 0 < sum(
            x * y for x, y in zip(d, r)
        ) < sum(x * x for x in d)
    return all(
        (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0
        for a, b in zip(vertices, vertices[1:] + vertices[:1])
    )


def point(raw):
    if len(raw) != 2 or any(isinstance(v, (bool, float)) for v in raw):
        raise ValueError("Use exact rational coordinates")
    return tuple(Q(v) for v in raw)


def locate(cells, p):
    p = point(p)
    hits = [
        c for c in cells if contains(tuple(point(v) for v in c["closure_vertices"]), p)
    ]
    if len(hits) != 1:
        raise ValueError("Point outside box or partition not unique")
    return hits[0]


def enumerate_paths(model, label_guards, box, cap):
    start = (0,) * model.components
    groups = defaultdict(lambda: {"locations": set(), "edges": set(), "paths": {}})
    todo = [(start, (), (0,) * model.clocks, (), ())]
    explored = 0
    bad = 0
    cache = {(): True}
    lines = set()
    while todo:
        loc, path, last, edges, conditions = todo.pop()
        n = len(path)
        explored += 1
        if explored + bad > cap:
            raise ValueError("Action-prefix cap exceeded; no verdict")
        g = groups[conditions]
        g["locations"].add((loc, n))
        g["paths"].setdefault((loc, n), path)
        for move in model.moves(loc):
            ext, history = timestamp_constraints(
                last, label_guards.get(move.label, ()), move.resets, n + 1
            )
            new_edges = edges + ext
            cs = project(new_edges) if ext else conditions
            if cs is not None and cs not in cache:
                cache[cs] = feasible(cs, box)
            if cs is None or not cache[cs]:
                bad += 1
                if explored + bad > cap:
                    raise ValueError("Action-prefix cap exceeded; no verdict")
                continue
            for a, _ in cs:
                lines.add(canonical_line(a))
            if len(lines) > MAX_LINES:
                raise ValueError("Affine line cap exceeded; no verdict")
            groups[cs]["edges"].add((loc, n, move.label, move.destination, n + 1))
            todo.append(
                (move.destination, path + (move.label,), history, new_edges, cs)
            )
    return (
        groups,
        sorted(lines),
        {
            "feasible_somewhere_prefixes": explored,
            "infeasible_everywhere_extensions": bad,
            "distinct_predicates": len(groups),
        },
    )


def snapshot(groups, p):
    locs = set()
    edges = set()
    paths = {}
    for cs, g in groups.items():
        if holds(cs, p):
            locs.update(g["locations"])
            edges.update(g["edges"])
            paths.update(g["paths"])
    return locs, edges, paths


def digest(data):
    return hashlib.sha256(
        json.dumps(sorted(data), separators=(",", ":")).encode()
    ).hexdigest()


def audited_path(model, label_guards, labels, p, odd=False):
    """Independent exact rational timestamp schedule at representative only."""
    scale = lcm(*(x.denominator for x in p))
    loc = (0,) * model.components
    moves = []
    for label in labels:
        move = next(m for m in model.moves(loc) if m.label == label)
        guards = tuple(
            (c, op, int(value(a, p) * scale))
            for c, op, a in label_guards.get(label, ())
        )
        moves.append(
            Move(move.destination, label, move.participants, guards, move.resets)
        )
        loc = move.destination
    times = [x / scale for x in rational_schedule(model.clocks, moves)]
    clocks = [Q(0)] * model.clocks
    for move, delta in zip(moves, times):
        if delta <= 0:
            raise ValueError("Nonpositive delay in witness")
        clocks = [x + delta for x in clocks]
        for c, op, v in move.guards:
            b = Q(v, scale)
            x = clocks[c]
            if not {
                "<": x < b,
                "<=": x <= b,
                ">": x > b,
                ">=": x >= b,
                "=": x == b,
                "==": x == b,
            }[op]:
                raise ValueError("Witness violates guard")
        for c in move.resets:
            clocks[c] = Q(0)
    return {
        "actions": list(labels),
        "delays": [str(t) for t in times],
        "trailing_positive_delay": "1" if odd else None,
        "locations": list(loc),
        "audit": "exact_guard_reset_check_validated",
        "scope": "Representative only; original unscaled units; not native trace audit.",
    }


def evaluate(model, groups, label_guards, p, req):
    ld, ed, paths = snapshot(groups, p)
    cut = req["depth"]
    max_count = None if cut is None else cut // 2
    locs = sorted({loc for loc, n in ld if max_count is None or n <= max_count})
    eligible = {loc for loc, n in ld if max_count is None or n == max_count}
    worlds = [
        {
            "locations": list(loc),
            "atoms": model.atoms(loc),
            "observations": {a: loc[c] for a, c in model.agents.items()},
        }
        for loc in locs
    ]
    idx = PartitionIndex(worlds, model.agents, model.declared, MAX_WORLDS)
    queries = []
    for name, f in req["queries"].items():
        truth = {locs[i] for i in idx.evaluate(parse(f))}
        roots = truth & eligible
        q = {
            "name": name,
            "formula": f,
            "status": "sat" if roots else "unsat",
            "satisfying_roots": len(roots),
            "truth_sha256": digest(truth),
        }
        if roots and req["trace"]:
            root = min(roots)
            n = min(
                n for l, n in ld if l == root and (max_count is None or n == max_count)
            )
            q["witness"] = audited_path(
                model, label_guards, paths[root, n], p, cut is not None and cut % 2 == 1
            )
        queries.append(q)
    return {
        "location_depth_sha256": digest(ld),
        "edge_sha256": digest(ed),
        "locations_depth_count": len(ld),
        "projected_edges": len(ed),
        "worlds": len(locs),
        "eligible_roots": len(eligible),
        "eligible_sha256": digest(eligible),
        "queries": queries,
        "goals": {name: goal_status(queries, g) for name, g in req["goals"].items()},
    }


def baseline(m):
    return {
        "model_sha256": m.digest,
        "source_sha256": m.source_digest,
        "metadata_sha256": m.meta_digest,
        "observation_sha256": m.obs_digest,
    }


def prepare(folder, req, expected_digest=None, expected_baseline=None):
    validate_request(req)
    m = Model(folder)
    if expected_digest is not None and m.digest != expected_digest:
        raise ValueError("Registered model digest differs; no verdict")
    if expected_baseline is not None and baseline(m) != expected_baseline:
        raise ValueError("Baseline has changed; rerun synthesis")
    _, guards = template(m, req["assignments"])
    validate_formulas(m, list(req["queries"].values()))
    groups, lines, stats = enumerate_paths(m, guards, req["box"], req["max_prefixes"])
    vertices = arrangement(lines, req["box"], req["max_cells"])
    return m, guards, groups, lines, stats, vertices


def cell_geometry(i, v):
    return {
        "id": f"cell_{i:04d}",
        "dimension": min(len(v) - 1, 2),
        "closure_vertices": [[str(x), str(y)] for x, y in v],
        "representative": [str(x) for x in center(v)],
    }


def inspect_point(
    folder, req, coordinates, *, expected_digest=None, expected_baseline=None
):
    start = time.monotonic()
    p = point(coordinates)
    if any(x < 0 or x > req["box"][k] for k, x in zip(("d", "f"), p)):
        raise ValueError("Point outside requested box")
    m, guards, groups, lines, stats, vertices = prepare(
        folder, req, expected_digest, expected_baseline
    )
    c = locate([cell_geometry(i, v) for i, v in enumerate(vertices)], p)
    rep = point(c["representative"])
    without_trace = {**req, "trace": False}
    result = evaluate(m, groups, guards, p, req)
    reference = evaluate(m, groups, guards, rep, without_trace)
    # Compare complete truth sets, roots, and structural projections, not just SAT.
    comparison = {
        **result,
        "queries": [
            {k: v for k, v in q.items() if k != "witness"} for q in result["queries"]
        ],
    }
    if comparison != reference:
        raise ValueError("Point and cell representative disagree; no verdict")
    for q in result["queries"]:
        if "witness" in q:
            q["witness"][
                "scope"
            ] = "Selected exact point only; original unscaled units; not native trace audit."
    return {
        "status": "complete",
        "scope": SCOPE,
        "baseline": baseline(m),
        "request": req,
        "point": [str(x) for x in p],
        "cell": c,
        "result": result,
        "representative_agreement": "validated",
        "elapsed_s": round(time.monotonic() - start, 6),
    }


def synthesize(folder, req, *, expected_digest=None):
    start = time.monotonic()
    m, guards, groups, lines, stats, vertices = prepare(folder, req, expected_digest)
    cells = []
    for i, v in enumerate(vertices):
        p = center(v)
        c = cell_geometry(i, v)
        try:
            c.update(evaluate(m, groups, guards, p, req), status="complete")
        except (ValueError, RuntimeError) as ex:
            c.update(
                status="unknown",
                error=str(ex),
                queries=[
                    {"name": name, "formula": q, "status": "unknown"}
                    for name, q in req["queries"].items()
                ],
                goals={k: "unknown" for k in req["goals"]},
            )
        cells.append(c)
    counts = {
        s: sum(q["status"] == s for c in cells for q in c["queries"])
        for s in ("sat", "unsat", "unknown")
    }
    return {
        "status": "partial" if counts["unknown"] else "complete",
        "scope": SCOPE,
        "request": req,
        "baseline": baseline(m),
        "certificate": {
            "method": "exact_timestamp_elimination_affine_relative_interiors",
            "lines": [list(a) for a in lines],
            "cell_count": len(cells),
            "dimension_counts": {
                str(d): sum(c["dimension"] == d for c in cells) for d in (0, 1, 2)
            },
            "coverage": "entire closed requested box, relative interiors disjoint",
            **stats,
        },
        "cells": cells,
        "counts": counts,
        "goals": {
            name: {
                s: [c["id"] for c in cells if c["goals"][name] == s]
                for s in ("meets", "violates", "unknown")
            }
            for name in req["goals"]
        },
        "elapsed_s": round(time.monotonic() - start, 6),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--request", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    try:
        r = synthesize(a.folder, strict_json(a.request.read_text()))
    except (ValueError, RuntimeError, OSError, KeyError) as e:
        r = {"status": "unknown", "scope": SCOPE, "error": str(e)}
    a.output.write_text(json.dumps(r, sort_keys=True, indent=2, allow_nan=False) + "\n")
    print(r["status"], r.get("counts", r.get("error")))
    return 0 if r["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
