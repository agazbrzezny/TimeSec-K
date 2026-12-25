"""Local HTTP integration, exact boundary inspection and fail-closed handling."""

import json, shutil, subprocess, sys, threading, unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app
from project_import import model_dir
from kp_affine_api import coordinate_pair, solve_affine
from kp_affine_synthesis import locate, Model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_affine_synthesis import check_task

EXAMPLES = HERE.parent / "examples/kp_affine_synthesis"


class HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        p = json.loads((EXAMPLES / "cross_protocol_request.json").read_text())
        p["key_policy"] = json.dumps(p["key_policy"])
        code, d = cls.post("/api/import", p)
        assert code == 201, d
        cls.model = d["model"]
        cls.req = {
            **json.loads((EXAMPLES / "fixed_request.json").read_text()),
            "model": cls.model,
            "scenario": "honest",
        }
        code, cls.result = cls.post("/api/affine", cls.req)
        assert code == 200 and cls.result["status"] == "complete", cls.result

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        if hasattr(cls, "model"):
            shutil.rmtree(model_dir(cls.model), ignore_errors=True)
            app.SSTIS_MODELS.pop(cls.model, None)

    @classmethod
    def post(cls, path, data, raw=False):
        r = Request(
            cls.url + path,
            data=(data if raw else json.dumps(data)).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(r, timeout=60) as res:
                return res.status, json.load(res)
        except HTTPError as e:
            return e.code, json.load(e)

    def args(self, p):
        return {**self.req, "point": p, "expected_baseline": self.result["baseline"]}

    def test_actual_synthesis_and_hashes(self):
        r = self.result
        self.assertEqual(len(r["cells"]), 77)
        self.assertEqual(r["counts"], {"sat": 386, "unsat": 230, "unknown": 0})
        self.assertEqual(
            r["baseline"]["model_sha256"], app.SSTIS_MODELS[self.model]["model_sha256"]
        )
        old = Model(HERE.parent / "evidence/kp_affine_synthesis_2026-12-06/cross_model")
        m = Model(model_dir(self.model))
        self.assertEqual(m.digest, old.digest)
        self.assertEqual(m.obs_digest, old.obs_digest)
        self.assertEqual(m.source_digest, old.source_digest)
        self.assertEqual(m.meta, old.meta)
        self.assertEqual(r["baseline"]["metadata_sha256"], m.meta_digest)

    def test_exact_boundary_and_witness(self):
        for p, dim, expected in [
            (["3/2", "5/2"], 1, "unsat"),
            (["3/2", "12/5"], 2, "sat"),
            (["3/2", "13/5"], 2, "unsat"),
            (["0", "0"], 0, "unsat"),
        ]:
            code, d = self.post("/api/affine", self.args(p))
            self.assertEqual(code, 200, d)
            self.assertEqual(d["status"], "complete", d)
            self.assertEqual(d["cell"]["dimension"], dim)
            self.assertEqual(d["cell"]["id"], locate(self.result["cells"], p)["id"])
            self.assertEqual(d["representative_agreement"], "validated")
            qs = {q["name"]: q for q in d["result"]["queries"]}
            self.assertEqual(qs["both_cross_age_rejections"]["status"], expected)
            for q in qs.values():
                if q["status"] == "sat":
                    self.assertEqual(
                        q["witness"]["audit"], "exact_guard_reset_check_validated"
                    )
                    self.assertIn("Selected exact point only", q["witness"]["scope"])

    def test_independent_scaled_dbm_at_nonsample_point(self):
        p = ["7/4", "8/3"]
        code, d = self.post("/api/affine", self.args(p))
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "complete", d)
        c = {**d["result"], "id": d["cell"]["id"], "status": "complete"}
        req = self.result["request"]
        r = check_task((model_dir(self.model), req, c, p, True, None, False))
        self.assertEqual(r["queries_checked"], 8)
        self.assertEqual(r["typed_correspondence"], "validated")

    def test_exact_odd_cut(self):
        q = {**self.args(["3/2", "5/2"]), "depth_mode": "exact", "depth": 25}
        code, d = self.post("/api/affine", q)
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "complete", d)
        for x in d["result"]["queries"]:
            if x["status"] == "sat":
                self.assertEqual(len(x["witness"]["actions"]), 12)
                self.assertEqual(x["witness"]["trailing_positive_delay"], "1")

    def test_bad_coordinates(self):
        for p in (
            [1.5, "1"],
            ["1/0", "1"],
            ["6", "1"],
            ["-1", "1"],
            ["1e0", "1"],
            ["1"],
            ["1/2", "2", "3"],
            [True, "0"],
        ):
            code, d = self.post("/api/affine", self.args(p))
            self.assertEqual(code, 400, d)
        self.assertEqual(
            coordinate_pair(["1.5", "2.50"], {"d": 5, "f": 5}), ["3/2", "5/2"]
        )

    def test_invalid_assignments_models_and_formula(self):
        for change in (
            {"model": "../bad"},
            {"scenario": "uncompiled"},
            {"assignments": {"deadline": {"9:9": "d"}, "max_age": {"2:2": "f"}}},
            {"assignments": {"deadline": {"2:2": "d"}, "max_age": {"2:2": "d"}}},
            {"queries": {"x": "EF("}, "goals": {"target": {"x": "sat"}}},
        ):
            code, d = self.post("/api/affine", {**self.req, **change})
            self.assertEqual(code, 400, d)

    def test_limits_and_timeout(self):
        for k in ("max_prefixes", "max_cells"):
            code, d = self.post("/api/affine", {**self.req, k: 1})
            self.assertEqual(code, 200, d)
            self.assertEqual(d["status"], "unknown")
            self.assertNotIn("cells", d)
        with patch(
            "kp_affine_api.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 45),
        ):
            d = solve_affine(
                self.req, app.SSTIS_MODELS, model_dir, app.validate_selected
            )
            self.assertEqual(d["status"], "unknown")
            self.assertNotIn("cells", d)

    def test_baseline_pinning(self):
        q = self.args(["1", "1"])
        q["expected_baseline"] = {**q["expected_baseline"], "metadata_sha256": "0" * 64}
        code, d = self.post("/api/affine", q)
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "unknown")
        self.assertIn("Baseline has changed", d["error"])
        q["expected_baseline"]["model_sha256"] = "0" * 64
        code, d = self.post("/api/affine", q)
        self.assertEqual(code, 400, d)
        q = self.args(["1", "1"])
        del q["expected_baseline"]
        code, d = self.post("/api/affine", q)
        self.assertEqual(code, 400, d)

    def test_duplicate_keys(self):
        raw = json.dumps(self.req)[:-1] + ',"box":{"d":1,"f":1}}'
        code, d = self.post("/api/affine", raw, True)
        self.assertEqual(code, 400, d)
        self.assertIn("Duplicate JSON key", d["error"])

    def test_static_assets(self):
        for path, needle in [
            ("/", "Affine timing synthesis"),
            ("/affine_workbench.js", "/api/affine"),
        ]:
            with urlopen(self.url + path, timeout=5) as res:
                self.assertIn(needle, res.read().decode())


if __name__ == "__main__":
    unittest.main()
