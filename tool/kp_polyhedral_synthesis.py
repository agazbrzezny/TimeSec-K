#!/usr/bin/env python3
"""Exact three-parameter synthesis for the audited finite KP model family.

Uses rational relative interiors of bounded polyhedra, not a sampled grid.
The two-dimensional analyzer remains available separately.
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

NAMES = ("d", "f", "g")
UNITS = {k: tuple(int(i == j) for j in range(3)) + (0,) for i, k in enumerate(NAMES)}
ZERO = (0, 0, 0, 0)
MAX_CELLS = 5000
SCOPE = (
    "Exact real three-parameter synthesis within a bounded box for audited acyclic singleton "
    "KP models, empty invariants, positive delays, hidden clocks and fixed observations. "
    "EF(Boolean/nested epistemic expression), all or exact cut. Not general PTA synthesis."
)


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
    if not isinstance(req["assignments"], dict) or set(req["assignments"]) != set(
        KINDS
    ):
        raise ValueError("Require deadline and max_age maps")
    names = set()
    for mp in req["assignments"].values():
        if not isinstance(mp, dict) or any(
            not isinstance(s, str) or not isinstance(p, str) or p not in UNITS
            for s, p in mp.items()
        ):
            raise ValueError("Assignments must map existing slots to d, f or g")
        names.update(mp.values())
    if names != set(UNITS):
        raise ValueError("All three parameters must be assigned")
    if not isinstance(req["box"], dict) or set(req["box"]) != set(UNITS):
        raise ValueError("Require three upper bounds")
    for k, v in req["box"].items():
        require_int(v, 1, 10000, k + " upper bound")
    require_int(req["max_prefixes"], 1, MAX_PREFIXES, "prefix cap")
    require_int(req["max_cells"], 1, MAX_CELLS, "cell cap")
    old_options(
        {k: req[k] for k in ("queries", "goals", "depth_mode", "depth", "trace")}
        | {"slot": "1:1", "max_zones": 20000}
    )


def sign(x):
    return (x > 0) - (x < 0)


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def rank3(rows):
    a = next((r for r in rows if any(r)), None)
    if a is None:
        return 0
    b = next((c for r in rows if any(c := cross(a, r))), None)
    if b is None:
        return 1
    return 3 if any(dot(b, r) for r in rows) else 2


def dimension(v):
    return rank3([sub(p, v[0]) for p in v[1:]])


def center(v):
    return tuple(sum(p[i] for p in v) / len(v) for i in range(3))


def corners(box):
    return tuple(itertools.product(*[(Q(0), Q(box[k])) for k in NAMES]))


def box_planes(box):
    return tuple(
        a for i, k in enumerate(NAMES) for a in (UNITS[k], UNITS[k][:-1] + (-box[k],))
    )


def clip(v, a, side, supports):
    """Closed intersection. New vertices arise on edges (rank-two shared active normals)."""
    vals = [value(a, p) for p in v]
    result = (
        {p for p, x in zip(v, vals) if side * x >= 0}
        if side
        else {p for p, x in zip(v, vals) if not x}
    )
    active = [{i for i, b in enumerate(supports) if value(b, p) == 0} for p in v]
    for i, j in itertools.combinations(range(len(v)), 2):
        x, y = vals[i], vals[j]
        if x * y < 0 and rank3([supports[k][:-1] for k in active[i] & active[j]]) >= 2:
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
    # 3^3 relative interiors of the original closed box, including all faces.
    v = corners(box)
    bp = box_planes(box)
    cells = []
    for signs in itertools.product((-1, 0, 1), repeat=3):
        cells.append(
            tuple(
                p
                for p in v
                if all(
                    s == 0 or p[i] == (0 if s < 0 else box[k])
                    for i, (k, s) in enumerate(zip(NAMES, signs))
                )
            )
        )
    supports = list(bp)
    if len(cells) > cap:
        raise ValueError("Polyhedral cell cap exceeded; no verdict")
    for a in planes:
        out = []
        for v in cells:
            vals = [value(a, p) for p in v]
            if min(vals) < 0 < max(vals):
                out.extend(clip(v, a, s, supports) for s in (-1, 0, 1))
            else:
                out.append(v)
        if any(not v for v in out) or len(out) > cap:
            raise ValueError("Polyhedral cell cap exceeded; no verdict")
        cells = out
        supports.append(a)
    return sorted(cells, key=lambda v: (dimension(v), center(v), v))


def point(raw):
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != 3
        or any(isinstance(v, (bool, float)) for v in raw)
    ):
        raise ValueError("Use three exact rational coordinates")
    return tuple(Q(v) for v in raw)


def signature(planes, p):
    return tuple(sign(value(a, p)) for a in planes)


def geometry(i, v, planes):
    p = center(v)
    return {
        "id": f"cell_{i:04d}",
        "dimension": dimension(v),
        "closure_vertices": [[str(x) for x in w] for w in v],
        "representative": [str(x) for x in p],
        "signs": list(signature(planes, p)),
    }


def locate(result, raw):
    p = point(raw)
    box = result["request"]["box"]
    if any(not 0 <= x <= box[k] for k, x in zip(NAMES, p)):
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
                last, label_guards.get(move.label, ()), move.resets, n + 1, ZERO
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
    _, guards = template(m, req["assignments"], units=UNITS)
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
            "method": "exact_timestamp_elimination_polyhedral_relative_interiors",
            "planes": [list(a) for a in planes],
            "classification_planes": [list(a) for a in classification],
            "cell_count": len(cells),
            "dimension_counts": {
                str(d): sum(c["dimension"] == d for c in cells) for d in range(4)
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


def inspect_point(
    folder,
    req,
    raw,
    *,
    expected_digest=None,
    expected_baseline=None,
    include_slice=False,
):
    # Single audited snapshot: find the relative interior, evaluate both exact
    # point and representative, reconstruct witnesses only at selected point.
    p = point(raw)
    m, guards, groups, planes, stats, vertices, classification = prepare(
        folder, req, expected_digest, expected_baseline
    )
    cells = [geometry(i, v, classification) for i, v in enumerate(vertices)]
    c = locate(
        {
            "request": req,
            "certificate": {"classification_planes": classification},
            "cells": cells,
        },
        p,
    )
    reference = evaluate(
        m, groups, guards, point(c["representative"]), {**req, "trace": False}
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
    if include_slice:
        from kp_polyhedral_slice import section

        response["slice"] = section(cells, classification, req["box"], p[2])
    return response


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--request", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--point", nargs=3)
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
