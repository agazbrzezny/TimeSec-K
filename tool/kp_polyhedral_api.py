"""Isolated HTTP worker for exact 3D synthesis, sections and rational points."""

from __future__ import annotations
import json, re, subprocess, sys
from fractions import Fraction
from pathlib import Path
from kp_polyhedral_synthesis import NAMES, validate_request, synthesize, inspect_point
from kp_polyhedral_slice import section, inspect_slice
from kp_affine_synthesis import KINDS, strict_json
from kp_affine_api import HASH_KEYS, COORD
from kp_dbm_api import LOCK, TIMEOUT
from kp_epistemic_partitions import parse


def coordinate(raw, limit):
    if not isinstance(raw, str) or not COORD.fullmatch(raw):
        raise ValueError("Use exact nonnegative rational strings, e.g. 3/2 or 1.5")
    try:
        q = Fraction(raw)
    except (ValueError, ZeroDivisionError):
        raise ValueError("Invalid rational coordinate") from None
    if not 0 <= q <= limit:
        raise ValueError("Coordinate outside requested box")
    return str(q)


def solve_polyhedral(payload, models, model_dir, validate_selected):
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
            "Polyhedral synthesis requires a registered singleton active KP model"
        )
    validate_selected(ident, scenario)
    req = {
        k: v
        for k, v in payload.items()
        if k not in ("model", "scenario", "point", "section_g", "expected_baseline")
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
    p = None
    g = None
    expected = None
    if "point" in payload and "section_g" in payload:
        raise ValueError("Select one inspection operation")
    if ("point" in payload or "section_g" in payload) != (
        "expected_baseline" in payload
    ):
        raise ValueError("Inspection requires previous synthesis baseline hashes")
    if "point" in payload:
        raw = payload["point"]
        if not isinstance(raw, list) or len(raw) != 3:
            raise ValueError("Use three exact rational coordinates")
        p = [coordinate(x, req["box"][k]) for k, x in zip(NAMES, raw)]
    if "section_g" in payload:
        g = coordinate(payload["section_g"], req["box"]["g"])
    if p is not None or g is not None:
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
                        "point": p,
                        "section_g": g,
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
                "error": "Polyhedral synthesis time limit exceeded; no verdict",
            }
        if worker.returncode:
            return {
                "status": "unknown",
                "error": "Polyhedral worker failed; no verdict",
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
        g = data["section_g"]
        digest = data["digest"]
        expected = data["expected_baseline"]
        if p is not None:
            result = inspect_point(
                folder,
                req,
                p,
                expected_digest=digest,
                expected_baseline=expected,
                include_slice=True,
            )
        elif g is not None:
            result = inspect_slice(
                folder, req, g, expected_digest=digest, expected_baseline=expected
            )
        else:
            result = synthesize(folder, req, expected_digest=digest)
            result["slice"] = section(
                result["cells"],
                result["certificate"]["classification_planes"],
                req["box"],
                "1",
            )
    except (
        ValueError,
        RuntimeError,
        OSError,
        KeyError,
        TypeError,
        ZeroDivisionError,
    ) as e:
        result = {"status": "unknown", "error": str(e)}
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
