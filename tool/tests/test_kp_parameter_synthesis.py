"""Exact partition coverage, typed template, goal semantics and actual HTTP API."""

import copy, json, random, shutil, subprocess, sys, tempfile, threading, unittest
from fractions import Fraction
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app
from project_import import model_dir
from kp_parameter_synthesis import (
    Model,
    typed_template,
    occurrence_bounds,
    regions,
    locate,
    options,
    synthesize,
    goal_status,
    solve_synthesis,
    strict_json,
    D,
    F,
)
from kp_parameter_sweep import compile_point

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_parameter_synthesis import CASES, request


class Synthesis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = CASES["both_reports"]
        cls.model = Model(cls.folder)
        cls.req = request(cls.folder)
        cls.template = typed_template(cls.model, "2:2")

    def test_exact_rational_partition_signs(self):
        rng = random.Random(197)
        rs = regions(3, 4)
        pts = [
            (Fraction(d, 11), Fraction(f, 7))
            for d, f in [(rng.randrange(101), rng.randrange(101)) for _ in range(500)]
        ]
        pts += [
            (
                Fraction(c["representative"]["deadline"], 13),
                Fraction(c["representative"]["max_age"], 13),
            )
            for c in rs
        ]

        def sign(x):
            return (x > 0) - (x < 0)

        for d, f in pts:
            c = locate(rs, d, f)
            r = c["representative"]
            D0, F0 = r["deadline"], r["max_age"]
            for a in range(-3, 4):
                for b in range(-4, 5):
                    self.assertEqual(sign(a * d + b * f), sign(a * D0 + b * F0))
        self.assertEqual(len(regions(1, 1)), 6)
        for d, f in [(1.0, 2), (True, 1), (-1, 2)]:
            with self.assertRaises(ValueError):
                locate(rs, d, f)
        with self.assertRaises(ValueError):
            regions(200, 200)

    def test_occurrence_bounds_all_models(self):
        for folder in CASES.values():
            m = Model(folder)
            _, rows = typed_template(m, "2:2")
            self.assertEqual(
                occurrence_bounds(m, rows),
                {
                    "deadline": 1,
                    "max_age": 1,
                    "by_execution_component": {"0": [0, 0], "1": [1, 1]},
                },
            )

    def test_typed_template_parameter_identity(self):
        for d, f in [(0, 0), (0, 10000), (10000, 1), (3, 7)]:
            policy = copy.deepcopy(self.model.meta["kp_knowledge"]["key_policy"])
            policy[D]["2:2"] = d
            policy[F]["2:2"] = f
            with tempfile.TemporaryDirectory() as td:
                m = compile_point(self.folder, policy, Path(td))
                self.assertEqual(typed_template(m, "2:2"), self.template)
                self.assertEqual(m.audit["status"], "validated")

    def test_fail_closed_fixed_guard_and_parameter_role(self):
        m = copy.copy(self.model)
        m.out = copy.deepcopy(m.out)
        for key, out in m.out.items():
            hit = False
            for lab, (dst, gs, rs) in out.items():
                if (0, ">=", 0) in gs:
                    out[lab] = (
                        dst,
                        tuple((0, ">=", 1) if g == (0, ">=", 0) else g for g in gs),
                        rs,
                    )
                    hit = True
                    break
            if hit:
                break
        with self.assertRaisesRegex(ValueError, "Nonzero fixed guard"):
            typed_template(m, "2:2")
        m = copy.copy(self.model)
        m.out = copy.deepcopy(m.out)
        for key, out in m.out.items():
            hit = False
            for lab, (dst, gs, rs) in out.items():
                if (2, ">", 5) in gs:
                    out[lab] = (
                        dst,
                        tuple((2, "<=", 5) if g == (2, ">", 5) else g for g in gs),
                        rs,
                    )
                    hit = True
                    break
            if hit:
                break
        with self.assertRaisesRegex(ValueError, "parameter guard"):
            typed_template(m, "2:2")

    def test_goals_no_vacuity_or_unknown_confusion(self):
        q = [
            {"name": "completion", "status": "unsat"},
            {"name": "attack", "status": "unsat"},
        ]
        g = {"completion": "sat", "attack": "unsat"}
        self.assertEqual(goal_status(q, g), "violates")
        q[0]["status"] = "sat"
        self.assertEqual(goal_status(q, g), "meets")
        q[1]["status"] = "unknown"
        self.assertEqual(goal_status(q, g), "unknown")

    def test_complete_real_synthesis_and_no_mutation(self):
        before = {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        r = synthesize(self.folder, self.req)
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["counts"], {"sat": 22, "unsat": 26, "unknown": 0})
        self.assertEqual(
            r["goals"]["available_and_known_old_age_origin"]["meets"],
            ["sector_1_2", "ray_1_1"],
        )
        self.assertEqual(r["goals"]["combined"]["meets"], [])
        self.assertEqual(
            before,
            {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()},
        )
        self.assertTrue(
            all(
                c["typed_correspondence"] == "validated"
                and c["local_audit"] == "validated"
                for c in r["regions"]
            )
        )

    def test_exact_odd_cut_and_witnesses(self):
        r = synthesize(self.folder, request(self.folder, 19))
        self.assertEqual(r["status"], "complete")
        for c in r["regions"]:
            for q in c["queries"]:
                if q["status"] == "sat":
                    self.assertEqual(
                        q["result"]["root_witness"]["native_cut_depth"], 19
                    )
                    self.assertEqual(
                        q["result"]["root_witness"]["audit"]["status"], "validated"
                    )

    def test_failed_region_correspondence_is_unknown(self):
        m = copy.copy(self.model)
        m.obs_digest = "altered"
        with patch("kp_parameter_synthesis.compile_point", return_value=m):
            r = synthesize(self.folder, self.req)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["counts"]["unknown"], 48)
        self.assertTrue(all("correspondence" in c["error"] for c in r["regions"]))

    def test_caps_digest_and_invalid_input(self):
        with self.assertRaisesRegex(ValueError, "Region cap"):
            synthesize(self.folder, self.req, max_regions=5)
        with self.assertRaisesRegex(ValueError, "digest"):
            synthesize(self.folder, self.req, expected_digest="0" * 64)
        r = synthesize(self.folder, {**self.req, "max_zones": 1})
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["counts"]["unknown"], 48)
        self.assertTrue(all(len(v["unknown"]) == 6 for v in r["goals"].values()))
        for change in (
            {"slot": "../bad"},
            {"queries": []},
            {"goals": {}},
            {"goals": {"x": {"missing": "sat"}}},
            {"goals": {"x": {"normal_completion": "unknown"}}},
            {"depth": 1},
            {"trace": 1},
            {"max_zones": True},
            {"extra": 1},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                options({**self.req, **change})
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            strict_json('{"queries":{"q":"EF(p1)","q":"EF(p2)"}}')
        with self.assertRaisesRegex(ValueError, "Undeclared"):
            synthesize(
                self.folder,
                {
                    **self.req,
                    "queries": {"x": "EF(p9999)"},
                    "goals": {"x": {"x": "sat"}},
                },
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
                HERE.parent / "examples/kp_received_age/nonce_both_request.json"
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
            **request(CASES["nonce_both"]),
            "model": self.model,
            "scenario": "honest",
        }

    def test_real_api_and_registered_digest(self):
        n = len(app.SSTIS_MODELS)
        code, d = self.post("/api/synthesis", self.args())
        self.assertEqual(code, 200, d)
        self.assertEqual(d["status"], "complete")
        self.assertEqual(len(d["regions"]), 6)
        self.assertEqual(len(app.SSTIS_MODELS), n)
        self.assertEqual(
            d["baseline"]["model_sha256"], app.SSTIS_MODELS[self.model]["model_sha256"]
        )
        self.assertEqual(
            len(d["goals"]["available_replay_rejected_and_known"]["meets"]), 3
        )

    def test_bad_requests_limits_and_timeout(self):
        q = self.args()
        code, d = self.post("/api/synthesis", {**q, "max_zones": 1})
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "partial")
        self.assertEqual(d["counts"]["unknown"], 36)
        for change in (
            {"model": "../bad"},
            {"scenario": "uncompiled"},
            {"slot": "1:2"},
            {"goals": {"x": {"normal_completion": "maybe"}}},
        ):
            code, d = self.post("/api/synthesis", {**q, **change})
            self.assertEqual(code, 400, d)
        with patch(
            "kp_parameter_synthesis.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 45),
        ):
            d = solve_synthesis(q, app.SSTIS_MODELS, model_dir, app.validate_selected)
            self.assertEqual(d["status"], "unknown")
            self.assertNotIn("regions", d)

    def test_duplicate_keys_http(self):
        raw = json.dumps(self.args())
        raw = raw[:-1] + ',"slot":"2:2"}'
        q = Request(
            self.url + "/api/synthesis",
            data=raw.encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as err:
            urlopen(q, timeout=5)
        self.assertEqual(err.exception.code, 400)
        self.assertIn("Duplicate JSON key", json.load(err.exception)["error"])

    def test_static_assets(self):
        for path, needle in [
            ("/", "Exact timing synthesis"),
            ("/parameter_sweep.js", "/api/synthesis"),
        ]:
            with urlopen(self.url + path, timeout=5) as res:
                self.assertIn(needle, res.read().decode())


if __name__ == "__main__":
    unittest.main()
