#!/usr/bin/env python3
"""Reproduce active delivery imports, native witness results, and finite oracle.
No network calls. Requires local native engines and Z3. Writes a fresh output
folder, removes only its own temporary catalog projects after each case.
"""

import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from project_import import import_project, model_dir
from sstis_engine import MODELS
from app import solve
from kp_active_oracle import check

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    results = []
    summaries = {}
    for case in ("protected", "disclosed", "two_sessions"):
        req = json.loads(
            (ROOT / "examples" / "kp_active" / (case + "_request.json")).read_text()
        )
        req["key_policy"] = json.dumps(req["key_policy"], indent=2)
        k = import_project(req, MODELS)["model"]
        d = model_dir(k)
        try:
            r = MODELS[k]["kp_experiment"]
            bs = r["active_delivery"]["branches"]
            dest = out / case
            shutil.copytree(d, dest)
            meta = json.loads((d / "observer_metadata.json").read_text())
            oracle = check((d / "model.nta").read_text(), meta)
            (dest / "global_discrete_audit.json").write_text(
                json.dumps(oracle, indent=2) + "\n"
            )
            summaries[case] = {
                "states": oracle["states"],
                "edges": oracle["edges"],
                "unreachable_labels": oracle["unreachable_labels"],
                "model_sha256": MODELS[k]["model_sha256"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
            }
            rows = []
            if case == "protected":
                rows = [
                    ("suppression", bs[0]["atom"], 4, "sat"),
                    ("opaque_relay", bs[1]["transit_atom"], 4, "sat"),
                    ("new_ciphertext", bs[2]["transit_atom"], 4, "unsat"),
                    ("public_raw_mismatch", bs[3]["unmatched_atom"], 6, "sat"),
                    ("normal_completion", r["completion_atoms"]["1"], 8, "sat"),
                ]
            elif case == "disclosed":
                rows = [
                    ("new_ciphertext", bs[2]["transit_atom"], 4, "sat"),
                    (
                        "unmatched_ciphertext_received",
                        bs[2]["unmatched_atom"],
                        6,
                        "sat",
                    ),
                    ("intruder_derives_nonce", r["properties"]["I:Nonce#1"], 2, "sat"),
                ]
            else:
                rows = [
                    (
                        "cross_session_replay_too_early",
                        bs[-1]["transit_atom"],
                        4,
                        "unsat",
                    ),
                    ("cross_session_raw_mismatch", bs[-1]["unmatched_atom"], 8, "sat"),
                ]
            for name, atom, bound, expected in rows:
                query = "EF(" + atom + ")"
                v = solve(
                    {
                        "model": k,
                        "engine": "sstiis",
                        "formula_text": query,
                        "bound": bound,
                        "trace": True,
                    }
                )
                rec = {
                    "case": case,
                    "test": name,
                    "formula": query,
                    "engine": "SSTIIS",
                    "bound": bound,
                    "depth_mode": "exact",
                    "expected": expected,
                    "status": v["status"],
                    "model_sha256": v["catalog_sha256"],
                    "smt_sha256": v.get("smt_sha256"),
                    "property": v["property"],
                    "witness_audit": v.get("witness_audit"),
                    "root_witness": v.get("root_witness"),
                }
                results.append(rec)
                print(case, name, v["status"], flush=True)
                if v["status"] != expected or (
                    expected == "sat"
                    and (
                        not v.get("witness_audit")
                        or v["witness_audit"]["status"] != "validated"
                    )
                ):
                    raise RuntimeError("Native result or witness mismatch: " + name)
            if case == "protected":
                atom = bs[0]["atom"]
                for op in ("K[I]", "E[A,B,I]", "D[A,B,I]", "C[A,B,I]"):
                    q = f"EF({atom} & ~{op}({atom}))"
                    v = solve(
                        {
                            "model": k,
                            "engine": "sstiis",
                            "formula_text": q,
                            "bound": 4,
                            "analysis_method": "finite",
                        }
                    )
                    rec = {
                        "case": case,
                        "test": "suppression_not_observed_" + op,
                        "formula": q,
                        "engine": "SSTIIS finite",
                        "bound": 4,
                        "expected": "sat",
                        "status": v["status"],
                        "model_sha256": v["catalog_sha256"],
                        "world_count": v.get("finite_world_classes"),
                        "independent_relation_check": v.get(
                            "independent_relation_check"
                        ),
                    }
                    results.append(rec)
                    print(case, q, v["status"], flush=True)
                    if v["status"] != "sat" or not v.get("exact_finite_modal"):
                        raise RuntimeError("Modal result mismatch: " + q)
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    report = {
        "status": "validated",
        "scope": "Native exact-depth EF plus bounded complete finite modal and separate complete discrete interleaved quotient, all for explicitly declared active untimed ground alternatives. No general active-attacker or protocol proof.",
        "summaries": summaries,
        "queries": results,
    }
    (out / "verified_results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified", len(results), "queries", flush=True)


if __name__ == "__main__":
    main()
