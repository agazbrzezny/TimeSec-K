#!/usr/bin/env python3
"""Controlled two-session model of all three SSTIS SP2SP core messages.
The network can replace the second-session response by an exact stored copy.
No general symbolic intruder or MAC/signature semantics is inferred from AB.
"""

from pathlib import Path
import hashlib, json, re, sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sstis_library.converters.protoc_to_nta_real_delay import parse_protoc
from sstis_library.converters.ab_to_protoc_verified_candidate import parse_ab_file
from sstiis_semantics import verify_split_interleaved


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(policy):
    if policy not in ("age", "b_binding", "both_binding"):
        raise ValueError("Unknown policy")
    bind_a = policy == "both_binding"
    bind_b = policy != "age"
    src = HERE / "source_benchmarks/sp2sp"
    ab = src / "sp2sp.ab"
    js = src / "sp2sp.json"
    steps = parse_ab_file(str(ab))
    assert [(s.sender, s.receiver, s.msg_raw) for s in steps] == [
        ("A", "B", "RND_A, ID_A"),
        ("B", "A", "{RND_B, K_B, RND_A}_PuK_A"),
        ("A", "B", "{K_A, RND_B}_PuK_B"),
    ]
    ref = HERE / "models/sstis_timing_control/model.protoc"
    r1, r2 = parse_protoc(str(ref))
    assert len(r1.steps) == len(r2.steps) == 3

    # Source model does not mark key material as session-specific in this export;
    # explicitly distinguish it here. This is a declared experimental refinement.
    def terms(run, sid):
        return [
            re.sub(r"\b(K_A|K_B)(?!#)", lambda m: m[1] + "#" + str(sid), s.L_raw)
            for s in run.steps
        ]

    old, new = terms(r1, 1), terms(r2, 2)
    third_replay = new[2].replace("RND_B#2", "RND_B#1")
    assert old[1].replace("#1", "#2") == new[1] and third_replay != new[2]
    key = "sstis_full_core_" + policy
    folder = HERE / "models" / key
    folder.mkdir(parents=True, exist_ok=True)
    blocks = []
    nextp = 0
    events = []
    outcomes = []
    descriptions = {}
    ownership = {}

    def comp(name, n, edges, comments=(), owner=None, locdesc=None):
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
        ownership[str(i)] = owner or "global"
        for k, atom in p.items():
            descriptions[atom] = locdesc[k] if locdesc else f"{name}: location {k}"
        return i, p

    def e(u, v, l, *g):
        return (u, v, l, list(g))

    def tag(l, run, sid, st, sender, receiver, term, ph):
        return f"#     {l} -> {run}:sid={sid},step={st},{sender}->{receiver},kind=controlled,D=0,L={term}, PHASE={ph}"

    def record(
        ci,
        sid,
        st,
        send,
        deliver,
        fail,
        sender,
        receiver,
        term,
        variant,
        clock=None,
        run="r1",
    ):
        for l, phase in [(send, "send"), (deliver, "deliver")] + (
            [(fail, "deliver")] if fail else []
        ):
            events.append(
                {
                    "labels": [l],
                    "sid": sid,
                    "step": st,
                    "phase": phase,
                    "sender": sender,
                    "receiver": receiver,
                    "execution_component": ci,
                    "variant": variant,
                    "message": term,
                }
            )
        if fail:
            outcomes.append(
                {
                    "good_label": deliver,
                    "fail_label": fail,
                    "guard": {"clock": clock, "threshold": 9},
                    "session": sid,
                    "step": st,
                    "sender": sender,
                    "receiver": receiver,
                }
            )
        return [
            tag(send, run, sid, st, sender, receiver, term, "send"),
            tag(deliver, run, sid, st, sender, receiver, term, "deliver"),
        ]

    # Session 1 follows all three messages; stale delivery terminates its run.
    tags = []
    tags += record(0, 1, 1, 1, 2, None, "A", "B", old[0], "reference", run="r1")
    tags += record(0, 1, 2, 3, 4, 5, "B", "A", old[1], "reference", "x2", "r1")
    tags += record(0, 1, 3, 6, 7, 8, "A", "B", old[2], "reference", "x4", "r1")
    comp(
        "execution automaton for r1 (source session)",
        9,
        [
            e(0, 1, 1, "reset x0 x2"),
            e(1, 2, 2, "x0 >= 0"),
            e(2, 3, 3, "reset x0 x4"),
            e(3, 4, 4, "x0 >= 0", "x2 <= 9"),
            e(3, 7, 5, "x0 >= 0", "x2 > 9"),
            e(4, 5, 6, "reset x0"),
            e(5, 6, 7, "x0 >= 0", "x4 <= 9"),
            e(5, 8, 8, "x0 >= 0", "x4 > 9"),
        ],
        tags,
        locdesc=[
            "Session 1: initial",
            "Session 1: challenge in transit",
            "Session 1: challenge delivered",
            "Session 1: response in transit",
            "Session 1: response accepted",
            "Session 1: final response in transit",
            "Session 1: completed",
            "Session 1: A rejected stale response",
            "Session 1: B rejected stale final response",
        ],
    )
    # Current B really sends before the network either delivers it or substitutes
    # the stored old response. The attacker has no other behavior.
    tags = []
    tags += record(1, 2, 1, 9, 10, None, "A", "B", new[0], "reference", run="r2")
    tags += record(1, 2, 2, 11, 12, 13, "B", "A", new[1], "honest", "x3", "r2")
    tags += record(1, 2, 2, 14, 15, 16, "I", "A", old[1], "replay", "x2", "r3")
    tags += record(1, 2, 3, 17, 18, 19, "A", "B", new[2], "honest", "x5", "r2")
    tags += record(
        1, 2, 3, 20, 21, 22, "A", "B", third_replay, "replay_continuation", "x4", "r3"
    )
    edges = [
        e(0, 1, 9, "reset x1 x3"),
        e(1, 2, 10, "x1 >= 0"),
        e(2, 3, 11, "reset x1 x5"),
        e(3, 4, 12, "x1 >= 0", "x3 <= 9"),
        e(3, 10, 13, "x1 >= 0", "x3 > 9"),
        e(3, 6, 14, "reset x1"),
        e(6, 11 if bind_a else 7, 15, "x1 >= 0", "x2 <= 9"),
        e(6, 10, 16, "x1 >= 0", "x2 > 9"),
        e(4, 5, 17, "reset x1"),
        e(5, 12, 18, "x1 >= 0", "x5 <= 9"),
        e(5, 13, 19, "x1 >= 0", "x5 > 9"),
    ]
    # Binding at A prevents continuation on the mismatched branch. Keep the
    # third-step alternative out of that model (including its source tags).
    if not bind_a:
        edges += [
            e(7, 8, 20, "reset x1"),
            e(8, 14 if bind_b else 9, 21, "x1 >= 0", "x4 <= 9"),
            e(8, 13, 22, "x1 >= 0", "x4 > 9"),
        ]
    else:
        events[:] = [x for x in events if x["labels"][0] not in (20, 21, 22)]
        outcomes[:] = [x for x in outcomes if x["good_label"] != 21]
        tags = [t for t in tags if not t.startswith(("#     20 ->", "#     21 ->"))]
    locs = [
        "Session 2: initial",
        "Session 2: challenge in transit",
        "Session 2: challenge delivered",
        "Session 2: current B response in transit",
        "Session 2: current response accepted by A",
        "Session 2: matching final response in transit",
        "Session 2: old response substituted, in transit",
        "Session 2: replay accepted by A",
        "Session 2: final response carries old B challenge",
        "Session 2: both accepted, challenges mismatched",
        "Session 2: A rejected stale response",
        "Session 2: A rejected mismatching challenge",
        "Session 2: both accepted, matching challenges",
        "Session 2: B rejected stale final response",
        "Session 2: B rejected mismatching challenge",
    ]
    comp(
        "execution automaton for r2 (three-message alternatives)",
        15,
        edges,
        tags,
        locdesc=locs,
    )
    active = {x["labels"][0] for x in events}

    def filt(rows):
        return [e(*r) for r in rows if r[2] in active]

    store, _ = comp(
        "Opaque response store (global hidden intruder)",
        2,
        filt([(0, 1, 3), (1, 1, 14)]),
        owner="I",
    )
    aobj, ap = comp(
        "Global A challenge agreement",
        5,
        filt([(0, 1, 12), (0, 3, 13), (0, 4 if bind_a else 2, 15), (0, 3, 16)]),
        locdesc=[
            "A decision pending",
            "A accepted matching challenge",
            "A accepted wrong-session challenge",
            "A rejected stale challenge",
            "A rejected mismatching challenge",
        ],
    )
    bobj, bp = comp(
        "Global B challenge agreement / core outcome",
        5,
        filt([(0, 1, 18), (0, 3, 19), (0, 4 if bind_b else 2, 21), (0, 3, 22)]),
        locdesc=[
            "B final decision pending",
            "Both accepted with matching session challenges",
            "Both accepted despite wrong-session challenges",
            "B rejected stale challenge",
            "B rejected mismatching challenge",
        ],
    )

    def local(sid, role, rows, labels):
        return comp(
            f"Local control and decision owner={role} session={sid}",
            len(labels),
            filt(rows),
            owner=role,
            locdesc=[f"{role}, session {sid}: {s}" for s in labels],
        )

    a1, _ = local(
        1,
        "A",
        [(0, 1, 1), (1, 2, 4), (1, 4, 5), (2, 3, 6)],
        [
            "initial",
            "challenge sent",
            "response accepted",
            "final response sent",
            "response rejected",
        ],
    )
    b1, _ = local(
        1,
        "B",
        [(0, 1, 2), (1, 2, 3), (2, 3, 7), (2, 4, 8)],
        [
            "initial",
            "challenge received",
            "response sent",
            "final response accepted",
            "final response rejected",
        ],
    )
    a2, al = local(
        2,
        "A",
        [
            (0, 1, 9),
            (1, 2, 12),
            (1, 4, 13),
            (1, 5 if bind_a else 2, 15),
            (1, 4, 16),
            (2, 3, 17),
            (2, 3, 20),
        ],
        [
            "initial",
            "challenge sent",
            "response accepted",
            "final response sent",
            "stale response rejected",
            "binding rejection",
        ],
    )
    b2, bl = local(
        2,
        "B",
        [
            (0, 1, 10),
            (1, 2, 11),
            (2, 3, 18),
            (2, 4, 19),
            (2, 5 if bind_b else 3, 21),
            (2, 4, 22),
        ],
        [
            "initial",
            "challenge received",
            "current response sent",
            "final response accepted",
            "stale final response rejected",
            "binding rejection",
        ],
    )
    ac, acp = comp(
        "Local decoded A challenge comparison owner=A session=2",
        3,
        filt([(0, 1, 12), (0, 1, 13), (0, 2, 15), (0, 2, 16)]),
        owner="A",
        locdesc=[
            "A has not compared response",
            "A decoded its own challenge",
            "A decoded a different challenge",
        ],
    )
    bc, bcp = comp(
        "Local decoded B challenge comparison owner=B session=2",
        3,
        filt([(0, 1, 18), (0, 1, 19), (0, 2, 21), (0, 2, 22)]),
        owner="B",
        locdesc=[
            "B has not compared final response",
            "B decoded its own challenge",
            "B decoded a different challenge",
        ],
    )
    profiles = {
        "core_decision": {"A": [a1, a2], "B": [b1, b2]},
        "core_decoded": {"A": [a1, a2, ac], "B": [b1, b2, bc]},
    }
    for name, m in profiles.items():
        (folder / (name + ".obs")).write_text(
            "# Declared local control and decision components; no global oracle.\n"
            + "".join(
                f"{a}: " + " ".join(map(str, sorted(v))) + "\n" for a, v in m.items()
            )
            + "G: "
            + " ".join(map(str, sorted(set(m["A"] + m["B"]))))
            + "\n"
        )
    text = (
        "network\n\nclocks 6\n# c[RND_A#1] -> x2\n# c[RND_A#2] -> x3\n# c[RND_B#1] -> x4\n# c[RND_B#2] -> x5\n\n"
        + "\n\n".join(blocks)
        + "\n\nend #network\n"
    )
    props = {
        "a_matching": ap[1],
        "a_wrong": ap[2],
        "a_stale": ap[3],
        "a_binding_reject": ap[4],
        "both_matching": bp[1],
        "both_wrong": bp[2],
        "b_stale": bp[3],
        "b_binding_reject": bp[4],
        "a_final_sent": al[3],
        "b_local_accept": bl[3],
    }
    detail = {
        "policy": policy,
        "scope": "Three-message SP2SP timing-sensitive core in two sessions; controlled response substitution; no general Dolev-Yao intruder, MAC formalization, key secrecy or full six-state protocol.",
        "lifetime": 9,
        "source_ab_sha256": sha(ab),
        "source_json_sha256": sha(js),
        "reference_protoc_sha256": sha(ref),
        "source_terms": old,
        "current_terms": new,
        "third_replay_term": third_replay,
        "capture_label": 3,
        "injection_label": 14,
        "profiles": profiles,
        "owner_map": ownership,
        "properties": props,
        "descriptions": descriptions,
        "assumptions": [
            "Fixed distinct symbolic nonce identities and session-indexed key material.",
            "B sends its current response before network substitution. Only the exact old response can be replayed.",
            "A responds to the actually decoded RND_B; age-only checks use the received nonce age, not expected identity.",
            "A/B control and decision projections include own events in both sessions; decoded profile adds local equality result. No full local message algebra or perfect recall.",
        ],
    }
    for name in ("source.nta", "model.nta"):
        (folder / name).write_text(text)
    (folder / "protocol.ab").write_bytes(ab.read_bytes())
    (folder / "reference.protoc").write_bytes(ref.read_bytes())
    interp = folder / "interpretations.json"
    interp.write_text(
        json.dumps(
            {
                "runs": [
                    {
                        "name": "controlled_core_" + policy,
                        "overrides": [],
                        "comment": "Dedicated full core builder; not generic import.",
                    }
                ],
                "controlled_experiment": detail,
            },
            indent=2,
        )
        + "\n"
    )
    meta = {
        "events": events,
        "delivery_outcomes": outcomes,
        "full_core_experiment": detail,
        "output_components": len(blocks),
        "output_clocks": 6,
    }
    (folder / "observer_metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
    row = {
        "id": key,
        "source_protocol": "sp2sp",
        "label": "SP2SP three-message core - "
        + {
            "age": "age only",
            "b_binding": "B checks binding",
            "both_binding": "A and B check binding",
        }[policy],
        "ab": (folder / "protocol.ab").relative_to(HERE).as_posix(),
        "interpretations": interp.relative_to(HERE).as_posix(),
        "source_sha256": {"ab": sha(folder / "protocol.ab"), "json": sha(interp)},
        "model_sha256": sha(folder / "model.nta"),
        "sessions": 2,
        "run": "controlled_core_" + policy,
        "steps": 3,
        "scenario_count": 1,
        "timed_lifetimes": "RND_A:9;RND_B:9",
        "timed_variant": True,
        "components": len(blocks),
        "clocks": 6,
        "profile_names": list(profiles),
        "bound": 20,
        "predicate": props["both_matching"],
        "predicate_meaning": "Both accept with matching session challenges in this controlled core.",
        "limitations": detail["scope"],
        "source_warning": detail["scope"],
        "roles": ["A", "B", "I"],
        "derived_scenario": True,
        "full_core_experiment": detail,
        "outcomes": [],
        "scenario_target": None,
        "observation_audit": {
            "checked": True,
            "scope": "Explicit owner map: A/B control and decision components plus optional decoded equality registers; global execution, agreement and intruder store hidden. Declared abstraction, not full original TIS local state.",
        },
        "split_step_audit": verify_split_interleaved(text),
    }
    (folder / "record.json").write_text(json.dumps(row, indent=2) + "\n")
    return key, row


if __name__ == "__main__":
    records = dict(build(p) for p in ("age", "b_binding", "both_binding"))
    (HERE / "full_core_catalog.json").write_text(
        json.dumps({"models": records}, indent=2) + "\n"
    )
    for key, r in records.items():
        print(key, r["full_core_experiment"]["properties"])
