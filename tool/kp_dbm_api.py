"""Local Workbench adapter for the exact finite KP zone/partition analyzer.

The native parser and native engine are deliberately not used here. A fresh
worker is isolated by a wall-time limit; no partial exploration is a verdict.
"""

from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from kp_epistemic_partitions import parse, PartitionAnalysis, MAX_WORLDS
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration

MAX_ZONES = 20000
MAX_DEPTH = 40
TIMEOUT = 45
LOCK = threading.Lock()
FIELDS = {
    "model",
    "scenario",
    "formula_text",
    "depth_mode",
    "depth",
    "trace",
    "max_zones",
}


def options(payload):
    if not isinstance(payload, dict) or set(payload) - FIELDS:
        raise ValueError("Unsupported DBM request field")
    for key in ("model", "scenario", "formula_text", "depth_mode"):
        if not isinstance(payload.get(key), str) or not payload[key]:
            raise ValueError(f"Explicit {key} required")
    f = payload["formula_text"]
    parse(f)
    mode, depth = payload["depth_mode"], payload.get("depth")
    if mode == "all":
        if depth is not None:
            raise ValueError("All-reachable mode does not take a bound")
    elif mode == "exact":
        if type(depth) is not int or not 0 <= depth <= MAX_DEPTH:
            raise ValueError(f"Exact cut must be an integer from 0 to {MAX_DEPTH}")
    else:
        raise ValueError(
            "Choose all or exact; within-bound epistemic semantics are not interchangeable"
        )
    trace = payload.get("trace", True)
    cap = payload.get("max_zones", MAX_ZONES)
    if type(trace) is not bool or type(cap) is not int or not 1 <= cap <= MAX_ZONES:
        raise ValueError("Invalid trace flag or symbolic zone cap")
    return f, depth, trace, cap


def evaluate(folder, payload, expected_digest):
    f, depth, trace, cap = options(payload)
    start = time.monotonic()
    model = Model(folder)  # recompilation + independent audit; no solver fallback
    if model.digest != expected_digest:
        raise ValueError("Model digest differs from registered model; no verdict")
    checked = time.monotonic()
    exploration = LiveClockExploration(model, cap)
    explored = time.monotonic()
    analysis = PartitionAnalysis(exploration, depth, MAX_WORLDS)
    result = analysis.query(f, include_witness=trace)
    evaluated = time.monotonic()
    # Full result is exported, but do not transmit the entire world universe to
    # the GUI. Include the exact path and local observations for each path world.
    paths = result.get("epistemic_counterexamples", [])
    for path in paths:
        path["worlds"] = []
        child = analysis.index.evaluate(path["child_ast"])
        for i in path["world_path"]:
            world = analysis.worlds[i]
            entry = {
                **world,
                "child_holds": i in child,
                "root_eligible": i in analysis.eligible,
            }
            # Intermediate paths are location representatives, not additional
            # execution steps of the root. Root and endpoint audited separately.
            path["worlds"].append(entry)
    result.pop("truth_values", None)
    if "root_world" in result:
        result["root"] = analysis.worlds[result["root_world"]]
    info = exploration.summary()
    # Large detailed compiler audit is not needed in a browser result.
    info["local_audit"] = {"status": info["local_audit"]["status"]}
    return {
        "status": "sat" if result["status"] == "reachable" else "unsat",
        "engine": "DBM Live Clock + Epistemic Partitions",
        "model": payload["model"],
        "scenario": payload["scenario"],
        "profile": "kp_message",
        "depth_mode": payload["depth_mode"],
        "depth": depth,
        "formula": f,
        "analysis": info,
        "result": result,
        "limits": {"max_zones": cap, "max_worlds": MAX_WORLDS, "timeout_s": TIMEOUT},
        "timings_s": {
            "validate": round(checked - start, 6),
            "explore": round(explored - checked, 6),
            "evaluate_and_audit": round(evaluated - explored, 6),
            "total": round(time.monotonic() - start, 6),
        },
    }


def solve_dbm(payload, models, model_dir, validate_selected):
    options(payload)
    model_id = payload["model"]
    if model_id not in models:
        raise ValueError(
            "Unknown model; DBM needs an imported or registered active KP model"
        )
    rec = models[model_id]
    kp = rec.get("kp_experiment") or {}
    if not kp.get("active_delivery") or rec.get("joint_experiment"):
        raise ValueError(
            "DBM supports only audited singleton active-delivery KP models"
        )
    validate_selected(model_id, payload["scenario"])
    digest = rec.get("model_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        raise ValueError("Missing registered model digest")
    if not LOCK.acquire(blocking=False):
        return {
            "status": "unknown",
            "error": "Another DBM analysis is running; no verdict",
        }
    try:
        try:
            worker = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    str(model_dir(model_id)),
                    digest,
                ],
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                timeout=TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return {"status": "unknown", "error": "DBM time limit exceeded; no verdict"}
        if worker.returncode:
            return {
                "status": "unknown",
                "error": "DBM worker failed; no verdict",
                "detail": worker.stderr[-500:],
            }
        return json.loads(worker.stdout)
    finally:
        LOCK.release()


if __name__ == "__main__":
    try:
        print(
            json.dumps(
                evaluate(Path(sys.argv[1]), json.load(sys.stdin), sys.argv[2]),
                ensure_ascii=False,
                allow_nan=False,
            )
        )
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        print(json.dumps({"status": "unknown", "error": str(exc)}, ensure_ascii=False))
