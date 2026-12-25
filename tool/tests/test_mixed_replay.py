"""Mixed response prefix: structural, native and finite epistemic tests."""

import json, shutil, sys, tempfile, unittest, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import solve
from sstis_engine import MODELS, model_dir
from mixed_replay_audit import verify_compiled, audit_events
from model_inspector import inspect
from exact_common_finite import exact_check
from project_import import validate_json


class MixedReplay(unittest.TestCase):
    def test_model_structure_and_display(self):
        for mode in ("age", "binding"):
            key = "sstis_mixed_replay_" + mode
            r = MODELS[key]
            d = model_dir(key)
            self.assertTrue(verify_compiled(d, r))
            v = inspect(key)
            self.assertEqual(
                len([x for x in v["messages"] if x["session"] == 2 and x["step"] == 2]),
                2,
            )
            self.assertEqual(set(v["observers"]), {"mixed_decision", "mixed_decoded"})
            self.assertIn(
                "replay delivered fresh",
                next(x["description"] for x in v["properties"] if x["atom"] == "p13"),
            )
            with self.assertRaisesRegex(ValueError, "dedicated reproducible builder"):
                validate_json((d / "interpretations.json").read_text())

    def test_gate_and_clock_tampering(self):
        key = "sstis_mixed_replay_age"
        record = MODELS[key]
        d = model_dir(key)
        for before, after in [
            ("transition 1 1 11", "transition 0 1 11"),
            ("transition 2 6 11\nreset x1", "transition 2 6 11\nreset x1 x2"),
            (
                "transition 6 7 12\nx1 >= 0\nx2 <= 9",
                "transition 6 7 12\nx1 >= 0\nx3 <= 9",
            ),
        ]:
            with self.subTest(before=before), tempfile.TemporaryDirectory() as td:
                dest = Path(td) / "m"
                shutil.copytree(d, dest)
                s = (dest / "model.nta").read_text()
                self.assertIn(before, s)
                s = s.replace(before, after, 1)
                for name in ("model.nta", "source.nta"):
                    (dest / name).write_text(s)
                with self.assertRaises(ValueError):
                    verify_compiled(dest, record)

    def test_no_hidden_oracle(self):
        key = "sstis_mixed_replay_age"
        record = MODELS[key]
        d = model_dir(key)
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "m"
            shutil.copytree(d, dest)
            p = dest / "mixed_decision.obs"
            s = p.read_text()
            line = next(x for x in s.splitlines() if x.startswith("A:"))
            p.write_text(s.replace(line, line + " 3"))
            with self.assertRaisesRegex(ValueError, "Observation leak"):
                verify_compiled(dest, record)

    def test_complete_native_quotient_all_relations(self):
        key = "sstis_mixed_replay_age"
        d = model_dir(key)
        for engine in ("sstis", "sstiis"):
            for profile, want in [
                ("mixed_decision", "sat"),
                ("mixed_decoded", "unsat"),
            ]:
                report = exact_check(
                    d / "model.nta",
                    (d / (profile + ".obs")).read_text(),
                    engine,
                    16,
                    negated=True,
                    proposition=18,
                    allow_bound16=True,
                    operator="KA",
                )
                self.assertEqual(report["status"], want)
                self.assertEqual(len(report["per_depth"]), 17)
                w = report["worlds"]
                inp = (
                    "\n".join(
                        f'{int(x["p"])}\t{int(x["root"])}\t{x["A"]}\t{x["B"]}'
                        for x in w
                    )
                    + "\n"
                )
                for op, expected in [("E", True), ("D", False), ("C", True)]:
                    r = json.loads(
                        subprocess.check_output(
                            [
                                str(ROOT / "bmc_archive/bin/common-knowledge-exact"),
                                "--negated",
                                "--operator",
                                op,
                            ],
                            input=inp,
                            text=True,
                        )
                    )
                    self.assertEqual(r["exists_root"], expected)

    def test_fixed_cut_pair_and_alternative_corruption(self):
        from mixed_pair import pairs

        key = "sstis_mixed_replay_age"
        record = MODELS[key]
        d = model_dir(key)
        for engine in ("sstis", "sstiis"):
            p, _, _ = pairs(
                d / "model.nta",
                (d / "mixed_decision.obs").read_text(),
                engine,
                16,
                record["mixed_experiment"],
            )
            self.assertEqual(p["status"], "sat")
            self.assertEqual(p["witness_status"], "validated")
            broken = [e for e in p["replay"]["events"] if e["label"] != 3]
            with self.assertRaisesRegex(ValueError, "before capture"):
                audit_events(record["mixed_experiment"], broken, p["root_traces"][1])
            p, _, _ = pairs(
                d / "model.nta",
                (d / "mixed_decoded.obs").read_text(),
                engine,
                16,
                record["mixed_experiment"],
            )
            self.assertEqual(p["status"], "unsat")

    def test_exact_common_through_application(self):
        r = solve(
            {
                "model": "sstis_mixed_replay_age",
                "engine": "sstiis",
                "formula_text": "EF(p18 & ~C[A,B](p18))",
                "profile": "mixed_decoded",
                "bound": 16,
            }
        )
        self.assertEqual(r["status"], "sat")
        self.assertTrue(r["exact_bounded_common"])
        self.assertEqual(len(r["per_depth"]), 17)


if __name__ == "__main__":
    unittest.main()
