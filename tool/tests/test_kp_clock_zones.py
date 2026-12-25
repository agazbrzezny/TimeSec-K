"""Independent exact DBM and timestamp constraint differential checks."""

from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest
from fractions import Fraction

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_clock_zones import (
    Model,
    Exploration,
    Move,
    bound,
    ZERO,
    canonical,
    constrain,
    delay_positive,
    reset,
    guard_constraints,
    rational_schedule,
)
from kp_complete_graph import load_graph, analyze

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_clock_zones import compare_paths

EVIDENCE = HERE.parent / "evidence"
DEADLINES = EVIDENCE / "kp_deadlines_2026-12-05/reproduction"
AGES = EVIDENCE / "kp_received_age_2026-12-05/reproduction"
TIMING = EVIDENCE / "kp_timing_observations_2026-12-05/reproduction"
MULTI = EVIDENCE / "kp_multibinding_2026-12-05"


def symbolic_path(clocks, moves):
    n = clocks + 2
    z = tuple((ZERO,) * n for _ in range(n))
    for m in moves:
        pre = delay_positive(z)
        z = constrain(
            pre, [g for c, op, b in m.guards for g in guard_constraints(c, op, b)]
        )
        if z is None:
            return False
        z = reset(z, {x + 1 for x in m.resets} | {n - 1})
    return True


def move(guards=(), resets=()):
    return Move((), 1, (), tuple(guards), tuple(resets))


class ClockZones(unittest.TestCase):
    def test_strict_bound_and_reset(self):
        initial = tuple((ZERO,) * 4 for _ in range(4))
        z = delay_positive(initial)
        self.assertIsNotNone(z)
        self.assertIsNone(constrain(z, guard_constraints(0, "<=", 0)))
        eq = constrain(z, guard_constraints(0, "=", 5))
        self.assertIsNotNone(eq)
        self.assertIsNone(constrain(eq, guard_constraints(1, ">", 5)))
        self.assertIsNone(constrain(eq, guard_constraints(1, "<", 5)))
        r = reset(eq, {1, 3})
        self.assertEqual(canonical(r), r)
        self.assertEqual(r[1][0], ZERO)
        self.assertEqual(r[2][0], bound(5))
        self.assertEqual(r[0][2], bound(-5))
        z = delay_positive(r)
        self.assertIsNone(constrain(z, guard_constraints(1, "<=", 5)))
        self.assertIsNotNone(constrain(z, guard_constraints(1, ">", 5)))

    def test_timestamp_solver_and_random_paths(self):
        rng = random.Random(24601)
        checked = 0
        feasible = 0
        for _ in range(2000):
            steps = [
                move(
                    [
                        (
                            rng.randrange(2),
                            rng.choice(("<", "<=", ">", ">=", "=")),
                            rng.randrange(-1, 5),
                        )
                        for _ in range(rng.randrange(3))
                    ],
                    [c for c in range(2) if rng.random() < 0.3],
                )
                for _ in range(rng.randrange(1, 8))
            ]
            symbolic = symbolic_path(2, steps)
            try:
                delays = rational_schedule(2, steps)
                independent = True
            except ValueError:
                independent = False
            self.assertEqual(symbolic, independent, steps)
            checked += 1
            if independent:
                feasible += 1
                vals = [Fraction(0)] * 2
                for dt, m in zip(delays, steps):
                    self.assertGreater(dt, 0)
                    vals = [v + dt for v in vals]
                    for c, op, b in m.guards:
                        x = vals[c]
                        self.assertTrue(
                            {
                                "<": x < b,
                                "<=": x <= b,
                                ">": x > b,
                                ">=": x >= b,
                                "=": x == b,
                            }[op]
                        )
                    for c in m.resets:
                        vals[c] = 0
        self.assertEqual(checked, 2000)
        self.assertGreater(feasible, 100)

    def test_independent_timestamp_prefixes(self):
        for d in (DEADLINES / "zero", AGES / "shape_both", TIMING / "ambiguous_origin"):
            with self.subTest(case=d.name):
                e = Exploration(Model(d))
                r = compare_paths(e)
                self.assertEqual(r["status"], "validated")
                for i in range(len(e.nodes)):
                    e.point_witness(i)

    def test_exact_depth_nonvacuity_and_odd_cut(self):
        e = Exploration(Model(DEADLINES / "zero"))
        self.assertEqual(e.reach(4)["status"], "unreachable")
        e = Exploration(Model(DEADLINES / "single"))
        self.assertEqual(e.reach(4, 8)["status"], "unreachable")
        self.assertEqual(e.reach(4, 10)["witness"]["native_cut_depth"], 10)
        self.assertEqual(e.reach(4, 11)["witness"]["native_cut_depth"], 11)
        self.assertEqual(e.reach(4, 2 * (e.max_count + 1))["status"], "unreachable")
        self.assertEqual(e.reach(4)["status"], "reachable")

    def test_actual_payload_age_and_origin(self):
        e = Exploration(Model(AGES / "shape_both"))
        d = next(
            x
            for x in e.model.meta["active_delivery"]["decisions"]
            if x["message"] == "<KA,Nonce#1>"
        )
        r = e.reach(int(d["age_reject_atom"][1:]))
        a = r["witness"]["audit"]["events"][-1]
        self.assertGreater(Fraction(a["received_term_age"]), 5)
        self.assertLessEqual(Fraction(a["response_age"]), 5)
        self.assertEqual(a["generation_session"], 1)
        self.assertEqual(
            Fraction(a["received_term_age"]),
            Fraction(a["elapsed"]) - Fraction(a["generation_elapsed"]),
        )
        r = e.reach(int(d["accepted_atom"][1:]))
        a = r["witness"]["audit"]["events"][-1]
        self.assertLessEqual(Fraction(a["received_term_age"]), 5)
        e = Exploration(Model(AGES / "nonce_both"))
        self.assertEqual(e.reach(int(d["accepted_atom"][1:]))["status"], "unreachable")

    def test_location_quotient_equals_untimed_reference(self):
        for case in ("shape", "nonce"):
            d = MULTI / case
            e = Exploration(Model(d))
            g = load_graph(d)
            self.assertEqual(
                set(e.representatives), {tuple(w["locations"]) for w in g["worlds"]}
            )
            for op, group in [
                ("K", "B"),
                ("K", "A"),
                ("E", "AB"),
                ("D", "AB"),
                ("C", "AB"),
            ]:
                a = analyze(
                    g, 31, target=70, operator=op, members=tuple(group), negated=True
                )
                b = e.modal(31, 70, op, tuple(group), True)
                self.assertEqual(a["status"], b["status"])

    def test_timing_knowledge_exact_and_complete(self):
        e = Exploration(Model(TIMING / "both_reports"))
        for op, group, status in [
            ("K", "A", "unreachable"),
            ("K", "B", "reachable"),
            ("E", "AB", "reachable"),
            ("D", "AB", "unreachable"),
            ("C", "AB", "reachable"),
        ]:
            for depth in (18, None):
                r = e.modal(26, 40, op, tuple(group), True, depth)
                self.assertEqual(r["status"], status)
                self.assertGreater(r["eligible_root_count"], 0)
                if status == "reachable":
                    root = r["root_witness"]
                    alt = r["falsifying_witness"]
                    self.assertEqual(root["audit"]["status"], "validated")
                    self.assertEqual(alt["audit"]["status"], "validated")
                    if depth is not None:
                        self.assertEqual(root["native_cut_depth"], depth)
                        self.assertLessEqual(alt["native_cut_depth"], depth)
                    ws = r["worlds"]
                    chain = r["epistemic_world_path"]
                    self.assertIn(26, ws[chain[0]]["atoms"])
                    self.assertNotIn(40, ws[chain[-1]]["atoms"])
                    for x, y, agents in zip(
                        chain, chain[1:], r["epistemic_equal_observers"]
                    ):
                        self.assertTrue(agents)
                        self.assertTrue(
                            all(
                                ws[x]["observations"][a] == ws[y]["observations"][a]
                                for a in agents
                            )
                        )

    def test_multibinding_timed_witness(self):
        e = Exploration(Model(MULTI / "timed_shape"))
        d = e.model.meta["active_delivery"]
        last = [p for p in d["binding_paths"] if not p["match"]][-1]
        r = e.reach(int(last["completion_atom"][1:]), 26)
        self.assertEqual(r["status"], "reachable")
        audit = r["witness"]["audit"]["term_knowledge_audit"]
        self.assertEqual(
            [(x["owner"], x["value"]) for x in audit["binding_sends"]],
            [("A", "Nonce#1"), ("B", "Nonce#1")],
        )
        self.assertEqual(audit["timing_report_audit"]["status"], "validated")

    def test_mutation_and_caps_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            Exploration(Model(AGES / "shape_both"), 2)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "model"
            shutil.copytree(AGES / "shape_both", d)
            p = d / "model.nta"
            original = p.read_text()
            p.write_text(original.replace("x2 <= 5", "x2 < 5", 1))
            self.assertNotEqual(p.read_text(), original)
            with self.assertRaises(ValueError):
                Model(d)
            p.write_text(original)
            p = d / "kp_message.obs"
            p.write_text(p.read_text().replace("A: 2", "A: 2 0"))
            with self.assertRaises(ValueError):
                Model(d)
        e = Exploration(Model(DEADLINES / "single"))
        for f in (
            lambda: e.reach(999),
            lambda: e.reach(4, -1),
            lambda: e.modal(4, 999, "K", ("A",)),
            lambda: e.modal(4, 4, "D", ("A", "A")),
        ):
            with self.assertRaises(ValueError):
                f()


if __name__ == "__main__":
    unittest.main()
