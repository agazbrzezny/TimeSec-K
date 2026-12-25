"""Exact liveness projection, reactivation and differential regressions."""

import random, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_clock_zones import (
    ZERO,
    Move,
    delay_positive,
    constrain,
    guard_constraints,
    reset,
    Model,
)
from kp_live_clocks import local_liveness, project, successor, LiveClockExploration
from kp_zone_antichain import AntichainExploration

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_live_clocks import verify_projected_cover
from reproduce_kp_three_sessions import compile_case
from reproduce_kp_clock_zones import compare_paths


class LiveClocks(unittest.TestCase):
    def test_read_before_reset_and_reactivation(self):
        class M:
            out = {(0, 0): {1: (1, (), (0,))}, (0, 1): {2: (2, ((0, ">", 1),), (0,))}}

        live = local_liveness(M())
        self.assertEqual(live[0, 0], frozenset())
        self.assertEqual(live[0, 1], frozenset({0}))
        self.assertEqual(live[0, 2], frozenset())
        start = ((ZERO,) * 2,) * 2
        r = successor(start, (), (0,), Move((1,), 1, (0,), (), (0,)))
        self.assertEqual(r, ((ZERO,) * 3,) * 3)
        self.assertIsNotNone(
            successor(r, (0,), (), Move((2,), 2, (0,), ((0, ">", 1),), (0,)))
        )

    def test_reject_unsound_reactivation_and_missing_read(self):
        z = ((ZERO,) * 2,) * 2
        with self.assertRaises(RuntimeError):
            successor(z, (), (0,), Move((1,), 1, (0,), (), ()))
        with self.assertRaises(RuntimeError):
            successor(z, (), (), Move((1,), 1, (0,), ((0, "<=", 1),), ()))

    def test_strict_boundary_preserved(self):
        z = ((ZERO,) * 3,) * 3
        self.assertIsNone(
            successor(z, (0,), (), Move((1,), 1, (0,), ((0, "<=", 0),), ()))
        )
        self.assertIsNotNone(
            successor(z, (0,), (), Move((1,), 1, (0,), ((0, "=", 1),), ()))
        )
        self.assertIsNone(
            successor(z, (0,), (), Move((1,), 1, (0,), ((0, "=", 1), (0, "<", 1)), ()))
        )

    def test_random_exact_step_commutation(self):
        rng = random.Random(2743)
        clocks = 4
        dim = clocks + 2
        tested = 0
        for trial in range(500):
            z = tuple((ZERO,) * dim for _ in range(dim))
            for k in range(6):
                before = tuple(c for c in range(clocks) if rng.random() < 0.6)
                writes = tuple(c for c in range(clocks) if rng.random() < 0.5)
                after = tuple(
                    c
                    for c in range(clocks)
                    if c in set(before) | set(writes) and rng.random() < 0.7
                )
                g = tuple(
                    (c, rng.choice(["<", "<=", ">", ">=", "="]), rng.randrange(6))
                    for c in before
                    if rng.random() < 0.6
                )
                m = Move((1,), 1, (0,), g, writes)
                projected = project(z, [0, *(c + 1 for c in before), dim - 1])
                v = successor(projected, before, after, m)
                enabled = constrain(
                    delay_positive(z),
                    [x for c, op, b in g for x in guard_constraints(c, op, b)],
                )
                if enabled is None:
                    self.assertIsNone(v)
                    break
                z = reset(enabled, {c + 1 for c in writes} | {dim - 1})
                self.assertEqual(v, project(z, [0, *(c + 1 for c in after), dim - 1]))
                tested += 1
        self.assertGreater(tested, 500)

    def test_cross_component_conservatism(self):
        class M:
            out = {
                (0, 0): {1: (1, (), (0,))},
                (1, 0): {1: (1, (), ())},
                (1, 1): {2: (2, ((0, "<=", 2),), ())},
            }

        live = local_liveness(M())
        self.assertEqual(live[1, 0], frozenset({0}))
        self.assertEqual(live[0, 0], frozenset())

    def test_small_timed_independent_paths_and_coverage(self):
        from reproduce_kp_three_sessions import request

        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "case"
            r = request(2, True, "ciphertext_shape")
            r["sessions"] = 2
            p = r["key_policy"]
            p["extra_generation"].pop("3:1")
            for f in (
                "delivery_choices",
                "receiver_checks",
                "receiver_deadlines",
                "received_term_max_age",
                "receiver_timing_observations",
            ):
                p[f]["2:2"] = p[f].pop("3:2")
            p["delivery_choices"]["2:2"]["inject"] = [
                "<KA,Nonce#1>",
                "<KA,Nonce#2>",
                "A",
            ]
            compile_case(d, r)
            m = Model(d)
            a = AntichainExploration(m)
            b = LiveClockExploration(m)
            self.assertEqual(verify_projected_cover(a, b)["status"], "validated")
            self.assertEqual(compare_paths(b)["status"], "validated")
            self.assertLess(len(b.nodes), len(a.nodes))

    def test_three_session_state_cap_fail_closed(self):
        folder = HERE.parent / "evidence/kp_three_sessions_2026-12-05/timed_shape"
        m = Model(folder)
        with self.assertRaisesRegex(ValueError, "no verdict"):
            LiveClockExploration(m, 10)
        b = LiveClockExploration(m, 3000)
        self.assertEqual(len(b.representatives), 450)
        self.assertLess(len(b.nodes), 3000)


if __name__ == "__main__":
    unittest.main()
