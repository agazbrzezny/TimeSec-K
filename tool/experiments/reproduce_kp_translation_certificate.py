#!/usr/bin/env python3
"""Re-audit all archived active KP instances and report source reproducibility.

Optional --baseline-zip repeats the controlled mutation against the previous
independent audit in the supplied, trusted predecessor source archive. It
never runs a mutated model through a solver. Only use the project predecessor.
"""

import _paths  # noqa: F401
import argparse, hashlib, json, sys, types, zipfile
from pathlib import Path
from kp_clock_zones import Model
from kp_joint_oracle import audit_singleton

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--baseline-zip", type=Path)
    args = p.parse_args()
    rows = []
    for f in sorted((ROOT / "evidence").rglob("observer_metadata.json")):
        d = f.parent
        meta = json.loads(f.read_text())
        if not meta.get("active_delivery") or not all(
            (d / k).exists() for k in ("model.nta", "model.protoc", "kp_message.obs")
        ):
            continue
        m = Model(d)
        rows.append(
            {
                "folder": str(d.relative_to(ROOT)),
                "model_sha256": m.digest,
                "source_sha256": m.source_digest,
                "metadata_sha256": m.meta_digest,
                "observation_sha256": m.obs_digest,
                "source_reproduction": "validated",
                "audit": m.audit,
            }
        )
    totals = {
        k: sum(r["audit"]["translation_certificate"][k] for r in rows)
        for k in (
            "reference_edges_checked",
            "final_execution_edges_checked",
            "clock_origins_checked",
            "decision_outcome_edges_checked",
            "term_valuation_checks",
            "memory_valuation_checks",
            "ordinary_local_states",
            "semantic_atoms",
            "unique_event_labels",
        )
    }
    result = {
        "status": "validated",
        "scope": "All archived active singleton typed KP examples with complete source, NTA, observation and metadata files. Repeated models are counted separately as archived instances. No native solver or proof-assistant certification.",
        "archived_instances": len(rows),
        "distinct_model_sha256": len({r["model_sha256"] for r in rows}),
        "totals": totals,
        "local_gate_updates_checked": sum(
            r["audit"]["local_gate_updates_checked"] for r in rows
        ),
        "binding_paths_checked": sum(
            r["audit"].get("binding_paths_checked", 0) for r in rows
        ),
        "models": rows,
    }
    if args.baseline_zip:
        sys.path.insert(0, str(ROOT / "tool/tests"))
        from test_kp_translation_certificate import load, forged_intruder_fact

        name = "TimeSec_K_Workbench/tool/kp_joint_oracle.py"
        with zipfile.ZipFile(args.baseline_zip) as z:
            source = z.read(name)
        # Execute only a known, trusted predecessor module; require the hash
        # of the specific previous release. Never execute arbitrary uploads.
        expected = "3d9886b6c1ce2c716e4dd525b84b229c33edf6abf2495a8303c8baacc2c84499"
        if hashlib.sha256(source).hexdigest() != expected:
            raise ValueError("Not the expected predecessor audit source")
        old = types.ModuleType("baseline_kp_joint_oracle")
        exec(compile(source, name, "exec"), old.__dict__)
        model, obs, meta, src = load()
        cases = []
        for tag, text in [
            ("original", model),
            ("forged_intruder_initial_fact", forged_intruder_fact(model, meta)),
        ]:
            row = {
                "case": tag,
                "model_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
            for k, fn in [
                ("previous_audit", old.audit_singleton),
                ("new_audit", audit_singleton),
            ]:
                try:
                    row[k] = fn(text, obs, meta, src)["status"]
                except ValueError as exc:
                    row[k] = {"status": "rejected", "error": str(exc)}
            cases.append(row)
        if (
            cases[0]["previous_audit"] != "validated"
            or cases[0]["new_audit"] != "validated"
            or cases[1]["previous_audit"] != "validated"
            or cases[1]["new_audit"].get("status") != "rejected"
        ):
            raise ValueError("Mutation did not reproduce the expected audit gap")
        result["negative_control"] = {
            "baseline_oracle_sha256": expected,
            "scope": "Only the previous independent audit accepted the forged valuation. The previous full Model source reproducibility check would already reject it.",
            "cases": cases,
        }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "models"}, indent=2))


if __name__ == "__main__":
    main()
