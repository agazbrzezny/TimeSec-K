"""Regression for native C1/C2 group epistemic unfoldings (never exact C_G).

These tests cover BOTH C++ TIS/TIIS generators and actual libz3 decisions.
Synthetic 2-agent chain has E_G p at the root but not the 2-step unfolding:
worlds w00 ->_A w01 ->_B w11, where p is false at w11.
Original .nta transitions produce the 3 epistemic worlds at bound k=4.
"""

import json, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sstis_engine import solve_sstis, compile_query
from archive_engine import solve_archive


class CdepthNativeTests(unittest.TestCase):
    def test_symbolic_backend_both_engines_and_polarities(self):
        expected = {
            "common_depth1": "unsat",
            "not_common_depth1": "sat",
            "common_depth2": "unsat",
            "not_common_depth2": "sat",
        }
        for engine in ("tis", "tiis"):
            for key, status in expected.items():
                with self.subTest(engine=engine, formula=key):
                    result = solve_sstis(
                        {
                            "model": "sstis_sp2sp",
                            "engine": engine,
                            "formula": key,
                            "group": "AB",
                            "profile": "role_flags",
                        },
                        {},
                        threading.Lock(),
                    )
                    self.assertEqual(result["status"], status)
                    self.assertEqual(
                        result["common_depth"], 1 if key.endswith("depth1") else 2
                    )
                    self.assertIn(
                        "C" + str(result["common_depth"]) + "[A,B]", result["formula"]
                    )
                    self.assertGreater(result["smt_bytes"], 20000)

    def test_two_step_counterexample_on_native_nta(self):
        src = ROOT / "tests/fixtures/c2_chain"
        for engine in ("smtreach4tis", "smtreach4tiis"):
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as td:
                dest = Path(td)
                shutil.copyfile(src / "model.nta", dest / "model.nta")
                shutil.copyfile(src / "agents.obs", dest / "agents.obs")
                # Important: --only-last would exclude the initial world; the example
                # explicitly checks E=true and C2=false at its first reachable state.
                (dest / "query.efo").write_text(
                    "EF(p1 & C1[A,B](p1) & ~C2[A,B](p1))\nend\n"
                )
                exe = ROOT / "bmc_archive/bin" / f"{engine}-K-archive"
                p = subprocess.run(
                    [str(exe), "--k-agent-map", "agents.obs", "model", "query", "4"],
                    cwd=td,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(p.returncode, 0, p.stderr[-800:])
                smt = dest / "model-k4.smt"
                self.assertTrue(smt.is_file())
                self.assertIn("(forall", smt.read_text())
                solver = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "solver_worker.py"),
                        str(smt),
                        str(dest / "solver.txt"),
                    ],
                    capture_output=True,
                    text=True,
                    cwd=td,
                    timeout=30,
                )
                self.assertEqual(solver.returncode, 0, solver.stderr)
                self.assertEqual(json.loads(solver.stdout)["status"], "sat")

    def test_fail_closed_and_legacy_operators(self):
        self.assertIn("C[A,B]", compile_query("common", "AB")[0])
        with self.assertRaises(ValueError):
            compile_query("common_depth2", "A")
        with self.assertRaises(ValueError):
            compile_query("common_depth1", "B")
        for key in (
            "everyone",
            "not_everyone",
            "distributed",
            "not_distributed",
            "know_good",
            "not_know_good",
        ):
            self.assertIn("p1", compile_query(key, "AB")[0])
        for k in ("common_depth1", "common_depth2"):
            output = solve_archive(
                {"model": "test1", "engine": "tis", "formula": k, "group": "AB"},
                {},
                threading.Lock(),
            )
            self.assertEqual(output["status"], "sat")


if __name__ == "__main__":
    unittest.main()
