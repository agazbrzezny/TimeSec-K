#!/usr/bin/env python3
"""Exact homogeneous two-threshold synthesis for audited acyclic singleton KP NTAs.

The continuous family is defined by substitution in a typed guard template.
A complete finite partition of the nonnegative real quadrant follows from
simple cycles of timestamp difference constraints, not interpolation.
Integer representative compilations must pass the existing independent audit.
"""

from __future__ import annotations
import argparse
import copy
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from kp_clock_zones import Model
from kp_dbm_api import LOCK, MAX_DEPTH, MAX_ZONES, TIMEOUT
from kp_epistemic_partitions import MAX_WORLDS, PartitionAnalysis
from kp_live_clocks import LiveClockExploration
from kp_parameter_sweep import D, F, compile_point, signature, validate_formulas
from kp_variant_comparison import MAX_QUERIES, verdict

MAX_REGIONS = 257
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
SCOPE = (
    "Exact sign-cell synthesis for the nonnegative real two-parameter "
    "family of a fixed audited acyclic singleton KP NTA with zero initial "
    "clocks, empty invariants, positive delays, hidden clocks, fixed "
    "location atoms/observations and no other nonzero guard constants. "
    "At representative integer points the compiler is independently audited. "
    "Claims concern EF(phi), including nested epistemic phi, and the "
    "specified all-reachable or exact-cut alternative universe. No "
    "general parametric timed-automaton or unbounded-session claim."
)


def options(req):
    fields = {"slot", "queries", "goals", "depth_mode", "depth", "trace", "max_zones"}
    if not isinstance(req, dict) or set(req) != fields:
        raise ValueError(
            "Explicit slot, named queries, named goals, scope, trace and zone cap required"
        )
    if not isinstance(req["slot"], str) or not re.fullmatch(
        r"[1-9]\d*:[1-9]\d*", req["slot"]
    ):
        raise ValueError("Expected session:step slot")
    for key in ("queries", "goals"):
        d = req[key]
        if (
            not isinstance(d, dict)
            or not 1 <= len(d) <= MAX_QUERIES
            or any(not isinstance(k, str) or not NAME.fullmatch(k) for k in d)
        ):
            raise ValueError("Require 1 to 8 distinct named " + key)
    for name, goal in req["goals"].items():
        if (
            not isinstance(goal, dict)
            or not goal
            or not set(goal) <= set(req["queries"])
            or any(v not in ("sat", "unsat") for v in goal.values())
        ):
            raise ValueError(
                "Goal " + name + " must specify expected SAT/UNSAT for named queries"
            )
    if req["depth_mode"] == "all":
        if req["depth"] is not None:
            raise ValueError("All-reachable mode does not take a bound")
    elif req["depth_mode"] == "exact":
        if type(req["depth"]) is not int or not 0 <= req["depth"] <= MAX_DEPTH:
            raise ValueError("Invalid exact cut")
    else:
        raise ValueError("Choose all or exact")
    if (
        type(req["trace"]) is not bool
        or type(req["max_zones"]) is not int
        or not 1 <= req["max_zones"] <= MAX_ZONES
    ):
        raise ValueError("Invalid trace flag or zone cap")


def typed_template(model, slot):
    """Only one configured slot, with exactly identified d/f guard occurrences.

    In addition to the sweep signature, retain which threshold each guard
    denotes, even when the baseline constants happen to be equal.
    """
    sig = signature(model, slot)
    policy = model.meta["kp_knowledge"]["key_policy"]
    if set(policy[D]) != {slot} or set(policy[F]) != {slot}:
        raise ValueError(
            "Synthesis requires exactly one timed slot with both thresholds"
        )
    selected = {}

    def add(decision, field, info, op, kind):
        key = (decision["component"], decision[field], int(info["clock"][1:]))
        if key in selected:
            raise ValueError("Ambiguous parameter guard occurrence")
        selected[key] = (op, kind, info["limit"])

    for dec in model.meta["active_delivery"]["decisions"]:
        if f'{dec["session"]}:{dec["step"]}' != slot or dec["outcome"] != "accept":
            continue
        d, f = dec["deadline"], dec["received_age"]
        add(dec, "decision_label", d, "<=", "d")
        add(dec, "timeout_label", d, ">", "d")
        add(dec, "age_reject_label", d, "<=", "d")
        add(dec, "decision_label", f, "<=", "f")
        add(dec, "age_reject_label", f, ">", "f")
    if not selected:
        raise ValueError("No selected parameter guards")
    seen = set()
    rows = []
    for (c, src), outgoing in sorted(model.out.items()):
        for label, (dst, guards, resets) in sorted(outgoing.items()):
            terms = []
            for clock, op, constant in guards:
                key = (c, label, clock)
                if key in selected:
                    expected_op, kind, value = selected[key]
                    if (
                        c not in model.env
                        or key in seen
                        or (op, constant) != (expected_op, value)
                    ):
                        raise ValueError(
                            "Unexpected parameter guard owner, multiplicity or value"
                        )
                    seen.add(key)
                else:
                    if constant != 0:
                        raise ValueError(
                            "Nonzero fixed guard outside homogeneous family"
                        )
                    kind = "zero"
                terms.append((clock, op, kind))
            rows.append((c, src, label, dst, tuple(terms), resets))
    if seen != set(selected):
        raise ValueError("Missing typed guard occurrence")
    return sig, tuple(rows)


def occurrence_bounds(model, rows):
    """Conservative maximum parameter-edge counts per complete discrete path.

    Every synchronous event advances exactly one acyclic environment component
    (checked by Model); parameter guards are owned by that component only.
    The sum of maximum weighted paths ignores local synchronization and is an
    upper bound, not an assumption about feasible executions.
    """
    adj = {}
    for c, src, _, dst, terms, _ in rows:
        weights = tuple(
            sum((2 if op in ("=", "==") else 1) for _, op, kind in terms if kind == p)
            for p in ("d", "f")
        )
        if c in model.env:
            adj.setdefault((c, src), []).append((dst, weights))
        elif any(weights):
            raise ValueError("Parameter in observation component")

    @lru_cache(None)
    def longest(c, loc, kind):
        return max(
            (w[kind] + longest(c, dst, kind) for dst, w in adj.get((c, loc), ())),
            default=0,
        )

    by_component = {
        str(c): [longest(c, 0, i) for i in range(2)] for c in sorted(model.env)
    }
    bounds = [sum(v[i] for v in by_component.values()) for i in range(2)]
    if min(bounds) < 1:
        raise ValueError("No reachable structural path containing both parameter types")
    return {
        "deadline": bounds[0],
        "max_age": bounds[1],
        "by_execution_component": by_component,
    }


def regions(d_bound, f_bound):
    """Disjoint exact partition. Ratio r=d/f for f>0; axes explicit.

    In a simple timestamp cycle, the coefficient of d is bounded in absolute
    value by d_bound, and similarly f. Every nontrivial positive zero of
    a*d+b*f is therefore among b/a (in reduced form).
    """
    if any(type(v) is not int or v < 1 for v in (d_bound, f_bound)):
        raise ValueError("Positive integer occurrence bounds required")
    if d_bound * f_bound > 10000:
        raise ValueError("Parameter coefficient budget exceeded; no synthesis")
    rays = sorted(
        {Fraction(b, a) for a in range(1, d_bound + 1) for b in range(1, f_bound + 1)}
    )
    if 2 * len(rays) + 4 > MAX_REGIONS:
        raise ValueError("Region cap exceeded; no synthesis")

    def record(kind, label, d, f, **kw):
        if not (0 <= d <= 10000 and 0 <= f <= 10000):
            raise ValueError("Representative outside supported integer compiler domain")
        return {
            "id": kind + "_" + str(d) + "_" + str(f),
            "kind": kind,
            "condition": label,
            "representative": {"deadline": d, "max_age": f},
            **kw,
        }

    result = [
        record("origin", "d = 0 and f = 0", 0, 0),
        record("axis_d0", "d = 0 and f > 0", 0, 1),
        record("axis_f0", "d > 0 and f = 0", 1, 0),
    ]
    lo = Fraction(0)
    for hi in rays + [None]:
        # Mediant is strictly between finite bounds. Beyond the last ray,
        # numerator+denominator over denominator is strictly larger.
        if hi is None:
            mid = Fraction(lo.numerator + lo.denominator, lo.denominator)
        else:
            mid = Fraction(lo.numerator + hi.numerator, lo.denominator + hi.denominator)
        condition = f"d > 0, f > 0, {lo} < d/f" + ("" if hi is None else f" < {hi}")
        result.append(
            record(
                "sector",
                condition,
                mid.numerator,
                mid.denominator,
                lower=str(lo),
                upper=None if hi is None else str(hi),
            )
        )
        if hi is not None:
            result.append(
                record(
                    "ray",
                    f"d > 0, f > 0, d/f = {hi}",
                    hi.numerator,
                    hi.denominator,
                    ratio=str(hi),
                )
            )
            lo = hi
    return result


def locate(regions, deadline, max_age):
    # Reject floats: exact fractions or decimal strings only, never rounded ratios.
    if isinstance(deadline, (float, bool)) or isinstance(max_age, (float, bool)):
        raise ValueError("Use exact rational or integer values")
    d, f = Fraction(deadline), Fraction(max_age)
    if d < 0 or f < 0:
        raise ValueError("Thresholds must be nonnegative")
    matches = []
    for r in regions:
        kind = r["kind"]
        if kind == "origin":
            yes = d == f == 0
        elif kind == "axis_d0":
            yes = d == 0 and f > 0
        elif kind == "axis_f0":
            yes = d > 0 and f == 0
        elif kind == "ray":
            yes = d > 0 and f > 0 and d / f == Fraction(r["ratio"])
        elif kind == "sector":
            yes = (
                d > 0
                and f > 0
                and Fraction(r["lower"]) < d / f
                and (r["upper"] is None or d / f < Fraction(r["upper"]))
            )
        else:
            raise ValueError("Unknown region type")
        if yes:
            matches.append(r)
    if len(matches) != 1:
        raise ValueError("Partition is not unique and exhaustive at point")
    return matches[0]


def goal_status(queries, goal):
    values = {q["name"]: q["status"] for q in queries}
    if any(values.get(name) not in ("sat", "unsat") for name in goal):
        return "unknown"
    return "meets" if all(values[name] == v for name, v in goal.items()) else "violates"


def synthesize(
    folder, req, *, max_regions=MAX_REGIONS, expected_digest=None, workspace=None
):
    options(req)
    start = time.monotonic()
    folder = Path(folder)
    model = Model(folder)
    if expected_digest is not None and model.digest != expected_digest:
        raise ValueError("Registered model digest differs; no synthesis")
    slot = req["slot"]
    sig, rows = typed_template(model, slot)
    validate_formulas(model, list(req["queries"].values()))
    bounds = occurrence_bounds(model, rows)
    cells = regions(bounds["deadline"], bounds["max_age"])
    if (
        type(max_regions) is not int
        or not 1 <= max_regions <= MAX_REGIONS
        or len(cells) > max_regions
    ):
        raise ValueError("Region cap exceeded; no synthesis")
    original = model.meta["kp_knowledge"]["key_policy"]
    for cell in cells:
        d = cell["representative"]["deadline"]
        f = cell["representative"]["max_age"]
        t = time.monotonic()
        policy = copy.deepcopy(original)
        policy[D][slot] = d
        policy[F][slot] = f
        cell["policy"] = policy
        try:
            with tempfile.TemporaryDirectory(
                prefix="timesec-synthesis-", dir=workspace
            ) as td:
                m = compile_point(folder, policy, Path(td))
                if typed_template(m, slot) != (sig, rows):
                    raise ValueError(
                        "Typed structural correspondence failed; no region verdict"
                    )
                cell.update(
                    model_sha256=m.digest,
                    metadata_sha256=m.meta_digest,
                    source_sha256=m.source_digest,
                    observation_sha256=m.obs_digest,
                    typed_correspondence="validated",
                    local_audit=m.audit["status"],
                )
                e = LiveClockExploration(m, req["max_zones"])
                an = PartitionAnalysis(e, req["depth"], MAX_WORLDS)
                cell.update(
                    zones=len(e.nodes),
                    worlds=len(an.worlds),
                    eligible_roots=len(an.eligible),
                )
                cell["queries"] = [
                    {"name": name, **verdict(an, q, req["trace"])}
                    for name, q in req["queries"].items()
                ]
        except (ValueError, RuntimeError, OSError, KeyError) as ex:
            cell["error"] = str(ex)
            cell["queries"] = [
                {"name": name, "formula": q, "status": "unknown", "error": str(ex)}
                for name, q in req["queries"].items()
            ]
        cell["status"] = (
            "complete"
            if all(q["status"] in ("sat", "unsat") for q in cell["queries"])
            else "partial"
        )
        cell["goals"] = {
            name: goal_status(cell["queries"], goal)
            for name, goal in req["goals"].items()
        }
        cell["elapsed_s"] = round(time.monotonic() - t, 6)
    counts = {
        s: sum(q["status"] == s for c in cells for q in c["queries"])
        for s in ("sat", "unsat", "unknown")
    }
    goals = {
        name: {
            s: [c["id"] for c in cells if c["goals"][name] == s]
            for s in ("meets", "violates", "unknown")
        }
        for name in req["goals"]
    }
    return {
        "status": "complete" if counts["unknown"] == 0 else "partial",
        "scope": SCOPE,
        "request": req,
        "baseline": {
            "model_sha256": model.digest,
            "source_sha256": model.source_digest,
            "observation_sha256": model.obs_digest,
            "metadata_sha256": model.meta_digest,
        },
        "certificate": {
            "method": "homogeneous_simple_cycle_sign_partition",
            "occurrence_bounds": bounds,
            "typed_template_sha256": hashlib.sha256(
                json.dumps(rows, sort_keys=True).encode()
            ).hexdigest(),
            "region_count": len(cells),
            "representatives": "exact integers; region verdicts concern the continuous fixed-template family",
            "coverage": "all d >= 0 and f >= 0, including axes and strict boundary rays",
        },
        "regions": cells,
        "counts": counts,
        "goals": goals,
        "limits": {
            "max_zones": req["max_zones"],
            "max_worlds": MAX_WORLDS,
            "max_regions": max_regions,
        },
        "elapsed_s": round(time.monotonic() - start, 6),
    }


def solve_synthesis(payload, models, model_dir, validate_selected):
    if not isinstance(payload, dict) or not {"model", "scenario"} <= set(payload):
        raise ValueError("Explicit registered model and scenario required")
    ident, scenario = payload["model"], payload["scenario"]
    if not isinstance(ident, str) or not isinstance(scenario, str):
        raise ValueError("Invalid model or scenario")
    req = {k: v for k, v in payload.items() if k not in ("model", "scenario")}
    options(req)
    record = models.get(ident)
    if (
        not record
        or not (record.get("kp_experiment") or {}).get("active_delivery")
        or record.get("joint_experiment")
    ):
        raise ValueError("Synthesis requires a registered singleton active KP model")
    validate_selected(ident, scenario)
    digest = record.get("model_sha256")
    policy = record["kp_experiment"].get("key_policy") or {}
    slot = req["slot"]
    if not isinstance(digest, str) or len(digest) != 64:
        raise ValueError("Missing registered model digest")
    if set(policy.get(D, {})) != {slot} or set(policy.get(F, {})) != {slot}:
        raise ValueError(
            "Synthesis requires exactly one timed slot with both thresholds"
        )
    if not LOCK.acquire(blocking=False):
        return {
            "status": "unknown",
            "error": "Another DBM analysis is running; no verdict",
        }
    try:
        try:
            # Parent owns scratch root, even if worker is killed by timeout.
            with tempfile.TemporaryDirectory(prefix="timesec-synthesis-worker-") as tmp:
                worker = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        str(model_dir(ident)),
                        "--worker-digest",
                        digest,
                        "--workspace",
                        tmp,
                    ],
                    input=json.dumps(req),
                    text=True,
                    capture_output=True,
                    timeout=TIMEOUT,
                )
        except subprocess.TimeoutExpired:
            return {
                "status": "unknown",
                "error": "Synthesis time limit exceeded; no verdict",
            }
        if worker.returncode:
            return {
                "status": "unknown",
                "error": "Synthesis worker failed; no verdict",
                "detail": worker.stderr[-500:],
            }
        return json.loads(worker.stdout)
    finally:
        LOCK.release()


def strict_json(raw):
    def unique(items):
        obj = {}
        for k, v in items:
            if k in obj:
                raise ValueError("Duplicate JSON key " + k)
            obj[k] = v
        return obj

    return json.loads(raw, object_pairs_hook=unique)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--request", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--max-regions", type=int, default=MAX_REGIONS)
    p.add_argument("--worker-digest")
    p.add_argument("--workspace", type=Path)
    a = p.parse_args()
    if not a.worker_digest and (a.request is None or a.output is None):
        p.error("--request and --output are required")
    try:
        req = strict_json(
            sys.stdin.read() if a.worker_digest else a.request.read_text()
        )
        result = synthesize(
            a.folder,
            req,
            max_regions=a.max_regions,
            expected_digest=a.worker_digest,
            workspace=a.workspace,
        )
    except (ValueError, RuntimeError, OSError, KeyError) as ex:
        result = {"status": "unknown", "error": str(ex), "scope": SCOPE}
    data = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if a.worker_digest:
        print(data, end="")
        return 0
    a.output.write_text(data)
    print(result["status"], result.get("counts", result.get("error")))
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
