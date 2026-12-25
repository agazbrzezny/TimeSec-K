"""Regression: scenario provenance, honest-run isolation, English labels, unused FAIL."""

import unittest, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scenarios import scenarios, validate_selected
from model_inspector import inspect
from sstis_engine import MODELS
from formula_input import interpret


class ScenarioProvenance(unittest.TestCase):
    def test_27_andrew_variants_explicit_assumptions(self):
        self.assertEqual(
            len(
                [
                    k
                    for k, v in MODELS.items()
                    if not v.get("user_import") and not v.get("derived_scenario")
                ]
            ),
            27,
        )
        for name in ("andrew", "andrew_BAN", "andrew_lowe"):
            m = MODELS["sstis_" + name + "_lf9"]
            self.assertEqual(m["timed_lifetimes"], "Ta:9;Tb:9;NbP:9")
            self.assertIn("EXPLICIT", m["source_warning"].upper())

    def test_source_only_attacks_visible_but_never_executable(self):
        data = scenarios("sstis_andrew")
        self.assertTrue(any(x["runnable"] for x in data["scenarios"]))
        other = next(x for x in data["scenarios"] if not x["runnable"])
        self.assertTrue(other["overrides"])
        with self.assertRaisesRegex(ValueError, "source-only"):
            validate_selected("sstis_andrew", other["name"])
        validate_selected("sstis_andrew", data["selected"])

    def test_no_phantom_edge_or_state_in_new_models(self):
        for key in ("sstis_andrew", "sstis_andrew_lf9", "sstis_wlp_3"):
            data = inspect(key)
            ex = next(a for a in data["automata"] if a["type"] == "execution")
            self.assertTrue(ex["transitions"])
            edges = {(x["from"], x["to"]) for x in ex["transitions"]}
            # Unreachable reserved states in legacy models should never become invented edges.
            for loc in ex["reserved_fail_locations"]:
                self.assertFalse(any(y == loc for _, y in edges))
        a = inspect("sstis_andrew")["automata"][0]
        self.assertIn("Execution automaton", a["name"])
        self.assertNotIn("wykonaniowy", a["name"])

    def test_modal_explanation_does_not_claim_authentication(self):
        x = interpret("EF(p1 & E[A,B](p1))", "sstis_andrew")
        self.assertIn("first-SEND", x["english"])
        self.assertIn("Neither result alone proves", x["english"])


if __name__ == "__main__":
    unittest.main()


# Additional tests are intentionally placed in a separate class because the
# scientific issue concerns the preprocessing semantics, not just the UI.
class AndrewFreshnessContract(unittest.TestCase):
    def test_stale_requires_assumption_and_generates_incompatible_accept_guard(self):
        import subprocess, tempfile

        r = Path(__file__).resolve().parents[1]
        d = r / "sstis_library/source_benchmarks/andrew"
        cv = r / "sstis_library/converters/ab_to_protoc_verified_candidate.py"
        ab = next(d.glob("*.ab"))
        js = next(d.glob("*.json"))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "case.protoc"
            args = [
                sys.executable,
                str(cv),
                str(ab),
                "--interpretations",
                str(js),
                "--k",
                "2",
                "--only-runs",
                "replay_msg4_stale_NbP_should_fail",
                "--output",
                str(out),
            ]
            rejected = subprocess.run(args, capture_output=True, text=True, timeout=15)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("requires lifetime", rejected.stderr)
            accepted = subprocess.run(
                args[:-2] + ["--ticket-lifetimes", "Ta:9;Tb:9;NbP:9"] + args[-2:],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            prose = out.read_text(encoding="utf-8")
            self.assertIn("c - c[NbP#1] <= 9", prose)
            self.assertIn("c - c[NbP#1] >= 10", prose)
            # This source-only scenario requires an explicit rejection/FAIL branch;
            # the contradictory guards cannot be advertised as an attack witness.
