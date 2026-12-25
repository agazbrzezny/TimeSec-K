#!/usr/bin/env python3
"""Reproducibly build a curated, *honest-run* SSTIS model library for TimeSec-K.

This is an experimental import of user-supplied Alice--Bob and interpretation
files, not a proof of model correctness, an attack benchmark, or equivalence
between protocol-level message possession and epistemic knowledge.

The conversion is deliberately strict (rejects malformed or silently lossy
cryptographic terms); role observers are passive SEND/DELIVER monitors plus the
term-acquisition monitors from SSTIS. An execution automaton is NEVER treated
as an entire agent's local observation.
"""

from __future__ import annotations
import argparse, hashlib, json, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
SRC = HERE / "source_benchmarks"
OUT = HERE / "models"
CONVERTER = HERE / "converters" / "ab_to_protoc_verified_candidate.py"
PROTO_TO_NTA = HERE / "converters" / "protoc_to_nta_real_delay.py"
NTA_TO_TIS = HERE / "converters" / "nta_to_tis.py"
sys.path.insert(0, str(TOOL))
sys.path.insert(0, str(TOOL / "native" / "tools"))
from lift_sstis_role_observations_v48 import augment
from scenario_tools import make_outcomes

# These are explicitly chosen experimental lifetime assumptions, NOT
# reproduction of the published SSTIS tables or defaults for every protocol.
TIMED_EXAMPLES = {
    "sp2sp": "RND_A:9;RND_B:9",
    "nspkt": "Ta:9;Tb:9",
    "yahalom": "Ta:9;Tb:9",
    "andrew": "Ta:9;Tb:9;NbP:9",
    "andrew_BAN": "Ta:9;Tb:9;NbP:9",
    "andrew_lowe": "Ta:9;Tb:9;NbP:9",
}
EXCLUDED_FOR_NARRATIVE = {
    "andrew",
    "andrew_BAN",
    "andrew_lowe",
}  # stale(NbP) needs review


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=100)
    if p.returncode:
        raise RuntimeError(
            f"Process returned {p.returncode}: {cmd[1]}\n{(p.stdout+p.stderr)[-1800:]}"
        )


def read_agents(nta_text: str) -> dict[str, list[int]]:
    # Explicitly choose SSTIS *message-acquisition monitor* automata, not
    # session automata. The 1-based NTA identifiers become 0-based indexes.
    found = re.findall(r"(?m)^# Automaton #(\d+) [^\n]*K\(([A-Za-z]),", nta_text)
    agents = {}
    for number, agent in found:
        agents.setdefault(agent, []).append(int(number) - 1)
    for agent in ("A", "B"):
        if not agents.get(agent):
            raise ValueError(f"No term-acquisition monitor for {agent}")
    return {agent: sorted(set(comp)) for agent, comp in agents.items()}


def observer_union(text: str) -> str:
    # Do NOT include a third synthetic agent unless the query explicitly asks
    # for pooled group knowledge. Here G is a union of A and B role projections.
    per = {}
    for raw in text.splitlines():
        if not raw.startswith(("A:", "B:")):
            continue
        agent, desc = raw.split(":", 1)
        comps, sep, ages = desc.partition("| ages")
        cv = {int(i) for i in comps.split()}
        av = {x for x in ages.split()} if sep else set()
        per[agent] = (cv, av)
    if set(per) != {"A", "B"}:
        raise ValueError("Missing A or B in role-observer map")
    components = sorted(per["A"][0] | per["B"][0])
    ages = sorted(per["A"][1] | per["B"][1])
    joined = "G: " + " ".join(str(i) for i in components)
    if ages:
        joined += " | ages " + " ".join(ages)
    return text.rstrip() + "\n" + joined + "\n"


def build_model(
    name: str,
    ab: Path,
    js: Path,
    run_name: str,
    sessions: int,
    timed: str | None,
    *,
    key_override=None,
    output_dir=None,
    delays=None,
    session_vars=None,
    all_sessions=False,
    outcome_observers=False,
    stale_target=None,
) -> dict:
    key = key_override or f"sstis_{name}" + ("_lf9" if timed else "")
    d = Path(output_dir) if output_dir else OUT / key
    d.mkdir(parents=True, exist_ok=True)
    proto = d / "model.protoc"
    base = d / "source.nta"
    lifted = d / "model.nta"
    tis = d / "source.tis"
    converter_json = js
    if stale_target is not None:
        # Do not feed stale() into the inherited success-guard converter.
        # The source JSON remains byte-identical; this separate build input
        # contains the reference message sequence and all declared sessions.
        if not outcome_observers or not all_sessions:
            raise ValueError(
                "Stale scenario requires all sessions and explicit outcome observers"
            )
        converter_json = d / "converter_reference.json"
        converter_json.write_text(
            json.dumps({"runs": [{"name": run_name, "overrides": []}]}, indent=2)
            + "\n",
            encoding="utf-8",
        )
    cmd = [
        sys.executable,
        str(CONVERTER),
        str(ab),
        "--interpretations",
        str(converter_json),
        "--k",
        str(sessions),
        "--only-runs",
        run_name,
        "--output",
        str(proto),
    ]
    if timed:
        cmd.extend(["--ticket-lifetimes", timed])
    if delays:
        cmd.extend(["--delays", delays])
    if session_vars:
        cmd.extend(["--session-vars", session_vars])
    if all_sessions:
        cmd.append("--all-sessions")
    run(cmd)
    run(
        [
            sys.executable,
            str(PROTO_TO_NTA),
            str(proto),
            "--out",
            str(base),
            "--delay-model",
            "intransit",
        ]
    )
    src_text = base.read_text(encoding="utf-8")
    report = {}
    profiles = ["message", "role_flags", "role_ages"]
    if outcome_observers:
        (d / "unrestricted.nta").write_text(src_text, encoding="utf-8")
        src_text, model, metadata, obs, report = make_outcomes(src_text, stale_target)
        base.write_text(src_text, encoding="utf-8")
        profiles.append("role_status")
        (d / "delivery_outcomes.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    else:
        agents = read_agents(src_text)
        model, metadata, obs = augment(
            src_text, {"branches": {}, "agents": agents}, include_ages=True
        )
    run([sys.executable, str(NTA_TO_TIS), str(base), str(tis)])
    if len(metadata["events"]) < 2:
        raise ValueError("No paired local SEND/DELIVER event monitors")
    if not re.search(r"(?m)^1\s+1\s*$", model):
        raise ValueError("Expected first-run progress valuation missing")
    lifted.write_text(model, encoding="utf-8")
    for profile in profiles:
        (d / (profile + ".obs")).write_text(
            observer_union(obs[profile]), encoding="utf-8"
        )
    (d / "observer_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    record = {
        "id": key,
        "source_protocol": name,
        "label": name.replace("_", " ").upper()
        + (
            " · experimental nonce lifetimes Ta/Tb/NbP = 9"
            if timed and name.startswith("andrew")
            else " · experimental lifetime 9" if timed else " · reference execution"
        ),
        "ab": ab.relative_to(HERE).as_posix(),
        "interpretations": js.relative_to(HERE).as_posix(),
        "source_sha256": {"ab": sha(ab), "json": sha(js)},
        "model_sha256": sha(lifted),
        "sessions": sessions,
        "run": run_name,
        "steps": len(
            re.findall(
                r"(?m)^[A-Za-z][A-Za-z0-9_]*,[A-Za-z][A-Za-z0-9_]*;L:",
                proto.read_text(encoding="utf-8"),
            )
        ),
        "scenario_count": len(json.loads(js.read_text(encoding="utf-8"))["runs"]),
        "timed_lifetimes": timed or None,
        "timed_variant": bool(timed),
        "components": metadata["output_components"],
        "clocks": metadata["output_clocks"],
        "profile_names": profiles,
        "bound": 2,
        "predicate": "p1",
        "predicate_meaning": "First-run first-SEND progress marker, NOT authentication, completion or a detected attack.",
        "limitations": "Honest-run bounded prefix k=2, not the complete SSTIS attack suite; endpoint role-observer projection and monitor-only knowledge; absence of full local-state/perfect-recall semantics.",
        "source_warning": (
            "Ta/Tb/NbP lifetimes of 9 are EXPLICIT HYPOTHETICAL assumptions, not part of standard Andrew. Source stale(NbP) attack cases remain unverified."
            if timed and name in EXCLUDED_FOR_NARRATIVE
            else (
                "Source stale(NbP) scenarios need an explicit additional lifetime assumption; standard NbP is a nonce."
                if name in EXCLUDED_FOR_NARRATIVE
                else ""
            )
        ),
    }
    if report:
        record.update(report)
        record["limitations"] = (
            "Bounded split-step delivery-outcome model; receipt monitors are not trust or authentication; endpoint observation ownership checked structurally, not a local-state adequacy proof."
        )
        if report["scenario_target"]:
            record["predicate"] = report["scenario_target"]["rejected_atom"]
            record["predicate_meaning"] = (
                "Selected delivery is rejected by its declared freshness check; not a successful attack."
            )
    (d / "record.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--check",
        action="store_true",
        help="Validate current compiled catalog hashes without regenerating",
    )
    args = p.parse_args()
    if args.check:
        catalog = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))
        for k, r in catalog["models"].items():
            if sha(OUT / k / "model.nta") != r["model_sha256"]:
                raise ValueError(f"Packaged model modified: {k}")
            if sha(HERE / r["ab"]) != r["source_sha256"]["ab"]:
                raise ValueError(f"Original source modified: {k}")
        print("PASS", len(catalog["models"]), "catalog model/source checksums")
        return
    records = {}
    for bench in sorted(SRC.iterdir()):
        if not bench.is_dir():
            continue
        abs_ = sorted(bench.glob("*.ab"))
        js = sorted(bench.glob("*.json"))
        if len(abs_) != 1 or len(js) != 1:
            raise RuntimeError(
                f"Expected exactly one .ab/.json in {bench.name}: {abs_}, {js}"
            )
        raw = json.loads(js[0].read_text(encoding="utf-8"))
        honest = [r for r in raw["runs"] if not r.get("overrides")]
        if not honest:
            raise RuntimeError("No override-free baseline: " + bench.name)
        runname = honest[0]["name"]
        sessions = 3 if "3sessions" in bench.name else 2
        for lifetimes in (
            (None, TIMED_EXAMPLES[bench.name])
            if bench.name in TIMED_EXAMPLES
            else (None,)
        ):
            key = f"sstis_{bench.name}" + ("_lf9" if lifetimes else "")
            prev = OUT / key / "record.json"
            if prev.exists() and (OUT / key / "model.nta").exists():
                rec = json.loads(prev.read_text(encoding="utf-8"))
            else:
                rec = build_model(
                    bench.name, abs_[0], js[0], runname, sessions, lifetimes
                )
            records[rec["id"]] = rec
            print(
                f"[built] {rec['id']}: {rec['components']} comps, {rec['clocks']} clocks, {rec['scenario_count']} JSON scenarios",
                flush=True,
            )
    content = {
        "generated_by": "TimeSec-K experimental SSTIS adapter (strict parser + role observer lift)",
        "generation_scope": "Reference-run NTA models from 21 Alice--Bob sources, plus explicit experimental lifetime=9 models (including three Andrew NbP variants)",
        "risk_note": "No verification of all attacks, role-complete epistemic adequacy, published results, or exact C for groups; do not infer security from smoke checks.",
        "models": records,
    }
    (HERE / "catalog.json").write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "PASS",
        len(records),
        "derived models from",
        len(list(SRC.iterdir())),
        "source protocol folders",
    )


if __name__ == "__main__":
    main()
