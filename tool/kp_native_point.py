"""Selected exact rational points of source synthesis checked by native C++ BMC.
Not symbolic native parametric synthesis. No all-cuts modal verdict is inferred
from exact-cut native results. Time scaling includes *all* clock thresholds.
"""

from copy import deepcopy
from fractions import Fraction as Q
from math import lcm
from subprocess import TimeoutExpired
from pathlib import Path
import hashlib, json
from kp_nd_synthesis import point, locate, validate_request
from kp_source_nd import (
    prepare,
    synthesize,
    require_matching_result,
    synthesis_identity,
)
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis
from kp_nta_bridge import compare_native, native_formula, need

MAX_SCALED = 10000  # conservative existing source-constant range
SCOPE = (
    "Exact rational point audit; native endpoint BMC at one exact action cut. "
    "Uniform positive scaling of all hidden clocks and guard constants; "
    "no native whole-region or unbounded verification claim."
)


def instantiate(source, req, raw):
    src, names = prepare(deepcopy(source), deepcopy(req))
    p = point(raw, names)
    need(
        all(0 <= v <= req["box"][k] for k, v in zip(names, p)),
        "Point outside parameter box",
    )
    params = dict(zip(names, p))
    for kind, slots in req["assignments"].items():
        limits = src.deadlines if kind == "deadline" else src.ages
        for slot, name in slots.items():
            limits[slot] = params[name]
    return src, params


def integral_instance(source, req, raw):
    src, params = instantiate(source, req, raw)
    constants = [Q(v) for v in (*src.deadlines.values(), *src.ages.values())]
    scale = lcm(*(x.denominator for x in constants))
    need(
        scale <= MAX_SCALED and all(0 <= v * scale <= MAX_SCALED for v in constants),
        "Exact native integer scaling exceeds supported range; no native verdict",
    )
    for limits in (src.deadlines, src.ages):
        for k, v in limits.items():
            value = Q(v) * scale
            need(value.denominator == 1, "Nonintegral scaled guard")
            limits[k] = int(value)
    return src, params, scale


def check_point(
    source,
    req,
    raw,
    query,
    *,
    cut=None,
    mode="factored",
    native_variant="archive",
    timeout_ms=2000,
    max_nodes=50000,
    result=None,
    artifact_dir=None,
):
    validate_request(req)
    need(query in req["queries"], "Unknown synthesis query")
    need(mode in ("product", "compositional", "factored"), "Unknown NTA mode")
    need(native_variant in ("archive", "nested"), "Unknown native translator")
    need(
        type(timeout_ms) is int and 100 <= timeout_ms <= 20000,
        "Invalid native solver timeout",
    )
    if req["depth_mode"] == "exact":
        need(
            cut is None or cut == req["depth"],
            "Native action cut differs from exact synthesis cut",
        )
        cut = req["depth"]
    need(
        type(cut) is int and 0 <= cut <= 40, "Explicit native action cut 0..40 required"
    )
    formula = req["queries"][query]
    src, params = instantiate(source, req, raw)
    r = result if result is not None else synthesize(source, {**req, "trace": False})
    require_matching_result(source, req, r)
    c = locate(r, tuple(params.values()))
    region = next(q["status"] for q in c["queries"] if q["name"] == query)
    graph = explore(src, max_nodes=max_nodes)

    def evaluate(s, g, depth):
        return (
            "sat"
            if Analysis(s, g["layers"], depth).query(formula)["status"] == "reachable"
            else "unsat"
        )

    dbm_region = evaluate(
        src, graph, req["depth"] if req["depth_mode"] == "exact" else None
    )
    exact = evaluate(src, graph, cut)
    same_scope = req["depth_mode"] == "exact"
    out = {
        "status": "complete",
        "scope": SCOPE,
        "source_sha256": hashlib.sha256(
            json.dumps(source, sort_keys=True, allow_nan=False).encode()
        ).hexdigest(),
        "identity": synthesis_identity(source, req),
        "point": {k: str(v) for k, v in params.items()},
        "cell": {k: c[k] for k in ("id", "dimension", "representative")},
        "query": query,
        "formula": formula,
        "synthesis_depth_mode": req["depth_mode"],
        "synthesis_depth": req["depth"],
        "native_action_cut": cut,
        "region_status": region,
        "dbm_region_status": dbm_region,
        "dbm_exact_status": exact,
        "region_dbm_agreement": region == dbm_region,
        "native_region_comparable": same_scope,
        "native_status": "unknown",
        "native_dbm_agreement": None,
        "native_region_agreement": None,
        "nta_mode": mode,
        "native_variant": native_variant,
        "timeout_ms": timeout_ms,
        "zone_nodes": graph["zone_nodes"],
    }
    if region != dbm_region:
        out.update(
            status="unknown",
            error="Region and original-unit DBM disagree; no combined verdict",
        )
        return out
    try:
        scaled, _, scale = integral_instance(source, req, raw)
        out["time_scale"] = scale
        out["scaled_limits"] = {"deadline": scaled.deadlines, "max_age": scaled.ages}
        g = explore(scaled, max_nodes=max_nodes)
        need(
            graph["layers"] == g["layers"] and graph["edges"] == g["edges"],
            "Scaled and original DBM graphs disagree",
        )
        need(
            evaluate(scaled, g, cut) == exact,
            "Scaled and original exact-cut formula disagree",
        )
        out["scale_dbm_agreement"] = True
        native_formula(scaled, formula, nested=native_variant == "nested")
        if mode == "product":
            from kp_nta_bridge import compile_source as compiler
        elif mode == "compositional":
            from kp_compositional_nta import compile_compositional as compiler
        else:
            from kp_factored_observers import compile_factored as compiler
        b = compiler(scaled)
        native = compare_native(
            scaled,
            formula,
            cut,
            compiled=b,
            max_nodes=max_nodes,
            timeout_ms=timeout_ms,
            artifact_dir=artifact_dir,
            native_variant=native_variant,
        )
        out["native"] = native
        out["native_status"] = native["native_status"]
        need(
            native["source_status"] == exact,
            "Native comparison used a different source verdict",
        )
        if native["native_status"] in ("sat", "unsat"):
            out["native_dbm_agreement"] = native["native_status"] == exact
            if same_scope:
                out["native_region_agreement"] = native["native_status"] == region
        if native.get("witness_status") == "validated":
            # Native trace and guard audit remain in scaled units. The mapped
            # timestamp sequence is replayed again in the ORIGINAL source.
            witness = native["native_witness"]
            rows = [
                {"event": row["event"], "time": str(Q(row["time"]) / scale)}
                for row in witness["source_events"]
            ]
            # Validate with source actions, not with scaled constraints.
            state = src.initial
            origins = {}
            prev = Q(0)
            for row in rows:
                t = Q(row["time"])
                need(t > prev, "Unscaled time is not strictly increasing")
                prev = t
                choices = [x for x in src.actions(state) if x[0] == tuple(row["event"])]
                need(len(choices) == 1, "Ambiguous unscaled witness event")
                _, state, guards, gen = choices[0]
                for name, op, limit in guards:
                    need(
                        name in origins
                        and (
                            t - origins[name] <= limit
                            if op == "<="
                            else t - origins[name] > limit
                        ),
                        "Unscaled witness violates original guard",
                    )
                need(
                    not set(gen) & origins.keys(), "Unscaled witness repeats generation"
                )
                origins.update({x: t for x in gen})
            a = Analysis(src, graph["layers"], cut)
            from kp_epistemic_partitions import parse

            need(
                state in a.states
                and a.states.index(state)
                in (a.roots & a.index.evaluate(parse(formula))),
                "Unscaled witness fails original formula",
            )
            out["original_unit_witness"] = {
                "events": rows,
                "status": "validated",
                "units": "original",
            }
        if native["status"] != "complete":
            out.update(
                status="partial",
                error=native.get("error", "Native result inconclusive"),
            )
    except (
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        ArithmeticError,
        OSError,
        TimeoutExpired,
    ) as e:
        out.update(
            status="partial",
            error=str(e),
            native_status="unknown",
            native_dbm_agreement=None,
            native_region_agreement=None,
        )
    return out


def main():
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("request", type=Path)
    p.add_argument("--point", nargs="+", required=True)
    p.add_argument("--query", required=True)
    p.add_argument("--cut", type=int)
    p.add_argument(
        "--mode", choices=("product", "compositional", "factored"), default="factored"
    )
    p.add_argument("--variant", choices=("archive", "nested"), default="archive")
    p.add_argument("--timeout-ms", type=int, default=2000)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--artifacts", type=Path)
    args = p.parse_args()
    try:
        r = check_point(
            json.loads(args.source.read_text()),
            json.loads(args.request.read_text()),
            args.point,
            args.query,
            cut=args.cut,
            mode=args.mode,
            native_variant=args.variant,
            timeout_ms=args.timeout_ms,
            artifact_dir=args.artifacts,
        )
    except (
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        ArithmeticError,
        OSError,
        TimeoutExpired,
    ) as e:
        r = {"status": "unknown", "error": str(e), "scope": SCOPE}
    args.output.write_text(json.dumps(r, indent=2, allow_nan=False) + "\n")
    print(
        json.dumps(
            {k: v for k, v in r.items() if k not in ("native", "original_unit_witness")}
        )
    )
    return 0 if r["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
