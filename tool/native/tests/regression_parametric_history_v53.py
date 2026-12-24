#!/usr/bin/env python3
"""Independent Fraction oracle for V53 prefix-index-aligned LF9 histories.

Tests a parametric witness at EVERY half-step (time, action) rather than
comparing only endpoints; this is a finite oracle and a mathematical schema,
not a Lean/SMT source-refinement proof.
"""

from __future__ import annotations
import argparse
from fractions import Fraction
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from regression_parametric_boundary_v52 import choose_epsilon, parse_A, HAND_DELTAS
from regression_sstis_v46 import Product

MODEL = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"


def checkpoints(model, events):
    obj = Product(model)
    snaps = [(tuple(obj.states), tuple(obj.clocks))]
    for label, when in events:
        when = Fraction(when)
        if when < obj.now:
            raise ValueError("Nonmonotonic trace")
        advance = when - obj.now
        # Odd checkpoint = after the native time elapse, before action.
        snaps.append((tuple(obj.states), tuple(x + advance for x in obj.clocks)))
        if not obj.step(label, when):
            raise AssertionError("Model rejects event " + str((label, when)))
        # Even checkpoint = after native discrete step (including clock resets).
        snaps.append((tuple(obj.states), tuple(obj.clocks)))
    assert len(snaps) == 9
    return snaps


def verify(delta, model):
    eps = choose_epsilon(delta)
    common = [(7, eps), (1, 3 + eps), (8, 3 + 2 * eps)]
    failed = checkpoints(model, common + [(14, 9 + 2 * eps)])
    good = checkpoints(model, common + [(13, 9 + eps)])
    assert failed[-1][0][24] == 2 and good[-1][0][24] == 1
    num = 0
    observations = {}
    for profile in ("minimal_send_age", "minimal_pair", "role_ages"):
        flags, ages = parse_A(profile)
        age_checks = 0
        for j, (f, g) in enumerate(zip(failed, good)):
            fs, fc = f
            gs, gc = g
            for i in flags:
                assert fs[i] == gs[i], (delta, profile, j, i)
                num += 1
            for mon, clk in ages:
                if fs[mon] == gs[mon] == 1:
                    assert fc[clk] // delta == gc[clk] // delta, (
                        delta,
                        profile,
                        j,
                        mon,
                        clk,
                        fc[clk],
                        gc[clk],
                    )
                    age_checks += 1
                    num += 1
        observations[profile] = age_checks
    # At the moment before the last action, the event monitor is already set,
    # so this checks the most delicate new non-endpoint observation.
    assert failed[7][1][6] == 9 + eps and good[7][1][6] == 9
    assert failed[7][1][6] // delta == good[7][1][6] // delta
    return num, observations


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--random", type=int, default=1000)
    args = p.parse_args()
    if args.random < 0 or args.random > 100000:
        raise ValueError("random outside 0..100000")
    model = MODEL.read_text()
    for guard in ("x2 <= 9", "x2 > 9", "x0 >= 5"):
        if guard not in model:
            raise AssertionError("Missing LF9 guard " + guard)
    ds = list(HAND_DELTAS)
    rng = random.Random(20261120)
    for _ in range(args.random):
        ds.append(Fraction(rng.randrange(1, 1000001), rng.randrange(1, 1000001)))
    count = 0
    for d in ds:
        x, _ = verify(d, model)
        count += x
    result = {
        "version": "V53",
        "scope": "independent exact-Fraction source NTA half-step aligned-history replay; not a Lean proof / C++ emitter refinement",
        "deltas": len(ds),
        "local_equalities_checked": count,
        "profiles": ["minimal_send_age", "minimal_pair", "role_ages"],
        "half_step_snapshots_per_trace": 9,
        "main_formula": "EF(p62 & Kbar[A](p61))",
        "invalid_cases_are_not_perfect_recall_theorem": True,
    }
    target = ROOT / "validation/v53_aligned_history"
    target.mkdir(exist_ok=True, parents=True)
    (target / "parametric_history_summary.json").write_text(
        json.dumps(result, indent=2)
    )
    print(
        f"PASS V53 rational aligned-history oracle: {len(ds)} deltas, {count} local component/age comparisons over 9 half-step checkpoints",
        flush=True,
    )


if __name__ == "__main__":
    main()
