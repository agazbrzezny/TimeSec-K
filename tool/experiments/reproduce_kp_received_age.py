#!/usr/bin/env python3
"""Reproduce finite actual-payload age experiments using native SSTIIS."""

import _paths  # noqa: F401
import argparse, json, shutil
from fractions import Fraction
from pathlib import Path
from project_import import import_project, model_dir
from sstis_engine import MODELS
from app import solve

ROOT = Path(__file__).resolve().parents[2]


def sample(case):
    p = json.loads(
        (ROOT / "examples/kp_received_age" / (case + "_request.json")).read_text()
    )
    p["key_policy"] = json.dumps(p["key_policy"], indent=2)
    return p


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    result = {
        "status": "running",
        "scope": "Native SSTIIS exact depth; clocks hidden. Actual fresh-atom age at decision, not an implemented timestamp check. Finite modal roots at exact k, alternatives at all cuts 0..k. SAT reachability witness replay checks exact rational time and original generation. No unbounded security verdict.",
        "models": {},
        "queries": [],
    }

    def save():
        (out / "verified_results.json").write_text(json.dumps(result, indent=2) + "\n")

    for case in ("age_only", "shape_both", "nonce_both"):
        k = import_project(sample(case), MODELS)["model"]
        d = model_dir(k)
        try:
            meta = json.loads((d / "observer_metadata.json").read_text())
            r = MODELS[k]["kp_experiment"]
            a = meta["active_delivery"]
            sid = 1 if case == "age_only" else 2
            depth = 10 if sid == 1 else 18
            completion = r["completion_atoms"][str(sid)]
            direct = next(x for x in a["decisions"] if x["delivery_label"] == 2 * sid)
            result["models"][case] = {
                "policy": r["key_policy"],
                "component_counts": r["component_counts"],
                "model_sha256": MODELS[k]["model_sha256"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
                "timers": a["received_term_timers"],
                "response_deadlines": a.get("receiver_deadlines", {}),
                "decisions": a["decisions"],
                "completion": completion,
            }
            shutil.copytree(d, out / case)
            tests = [
                ("completion", f"EF({completion})", "sat", "auto", depth),
                (
                    "matching_age_rejection",
                    f'EF({direct["age_reject_atom"]})',
                    "sat" if case == "age_only" else "unsat",
                    "auto",
                    depth,
                ),
            ]
            if case == "age_only":
                flag = r["properties"]["A:decision:1:2:reject"]
                p = direct["age_reject_atom"]
                tests += [
                    (
                        "own_rejection_unknown",
                        f"EF({p} & ~K[A]({flag}))",
                        "unsat",
                        "finite",
                        10,
                    ),
                    (
                        "sender_rejection_unknown",
                        f"EF({p} & ~K[B]({flag}))",
                        "sat",
                        "finite",
                        10,
                    ),
                ]
            else:
                old = next(x for x in a["decisions"] if x["message"] == "<KA,Nonce#1>")
                tests += [
                    ("old_receipt", f'EF({old["receipt_atom"]})', "sat", "auto", 16),
                    (
                        "wrong_acceptance",
                        f'EF({old["accepted_atom"]})',
                        "sat" if case == "shape_both" else "unsat",
                        "auto",
                        18,
                    ),
                ]
                if case == "shape_both":
                    p = old["age_reject_atom"]
                    flag = r["properties"]["A:decision:2:2:reject"]
                    tests += [
                        (
                            "old_age_rejection_while_timely",
                            f"EF({p})",
                            "sat",
                            "auto",
                            18,
                        ),
                        (
                            "old_response_deadline_rejection",
                            f'EF({old["timeout_atom"]})',
                            "sat",
                            "auto",
                            18,
                        ),
                        (
                            "own_age_rejection_unknown",
                            f"EF({p} & ~K[A]({flag}))",
                            "unsat",
                            "finite",
                            18,
                        ),
                        (
                            "age_rejection_cause_unknown",
                            f"EF({p} & ~K[A]({p}))",
                            "sat",
                            "finite",
                            18,
                        ),
                    ]
                else:
                    tests += [
                        (
                            "old_content_rejection",
                            f'EF({old["rejected_atom"]})',
                            "sat",
                            "auto",
                            18,
                        )
                    ]
            for name, q, expected, method, bound in tests:
                v = solve(
                    dict(
                        model=k,
                        engine="sstiis",
                        profile="kp_message",
                        formula_text=q,
                        bound=bound,
                        depth_mode="exact",
                        trace=True,
                        analysis_method=method,
                    )
                )
                row = {
                    "case": case,
                    "test": name,
                    "formula": q,
                    "bound": bound,
                    "expected": expected,
                    "status": v["status"],
                    "method": method,
                    "model_sha256": v.get("catalog_sha256"),
                    "smt_sha256": v.get("smt_sha256"),
                    "finite_relation": v.get("finite_relation"),
                    "per_depth": v.get("per_depth"),
                    "witness_audit": v.get("witness_audit"),
                    "root_witness": v.get("root_witness"),
                    "interpretation": v.get("interpretation"),
                }
                result["queries"].append(row)
                save()
                print(case, name, q, bound, v["status"], flush=True)
                if v["status"] != expected:
                    raise AssertionError("Unexpected verdict: " + case + "/" + name)
                if method == "finite":
                    assert (
                        v.get("exact_finite_modal")
                        and v["finite_relation"].get("independent_relation_check")
                        == "validated"
                    )
                elif expected == "sat":
                    audit = v.get("witness_audit") or {}
                    assert audit.get("status") == "validated", audit
                    if name in (
                        "wrong_acceptance",
                        "old_age_rejection_while_timely",
                        "old_response_deadline_rejection",
                        "matching_age_rejection",
                        "completion",
                    ):
                        ds = [
                            e
                            for e in audit["events"]
                            if "received_term_age" in e and e["session"] == sid
                        ]
                        assert ds
                        z = ds[-1]
                        age = Fraction(z["received_term_age"])
                        limit = z["received_term_max_age"]
                        assert age == Fraction(z["elapsed"]) - Fraction(
                            z["generation_elapsed"]
                        )
                        if name == "wrong_acceptance":
                            assert (
                                z["phase"] == "accept"
                                and age <= limit
                                and z["generation_session"] == 1
                                and Fraction(z["response_age"]) <= 5
                            )
                        if name == "old_age_rejection_while_timely":
                            assert (
                                z["age_rejection"]
                                and age > limit
                                and z["generation_session"] == 1
                                and Fraction(z["response_age"]) <= 5
                            )
                        if name == "old_response_deadline_rejection":
                            assert (
                                z["timeout_rejection"]
                                and Fraction(z["response_age"]) > 5
                                and not z["age_rejection"]
                            )
                        if name == "completion":
                            assert (
                                z["phase"] == "accept"
                                and z["generation_session"] == sid
                                and age <= limit
                            )
                        if name == "matching_age_rejection":
                            assert z["age_rejection"] and age > limit
                        row["age_decision"] = z
                        save()
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    result["status"] = "validated"
    save()
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = reproduce(a.output.resolve())
    print("Verified", len(r["queries"]), "queries.", flush=True)
