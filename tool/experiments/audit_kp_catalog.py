#!/usr/bin/env python3
"""Revalidate hashes of all built-in models and independent KP local audits."""

import _paths  # noqa: F401
import argparse, hashlib, json
from pathlib import Path
from sstis_engine import MODELS, model_dir
from kp_finite_knowledge import verify_compiled
from kp_joint_oracle import audit_singleton, audit_compilation


def run():
    rows = []
    for key, entry in MODELS.items():
        if entry.get("user_import"):
            continue
        d = model_dir(key)
        model = (d / "model.nta").read_text()
        if (
            hashlib.sha256((d / "model.nta").read_bytes()).hexdigest()
            != entry["model_sha256"]
        ):
            raise ValueError("Model digest mismatch: " + key)
        row = {"model": key, "model_hash": "validated"}
        if entry.get("kp_experiment"):
            verify_compiled(d, entry)
            meta = json.loads((d / "observer_metadata.json").read_text())
            obs = (d / "kp_message.obs").read_text()
            audit = (
                audit_compilation(
                    (d / "source.nta").read_text(), model, obs, meta, d / "model.protoc"
                )
                if entry.get("joint_experiment")
                else audit_singleton(model, obs, meta, d / "model.protoc")
            )
            if audit["status"] != "validated":
                raise ValueError("KP audit failed: " + key)
            row["kp_audit"] = audit
        rows.append(row)
    return {
        "models_checked": len(rows),
        "kp_audits_checked": sum("kp_audit" in r for r in rows),
        "models": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    r = run()
    if a.output:
        a.output.write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "models"}))
