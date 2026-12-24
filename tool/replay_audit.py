"""Independent checks of the controlled, opaque SP2SP replay experiment.
Not a general attacker derivability checker or a protocol-security proof.
"""

from __future__ import annotations
from fractions import Fraction
import hashlib, re
from pathlib import Path
from scenario_tools import parse_nta, valuations, EVENT
from sstis_library.converters.protoc_to_nta_real_delay import parse_protoc
from sstis_library.converters.ab_to_protoc_verified_candidate import parse_ab_file


def verify_compiled(folder: Path, record: dict):
    details = record["replay_experiment"]
    kind = details["mode"]
    text = (folder / "model.nta").read_text()
    _, blocks, _ = parse_nta(text)
    if kind not in ("honest", "weak", "binding"):
        raise ValueError("Unknown controlled replay mode")
    if details["policy"] != (
        "freshness_and_challenge_binding" if kind == "binding" else "freshness_only"
    ):
        raise ValueError("Response policy does not match model mode")
    if (
        details["challenge_matches"] != (kind == "honest")
        or details["expected_challenge"] != "RND_A#2"
        or details["actual_challenge"] != ("RND_A#2" if kind == "honest" else "RND_A#1")
        or details["lifetime"] != 9
    ):
        raise ValueError("Challenge identity or explicit lifetime changed")
    # The controlled prefix is derived from the exact packaged historical source,
    # not from a guessed protocol. The historic replacement runs remain intact.
    source_dir = (
        Path(__file__).resolve().parent / "sstis_library/source_benchmarks/sp2sp"
    )
    ab = next(source_dir.glob("*.ab"))
    js = next(source_dir.glob("*.json"))
    for key, path in [("source_ab_sha256", ab), ("source_json_sha256", js)]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != details[key]:
            raise ValueError("Historical SP2SP source hash changed")
    original = parse_ab_file(str(ab))
    prefix = parse_ab_file(str(folder / "protocol.ab"))
    if [(s.i, s.sender, s.receiver, s.msg_raw) for s in prefix] != [
        (s.i, s.sender, s.receiver, s.msg_raw) for s in original[:2]
    ]:
        raise ValueError("Controlled AB prefix differs from historical source")
    runs = parse_protoc(str(folder / "model.protoc"))
    reference = parse_protoc(str(folder / "reference.protoc"))
    if len(runs) != 2 or any(len(r.steps) != 2 for r in runs):
        raise ValueError("Replay experiment must be a two-session response prefix")
    s1, s2 = runs
    old = reference[1].steps[1]
    source = s1.steps[1]
    target = s2.steps[1]
    if source.sid != 1 or target.sid != 2 or source.step != 2 or target.step != 2:
        raise ValueError("Replay session/step mismatch")
    if (source.L_raw, target.L_raw, old.L_raw) != (
        details["source_message"],
        details["actual_message"],
        details["expected_message"],
    ):
        raise ValueError("Replay messages differ from manifest")
    if s2.steps[0].L_raw != reference[1].steps[0].L_raw or s2.steps[0].resets != [
        "RND_A#2"
    ]:
        raise ValueError("Target challenge is not independently generated")
    if kind == "honest":
        if (
            target.L_term != old.L_term
            or target.sender != "B"
            or details["gate"] is not None
        ):
            raise ValueError("Invalid honest reference")
    else:
        if (
            target.L_term != source.L_term
            or target.L_term == old.L_term
            or target.sender != "I"
            or target.kind != "intruder"
            or target.G
            or target.resets
            or target.uses != [("RND_A#1", details["lifetime"])]
        ):
            raise ValueError("Not an exact opaque copy")
        gate = details["gate"]
        capture = gate["capture_label"]
        send = gate["replay_label"]
        ci = gate["component"]
        actual = {(e.src, e.dst, e.label, e.body.strip()) for e in blocks[ci][1]}
        if actual != {(0, 1, capture, ""), (1, 1, send, "")}:
            raise ValueError("Stored-message gate is not causal")
        tags = {
            (int(l), int(s), int(t), a, b, ph)
            for l, _, s, t, a, b, ph in EVENT.findall(text)
        }
        if (capture, 1, 2, "B", "A", "send") not in tags or (
            send,
            2,
            2,
            "I",
            "A",
            "send",
        ) not in tags:
            raise ValueError("Wrong source/copy event")
        # The replay transition resets only the run-delay and fresh observer
        # clocks. In particular it cannot reset the original nonce-age clocks.
        original_clocks = set(re.findall(r"(?m)^#\s+c\[[^\]]+\] -> (x\d+)\s*$", text))
        for _, es in blocks:
            for e in es:
                if e.label == send and any(
                    original_clocks & set(line.split()[1:])
                    for line in e.body.splitlines()
                    if line.strip().startswith("reset ")
                ):
                    raise ValueError("Replay incorrectly resets original nonce clock")
    ci = details["decision_component"]
    good = details["good_label"]
    bad = details["fail_label"]
    expected = 1 if kind == "honest" else 2 if kind == "weak" else 4
    # Independently inspect actual native execution guards (not just metadata).
    clocks = dict(re.findall(r"(?m)^#\s+c\[([^\]]+)\] -> (x\d+)\s*$", text))
    clock = clocks[details["actual_challenge"]]
    all_edges = [(i, e) for i, (_, es) in enumerate(blocks) for e in es]
    target_edges = {
        (e.src, e.dst, e.label): set(e.body.strip().splitlines())
        for e in blocks[1][1]
        if e.label in (good, bad)
    }
    if (
        set(target_edges) != {(3, 4, good), (3, 5, bad)}
        or target_edges[(3, 4, good)] != {"x1 >= 0", f"{clock} <= 9"}
        or target_edges[(3, 5, bad)] != {"x1 >= 0", f"{clock} > 9"}
    ):
        raise ValueError(
            "Native freshness branches do not use the actual received challenge clock"
        )
    tags = {
        (int(s), int(t), ph): int(l) for l, _, s, t, _, _, ph in EVENT.findall(text)
    }
    for sid in (1, 2):
        c = clocks[f"RND_A#{sid}"]
        resets = [
            (i, e.label)
            for i, e in all_edges
            if any(
                line.startswith("reset ") and c in line.split()[1:]
                for line in e.body.splitlines()
            )
        ]
        if resets != [(sid - 1, tags[(sid, 1, "send")])]:
            raise ValueError(
                "Challenge clock must reset only at its own generation SEND"
            )
    if {(e.src, e.dst, e.label, e.body.strip()) for e in blocks[ci][1]} != {
        (0, expected, good, ""),
        (0, 3, bad, ""),
    }:
        raise ValueError("Response policy monitor mismatch")
    v = valuations(text)
    for loc, field in enumerate(
        (
            "pending_atom",
            "matched_accept_atom",
            "mismatched_accept_atom",
            "stale_reject_atom",
            "binding_reject_atom",
        )
    ):
        if details["properties"][field] != "p" + str(v[(ci, loc)]):
            raise ValueError("Wrong response proposition mapping")
    local = details["local_decision_component"]
    local_good = 3 if kind == "binding" else 1
    if {(e.src, e.dst, e.label, e.body.strip()) for e in blocks[local][1]} != {
        (0, local_good, good, ""),
        (0, 2, bad, ""),
    }:
        raise ValueError("Local response decision monitor mismatch")
    for loc, field in enumerate(
        ("pending_atom", "accept_atom", "stale_reject_atom", "binding_reject_atom")
    ):
        if details["local_decision_properties"][field] != "p" + str(v[(local, loc)]):
            raise ValueError("Wrong local decision proposition mapping")

    def components(mode, agent):
        line = next(
            x
            for x in (folder / (mode + ".obs")).read_text().splitlines()
            if x.startswith(agent + ":")
        )
        return {int(i) for i in line.split(":", 1)[1].split("|", 1)[0].split()}

    for profile in ("message", "role_flags", "role_ages", "role_status"):
        if any(ci in components(profile, a) for a in ("A", "B")):
            raise ValueError("Global challenge-match monitor leaks to honest observer")
        if (local in components(profile, "A")) != (
            profile == "role_status"
        ) or local in components(profile, "B"):
            raise ValueError("Local response decision leaks to wrong observer")
        if details["gate"] and any(
            details["gate"]["component"] in components(profile, a) for a in ("A", "B")
        ):
            raise ValueError("Private intruder store leaks to honest observer")
    return {
        "verified": True,
        "scope": "Checked historical source hashes and prefix, exact message identity, causal stored-message gate, unique challenge generation, native freshness guards, and separation of hidden ground truth from the A-only local decision.",
    }


def audit_events(details, events, rows):
    """After exact-rational root replay, independently check capture and decision."""
    gate = details["gate"]
    capture = None
    injection = None
    decision = None
    if gate:
        capture = next((x for x in events if x["label"] == gate["capture_label"]), None)
        injection = next(
            (x for x in events if x["label"] == gate["replay_label"]), None
        )
        if injection:
            if not capture or capture["depth"] >= injection["depth"]:
                raise ValueError("Replay injection before capture")
            if Fraction(injection["elapsed"]) < Fraction(capture["elapsed"]):
                raise ValueError("Replay injection precedes capture time")
            if details["source_message"] != details["actual_message"]:
                raise ValueError("Copied ciphertext differs from captured term")
            injection["provenance"] = (
                "Exact stored ciphertext from session 1 step 2; no new generation"
            )
    hit = next(
        (
            e
            for e in events
            if e["label"] in (details["good_label"], details["fail_label"])
        ),
        None,
    )
    expected_loc = 0
    if hit:
        if gate and not injection:
            raise ValueError("Replay delivered without injection")
        if hit["term"] != details["actual_challenge"]:
            raise ValueError("Freshness check used wrong challenge age")
        age = Fraction(hit["age"])
        fresh = age <= details["lifetime"]
        if fresh != (hit["label"] == details["good_label"]):
            raise ValueError("Incorrect local freshness result")
        expected_loc = (
            3
            if not fresh
            else (
                1
                if details["challenge_matches"]
                else 2 if details["policy"] == "freshness_only" else 4
            )
        )
        decision = {
            1: "Accepted: matching challenge",
            2: "Accepted: WRONG SESSION challenge",
            3: "Rejected: stale challenge",
            4: "Rejected: wrong session challenge",
        }[expected_loc]
        hit["response_decision"] = decision
        hit["challenge_actual"] = details["actual_challenge"]
        hit["challenge_expected"] = details["expected_challenge"]
    actual = rows[-1]["locations"].get(str(details["decision_component"] + 1))
    if actual != expected_loc:
        raise ValueError("Response policy differs from root decision location")
    local_expected = {0: 0, 1: 1, 2: 1, 3: 2, 4: 3}[expected_loc]
    if (
        rows[-1]["locations"].get(str(details["local_decision_component"] + 1))
        != local_expected
    ):
        raise ValueError("Local decision differs from root local observation")
    return {
        "status": "validated",
        "scope": "Capture-before-injection and copied ciphertext identity, actual challenge age, expected challenge identity and local policy decision independently checked on the root path.",
        "capture": capture,
        "injection": injection,
        "decision": decision,
        "actual_challenge": details["actual_challenge"],
        "expected_challenge": details["expected_challenge"],
        "policy": details["policy"],
    }
