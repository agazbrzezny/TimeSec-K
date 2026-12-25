import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from authentication import event_map, history_check, compiled_assertion
from solver_worker import z3_solve
from formula_input import interpret
from model_inspector import inspect
from app import solve


class Authentication(unittest.TestCase):
    def test_alias_scope_and_model(self):
        x = interpret("EF(bad_injective_A)", "sstis_full_core_age", "core_decision")
        self.assertEqual(x["auth_property"], "bad_injective_A")
        self.assertIn("one-to-one", x["english"])
        self.assertEqual(
            len(inspect("sstis_full_core_age")["authentication_properties"]), 10
        )
        self.assertEqual(inspect("sstis_sp2sp")["authentication_properties"], [])
        for f, m, p in [
            ("EF(bad_injective_A)", "sstis_sp2sp", "role_flags"),
            ("EF(bad_fake_A)", "sstis_full_core_age", "core_decision"),
            ("EF(p27 & K[A](bad_injective_A))", "sstis_full_core_age", "core_decision"),
        ]:
            with self.assertRaises(ValueError):
                interpret(f, m, p)

    def test_policy_events(self):
        self.assertNotIn(
            20, [e["label"] for e in event_map("both_binding", "bad_injective_A")]
        )
        self.assertNotIn(
            21,
            [
                e["label"]
                for e in event_map("b_binding", "bad_agreement_B")
                if e["type"] == "C"
            ],
        )
        self.assertIn(
            20,
            [
                e["label"]
                for e in event_map("age", "bad_payload_injective_A")
                if e["type"] == "C" and e["tuple"] == "a1_b1"
            ],
        )

    def test_strict_order_and_injection_independent(self):
        def row(d, a, b):
            return {"depth": d, "actions": {"1": a, "2": b}}

        # The following are synthetic event schedules for the correspondence compiler,
        # not admissible protocol executions. Compare independent matching and SMT.
        schedules = [
            (
                [row(1, 3, 20)],
                "bad_payload_agreement_A",
                True,
            ),  # simultaneous Running cannot count as earlier
            (
                [row(1, 0, 20), row(2, 3, 0)],
                "bad_payload_agreement_A",
                True,
            ),  # later run cannot repair
            (
                [row(1, 3, 0), row(2, 6, 0), row(3, 0, 20)],
                "bad_payload_agreement_A",
                False,
            ),
            (
                [row(1, 3, 0), row(2, 6, 0), row(3, 0, 20)],
                "bad_payload_injective_A",
                True,
            ),
            ([row(1, 3, 0), row(2, 0, 20)], "bad_agreement_A", True),
            ([row(1, 3, 0), row(2, 0, 11), row(3, 6, 17)], "bad_injective_A", False),
            ([row(1, 0, 0)], "complete_A", False),
            ([row(1, 0, 17)], "complete_A", True),
        ]
        for rows, name, expected in schedules:
            with self.subTest(rows=rows, name=name):
                self.assertEqual(
                    history_check(rows, "age", name)["satisfies_query"], expected
                )
                prefix = "(set-logic QF_LIA)\n"
                for r in rows:
                    for c, v in r["actions"].items():
                        var = f'a_0_{r["depth"]}_{int(c)-1}'
                        prefix += f"(declare-const {var} Int)\n(assert (= {var} {v}))\n"
                smt = compiled_assertion(
                    ROOT / "bmc_archive/bin/auth-correspondence",
                    len(rows),
                    "age",
                    name,
                    prefix + "(check-sat)\n",
                )
                self.assertEqual(
                    z3_solve(smt, timeout=3000)[0], "sat" if expected else "unsat"
                )

    def test_bound_and_real_replay(self):
        for engine in ("sstis", "sstiis"):
            q = {
                "model": "sstis_full_core_age",
                "engine": engine,
                "profile": "core_decision",
                "formula_text": "EF(bad_payload_injective_A)",
                "depth_mode": "exact",
                "trace": True,
            }
            for bound, expected in [(24, "sat")]:
                r = solve({**q, "bound": bound})
                self.assertEqual(r["status"], expected)
                self.assertEqual(r["witness_audit"]["status"], "validated")
                h = r["authentication"]["history"]
                self.assertIsNone(h["injective_matching"])
                self.assertEqual(len(h["commits"]), 2)
                self.assertEqual(
                    h["eligible_running_indices"][0], h["eligible_running_indices"][1]
                )
            self.assertEqual(
                solve(
                    {
                        **q,
                        "bound": 24,
                        "model": "sstis_full_core_both_binding",
                        "trace": False,
                    }
                )["status"],
                "unsat",
            )


if __name__ == "__main__":
    unittest.main()
