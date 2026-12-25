#!/usr/bin/env python3
"""Reproducible, source-preserving finite knowledge experiment on NSPKT."""

from pathlib import Path
import sys, subprocess, hashlib, json, re

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from kp_finite_knowledge import build, SCOPE
from sstiis_semantics import verify_split_interleaved
from scenario_tools import parse_nta


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    folder = HERE / "source_benchmarks" / "nspkt"
    ab = next(folder.glob("*.ab"))
    js = next(folder.glob("*.json"))
    models = {}
    for mode in (
        "protected",
        "compromised",
        "relay",
        "relay_compromised",
        "construction",
        "construction_compromised",
    ):
        relay = mode.startswith("relay")
        construction = mode.startswith("construction")
        compromised = "compromised" in mode
        run = "mitm1_lowe" if relay else "honest"
        sessions = 2 if relay or construction else 1
        key = "sstis_kp_" + mode
        d = HERE / "models" / key
        d.mkdir(parents=True, exist_ok=True)
        source = d / "source.protoc"
        p = d / "model.protoc"
        subprocess.run(
            [
                sys.executable,
                str(HERE / "converters" / "ab_to_protoc_verified_candidate.py"),
                str(ab),
                "--interpretations",
                str(js),
                "--k",
                str(1 if construction else sessions),
                "--only-runs",
                run,
                "--ticket-lifetimes",
                "Ta:9;Tb:9",
                "--all-sessions",
                "--output",
                str(source),
            ],
            check=True,
            capture_output=True,
        )
        txt = source.read_text()
        correction = None
        if relay:
            # Original override retains Tb#1 in B's response but omits G.
            # Do NOT modify the historical input; explicit experimental repair.
            old = "sid=2;step=2;B->I;D=0;kind=replace;tc=c - c[Ta#1] <= 9, c - c[Tb#1] <= 9;G=-;L:<KA,Ta#1|Tb#1>;"
            new = old.replace("G=-;", "G=Tb#1;")
            if txt.count(old) != 1:
                raise ValueError(
                    "Unexpected source relay; review explicit generation assumption"
                )
            txt = txt.replace(old, new)
            correction = "B explicitly generates Tb#1 at session-2 step-2 SEND; source override omitted G. Derived experiment, not unchanged historical attack reproduction."
        if construction:
            # Separate diagnostic action, NOT a valid NSPKT role acceptance.
            txt = (
                txt.rstrip()
                + "\n\n// run r2  # synthetic constructor control\nsid=2;step=1;I->B;D=0;kind=intruder;tc=c - c[Ta#1] <= 9, c - c[Tb#1] <= 9;G=-;L:<KB,Ta#1|Tb#1>;\n"
            )
            correction = "Synthetic constructor control appended to one honest session: I attempts to send a new ciphertext under KB, containing both original nonces. Not a source attack or acceptance claim."
        p.write_text(txt)
        model, obs, meta = build(p, compromised=compromised)
        for f in ("model.nta", "source.nta"):
            (d / f).write_text(model)
        (d / "kp_message.obs").write_text(obs)
        (d / "observer_metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
        audit = verify_split_interleaved(d / "source.nta")
        props = meta["kp_knowledge"]["properties"]
        num = len(parse_nta(model)[1])
        clock = int(re.search(r"(?m)^clocks (\d+)", model)[1])
        target = props["I:Ta#1"]
        record = {
            "id": key,
            "source_protocol": "nspkt",
            "label": "NSPKT · finite knowledge · "
            + {
                "protected": "protected keys",
                "compromised": "A private key compromised",
                "relay": "opaque relay, protected keys",
                "relay_compromised": "opaque relay, A key compromised",
                "construction": "constructor control, protected keys",
                "construction_compromised": "constructor control, A key compromised",
            }[mode],
            "ab": ab.relative_to(HERE).as_posix(),
            "interpretations": js.relative_to(HERE).as_posix(),
            "source_sha256": {"ab": sha(ab), "json": sha(js)},
            "model_sha256": sha(d / "model.nta"),
            "sessions": sessions,
            "steps": 3,
            "roles": ["A", "B", "I"],
            "run": run,
            "scenario_count": len(json.loads(js.read_text())["runs"]),
            "timed_lifetimes": "Ta:9;Tb:9",
            "timed_variant": True,
            "components": num,
            "clocks": clock,
            "profile_names": ["kp_message"],
            "bound": 24 if relay else 16 if construction else 12,
            "predicate": ("p9" if construction else target),
            "predicate_meaning": (
                "Synthetic constructor SEND reached; no protocol acceptance claim."
                if construction
                else "Intruder can derive Ta#1. SAT is a concrete bounded disclosure witness; UNSAT only for declared schedule, initial keys, and checked cuts."
            ),
            "source_warning": "Finite term closure experiment; "
            + (
                correction
                or "Public-key ownership explicit. Initial private-key compromise is a separate assumption, not an attack discovered by the checker."
            ),
            "limitations": SCOPE,
            "derived_scenario": True,
            "kp_experiment": {
                "mode": mode,
                "properties": props,
                "scope": SCOPE,
                "source_correction": correction,
                "compromised_KA_private": compromised,
                "initial": meta["kp_knowledge"]["initial"],
                "component_counts": {
                    a: len(x["states"])
                    for a, x in meta["kp_knowledge"]["components"].items()
                },
                "constructor_send_atom": ("p9" if construction else None),
                "source_protoc_sha256": sha(source),
                "model_protoc_sha256": sha(p),
                "metadata_sha256": sha(d / "observer_metadata.json"),
                "obs_sha256": sha(d / "kp_message.obs"),
            },
            "observation_audit": meta["observation_audit"],
            "split_step_audit": audit,
        }
        (d / "record.json").write_text(json.dumps(record, indent=2) + "\n")
        models[key] = record
        print(key, num, record["kp_experiment"]["component_counts"], target, flush=True)
    (HERE / "kp_catalog.json").write_text(
        json.dumps({"models": models}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
