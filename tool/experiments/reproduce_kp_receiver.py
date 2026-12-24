#!/usr/bin/env python3
"""Reproduce paired receiver-decision experiments against the native engine."""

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
    ids = None
    for case in ("ciphertext_shape", "session_nonce"):
        req = json.loads(
            (ROOT / "examples/kp_receiver" / (case + "_request.json")).read_text()
        )
        req["key_policy"] = json.dumps(req["key_policy"], indent=2)
        k = import_project(req, MODELS)["model"]
        d = model_dir(k)
        try:
            m = json.loads((d / "observer_metadata.json").read_text())
            r = MODELS[k]["kp_experiment"]
            ds = m["active_delivery"]["decisions"]
            replay = next(x for x in ds if x["message"] == "<KA,Nonce#1>")
            plain = next(x for x in ds if x["message"] == "A")
            dest = out / case
            shutil.copytree(d, dest)
            oracle = check((d / "model.nta").read_text(), m)
            (dest / "global_discrete_audit.json").write_text(
                json.dumps(oracle, indent=2) + "\n"
            )
            summaries[case] = {
                "states": oracle["states"],
                "edges": oracle["edges"],
                "model_sha256": MODELS[k]["model_sha256"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
                "replay_decision": replay,
            }
            current = (
                replay["receipt_atom"],
                replay["accepted_atom"],
                replay["rejected_atom"],
            )
            if ids is not None and current != ids:
                raise RuntimeError("Paired predicates do not align")
            ids = current
            strict = case == "session_nonce"
            rows = [
                ("normal_completion", r["completion_atoms"]["2"], 10, "sat"),
                ("old_response_raw_receipt", replay["receipt_atom"], 16, "sat"),
                (
                    "old_response_accepted",
                    replay["accepted_atom"],
                    18,
                    "unsat" if strict else "sat",
                ),
                (
                    "old_response_rejected",
                    replay["rejected_atom"],
                    18,
                    "sat" if strict else "unsat",
                ),
                ("plaintext_rejected", plain["rejected_atom"], 12, "sat"),
            ]
            for name, atom, bound, expected in rows:
                q = "EF(" + atom + ")"
                v = solve(
                    {
                        "model": k,
                        "engine": "sstiis",
                        "formula_text": q,
                        "bound": bound,
                        "depth_mode": "exact",
                        "trace": True,
                    }
                )
                rec = {
                    "case": case,
                    "test": name,
                    "formula": q,
                    "bound": bound,
                    "depth_mode": "exact",
                    "expected": expected,
                    "status": v["status"],
                    "model_sha256": v.get("catalog_sha256"),
                    "smt_sha256": v.get("smt_sha256"),
                    "witness_audit": v.get("witness_audit"),
                    "root_witness": v.get("root_witness"),
                    "interpretation": v.get("interpretation"),
                }
                results.append(rec)
                (out / "verified_results.json").write_text(
                    json.dumps(
                        {
                            "status": "in progress",
                            "summaries": summaries,
                            "queries": results,
                        },
                        indent=2,
                    )
                    + "\n"
                )
                print(case, name, q, bound, v["status"], flush=True)
                if v["status"] != expected or (
                    expected == "sat"
                    and (
                        not v.get("witness_audit")
                        or v["witness_audit"]["status"] != "validated"
                    )
                ):
                    raise RuntimeError("Native result or witness mismatch: " + name)
                if expected == "sat" and name.startswith("old_response_"):
                    ev = v["witness_audit"]["events"]
                    capture = next(
                        x
                        for x in ev
                        if x["session"] == 1
                        and x["step"] == 2
                        and x["phase"] == "send"
                        and x["sender"] == "B"
                    )
                    inject = next(
                        x
                        for x in ev
                        if x["label"]
                        == next(
                            b["send_label"]
                            for b in m["active_delivery"]["branches"]
                            if b.get("message") == "<KA,Nonce#1>"
                        )
                    )
                    assert capture["depth"] < inject["depth"]
                    assert (
                        "Nonce#1"
                        not in v["witness_audit"]["term_knowledge_audit"][
                            "final_knowledge"
                        ]["I"]
                    )
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    (out / "verified_results.json").write_text(
        json.dumps(
            {
                "status": "validated",
                "scope": "Native exact-depth EF and complete discrete interleaved quotient of paired finite untimed ground models; no unbounded attacker or general authentication claim.",
                "summaries": summaries,
                "queries": results,
            },
            indent=2,
        )
        + "\n"
    )
    print("Verified", len(results), "queries", flush=True)


if __name__ == "__main__":
    main()
