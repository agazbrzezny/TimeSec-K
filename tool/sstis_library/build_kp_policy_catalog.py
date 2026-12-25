#!/usr/bin/env python3
"""Reproducible explicit key-ownership models over selected original SSTIS schedules.
The generation/ownership declarations are experimental assumptions, not inferred
from key names. Non-clock fresh keys do not reset/add age clocks.
"""

from pathlib import Path
import sys, subprocess, hashlib, json, re

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from kp_finite_knowledge import build, parse_protoc
from kp_joint_steps import build_joint
from kp_joint_oracle import audit_compilation
from sstiis_semantics import verify_split_interleaved
from scenario_tools import parse_nta


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


# Public identities, public/private or long-term shared keys, fresh non-clock
# terms, timed nonce generation declarations, and test secrets. Exact spellings
# match the source (Ka/Kb and _PuK_A/_PuK_B are intentional).
FAMILIES = {
    "nspkt_lowe": dict(
        title="NSPKT-Lowe",
        agents=["A", "B", "I"],
        lifetime="Ta:9;Tb:9",
        public=["A", "B", "I", "Ka", "Kb"],
        keypairs={"Ka": "Ka-", "Kb": "Kb-"},
        initial={"A": ["Ka-"], "B": ["Kb-"], "I": []},
        timed={1: ["Ta"], 2: ["Tb"]},
        fresh={},
        secret="Tb",
        compromise="Ka-",
        steps=3,
    ),
    "sp2sp": dict(
        title="SP2SP",
        agents=["A", "B", "I"],
        lifetime="RND_A:9;RND_B:9",
        public=["A", "B", "I", "ID_A", "_PuK_A", "_PuK_B"],
        keypairs={"_PuK_A": "_PuK_A-", "_PuK_B": "_PuK_B-"},
        initial={"A": ["_PuK_A-"], "B": ["_PuK_B-"], "I": []},
        timed={1: ["RND_A"], 2: ["RND_B"]},
        fresh={2: ["K_B"], 3: ["K_A"]},
        secret="K_B",
        compromise="_PuK_A-",
        steps=3,
    ),
    "wmf": dict(
        title="Wide-Mouthed Frog",
        agents=["A", "B", "I", "S"],
        lifetime="Ta:9;Ts:9",
        public=["A", "B", "I", "S"],
        keypairs={"KAS": "KAS", "KBS": "KBS"},
        initial={"A": ["KAS"], "B": ["KBS"], "I": [], "S": ["KAS", "KBS"]},
        timed={1: ["Ta"], 2: ["Ts"]},
        fresh={1: ["KAB"]},
        secret="KAB",
        compromise="KAS",
        steps=2,
    ),
    "yahalom": dict(
        title="Yahalom",
        agents=["A", "B", "I", "S"],
        lifetime="Ta:9;Tb:9",
        public=["A", "B", "I", "S"],
        keypairs={"KAS": "KAS", "KBS": "KBS"},
        initial={"A": ["KAS"], "B": ["KBS"], "I": [], "S": ["KAS", "KBS"]},
        timed={1: ["Ta"], 2: ["Tb"]},
        fresh={3: ["KAB"]},
        secret="KAB",
        compromise="KAS",
        steps=4,
        session_keys=["KAB"],
    ),
}


def make_policy(family, runs, compromised):
    f = FAMILIES[family]
    agents = f["agents"]
    initial = {a: list(f["initial"][a]) for a in agents}
    if compromised:
        initial["I"].append(f["compromise"])
    inv = {}
    extra = {}
    fresh_all = set()
    for k, v in f["keypairs"].items():
        inv[k] = v
        inv[v] = k
    for r in runs:
        for s in r.steps:
            # For an intruder replacement, the source may refer to a foreign message,
            # but it cannot implicitly generate any fresh term. Only the exact declared
            # honest/replace owner and step can generate a local item.
            timed = (
                []
                if s.sender == "I"
                else [f"{t}#{s.sid}" for t in f["timed"].get(s.step, [])]
            )
            fresh = (
                []
                if s.sender == "I"
                else [f"{t}#{s.sid}" for t in f["fresh"].get(s.step, [])]
            )
            if set(s.G) != set(timed):
                raise ValueError(
                    f"Unexpected timed generation in {family} {s.sid}:{s.step}: {s.G}, expected {timed}"
                )
            fresh_owner = {
                "nspkt_lowe": {1: "A", 2: "B"},
                "sp2sp": {1: "A", 2: "B", 3: "A"},
                "wmf": {1: "A", 2: "S"},
                "yahalom": {1: "A", 2: "B", 3: "S"},
            }[family]
            if (timed or fresh) and s.sender != fresh_owner[s.step]:
                raise ValueError("Source override changes generating role")
            if fresh:
                extra[f"{s.sid}:{s.step}"] = fresh
            fresh_all.update(fresh)
            for t in f.get("session_keys", []):
                if f"{t}#{s.sid}" in fresh_all:
                    inv[f"{t}#{s.sid}"] = f"{t}#{s.sid}"
    return {
        "agents": agents,
        "public": f["public"],
        "inverses": inv,
        "initial": initial,
        "extra_generation": extra,
        "description": "Explicit initial key ownership. "
        + (
            f"I initially knows {f['compromise']} (experimental compromise)."
            if compromised
            else "No long-term private/shared key initially disclosed to I."
        )
        + " Fresh non-clock terms are generated at declared honest SEND events without adding a clock.",
    }


def compile_case(family, mode, sessions, joint, compromised=False, run="honest"):
    f = FAMILIES[family]
    folder = HERE / "source_benchmarks" / family
    ab = next(folder.glob("*.ab"))
    js = next(folder.glob("*.json"))
    key = f"sstis_kpp_{family}_{mode}"
    d = HERE / "models" / key
    d.mkdir(parents=True, exist_ok=True)
    src = d / "source.protoc"
    p = d / "model.protoc"
    session_vars = ",".join(sorted({x for terms in f["fresh"].values() for x in terms}))
    subprocess.run(
        [
            sys.executable,
            str(HERE / "converters" / "ab_to_protoc_verified_candidate.py"),
            str(ab),
            "--interpretations",
            str(js),
            "--k",
            str(sessions),
            "--only-runs",
            run,
            "--ticket-lifetimes",
            f["lifetime"],
            "--session-vars",
            session_vars,
            "--all-sessions",
            "--no-inferred-aliases",
            "--output",
            str(src),
        ],
        check=True,
        capture_output=True,
    )
    p.write_bytes(src.read_bytes())
    runs = parse_protoc(str(p))
    if len(runs) != sessions or any(len(r.steps) != f["steps"] for r in runs):
        raise ValueError("Unexpected schedule size")
    policy = make_policy(family, runs, compromised)
    if joint:
        serial, model, obs, meta = build_joint(p, policy=policy)
    else:
        serial, obs, meta = build(p, policy=policy)
        model = serial
    for name, data in [
        ("source.nta", serial),
        ("model.nta", model),
        ("kp_message.obs", obs),
        ("observer_metadata.json", json.dumps(meta, indent=2) + "\n"),
    ]:
        (d / name).write_text(data)
    kp = meta["kp_knowledge"]
    props = kp["properties"]
    target = props["I:" + f["secret"] + "#1"]
    label = (
        f["title"]
        + " - "
        + ("historical replay schedule" if run != "honest" else "honest schedule")
        + " - "
        + str(sessions)
        + " session"
        + ("s" if sessions != 1 else "")
        + " - "
        + ("joint-step TIS" if joint else "singleton actions")
        + (" - key disclosure" if compromised else " - protected keys")
    )
    scope = kp["scope"]
    warning = (
        policy["description"]
        + " Prescribed schedule only; finite term universe; no automatic role acceptance, MAC/signature or unbounded intruder claim."
    )
    if family == "sp2sp":
        warning += " Only the three-message SSTIS source; MAC is not represented in that source."
    if run != "honest":
        warning += " Exact source override schedule with reviewed step-local grounding (no implicit propagation of foreign key references); not a claim of authentication failure."
    record = {
        "id": key,
        "source_protocol": family,
        "label": label,
        "ab": ab.relative_to(HERE).as_posix(),
        "interpretations": js.relative_to(HERE).as_posix(),
        "source_sha256": {"ab": sha(ab), "json": sha(js)},
        "model_sha256": sha(d / "model.nta"),
        "sessions": sessions,
        "steps": f["steps"],
        "roles": f["agents"],
        "run": run,
        "scenario_count": len(json.loads(js.read_text())["runs"]),
        "timed_lifetimes": f["lifetime"],
        "timed_variant": True,
        "components": len(parse_nta(model)[1]),
        "clocks": int(re.search(r"(?m)^clocks (\d+)", model)[1]),
        "profile_names": ["kp_message"],
        "bound": min(24, 4 * f["steps"] * sessions if not joint else 4 * f["steps"]),
        "predicate": target,
        "predicate_meaning": "Intruder can derive "
        + f["secret"]
        + "#1 in this declared finite schedule; no unbounded guarantee.",
        "source_warning": warning,
        "limitations": scope,
        "derived_scenario": True,
        "kp_experiment": {
            "mode": mode,
            "properties": props,
            "scope": scope,
            "source_correction": warning,
            "compromised_KA_private": False,
            "key_policy": policy,
            "initial": kp["initial"],
            "component_counts": {
                a: len(x["states"]) for a, x in kp["components"].items()
            },
            "secret": f["secret"] + "#1",
            "constructor_send_atom": None,
            "source_protoc_sha256": sha(src),
            "model_protoc_sha256": sha(p),
            "metadata_sha256": sha(d / "observer_metadata.json"),
            "obs_sha256": sha(d / "kp_message.obs"),
        },
        "observation_audit": meta["observation_audit"],
        "split_step_audit": verify_split_interleaved(serial),
    }
    if joint:
        record["joint_experiment"] = {
            **meta["joint_steps"],
            "source_nta_sha256": sha(d / "source.nta"),
            "allowed_engines": ["tis", "sstis"],
        }
        result = audit_compilation(serial, model, obs, meta, p)
        (d / "joint_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    (d / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    print(
        key,
        "components",
        record["components"],
        "states",
        record["kp_experiment"]["component_counts"],
        "target",
        target,
        "bundles",
        (record.get("joint_experiment") or {}).get("multi_event_bundles"),
        flush=True,
    )
    return record


def main():
    models = {}
    for family in FAMILIES:
        for mode, joint in [("two_serial", False), ("two_joint", True)]:
            r = compile_case(family, mode, 2, joint)
            models[r["id"]] = r
        r = compile_case(family, "disclosed", 1, False, True)
        models[r["id"]] = r
        r = compile_case(family, "one_protected", 1, False)
        models[r["id"]] = r
    for mode, joint in [("replay_serial", False), ("replay_joint", True)]:
        r = compile_case(
            "wmf", mode, 2, joint, False, "replay_step2_from_sid1_into_sid2"
        )
        models[r["id"]] = r
    (HERE / "kp_policy_catalog.json").write_text(
        json.dumps({"models": models}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
