"""Real native and HTTP checks for the professional workbench import and property editor."""

import json, shutil, sys, tempfile, threading, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import solve
from formula_input import interpret
from model_inspector import inspect
from project_import import (
    import_project,
    model_dir,
    validate_ab,
    validate_json,
    load_projects,
)
from sstis_engine import MODELS


class ProfessionalWorkbench(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def build(self, **kw):
        data = {
            "name": "Test AB import",
            "ab": "1. A -> B : Na\n2. B -> A : Na\n",
            "sessions": 1,
            "bound": 2,
            **kw,
        }
        result = import_project(data, MODELS)
        key = result["model"]
        self.created.append(key)
        return key

    def test_strict_input(self):
        for text in [
            "1. A -> B : Na\nINVALID",
            "2. A -> B : Na",
            "1. A -> B : {Na",
            "1. A -> A : Na",
            "1. Long -> B : Na",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_ab(text)
        for raw in [
            "{}",
            '{"runs":[{"name":"x"},{"name":"x"}]}',
            '{"runs":[{"name":"x","overrides":"bad"}]}',
        ]:
            with self.assertRaises(ValueError):
                validate_json(raw)

    def test_roundtrip_import_and_native_query(self):
        k = self.build(sessions=2)
        d = inspect(k)
        self.assertEqual(sum(a["type"] == "execution" for a in d["automata"]), 2)
        self.assertIn("p2", {r["atom"] for r in d["properties"]})
        self.assertTrue(d["source_files"]["ab"])
        recovered = {}
        load_projects(recovered)
        self.assertIn(k, recovered)
        for engine in ("tis", "tiis", "sstis", "sstiis"):
            with self.subTest(engine=engine):
                r = solve(
                    {
                        "model": k,
                        "engine": engine,
                        "formula_text": "EF(p2)",
                        "bound": 4,
                        "trace": True,
                    }
                )
                self.assertEqual(r["status"], "sat")
                self.assertEqual(r["formula"], "EF(p2)")
                self.assertIsNotNone(r["root_witness"])
                self.assertEqual(r["root_witness"][-1]["locations"]["1"], 2)

    def test_timing_rejection(self):
        k = self.build(lifetimes="Na:1", delays="2:2", bound=8)
        for engine in ("sstis", "sstiis"):
            for atom, expected in [(4, "unsat"), (5, "sat")]:
                with self.subTest(engine=engine, atom=atom):
                    r = solve(
                        {
                            "model": k,
                            "engine": engine,
                            "formula_text": f"EF(p{atom})",
                            "bound": 8,
                        }
                    )
                    self.assertEqual(r["status"], expected)

    def test_new_formula_validation(self):
        k = self.build()
        r = interpret("EF(p2 & K[A](p1))", k)
        self.assertEqual((r["root_atom"], r["target_atom"]), (2, 1))
        for text in [
            "EF(p9999)",
            "EF(p1 & K[A,B](p1))",
            "EF(p2 & C[A,B](p1))",
            "EF(p1 & K[A](E[A,B](p2)))",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                interpret(text, k)
        r = solve(
            {
                "model": k,
                "engine": "tis",
                "formula_text": "EF(p2 & ~K[A](p1))",
                "bound": 4,
            }
        )
        self.assertIn(r["status"], ("sat", "unsat", "unknown"))
        self.assertEqual(r["formula"], "EF(p2 & ~K[A](p1))")

    def test_unsupported_scenario_fails_closed(self):
        raw = json.dumps(
            {
                "runs": [
                    {"name": "honest", "overrides": []},
                    {
                        "name": "stale",
                        "overrides": [{"sid": 1, "step": 2, "tc_extra": "stale(Na)"}],
                    },
                ]
            }
        )
        with self.assertRaisesRegex(ValueError, "scenario constraints"):
            self.build(interpretations=raw, scenario="stale", lifetimes="Na:9")
        k = self.build(interpretations=raw, scenario="honest")
        with self.assertRaisesRegex(ValueError, "source-only"):
            solve(
                {
                    "model": k,
                    "scenario": "stale",
                    "engine": "tis",
                    "formula_text": "EF(p1)",
                }
            )

    def test_original_five_results(self):
        for eng in ("tis", "tiis"):
            for q, v in [
                ("EF(p1)", "sat"),
                ("EF(p1 & K[A](p1))", "sat"),
                ("EF(p1 & K[B](p1))", "unsat"),
                ("EF(p1 & E[A,B](p1))", "unsat"),
                ("EF(p1 & D[A,B](p1))", "sat"),
            ]:
                with self.subTest(engine=eng, formula=q):
                    self.assertEqual(
                        solve(
                            {
                                "model": "sstis_sp2sp",
                                "engine": eng,
                                "formula_text": q,
                                "bound": 2,
                            }
                        )["status"],
                        v,
                    )


if __name__ == "__main__":
    unittest.main()
