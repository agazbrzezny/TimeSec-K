#!/usr/bin/env python3
"""Compile both canonical untimed Multi-Binding policies, audit, enumerate, query."""

import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from project_import import import_project, model_dir
from sstis_engine import MODELS
from reproduce_kp_multibinding import sample
from kp_complete_graph import load_graph, analyze, SCOPE


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    results = {"scope": SCOPE, "models": {}, "queries": []}
    for case in ("shape", "nonce"):
        k = import_project(sample(case), MODELS)["model"]
        d = model_dir(k)
        try:
            m = json.loads((d / "observer_metadata.json").read_text())
            a = m["active_delivery"]
            props = m["kp_knowledge"]["properties"]
            old = next(x for x in a["decisions"] if x["message"] == "<KA,Nonce#1>")
            wrong = [x for x in a["binding_paths"] if not x["match"]]
            normal = next(
                x for x in a["binding_paths"] if x["match"] and x["slot"] == "2:3"
            )
            g = load_graph(d)
            (out / (case + "_graph.json")).write_text(json.dumps(g, indent=2) + "\n")
            results["models"][case] = {
                "states": len(g["worlds"]),
                "edges": len(g["edges"]),
                "model_sha256": g["model_sha256"],
                "audits": g["audits"],
            }
            tests = [
                ("normal_completion", normal["completion_atom"], {}, "reachable"),
                ("old_receipt", old["receipt_atom"], {}, "reachable"),
                (
                    "wrong_acceptance",
                    old["accepted_atom"],
                    {},
                    "reachable" if wrong else "unreachable",
                ),
            ]
            if wrong:
                tests.append(
                    (
                        "wrong_chain_completion",
                        wrong[-1]["completion_atom"],
                        {},
                        "reachable",
                    )
                )
                flag = int(props["B:binding:2:3:Nonce#1"][1:])
                for name, r in [
                    ("intermediate", wrong[0]["completion_atom"]),
                    ("final", wrong[-1]["completion_atom"]),
                ]:
                    for op, mem, expected in [
                        ("K", "A", "reachable"),
                        ("K", "B", "unreachable"),
                        ("K", "I", "reachable"),
                        ("E", "AB", "reachable"),
                        ("D", "AB", "unreachable"),
                        ("C", "AB", "reachable"),
                        ("C", "ABI", "reachable"),
                    ]:
                        tests.append(
                            (
                                f"{name}_not_{op}_{mem}",
                                r,
                                dict(
                                    target=flag,
                                    operator=op,
                                    members=tuple(mem),
                                    negated=True,
                                ),
                                expected,
                            )
                        )
            else:
                tests.append(("wrong_rejection", old["rejected_atom"], {}, "reachable"))
            for name, r, args, expected in tests:
                v = analyze(g, int(r[1:]), **args)
                if v["status"] != expected:
                    raise AssertionError((case, name, v["status"], expected))
                results["queries"].append(
                    {
                        "case": case,
                        "test": name,
                        "expected": expected,
                        **{k: v for k, v in v.items() if k != "truth_values"},
                    }
                )
            print(
                case,
                len(g["worlds"]),
                len(g["edges"]),
                len(tests),
                "validated queries",
                flush=True,
            )
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    # Deliberately refuse the timed model, rather than silently project guards.
    k = import_project(sample("timed_shape"), MODELS)["model"]
    d = model_dir(k)
    try:
        try:
            load_graph(d)
        except ValueError as exc:
            if "Untimed discrete oracle" not in str(exc):
                raise
            results["timed_model_refusal"] = str(exc)
        else:
            raise AssertionError("Timed model was not rejected")
    finally:
        shutil.rmtree(d, ignore_errors=True)
        MODELS.pop(k, None)
    (out / "verified_results.json").write_text(json.dumps(results, indent=2) + "\n")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    reproduce(a.output)
