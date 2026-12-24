"""Deterministic bounded model family: two disjoint checked chains per session.
Not an arbitrary protocol generator. No automatically inferred generation or keys.
"""

import argparse, json


def generate(sessions=1, active=1, policy="shape", deadline=5, age=5):
    if (
        type(sessions) is not int
        or not 1 <= sessions <= 5
        or type(active) is not int
        or not 1 <= active <= min(sessions, 3)
    ):
        raise ValueError("Require 1..5 sessions and 1..min(sessions,3) active sessions")
    if policy not in ("shape", "nonce", "shape_nonce", "nonce_shape"):
        raise ValueError("Unknown receiver policy")
    if any(type(x) is not int or not 0 <= x <= 10000 for x in (deadline, age)):
        raise ValueError("Integer deadline/age in [0,10000] required")
    rules = {
        "shape": ("ciphertext_shape",) * 2,
        "nonce": ("session_nonce",) * 2,
        "shape_nonce": ("ciphertext_shape", "session_nonce"),
        "nonce_shape": ("session_nonce", "ciphertext_shape"),
    }[policy]
    # Each challenge also carries a decoy ciphertext to its originator. The
    # adversary can replay that ciphertext without knowing the decoy plaintext.
    ab = "\n".join(
        [
            "1. A -> B : {N}KB | {X}KA",
            "2. B -> A : {N}KA",
            "3. A -> B : {N}KB",
            "4. B -> A : {M}KA | {Y}KB",
            "5. A -> B : {M}KB",
            "6. B -> A : {M}KA",
        ]
    )
    p = {
        "agents": ["A", "B", "I"],
        "public": ["A", "B", "I", "KA", "KB", "KI"],
        "inverses": {
            k: v
            for a in ("A", "B", "I")
            for k, v in (("K" + a, "K" + a + "-"), ("K" + a + "-", "K" + a))
        },
        "initial": {a: ["K" + a + "-"] for a in ("A", "B", "I")},
        "extra_generation": {},
        "timed_generation": {},
        "target_term": "N#1",
        "delivery_choices": {},
        "receiver_checks": {},
        "receiver_bindings": {},
        "binding_ends": {},
        "receiver_deadlines": {},
        "received_term_max_age": {},
        "receiver_timing_observations": {},
        "observe_receiver_decisions": True,
        "description": "Generated finite protocol family; two disjoint checked binding segments per active session. Decoy ciphertexts are explicitly transmitted.",
    }
    for i in range(1, sessions + 1):
        p["extra_generation"][f"{i}:1"] = [f"N#{i}", f"X#{i}"]
        p["extra_generation"][f"{i}:4"] = [f"M#{i}", f"Y#{i}"]
        if i <= active:
            for j, (step, old, decoy, key) in enumerate(
                ((2, "N", "X", "KA"), (5, "M", "Y", "KB"))
            ):
                slot = f"{i}:{step}"
                p["delivery_choices"][slot] = {
                    "drop": False,
                    "inject": [f"<{key},{decoy}#{i}>"],
                }
                p["receiver_checks"][slot] = rules[j]
                p["receiver_bindings"][slot] = f"{old}#{i}"
                p["binding_ends"][slot] = step + 1
                p["receiver_deadlines"][slot] = deadline
                p["received_term_max_age"][slot] = age
                p["receiver_timing_observations"][slot] = ["deadline", "received_age"]
    return {
        "name": f"Two binding segments / {sessions} sessions / {active} active / {policy}",
        "ab": ab,
        "knowledge_mode": "active",
        "key_policy": p,
        "session_vars": "N;X;M;Y",
        "sessions": sessions,
        "bound": min(100, 16 * sessions),
    }


def configuration():
    return {
        "assignments": {
            "deadline": {"1:2": "d1", "1:5": "d2"},
            "max_age": {"1:2": "f", "1:5": "f"},
        },
        "box": {"d1": 5, "d2": 5, "f": 5},
        "depth": None,
        "depth_mode": "all",
        "goals": {
            "normal_without_wrong": {"normal": "sat", "wrong": "unsat"},
            "both_wrong_possible": {"both": "sat"},
        },
        "max_cells": 5000,
        "max_prefixes": 250000,
        "queries": {
            "normal": "EF(p1)",
            "wrong": "EF(p10)",
            "both": "EF(p11 & p12)",
            "first_only": "EF(p10 & p11 & ~p12)",
        },
        "trace": False,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sessions", type=int, default=1)
    ap.add_argument("--active", type=int, default=1)
    ap.add_argument(
        "--policy",
        choices=["shape", "nonce", "shape_nonce", "nonce_shape"],
        default="shape",
    )
    ap.add_argument("--deadline", type=int, default=5)
    ap.add_argument("--age", type=int, default=5)
    args = ap.parse_args()
    print(json.dumps(generate(**vars(args)), indent=2))
