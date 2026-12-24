"""Exact bounded parameter synthesis directly over source actions.
Uses the existing audited rational arrangement/elimination utilities, but
no NTA compiler, labels or compiled proposition numbering. Independently
checks a selected point by exact scaled DBM exploration.
"""

from collections import defaultdict
from copy import deepcopy
import hashlib, json
from time import monotonic
from kp_affine_synthesis import project, canonical_line, neg, holds, value, MAX_LINES
from kp_nd_synthesis import (
    validate_request,
    names_for,
    units,
    feasible,
    arrangement,
    box_planes,
    geometry,
    center,
    sign,
    point,
    locate,
)
from kp_parameter_synthesis import goal_status
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, vocabulary
from kp_epistemic_partitions import parse

SCOPE = "Finite active source fragment; positive dense-time delays; clocks hidden; asynchronous term/decision/private binding observations; disjoint checked binding segments with explicit reference-only relays supported. Exact bounded rational polyhedral arrangement, not general PTA synthesis or unbounded sessions."


def canonical_sha(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def synthesis_identity(source, req):
    # Trace controls evidence materialisation, not the classified quotient.
    return {
        "source_sha256": canonical_sha(source),
        "configuration_sha256": canonical_sha({**req, "trace": False}),
    }


def require_matching_result(source, req, result):
    if (
        not isinstance(result, dict)
        or result.get("status") != "complete"
        or result.get("identity") != synthesis_identity(source, req)
        or not isinstance(result.get("request"), dict)
        or {**result["request"], "trace": False} != {**req, "trace": False}
    ):
        raise ValueError(
            "Synthesis source/configuration mismatch or missing identity; recompute regions before checking a point"
        )


def make_source(request):
    return source_from_request(
        request, max_sessions=100, max_session_steps=100, allow_bindings=True
    )


def prepare(source, req):
    validate_request(req)
    src = make_source(source)
    names = names_for(req)
    for kind, slots in req["assignments"].items():
        if set(slots) - set(src.deadlines if kind == "deadline" else src.ages):
            raise ValueError("Assignment to nonexistent " + kind + " check")
    a = Analysis(src, {0: {src.initial}})
    for f in req["queries"].values():
        a.index.evaluate(parse(f))
    return src, names


def affine_guards(src, ev, guards, req, names):
    sid, step, kind, _, reason = ev
    slot = f"{sid}:{step}"
    if kind != "decision" or reason == "content":
        if guards:
            raise ValueError("Unexpected guards outside timed decision")
        return ()
    kinds = []
    if slot in src.deadlines:
        kinds.append("deadline")
    if reason != "timeout" and slot in src.ages:
        kinds.append("max_age")
    if len(kinds) != len(guards):
        raise ValueError("Unexpected guard layout")
    u = units(names)
    result = []
    for which, (clock, op, b) in zip(kinds, guards):
        orig = (src.deadlines if which == "deadline" else src.ages)[slot]
        if orig != b:
            raise ValueError("Guard threshold identity mismatch")
        p = req["assignments"][which].get(slot)
        result.append((clock, op, u[p] if p else (0,) * len(names) + (b,)))
    return tuple(result)


def enumerate_source(src, req, names):
    groups = defaultdict(set)
    planes = set()
    cache = {(): True}
    todo = [(src.initial, 0, {}, (), ())]
    explored = bad = 0
    seen = set()
    merged = 0
    while todo:
        s, k, origins, edges, conditions = todo.pop()
        # Same source state/cut and identical timestamp variables, origin
        # map and guard constraints imply identical future extensions.
        # No merge based on parameter feasibility alone.
        key = (s, k, tuple(sorted(origins.items())), edges)
        if key in seen:
            merged += 1
            continue
        seen.add(key)
        explored += 1
        if explored + bad > req["max_prefixes"]:
            raise ValueError("Source prefix cap exceeded; no verdict")
        groups[conditions].add((k, s))
        for ev, t, gs, gen in src.actions(s):
            ext = []
            for clock, op, a in affine_guards(src, ev, gs, req, names):
                j = origins[clock]
                if op == "<=":
                    ext.append((j, k + 1, a, False))
                elif op == ">":
                    ext.append((k + 1, j, neg(a), True))
                else:
                    raise ValueError("Unsupported source guard")
            e = edges + tuple(ext)
            cs = project(e) if ext else conditions
            if cs is not None and cs not in cache:
                cache[cs] = feasible(cs, req["box"])
            if cs is None or not cache[cs]:
                bad += 1
                if explored + bad > req["max_prefixes"]:
                    raise ValueError("Source prefix cap exceeded; no verdict")
                continue
            for a, _ in cs:
                planes.add(canonical_line(a))
            if len(planes) > MAX_LINES:
                raise ValueError("Affine plane cap exceeded; no verdict")
            if set(gen) & origins.keys():
                raise ValueError("Repeated generation")
            todo.append((t, k + 1, {**origins, **{g: k + 1 for g in gen}}, e, cs))
    return (
        groups,
        sorted(planes),
        {
            "feasible_somewhere_prefixes": explored,
            "infeasible_everywhere_extensions": bad,
            "distinct_predicates": len(groups),
            "duplicate_prefix_configurations": merged,
            "enumeration_unit": "distinct source/cut/generation-index/constraint configuration; not all action sequences",
        },
    )


def layers_at(groups, p):
    layers = defaultdict(set)
    for cs, states in groups.items():
        if holds(cs, p):
            for k, s in states:
                layers[k].add(s)
    return dict(layers)


def evaluate(src, layers, req, graph=None):
    a = Analysis(src, layers, req["depth"] if req["depth_mode"] == "exact" else None)
    qs = []
    for name, f in req["queries"].items():
        r = a.query(f, graph)
        r["status"] = "sat" if r["status"] == "reachable" else "unsat"
        qs.append({"name": name, "formula": f, **r})
    return {
        "queries": qs,
        "goals": {name: goal_status(qs, g) for name, g in req["goals"].items()},
    }


def synthesize(source, req):
    started = monotonic()
    source = deepcopy(source)
    req = deepcopy(req)
    identity = synthesis_identity(source, req)
    src, names = prepare(source, req)
    groups, planes, stats = enumerate_source(src, req, names)
    vertices = arrangement(planes, req["box"], req["max_cells"])
    classification = sorted(
        set(planes) | {canonical_line(a) for a in box_planes(req["box"])}
    )
    cells = []
    memo = {}
    for i, v in enumerate(vertices):
        p = center(v)
        c = geometry(i, v, classification)
        if any(
            sign(value(a, w)) not in (0, s)
            for a, s in zip(classification, c["signs"])
            for w in v
        ):
            raise ValueError("Invalid cell geometry; no verdict")
        layers = layers_at(groups, p)
        key = frozenset((k, s) for k, ss in layers.items() for s in ss)
        if key not in memo:
            memo[key] = evaluate(src, layers, req)
        c.update(memo[key])
        cells.append(c)
    if len({tuple(c["signs"]) for c in cells}) != len(cells):
        raise ValueError("Duplicate cell signature; no verdict")
    counts = {
        s: sum(q["status"] == s for c in cells for q in c["queries"])
        for s in ("sat", "unsat", "unknown")
    }
    return {
        "status": "complete",
        "scope": SCOPE,
        "identity": identity,
        "request": req,
        "vocabulary": vocabulary(src),
        "certificate": {
            "parameter_order": list(names),
            "classification_planes": [list(a) for a in classification],
            "cell_count": len(cells),
            "dimension_counts": {
                str(d): sum(c["dimension"] == d for c in cells)
                for d in range(len(names) + 1)
            },
            "distinct_reachable_quotients": len(memo),
            **stats,
        },
        "cells": cells,
        "counts": counts,
        "goals": {
            name: {
                s: sum(c["goals"][name] == s for c in cells)
                for s in ("meets", "violates", "unknown")
            }
            for name in req["goals"]
        },
        "elapsed_s": round(monotonic() - started, 4),
    }


def at_point(source, req, raw, *, max_nodes=50000, result=None):
    if result is not None:
        require_matching_result(source, req, result)
    src, names = prepare(source, req)
    p = point(raw, names)
    if any(not 0 <= x <= req["box"][k] for k, x in zip(names, p)):
        raise ValueError("Point outside parameter box")
    groups, _, _ = enumerate_source(src, req, names)
    expected = layers_at(groups, p)
    params = dict(zip(names, p))
    for kind, slots in req["assignments"].items():
        limits = src.deadlines if kind == "deadline" else src.ages
        for slot, name in slots.items():
            limits[slot] = params[name]
    g = explore(src, max_nodes=max_nodes)
    if expected != g["layers"]:
        raise RuntimeError(
            "Source elimination and DBM reachable layers disagree; no verdict"
        )
    r = evaluate(src, g["layers"], req, g if req["trace"] else None)
    out = {
        "status": "complete",
        "scope": SCOPE,
        "identity": synthesis_identity(source, req),
        "point": {k: str(x) for k, x in params.items()},
        "layer_agreement": "validated",
        "zone_nodes": g["zone_nodes"],
        "result": r,
        "vocabulary": vocabulary(src),
    }
    if result is not None:
        c = locate(result, p)
        base = {q["name"]: q["status"] for q in c["queries"]}
        if (
            base != {q["name"]: q["status"] for q in r["queries"]}
            or c["goals"] != r["goals"]
        ):
            raise RuntimeError("Selected point and region disagree; no verdict")
        out["cell"] = {k: c[k] for k in ("id", "dimension", "representative")}
        out["region_agreement"] = "validated"
    return out
