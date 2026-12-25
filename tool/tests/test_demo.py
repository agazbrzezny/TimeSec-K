import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import verify_arguments, solve, MODEL


class DemoTests(unittest.TestCase):
    def test_model_present(self):
        self.assertTrue(MODEL.exists())

    def test_allowlist(self):
        self.assertRaises(ValueError, verify_arguments, {"engine": "sh -c whoami"})
        self.assertRaises(ValueError, verify_arguments, {"profile": "../etc/passwd"})
        self.assertRaises(
            ValueError, verify_arguments, {"profile": "minimal_flags", "quantum": "1"}
        )

    def test_real_exact_unsat(self):
        result = solve(
            {
                "engine": "tis",
                "profile": "minimal_send_age",
                "formula": "fail_good",
                "quantum": "exact",
            }
        )
        self.assertEqual("unsat", result["status"])

    def test_native_knowledge(self):
        result = solve(
            {
                "engine": "tis",
                "profile": "minimal_send_age",
                "formula": "know_good",
                "quantum": "exact",
            }
        )
        self.assertEqual("unsat", result["status"])

    def test_native_not_knowledge(self):
        result = solve(
            {
                "engine": "tis",
                "profile": "minimal_send_age",
                "formula": "not_know_good",
                "quantum": "exact",
            }
        )
        self.assertEqual("sat", result["status"])

    def test_real_quantum_sat(self):
        result = solve(
            {
                "engine": "tis",
                "profile": "minimal_send_age",
                "formula": "fail_good",
                "quantum": "1/1000000",
            }
        )
        self.assertEqual("sat", result["status"])


from group_knowledge import evaluate


class GroupKnowledgeTests(unittest.TestCase):
    def test_relay_exact_everyone_but_not_common(self):
        x = evaluate("relay", "exact", "w0", "accepted")["results"]
        self.assertTrue(x["E"]["holds"])
        self.assertTrue(x["D"]["holds"])
        self.assertFalse(x["C"]["holds"])
        self.assertIn("w2", x["C"]["counterexamples"])

    def test_relay_coarse_changes_everyone(self):
        x = evaluate("relay", "1/1000000", "w0", "accepted")["results"]
        self.assertFalse(x["E"]["holds"])
        self.assertTrue(x["D"]["holds"])

    def test_sealed_common_knowledge_depends_on_clock(self):
        self.assertTrue(
            evaluate("sealed", "exact", "w0", "accepted")["results"]["C"]["holds"]
        )
        self.assertFalse(
            evaluate("sealed", "1/1000000", "w0", "accepted")["results"]["C"]["holds"]
        )

    def test_pooling_works_without_individual_knowledge(self):
        x = evaluate("pooled", "exact", "w0", "accepted")["results"]
        self.assertFalse(x["K_A"]["holds"])
        self.assertFalse(x["K_B"]["holds"])
        self.assertTrue(x["D"]["holds"])

    def test_duality_of_E_and_knowledge_by_agents(self):
        for scenario in ("relay", "sealed", "pooled"):
            for q in ("exact", "1/1000000"):
                for i in range(4):
                    x = evaluate(scenario, q, f"w{i}", "accepted")["results"]
                    self.assertEqual(
                        x["E"]["holds"], x["K_A"]["holds"] and x["K_B"]["holds"]
                    )
                    self.assertFalse(x["C"]["holds"] and not x["E"]["holds"])

    def test_reject_unexpected_inputs(self):
        for kwargs in (
            {"world": "../../etc/passwd"},
            {"scenario": "broken"},
            {"quantum": "1/2"},
            {"proposition": "eval(x)"},
        ):
            with self.assertRaises(ValueError):
                evaluate(**kwargs)


# All new group operators, classical negations and nesting are checked against
# the actual finite Kripke relations.  These are NOT protocol SMT tests.
from group_knowledge import parse_formula, FiniteModel, OPERATORS, CASES, GROUP_QUANTA


class ModalSemanticsTests(unittest.TestCase):
    def test_all_modal_negations_are_complements(self):
        for scenario in CASES:
            for quantum in GROUP_QUANTA:
                for group in ("AB", "A", "B"):
                    for index in range(4):
                        x = evaluate(
                            scenario, quantum, f"w{index}", "accepted", group=group
                        )["results"]
                        for op in OPERATORS:
                            self.assertIs(x[op]["negated_holds"], not x[op]["holds"])
                            self.assertIs(x["not_" + op]["holds"], not x[op]["holds"])

    def test_s5_reflexivity_factivity(self):
        for scenario in CASES:
            for quantum in GROUP_QUANTA:
                for group in ("AB", "A", "B"):
                    for index in range(4):
                        x = evaluate(scenario, quantum, f"w{index}", group=group)
                        for op in OPERATORS:
                            if x["results"][op]["holds"]:
                                self.assertTrue(x["worlds"][index]["accepted"])

    def test_group_distributed_and_everyone_properties(self):
        for scenario in CASES:
            for quantum in GROUP_QUANTA:
                for i in range(4):
                    x = evaluate(scenario, quantum, f"w{i}", group="AB")["results"]
                    self.assertEqual(
                        x["E"]["holds"], x["K_A"]["holds"] and x["K_B"]["holds"]
                    )
                    self.assertFalse(x["C"]["holds"] and not x["E"]["holds"])
                    self.assertFalse(x["E"]["holds"] and not x["D"]["holds"])

    def test_singleton_equivalence(self):
        for g in ("A", "B"):
            for case in CASES:
                for clock in GROUP_QUANTA:
                    for i in range(4):
                        results = evaluate(case, clock, f"w{i}", group=g)["results"]
                        for op in ("E", "D", "C"):
                            self.assertEqual(
                                results[op]["holds"], results["K_" + g]["holds"]
                            )

    def test_explicit_relay_witness_chain(self):
        x = evaluate("relay", "exact", "w0", "accepted", operator="C")
        self.assertEqual(x["results"]["C"]["witness"], "w2")
        self.assertEqual(
            [link["agent"] for link in x["results"]["C"]["path"]], ["A", "B"]
        )

    def test_nested_modal_formulas(self):
        e = evaluate("relay", "exact", "w0", expression="C(E(accepted))")
        self.assertFalse(e["expression_result"]["holds"])
        d = evaluate(
            "pooled",
            "exact",
            "w0",
            expression="!K_A(accepted) & !K_B(accepted) & D(accepted)",
        )
        self.assertTrue(d["expression_result"]["holds"])
        q = evaluate("relay", "exact", "w0", expression="!C(accepted) & E(accepted)")
        self.assertTrue(q["expression_result"]["holds"])

    def test_not_knowledge_is_not_the_same_as_possibility(self):
        # In pooled/w0, ¬K_A(accepted) is true and Kbar_A(accepted)
        # = ¬K_A(¬accepted) is also true, but they are *different formulas*.
        for scenario in CASES:
            for clock in GROUP_QUANTA:
                m = FiniteModel(scenario, clock, "AB")
                for w in range(4):
                    left = m.truth_at(parse_formula("!K_A(accepted)"), w)
                    right = m.truth_at(parse_formula("K_A(!accepted)"), w)
                    self.assertEqual(
                        left, not m.truth_at(parse_formula("K_A(accepted)"), w)
                    )
                    self.assertEqual(
                        not right, m.truth_at(parse_formula("!K_A(!accepted)"), w)
                    )

    def test_parser_validation(self):
        good = [
            "!E(accepted)",
            "C(D(K_A(!accepted)))",
            "K[A](accepted)",
            "(E(accepted) & D(accepted)) -> C(accepted)",
            "¬D_G(accepted)",
        ]
        for formula in good:
            self.assertIsInstance(parse_formula(formula), tuple)
        bad = [
            "",
            '__import__("os")',
            "K_X(accepted)",
            "Kbar(accepted)",
            "E(p62)",
            "C(accepted",
            "E(accepted) trailing",
            "accepted ||",
            "&& accepted",
            "a" * 300,
        ]
        for formula in bad:
            with self.assertRaises(ValueError, msg=formula):
                parse_formula(formula)
