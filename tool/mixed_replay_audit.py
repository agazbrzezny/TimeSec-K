"""Fail-closed structural and trace checks for the two-branch response prefix.
Independent of the builder: checks the specified NTA edge relation, guards,
observations and concrete source term identities. Not a general proof.
"""

from pathlib import Path
from fractions import Fraction
import hashlib, json
from scenario_tools import parse_nta, valuations
from sstis_library.converters.protoc_to_nta_real_delay import parse_protoc


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_compiled(folder, record):
    d = record["mixed_experiment"]
    meta = json.loads((folder / "observer_metadata.json").read_text())
    text = (folder / "model.nta").read_text()
    _, blocks, _ = parse_nta(text)
    require(
        meta["mixed_experiment"] == d and (folder / "source.nta").read_text() == text,
        "Mixed source/model/metadata mismatch",
    )
    src = Path(__file__).parent / "sstis_library/source_benchmarks/sp2sp"
    ref = folder / "reference.protoc"
    require(
        sha(next(src.glob("*.ab"))) == d["source_ab_sha256"]
        and sha(next(src.glob("*.json"))) == d["source_json_sha256"]
        and sha(ref) == d["reference_protoc_sha256"],
        "Source identity changed",
    )
    s, t = parse_protoc(str(ref))
    old = s.steps[1]
    new = t.steps[1]
    require(
        old.L_raw == d["source_message"] == d["replayed_message"]
        and new.L_raw == d["honest_message"]
        and old.L_term != new.L_term
        and old.L_raw.replace("#1", "#2") == new.L_raw,
        "Ciphertext identity changed",
    )
    require(
        d["lifetime"] == 9
        and d["expected_challenge"] == "RND_A#2"
        and d["replay_challenge"] == "RND_A#1"
        and d["policy"] in ("freshness_only", "freshness_and_challenge_binding"),
        "Unexpected challenge or policy",
    )
    age = d["policy"] == "freshness_only"

    def edges(i):
        return {
            (e.src, e.dst, e.label, tuple(e.body.strip().splitlines()))
            for e in blocks[i][1]
        }

    def E(*rows):
        return {(a, b, l, tuple(g)) for a, b, l, *g in rows}

    require(len(blocks) == 10, "Unexpected mixed component count")
    require(
        edges(0)
        == E(
            (0, 1, 1, "reset x0 x2"),
            (1, 2, 2, "x0 >= 0"),
            (2, 3, 3, "reset x0 x4"),
            (3, 4, 4, "x0 >= 0", "x2 <= 9"),
            (3, 5, 5, "x0 >= 0", "x2 > 9"),
        ),
        "Source session guards/generation changed",
    )
    require(
        edges(1)
        == E(
            (0, 1, 6, "reset x1 x3"),
            (1, 2, 7, "x1 >= 0"),
            (2, 3, 8, "reset x1 x5"),
            (3, 4, 9, "x1 >= 0", "x3 <= 9"),
            (3, 5, 10, "x1 >= 0", "x3 > 9"),
            (2, 6, 11, "reset x1"),
            (6, 7, 12, "x1 >= 0", "x2 <= 9"),
            (6, 8, 13, "x1 >= 0", "x2 > 9"),
        ),
        "Wrong exclusive branch, clock or reset",
    )
    require(
        d["store_component"] == 2
        and d["decision_component"] == 3
        and d["local_decision_component"] == 4
        and d["decoded_component"] == 5,
        "Incorrect monitor mapping",
    )
    require(edges(2) == E((0, 1, 3), (1, 1, 11)), "Replay not causally gated")
    require(
        edges(3) == E((0, 1, 9), (0, 3, 10), (0, 2 if age else 4, 12), (0, 3, 13)),
        "Global policy inconsistent",
    )
    require(
        edges(4) == E((0, 1, 9), (0, 2, 10), (0, 1 if age else 3, 12), (0, 2, 13)),
        "Local decision inconsistent",
    )
    require(
        edges(5) == E((0, 1, 9), (0, 1, 10), (0, 2, 12), (0, 2, 13)),
        "Decoded challenge comparison inconsistent",
    )
    require(
        edges(6) == E((0, 1, 1), (1, 2, 4), (1, 2, 5))
        and edges(7) == E((0, 1, 6), *[(1, 2, l) for l in (9, 10, 12, 13)])
        and edges(8) == E((0, 1, 2), (1, 2, 3))
        and edges(9) == E((0, 1, 7), (1, 2, 8)),
        "Local progress leaks or changes events",
    )
    expected = {
        "mixed_decision": {"A": [6, 7, 4], "B": [8, 9]},
        "mixed_decoded": {"A": [6, 7, 4, 5], "B": [8, 9]},
    }
    require(d["profiles"] == expected, "Observation declaration changed")
    for profile, m in expected.items():
        obs = {
            line.split(":", 1)[0]: set(map(int, line.split(":", 1)[1].split()))
            for line in (folder / (profile + ".obs")).read_text().splitlines()
            if not line.startswith("#") and ":" in line
        }
        require(
            obs == {"A": set(m["A"]), "B": set(m["B"]), "G": set(m["A"] + m["B"])},
            "Observation leak or missing component",
        )
    v = valuations(text)
    for c, fields in [
        (3, d["properties"]),
        (4, d["local_decision_properties"]),
        (5, d["decoded_properties"]),
    ]:
        require(
            list(fields.values()) == ["p" + str(v[c, i]) for i in range(len(fields))],
            "Proposition map inconsistent",
        )
    ev = {e["labels"][0]: e for e in meta["events"]}
    require(
        set(ev) == set(range(1, 14))
        and all(ev[l]["message"] == old.L_raw for l in (3, 4, 5, 11, 12, 13))
        and all(ev[l]["message"] == new.L_raw for l in (8, 9, 10)),
        "Event message metadata changed",
    )
    require(
        {
            (
                o["good_label"],
                o["fail_label"],
                o["guard"]["clock"],
                o["guard"]["threshold"],
            )
            for o in meta["delivery_outcomes"]
        }
        == {(4, 5, "x2", 9), (9, 10, "x3", 9), (12, 13, "x2", 9)},
        "Age metadata differs from NTA",
    )
    return True


def audit_events(d, events, rows):
    by = {e["label"]: e for e in events}
    honest = 8 in by
    replay = 11 in by
    require(not (honest and replay), "Both exclusive response sends occurred")
    if replay:
        require(
            3 in by
            and by[3]["depth"] < by[11]["depth"]
            and Fraction(by[3]["elapsed"]) <= Fraction(by[11]["elapsed"]),
            "Replay before capture",
        )
        require(
            by[3]["message"] == by[11]["message"] == d["source_message"],
            "Copied ciphertext changed",
        )
    choices = [l for l in (9, 10, 12, 13) if l in by]
    require(len(choices) <= 1, "Multiple response decisions")
    loc = 0
    local = 0
    decoded = 0
    decision = None
    if choices:
        lab = choices[0]
        hit = by[lab]
        is_replay = lab in (12, 13)
        fresh = lab in (9, 12)
        require(
            (replay if is_replay else honest)
            and hit["term"] == ("RND_A#1" if is_replay else "RND_A#2")
            and (Fraction(hit["age"]) <= 9) == fresh,
            "Wrong response identity or age",
        )
        decoded = 2 if is_replay else 1
        loc = (
            3
            if not fresh
            else (2 if d["policy"] == "freshness_only" else 4) if is_replay else 1
        )
        local = {1: 1, 2: 1, 3: 2, 4: 3}[loc]
        decision = {
            1: "Accepted matching challenge",
            2: "Accepted wrong-session challenge",
            3: "Rejected stale challenge",
            4: "Rejected by challenge binding",
        }[loc]
        hit["response_decision"] = decision
        hit["challenge_actual"] = hit["term"]
        hit["challenge_expected"] = "RND_A#2"
    end = rows[-1]["locations"]
    require(
        all(
            end[str(c + 1)] == l
            for c, l in [
                (d["decision_component"], loc),
                (d["local_decision_component"], local),
                (d["decoded_component"], decoded),
            ]
        ),
        "Final monitor mismatch",
    )
    return {
        "status": "validated",
        "scope": "One mixed NTA root path: exclusive branch, causal opaque copy, age clock and local/global decision consistency. Modal alternatives not checked.",
        "branch": "replay" if replay else "honest" if honest else "pending",
        "capture": by.get(3),
        "injection": by.get(11),
        "decision": decision,
        "actual_challenge": "RND_A#1" if replay else "RND_A#2" if honest else None,
        "expected_challenge": "RND_A#2",
    }
