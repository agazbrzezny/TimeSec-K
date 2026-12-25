"""Strict parameter-only structure, fail-closed limits and real HTTP API."""

import copy, json, shutil, sys, tempfile, threading, unittest, subprocess
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app
from project_import import model_dir
from kp_parameter_sweep import (
    Model,
    options,
    signature,
    compile_point,
    evaluate,
    solve_sweep,
    D,
    F,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_parameter_sweep import BASE, REPORTS, req


class Sweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = REPORTS
        cls.base = Model(cls.folder)
        cls.signature = signature(cls.base, "2:2")

    def args(self):
        return req(
            self.folder,
            ["EF(p17)", "EF(p9)", "EF(p26 & ~K[A](p26))"],
            (0, 1, 3),
            (0, 1, 3),
        )

    def test_validated_only_threshold_mutation(self):
        for d, f in ((0, 0), (1, 3), (3, 1), (10000, 1)):
            with tempfile.TemporaryDirectory() as td:
                policy = copy.deepcopy(self.base.meta["kp_knowledge"]["key_policy"])
                policy[D]["2:2"] = d
                policy[F]["2:2"] = f
                m = compile_point(self.folder, policy, Path(td))
                self.assertEqual(signature(m, "2:2"), self.signature)
                self.assertEqual(m.audit["status"], "validated")

    def test_changes_other_than_selected_constants_not_erased(self):
        m = copy.copy(self.base)
        m.meta = copy.deepcopy(m.meta)
        m.meta["kp_knowledge"]["key_policy"]["description"] = "unrelated change"
        self.assertNotEqual(signature(m, "2:2"), self.signature)
        m = copy.copy(self.base)
        m.text = m.text.replace("x0 >= 0", "x0 >= 1", 1)
        self.assertNotEqual(signature(m, "2:2"), self.signature)
        m = copy.copy(self.base)
        m.text = m.text.replace("x2 <= 5", "x2 <= 4", 1)
        with self.assertRaisesRegex(ValueError, "guard constant"):
            signature(m, "2:2")

    def test_invalid_slot_and_model_digest(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            evaluate(self.folder, self.args(), "0" * 64)
        with self.assertRaisesRegex(ValueError, "both timing checks"):
            evaluate(self.folder, {**self.args(), "slot": "1:2"}, self.base.digest)

    def test_validation(self):
        for change in (
            {"deadlines": [True]},
            {"ages": [1.1]},
            {"ages": [2, 1]},
            {"ages": [1, 1]},
            {"ages": []},
            {"ages": [0, 1, 2, 3, 4, 5]},
            {"ages": [10001]},
            {"ages": [-1]},
            {"slot": "../../bad"},
            {"queries": ["EF(EF(p17))"]},
            {"queries": ["EF(p17)"] * 9},
            {"depth": 1},
            {"depth_mode": "exact", "depth": True},
            {"max_zones": True},
            {"trace": 1},
            {"extra": 1},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                options({**self.args(), **change})
        for f in ("EF(p9999)", "EF(K[A,B](p17))", "EF(C[S](p17))"):
            with self.assertRaises(ValueError):
                evaluate(self.folder, {**self.args(), "queries": [f]}, self.base.digest)

    def test_point_identity_failure_is_unknown(self):
        other = copy.copy(self.base)
        other.obs_digest = "altered"
        with patch("kp_parameter_sweep.compile_point", return_value=other):
            r = evaluate(
                self.folder,
                {**self.args(), "deadlines": [0], "ages": [0]},
                self.base.digest,
            )
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["counts"]["unknown"], 3)
        self.assertIn("correspondence", r["cells"][0]["error"])

    def test_no_mutation_and_limits(self):
        before = {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        r = evaluate(self.folder, {**self.args(), "max_zones": 1}, self.base.digest)
        self.assertEqual(r["counts"], {"sat": 0, "unsat": 0, "unknown": 27})
        self.assertTrue(all(c["status"] == "unknown" for c in r["cells"]))
        self.assertEqual(
            before,
            {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()},
        )


class HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        p = json.loads(
            (
                HERE.parent / "examples/kp_received_age/shape_both_request.json"
            ).read_text()
        )
        p["key_policy"] = json.dumps(p["key_policy"])
        code, d = cls.post("/api/import", p)
        assert code == 201, d
        cls.model = d["model"]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        if hasattr(cls, "model"):
            shutil.rmtree(model_dir(cls.model), ignore_errors=True)
            app.SSTIS_MODELS.pop(cls.model, None)

    @classmethod
    def post(cls, path, data):
        r = Request(
            cls.url + path,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(r, timeout=60) as res:
                return res.status, json.load(res)
        except HTTPError as e:
            return e.code, json.load(e)

    def args(self):
        return {
            **req(
                BASE / "shape_both",
                ["EF(p17)", "EF(p9)", "EF(p25)"],
                (0, 1, 3),
                (0, 1, 3),
            ),
            "model": self.model,
        }

    def test_grid_and_audits(self):
        n = len(app.SSTIS_MODELS)
        code, d = self.post("/api/sweep", self.args())
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "complete")
        self.assertEqual(len(d["cells"]), 9)
        self.assertEqual(len(app.SSTIS_MODELS), n)
        for c in d["cells"]:
            a, b = c["deadline"], c["max_age"]
            self.assertEqual(
                [x["status"] for x in c["queries"]],
                ["sat" if a > 0 and b > 0 else "unsat"] * 2
                + ["sat" if a > b else "unsat"],
            )
            self.assertEqual(c["structural_correspondence"], "validated")
            self.assertEqual(c["local_audit"], "validated")
            for q in c["queries"]:
                if q["status"] == "sat":
                    self.assertEqual(
                        q["result"]["root_witness"]["audit"]["status"], "validated"
                    )

    def test_exact_baseline_cell_matches_dbm(self):
        q = {
            **self.args(),
            "deadlines": [5],
            "ages": [5],
            "depth_mode": "exact",
            "depth": 19,
        }
        _, d = self.post("/api/sweep", q)
        c = d["cells"][0]
        self.assertEqual(c["model_sha256"], d["baseline"]["model_sha256"])
        for x in c["queries"]:
            _, v = self.post(
                "/api/dbm",
                {
                    "model": self.model,
                    "scenario": "honest",
                    "formula_text": x["formula"],
                    "depth_mode": "exact",
                    "depth": 19,
                    "trace": False,
                    "max_zones": 20000,
                },
            )
            self.assertEqual(x["status"], v["status"])
            self.assertEqual(
                x["result"]["satisfying_root_count"],
                v["result"]["satisfying_root_count"],
            )
            if x["status"] == "sat":
                self.assertEqual(x["result"]["root_witness"]["native_cut_depth"], 19)

    def test_limits_and_bad_requests(self):
        q = {**self.args(), "max_zones": 1}
        code, d = self.post("/api/sweep", q)
        self.assertEqual(code, 200)
        self.assertEqual(d["counts"]["unknown"], 27)
        for change in (
            {"model": "../bad"},
            {"scenario": "uncompiled"},
            {"slot": "1:2"},
            {"ages": [1, 0]},
        ):
            code, d = self.post("/api/sweep", {**self.args(), **change})
            self.assertEqual(code, 400, d)
        with patch(
            "kp_parameter_sweep.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 45),
        ):
            d = solve_sweep(q, app.SSTIS_MODELS, model_dir, app.validate_selected)
            self.assertEqual(d["status"], "unknown")
            self.assertNotIn("cells", d)

    def test_static_assets(self):
        for path, needle in [
            ("/", "Timing parameter sweep"),
            ("/parameter_sweep.js", "createParameterSweep"),
        ]:
            with urlopen(self.url + path, timeout=5) as res:
                self.assertIn(needle, res.read().decode())


if __name__ == "__main__":
    unittest.main()
