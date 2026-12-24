#!/usr/bin/env python3
"""Reproduce finite relay-chain reachability and bounded epistemic tests."""

import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from project_import import import_project, model_dir
from sstis_engine import MODELS
from app import solve
from kp_active_oracle import check

ROOT = Path(__file__).resolve().parents[2]


def sample(case):
    p = json.loads(
        (ROOT / "examples/kp_multibinding" / (case + "_request.json")).read_text()
    )
    p["key_policy"] = json.dumps(p["key_policy"], indent=2)
    return p


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    results = {
        "status": "running",
        "scope": "Finite explicit chain of atomic encrypted relays, native SSTIIS exact depth; epistemic enumeration through k<=24. No general authentication theorem.",
        "models": {},
        "queries": [],
    }

    def save():
        (out / "verified_results.json").write_text(json.dumps(results, indent=2) + "\n")

    for case in ("shape", "nonce", "timed_shape", "timed_nonce"):
        k = import_project(sample(case), MODELS)["model"]
        d = model_dir(k)
        try:
            meta = json.loads((d / "observer_metadata.json").read_text())
            r = MODELS[k]["kp_experiment"]
            a = meta["active_delivery"]
            paths = a["binding_paths"]
            old = next(v for v in a["decisions"] if v["message"] == "<KA,Nonce#1>")
            wrong = [v for v in paths if not v["match"]]
            normal = r["completion_atoms"]["2"]
            props = r["properties"]
            info = {
                "policy": r["key_policy"],
                "component_counts": r["component_counts"],
                "model_sha256": MODELS[k]["model_sha256"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
                "properties": props,
                "paths": paths,
                "decisions": a["decisions"],
            }
            results["models"][case] = info
            shutil.copytree(d, out / case)
            if not case.startswith("timed"):
                info["discrete_audit"] = check((d / "model.nta").read_text(), meta)
            tests = [
                ("normal_completion", f"EF({normal})", "sat", "auto", 18),
                (
                    "old_response_raw_receipt",
                    f'EF({old["receipt_atom"]})',
                    "sat",
                    "auto",
                    16,
                ),
                (
                    "wrong_acceptance",
                    f'EF({old["accepted_atom"]})',
                    "sat" if wrong else "unsat",
                    "auto",
                    18,
                ),
            ]
            if wrong:
                final = wrong[-1]
                mid = wrong[0]
                tests += [
                    (
                        "wrong_binding_completion",
                        f'EF({final["completion_atom"]})',
                        "sat",
                        "auto",
                        26,
                    )
                ]
                if case == "shape":
                    flag = props["B:binding:2:3:Nonce#1"]
                    tests += [
                        (
                            "B_own_binding_unknown",
                            f'EF({mid["completion_atom"]} & ~K[B]({flag}))',
                            "unsat",
                            "finite",
                            22,
                        ),
                        (
                            "A_other_binding_unknown",
                            f'EF({mid["completion_atom"]} & ~K[A]({flag}))',
                            "sat",
                            "finite",
                            22,
                        ),
                    ]
            else:
                tests += [
                    (
                        "wrong_content_rejected",
                        f'EF({old["rejected_atom"]})',
                        "sat",
                        "auto",
                        18,
                    )
                ]
            if case == "timed_shape":
                tests += [
                    (
                        "expired_replay_rejected",
                        f'EF({old["age_reject_atom"]})',
                        "sat",
                        "auto",
                        18,
                    )
                ]
            for name, q, expected, method, bound in tests:
                print("START", case, name, q, flush=True)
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
                    "finite_relation": v.get("finite_relation"),
                    "witness_audit": v.get("witness_audit"),
                    "root_witness": v.get("root_witness"),
                    "smt_sha256": v.get("smt_sha256"),
                }
                results["queries"].append(row)
                save()
                print("DONE", case, name, v["status"], flush=True)
                if v["status"] != expected:
                    raise AssertionError(case + "/" + name)
                if method == "finite":
                    assert (
                        v.get("exact_finite_modal")
                        and v["finite_relation"].get("independent_relation_check")
                        == "validated"
                    )
                elif expected == "sat":
                    audit = v.get("witness_audit") or {}
                    assert audit.get("status") == "validated", audit
                    term = audit["term_knowledge_audit"]
                    mem = term["final_decision_memory"]
                    if name in ("normal_completion", "wrong_binding_completion"):
                        val = "Nonce#2" if name == "normal_completion" else "Nonce#1"
                        assert mem["A"]["2:2:binding"] == mem["B"][
                            "2:3:binding"
                        ] == val and [
                            (x["owner"], x["value"]) for x in term["binding_sends"]
                        ] == [
                            ("A", val),
                            ("B", val),
                        ]
                    if name in (
                        "wrong_content_rejected",
                        "expired_replay_rejected",
                        "old_response_raw_receipt",
                    ):
                        assert (
                            "2:2:binding" not in mem["A"]
                            and "2:3:binding" not in mem["B"]
                        )
                    if case.startswith("timed"):
                        assert term["timing_report_audit"]["status"] == "validated"
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    results["status"] = "validated"
    save()
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = reproduce(a.output.resolve())
    print("Verified", len(r["queries"]), "queries.", flush=True)
