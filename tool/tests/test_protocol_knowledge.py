"""TimeSec-K: group epistemic operators must be computed on protocol runs."""

import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import solve, verify_arguments, NATIVE, PROFILES
from protocol_knowledge import (
    make_observer_map,
    parse_observers,
    compile_formula,
    ALL_QUERY_KEYS,
)


class ProtocolFormulaTests(unittest.TestCase):
    def test_validated_protocol_query_grammar(self):
        for op in ALL_QUERY_KEYS:
            for group in ("AB", "A", "B"):
                if op in ("common", "not_common") and group == "AB":
                    with self.assertRaises(ValueError):
                        compile_formula(op, group)
                    continue
                text, scope = compile_formula(op, group)
                self.assertTrue(text.startswith("EF("))
                self.assertIn("p61", text)
                self.assertTrue(scope)
        for key in ("everyone", "not_everyone", "distributed", "not_distributed"):
            self.assertIn("K[", compile_formula(key, "AB")[0])

    def test_exact_common_knowledge_not_overclaimed(self):
        with self.assertRaisesRegex(ValueError, "Exact C_"):
            verify_arguments({"formula": "common", "group": "AB"})
        with self.assertRaisesRegex(ValueError, "Exact C_"):
            verify_arguments({"formula": "not_common", "group": "AB"})
        self.assertEqual("EF(p62 & K[A](p61))", compile_formula("common", "A")[0])
        self.assertEqual("EF(p62 & ~K[B](p61))", compile_formula("not_common", "B")[0])

    def test_pooled_observer_map_equals_union(self):
        for profile, (file, _) in PROFILES.items():
            text = make_observer_map(NATIVE / "tests/sp2sp" / file, profile)
            views = parse_observers(text)
            c, ages = views["G"]
            self.assertEqual(c, views["A"][0] | views["B"][0])
            self.assertEqual(ages, views["A"][1] | views["B"][1])
            self.assertTrue(c)
            self.assertFalse(any(x < 0 for x in c))
        for group in ("A", "B"):
            text = make_observer_map(
                NATIVE / "tests/sp2sp" / PROFILES["minimal_pair"][0],
                "minimal_pair",
                group,
            )
            d = parse_observers(text)
            self.assertEqual(d["G"], d[group])

    def test_group_query_rejects_bad_inputs(self):
        for payload in (
            {"group": "A,B"},
            {"group": "../../bin"},
            {"formula": "C(hi)"},
            {"profile": "nope"},
        ):
            with self.assertRaises(ValueError):
                verify_arguments(payload)


class RealProtocolGroupVerification(unittest.TestCase):
    def test_native_everyone_not_everyone(self):
        common = {
            "engine": "tis",
            "profile": "minimal_send_age",
            "quantum": "exact",
            "group": "AB",
        }
        positive = solve({**common, "formula": "everyone"})
        negative = solve({**common, "formula": "not_everyone"})
        self.assertEqual("unsat", positive["status"])
        self.assertEqual("sat", negative["status"])
        self.assertIn("K[A]", positive["formula"])
        self.assertIn("K[B]", positive["formula"])

    def test_native_distributed_not_distributed(self):
        common = {
            "engine": "tis",
            "profile": "minimal_send_age",
            "quantum": "exact",
            "group": "AB",
        }
        positive = solve({**common, "formula": "distributed"})
        negative = solve({**common, "formula": "not_distributed"})
        self.assertEqual("unsat", positive["status"])
        self.assertEqual("sat", negative["status"])
        self.assertIn("G: ", positive["observer_map"])

    def test_native_singleton_common(self):
        res = solve(
            {
                "engine": "tis",
                "profile": "minimal_send_age",
                "quantum": "exact",
                "formula": "not_common",
                "group": "A",
            }
        )
        self.assertEqual("sat", res["status"])
        self.assertIn("Exact singleton", res["query_scope"])
