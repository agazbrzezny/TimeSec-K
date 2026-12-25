#!/usr/bin/env python3
"""Finite two-session SP2SP response prefix with a genuine branch in one NTA.
Explicit abstraction: opaque stored ciphertext, no constructor/decryption attacker;
A may see only event/decision flags, or additionally compare decrypted challenge.
No claim of full SP2SP authentication or historical override reproduction.
"""

from __future__ import annotations
import json, hashlib, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sstis_library.converters.protoc_to_nta_real_delay import parse_protoc
from sstis_library.converters.ab_to_protoc_verified_candidate import parse_ab_file
from sstiis_semantics import verify_split_interleaved
from scenario_tools import duplicate_edges


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(policy):
    if policy not in ("age", "binding"):
        raise ValueError("Unknown policy")
    src = HERE / "source_benchmarks/sp2sp"
    ab = next(src.glob("*.ab"))
    js = next(src.glob("*.json"))
    ref = HERE / "models/sstis_replay_honest/reference.protoc"
    r1, r2 = parse_protoc(str(ref))
    a, b = r1.steps
    c, d = r2.steps
    steps = parse_ab_file(str(ab))
    if [(s.sender, s.receiver, s.msg_raw) for s in steps[:2]] != [
        ("A", "B", "RND_A, ID_A"),
        ("B", "A", "{RND_B, K_B, RND_A}_PuK_A"),
    ]:
        raise ValueError("Unexpected source prefix")
    if (
        b.L_raw.replace("#1", "#2") != d.L_raw
        or b.L_raw == d.L_raw
        or b.uses != [("RND_A#1", 9)]
        or d.uses != [("RND_A#2", 9)]
        or a.resets != ["RND_A#1"]
        or c.resets != ["RND_A#2"]
    ):
        raise ValueError("Reference challenge identity changed")
    key = "sstis_mixed_replay_" + policy
    folder = HERE / "models" / key
    folder.mkdir(parents=True, exist_ok=True)
    blocks = []
    nextp = 0
    events = []
    outcomes = []
    messages = []

    def comp(name, n, edges, comments=()):
        nonlocal nextp
        i = len(blocks)
        p = {k: f"p{nextp+k}" for k in range(n)}
        nextp += n
        s = [f"# Automaton #{i+1} - {name}", *comments, f"automaton #{i+1}"]
        for k in range(n):
            s += [f"location {k}", "end", ""]
        for u, v, l, g in edges:
            s += [f"transition {u} {v} {l}", *g, "end", ""]
        s += [
            "valuation",
            *[f"{k} {p[k][1:]}" for k in p],
            "end",
            f"end #automaton {i+1}",
        ]
        blocks.append("\n".join(s))
        return i, p

    def event(l, sid, step, phase, sender, receiver, term, ci, variant="reference"):
        events.append(
            {
                "labels": [l],
                "sid": sid,
                "step": step,
                "phase": phase,
                "sender": sender,
                "receiver": receiver,
                "execution_component": ci,
                "variant": variant,
                "message": term,
            }
        )

    def tag(l, run, sid, step, sender, receiver, term, phase):
        return f"#     {l} -> {run}:sid={sid},step={step},{sender}->{receiver},kind=controlled,D=0,L={term}, PHASE={phase}"

    # Session 1 is the only source of the opaque replay ciphertext. Capture occurs
    # at its actual response SEND, not before. Session 2 has one mutually exclusive choice.
    e1 = [
        (0, 1, 1, ["reset x0 x2"]),
        (1, 2, 2, ["x0 >= 0"]),
        (2, 3, 3, ["reset x0 x4"]),
        (3, 4, 4, ["x0 >= 0", "x2 <= 9"]),
        (3, 5, 5, ["x0 >= 0", "x2 > 9"]),
    ]
    e2 = [
        (0, 1, 6, ["reset x1 x3"]),
        (1, 2, 7, ["x1 >= 0"]),
        (2, 3, 8, ["reset x1 x5"]),
        (3, 4, 9, ["x1 >= 0", "x3 <= 9"]),
        (3, 5, 10, ["x1 >= 0", "x3 > 9"]),
        (2, 6, 11, ["reset x1"]),
        (6, 7, 12, ["x1 >= 0", "x2 <= 9"]),
        (6, 8, 13, ["x1 >= 0", "x2 > 9"]),
    ]
    tags1 = [
        tag(l, "r1", 1, st, s.sender, s.receiver, s.L_raw, ph)
        for l, st, s, ph in [
            (1, 1, a, "send"),
            (2, 1, a, "deliver"),
            (3, 2, b, "send"),
            (4, 2, b, "deliver"),
        ]
    ]
    tags2 = [
        tag(l, run, 2, st, sender, "B" if st == 1 else "A", term, ph)
        for l, run, st, sender, term, ph in [
            (6, "r2", 1, "A", c.L_raw, "send"),
            (7, "r2", 1, "A", c.L_raw, "deliver"),
            (8, "r2", 2, "B", d.L_raw, "send"),
            (9, "r2", 2, "B", d.L_raw, "deliver"),
            (11, "r3", 2, "I", b.L_raw, "send"),
            (12, "r3", 2, "I", b.L_raw, "deliver"),
        ]
    ]
    comp("execution automaton for r1 (source session)", 6, e1, tags1)
    comp(
        "execution automaton for r2 (exclusive honest or replay response)", 9, e2, tags2
    )
    for l, ci, sid, st, sender, receiver, term, phase, variant in [
        (1, 0, 1, 1, "A", "B", a.L_raw, "send", "reference"),
        (2, 0, 1, 1, "A", "B", a.L_raw, "deliver", "reference"),
        (3, 0, 1, 2, "B", "A", b.L_raw, "send", "reference"),
        (4, 0, 1, 2, "B", "A", b.L_raw, "deliver", "reference"),
        (5, 0, 1, 2, "B", "A", b.L_raw, "deliver", "reference"),
        (6, 1, 2, 1, "A", "B", c.L_raw, "send", "reference"),
        (7, 1, 2, 1, "A", "B", c.L_raw, "deliver", "reference"),
        (8, 1, 2, 2, "B", "A", d.L_raw, "send", "honest"),
        (9, 1, 2, 2, "B", "A", d.L_raw, "deliver", "honest"),
        (10, 1, 2, 2, "B", "A", d.L_raw, "deliver", "honest"),
        (11, 1, 2, 2, "I", "A", b.L_raw, "send", "replay"),
        (12, 1, 2, 2, "I", "A", b.L_raw, "deliver", "replay"),
        (13, 1, 2, 2, "I", "A", b.L_raw, "deliver", "replay"),
    ]:
        event(l, sid, st, phase, sender, receiver, term, ci, variant)
    for good, bad, clock, sid, sender in [
        (4, 5, "x2", 1, "B"),
        (9, 10, "x3", 2, "B"),
        (12, 13, "x2", 2, "I"),
    ]:
        outcomes.append(
            {
                "good_label": good,
                "fail_label": bad,
                "guard": {"clock": clock, "threshold": 9},
                "session": sid,
                "step": 2,
                "sender": sender,
                "receiver": "A",
            }
        )
    # Store, objective policy, A's local decision, A's optional decrypted challenge
    # comparison. Decoded monitor depends only on the actual payload challenge vs
    # A's stored session-2 challenge, not the hidden sender or history label.
    store, _ = comp(
        "REPLAY_STORE (opaque ciphertext from session 1 step 2)",
        2,
        [(0, 1, 3, []), (1, 1, 11, [])],
    )
    objective, p = comp(
        "RESPONSE_POLICY session=2 step=2 (global analysis only)",
        5,
        [
            (0, 1, 9, []),
            (0, 3, 10, []),
            (0, 2 if policy == "age" else 4, 12, []),
            (0, 3, 13, []),
        ],
    )
    local, q = comp(
        "LOCAL_RESPONSE_DECISION owner=A session=2 step=2",
        4,
        [
            (0, 1, 9, []),
            (0, 2, 10, []),
            (0, 1 if policy == "age" else 3, 12, []),
            (0, 2, 13, []),
        ],
    )
    decoded, r = comp(
        "DECODED_CHALLENGE owner=A session=2 step=2",
        3,
        [(0, 1, 9, []), (0, 1, 10, []), (0, 2, 12, []), (0, 2, 13, [])],
    )
    # Local event abstraction: A sees only own send/receive milestones; B sees
    # its actual send (not the intruder's send). No raw term-acquisition automata
    # here: the weaker observation profile explicitly abstracts message identity.
    a1, _ = comp(
        "LOCAL_PROGRESS owner=A session=1",
        3,
        [(0, 1, 1, []), (1, 2, 4, []), (1, 2, 5, [])],
    )
    a2, _ = comp(
        "LOCAL_PROGRESS owner=A session=2",
        3,
        [(0, 1, 6, []), *[(1, 2, l, []) for l in (9, 10, 12, 13)]],
    )
    b1, _ = comp("LOCAL_PROGRESS owner=B session=1", 3, [(0, 1, 2, []), (1, 2, 3, [])])
    b2, _ = comp("LOCAL_PROGRESS owner=B session=2", 3, [(0, 1, 7, []), (1, 2, 8, [])])
    text = (
        "network\n\nclocks 6\n# c[RND_A#1] -> x2\n# c[RND_A#2] -> x3\n# c[RND_B#1] -> x4\n# c[RND_B#2] -> x5\n\n"
        + "\n\n".join(blocks)
        + "\n\nend #network\n"
    )
    if duplicate_edges(text):
        raise ValueError("Unexpected duplicate transitions")
    props = dict(
        zip(
            (
                "pending_atom",
                "matched_accept_atom",
                "mismatched_accept_atom",
                "stale_reject_atom",
                "binding_reject_atom",
            ),
            p.values(),
        )
    )
    localprops = dict(
        zip(
            ("pending_atom", "accept_atom", "stale_reject_atom", "binding_reject_atom"),
            q.values(),
        )
    )
    decodedprops = dict(
        zip(("pending_atom", "matches_atom", "mismatch_atom"), r.values())
    )
    profiles = {
        "mixed_decision": {"A": [a1, a2, local], "B": [b1, b2]},
        "mixed_decoded": {"A": [a1, a2, local, decoded], "B": [b1, b2]},
    }
    for name, m in profiles.items():
        (folder / (name + ".obs")).write_text(
            "# Reduced local endpoint projections; no raw message or origin oracle.\n"
            + "".join(
                f"{a}: " + " ".join(map(str, sorted(v))) + "\n" for a, v in m.items()
            )
            + "G: "
            + " ".join(map(str, sorted(set(m["A"] + m["B"]))))
            + "\n"
        )
    detail = {
        "policy": (
            "freshness_only" if policy == "age" else "freshness_and_challenge_binding"
        ),
        "scope": "One reduced two-session response-prefix NTA with mutually exclusive honest/replay sends; not a full SP2SP model or a general Dolev-Yao intruder.",
        "source_message": b.L_raw,
        "honest_message": d.L_raw,
        "replayed_message": b.L_raw,
        "expected_challenge": "RND_A#2",
        "replay_challenge": "RND_A#1",
        "lifetime": 9,
        "capture_label": 3,
        "replay_send_label": 11,
        "honest_send_label": 8,
        "honest_deliver_labels": [9, 10],
        "replay_deliver_labels": [12, 13],
        "store_component": store,
        "decision_component": objective,
        "local_decision_component": local,
        "decoded_component": decoded,
        "properties": props,
        "local_decision_properties": localprops,
        "decoded_properties": decodedprops,
        "profiles": profiles,
        "source_ab_sha256": sha(ab),
        "source_json_sha256": sha(js),
        "reference_protoc_sha256": sha(ref),
        "assumptions": [
            "Two independently generated symbolic challenges; fixed lifetime 9.",
            "Attacker can copy only the exact opaque response captured at session-1 SEND; no synthesis/decryption or arbitrary scheduling of attacks beyond this branch.",
            "Age-only receiver checks actual received challenge age, not expected challenge identity. The decoded profile assumes A decrypts under its private key, remembers its expected nonce, and can compare values.",
            "Both profiles intentionally abstract full local state, histories, raw messages and time readings.",
        ],
    }
    for name in ("source.nta", "model.nta"):
        (folder / name).write_text(text)
    prefix = folder / "protocol.ab"
    prefix.write_text(
        "# Reference SP2SP prefix; alternatives defined by build_mixed_replay.py.\n"
        + "".join(
            f"{s.i}. {s.sender} -> {s.receiver} : {s.msg_raw}\n" for s in steps[:2]
        )
    )
    interp = folder / "interpretations.json"
    interp.write_text(
        json.dumps(
            {
                "runs": [
                    {
                        "name": "controlled_mixed_" + policy,
                        "overrides": [],
                        "comment": "Dedicated mixed replay builder, not generic import.",
                    }
                ],
                "controlled_experiment": detail,
            },
            indent=2,
        )
        + "\n"
    )
    (folder / "reference.protoc").write_bytes(ref.read_bytes())
    (folder / "mixed_experiment.json").write_text(json.dumps(detail, indent=2) + "\n")
    metadata = {
        "events": events,
        "delivery_outcomes": outcomes,
        "mixed_experiment": detail,
        "output_components": len(blocks),
        "output_clocks": 6,
    }
    (folder / "observer_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    record = {
        "id": key,
        "source_protocol": "sp2sp",
        "label": "SP2SP mixed response prefix - "
        + ("age only" if policy == "age" else "age + challenge binding"),
        "ab": prefix.relative_to(HERE).as_posix(),
        "interpretations": interp.relative_to(HERE).as_posix(),
        "source_sha256": {"ab": sha(prefix), "json": sha(interp)},
        "model_sha256": sha(folder / "model.nta"),
        "sessions": 2,
        "run": "controlled_mixed_" + policy,
        "steps": 2,
        "scenario_count": 1,
        "timed_lifetimes": "RND_A:9;RND_B:9",
        "timed_variant": True,
        "components": len(blocks),
        "clocks": 6,
        "profile_names": list(profiles),
        "bound": 16,
        "predicate": props["matched_accept_atom"],
        "predicate_meaning": "Objective matching challenge acceptance on the response prefix.",
        "limitations": detail["scope"],
        "source_warning": detail["scope"]
        + " Two explicit local observation abstractions; not full agent local states.",
        "roles": ["A", "B", "I"],
        "derived_scenario": True,
        "mixed_experiment": detail,
        "outcomes": [],
        "scenario_target": None,
        "observation_audit": {
            "checked": True,
            "scope": "Local event flags, A-only decision, optional A-only decoded challenge comparison. Global policy and store hidden. No full local-state equivalence claimed.",
        },
        "split_step_audit": verify_split_interleaved(text),
    }
    (folder / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    return key, record


if __name__ == "__main__":
    records = dict(build(p) for p in ("age", "binding"))
    (HERE / "mixed_catalog.json").write_text(
        json.dumps({"models": records}, indent=2) + "\n"
    )
    for key, r in records.items():
        print(
            key,
            r["mixed_experiment"]["properties"],
            r["mixed_experiment"]["local_decision_properties"],
        )
