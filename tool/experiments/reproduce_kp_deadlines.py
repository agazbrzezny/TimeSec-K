#!/usr/bin/env python3
"""Reproduce timed receiver queries using native SSTIIS and exact finite K/E/D/C.
Each SAT reachability witness is independently replayed on rational clocks.
No discrete timing abstraction or unbounded security verdict is asserted.
"""

import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from fractions import Fraction
from project_import import import_project, model_dir
from sstis_engine import MODELS
from app import solve

ROOT = Path(__file__).resolve().parents[2]


def sample(case):
    p = json.loads(
        (ROOT / "examples/kp_deadlines" / (case + "_request.json")).read_text()
    )
    p["key_policy"] = json.dumps(p["key_policy"], indent=2)
    return p


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    result = {
        "status": "running",
        "scope": "Native SSTIIS exact k, including positive time steps. Reachability SAT witnesses audited by exact rational clock replay. Finite modal roots at exact k; alternatives from all cuts 0..k, observations are discrete term and own verdict states, not clock values. No full active-attacker or unbounded verdict.",
        "models": {},
        "queries": [],
    }

    def save():
        (out / "verified_results.json").write_text(json.dumps(result, indent=2) + "\n")

    for case in ("single", "zero", "replay_deadline", "replay_nonce_deadline"):
        k = import_project(sample(case), MODELS)["model"]
        d = model_dir(k)
        try:
            meta = json.loads((d / "observer_metadata.json").read_text())
            r = MODELS[k]["kp_experiment"]
            active = meta["active_delivery"]
            kp = meta["kp_knowledge"]
            sid = 1 if case in ("single", "zero") else 2
            depth = 10 if sid == 1 else 18
            completion = r["completion_atoms"][str(sid)]
            original = next(
                x
                for x in active["decisions"]
                if x["match"] and x["delivery_label"] == 2 * sid
            )
            result["models"][case] = {
                "policy": r["key_policy"],
                "component_counts": r["component_counts"],
                "model_sha256": MODELS[k]["model_sha256"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
                "timers": active["receiver_deadlines"],
                "decisions": active["decisions"],
                "completion": completion,
                "observation": kp["decision_observation"],
            }
            shutil.copytree(d, out / case)
            tests = [
                (
                    "completion",
                    f"EF({completion})",
                    "unsat" if case == "zero" else "sat",
                    "auto",
                    depth,
                ),
                (
                    "honest_timeout",
                    f'EF({original["timeout_atom"]})',
                    "sat",
                    "auto",
                    depth,
                ),
            ]
            if case == "single":
                p = original["timeout_atom"]
                v = kp["properties"]["A:decision:1:2:reject"]
                relay = next(
                    x
                    for x in active["decisions"]
                    if x["match"] and x["delivery_label"] != original["delivery_label"]
                )
                plain = next(x for x in active["decisions"] if x["message"] == "A")
                tests += [
                    (
                        "relay_timeout",
                        f'EF({relay["timeout_atom"]})',
                        "sat",
                        "auto",
                        12,
                    ),
                    (
                        "content_reject",
                        f'EF({plain["rejected_atom"]})',
                        "sat",
                        "auto",
                        12,
                    ),
                    ("knows_rejection", f"EF({p} & K[A]({v}))", "sat", "finite", 10),
                    (
                        "own_rejection_unknown",
                        f"EF({p} & ~K[A]({v}))",
                        "unsat",
                        "finite",
                        10,
                    ),
                    (
                        "B_rejection_unknown",
                        f"EF({p} & ~K[B]({v}))",
                        "sat",
                        "finite",
                        10,
                    ),
                    (
                        "completion_unknown_A",
                        f"EF({completion} & ~K[A]({completion}))",
                        "unsat",
                        "finite",
                        10,
                    ),
                ]
            if sid == 2:
                replay = next(
                    x for x in active["decisions"] if x["message"] == "<KA,Nonce#1>"
                )
                p = replay["accepted_atom"]
                tests += [
                    (
                        "old_response_receipt",
                        f'EF({replay["receipt_atom"]})',
                        "sat",
                        "auto",
                        16,
                    ),
                    (
                        "wrong_acceptance",
                        f"EF({p})",
                        "sat" if case == "replay_deadline" else "unsat",
                        "auto",
                        18,
                    ),
                ]
                if case == "replay_deadline":
                    tests += [
                        (
                            "old_response_timeout",
                            f'EF({replay["timeout_atom"]})',
                            "sat",
                            "auto",
                            18,
                        )
                    ]
                else:
                    tests += [
                        (
                            "old_response_content_reject",
                            f'EF({replay["rejected_atom"]})',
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
                    if (
                        not v.get("exact_finite_modal")
                        or v["finite_relation"].get("independent_relation_check")
                        != "validated"
                    ):
                        raise AssertionError("Incomplete modal check")
                if method == "auto" and expected == "sat":
                    a = v.get("witness_audit") or {}
                    assert a.get("status") == "validated", a
                    if name in (
                        "completion",
                        "honest_timeout",
                        "relay_timeout",
                        "wrong_acceptance",
                        "old_response_timeout",
                    ):
                        ds = [
                            e
                            for e in a["events"]
                            if "response_age" in e and e["session"] == sid
                        ]
                        assert ds
                        z = ds[-1]
                        age = Fraction(z["response_age"])
                        limit = z["response_deadline"]
                        late = "timeout" in name
                        assert (age > limit) == late and z[
                            "timeout_rejection"
                        ] == late, z
                        row["timed_decision"] = z
                        save()
                        if name == "wrong_acceptance":
                            # Capture precedes replay injection; current timer is session 2, not the age of session 1.
                            b = next(
                                b
                                for b in active["branches"]
                                if b["kind"] == "inject"
                                and b["message"] == replay["message"]
                            )
                            path = a["events"]
                            cap = next(
                                e
                                for e in path
                                if e["session"] == 1
                                and e["step"] == 2
                                and e["phase"] == "send"
                            )
                            inject = next(
                                e for e in path if e["label"] == b["send_label"]
                            )
                            assert cap["depth"] < inject["depth"] < z["depth"]
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    result["status"] = "validated"
    save()
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = reproduce(a.output.resolve())
    print("Verified", len(r["queries"]), "queries.", flush=True)


if __name__ == "__main__":
    main()
