#!/usr/bin/env python3
"""Recheck selected exact-cut queries against freshly built native SSTIIS."""

import _paths  # noqa: F401
import argparse, json, hashlib
from pathlib import Path
from reproduce_kp_three_sessions import native_reach


def run(evidence, output):
    report = json.loads((evidence / "verified_results.json").read_text())
    assert report["status"] == "validated"
    result = {
        "status": "running",
        "scope": "Fresh native SSTIIS reachability at the same exact cuts as the reduced DBM. No native modal comparison in this run.",
        "queries": [],
    }

    def save():
        output.write_text(
            json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    for q in report["queries"]:
        if (
            q["test"] not in ("origin1_wrong_acceptance", "origin2_wrong_acceptance")
            and not (
                q["case"] == "binding_shape"
                and q["test"]
                in ("origin2_premature_injection", "origin2_wrong_completion")
            )
            and not (q["case"] == "timed_shape" and q["test"] == "origin2_age_reject")
        ):
            continue
        folder = evidence / q["case"]
        digest = hashlib.sha256((folder / "model.nta").read_bytes()).hexdigest()
        assert digest == report["models"][q["case"]]["analysis"]["model_sha256"]
        n = native_reach(folder, q)
        result["queries"].append(
            {
                "case": q["case"],
                "test": q["test"],
                "formula": q["formula"],
                "depth": q["depth"],
                "dbm": q["status"],
                "model_sha256": digest,
                "native": n,
            }
        )
        save()
        print(q["case"], q["test"], n["status"], flush=True)
    result["status"] = "validated"
    save()
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print("Matched", len(run(a.evidence, a.output)["queries"]))
