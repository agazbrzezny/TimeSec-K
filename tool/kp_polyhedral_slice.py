"""Exact sections of relative interiors, using the original 3D cell IDs.

The intersection of a cell's closure with the plane may be nonempty even if
its relative interior misses the plane. Keep it iff its section centroid
has exactly the parent's sign signature. Never transfer an interior verdict
onto a boundary. Drawing order is separate from semantic classification.
"""

from fractions import Fraction as Q
from kp_polyhedral_synthesis import (
    clip,
    center,
    dimension,
    point,
    signature,
    prepare,
    geometry,
    baseline,
)


def hull_xy(vertices):
    """Ordered extreme vertices in a plane g=constant (exact arithmetic)."""
    v = sorted(set(vertices))
    if len(v) <= 2:
        return v

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def chain(seq):
        r = []
        for p in seq:
            while len(r) > 1 and cross(r[-2], r[-1], p) <= 0:
                r.pop()
            r.append(p)
        return r

    return chain(v)[:-1] + chain(reversed(v))[:-1]


def section(cells, planes, box, raw):
    if isinstance(raw, (bool, float)):
        raise ValueError("Use an exact rational section coordinate")
    g = Q(raw)
    if not 0 <= g <= box["g"]:
        raise ValueError("Section outside requested box")
    cut = (0, 0, 1, -g)
    out = []
    for c in cells:
        v = tuple(point(p) for p in c["closure_vertices"])
        w = clip(v, cut, 0, planes)
        if not w:
            continue
        p = center(w)
        if signature(planes, p) != tuple(c["signs"]):
            continue
        dim = dimension(w)
        ordered = hull_xy(w)
        if (
            dim > 2
            or (dim == 0 and len(ordered) != 1)
            or (dim == 1 and len(ordered) != 2)
            or (dim == 2 and len(ordered) < 3)
        ):
            raise ValueError("Invalid section geometry")
        out.append(
            {
                "id": c["id"],
                "dimension": dim,
                "parent_dimension": c["dimension"],
                "representative": [str(x) for x in p],
                "closure_vertices": [[str(x) for x in q] for q in ordered],
            }
        )
    if not out or len({c["id"] for c in out}) != len(out):
        raise ValueError("Invalid section partition")
    return {
        "g": str(g),
        "cells": out,
        "dimension_counts": {
            str(d): sum(c["dimension"] == d for c in out) for d in range(3)
        },
        "cell_count": len(out),
        "scope": "Exact relative interiors of intersections with g fixed; verdicts belong to their parent 3D cells.",
    }


def inspect_slice(folder, req, g, *, expected_digest=None, expected_baseline=None):
    m, _, _, _, _, vertices, planes = prepare(
        folder, req, expected_digest, expected_baseline
    )
    cells = [geometry(i, v, planes) for i, v in enumerate(vertices)]
    return {
        "status": "complete",
        "baseline": baseline(m),
        "request": req,
        "slice": section(cells, planes, req["box"], g),
    }
