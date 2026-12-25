#!/usr/bin/env python3
"""Build source-preserving separate singleton and joint-action KP variants."""

from pathlib import Path
import sys, subprocess, hashlib, json, re, copy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from kp_finite_knowledge import build, SCOPE as SERIAL_SCOPE
from kp_joint_steps import build_joint, SCOPE
from sstiis_semantics import verify_split_interleaved
from scenario_tools import parse_nta


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    old = json.loads((HERE / "kp_catalog.json").read_text())["models"]
    models = {}
    for mode, base, is_joint in [
        ("two_honest_serial", "protected", False),
        ("two_honest_joint", "protected", True),
        ("relay_joint", "relay", True),
        ("relay_compromised_joint", "relay_compromised", True),
    ]:
        parent = old["sstis_kp_" + base]
        record = copy.deepcopy(parent)
        key = "sstis_kp_" + mode
        d = HERE / "models" / key
        d.mkdir(parents=True, exist_ok=True)
        src = d / "source.protoc"
        p = d / "model.protoc"
        if mode.startswith("two_honest"):
            subprocess.run(
                [
                    sys.executable,
                    str(HERE / "converters" / "ab_to_protoc_verified_candidate.py"),
                    str(HERE / parent["ab"]),
                    "--interpretations",
                    str(HERE / parent["interpretations"]),
                    "--k",
                    "2",
                    "--only-runs",
                    "honest",
                    "--ticket-lifetimes",
                    "Ta:9;Tb:9",
                    "--all-sessions",
                    "--output",
                    str(src),
                ],
                check=True,
                capture_output=True,
            )
            p.write_bytes(src.read_bytes())
        else:
            original = HERE / "models" / parent["id"]
            src.write_bytes((original / "source.protoc").read_bytes())
            p.write_bytes((original / "model.protoc").read_bytes())
        compromised = parent["kp_experiment"]["compromised_KA_private"]
        if is_joint:
            serial, model, obs, meta = build_joint(p, compromised=compromised)
        else:
            serial, obs, meta = build(p, compromised=compromised)
            model = serial
        (d / "source.nta").write_text(serial)
        (d / "model.nta").write_text(model)
        (d / "kp_message.obs").write_text(obs)
        (d / "observer_metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
        kp = meta["kp_knowledge"]
        props = kp["properties"]
        label = {
            "two_honest_serial": "NSPKT · two honest sessions · singleton knowledge actions",
            "two_honest_joint": "NSPKT · two honest sessions · joint-step TIS",
            "relay_joint": "NSPKT · opaque relay · joint-step TIS",
            "relay_compromised_joint": "NSPKT · relay, A key compromised · joint-step TIS",
        }[mode]
        scope = SCOPE if is_joint else SERIAL_SCOPE
        record.update(
            id=key,
            label=label,
            sessions=2,
            bound=2 if mode.startswith("two_honest") else 24,
            components=len(parse_nta(model)[1]),
            clocks=int(re.search(r"(?m)^clocks (\d+)", model)[1]),
            model_sha256=sha(d / "model.nta"),
            predicate=meta["joint_steps"]["scheduler_atom"] if is_joint else "p1",
            predicate_meaning=(
                "Most recent discrete step contains at least two original events."
                if is_joint
                else "First SEND of session 1."
            ),
            source_warning=scope,
            limitations=scope,
            observation_audit=meta["observation_audit"],
            split_step_audit=verify_split_interleaved(serial),
        )
        record["kp_experiment"].update(
            mode=mode,
            properties=props,
            scope=scope,
            initial=kp["initial"],
            component_counts={a: len(x["states"]) for a, x in kp["components"].items()},
            source_protoc_sha256=sha(src),
            model_protoc_sha256=sha(p),
            metadata_sha256=sha(d / "observer_metadata.json"),
            obs_sha256=sha(d / "kp_message.obs"),
        )
        if is_joint:
            record["joint_experiment"] = {
                **meta["joint_steps"],
                "source_nta_sha256": sha(d / "source.nta"),
                "allowed_engines": ["tis", "sstis"],
            }
            record[
                "source_warning"
            ] += " Original singleton source is retained; joint bundle labels in the compiled model are expanded in the witness."
        else:
            record["comparison_experiment"] = {
                "scope": "Two honest sessions under singleton knowledge action encoding. Compare with joint-step TIS at identical root depth."
            }
        (d / "record.json").write_text(json.dumps(record, indent=2) + "\n")
        models[key] = record
        print(
            key,
            record["components"],
            record["kp_experiment"]["component_counts"],
            record["predicate"],
            (record.get("joint_experiment") or {}).get("multi_event_bundles"),
            flush=True,
        )
    (HERE / "kp_joint_catalog.json").write_text(
        json.dumps({"models": models}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
