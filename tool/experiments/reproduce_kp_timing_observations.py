#!/usr/bin/env python3
"""Bounded threshold-observation experiments; same execution guards."""

import _paths  # noqa: F401
import argparse, json, shutil
from collections import Counter
from pathlib import Path
from project_import import import_project, model_dir
from sstis_engine import MODELS
from app import solve
from scenario_tools import parse_nta

ROOT = Path(__file__).resolve().parents[2]


def sample(case):
    p = json.loads(
        (
            ROOT / "examples/kp_timing_observations" / (case + "_request.json")
        ).read_text()
    )
    p["key_policy"] = json.dumps(p["key_policy"], indent=2)
    return p


def projection(base, rich):
    bm = json.loads((base / "observer_metadata.json").read_text())
    rm = json.loads((rich / "observer_metadata.json").read_text())
    bk = bm["kp_knowledge"]
    rk = rm["kp_knowledge"]
    btxt = (base / "model.nta").read_text()
    rtxt = (rich / "model.nta").read_text()
    _, bb, _ = parse_nta(btxt)
    _, rb, _ = parse_nta(rtxt)
    n = min(d["component"] for d in bk["components"].values())
    assert (
        bb[:n] == rb[:n]
        and btxt.split("automaton", 1)[0] == rtxt.split("automaton", 1)[0]
    )
    assert (
        bm["events"] == rm["events"] and bm["active_delivery"] == rm["active_delivery"]
    )
    stats = {}
    for agent, b in bk["components"].items():
        r = rk["components"][agent]
        assert b["component"] == r["component"]
        c = b["component"]
        old = {
            (tuple(ts), tuple(sorted(mem.items()))): i
            for i, (ts, mem) in enumerate(zip(b["states"], b["decision_memory"]))
        }
        p = {
            i: old[
                (
                    tuple(ts),
                    tuple(sorted((k, v) for k, v in mem.items() if k.count(":") == 1)),
                )
            ]
            for i, (ts, mem) in enumerate(zip(r["states"], r["decision_memory"]))
        }
        p[r["unreachable_reserved_location"]] = b["unreachable_reserved_location"]
        assert p[0] == 0
        assert set(p.values()) == set(range(len(b["states"]) + 1))
        out = Counter((e.src, e.dst, e.label, e.body.strip()) for e in bb[c][1])
        got = Counter((e.src, p[e.dst], e.label, e.body.strip()) for e in rb[c][1])
        want = Counter()
        for i, j in p.items():
            for (s, d, l, g), count in out.items():
                if s == j:
                    want[i, d, l, g] += count
        assert want == got, agent
        stats[agent] = {
            "base_states": len(b["states"]),
            "refined_states": len(r["states"]),
            "projected_edges_checked": sum(got.values()),
        }
    return {
        "status": "validated",
        "scope": "Identical execution automata, clock declarations, events and active metadata; local projection preserves every labelled outgoing edge and initial state, including synchronization reservations.",
        "agents": stats,
    }


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    result = {
        "status": "running",
        "scope": "Exact native SSTIIS depths. Finite modal roots at exact k, alternatives at all cuts 0..k. Timing reports are sampled at decisions, not raw clocks. Actual-age report assumes an idealised trusted sensor.",
        "models": {},
        "queries": [],
        "final_exact_clock_report_replay": {
            "status": "running",
            "root_paths_rechecked": 0,
        },
    }

    def save():
        (out / "verified_results.json").write_text(json.dumps(result, indent=2) + "\n")

    for case in ("verdict_only", "deadline_only", "both_reports", "ambiguous_origin"):
        k = import_project(sample(case), MODELS)["model"]
        d = model_dir(k)
        try:
            meta = json.loads((d / "observer_metadata.json").read_text())
            r = MODELS[k]["kp_experiment"]
            a = meta["active_delivery"]
            old = next(x for x in a["decisions"] if x["message"] == "<KA,Nonce#1>")
            root = old["age_reject_atom"]
            flag = r["properties"].get("A:timing:2:2:received_age:fail")
            completion = r["completion_atoms"]["2"]
            result["models"][case] = {
                "policy": r["key_policy"],
                "component_counts": r["component_counts"],
                "model_sha256": MODELS[k]["model_sha256"],
                "local_audit": json.loads((d / "local_audit.json").read_text()),
                "properties": r["properties"],
                "decisions": a["decisions"],
            }
            shutil.copytree(d, out / case)
            if case in ("deadline_only", "both_reports"):
                result["models"][case]["projection"] = projection(
                    out / "verdict_only", d
                )
            tests = [
                (
                    "age_cause_unknown",
                    f"EF({root} & ~K[A]({root}))",
                    "unsat" if case in ("deadline_only", "both_reports") else "sat",
                    "finite",
                    18,
                )
            ]
            if case == "both_reports":
                tests += [
                    ("age_rejection_reachable", f"EF({root})", "sat", "auto", 18),
                    (
                        "deadline_rejection_reachable",
                        f'EF({old["timeout_atom"]})',
                        "sat",
                        "auto",
                        18,
                    ),
                    ("completion", f"EF({completion})", "sat", "auto", 18),
                    (
                        "wrong_acceptance",
                        f'EF({old["accepted_atom"]})',
                        "sat",
                        "auto",
                        18,
                    ),
                    (
                        "own_age_report_unknown",
                        f"EF({root} & ~K[A]({flag}))",
                        "unsat",
                        "finite",
                        18,
                    ),
                    (
                        "sender_age_report_unknown",
                        f"EF({root} & ~K[B]({flag}))",
                        "sat",
                        "finite",
                        18,
                    ),
                    (
                        "distributed_age_report_unknown",
                        f"EF({root} & ~D[A,B]({flag}))",
                        "unsat",
                        "finite",
                        18,
                    ),
                    (
                        "common_age_report_unknown",
                        f"EF({root} & ~C[A,B]({flag}))",
                        "sat",
                        "finite",
                        18,
                    ),
                    (
                        "content_rejection",
                        f'EF({next(x["rejected_atom"] for x in a["decisions"] if x["message"]=="A")})',
                        "sat",
                        "auto",
                        12,
                    ),
                ]
            if case == "ambiguous_origin":
                tests += [
                    (
                        "own_age_report_unknown",
                        f"EF({root} & ~K[A]({flag}))",
                        "unsat",
                        "finite",
                        18,
                    ),
                    (
                        "wrong_acceptance",
                        f'EF({old["accepted_atom"]})',
                        "sat",
                        "auto",
                        18,
                    ),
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
                    "finite_relation": v.get("finite_relation"),
                    "witness_audit": v.get("witness_audit"),
                    "root_witness": v.get("root_witness"),
                    "smt_sha256": v.get("smt_sha256"),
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
                    assert (
                        audit["term_knowledge_audit"]["timing_report_audit"]["status"]
                        == "validated"
                    )
                    result["final_exact_clock_report_replay"][
                        "root_paths_rechecked"
                    ] += 1
                    mem = audit["term_knowledge_audit"]["final_decision_memory"]["A"]
                    slot = "2:2"
                    observed = {
                        k: v for k, v in mem.items() if k.startswith(slot + ":")
                    }
                    if case == "both_reports":
                        want = {
                            "age_rejection_reachable": {
                                slot + ":deadline": "pass",
                                slot + ":received_age": "fail",
                            },
                            "deadline_rejection_reachable": {
                                slot + ":deadline": "fail"
                            },
                            "completion": {
                                slot + ":deadline": "pass",
                                slot + ":received_age": "pass",
                            },
                            "wrong_acceptance": {
                                slot + ":deadline": "pass",
                                slot + ":received_age": "pass",
                            },
                            "content_rejection": {},
                        }[name]
                        assert observed == want, (name, observed, want)
        finally:
            shutil.rmtree(d, ignore_errors=True)
            MODELS.pop(k, None)
    result["final_exact_clock_report_replay"]["status"] = "validated"
    result["status"] = "validated"
    save()
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = reproduce(a.output.resolve())
    print("Verified", len(r["queries"]), "queries.", flush=True)
