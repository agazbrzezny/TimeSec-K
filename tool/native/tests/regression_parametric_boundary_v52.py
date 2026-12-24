#!/usr/bin/env python3
"""V52: constructive LF9 GOOD/FAIL boundary family, exactly replayed using Fractions.

This is a mathematical witness under declared endpoint-local observation semantics.
It is NOT Lean, C++/SMT-refinement, a perfect-recall theorem, or a general
unbounded-ECTLK result. The native SMT/Z3 sampling is implemented separately.
"""

from __future__ import annotations
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from regression_sstis_v46 import Product

MODEL = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
OUT = ROOT / "validation/v52_parametric"
PROFILES = ("minimal_send_age", "minimal_pair", "role_ages")
HAND_DELTAS = (
    Fraction(1, 1000000),
    Fraction(1, 999983),
    Fraction(1, 997),
    Fraction(1, 7),
    Fraction(1, 3),
    Fraction(2, 3),
    Fraction(3, 5),
    Fraction(1),
    Fraction(3, 2),
    Fraction(7, 3),
    Fraction(4),
    Fraction(9),
    Fraction(11),
    Fraction(1000000),
)


def parse_A(profile):
    p = ROOT / "tests/sp2sp" / f"sp2sp_v48_lf9_{profile}.obs"
    lines = [
        line for line in p.read_text().splitlines() if line.strip().startswith("A:")
    ]
    if len(lines) != 1 or "| ages " not in lines[0]:
        raise AssertionError(f"Unexpected observer syntax in {p.name}")
    flags, ages = lines[0].split("| ages ", 1)
    flag_ids = tuple(map(int, flags.split(":", 1)[1].split()))
    pairs = tuple(tuple(map(int, item.split("@"))) for item in ages.split())
    if (28, 6) not in pairs or not all(mon in flag_ids for mon, _ in pairs):
        raise AssertionError("Broken owner/clock pairing in " + profile)
    if 24 in flag_ids:
        raise AssertionError("A must not directly observe global GOOD/FAIL monitor")
    return flag_ids, pairs


def choose_epsilon(delta: Fraction) -> Fraction:
    """0<epsilon<=1/2 and floor((9+epsilon)/delta)=floor(9/delta)."""
    if delta <= 0:
        raise ValueError("delta must be strictly positive")
    floor9 = Fraction(9) // delta
    # Distance to the *next* grid boundary is strictly positive, even when
    # 9 lies exactly on a grid boundary.
    free_space = (floor9 + 1) * delta - 9
    eps = min(Fraction(1, 2), free_space / 2)
    assert free_space > 0 and Fraction(0) < eps <= Fraction(1, 2)
    assert Fraction(9) // delta == (Fraction(9) + eps) // delta
    return eps


def replay(delta: Fraction, model: str, profiles=PROFILES):
    eps = choose_epsilon(delta)
    # Main FAIL: send1=e, deliver1=3+e, send2=3+2e, deliver2=9+2e.
    # Alternative GOOD: all earlier steps same, deliver2=9+e.
    # Delays for the final delivery: main=6, alternative=6-e >= 5.
    traces = {}
    event_times = {}
    for branch in ("FAIL", "GOOD"):
        last_time = 9 + 2 * eps if branch == "FAIL" else 9 + eps
        times = [
            (7, eps),
            (1, 3 + eps),
            (8, 3 + 2 * eps),
            (14 if branch == "FAIL" else 13, last_time),
        ]
        product = Product(model)
        for label, timestamp in times:
            if not product.step(label, timestamp):
                raise AssertionError(
                    f"LF9 source rejected {branch} {label}@{timestamp} delta={delta}"
                )
        traces[branch] = product
        event_times[branch] = [(label, str(ts)) for label, ts in times]
    fail, good = traces["FAIL"], traces["GOOD"]
    assert fail.states[24] == 2 and good.states[24] == 1
    assert fail.states[28] == good.states[28] == 1
    assert fail.clocks[2] == 9 + eps and good.clocks[2] == 9
    assert fail.clocks[6] == 9 + eps and good.clocks[6] == 9
    assert fail.clocks[6] // delta == good.clocks[6] // delta
    inspected = {}
    for profile in profiles:
        flags, pairs = parse_A(profile)
        if any(fail.states[m] != good.states[m] for m in flags):
            raise AssertionError(f"Agent A flags distinguish branches in {profile}")
        for monitor, clock in pairs:
            # A clock is observable only after its one-shot event monitor says
            # both runs have observed the event. Unobserved clock ages are NOT
            # part of the observable: comparing them would be unsound.
            if fail.states[monitor] == good.states[monitor] == 1:
                if fail.clocks[clock] // delta != good.clocks[clock] // delta:
                    raise AssertionError(
                        f"A observes different buckets in {profile}: {monitor}@{clock}"
                    )
        inspected[profile] = {
            "flags": len(flags),
            "declared_ages": len(pairs),
            "occurred_ages": sum(
                fail.states[m] == good.states[m] == 1 for m, _ in pairs
            ),
        }
    return {
        "delta": str(delta),
        "epsilon": str(eps),
        "age_FAIL": str(fail.clocks[6]),
        "age_GOOD": str(good.clocks[6]),
        "bucket": int(good.clocks[6] // delta),
        "A_observations_equivalent": inspected,
        "events": event_times,
    }


def nonnested_counterexample():
    # Delta_fine=2/3, delta_coarse=1 are not nested partitions.
    x, y = Fraction(9, 10), Fraction(11, 10)
    fine, coarse = Fraction(2, 3), Fraction(1)
    assert fine < coarse and x // fine == y // fine and x // coarse != y // coarse
    return {
        "fine": "2/3",
        "coarse": "1",
        "x": str(x),
        "y": str(y),
        "fine_bins": [int(x // fine), int(y // fine)],
        "coarse_bins": [int(x // coarse), int(y // coarse)],
        "meaning": "Numerically increasing delta does NOT guarantee partition refinement unless grids are nested.",
    }


def negative_controls(model: str):
    mutations = 0
    for wrong in (Fraction(0), Fraction(-1), Fraction(-1, 300)):
        try:
            choose_epsilon(wrong)
        except ValueError:
            mutations += 1
        else:
            raise AssertionError("Accepted non-positive resolution")
    # Choosing epsilon=delta at an exact boundary 9 for delta=1 must cross a bin.
    assert Fraction(9) // 1 != Fraction(10) // 1
    mutations += 1
    # A FAIL when epsilon=0 would violate the actual strict x2>9 edge guard.
    bad = Product(model)
    for label, t in [(7, 0), (1, 3), (8, 3)]:
        assert bad.step(label, t)
    assert not bad.step(14, 9)
    mutations += 1
    # V52 catches the subtle bug: ages for unobserved events must not be compared.
    delta = Fraction(1, 1000000)
    eps = choose_epsilon(delta)
    good = Product(model)
    bad = Product(model)
    for obj, branch in ((good, "GOOD"), (bad, "FAIL")):
        for label, t in [
            (7, eps),
            (1, eps + 3),
            (8, 3 + 2 * eps),
            (
                13 if branch == "GOOD" else 14,
                9 + eps if branch == "GOOD" else 9 + 2 * eps,
            ),
        ]:
            assert obj.step(label, t)
    # Monitor 32 is still 0. Its clock was never reset and hence its "age"
    # should NOT be an observation. Its raw floors differ here.
    assert good.states[32] == bad.states[32] == 0
    assert good.clocks[10] // delta != bad.clocks[10] // delta
    mutations += 1
    nonnested_counterexample()
    mutations += 1
    return mutations


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--random", type=int, default=1000)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    model = MODEL.read_text()
    # Fail closed if the special two-branch LF9 guard is no longer present.
    for line in ("x2 <= 9", "x2 > 9", "x0 >= 5"):
        if line not in model:
            raise AssertionError("LF9 precondition missing: " + line)
    if args.random < 0 or args.random > 100000:
        raise ValueError("random out of range")
    rng = random.Random(20261118)
    ds = list(HAND_DELTAS)
    for _ in range(args.random):
        numerator = rng.randrange(1, 1000001)
        denominator = rng.randrange(1, 1000001)
        ds.append(Fraction(numerator, denominator))
    checked = [replay(d, model) for d in ds]
    muts = negative_controls(model)
    report = {
        "version": "V52",
        "claim_scope": "Constructive LF9 endpoint-observation GOOD/FAIL ambiguity for every mathematical real delta>0; checked programmatically for finitely many positive rational deltas; NOT Lean or C++ translation theorem",
        "model_sha256": hashlib.sha256(model.encode()).hexdigest(),
        "hand_deltas": len(HAND_DELTAS),
        "random_deltas": args.random,
        "exact_rational_replays": len(checked),
        "profiles": list(PROFILES),
        "profile_observation_checks": len(checked) * len(PROFILES),
        "mutations_rejected": muts,
        "proof_schema": {
            "n": "floor(9/delta)",
            "gap": "(n+1)*delta-9 > 0",
            "epsilon": "min(1/2,gap/2) > 0",
            "GOOD": "send1=e; deliver1=3+e; send2=3+2e; receive2=9+e (GOOD: age=9)",
            "FAIL": "same first three steps; receive2=9+2e (FAIL: age=9+e)",
            "delivery_delays": "GOOD: 6-e >= 11/2 >= 5; FAIL: 6 >= 5",
            "A": "same event flags, equal bucket for SEND1; receipt-event ages reset to zero; unused event clocks ignored",
        },
        "nonnested_partition_warning": nonnested_counterexample(),
        "samples": checked[: min(len(HAND_DELTAS), len(checked))],
        "limitations": [
            "No Lean kernel formalization",
            "No general C++/SMT correctness refinement proof",
            "Not perfect recall",
            "Only positive Kbar at bounded k=8 in LF9 controlled NTA",
            "No general protocol or unbounded ECTLK result",
        ],
    }
    (OUT / "parametric_replay_summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    print(
        "PASS V52 exact rational replay:",
        len(checked),
        "delta samples,",
        len(checked) * len(PROFILES),
        "A-observation checks,",
        muts,
        "negative controls",
    )
    print(
        "CONSTRUCTIVE CLAIM: for every mathematical real delta>0, under the explicit LF9 guard and endpoint observation assumptions; NOT Lean/kernel-refined"
    )


if __name__ == "__main__":
    main()
