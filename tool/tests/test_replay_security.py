"""Controlled replay experiments: provenance, negative controls and real native results."""

from __future__ import annotations
import copy, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import solve
from sstis_engine import MODELS
from project_import import model_dir, validate_json
from model_inspector import inspect
from scenarios import scenarios
from replay_audit import verify_compiled, audit_events


class ReplaySecurity(unittest.TestCase):
    def test_model_provenance(self):
        for mode in ("honest", "weak", "binding"):
            key = "sstis_replay_" + mode
            r = MODELS[key]
            self.assertTrue(verify_compiled(model_dir(key), r)["verified"])
            d = inspect(key)
            self.assertEqual(d["replay_experiment"], r["replay_experiment"])
            self.assertEqual(sum(a["type"] == "execution" for a in d["automata"]), 2)
            self.assertTrue(
                all(
                    x in {p["atom"] for p in d["properties"]}
                    for x in list(r["replay_experiment"]["properties"].values())
                    + list(r["replay_experiment"]["local_decision_properties"].values())
                )
            )
            self.assertEqual(scenarios(key)["selected"], r["run"])

    def test_original_scenarios_not_silently_substituted(self):
        rows = [
            r
            for r in scenarios("sstis_sp2sp")["scenarios"]
            if r["name"].startswith("replay_")
        ]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertFalse(row["runnable"])
            self.assertIsNone(row["compiled_model"])
            with self.assertRaisesRegex(ValueError, "source-only"):
                solve(
                    {
                        "model": "sstis_sp2sp",
                        "scenario": row["name"],
                        "formula_text": "EF(p1)",
                    }
                )
        for mode in ("honest", "weak", "binding"):
            with self.assertRaisesRegex(ValueError, "dedicated reproducible builder"):
                validate_json(
                    (
                        model_dir("sstis_replay_" + mode) / "interpretations.json"
                    ).read_text()
                )

    def test_reject_tampered_copy(self):
        key = "sstis_replay_weak"
        record = MODELS[key]
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "m"
            shutil.copytree(model_dir(key), folder)
            path = folder / "model.protoc"
            s = path.read_text()
            line = next(x for x in s.splitlines() if "sid=2;step=2;" in x)
            self.assertIn("RND_B#1", line)
            path.write_text(s.replace(line, line.replace("RND_B#1", "RND_B#2")))
            with self.assertRaises(ValueError):
                verify_compiled(folder, record)

    def test_reject_tampered_gate(self):
        key = "sstis_replay_weak"
        record = MODELS[key]
        gate = record["replay_experiment"]["gate"]
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "m"
            shutil.copytree(model_dir(key), folder)
            path = folder / "model.nta"
            s = path.read_text()
            start = s.index("REPLAY_STORE")
            a, b = s[:start], s[start:]
            old = f"transition 1 1 {gate['replay_label']}"
            self.assertIn(old, b)
            path.write_text(
                a + b.replace(old, f"transition 0 1 {gate['replay_label']}", 1)
            )
            with self.assertRaisesRegex(ValueError, "causal"):
                verify_compiled(folder, record)

    def test_reject_wrong_clock_and_extra_reset(self):
        key = "sstis_replay_weak"
        record = MODELS[key]
        for wrong_clock in (True, False):
            with tempfile.TemporaryDirectory() as td:
                folder = Path(td) / "m"
                shutil.copytree(model_dir(key), folder)
                path = folder / "model.nta"
                s = path.read_text()
                start = s.index("# Automaton #2")
                a, b = s[:start], s[start:]
                if wrong_clock:
                    b = b.replace("x2 <= 9", "x3 <= 9", 1).replace(
                        "x2 > 9", "x3 > 9", 1
                    )
                else:
                    b = b.replace(
                        "transition 2 3 8\nreset x1\n",
                        "transition 2 3 8\nreset x1 x2\n",
                        1,
                    )
                self.assertNotEqual(s, a + b)
                path.write_text(a + b)
                with self.assertRaises(ValueError):
                    verify_compiled(folder, record)

    def test_hidden_ground_truth_not_observed(self):
        key = "sstis_replay_weak"
        record = MODELS[key]
        r = record["replay_experiment"]
        d = model_dir(key)
        for profile in ("message", "role_flags", "role_ages", "role_status"):
            for a in ("A", "B"):
                line = next(
                    x
                    for x in (d / (profile + ".obs")).read_text().splitlines()
                    if x.startswith(a + ":")
                )
                seen = {int(i) for i in line.split(":", 1)[1].split("|", 1)[0].split()}
                self.assertNotIn(r["decision_component"], seen)
                self.assertNotIn(r["gate"]["component"], seen)
                self.assertEqual(
                    r["local_decision_component"] in seen,
                    (a, profile) == ("A", "role_status"),
                )
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "m"
            shutil.copytree(d, folder)
            path = folder / "role_status.obs"
            s = path.read_text()
            line = next(x for x in s.splitlines() if x.startswith("A:"))
            path.write_text(s.replace(line, line + " " + str(r["decision_component"])))
            with self.assertRaisesRegex(
                ValueError, "Global challenge-match monitor leaks"
            ):
                verify_compiled(folder, record)

    def test_native_replay_and_negative_witness(self):
        for engine in ("sstis", "sstiis"):
            for mode, field, want in [
                ("honest", "matched_accept_atom", "sat"),
                ("weak", "mismatched_accept_atom", "sat"),
                ("binding", "mismatched_accept_atom", "unsat"),
                ("binding", "binding_reject_atom", "sat"),
            ]:
                with self.subTest(engine=engine, mode=mode, field=field):
                    key = "sstis_replay_" + mode
                    entry = MODELS[key]
                    detail = entry["replay_experiment"]
                    atom = detail["properties"][field]
                    r = solve(
                        {
                            "model": key,
                            "scenario": entry["run"],
                            "engine": engine,
                            "formula_text": f"EF({atom})",
                            "profile": "role_status",
                            "bound": 16,
                            "trace": want == "sat",
                        }
                    )
                    self.assertEqual(r["status"], want)
                    if want == "sat":
                        audit = r["witness_audit"]
                        self.assertEqual(audit["status"], "validated")
                        p = audit["replay_provenance"]
                        self.assertEqual(p["status"], "validated")
                        self.assertEqual(
                            p["actual_challenge"],
                            "RND_A#2" if mode == "honest" else "RND_A#1",
                        )
                        if mode != "honest":
                            self.assertLess(
                                p["capture"]["depth"], p["injection"]["depth"]
                            )
                            corrupt = copy.deepcopy(audit["events"])
                            corrupt = [
                                e
                                for e in corrupt
                                if e["label"] != detail["gate"]["capture_label"]
                            ]
                            with self.assertRaisesRegex(ValueError, "before capture"):
                                audit_events(detail, corrupt, r["root_witness"])
                    else:
                        self.assertFalse(r.get("root_witness"))

    def test_exact_common_rejects_replay_bound16(self):
        key = "sstis_replay_weak"
        atom = MODELS[key]["replay_experiment"]["properties"]["mismatched_accept_atom"]
        with self.assertRaisesRegex(ValueError, "k <= 12"):
            solve(
                {
                    "model": key,
                    "engine": "sstiis",
                    "formula_text": f"EF({atom} & C[A,B]({atom}))",
                    "bound": 16,
                    "profile": "role_status",
                }
            )


if __name__ == "__main__":
    unittest.main()
