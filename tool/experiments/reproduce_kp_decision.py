#!/usr/bin/env python3
"""Reproduce the exact bounded observation-refinement and replay experiments."""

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
        (ROOT / "examples/kp_decision" / (case + "_request.json")).read_text()
    )
    p["key_policy"] = json.dumps(p["key_policy"], indent=2)
    return p


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    result = {
        "status": "running",
        "scope": "SSTIIS, roots at exact k, modal alternatives at depths 0..k; finite enumerated quotient plus independent relation check. Discrete execution projection check ignores only trivial nonnegative clock constraints. No unbounded authentication claim.",
        "models": {},
        "queries": [],
    }

    def save():
        (out / "verified_results.json").write_text(json.dumps(result, indent=2) + "\n")

    for case in ("terms_only", "own_decisions", "replay_ambiguity"):
        req = sample(case)
        k = import_project(req, MODELS)["model"]
        d = model_dir(k)
        try:
            metadata = json.loads((d / "observer_metadata.json").read_text())
            r = MODELS[k]["kp_experiment"]
            kp = metadata["kp_knowledge"]
            oracle = check((d / "model.nta").read_text(), metadata)
            dest = out / case
            shutil.copytree(d, dest)
            (dest / "global_discrete_audit.json").write_text(
                json.dumps(oracle, indent=2) + "\n"
            )
            result["models"][case] = {
                "projection": oracle["execution_term_projection"],
                "global_states": oracle["states"],
                "global_edges": oracle["edges"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
                "component_counts": r["component_counts"],
                "model_sha256": MODELS[k]["model_sha256"],
                "observation": kp.get("decision_observation"),
                "completion": r["completion_atoms"],
            }
            if case != "replay_ambiguity":
                p = r["completion_atoms"]["1"]
                own = case == "own_decisions"
                depth = 10
                tests = [("completion", f"EF({p})", "sat", "auto")]
                for name, op, expected in [
                    ("A_unknown", "~K[A]", "unsat" if own else "sat"),
                    ("B_unknown", "~K[B]", "sat"),
                    ("distributed_unknown", "~D[A,B]", "unsat" if own else "sat"),
                    ("everyone_unknown", "~E[A,B]", "sat"),
                    ("common_unknown", "~C[A,B]", "sat"),
                ]:
                    tests.append((name, f"EF({p} & {op}({p}))", expected, "finite"))
            else:
                d0 = next(
                    x
                    for x in metadata["active_delivery"]["decisions"]
                    if x["message"] == "<KA,Nonce#1>"
                )
                p = d0["accepted_atom"]
                v = kp["properties"]["A:decision:2:2:accept"]
                depth = 18
                tests = [
                    ("replay_acceptance", f"EF({p})", "sat", "auto"),
                    ("knows_own_acceptance", f"EF({p} & K[A]({v}))", "sat", "finite"),
                    (
                        "own_acceptance_unknown",
                        f"EF({p} & ~K[A]({v}))",
                        "unsat",
                        "finite",
                    ),
                    (
                        "wrong_acceptance_unknown",
                        f"EF({p} & ~K[A]({p}))",
                        "sat",
                        "finite",
                    ),
                ]
            for name, q, expected, method in tests:
                v = solve(
                    dict(
                        model=k,
                        engine="sstiis",
                        profile="kp_message",
                        formula_text=q,
                        bound=depth,
                        depth_mode="exact",
                        trace=True,
                        analysis_method=method,
                    )
                )
                row = {
                    "case": case,
                    "test": name,
                    "formula": q,
                    "bound": depth,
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
                print(case, name, q, depth, v["status"], flush=True)
                if v["status"] != expected:
                    raise AssertionError("Unexpected verdict: " + name)
                if method == "finite" and (
                    not v.get("exact_finite_modal")
                    or v["finite_relation"].get("independent_relation_check")
                    != "validated"
                ):
                    raise AssertionError("Incomplete modal check")
                if (
                    method == "auto"
                    and v.get("witness_audit", {}).get("status") != "validated"
                ):
                    raise AssertionError("Missing audited witness")
                if name == "replay_acceptance":
                    mem = v["witness_audit"]["term_knowledge_audit"][
                        "final_decision_memory"
                    ]
                    assert mem == {"A": {"2:2": "accept"}, "B": {}, "I": {}}
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    if (
        result["models"]["terms_only"]["projection"]
        != result["models"]["own_decisions"]["projection"]
    ):
        raise AssertionError("Observation refinement changed execution/term projection")
    result["status"] = "validated"
    save()
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = reproduce(a.output.resolve())
    print(
        "Verified", len(r["queries"]), "queries; projected graph identical.", flush=True
    )


if __name__ == "__main__":
    main()
