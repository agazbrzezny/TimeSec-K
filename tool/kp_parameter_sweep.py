#!/usr/bin/env python3
"""Finite Cartesian sweep of two existing receiver timing thresholds.
Every point is rebuilt and independently audited; no interpolation or synthesis.
"""

from __future__ import annotations
import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from kp_clock_zones import Model
from kp_finite_knowledge import build
from kp_live_clocks import LiveClockExploration
from kp_epistemic_partitions import parse, PartitionAnalysis, MAX_WORLDS
from kp_dbm_api import LOCK, MAX_DEPTH, MAX_ZONES, TIMEOUT
from kp_variant_comparison import verdict, MAX_QUERIES
from scenario_tools import TRANS

MAX_AXIS = 5
MAX_CELLS = 25
D, F = "receiver_deadlines", "received_term_max_age"


def options(req):
    fields = {
        "model",
        "scenario",
        "slot",
        "deadlines",
        "ages",
        "queries",
        "depth_mode",
        "depth",
        "trace",
        "max_zones",
    }
    if not isinstance(req, dict) or set(req) != fields:
        raise ValueError(
            "Explicit model, slot, both axes, formulas, scope, trace and resource limit required"
        )
    for key in ("model", "scenario", "slot"):
        if not isinstance(req[key], str) or not req[key]:
            raise ValueError("Invalid " + key)
    if not re.fullmatch(r"[1-9]\d*:[1-9]\d*", req["slot"]):
        raise ValueError("Expected session:step slot")
    for axis in ("deadlines", "ages"):
        a = req[axis]
        if (
            not isinstance(a, list)
            or not 1 <= len(a) <= MAX_AXIS
            or any(type(v) is not int or not 0 <= v <= 10000 for v in a)
            or a != sorted(set(a))
        ):
            raise ValueError(
                "Axes require 1 to 5 distinct ascending integers in 0..10000"
            )
    if len(req["deadlines"]) * len(req["ages"]) > MAX_CELLS:
        raise ValueError("Grid cap exceeded")
    if (
        not isinstance(req["queries"], list)
        or not 1 <= len(req["queries"]) <= MAX_QUERIES
    ):
        raise ValueError("Provide 1 to 8 formulas")
    for f in req["queries"]:
        parse(f)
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


def signature(model, slot):
    """Erase only the two selected parameters and their audited guard occurrences.
    Full remaining NTA, observation map, ground source and metadata must agree.
    """
    meta = copy.deepcopy(model.meta)
    active = meta["active_delivery"]
    kp = meta["kp_knowledge"]
    policy = kp["key_policy"]
    if slot not in policy.get(D, {}) or slot not in policy.get(F, {}):
        raise ValueError("Selected slot must already have both timing checks")
    policy[D][slot] = policy[F][slot] = "PARAMETER"
    active[D][slot]["limit"] = "PARAMETER"
    active[F][slot] = "PARAMETER"
    allowed = {}
    for decision in active["decisions"]:
        if f'{decision["session"]}:{decision["step"]}' != slot:
            continue
        for key, labels in [
            ("deadline", ("decision_label", "timeout_label", "age_reject_label")),
            ("received_age", ("decision_label", "age_reject_label")),
        ]:
            info = decision.get(key)
            if info is None:
                continue
            constant = info["limit"]
            info["limit"] = "PARAMETER"
            for k in labels:
                if k in decision and decision["outcome"] == "accept":
                    allowed[(decision[k], info["clock"])] = constant
    if not allowed:
        raise ValueError("No existing content-valid timed decision at selected slot")
    seen = set()

    def erase(m):
        label = int(m[3])
        body = m[4]

        def guard(g):
            key = (label, g[1])
            value = allowed.get(key)
            if value is None:
                return g[0]
            if int(g[3]) != value:
                raise ValueError("Unexpected selected guard constant")
            seen.add(key)
            return g[1] + " " + g[2] + " PARAMETER"

        body = re.sub(
            r"(?m)^(x\d+)[ \t]*(<=|>=|<|>|==|=)[ \t]*(-?\d+)[ \t]*$", guard, body
        )
        return f"transition {m[1]} {m[2]} {m[3]}\n{body}end"

    text = TRANS.sub(erase, model.text)
    if seen != set(allowed):
        raise ValueError("Missing expected selected guard")
    # Scope prose changed between previous releases; no semantic fields ignored.
    active.pop("scope", None)
    kp.pop("scope", None)
    return (model.source_digest, model.obs_digest, text, meta)


def compile_point(folder, policy, target):
    source = (folder / "model.protoc").read_bytes()
    (target / "model.protoc").write_bytes(source)
    text, obs, meta = build(target / "model.protoc", policy=policy)
    (target / "model.nta").write_text(text)
    (target / "kp_message.obs").write_text(obs)
    (target / "observer_metadata.json").write_text(
        json.dumps(meta, sort_keys=True, ensure_ascii=False) + "\n"
    )
    return Model(target)


def validate_formulas(base, queries):
    def check(ast):
        op = ast[0]
        if op == "atom":
            if ast[1] not in base.declared:
                raise ValueError(f"Undeclared baseline atom p{ast[1]}")
        elif op == "not":
            check(ast[1])
        elif op in ("and", "or"):
            check(ast[1])
            check(ast[2])
        elif op == "modal":
            operator, group = ast[1:3]
            if (
                not group
                or len(set(group)) != len(group)
                or not set(group) <= set(base.agents)
                or (operator == "K" and len(group) != 1)
            ):
                raise ValueError("Invalid baseline observer group")
            check(ast[3])

    for f in queries:
        check(parse(f))


def evaluate(folder, req, expected_digest, workspace=None):
    options(req)
    folder = Path(folder)
    start = time.monotonic()
    base = Model(folder)
    if base.digest != expected_digest:
        raise ValueError("Registered model digest differs; no sweep")
    slot = req["slot"]
    identity = signature(base, slot)
    validate_formulas(base, req["queries"])
    original = base.meta["kp_knowledge"]["key_policy"]
    cells = []
    for deadline in req["deadlines"]:
        for age in req["ages"]:
            t = time.monotonic()
            policy = copy.deepcopy(original)
            policy[D][slot] = deadline
            policy[F][slot] = age
            cell = {
                "deadline": deadline,
                "max_age": age,
                "status": "unknown",
                "policy": policy,
            }
            try:
                with tempfile.TemporaryDirectory(
                    prefix="timesec-sweep-", dir=workspace
                ) as tmp:
                    m = compile_point(folder, policy, Path(tmp))
                    if signature(m, slot) != identity:
                        raise ValueError(
                            "Parameter-only structural correspondence failed; no atom correspondence"
                        )
                    cell.update(
                        model_sha256=m.digest,
                        metadata_sha256=m.meta_digest,
                        observation_sha256=m.obs_digest,
                        source_sha256=m.source_digest,
                        structural_correspondence="validated",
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
                        verdict(an, f, req["trace"]) for f in req["queries"]
                    ]
                    cell["status"] = (
                        "complete"
                        if all(q["status"] in ("sat", "unsat") for q in cell["queries"])
                        else "partial"
                    )
            except (ValueError, RuntimeError, OSError, KeyError) as ex:
                cell["error"] = str(ex)
                cell["queries"] = [
                    {"formula": f, "status": "unknown", "error": str(ex)}
                    for f in req["queries"]
                ]
            cell["elapsed_s"] = round(time.monotonic() - t, 6)
            cells.append(cell)
    counts = {
        s: sum(q["status"] == s for c in cells for q in c["queries"])
        for s in ("sat", "unsat", "unknown")
    }
    return {
        "status": "complete" if counts["unknown"] == 0 else "partial",
        "scope": "Finite sampled integer parameter grid; exact dense-time DBM per point; no interpolation or unbounded security claim. Only already configured thresholds at one slot vary.",
        "request": req,
        "baseline": {
            "model_sha256": base.digest,
            "source_sha256": base.source_digest,
            "observer_sha256": base.obs_digest,
            "metadata_sha256": base.meta_digest,
            "deadline": original[D][slot],
            "max_age": original[F][slot],
        },
        "cells": cells,
        "counts": counts,
        "limits": {
            "max_zones": req["max_zones"],
            "max_worlds": MAX_WORLDS,
            "timeout_s": TIMEOUT,
        },
        "elapsed_s": round(time.monotonic() - start, 6),
    }


def solve_sweep(req, models, model_dir, validate_selected):
    options(req)
    ident = req["model"]
    rec = models.get(ident)
    if (
        not rec
        or not (rec.get("kp_experiment") or {}).get("active_delivery")
        or rec.get("joint_experiment")
    ):
        raise ValueError("Sweep requires a registered singleton active KP model")
    validate_selected(ident, req["scenario"])
    digest = rec.get("model_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        raise ValueError("Missing registered model digest")
    policy = rec["kp_experiment"].get("key_policy") or {}
    if req["slot"] not in policy.get(D, {}) or req["slot"] not in policy.get(F, {}):
        raise ValueError("Selected slot must already have both timing checks")
    if not LOCK.acquire(blocking=False):
        return {
            "status": "unknown",
            "error": "Another DBM analysis is running; no verdict",
        }
    try:
        try:
            # The parent owns the temporary root, so a killed worker cannot
            # leave behind a partially generated registered project or temp cell.
            with tempfile.TemporaryDirectory(
                prefix="timesec-sweep-worker-"
            ) as workspace:
                worker = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        str(model_dir(ident)),
                        digest,
                        "--workspace",
                        workspace,
                    ],
                    input=json.dumps(req),
                    text=True,
                    capture_output=True,
                    timeout=TIMEOUT,
                )
        except subprocess.TimeoutExpired:
            return {
                "status": "unknown",
                "error": "Sweep time limit exceeded; no verdict",
            }
        if worker.returncode:
            return {
                "status": "unknown",
                "error": "Sweep worker failed; no verdict",
                "detail": worker.stderr[-500:],
            }
        return json.loads(worker.stdout)
    finally:
        LOCK.release()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("digest")
    p.add_argument("--workspace", type=Path)
    a = p.parse_args()
    try:
        print(
            json.dumps(
                evaluate(a.folder, json.load(sys.stdin), a.digest, a.workspace),
                ensure_ascii=False,
                allow_nan=False,
            )
        )
    except (ValueError, RuntimeError, OSError, KeyError) as ex:
        print(json.dumps({"status": "unknown", "error": str(ex)}, ensure_ascii=False))
