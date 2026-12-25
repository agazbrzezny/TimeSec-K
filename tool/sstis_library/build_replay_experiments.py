#!/usr/bin/env python3
"""Controlled two-session SP2SP response-prefix replay experiments.

This is NOT a compilation of the historic replace overrides. Use their source
only as motivation: the stored ciphertext is copied as a complete term, the
second challenge remains independent, and the attacker cannot send before
capture. No synthesis/decryption or general Dolev-Yao closure is claimed.
The model terminates at the response decision, not at full authentication.
"""

from __future__ import annotations
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sstis_library.build_catalog import CONVERTER, NTA_TO_TIS, run, sha, observer_union
from sstis_library.converters.ab_to_protoc_verified_candidate import parse_ab_file
from sstis_library.converters.protoc_to_nta_real_delay import parse_protoc, emit_network
from scenario_tools import (
    make_outcomes,
    parse_nta,
    valuations,
    duplicate_edges,
    EVENT,
)
from sstiis_semantics import verify_split_interleaved


def append_monitor(text, name, locations, edges):
    """Append a dedicated monitor, preserve all existing proposition numbers."""
    _, blocks, _ = parse_nta(text)
    ci = len(blocks)
    p = max(valuations(text).values()) + 1
    if not locations or locations != list(range(len(locations))):
        raise ValueError("Noncontiguous monitor locations")
    if len(set(edges)) != len(edges):
        raise ValueError("Duplicate monitor edges")
    body = [f"# Automaton #{ci+1} — {name}", f"automaton #{ci+1}"]
    for loc in locations:
        body.extend([f"location {loc}", "end", ""])
    for a, b, l in edges:
        if a not in locations or b not in locations:
            raise ValueError("Unknown monitor location")
        body.extend([f"transition {a} {b} {l}", "end", ""])
    body += [
        "valuation",
        *[f"{loc} {p+loc}" for loc in locations],
        "end",
        f"end #automaton {ci+1}",
    ]
    pre, sep, post = text.rpartition("end #network")
    if not sep:
        raise ValueError("Missing network end")
    return (
        pre.rstrip() + "\n\n" + "\n".join(body) + "\n\n" + sep + post,
        ci,
        {loc: f"p{p+loc}" for loc in locations},
    )


def event_label(text, sid, step, phase):
    matches = [
        int(l)
        for l, _, s, t, _, _, ph in EVENT.findall(text)
        if (int(s), int(t), ph) == (sid, step, phase)
    ]
    if len(matches) != 1:
        raise ValueError("Expected unique event label")
    return matches[0]


def source_line(row):
    return f'sid={row.sid};step={row.step};{row.sender}->{row.receiver};D={row.D};kind={row.kind};tc={row.tc};G={", ".join(row.G) or "-"};L:{row.L_raw};'


def add_observation(text, agent, ci):
    lines = text.splitlines()
    found = 0
    for i, s in enumerate(lines):
        if s.startswith(agent + ":"):
            if "|" in s:
                raise ValueError("Expected discrete profile")
            lines[i] = s.rstrip() + f" {ci}"
            found += 1
    if found != 1:
        raise ValueError("Expected one observation entry")
    return "\n".join(lines) + "\n"


def build(kind):
    if kind not in ("honest", "weak", "binding"):
        raise ValueError("Unknown experiment")
    source = HERE / "source_benchmarks/sp2sp"
    ab = next(source.glob("*.ab"))
    js = next(source.glob("*.json"))
    steps = parse_ab_file(str(ab))
    source_runs = json.loads(js.read_text())["runs"]
    if len(steps) != 3 or [(s.i, s.sender, s.receiver) for s in steps] != [
        (1, "A", "B"),
        (2, "B", "A"),
        (3, "A", "B"),
    ]:
        raise ValueError("Unexpected SP2SP skeleton")
    if (
        steps[0].msg_raw != "RND_A, ID_A"
        or steps[1].msg_raw != "{RND_B, K_B, RND_A}_PuK_A"
    ):
        raise ValueError("SP2SP source messages changed; review derivation")
    key = "sstis_replay_" + kind
    d = HERE / "models" / key
    d.mkdir(parents=True, exist_ok=True)
    prefix = d / "protocol.ab"
    interp = d / "interpretations.json"
    ref = d / "reference_input.json"
    proto = d / "model.protoc"
    prefix.write_text(
        "# Controlled SP2SP two-step prefix; not full protocol. Original source retained.\n"
        + "".join(
            f"{s.i}. {s.sender} -> {s.receiver} : {s.msg_raw}\n" for s in steps[:2]
        )
    )
    ref.write_text(
        json.dumps({"runs": [{"name": "honest", "overrides": []}]}, indent=2) + "\n"
    )
    run(
        [
            sys.executable,
            str(CONVERTER),
            str(prefix),
            "--interpretations",
            str(ref),
            "--k",
            "2",
            "--only-runs",
            "honest",
            "--ticket-lifetimes",
            "RND_A:9;RND_B:9",
            "--session-vars",
            "K_B",
            "--all-sessions",
            "--output",
            str(proto),
        ]
    )
    reference = parse_protoc(str(proto))
    s1, s2 = reference
    a, b = s1.steps
    c, f = s2.steps
    if (a.sid, b.sid, c.sid, f.sid) != (1, 1, 2, 2) or (
        a.step,
        b.step,
        c.step,
        f.step,
    ) != (1, 2, 1, 2):
        raise ValueError("Incorrect reference session mapping")
    if b.L_raw.replace("#1", "#2") != f.L_raw or b.L_raw == f.L_raw:
        raise ValueError("Expected fully instantiated distinct messages")
    for tok in ("RND_A", "RND_B", "K_B"):
        if f"{tok}#1" not in b.L_raw or f"{tok}#2" not in f.L_raw:
            raise ValueError("Missing session-specific value " + tok)
    if (
        b.uses != [("RND_A#1", 9)]
        or f.uses != [("RND_A#2", 9)]
        or b.resets != ["RND_B#1"]
        or f.resets != ["RND_B#2"]
    ):
        raise ValueError("Unexpected clock bindings")
    baseline = proto.read_text()
    (d / "reference.protoc").write_text(baseline)
    if kind != "honest":
        # Change only the second response. No new nonce generation on replay;
        # the freshness check uses the age of the ACTUAL copied challenge.
        original = source_line(f)
        replacement = f"sid=2;step=2;I->A;D=0;kind=intruder;tc=c - c[RND_A#1] <= 9;G=-;L:{b.L_raw};"
        if baseline.count(original) != 1:
            raise ValueError("Missing unique second response")
        baseline = baseline.replace(original, replacement)
    # The interpretation file is documentation of this controlled compiled run,
    # not a silently altered copy of either historic SSTIS replacement.
    name = "controlled_" + kind
    interp.write_text(
        json.dumps(
            {
                "runs": [
                    {
                        "name": name,
                        "comment": "Derived SP2SP response-prefix experiment; use build_replay_experiments.py, not generic JSON override compilation.",
                        "overrides": [],
                    }
                ],
                "controlled_experiment": {
                    "mode": kind,
                    "source_protocol": "sp2sp",
                    "capture": {"session": 1, "step": 2},
                    "target": {"session": 2, "step": 2},
                    "response_policy": (
                        "freshness and challenge identity"
                        if kind == "binding"
                        else "freshness only"
                    ),
                    "message": b.L_raw if kind != "honest" else f.L_raw,
                },
            },
            indent=2,
        )
        + "\n"
    )
    proto.write_text(baseline)
    runs = parse_protoc(str(proto))
    actual = runs[1].steps[1]
    if kind != "honest":
        if (
            actual.sender != "I"
            or actual.receiver != "A"
            or actual.kind != "intruder"
            or actual.L_term != runs[0].steps[1].L_term
            or actual.G
            or actual.resets
            or actual.uses != [("RND_A#1", 9)]
        ):
            raise ValueError("Not an exact replay")
    # No generic constructor branches: these would need a separate derivation
    # audit. The sole active operation is copying an opaque stored ciphertext.
    text = emit_network(
        runs, delay_model="intransit", intruder_branching=False, intruder_gating=False
    )
    capture = event_label(text, 1, 2, "send")
    target_send = event_label(text, 2, 2, "send")
    gate = None
    if kind != "honest":
        text, ci, gate_atoms = append_monitor(
            text,
            "REPLAY_STORE (opaque ciphertext from session 1 step 2)",
            [0, 1],
            [(0, 1, capture), (1, 1, target_send)],
        )
        gate = {
            "component": ci,
            "capture_label": capture,
            "replay_label": target_send,
            "stored_atom": gate_atoms[1],
        }
    (d / "source.nta").write_text(text)
    original, model, metadata, obs, report = make_outcomes(text)
    if original != text:
        raise ValueError("Unexpected scenario restriction")
    o = next(x for x in report["outcomes"] if x["session"] == 2 and x["step"] == 2)
    # Prefix terminates at this local decision. The separate decision monitor
    # deliberately distinguishes freshness from challenge binding. There are
    # no subsequent execution transitions to be enabled by a rejected response.
    accepted = kind != "binding"
    match = kind == "honest"
    # locations: 0=pending, 1=accepted matching, 2=accepted mismatching,
    # 3=stale rejection, 4=challenge-binding rejection.
    good_loc = 1 if match else 2 if accepted else 4
    model, ci, policy = append_monitor(
        model,
        "RESPONSE_POLICY session=2 step=2 (global analysis only)",
        [0, 1, 2, 3, 4],
        [(0, good_loc, o["good_label"]), (0, 3, o["fail_label"])],
    )
    properties = {
        "pending_atom": policy[0],
        "matched_accept_atom": policy[1],
        "mismatched_accept_atom": policy[2],
        "stale_reject_atom": policy[3],
        "binding_reject_atom": policy[4],
        "freshness_pass_atom": o["accepted_atom"],
        "freshness_reject_atom": o["rejected_atom"],
    }
    # Keep objective session matching private. In particular an age-only
    # receiver cannot observe a state named 'accepted mismatching'. The local
    # policy status reveals only the decision actually made, not its ground truth.
    local_good = 1 if accepted else 3
    model, local_ci, local = append_monitor(
        model,
        "LOCAL_RESPONSE_DECISION owner=A session=2 step=2",
        [0, 1, 2, 3],
        [(0, local_good, o["good_label"]), (0, 2, o["fail_label"])],
    )
    details = {
        "mode": kind,
        "scope": "Controlled two-step SP2SP response-prefix, not full authentication or original attack reproduction.",
        "receiver": "A",
        "capture_session": 1,
        "target_session": 2,
        "step": 2,
        "source_message": b.L_raw,
        "actual_message": actual.L_raw,
        "expected_message": f.L_raw,
        "actual_challenge": "RND_A#2" if match else "RND_A#1",
        "expected_challenge": "RND_A#2",
        "challenge_matches": match,
        "lifetime": 9,
        "gate": gate,
        "decision_component": ci,
        "good_label": o["good_label"],
        "fail_label": o["fail_label"],
        "policy": (
            "freshness_and_challenge_binding" if kind == "binding" else "freshness_only"
        ),
        "properties": properties,
        "local_decision_component": local_ci,
        "local_decision_properties": {
            "pending_atom": local[0],
            "accept_atom": local[1],
            "stale_reject_atom": local[2],
            "binding_reject_atom": local[3],
        },
        "observation_scope": "Global response-policy and replay-store monitors are excluded from A/B observation maps. A role_status observes only its local decision, not an oracle of the objectively matching session.",
        "unreachable_decision_locations": [
            x for x in [1, 2, 3, 4] if x not in [good_loc, 3]
        ],
        "source_ab_sha256": sha(ab),
        "source_json_sha256": sha(js),
        "source_scenarios_not_compiled": [
            r["name"] for r in source_runs if r["name"].startswith("replay_")
        ],
    }
    metadata["replay_experiment"] = details
    metadata["output_components"] += 2
    # This is A's local response decision. Other profiles are deliberately
    # unchanged. No I or third-agent modal operators are introduced.
    obs["role_status"] = add_observation(obs["role_status"], "A", local_ci)
    (d / "model.nta").write_text(model)
    for profile in ("message", "role_flags", "role_ages", "role_status"):
        (d / (profile + ".obs")).write_text(observer_union(obs[profile]))
    (d / "observer_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    (d / "delivery_outcomes.json").write_text(json.dumps(report, indent=2) + "\n")
    (d / "replay_experiment.json").write_text(json.dumps(details, indent=2) + "\n")
    run([sys.executable, str(NTA_TO_TIS), str(d / "source.nta"), str(d / "source.tis")])
    label = {
        "honest": "Honest response control",
        "weak": "Opaque cross-session replay · freshness only",
        "binding": "Opaque cross-session replay · freshness + binding",
    }[kind]
    default = properties[
        (
            "matched_accept_atom"
            if match
            else "mismatched_accept_atom" if accepted else "binding_reject_atom"
        )
    ]
    record = {
        "id": key,
        "source_protocol": "sp2sp",
        "label": "SP2SP prefix · " + label,
        "ab": prefix.relative_to(HERE).as_posix(),
        "interpretations": interp.relative_to(HERE).as_posix(),
        "source_sha256": {"ab": sha(prefix), "json": sha(interp)},
        "model_sha256": sha(d / "model.nta"),
        "sessions": 2,
        "run": name,
        "steps": 2,
        "scenario_count": 1,
        "timed_lifetimes": "RND_A:9;RND_B:9",
        "timed_variant": True,
        "components": metadata["output_components"],
        "clocks": metadata["output_clocks"],
        "profile_names": ["message", "role_flags", "role_ages", "role_status"],
        "bound": 16,
        "predicate": default,
        "predicate_meaning": "Objective response-policy predicate, not full protocol authentication.",
        "limitations": details["scope"],
        "source_warning": "Controlled response-prefix experiment; opaque replay only. Original SSTIS replacement scenarios remain source-only. Lifetime 9 and session-bound key material are explicit experiment assumptions.",
        "roles": ["A", "B", "I"] if gate else ["A", "B"],
        "derived_scenario": True,
        "replay_experiment": details,
        "outcomes": report["outcomes"],
        "scenario_target": None,
        "observation_audit": {
            **report["observation_audit"],
            "scope": "Existing ownership checks plus A-owned local accept/reject decision only; global challenge-match and intruder-store monitors hidden from A/B. Not full local state or perfect recall.",
        },
        "split_step_audit": verify_split_interleaved(d / "source.nta"),
    }
    if duplicate_edges(model):
        raise ValueError("Duplicate transition keys in replay model")
    # Check replay causality after all refinements: the gate has no outgoing
    # replay action in location 0; capture is the only route to stored state.
    if gate:
        _, blocks, _ = parse_nta(model)
        if {(e.src, e.dst, e.label) for e in blocks[gate["component"]][1]} != {
            (0, 1, capture),
            (1, 1, target_send),
        }:
            raise ValueError("Replay provenance gate changed")
    (d / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    return key, record


def main():
    records = dict(build(x) for x in ("honest", "weak", "binding"))
    (HERE / "replay_catalog.json").write_text(
        json.dumps({"models": records}, indent=2) + "\n"
    )
    for k, r in records.items():
        print(k, r["components"], r["replay_experiment"]["properties"], flush=True)


if __name__ == "__main__":
    main()
