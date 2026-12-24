"""Bounded local HTTP worker for affine synthesis and exact point inspection."""

from __future__ import annotations
import json, re, subprocess, sys
from fractions import Fraction
from pathlib import Path
from kp_affine_synthesis import (
    KINDS,
    validate_request,
    synthesize,
    inspect_point,
    strict_json,
)
from kp_dbm_api import LOCK, TIMEOUT
from kp_epistemic_partitions import parse

HASH_KEYS = {"model_sha256", "source_sha256", "metadata_sha256", "observation_sha256"}
COORD = re.compile(r"[0-9]{1,12}(?:/[0-9]{1,12}|\.[0-9]{1,12})?\Z")


def coordinate_pair(raw, box):
    if (
        not isinstance(raw, list)
        or len(raw) != 2
        or any(not isinstance(x, str) or not COORD.fullmatch(x) for x in raw)
    ):
        raise ValueError("Use two exact nonnegative rational strings, e.g. 3/2 or 1.5")
    try:
        p = [Fraction(x) for x in raw]
    except (ValueError, ZeroDivisionError):
        raise ValueError("Invalid rational coordinates") from None
    if any(x < 0 or x > box[k] for k, x in zip(("d", "f"), p)):
        raise ValueError("Point outside requested box")
    return [str(x) for x in p]


def solve_affine(payload, models, model_dir, validate_selected):
    if not isinstance(payload, dict) or not {"model", "scenario"} <= set(payload):
        raise ValueError("Explicit registered model and scenario required")
    ident, scenario = payload["model"], payload["scenario"]
    if not isinstance(ident, str) or not isinstance(scenario, str):
        raise ValueError("Invalid model or scenario")
    record = models.get(ident)
    if (
        not record
        or not (record.get("kp_experiment") or {}).get("active_delivery")
        or record.get("joint_experiment")
    ):
        raise ValueError(
            "Affine synthesis requires a registered singleton active KP model"
        )
    validate_selected(ident, scenario)
    req = {
        k: v
        for k, v in payload.items()
        if k not in ("model", "scenario", "point", "expected_baseline")
    }
    validate_request(req)
    policy = record["kp_experiment"].get("key_policy") or {}
    for kind, field in KINDS.items():
        if not set(req["assignments"][kind]) <= set(policy.get(field, {})):
            raise ValueError("Assignment targets a missing existing " + kind + " check")
    for formula in req["queries"].values():
        parse(formula)
    digest = record.get("model_sha256")
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Missing registered model digest")
    point = None
    expected = None
    if "point" in payload or "expected_baseline" in payload:
        if not {"point", "expected_baseline"} <= set(payload):
            raise ValueError(
                "Point inspection requires the previous synthesis baseline hashes"
            )
        point = coordinate_pair(payload["point"], req["box"])
        expected = payload["expected_baseline"]
        if (
            not isinstance(expected, dict)
            or set(expected) != HASH_KEYS
            or any(
                not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v)
                for v in expected.values()
            )
            or expected["model_sha256"] != digest
        ):
            raise ValueError("Invalid or changed synthesis baseline")
    if not LOCK.acquire(blocking=False):
        return {
            "status": "unknown",
            "error": "Another DBM analysis is running; no verdict",
        }
    try:
        try:
            worker = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), str(model_dir(ident))],
                input=json.dumps(
                    {
                        "request": req,
                        "digest": digest,
                        "point": point,
                        "expected_baseline": expected,
                    }
                ),
                text=True,
                capture_output=True,
                timeout=TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "unknown",
                "error": "Affine synthesis time limit exceeded; no verdict",
            }
        if worker.returncode:
            return {
                "status": "unknown",
                "error": "Affine worker failed; no verdict",
                "detail": worker.stderr[-500:],
            }
        return json.loads(worker.stdout)
    finally:
        LOCK.release()


def main():
    try:
        data = strict_json(sys.stdin.read())
        folder = Path(sys.argv[1])
        req = data["request"]
        p = data["point"]
        result = (
            synthesize(folder, req, expected_digest=data["digest"])
            if p is None
            else inspect_point(
                folder,
                req,
                p,
                expected_digest=data["digest"],
                expected_baseline=data["expected_baseline"],
            )
        )
    except (ValueError, RuntimeError, OSError, KeyError, TypeError) as e:
        result = {"status": "unknown", "error": str(e)}
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
