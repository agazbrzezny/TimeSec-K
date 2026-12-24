#!/usr/bin/env python3
"""Compile a reviewed ground .protoc schedule and explicit finite key policy.
Does not execute uploaded source or guess cryptographic key ownership.
Produces standalone NTA, observation map and metadata; not automatic GUI import.
"""

import argparse, json, hashlib
from pathlib import Path
from kp_finite_knowledge import build
from kp_joint_steps import build_joint
from kp_joint_oracle import audit_compilation, audit_singleton


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--protoc", required=True, type=Path)
    p.add_argument("--policy", required=True, type=Path)
    p.add_argument("--mode", choices=("singleton", "joint", "active"), required=True)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    if a.output.exists():
        p.error("Choose a new output directory to avoid overwriting existing models.")
    policy = json.loads(a.policy.read_text())
    policy = policy.get(
        "key_policy", policy.get("kp_knowledge", {}).get("key_policy", policy)
    )
    if ("delivery_choices" in policy) != (a.mode == "active"):
        p.error("Active mode requires delivery_choices; other modes must omit them.")
    if a.mode == "joint":
        serial, model, obs, meta = build_joint(a.protoc, policy=policy)
        audit = audit_compilation(serial, model, obs, meta, a.protoc)
    else:
        model, obs, meta = build(a.protoc, policy=policy)
        serial = model
        audit = audit_singleton(model, obs, meta, a.protoc)
    a.output.mkdir(parents=True, exist_ok=False)
    files = {
        "model.nta": model,
        "source.nta": serial,
        "kp_message.obs": obs,
        "observer_metadata.json": json.dumps(meta, indent=2) + "\n",
        "key_policy.json": json.dumps(policy, indent=2) + "\n",
        "local_audit.json": json.dumps(audit, indent=2) + "\n",
        "model.protoc": a.protoc.read_text(),
    }
    for name, body in files.items():
        (a.output / name).write_text(body)
    print(
        json.dumps(
            {
                "status": "compiled and locally audited",
                "mode": a.mode,
                "allowed_engines": (
                    ["tis", "sstis"]
                    if a.mode == "joint"
                    else ["tis", "tiis", "sstis", "sstiis"]
                ),
                "model_sha256": hashlib.sha256(model.encode()).hexdigest(),
                "audit": audit,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
