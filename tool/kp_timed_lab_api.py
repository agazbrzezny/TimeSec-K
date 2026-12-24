"""Local-only experimental source timed lab adapter; no native tools required."""

import hashlib, json, threading, re
from subprocess import TimeoutExpired
from pathlib import Path
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, vocabulary
from kp_source_nd import synthesize, at_point, SCOPE, canonical_sha
from kp_source_normalization import strict_json, atom as validate_atom
from kp_source_interpreter import atom

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PRESETS = {
    "timing": ("aamas_demo/timing", "kp_nd_synthesis/source_four_parameter_request"),
    "five": (
        "kp_nd_synthesis/five_parameter_model",
        "kp_nd_synthesis/source_five_parameter_request",
    ),
    "fresh": ("kp_source_lazy/fresh_2", None),
    "binding": (
        "kp_multibinding/timed_shape_request",
        "kp_nd_synthesis/binding_two_parameter_request",
    ),
    "binding_nonce": (
        "kp_multibinding/timed_nonce_request",
        "kp_nd_synthesis/binding_two_parameter_request",
    ),
    "independent_shape": (
        "kp_independent_bindings/shape_request",
        "kp_independent_bindings/four_parameter_request",
    ),
    "independent_nonce": (
        "kp_independent_bindings/nonce_request",
        "kp_independent_bindings/four_parameter_request",
    ),
}
PRESETS["nested_one"] = ("kp_nested_native/one_message", None)
PRESETS.update(
    {
        f"segment_{mode}": (
            f"kp_binding_segments/{mode}_request",
            "kp_binding_segments/three_parameter_request",
        )
        for mode in ("shape", "nonce", "shape_nonce", "nonce_shape")
    }
)
LOCK = threading.Lock()
CACHE = None


def preset(name):
    if name not in PRESETS:
        raise ValueError("Unknown lab preset")
    a, b = PRESETS[name]
    read = lambda p: strict_json((EXAMPLES / (p + ".json")).read_text())
    source = read(a)
    req = read(b) if b else None
    return {
        "source": source,
        "synthesis": req,
        "vocabulary": vocabulary(checked_source(source)),
        "backend": backend_scope(checked_source(source)),
        "formula": (
            "EF(p1 & K[B](~K[A](p1)))"
            if name == "nested_one"
            else (
                "EF(p11 & p12)"
                if name.startswith("segment_")
                else (
                    "EF(p10 & p11)"
                    if name in ("independent_shape", "independent_nonce")
                    else (
                        "EF(p7 & ~C[A,B](p7))"
                        if name == "timing"
                        else (
                            "EF(p6 & ~K[A](p6))"
                            if name == "binding"
                            else (
                                "EF(p6)"
                                if name == "binding_nonce"
                                else "EF(p1 & ~K[A](p1))"
                            )
                        )
                    )
                )
            )
        ),
    }


def checked_source(source):
    if not isinstance(source, dict):
        raise ValueError("Expected source request object")
    if set(source) - {
        "name",
        "ab",
        "knowledge_mode",
        "key_policy",
        "session_vars",
        "sessions",
        "bound",
        "scenario",
        "interpretations",
        "lifetimes",
        "delays",
        "outcome_observers",
        "compile_stale",
    }:
        raise ValueError("Unknown source request field")
    if not isinstance(source.get("ab"), str) or len(source["ab"]) > 16000:
        raise ValueError("Invalid or oversized AB source")
    policy = source.get("key_policy")
    if isinstance(policy, str):
        policy = strict_json(policy)
    from kp_project_import import FIELDS

    if not isinstance(policy, dict) or set(policy) - (FIELDS | {"binding_ends"}):
        raise ValueError("Unknown or invalid key policy field")
    # Fail closed on malformed policy containers before entering the interpreter.
    maps = {
        "inverses",
        "initial",
        "extra_generation",
        "timed_generation",
        "delivery_choices",
        "receiver_checks",
        "receiver_deadlines",
        "received_term_max_age",
        "receiver_timing_observations",
        "receiver_bindings",
        "binding_ends",
    }
    if any(not isinstance(policy[k], dict) for k in maps & policy.keys()):
        raise ValueError("Policy map must be an object")
    if not isinstance(policy.get("agents"), list) or not isinstance(
        policy.get("public"), list
    ):
        raise ValueError("Agent and public inventories must be arrays")
    for k in (
        "initial",
        "extra_generation",
        "timed_generation",
        "receiver_timing_observations",
    ):
        if any(
            not isinstance(v, list) or any(not isinstance(x, str) for x in v)
            for v in policy.get(k, {}).values()
        ):
            raise ValueError(k + " requires arrays of names")
    for v in policy.get("delivery_choices", {}).values():
        if (
            not isinstance(v, dict)
            or set(v) != {"drop", "inject"}
            or type(v["drop"]) is not bool
            or not isinstance(v["inject"], list)
            or any(not isinstance(x, str) for x in v["inject"])
        ):
            raise ValueError("Invalid delivery alternative declaration")
    src = source_from_request(
        source, max_sessions=20, max_session_steps=30, allow_bindings=True
    )
    target = policy.get("target_term")
    if not isinstance(target, str):
        raise ValueError("Target term must be an atomic name")
    validate_atom(target, src.n)
    if atom(target) not in src.universe:
        raise ValueError("Target term is not in the finite term universe")
    if len(src.generated) > 20 or len(src.universe) > 1000:
        raise ValueError("Interactive clock/term cap exceeded; no verdict")
    return src


def backend_scope(src):
    reasons = []
    if "binding_ends" in src.policy:
        reasons.append("explicit binding segment ends")
    if len(src.bindings) > 1:
        reasons.append("multiple private bindings")
    if src.n > 3 or src.n * src.m > 12:
        reasons.append("legacy active compilation size limit")
    from kp_nta_bridge import native_available

    return {
        "source_dbm": "validated structure",
        "legacy_nta": "unsupported" if reasons else "not checked",
        "reasons": reasons,
        "nta_bridge": "not compiled",
        "native_available": native_available(),
        "nested_native_available": native_available("nested"),
    }


def call(payload):
    global CACHE
    if not isinstance(payload, dict):
        raise ValueError("Expected lab request object")
    op = payload.get("operation")
    source = payload.get("source")
    if op == "generate":
        try:
            if set(payload) - {
                "operation",
                "sessions",
                "active",
                "policy",
                "deadline",
                "age",
            }:
                raise ValueError("Unexpected generator fields")
            from kp_segment_generator import generate, configuration

            source = generate(**{k: v for k, v in payload.items() if k != "operation"})
            src = checked_source(source)
            vocab = vocabulary(src)
            ids = [
                p
                for p, label in vocab.items()
                if ": binding " in label and "completed with foreign payload" in label
            ]
            return {
                "status": "complete",
                "source": source,
                "vocabulary": vocab,
                "backend": backend_scope(src),
                "formula": "EF(" + " & ".join("p" + str(p) for p in ids) + ")",
                "synthesis": configuration() if src.n == 1 else None,
            }
        except (ValueError, TypeError, KeyError) as e:
            return {"status": "unknown", "error": str(e), "scope": SCOPE}
    if op not in (
        "vocabulary",
        "query",
        "synthesis",
        "point",
        "section",
        "nta",
        "compare_native",
        "native_point",
    ):
        raise ValueError("Unknown lab operation")
    allowed = {"operation", "source"} | (
        {"synthesis", "point", "query", "depth", "nta_mode", "native_variant"}
        if op == "native_point"
        else (
            {"formula", "depth", "max_nodes", "nta_mode", "native_variant"}
            if op == "compare_native"
            else (
                {"formula", "depth", "max_nodes"}
                if op == "query"
                else (
                    {"nta_mode"}
                    if op == "nta"
                    else (
                        {"synthesis", "point", "axes"}
                        if op == "section"
                        else (
                            {"synthesis", "point"}
                            if op in ("synthesis", "point")
                            else set()
                        )
                    )
                )
            )
        )
    )
    if set(payload) - allowed:
        raise ValueError("Unexpected lab fields")
    if not LOCK.acquire(blocking=False):
        return {
            "status": "unknown",
            "error": "Another timed-lab analysis is running; no verdict",
        }
    try:
        src = checked_source(source)
        vocab = vocabulary(src)
        if op == "vocabulary":
            return {
                "status": "complete",
                "vocabulary": vocab,
                "agents": list(src.agents),
                "backend": backend_scope(src),
                "source_sha256": canonical_sha(source),
                "sessions": src.n,
                "messages_per_session": src.m,
            }
        mode = payload.get("nta_mode", "product")
        if op in ("nta", "compare_native") and mode not in (
            "product",
            "compositional",
            "factored",
        ):
            raise ValueError("Unknown NTA mode")
        if op == "nta":
            from kp_nta_bridge import compile_source, ParsedNetwork, native_available

            if mode in ("compositional", "factored"):
                from kp_compositional_nta import (
                    compile_compositional,
                    ParsedCompositional,
                )

                if mode == "factored":
                    from kp_factored_observers import (
                        compile_factored as compile_compositional,
                    )
                b = compile_compositional(src)
                m = ParsedCompositional(b)
            else:
                b = compile_source(src)
                m = ParsedNetwork(b["text"], b["observers"])
            meta = b["metadata"]
            components = []
            for i, ls in enumerate(m.locations):
                es = [
                    {
                        "from": l,
                        "to": v,
                        "label": label,
                        "guards": [list(x) for x in gs],
                        "resets": list(rs),
                    }
                    for l in sorted(ls)
                    for label, (v, gs, rs) in sorted(m.out[i, l].items())
                ]
                if mode == "factored":
                    f = meta["observer_factors"][i - src.n] if i >= src.n else None
                    name = (
                        "Session " + str(i + 1) + " execution"
                        if f is None
                        else "Agent "
                        + f["owner"]
                        + " / "
                        + (f["key"] or f["kind"] + " factor " + str(i - src.n + 1))
                    )
                    components.append({"name": name, "locations": len(ls), "edges": es})
                    continue
                components.append(
                    {
                        "name": (
                            (
                                "Session " + str(i + 1) + " execution"
                                if i < src.n
                                else "Agent " + src.agents[i - src.n] + " observation"
                            )
                            if mode == "compositional"
                            else (
                                "Execution product"
                                if i == 0
                                else "Agent " + src.agents[i - 1] + " observation"
                            )
                        ),
                        "locations": len(ls),
                        "edges": es,
                    }
                )
            return {
                "status": "complete",
                "model": b["text"],
                "observers": b["observers"],
                "metadata": meta,
                "components": components,
                "native_available": native_available(),
            }
        if op == "compare_native":
            from kp_nta_bridge import compare_native

            max_nodes = payload.get("max_nodes", 50000)
            if type(max_nodes) is not int or not 1 <= max_nodes <= 50000:
                raise ValueError("Invalid interactive zone cap")
            if mode in ("compositional", "factored"):
                from kp_compositional_nta import compile_compositional

                if mode == "factored":
                    from kp_factored_observers import (
                        compile_factored as compile_compositional,
                    )
                b = compile_compositional(src)
            else:
                b = None
            return compare_native(
                src,
                payload["formula"],
                payload.get("depth"),
                max_nodes=max_nodes,
                compiled=b,
                native_variant=payload.get("native_variant", "archive"),
            )
        if op == "query":
            max_nodes = payload.get("max_nodes", 50000)
            if type(max_nodes) is not int or not 1 <= max_nodes <= 50000:
                raise ValueError("Invalid interactive zone cap")
            depth = payload.get("depth")
            if depth is not None and (type(depth) is not int or not 0 <= depth <= 100):
                raise ValueError("Invalid interactive action cut")
            g = explore(src, max_nodes=max_nodes)
            r = Analysis(src, g["layers"], depth).query(payload["formula"], g)
            return {
                **r,
                "status": "sat" if r["status"] == "reachable" else "unsat",
                "formula": payload["formula"],
                "action_cut": depth,
                "source_sha256": canonical_sha(source),
                "root_scope": "all_reachable" if depth is None else "exact_action_cut",
                "alternative_scope": (
                    "all_reachable" if depth is None else "up_to_action_cut"
                ),
                "vocabulary": vocab,
                "zone_nodes": g["zone_nodes"],
                "edges": len(g["edges"]),
                "scope": SCOPE,
            }
        req = payload.get("synthesis")
        if not isinstance(req, dict):
            raise ValueError("Expected synthesis request object")
        if (
            len(req.get("box", {})) > 5
            or type(req.get("max_cells")) is not int
            or req["max_cells"] > 5000
        ):
            raise ValueError(
                "Interactive synthesis cap: 5 axes / 5000 cells; use Python API for larger requests"
            )
        req = {**req, "trace": False}
        key = hashlib.sha256(
            json.dumps([source, req], sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
        if CACHE is None or CACHE[0] != key:
            r = synthesize(source, req)
            CACHE = (key, r)
        r = CACHE[1]
        if op == "synthesis":
            return r
        raw = payload.get("point")
        values = (
            raw.values()
            if isinstance(raw, dict)
            else raw if isinstance(raw, list) else ()
        )
        if any(
            type(v) not in (int, str)
            or not re.fullmatch(r"[+-]?\d{1,12}(?:/\d{1,12}|\.\d{1,12})?", str(v))
            for v in values
        ):
            raise ValueError(
                "Use bounded integer, decimal or fraction coordinates; scientific notation is not accepted"
            )
        if op == "native_point":
            from kp_native_point import check_point

            return check_point(
                source,
                req,
                raw,
                payload["query"],
                cut=payload.get("depth"),
                mode=mode,
                native_variant=payload.get("native_variant", "archive"),
                result=r,
            )
        if op == "section":
            from kp_source_section import section

            return section(r, payload.get("axes"), raw)
        return at_point(source, {**req, "trace": True}, raw, result=r)
    except (
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        ArithmeticError,
        RecursionError,
        AttributeError,
        TimeoutExpired,
        OSError,
    ) as e:
        return {"status": "unknown", "error": str(e), "scope": SCOPE}
    finally:
        LOCK.release()
