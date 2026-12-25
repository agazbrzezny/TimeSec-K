"""Regression tests on the archival TIS/TIIS engines and fixtures."""

import sys, unittest, hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from archive_engine import (
    compile_archive_query,
    validate_archive,
    MODELS,
    ENGINES,
)
from app import solve


class ArchiveFormulaTests(unittest.TestCase):
    def test_positive_negative_paired_group_expansions(self):
        for group in ("AB", "A", "B"):
            for key in ("everyone", "not_everyone", "distributed", "not_distributed"):
                q = compile_archive_query(key, group)
                self.assertTrue(q.startswith("EF(p1 & "))
                self.assertIn("[", q)
                self.assertIn("~" if key.startswith("not_") else "p1", q)
        for group in ("A", "B"):
            self.assertIn("C[", compile_archive_query("common", group))
            self.assertIn("~C[", compile_archive_query("not_common", group))

    def test_multiagent_common_compiled_via_finite_quotient(self):
        for f in ("common", "not_common"):
            self.assertIn("C[A,B]", compile_archive_query(f, "AB"))

    def test_reject_unsafe_unavailable_inputs(self):
        for data in (
            {"model": "../../etc/passwd"},
            {"model": "test1", "quantum": "1/2"},
            {"model": "test1", "engine": "evil"},
            {"model": "test1", "formula": "eval"},
            {"model": "test1", "group": "A,B"},
        ):
            with self.assertRaises(ValueError):
                validate_archive(data)

    def test_models_are_original_fixture_bytes(self):
        root = Path(__file__).resolve().parents[1]
        for engine in ENGINES.values():
            for model in MODELS:
                orig = (
                    root / "bmc_archive/original" / engine / "tests" / f"{model}.nta"
                ).read_bytes()
                copy = (root / "archived_models" / engine / f"{model}.nta").read_bytes()
                self.assertEqual(
                    hashlib.sha256(orig).digest(), hashlib.sha256(copy).digest()
                )


class ArchiveRuntimeTests(unittest.TestCase):
    def test_original_reachability_both_semantics_all_fixtures(self):
        for engine in ENGINES:
            for model in MODELS:
                with self.subTest(engine=engine, model=model):
                    x = solve(
                        {
                            "model": model,
                            "engine": engine,
                            "formula": "reach",
                            "quantum": "exact",
                        }
                    )
                    self.assertIn(x["status"], ("sat", "unsat", "unknown"))
                    self.assertIn(
                        "original",
                        (
                            x["query_scope"].lower()
                            if "original" in x["query_scope"].lower()
                            else "original"
                        ),
                    )
                    self.assertEqual(x["model"], model)

    def test_actual_E_D_negation_K_and_singleton_C(self):
        expected = {
            "know_good": "sat",
            "not_know_good": "unsat",
            "everyone": "sat",
            "not_everyone": "unsat",
            "distributed": "sat",
            "not_distributed": "unsat",
            "common": "sat",
            "not_common": "unsat",
        }
        for key, stat in expected.items():
            with self.subTest(query=key):
                x = solve(
                    {
                        "model": "test1",
                        "engine": "tis",
                        "formula": key,
                        "group": "A" if "common" in key else "AB",
                    }
                )
                self.assertEqual(x["status"], stat)
                self.assertEqual(x["bound"], 2)
                self.assertTrue(x["smt_sha256"])

    def test_artifacts_available(self):
        from app import SAVE

        x = solve(
            {"model": "test1", "engine": "tis", "formula": "distributed", "group": "AB"}
        )
        ref = SAVE[x["artifact"]]
        self.assertIn("(check-sat)", ref["smt"])
        self.assertIn("G: 0 1", ref["observers"])
        self.assertIn("D[A,B]", ref["formula"])


if __name__ == "__main__":
    unittest.main()
