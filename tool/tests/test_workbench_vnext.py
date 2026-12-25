"""Checks typed queries, model inspection, and guarded LLM behavior."""

import unittest, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from formula_input import interpret, examples
from model_inspector import inspect
from app import llm_explain


class FormulaInputTests(unittest.TestCase):
    def test_valid_sstis(self):
        for text, key in [
            ("EF(p1)", "reach"),
            ("EF(p1 & K[A](p1))", "know_good"),
            ("EF(p1 & ¬K[A](p1))", "not_know_good"),
            ("EF(p1 & E[A,B](p1))", "everyone"),
            ("EF(p1 & ¬E[A,B](p1))", "not_everyone"),
            ("EF(p1 & D[A,B](p1))", "distributed"),
            ("EF(p1 & ~D[A,B](p1))", "not_distributed"),
            ("EF(p1 & C[A,B](p1))", "common"),
            ("EF(p1 & ~C[A,B](p1))", "not_common"),
            ("EF(p1 & C2[A,B](p1))", "common_depth2"),
        ]:
            with self.subTest(text=text):
                row = interpret(text, "sstis_sp2sp", "role_flags")
                self.assertEqual(row["formula_key"], key)
                self.assertEqual(
                    row["group"],
                    "AB" if "A,B" in text else "A" if "[A]" in text else "AB",
                )

    def test_curated(self):
        self.assertEqual(
            interpret("EF(p62 & Kbar[A](p61))", "sp2sp")["formula_key"], "fail_good"
        )

    def test_group_variants(self):
        self.assertEqual(
            interpret("EF(p1 & E{A,B}(p1))", "sstis_sp2sp")["formula_key"], "everyone"
        )

    def test_rejects_bad_formula(self):
        for text in [
            "EF(p1 & C(E(p1)))",
            "EG(p1)",
            "EF(p1 & K[C](p1))",
            "EF(p9999)",
            "EF(p1 & ~C[A,B](p2))",
            "",
            "A" * 221,
        ]:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    interpret(text, "sstis_sp2sp")

    def test_reject_incompatible_profile(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            interpret("EF(p1 & C[A,B](p1))", "sstis_sp2sp", "role_ages")

    def test_no_invented_security_meaning(self):
        row = interpret("EF(p1 & E[A,B](p1))", "sstis_sp2sp")
        self.assertIn("first-SEND", row["english"])
        self.assertIn("Neither result alone proves", row["english"])

    def test_llm_requires_optin(self):
        key = os.environ.pop("OPENAI_API_KEY", None)
        try:
            with self.assertRaisesRegex(ValueError, "not configured"):
                llm_explain(interpret("EF(p1)", "sstis_sp2sp"))
        finally:
            if key is not None:
                os.environ["OPENAI_API_KEY"] = key


class ViewerTests(unittest.TestCase):
    def test_all_library_parses(self):
        import json

        root = Path(__file__).resolve().parents[1] / "sstis_library" / "catalog.json"
        records = json.loads(root.read_text())["models"]
        self.assertEqual(len(records), 27)
        for key in records:
            with self.subTest(key=key):
                row = inspect(key)
                self.assertGreater(row["total_automata"], 0)
                self.assertTrue(any(x["type"] == "execution" for x in row["automata"]))
                self.assertTrue(row["automata"][0]["transitions"])

    def test_archive_and_curated(self):
        self.assertEqual(inspect("test1")["total_automata"], 2)
        self.assertGreater(inspect("sp2sp")["total_automata"], 2)

    def test_unknown_model(self):
        with self.assertRaises(ValueError):
            inspect("../../bad")


if __name__ == "__main__":
    unittest.main()
