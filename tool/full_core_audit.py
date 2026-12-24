"""Independent checks of the controlled three-message core, not a cryptographic proof."""

from pathlib import Path
from fractions import Fraction
import hashlib, json
from scenario_tools import parse_nta, valuations


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_compiled(folder, record):
    d = record["full_core_experiment"]
    m = json.loads((folder / "observer_metadata.json").read_text())
    text = (folder / "model.nta").read_text()
    _, blocks, _ = parse_nta(text)
    require(
        m["full_core_experiment"] == d and (folder / "source.nta").read_text() == text,
        "Core source/model metadata mismatch",
    )
    src = Path(__file__).parent / "sstis_library/source_benchmarks/sp2sp"
    require(
        sha(src / "sp2sp.ab") == d["source_ab_sha256"] == sha(folder / "protocol.ab")
        and sha(src / "sp2sp.json") == d["source_json_sha256"]
        and sha(folder / "reference.protoc") == d["reference_protoc_sha256"],
        "Source identity changed",
    )
    require(
        d["policy"] in ("age", "b_binding", "both_binding") and d["lifetime"] == 9,
        "Unexpected policy or lifetime",
    )
    a = d["policy"] == "both_binding"
    b = d["policy"] != "age"
    expected_terms = [
        [
            "RND_A#" + str(i) + "|ID_A",
            f"<_PuK_A,RND_B#{i}|K_B#{i}|RND_A#{i}>",
            f"<_PuK_B,K_A#{i}|RND_B#{i}>",
        ]
        for i in (1, 2)
    ]
    require(
        [d["source_terms"], d["current_terms"]] == expected_terms
        and d["third_replay_term"] == "<_PuK_B,K_A#2|RND_B#1>",
        "Wrong message identity or final challenge",
    )
    require(len(blocks) == 11, "Unexpected core component count")

    def edges(i):
        return {
            (x.src, x.dst, x.label, tuple(x.body.strip().splitlines()))
            for x in blocks[i][1]
        }

    def E(*rows):
        return {(s, t, l, tuple(g)) for s, t, l, *g in rows}

    require(
        edges(0)
        == E(
            (0, 1, 1, "reset x0 x2"),
            (1, 2, 2, "x0 >= 0"),
            (2, 3, 3, "reset x0 x4"),
            (3, 4, 4, "x0 >= 0", "x2 <= 9"),
            (3, 7, 5, "x0 >= 0", "x2 > 9"),
            (4, 5, 6, "reset x0"),
            (5, 6, 7, "x0 >= 0", "x4 <= 9"),
            (5, 8, 8, "x0 >= 0", "x4 > 9"),
        ),
        "Source session sequence or nonce clocks changed",
    )
    expected = E(
        (0, 1, 9, "reset x1 x3"),
        (1, 2, 10, "x1 >= 0"),
        (2, 3, 11, "reset x1 x5"),
        (3, 4, 12, "x1 >= 0", "x3 <= 9"),
        (3, 10, 13, "x1 >= 0", "x3 > 9"),
        (3, 6, 14, "reset x1"),
        (6, 11 if a else 7, 15, "x1 >= 0", "x2 <= 9"),
        (6, 10, 16, "x1 >= 0", "x2 > 9"),
        (4, 5, 17, "reset x1"),
        (5, 12, 18, "x1 >= 0", "x5 <= 9"),
        (5, 13, 19, "x1 >= 0", "x5 > 9"),
    )
    if not a:
        expected |= E(
            (7, 8, 20, "reset x1"),
            (8, 14 if b else 9, 21, "x1 >= 0", "x4 <= 9"),
            (8, 13, 22, "x1 >= 0", "x4 > 9"),
        )
    require(
        edges(1) == expected,
        "Wrong substitution gate, continuation, nonce age or binding policy",
    )
    require(edges(2) == E((0, 1, 3), (1, 1, 14)), "Replay not causally gated")
    require(
        edges(3) == E((0, 1, 12), (0, 3, 13), (0, 4 if a else 2, 15), (0, 3, 16)),
        "A agreement monitor mismatch",
    )
    require(
        edges(4)
        == E((0, 1, 18), (0, 3, 19))
        | (set() if a else E((0, 4 if b else 2, 21), (0, 3, 22))),
        "B agreement monitor mismatch",
    )
    require(
        edges(5) == E((0, 1, 1), (1, 2, 4), (1, 4, 5), (2, 3, 6))
        and edges(6) == E((0, 1, 2), (1, 2, 3), (2, 3, 7), (2, 4, 8)),
        "Source local control mismatch",
    )
    require(
        edges(7)
        == E(
            (0, 1, 9),
            (1, 2, 12),
            (1, 4, 13),
            (1, 5 if a else 2, 15),
            (1, 4, 16),
            (2, 3, 17),
        )
        | (set() if a else E((2, 3, 20))),
        "A local control mismatch",
    )
    require(
        edges(8)
        == E((0, 1, 10), (1, 2, 11), (2, 3, 18), (2, 4, 19))
        | (set() if a else E((2, 5 if b else 3, 21), (2, 4, 22))),
        "B local control mismatch",
    )
    require(
        edges(9) == E((0, 1, 12), (0, 1, 13), (0, 2, 15), (0, 2, 16))
        and edges(10)
        == E((0, 1, 18), (0, 1, 19)) | (set() if a else E((0, 2, 21), (0, 2, 22))),
        "Decoded equality monitor mismatch",
    )
    profiles = {
        "core_decision": {"A": [5, 7], "B": [6, 8]},
        "core_decoded": {"A": [5, 7, 9], "B": [6, 8, 10]},
    }
    require(
        d["profiles"] == profiles
        and d["owner_map"]
        == dict(
            zip(
                map(str, range(11)),
                [
                    "global",
                    "global",
                    "I",
                    "global",
                    "global",
                    "A",
                    "B",
                    "A",
                    "B",
                    "A",
                    "B",
                ],
            )
        ),
        "Local ownership changed",
    )
    for profile, p in profiles.items():
        obs = {
            line.split(":", 1)[0]: set(map(int, line.split(":", 1)[1].split()))
            for line in (folder / (profile + ".obs")).read_text().splitlines()
            if not line.startswith("#") and ":" in line
        }
        require(
            obs == {"A": set(p["A"]), "B": set(p["B"]), "G": set(p["A"] + p["B"])},
            "Observation leak or missing component",
        )
    v = valuations(text)
    mapping = {
        "a_matching": (3, 1),
        "a_wrong": (3, 2),
        "a_stale": (3, 3),
        "a_binding_reject": (3, 4),
        "both_matching": (4, 1),
        "both_wrong": (4, 2),
        "b_stale": (4, 3),
        "b_binding_reject": (4, 4),
        "a_final_sent": (7, 3),
        "b_local_accept": (8, 3),
    }
    require(
        d["properties"] == {k: "p" + str(v[x]) for k, x in mapping.items()},
        "Property mapping changed",
    )
    ev = {e["labels"][0]: e for e in m["events"]}
    require(set(ev) == set(range(1, 20 if a else 23)), "Event metadata incomplete")
    groups = [
        ((1, 2), expected_terms[0][0]),
        ((3, 4, 5, 14, 15, 16), expected_terms[0][1]),
        ((6, 7, 8), expected_terms[0][2]),
        ((9, 10), expected_terms[1][0]),
        ((11, 12, 13), expected_terms[1][1]),
        ((17, 18, 19), expected_terms[1][2]),
    ]
    if not a:
        groups.append(((20, 21, 22), d["third_replay_term"]))
    require(
        all(ev[l]["message"] == t for labs, t in groups for l in labs),
        "Event message metadata changed",
    )
    ages = {
        (4, 5, "x2", 9),
        (7, 8, "x4", 9),
        (12, 13, "x3", 9),
        (15, 16, "x2", 9),
        (18, 19, "x5", 9),
    }
    if not a:
        ages.add((21, 22, "x4", 9))
    require(
        {
            (
                o["good_label"],
                o["fail_label"],
                o["guard"]["clock"],
                o["guard"]["threshold"],
            )
            for o in m["delivery_outcomes"]
        }
        == ages,
        "Age metadata changed",
    )
    return True


def audit_events(d, events, rows):
    by = {e["label"]: e for e in events}
    require(len(by) == len(events), "Repeated protocol label")
    if 14 in by:
        require(
            3 in by
            and 11 in by
            and by[3]["depth"] < by[14]["depth"]
            and by[11]["depth"] < by[14]["depth"],
            "Replay before capture or current send",
        )
        require(
            by[3]["message"] == by[14]["message"] == d["source_terms"][1],
            "Copied ciphertext changed",
        )
        require(
            not any(l in by for l in (12, 13, 17, 18, 19)),
            "Both honest and replay branches",
        )
    if 20 in by:
        require(
            15 in by
            and d["policy"] != "both_binding"
            and by[15]["depth"] < by[20]["depth"]
            and by[20]["message"] == d["third_replay_term"],
            "Final response did not use received old challenge",
        )
    for l, clock, fresh in [
        (12, "RND_A#2", True),
        (13, "RND_A#2", False),
        (15, "RND_A#1", True),
        (16, "RND_A#1", False),
        (18, "RND_B#2", True),
        (19, "RND_B#2", False),
        (21, "RND_B#1", True),
        (22, "RND_B#1", False),
    ]:
        if l in by:
            require(
                by[l]["term"] == clock and (Fraction(by[l]["age"]) <= 9) == fresh,
                "Wrong nonce clock or freshness",
            )
    a = (
        1
        if 12 in by
        else (
            (4 if d["policy"] == "both_binding" else 2)
            if 15 in by
            else 3 if 13 in by or 16 in by else 0
        )
    )
    b = (
        1
        if 18 in by
        else (
            (2 if d["policy"] == "age" else 4)
            if 21 in by
            else 3 if 19 in by or 22 in by else 0
        )
    )
    end = rows[-1]["locations"]
    require(end["4"] == a and end["5"] == b, "Final agreement monitor mismatch")
    require(not b or a in (1, 2), "Final decision without A acceptance")
    for labs, loc, meanings in [
        (
            (12, 13, 15, 16),
            a,
            {
                1: "Matching challenge accepted by A",
                2: "Wrong-session challenge accepted by A",
                3: "Stale response rejected by A",
                4: "Mismatching challenge rejected by A",
            },
        ),
        (
            (18, 19, 21, 22),
            b,
            {
                1: "Matching challenges accepted by both",
                2: "Wrong-session challenges accepted by both",
                3: "Stale final response rejected by B",
                4: "Mismatching challenge rejected by B",
            },
        ),
    ]:
        for l in labs:
            if l in by:
                by[l]["response_decision"] = meanings[loc]
    return {
        "status": "validated",
        "scope": "Core root path: causal copy, current send, continuation with decoded nonce, exact ages and terminal agreement monitors. No modal proof.",
        "branch": "replay" if 14 in by else "honest" if 11 in by else "pending",
        "A_outcome": a,
        "B_outcome": b,
        "decision": {
            0: "Pending",
            1: "A accepted matching challenge",
            2: "A accepted mismatching challenge",
            3: "A rejected stale response",
            4: "A rejected mismatching challenge",
        }[a],
        "actual_challenge": (
            "RND_A#1" if 14 in by else "RND_A#2" if 12 in by or 13 in by else None
        ),
        "expected_challenge": "RND_A#2",
        "capture": by.get(3),
        "injection": by.get(14),
    }
