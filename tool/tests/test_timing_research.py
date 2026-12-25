"""Native regressions, source ownership, independently replayed timing witnesses."""

from __future__ import annotations
import copy, json, sys, tempfile, subprocess, shutil, unittest, collections, hashlib
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "native/tests"))
from app import solve
from sstis_engine import MODELS, LIB
from project_import import import_project, model_dir
from scenario_tools import classify, select_stale
from scenarios import scenarios
from model_inspector import inspect
from trace_audit import audit_root
from regression_native_epistemic_sp2sp_v47 import z3_solve


class TimingResearch(unittest.TestCase):
    def test_source_inventory_and_selection(self):
        count = collections.Counter()
        sources = 0
        for path in (LIB / "source_benchmarks").glob("*/*.json"):
            sources += 1
            for row in json.loads(path.read_text())["runs"]:
                count[classify(row)[0]] += 1
        self.assertEqual(sources, 21)
        self.assertEqual(sum(count.values()), 253)
        self.assertEqual(
            count, {"reference": 21, "pure_stale": 2, "active": 194, "active_timed": 36}
        )
        ref = scenarios("sstis_sp2sp")
        s = next(x for x in ref["scenarios"] if x["name"] == "stale_rnd_a_delivery")
        self.assertEqual(s["compiled_model"], "sstis_timing_stale_a")
        self.assertFalse(s["runnable"])
        with self.assertRaises(ValueError):
            solve(
                {
                    "model": "sstis_sp2sp",
                    "scenario": s["name"],
                    "formula_text": "EF(p1)",
                }
            )
        for key in (
            "sstis_timing_control",
            "sstis_timing_stale_a",
            "sstis_timing_stale_b",
        ):
            r = MODELS[key]
            self.assertTrue(r["observation_audit"]["checked"])
            self.assertEqual(len(r["outcomes"]), 4)
            self.assertEqual(len(inspect(key)["outcomes"]), 4)
            self.assertIn("role_status", inspect(key)["observers"])
            self.assertEqual(
                hashlib.sha256((LIB / r["interpretations"]).read_bytes()).hexdigest(),
                r["source_sha256"]["json"],
            )

    def test_parallel_guards_all_four_executables(self):
        base = "network\nclocks 1\nautomaton\nlocation 0\nend\nlocation 1\nend\n{edges}\nvaluation\n0 0\n1 1\nend\nend\nend\n"
        for exe in [
            *ROOT.glob("native/bin/*-K"),
            *ROOT.glob("bmc_archive/bin/*-K-archive"),
        ]:
            for mode in ("forward", "reverse", "different_reset"):
                with (
                    self.subTest(exe=exe.name, mode=mode),
                    tempfile.TemporaryDirectory() as td,
                ):
                    p = Path(td)
                    edges = [
                        "transition 0 1 1\nx0 > 0\nend",
                        "transition 0 1 1\nx0 < 0\nend",
                    ]
                    if mode == "reverse":
                        edges.reverse()
                    if mode == "different_reset":
                        edges[1] = edges[1].replace("\nend", "\nreset x0\nend")
                    (p / "m.nta").write_text(base.format(edges="\n".join(edges)))
                    (p / "q.efo").write_text("EF(p1)\nend\n")
                    r = subprocess.run(
                        [str(exe), "--only-last", str(p / "m"), str(p / "q"), "2"],
                        capture_output=True,
                        text=True,
                        timeout=10,
                    )
                    if mode == "different_reset":
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn("different reset sets", r.stderr)
                    else:
                        self.assertEqual(r.returncode, 0, r.stderr)
                        self.assertEqual(
                            z3_solve((p / "m-k2.smt").read_text(), timeout=3000)[0],
                            "sat",
                        )
        self.assertEqual(
            len(
                [
                    *ROOT.glob("native/bin/*-K"),
                    *ROOT.glob("bmc_archive/bin/*-K-archive"),
                ]
            ),
            4,
        )

    def test_stale_delivery_both_engines_and_replay(self):
        for engine in ("sstis", "sstiis"):
            for model in ("sstis_timing_stale_a", "sstis_timing_stale_b"):
                entry = MODELS[model]
                t = entry["scenario_target"]
                for field, want in [
                    ("accepted_atom", "unsat"),
                    ("rejected_atom", "sat"),
                ]:
                    with self.subTest(engine=engine, model=model, field=field):
                        r = solve(
                            {
                                "model": model,
                                "engine": engine,
                                "scenario": entry["run"],
                                "profile": "role_status",
                                "bound": entry["bound"],
                                "formula_text": f"EF({t[field]})",
                                "trace": want == "sat",
                            }
                        )
                        self.assertEqual(r["status"], want)
                        if want == "sat":
                            self.assertEqual(r["witness_audit"]["status"], "validated")
                            e = next(
                                x
                                for x in r["witness_audit"]["events"]
                                if x["label"] == t["fail_label"]
                            )
                            self.assertGreaterEqual(
                                Fraction(e["age"]), Fraction(t["lifetime"] + 1)
                            )
                            # Corrupt the recorded delay, while retaining the same selected labels.
                            rows = copy.deepcopy(r["root_witness"])
                            for step in rows[1:]:
                                if any(step["actions"].values()):
                                    continue
                                step["time_value"] = "0.01"
                            folder = model_dir(model)
                            bad = audit_root(
                                folder / "model.nta",
                                rows,
                                engine,
                                int(t[field][1:]),
                                json.loads(
                                    (folder / "observer_metadata.json").read_text()
                                ),
                            )
                            self.assertEqual(bad["status"], "not_validated")

    def test_reference_outcomes_and_observation_difference(self):
        for engine in ("sstis", "sstiis"):
            for atom in ("p69", "p70"):
                self.assertEqual(
                    solve(
                        {
                            "model": "sstis_timing_control",
                            "engine": engine,
                            "profile": "role_status",
                            "bound": 8,
                            "formula_text": f"EF({atom})",
                        }
                    )["status"],
                    "sat",
                )
            for profile, want in [("role_flags", "sat"), ("role_status", "unsat")]:
                with self.subTest(engine=engine, profile=profile):
                    r = solve(
                        {
                            "model": "sstis_timing_control",
                            "engine": engine,
                            "profile": profile,
                            "bound": 8,
                            "formula_text": "EF(p70 & ~K[A](p70))",
                        }
                    )
                    self.assertEqual(r["status"], want)

    def test_custom_stale_import_and_restrictions(self):
        run = {
            "name": "late",
            "overrides": [
                {"sid": 1, "step": 2, "kind": "honest", "tc_extra": "stale(Na)"}
            ],
        }
        for bad in ({}, {"Nb": 9}):
            with self.assertRaises(ValueError):
                select_stale(run, 1, 2, bad)
        cross = copy.deepcopy(run)
        cross["overrides"][0]["tc_extra"] = "stale(Na#2)"
        with self.assertRaises(ValueError):
            select_stale(cross, 2, 2, {"Na": 9})
        data = {
            "name": "User stale test",
            "ab": "1. A -> B : Na\n2. B -> A : Na\n",
            "interpretations": json.dumps({"runs": [run]}),
            "scenario": "late",
            "sessions": 1,
            "bound": 8,
            "lifetimes": "Na:1",
            "compile_stale": True,
        }
        result = import_project(data, MODELS)
        key = result["model"]
        try:
            t = result["record"]["scenario_target"]
            r = solve(
                {
                    "model": key,
                    "scenario": "late",
                    "engine": "sstiis",
                    "profile": "role_status",
                    "bound": 8,
                    "formula_text": f"EF({t['rejected_atom']})",
                    "trace": True,
                }
            )
            self.assertEqual(r["status"], "sat")
            self.assertEqual(r["witness_audit"]["status"], "validated")
            self.assertEqual(
                solve(
                    {
                        "model": key,
                        "scenario": "late",
                        "engine": "sstiis",
                        "profile": "role_status",
                        "bound": 8,
                        "formula_text": f"EF({t['accepted_atom']})",
                    }
                )["status"],
                "unsat",
            )
        finally:
            shutil.rmtree(model_dir(key), ignore_errors=True)
            MODELS.pop(key, None)


if __name__ == "__main__":
    unittest.main()
