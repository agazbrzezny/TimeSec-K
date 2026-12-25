"""Reproducible checks for the new controlled SP2SP core."""

import shutil, tempfile, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import solve
from sstis_engine import MODELS, model_dir
from model_inspector import inspect
from full_core_audit import verify_compiled, audit_events
from core_discrete_check import check
from formula_input import interpret
from project_import import validate_json


class FullCore(unittest.TestCase):
    def test_model_structure_and_property_semantics(self):
        for p in ("age", "b_binding", "both_binding"):
            key = "sstis_full_core_" + p
            r = MODELS[key]
            d = model_dir(key)
            self.assertTrue(verify_compiled(d, r))
            v = inspect(key)
            self.assertEqual(
                len([a for a in v["automata"] if a["type"] == "execution"]), 2
            )
            self.assertEqual({m["step"] for m in v["messages"]}, {1, 2, 3})
            self.assertEqual(set(v["observers"]), {"core_decision", "core_decoded"})
            self.assertIn(
                "Both accepted",
                next(x["description"] for x in v["properties"] if x["atom"] == "p32"),
            )
            self.assertIn(
                "Both accepted", interpret("EF(p32)", key, "core_decision")["english"]
            )
            with self.assertRaisesRegex(ValueError, "dedicated reproducible builder"):
                validate_json((d / "interpretations.json").read_text())

    def test_no_hidden_oracle(self):
        key = "sstis_full_core_age"
        r = MODELS[key]
        d = model_dir(key)
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "m"
            shutil.copytree(d, folder)
            p = folder / "core_decision.obs"
            p.write_text(p.read_text().replace("A: 5 7", "A: 3 5 7"))
            with self.assertRaisesRegex(ValueError, "Observation leak"):
                verify_compiled(folder, r)

    def test_corrupted_guards_rejected(self):
        key = "sstis_full_core_age"
        r = MODELS[key]
        d = model_dir(key)
        for old, new in [
            ("transition 1 1 14", "transition 0 1 14"),
            ("transition 3 6 14\nreset x1", "transition 3 6 14\nreset x1 x2"),
            (
                "transition 8 9 21\nx1 >= 0\nx4 <= 9",
                "transition 8 9 21\nx1 >= 0\nx5 <= 9",
            ),
        ]:
            with self.subTest(old=old), tempfile.TemporaryDirectory() as td:
                folder = Path(td) / "m"
                shutil.copytree(d, folder)
                s = (folder / "model.nta").read_text()
                self.assertIn(old, s)
                for name in ("model.nta", "source.nta"):
                    (folder / name).write_text(s.replace(old, new, 1))
                with self.assertRaises(ValueError):
                    verify_compiled(folder, r)

    def test_discrete_overapproximation(self):
        d = model_dir("sstis_full_core_age")
        for p, agent, atom, expected in [
            ("core_decision", "A", 27, "inconclusive"),
            ("core_decoded", "A", 27, "no_counterpair"),
            ("core_decoded", "B", 32, "no_counterpair"),
            ("core_decoded", "A", 32, "inconclusive"),
        ]:
            with self.subTest(p=p, agent=agent, atom=atom):
                r = check(
                    d / "model.nta", (d / (p + ".obs")).read_text(), atom, atom, agent
                )
                self.assertTrue(r["complete"])
                self.assertEqual(r["states"], 117)
                self.assertEqual(r["status"], expected)

    def test_native_agreement_and_trace(self):
        for e in ("sstis", "sstiis"):
            for policy, atom, expected in [
                ("age", 33, "sat"),
                ("b_binding", 33, "unsat"),
                ("both_binding", 30, "sat"),
            ]:
                key = "sstis_full_core_" + policy
                r = solve(
                    {
                        "model": key,
                        "engine": e,
                        "formula_text": f"EF(p{atom})",
                        "profile": "core_decision",
                        "bound": 20,
                        "trace": expected == "sat",
                    }
                )
                self.assertEqual(r["status"], expected)
                if expected == "sat":
                    self.assertEqual(r["witness_audit"]["status"], "validated")
                    w = r["witness_audit"]
                    self.assertEqual(w["replay_provenance"]["branch"], "replay")
                    with self.assertRaisesRegex(ValueError, "before capture"):
                        audit_events(
                            MODELS[key]["full_core_experiment"],
                            [x for x in w["events"] if x["label"] != 3],
                            r["root_witness"],
                        )

    def test_fixed_cut_and_prefix_sweep(self):
        p = {
            "model": "sstis_full_core_both_binding",
            "engine": "sstiis",
            "formula_text": "EF(p30)",
            "profile": "core_decision",
            "bound": 24,
            "trace": True,
        }
        self.assertEqual(solve(p)["status"], "unsat")
        r = solve({**p, "depth_mode": "within"})
        self.assertEqual(r["status"], "sat")
        self.assertEqual(r["checked_depth"], 16)
        self.assertEqual(r["witness_audit"]["status"], "validated")
        self.assertEqual([x["depth"] for x in r["depth_results"]], list(range(17)))

    def test_scope_and_invalid_depth_mode(self):
        p = {
            "model": "sstis_full_core_age",
            "engine": "sstiis",
            "formula_text": "EF(p27 & ~K[A](p27))",
            "profile": "core_decision",
            "bound": 20,
        }
        with self.assertRaisesRegex(ValueError, "only for EF"):
            solve({**p, "depth_mode": "within"})
        with self.assertRaisesRegex(ValueError, "k <= 20"):
            solve({**p, "bound": 21, "formula_text": "EF(p27 & C[A,B](p27))"})


if __name__ == "__main__":
    unittest.main()
