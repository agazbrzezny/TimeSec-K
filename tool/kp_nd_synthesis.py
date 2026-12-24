#!/usr/bin/env python3
"""Exact N-dimensional synthesis for the audited finite KP model family.

Uses rational relative interiors of bounded polyhedra, not a sampled grid.
The two- and three-dimensional analyzers remain unchanged.
"""

from __future__ import annotations
import argparse, itertools, json, time
from collections import defaultdict
from fractions import Fraction as Q
from pathlib import Path
from kp_affine_synthesis import (
    Model,
    KINDS,
    require_int,
    template,
    timestamp_constraints,
    project,
    canonical_line,
    value,
    holds,
    evaluate,
    baseline,
    strict_json,
    old_options,
    validate_formulas,
    MAX_PREFIXES,
    MAX_LINES,
)

from functools import lru_cache
from math import gcd, lcm
import re

MAX_DIMENSION = 8
MAX_CELLS = 20000
SCOPE = (
    "Exact real bounded N-dimensional synthesis for audited acyclic singleton KP models, "
    "empty invariants, positive delays, hidden clocks and fixed observations; EF of Boolean/nested epistemic expressions. "
    "Operational dimension/prefix/cell caps; not general PTA synthesis or unbounded-session verification."
)


def names_for(req):
    return tuple(sorted(req["box"]))


def units(names):
    return {
        k: tuple(int(i == j) for j in range(len(names))) + (0,)
        for i, k in enumerate(names)
    }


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
            "Explicit assignments, box, queries, goals, scope, trace and caps required"
        )
    box = req["box"]
    if (
        not isinstance(box, dict)
        or not 1 <= len(box) <= MAX_DIMENSION
        or any(
            not isinstance(k, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", k)
            for k in box
        )
    ):
        raise ValueError("Require 1..8 named parameter axes")
    if not isinstance(req["assignments"], dict) or set(req["assignments"]) != set(
        KINDS
    ):
        raise ValueError("Require deadline and max_age maps")
    names = set()
    for mp in req["assignments"].values():
        if not isinstance(mp, dict) or any(
            not isinstance(s, str) or not isinstance(p, str) or p not in box
            for s, p in mp.items()
        ):
            raise ValueError("Assignments must map existing slots to declared axes")
        names.update(mp.values())
    if names != set(box):
        raise ValueError("All declared parameters must be assigned")
    for k, v in box.items():
        require_int(v, 1, 10000, k + " upper bound")
    require_int(req["max_prefixes"], 1, MAX_PREFIXES, "prefix cap")
    require_int(req["max_cells"], 1, MAX_CELLS, "cell cap")
    if 3 ** len(box) > req["max_cells"]:
        raise ValueError("Initial box-face count exceeds cell cap; no verdict")
    old_options(
        {k: req[k] for k in ("queries", "goals", "depth_mode", "depth", "trace")}
        | {"slot": "1:1", "max_zones": 20000}
    )


def sign(x):
    return (x > 0) - (x < 0)


@lru_cache(maxsize=65536)
def rank(rows):
    # Exact fraction-free Gaussian elimination, including lower-dimensional faces.
    a = []
    for row in rows:
        if not any(row):
            continue
        q = tuple(map(Q, row))
        scale = lcm(*(x.denominator for x in q))
        r = [int(x * scale) for x in q]
        g = gcd(*r) or 1
        a.append([x // g for x in r])
    if not a:
        return 0
    k = 0
    for col in range(len(a[0])):
        pivot = next((i for i in range(k, len(a)) if a[i][col]), None)
        if pivot is None:
            continue
        a[k], a[pivot] = a[pivot], a[k]
        p = a[k][col]
        for i in range(k + 1, len(a)):
            if a[i][col]:
                b = a[i][col]
                r = [p * x - b * y for x, y in zip(a[i], a[k])]
                g = gcd(*r) or 1
                a[i] = [x // g for x in r]
        k += 1
        if k == len(a):
            break
    return k


def dimension(v):
    return rank(tuple(tuple(x - y for x, y in zip(p, v[0])) for p in v[1:]))


def center(v):
    return tuple(sum(p[i] for p in v) / len(v) for i in range(len(v[0])))


def corners(box):
    return tuple(itertools.product(*[(Q(0), Q(box[k])) for k in sorted(box)]))


def box_planes(box):
    return tuple(
        a for k, u in units(sorted(box)).items() for a in (u, u[:-1] + (-box[k],))
    )


def clip(v, a, side, supports):
    """Closed intersection: an edge has n-1 independent shared active normals,
    counting affine-hull equalities on lower-dimensional faces."""
    vals = [value(a, p) for p in v]
    n = len(v[0])
    result = (
        {p for p, x in zip(v, vals) if side * x >= 0}
        if side
        else {p for p, x in zip(v, vals) if not x}
    )
    pos = [i for i, x in enumerate(vals) if x > 0]
    neg = [i for i, x in enumerate(vals) if x < 0]
    if not pos or not neg:
        return tuple(sorted(result))
    active = [frozenset(tuple(b) for b in supports if value(b, p) == 0) for p in v]
    for i in pos:
        for j in neg:
            common = tuple(sorted({b[:-1] for b in active[i] & active[j]}))
            if len(common) < n - 1 or rank(common) < n - 1:
                continue
            x, y = vals[i], vals[j]
            r = x / (x - y)
            result.add(tuple(u + r * (w - u) for u, w in zip(v[i], v[j])))
    return tuple(sorted(result))


def feasible(conditions, box):
    v = corners(box)
    supports = list(box_planes(box))
    for a, _ in conditions:
        v = clip(v, a, 1, supports)
        if not v:
            return False
        supports.append(a)
    return holds(conditions, center(v))


def arrangement(planes, box, cap):
    n = len(box)
    names = sorted(box)
    v = corners(box)
    bp = box_planes(box)
    cells = []
    if 3**n > cap:
        raise ValueError("Initial box-face count exceeds cell cap; no verdict")
    for signs in itertools.product((-1, 0, 1), repeat=n):
        cells.append(
            tuple(
                p
                for p in v
                if all(
                    s == 0 or p[i] == (0 if s < 0 else box[k])
                    for i, (k, s) in enumerate(zip(names, signs))
                )
            )
        )
    supports = list(bp)
    for a in planes:
        out = []
        for v in cells:
            vals = [value(a, p) for p in v]
            if min(vals) < 0 < max(vals):
                out.extend(clip(v, a, s, supports) for s in (-1, 0, 1))
            else:
                out.append(v)
            if len(out) > cap:
                raise ValueError("ND cell cap exceeded; no verdict")
        if any(not v for v in out):
            raise RuntimeError("Empty split face; no verdict")
        cells = out
        supports.append(a)
    return sorted(cells, key=lambda v: (dimension(v), center(v), v))


def point(raw, names):
    if isinstance(raw, dict):
        if set(raw) != set(names):
            raise ValueError("Point must name each parameter")
        raw = [raw[k] for k in names]
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != len(names)
        or any(type(v) not in (int, str, Q) for v in raw)
    ):
        raise ValueError("Use exact rational coordinates, not floats or booleans")
    return tuple(Q(v) for v in raw)


def signature(planes, p):
    return tuple(sign(value(a, p)) for a in planes)


def geometry(i, v, planes):
    p = center(v)
    return {
        "id": f"cell_{i:05d}",
        "dimension": dimension(v),
        "closure_vertices": [[str(x) for x in w] for w in v],
        "representative": [str(x) for x in p],
        "signs": list(signature(planes, p)),
    }


def locate(result, raw):
    names = tuple(result["certificate"]["parameter_order"])
    p = point(raw, names)
    box = result["request"]["box"]
    if any(not 0 <= x <= box[k] for k, x in zip(names, p)):
        raise ValueError("Point outside box")
    s = list(signature(result["certificate"]["classification_planes"], p))
    matches = [c for c in result["cells"] if c["signs"] == s]
    if len(matches) != 1:
        raise ValueError("Partition membership not unique; no verdict")
    return matches[0]


def enumerate_paths(model, label_guards, box, cap):
    start = (0,) * model.components
    groups = defaultdict(lambda: {"locations": set(), "edges": set(), "paths": {}})
    todo = [(start, (), (0,) * model.clocks, (), ())]
    explored = bad = 0
    cache = {(): True}
    planes = set()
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
                last,
                label_guards.get(move.label, ()),
                move.resets,
                n + 1,
                (0,) * (len(box) + 1),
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
                planes.add(canonical_line(a))
            if len(planes) > MAX_LINES:
                raise ValueError("Affine plane cap exceeded; no verdict")
            groups[cs]["edges"].add((loc, n, move.label, move.destination, n + 1))
            todo.append(
                (move.destination, path + (move.label,), history, new_edges, cs)
            )
    return (
        groups,
        sorted(planes),
        {
            "feasible_somewhere_prefixes": explored,
            "infeasible_everywhere_extensions": bad,
            "distinct_predicates": len(groups),
        },
    )


def prepare(folder, req, expected_digest=None, expected_baseline=None):
    validate_request(req)
    m = Model(folder)
    if expected_digest is not None and m.digest != expected_digest:
        raise ValueError("Registered model digest differs; no verdict")
    if expected_baseline is not None and baseline(m) != expected_baseline:
        raise ValueError("Baseline has changed; rerun synthesis")
    _, guards = template(m, req["assignments"], units=units(names_for(req)))
    validate_formulas(m, list(req["queries"].values()))
    groups, planes, stats = enumerate_paths(m, guards, req["box"], req["max_prefixes"])
    vertices = arrangement(planes, req["box"], req["max_cells"])
    classification = sorted(
        set(planes) | {canonical_line(a) for a in box_planes(req["box"])}
    )
    return m, guards, groups, planes, stats, vertices, classification


def synthesize(folder, req, *, expected_digest=None):
    start = time.monotonic()
    m, guards, groups, planes, stats, vertices, classification = prepare(
        folder, req, expected_digest
    )
    cells = []
    for i, v in enumerate(vertices):
        p = center(v)
        c = geometry(i, v, classification)
        # Every supporting hyperplane has a fixed sign on the relative interior.
        for a, s in zip(classification, c["signs"]):
            if any(sign(value(a, w)) not in (0, s) for w in v):
                raise ValueError("Invalid cell geometry; no verdict")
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
    if len({tuple(c["signs"]) for c in cells}) != len(cells):
        raise ValueError("Duplicate cell signature; no verdict")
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
            "method": "exact_timestamp_elimination_nd_relative_interiors",
            "parameter_order": list(names_for(req)),
            "planes": [list(a) for a in planes],
            "classification_planes": [list(a) for a in classification],
            "cell_count": len(cells),
            "dimension_counts": {
                str(d): sum(c["dimension"] == d for c in cells)
                for d in range(len(req["box"]) + 1)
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


def inspect_point(folder, req, raw, *, expected_digest=None, expected_baseline=None):
    # Single audited snapshot: find the relative interior, evaluate both exact
    # point and representative, reconstruct witnesses only at selected point.
    validate_request(req)
    p = point(raw, names_for(req))
    m, guards, groups, planes, stats, vertices, classification = prepare(
        folder, req, expected_digest, expected_baseline
    )
    cells = [geometry(i, v, classification) for i, v in enumerate(vertices)]
    c = locate(
        {
            "request": req,
            "certificate": {
                "classification_planes": classification,
                "parameter_order": list(names_for(req)),
            },
            "cells": cells,
        },
        p,
    )
    reference = evaluate(
        m,
        groups,
        guards,
        point(c["representative"], names_for(req)),
        {**req, "trace": False},
    )
    result = evaluate(m, groups, guards, p, req)
    comparison = {
        **result,
        "queries": [
            {k: v for k, v in q.items() if k != "witness"} for q in result["queries"]
        ],
    }
    if comparison != reference:
        raise ValueError("Point and representative disagree; no verdict")
    for q in result["queries"]:
        if "witness" in q:
            q["witness"][
                "scope"
            ] = "Selected exact point only; original unscaled units; not native trace audit."
    response = {
        "status": "complete",
        "scope": SCOPE,
        "baseline": baseline(m),
        "request": req,
        "point": [str(x) for x in p],
        "cell": c,
        "result": result,
        "representative_agreement": "validated",
    }
    return response


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--request", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--point", nargs="+")
    a = p.parse_args()
    try:
        req = strict_json(a.request.read_text())
        r = (
            inspect_point(a.folder, req, a.point)
            if a.point
            else synthesize(a.folder, req)
        )
    except (ValueError, RuntimeError, OSError, KeyError, ZeroDivisionError) as e:
        r = {"status": "unknown", "scope": SCOPE, "error": str(e)}
    a.output.write_text(json.dumps(r, sort_keys=True, indent=2, allow_nan=False) + "\n")
    print(r["status"], r.get("counts", r.get("error", r.get("cell"))))
    return 0 if r["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
