"""Compare audited KP policy variants with explicit, partial atom correspondence.

Never match by atom number or natural-language description. A missing or ambiguous
semantic key is UNMAPPED, not false. Both variants must have identical source
schedule bytes. Each model is explored once for the whole suite.
"""

from __future__ import annotations
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import time
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration
from kp_epistemic_partitions import parse, PartitionAnalysis, MAX_WORLDS
from kp_dbm_api import LOCK, MAX_DEPTH, MAX_ZONES, TIMEOUT

MAX_QUERIES = 8


def options(req):
    if not isinstance(req, dict) or set(req) != {
        "baseline",
        "candidate",
        "queries",
        "depth_mode",
        "depth",
        "trace",
        "max_zones",
    }:
        raise ValueError(
            "Explicit comparison models, queries, scope, trace and zone cap required"
        )
    for side in ("baseline", "candidate"):
        spec = req[side]
        if (
            not isinstance(spec, dict)
            or set(spec) != {"model", "scenario"}
            or any(not isinstance(v, str) or not v for v in spec.values())
        ):
            raise ValueError(
                "Explicit compiled model and scenario required for each variant"
            )
    if req["baseline"]["model"] == req["candidate"]["model"]:
        raise ValueError("Choose two different registered variants")
    if (
        not isinstance(req["queries"], list)
        or not 1 <= len(req["queries"]) <= MAX_QUERIES
    ):
        raise ValueError(f"Provide one to {MAX_QUERIES} formulas in baseline notation")
    for f in req["queries"]:
        parse(f)
    if req["depth_mode"] == "all":
        if req["depth"] is not None:
            raise ValueError("All-reachable mode does not take a bound")
    elif req["depth_mode"] == "exact":
        if type(req["depth"]) is not int or not 0 <= req["depth"] <= MAX_DEPTH:
            raise ValueError("Invalid exact cut")
    else:
        raise ValueError("Choose all or exact for both variants")
    if (
        type(req["trace"]) is not bool
        or type(req["max_zones"]) is not int
        or not 1 <= req["max_zones"] <= MAX_ZONES
    ):
        raise ValueError("Invalid trace flag or zone cap")


def semantic_catalog(model):
    """Only compiler-provided local keys, uniquely identified mismatching
    receiver locations and normal completion. Drop ambiguous keys *and* atoms.
    Receipt, accepted/rejected, timeout and age rejection are distinct.
    """
    keys = defaultdict(set)

    def add(key, p):
        if p is None:
            return
        if (
            not isinstance(p, str)
            or not p.startswith("p")
            or not p[1:].isdigit()
            or int(p[1:]) not in model.declared
        ):
            raise ValueError("Semantic key references an undeclared atom")
        keys[key].add(int(p[1:]))

    for key, p in model.meta["kp_knowledge"]["properties"].items():
        add(("local", key), p)
    active = model.meta["active_delivery"]
    for d in active.get("decisions", []):
        # Ground-matching receipt can have several indistinguishable routes.
        # Do not silently coalesce them or map normal acceptance to completion.
        if d["match"]:
            continue
        for field in (
            "receipt_atom",
            "accepted_atom",
            "rejected_atom",
            "timeout_atom",
            "age_reject_atom",
        ):
            add(
                (
                    "decision",
                    d["session"],
                    d["step"],
                    d["receiver"],
                    d["message"],
                    d["expected"],
                    field,
                ),
                d.get(field),
            )
    last = {}
    for e in model.meta["events"]:
        if e["phase"] == "deliver" and e["sender"] != "I":
            c = e["execution_component"]
            last[c] = max(last.get(c, 0), 2 * e["step"])
    for c, loc in last.items():
        if c not in model.env:
            raise ValueError("Invalid execution component")
        ps = model.values[c].get(loc, set())
        # Base reference location has exactly one location proposition. Be
        # conservative if a future compiler supplies a different valuation.
        if len(ps) == 1:
            add(("normal_completion", c + 1), f"p{next(iter(ps))}")
    unique = {k: next(iter(v)) for k, v in keys.items() if len(v) == 1}
    reverse = defaultdict(set)
    for k, p in unique.items():
        reverse[p].add(k)
    # Exclude an atom involved in *any* ambiguous key as well as aliases.
    ambiguous = {p for v in keys.values() if len(v) != 1 for p in v}
    return {
        k: p for k, p in unique.items() if len(reverse[p]) == 1 and p not in ambiguous
    }


def translate(ast, left, right, agents):
    rev = {p: k for k, p in left.items()}
    mapping = {}
    errors = []

    def visit(x):
        op = x[0]
        if op == "atom":
            p = x[1]
            key = rev.get(p)
            q = right.get(key)
            if key is None:
                errors.append(f"p{p}: no unique supported semantic key")
            elif q is None:
                errors.append(
                    f"p{p}: semantic key missing or ambiguous in candidate: {key}"
                )
            mapping[p] = {
                "baseline": f"p{p}",
                "key": list(key) if key else None,
                "candidate": f"p{q}" if q is not None else None,
            }
            return f"p{q}" if q is not None else "?"
        if op == "not":
            return "~" + visit(x[1])
        if op in ("and", "or"):
            return (
                "("
                + visit(x[1])
                + (" & " if op == "and" else " | ")
                + visit(x[2])
                + ")"
            )
        if op == "modal":
            if not set(x[2]) <= set(agents):
                errors.append("Observer missing in candidate: " + ",".join(x[2]))
            return x[1] + "[" + ",".join(x[2]) + "](" + visit(x[3]) + ")"
        raise ValueError("Unsupported formula node")

    f = "EF(" + visit(ast) + ")"
    return (None if errors else f), list(mapping.values()), list(dict.fromkeys(errors))


def verdict(analysis, f, trace):
    try:
        r = analysis.query(f, include_witness=trace)
        r.pop("truth_values", None)
        return {
            "status": "sat" if r["status"] == "reachable" else "unsat",
            "formula": f,
            "result": r,
        }
    except (ValueError, RuntimeError, KeyError) as e:
        return {"status": "unknown", "formula": f, "error": str(e)}


def evaluate(req, specs):
    options(req)
    start = time.monotonic()
    models = {s: Model(Path(specs[s]["folder"])) for s in ("baseline", "candidate")}
    for s, m in models.items():
        if m.digest != specs[s]["digest"]:
            raise ValueError("Registered model digest differs; no comparison")
    a, b = models["baseline"], models["candidate"]
    if a.source_digest != b.source_digest:
        raise ValueError(
            "Different ground reference schedules; automatic correspondence is not supported"
        )
    catalogs = {s: semantic_catalog(m) for s, m in models.items()}
    analyses = {}
    info = {}
    for s, m in models.items():
        t = time.monotonic()
        base = {
            "model": req[s]["model"],
            "scenario": req[s]["scenario"],
            "model_sha256": m.digest,
            "source_sha256": m.source_digest,
            "observer_sha256": m.obs_digest,
            "metadata_sha256": m.meta_digest,
            "policy": m.meta["kp_knowledge"]["key_policy"],
            "semantic_keys": len(catalogs[s]),
        }
        try:
            e = LiveClockExploration(m, req["max_zones"])
            an = PartitionAnalysis(e, req["depth"], MAX_WORLDS)
            analyses[s] = an
            info[s] = {
                **base,
                "status": "complete",
                "zones": len(e.nodes),
                "worlds": len(an.worlds),
                "eligible_roots": len(an.eligible),
                "exploration_and_index_s": round(time.monotonic() - t, 6),
            }
        except (ValueError, RuntimeError) as ex:
            info[s] = {**base, "status": "unknown", "error": str(ex)}
    rows = []
    for f in req["queries"]:
        target, mapping, errors = translate(
            parse(f), catalogs["baseline"], catalogs["candidate"], b.agents
        )
        # Invalid baseline formula must not be used to compare against anything.
        # The partition evaluator validates declared atoms and observer groups.
        left = (
            verdict(analyses["baseline"], f, req["trace"])
            if "baseline" in analyses
            else {"status": "unknown", "formula": f, "error": info["baseline"]["error"]}
        )
        if errors:
            right = {"status": "unmapped", "formula": None, "error": "; ".join(errors)}
        elif left["status"] == "unknown":
            right = {
                "status": "unknown",
                "formula": target,
                "error": "Baseline not decided; comparison not evaluated",
            }
        elif "candidate" in analyses:
            right = verdict(analyses["candidate"], target, req["trace"])
        else:
            right = {
                "status": "unknown",
                "formula": target,
                "error": info["candidate"]["error"],
            }
        comparable = left["status"] in ("sat", "unsat") and right["status"] in (
            "sat",
            "unsat",
        )
        rows.append(
            {
                "baseline": left,
                "candidate": right,
                "mapping": mapping,
                "mapping_errors": errors,
                "comparison": (
                    (left["status"] + " -> " + right["status"])
                    if comparable
                    else "not_comparable"
                ),
            }
        )
    return {
        "status": (
            "complete"
            if all(r["comparison"] != "not_comparable" for r in rows)
            else "partial"
        ),
        "scope": "Same audited ground schedule; policy variants; EF endpoints and fixed KP local observations. No automatic security verdict.",
        "depth_mode": req["depth_mode"],
        "depth": req["depth"],
        "models": info,
        "rows": rows,
        "limits": {
            "max_zones": req["max_zones"],
            "max_worlds": MAX_WORLDS,
            "timeout_s": TIMEOUT,
        },
        "elapsed_s": round(time.monotonic() - start, 6),
    }


def solve_comparison(req, models, model_dir, validate_selected):
    options(req)
    specs = {}
    for s in ("baseline", "candidate"):
        ident = req[s]["model"]
        rec = models.get(ident)
        if (
            not rec
            or not (rec.get("kp_experiment") or {}).get("active_delivery")
            or rec.get("joint_experiment")
        ):
            raise ValueError(
                "Both variants must be registered singleton active KP models"
            )
        validate_selected(ident, req[s]["scenario"])
        digest = rec.get("model_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("Missing registered model digest")
        specs[s] = {"folder": str(model_dir(ident)), "digest": digest}
    if not LOCK.acquire(blocking=False):
        return {
            "status": "unknown",
            "error": "Another DBM analysis is running; no verdict",
        }
    try:
        try:
            worker = subprocess.run(
                [sys.executable, str(Path(__file__).resolve())],
                input=json.dumps({"request": req, "specs": specs}),
                text=True,
                capture_output=True,
                timeout=TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "unknown",
                "error": "Comparison time limit exceeded; no verdict",
            }
        if worker.returncode:
            return {
                "status": "unknown",
                "error": "Comparison worker failed; no verdict",
                "detail": worker.stderr[-500:],
            }
        return json.loads(worker.stdout)
    finally:
        LOCK.release()


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        print(
            json.dumps(
                evaluate(data["request"], data["specs"]),
                ensure_ascii=False,
                allow_nan=False,
            )
        )
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        print(json.dumps({"status": "unknown", "error": str(exc)}, ensure_ascii=False))
