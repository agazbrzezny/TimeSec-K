"""Regression and adversarial tests of exact layered zone inclusion."""

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_clock_zones import (
    Model,
    Exploration,
    Move,
    ZERO,
    delay_positive,
    constrain,
    guard_constraints,
)
from kp_zone_antichain import AntichainExploration, included, insert_maximal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_zone_antichain import verify_cover, verify_query
from reproduce_kp_clock_zones import compare_paths

EVIDENCE = HERE.parent / "evidence"
DEADLINES = EVIDENCE / "kp_deadlines_2026-12-05/reproduction"
AGES = EVIDENCE / "kp_received_age_2026-12-05/reproduction"
TIMING = EVIDENCE / "kp_timing_observations_2026-12-05/reproduction"
SCALING = EVIDENCE / "kp_benchmark_2026-12-05/scaling"


def zone(op, value):
    z = delay_positive(tuple((ZERO,) * 3 for _ in range(3)))
    return constrain(z, guard_constraints(0, op, value))


class Synthetic:
    """Finite diamond with a deliberately repeated location at two cuts."""

    clocks = 1
    components = 1
    declared = {1, 2}
    agents = {"A": 0}

    def atoms(self, loc):
        return [loc[0]] if loc[0] in self.declared else []

    def moves(self, loc):
        def move(dst, label, guards=(), resets=()):
            return Move((dst,), label, (0,), guards, resets)

        if loc == (0,):
            yield move(1, 1, ((0, "<", 1),))
            yield move(1, 2, ((0, "<=", 2),))
            yield move(2, 3)
        elif loc == (2,):
            yield move(1, 4, (), (0,))


class ZoneAntichain(unittest.TestCase):
    def test_strict_inclusion_and_incomparability(self):
        a, b, c = zone("<", 5), zone("<=", 5), zone(">", 4)
        self.assertTrue(included(a, b))
        self.assertFalse(included(b, a))
        self.assertFalse(included(b, c))
        self.assertFalse(included(c, b))
        self.assertTrue(included(b, b))

    def test_replacement_retains_actual_generating_parent(self):
        a, b, c = zone("<", 5), zone("<=", 5), zone(">", 4)
        bucket = []
        self.assertTrue(insert_maximal(bucket, a, "narrow"))
        self.assertTrue(insert_maximal(bucket, b, "wide"))
        self.assertFalse(insert_maximal(bucket, a, "later narrow"))
        self.assertTrue(insert_maximal(bucket, c, "incomparable"))
        self.assertEqual(bucket, [(b, "wide"), (c, "incomparable")])

    def test_no_cross_depth_merging_and_parent_witness(self):
        m = Synthetic()
        a = Exploration(m)
        b = AntichainExploration(m)
        verify_cover(a, b)
        self.assertEqual(set(b.by_count), {0, 1, 2})
        self.assertIn((1,), b.by_count[1])
        self.assertIn((1,), b.by_count[2])
        j = b.by_count[1][(1,)]
        path, delays = b.point_witness(j)
        self.assertEqual([x.label for x in path], [2])
        self.assertTrue(0 < delays[0] <= 2)
        path, _ = b.point_witness(b.by_count[2][(1,)])
        self.assertEqual([x.label for x in path], [3, 4])

    def test_independent_timestamp_enumeration(self):
        for folder in (
            DEADLINES / "zero",
            AGES / "shape_both",
            TIMING / "ambiguous_origin",
        ):
            with self.subTest(case=folder.name):
                m = Model(folder)
                b = AntichainExploration(m)
                self.assertEqual(compare_paths(b)["status"], "validated")
                self.assertEqual(verify_cover(Exploration(m), b)["status"], "validated")

    def test_even_odd_and_complete_queries(self):
        m = Model(DEADLINES / "single")
        a = Exploration(m)
        b = AntichainExploration(m)
        for k in (0, 8, 10, 11, 100, None):
            self.assertTrue(verify_query(a, b, "EF(p4)", k)["matched"])
        self.assertEqual(b.reach(4, 11)["witness"]["native_cut_depth"], 11)

    def test_all_modal_operators_and_both_polarities(self):
        m = Model(TIMING / "both_reports")
        a = Exploration(m)
        b = AntichainExploration(m)
        for k in (18, None):
            for op, group in [
                ("K", "A"),
                ("K", "B"),
                ("E", "A,B"),
                ("D", "A,B"),
                ("C", "A,B"),
            ]:
                for neg in ("", "~"):
                    r = verify_query(a, b, f"EF(p26 & {neg}{op}[{group}](p40))", k)
                    self.assertGreater(r["modal_world_values_checked"], 0)

    def test_reduced_cap_can_succeed_where_original_fails(self):
        m = Model(SCALING / "messages_6")
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            Exploration(m, 3500)
        b = AntichainExploration(m, 3500)
        self.assertEqual(len(b.nodes), 3154)
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            AntichainExploration(m, 2)

    def test_reproducible_retained_graph(self):
        m = Model(AGES / "shape_both")
        a = AntichainExploration(m)
        b = AntichainExploration(m)
        self.assertEqual(a.nodes, b.nodes)
        self.assertEqual(a.parent, b.parent)
        self.assertEqual(a.edges, b.edges)
        self.assertEqual(a.summary(), b.summary())


if __name__ == "__main__":
    unittest.main()
