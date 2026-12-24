#!/usr/bin/env python3
"""Independent structural and timed-product replay checks for v46 label refinement.

This module does not claim equivalence of unrestricted C++ transition semantics.
It checks exact edge projection and guarded time-synchronization on SP2SP.
"""

import importlib.util, operator, sys, unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "lift", ROOT / "tools" / "lift_sstis_acceptance.py"
)
lift = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = lift
spec.loader.exec_module(lift)
SOURCE = (ROOT / "tests/sp2sp/sp2sp.nta").read_text()
ORIGINAL = lift.parse_nta(SOURCE)
AFTER, META = lift.lift(SOURCE)
AFTER_PARSED = lift.parse_nta(AFTER)


class Product:
    def __init__(self, text):
        h, bs, t = lift.parse_nta(text)
        self.states = [0] * len(bs)
        self.clocks = [
            Fraction(0)
            for _ in range(int(__import__("re").search(r"clocks\s+(\d+)", h).group(1)))
        ]
        self.edges = [es for _, es in bs]
        self.alphabet = [{e.label for e in es} for es in self.edges]
        self.now = Fraction(0)

    def step(self, label, time):
        time = Fraction(time)
        if time < self.now:
            raise ValueError("Time goes backwards")
        advance = time - self.now
        self.clocks = [x + advance for x in self.clocks]
        self.now = time
        todo = []
        for c, es in enumerate(self.edges):
            if label not in self.alphabet[c]:
                continue
            candidates = [
                e
                for e in es
                if e.label == label and e.src == self.states[c] and self.guard(e.body)
            ]
            if len(candidates) != 1:
                return False
            todo.append((c, candidates[0]))
        if not todo:
            return False
        resets = set()
        for c, e in todo:
            self.states[c] = e.dst
            for line in e.body.splitlines():
                if line.strip().startswith("reset "):
                    for r in line.strip().split()[1:]:
                        resets.add(int(r.removeprefix("x")))
        for clock in resets:
            self.clocks[clock] = Fraction(0)
        return True

    def guard(self, body):
        opts = {
            "<=": operator.le,
            ">=": operator.ge,
            "<": operator.lt,
            ">": operator.gt,
            "=": operator.eq,
        }
        for line in body.splitlines():
            tokens = line.split()
            if not tokens or tokens[0] == "reset":
                continue
            if (
                len(tokens) != 3
                or not tokens[0].startswith("x")
                or tokens[1] not in opts
            ):
                return False
            if not opts[tokens[1]](
                self.clocks[int(tokens[0][1:])], Fraction(tokens[2])
            ):
                return False
        return True


class TestV46(unittest.TestCase):
    def test_four_split_branches_and_clocks(self):
        self.assertEqual(META["original_automata"], 24)
        self.assertEqual(META["lifted_automata"], 28)
        self.assertEqual(META["original_clocks"], 6)
        self.assertEqual(set(META["branches"]), {"2", "3", "5", "6"})
        self.assertEqual(
            {a: len(v) for a, v in META["agents"].items()}, {"A": 10, "B": 10, "I": 6}
        )

    def test_global_label_projection_preserves_all_source_edges(self):
        back = {b["good_label"]: int(k) for k, b in META["branches"].items()}
        back.update({b["fail_label"]: int(k) for k, b in META["branches"].items()})
        orig = {
            (c, e.src, e.dst, e.label, e.body.strip())
            for c, (_, es) in enumerate(ORIGINAL[1])
            for e in es
        }
        lifted = {
            (c, e.src, e.dst, back.get(e.label, e.label), e.body.strip())
            for c, (_, es) in enumerate(AFTER_PARSED[1][:24])
            for e in es
        }
        self.assertEqual(orig, lifted)
        self.assertEqual(
            {e.label for _, es in AFTER_PARSED[1] for e in es}.intersection(
                {2, 3, 5, 6}
            ),
            set(),
        )

    def test_branch_monitors_are_local_and_total_for_once_only_events(self):
        for label, b in META["branches"].items():
            mon = b["monitor_component"]
            edges = AFTER_PARSED[1][mon][1]
            self.assertEqual(
                {(e.src, e.dst, e.label) for e in edges},
                {(0, 1, b["good_label"]), (0, 2, b["fail_label"])},
            )
            self.assertIn(mon, META["agents"][b["receiver"]])
            self.assertNotIn(mon, META["agents"][b["sender"]])

    def test_old_ciphertext_acquisition_fires_on_rejection(self):
        old = Product(SOURCE)
        new = Product(AFTER)
        for label, t in [(7, 0), (1, 3), (8, 3)]:
            self.assertTrue(old.step(label, t))
            self.assertTrue(new.step(label, t))
        self.assertTrue(old.step(2, 8))
        self.assertTrue(new.step(META["branches"]["2"]["fail_label"], 8))
        self.assertEqual(old.states[0], 7)
        self.assertEqual(new.states[0], 7)
        self.assertEqual(old.states[2], 1)
        self.assertEqual(new.states[2], 1)
        self.assertEqual(new.states[24], 2)
        self.assertEqual(old.states, new.states[:24])
        self.assertEqual(old.clocks, new.clocks)

    def test_good_is_forbidden_at_age_8_when_lifetime_7(self):
        new = Product(AFTER)
        for label, t in [(7, 0), (1, 3), (8, 3)]:
            self.assertTrue(new.step(label, t))
        self.assertFalse(new.step(META["branches"]["2"]["good_label"], 8))

    def test_control_lifetime_9_allows_good_at_age_8(self):
        s = SOURCE.replace("x2 <= 7", "x2 <= 9").replace("x2 > 7", "x2 > 9")
        converted, meta = lift.lift(s)
        new = Product(converted)
        for label, t in [(7, 0), (1, 3), (8, 3)]:
            self.assertTrue(new.step(label, t))
        self.assertTrue(new.step(meta["branches"]["2"]["good_label"], 8))
        self.assertEqual(new.states[0], 4)
        self.assertEqual(new.states[2], 1)
        self.assertEqual(new.states[24], 1)

    def test_control_lifetime_9_rejects_late_at_age_10(self):
        s = SOURCE.replace("x2 <= 7", "x2 <= 9").replace("x2 > 7", "x2 > 9")
        converted, meta = lift.lift(s)
        new = Product(converted)
        for label, t in [(7, 0), (1, 3), (8, 3)]:
            self.assertTrue(new.step(label, t))
        self.assertTrue(new.step(meta["branches"]["2"]["fail_label"], 10))
        self.assertEqual(new.states[24], 2)

    def test_reject_ambiguous_branch_guards(self):
        s = SOURCE.replace("x2 > 7", "x2 >= 7")
        with self.assertRaisesRegex(ValueError, "Cannot distinguish"):
            lift.lift(s)

    def test_reject_missing_owner_metadata(self):
        s = SOURCE.replace(
            "2 -> r1:sid=1,step=2,B->A,kind=honest,D=5,L=<_PuK_A,RND_B#1|K_B|RND_A#1>, PHASE=deliver",
            "2 -> r1:sid=1,step=2,B->A,kind=honest,D=5,L=<_PuK_A,RND_B#1|K_B|RND_A#1>, PHASE=unknown",
        )
        with self.assertRaisesRegex(ValueError, "Unsupported duplicate"):
            lift.lift(s)

    def test_reject_repeating_branch_automaton(self):
        # A back-edge would make the simple 3-state monitor potentially block
        # a second occurrence of a delivery event, so the translator refuses it.
        s = SOURCE.replace("transition 4 5 9", "transition 4 3 9", 1)
        with self.assertRaisesRegex(ValueError, "Potential repeated delivery"):
            lift.lift(s)

    def test_source_comments_retained(self):
        self.assertIn("automat wiedzowy K(A,", AFTER)
        self.assertIn("automat wiedzowy K(B,", AFTER)
        self.assertIn("automat wiedzowy K(I,", AFTER)
        self.assertIn("r2:sid=2,step=3", AFTER)


if __name__ == "__main__":
    unittest.main(verbosity=2)
