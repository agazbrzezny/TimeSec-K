"""HTTP regression for the independent symbolic Workbench endpoint."""

import json, shutil, sys, threading, unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import subprocess

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app
from project_import import model_dir
from kp_dbm_api import solve_dbm


class DBMApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        payload = json.loads(
            (
                HERE.parent
                / "evidence/kp_live_clocks_2026-12-05/large_shape/request.json"
            ).read_text()
        )
        payload["key_policy"] = json.dumps(payload["key_policy"])
        cls.model = cls.post("/api/import", payload)[1]["model"]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        if hasattr(cls, "model"):
            shutil.rmtree(model_dir(cls.model))
            app.SSTIS_MODELS.pop(cls.model, None)

    @classmethod
    def post(cls, path, data):
        req = Request(
            cls.url + path,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=60) as r:
                return r.status, json.load(r)
        except HTTPError as e:
            return e.code, json.load(e)

    def args(self):
        return dict(
            model=self.model,
            scenario="honest",
            formula_text="EF(E[A,B](p76) & ~C[A,B](p76))",
            depth_mode="all",
            trace=True,
        )

    def test_full_common_counterexample(self):
        code, d = self.post("/api/dbm", self.args())
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "sat")
        r = d["result"]
        self.assertEqual(r["world_count"], 2430)
        self.assertEqual(r["satisfying_root_count"], 162)
        self.assertEqual(
            d["analysis"]["model_sha256"],
            json.loads(
                (
                    HERE.parent
                    / "evidence/kp_epistemic_partitions_2026-12-06/distinction.json"
                ).read_text()
            )["model_sha256"],
        )
        p = r["epistemic_counterexamples"][0]
        self.assertEqual(p["equal_observers"], [["A"], ["B"]])
        self.assertEqual([w["child_holds"] for w in p["worlds"]], [True, True, False])
        self.assertEqual(r["root_witness"]["audit"]["status"], "validated")
        self.assertEqual(p["falsifying_witness"]["audit"]["status"], "validated")

    def test_exact_odd_nested_and_root_depth(self):
        req = {
            **self.args(),
            "depth_mode": "exact",
            "depth": 27,
            "formula_text": "EF(p54 & ~K[A](K[B](p146)))",
        }
        code, d = self.post("/api/dbm", req)
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "sat")
        self.assertEqual(d["result"]["root_witness"]["native_cut_depth"], 27)
        self.assertEqual(d["result"]["root_witness"]["audit"]["status"], "validated")

    def test_unsat_factivity(self):
        code, d = self.post(
            "/api/dbm",
            {**self.args(), "formula_text": "EF(K[A](p76) & ~p76)", "trace": False},
        )
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "unsat")
        self.assertEqual(d["result"]["satisfying_root_count"], 0)
        self.assertEqual(d["result"]["world_count"], 2430)

    def test_limits_fail_closed(self):
        code, d = self.post("/api/dbm", {**self.args(), "max_zones": 1})
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "unknown")
        self.assertNotIn("result", d)
        self.assertIn("cap", d["error"])
        with patch(
            "kp_dbm_api.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 45),
        ):
            d = solve_dbm(
                self.args(), app.SSTIS_MODELS, model_dir, app.validate_selected
            )
            self.assertEqual(d["status"], "unknown")
            self.assertIn("time limit", d["error"])

    def test_invalid_requests(self):
        for bad in (
            {"model": "../bad"},
            {"model": "sstis_sp2sp"},
            {"scenario": "uncompiled"},
            {"formula_text": "EF(EF(p76))"},
            {"depth_mode": "exact", "depth": True},
            {"depth_mode": "all", "depth": 2},
            {"max_zones": True},
            {"profile": "role_ages"},
        ):
            with self.subTest(bad=bad):
                code, d = self.post("/api/dbm", {**self.args(), **bad})
                self.assertEqual(code, 400)
                self.assertNotIn("result", d)

    def test_static_assets_and_legacy_parser_separate(self):
        for path, needle in [("/", "Verify · DBM"), ("/dbm.js", "createDBMWorkbench")]:
            with urlopen(self.url + path, timeout=5) as r:
                self.assertIn(needle, r.read().decode())
        code, d = self.post(
            "/api/interpret",
            {"model": "sstis_sp2sp", "profile": "role_flags", "formula_text": "EF(p1)"},
        )
        self.assertEqual(code, 200)


if __name__ == "__main__":
    unittest.main()
