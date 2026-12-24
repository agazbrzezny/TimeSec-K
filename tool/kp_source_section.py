"""Exact two-axis sections of a classified rational ND arrangement.
Restrict all classification planes to the selected affine plane, build a
complete 2D relative-interior arrangement, then map each cell to its unique
ND parent by exact signs. No sampling or inherited boundary verdicts.
"""

from fractions import Fraction as Q
from math import lcm
from kp_nd_synthesis import arrangement, geometry, point, signature, dimension
from kp_affine_synthesis import canonical_line
from kp_polyhedral_slice import hull_xy


def section(result, axes, raw):
    cert = result["certificate"]
    names = tuple(cert["parameter_order"])
    box = result["request"]["box"]
    if (
        not isinstance(axes, list)
        or len(axes) != 2
        or len(set(axes)) != 2
        or not set(axes) <= set(names)
    ):
        raise ValueError("Choose two distinct axes")
    p = point(raw, names)
    if any(not 0 <= v <= box[k] for k, v in zip(names, p)):
        raise ValueError("Section point outside parameter box")
    x, y = map(names.index, axes)
    planes = cert["classification_planes"]
    reduced = set()
    for a in planes:
        c = Q(a[-1]) + sum(Q(v) * p[i] for i, v in enumerate(a[:-1]) if i not in (x, y))
        if a[x] or a[y]:
            v = (Q(a[x]), Q(a[y]), c)
            den = lcm(*(q.denominator for q in v))
            reduced.add(canonical_line(tuple(int(q * den) for q in v)))
    # arrangement orders coordinates lexicographically: use neutral axis names.
    cells = arrangement(sorted(reduced), {"x": box[axes[0]], "y": box[axes[1]]}, 5000)
    by = {tuple(c["signs"]): c for c in result["cells"]}
    if len(by) != len(result["cells"]):
        raise ValueError("Duplicate parent signature")
    out = []

    def lift(v):
        return tuple(
            v[0] if i == x else v[1] if i == y else p[i] for i in range(len(names))
        )

    for i, v in enumerate(cells):
        c = geometry(i, v, sorted(reduced))
        rep = lift(tuple(Q(z) for z in c["representative"]))
        sig = signature(planes, rep)
        parent = by.get(sig)
        if parent is None:
            raise ValueError("Section cell has no ND parent")
        if any(
            any(a not in (0, b) for a, b in zip(signature(planes, lift(w)), sig))
            for w in v
        ):
            raise ValueError("Section cell crosses parent boundary")
        out.append(
            {
                "id": parent["id"],
                "dimension": dimension(v),
                "parent_dimension": parent["dimension"],
                "representative": [str(q) for q in rep],
                "vertices": [[str(q) for q in w] for w in hull_xy(v)],
                "goals": parent["goals"],
                "queries": [
                    {k: q[k] for k in ("name", "status")} for q in parent["queries"]
                ],
            }
        )
    if len({c["id"] for c in out}) != len(out):
        raise ValueError("Duplicate parent intersection")
    return {
        "status": "complete",
        "axes": axes,
        "fixed": {k: str(p[i]) for i, k in enumerate(names) if i not in (x, y)},
        "box": [box[k] for k in axes],
        "cells": out,
        "dimension_counts": {
            str(d): sum(c["dimension"] == d for c in out) for d in range(3)
        },
        "scope": "Exact relative interiors; draw closures for display only. Points and edges have their own classifications.",
    }
