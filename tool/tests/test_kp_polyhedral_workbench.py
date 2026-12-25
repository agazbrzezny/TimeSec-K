"""Independent section geometry and real HTTP integration."""

import itertools, json, shutil, subprocess, sys, threading, unittest
from pathlib import Path
from fractions import Fraction as Q
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app
from project_import import model_dir
from kp_polyhedral_api import solve_polyhedral
from kp_polyhedral_slice import section
from kp_polyhedral_synthesis import locate, point
from kp_affine_synthesis import arrangement as arrangement2, contains

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_polyhedral_synthesis import REQUEST, check_task

EVIDENCE = (
    HERE.parent
    / "evidence/kp_polyhedral_synthesis_2026-12-06/three_parameter_result.json"
)
IMPORT = HERE.parent / "examples/kp_affine_synthesis/cross_protocol_request.json"


class Geometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = json.loads(EVIDENCE.read_text())
        cls.planes = cls.result["certificate"]["classification_planes"]
        cls.box = cls.result["request"]["box"]

    def test_exact_sections_against_independent_2d_arrangement(self):
        r = self.result
        checked = mesh = 0
        counts = {}
        for raw in (
            "0",
            "1/7",
            "1/2",
            "1",
            "5/4",
            "3/2",
            "7/4",
            "2",
            "9/4",
            "5/2",
            "11/4",
            "3",
        ):
            g = Q(raw)
            s = section(r["cells"], self.planes, self.box, raw)
            planes = sorted({(a, b, c * g + h) for a, b, c, h in self.planes if a or b})
            v = arrangement2(planes, self.box, 5000)
            want = {frozenset(vv) for vv in v}
            got = {
                frozenset(tuple(point(p)[:2]) for p in c["closure_vertices"])
                for c in s["cells"]
            }
            self.assertEqual(want, got, raw)
            for c in s["cells"]:
                self.assertEqual(locate(r, c["representative"])["id"], c["id"])
                self.assertTrue(
                    contains(
                        tuple(tuple(point(p)[:2]) for p in c["closure_vertices"]),
                        tuple(point(c["representative"])[:2]),
                    )
                )
                checked += 1
            for i, j in itertools.product(range(11), repeat=2):
                p = (Q(i, 2), Q(j, 2))
                hits = [
                    c["id"]
                    for c in s["cells"]
                    if contains(
                        tuple(tuple(point(v)[:2]) for v in c["closure_vertices"]), p
                    )
                ]
                self.assertEqual(hits, [locate(r, [*p, g])["id"]])
                mesh += 1
            counts[raw] = s["cell_count"]
        print(
            "SECTION AUDIT:",
            json.dumps(
                {"sections": counts, "cells_checked": checked, "mesh_points": mesh}
            ),
            flush=True,
        )

    def test_invalid_section(self):
        for v in ("-1", "4", "1/0", 1.0, True):
            with self.assertRaises((ValueError, ZeroDivisionError)):
                section(self.result["cells"], self.planes, self.box, v)


class HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        p = json.loads(IMPORT.read_text())
        p["key_policy"] = json.dumps(p["key_policy"])
        code, d = cls.post("/api/import", p)
        assert code == 201, d
        cls.model = d["model"]
        cls.req = {
            **json.loads(REQUEST.read_text()),
            "model": cls.model,
            "scenario": "honest",
        }
        code, cls.result = cls.post("/api/polyhedral", cls.req)
        assert code == 200 and cls.result["status"] == "complete", str(cls.result)[:300]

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

    def args(self, **kwargs):
        return {**self.req, "expected_baseline": self.result["baseline"], **kwargs}

    def test_synthesis_matches_previous_evidence(self):
        r = self.result
        old = json.loads(EVIDENCE.read_text())
        self.assertEqual(r["certificate"], old["certificate"])
        self.assertEqual(r["counts"], {"sat": 2166, "unsat": 1522, "unknown": 0})
        self.assertEqual(r["cells"], old["cells"])
        self.assertEqual(r["slice"]["cell_count"], 77)
        self.assertEqual(
            r["baseline"]["model_sha256"], app.SSTIS_MODELS[self.model]["model_sha256"]
        )

    def test_real_sections(self):
        for g, n in [("1.5", 99), ("2", 37), ("0", 37)]:
            code, r = self.post("/api/polyhedral", self.args(section_g=g))
            self.assertEqual(code, 200, r)
            self.assertEqual(r["status"], "complete", r)
            self.assertEqual(r["slice"]["cell_count"], n)
            self.assertEqual(
                r["slice"],
                section(
                    self.result["cells"],
                    self.result["certificate"]["classification_planes"],
                    self.req["box"],
                    g,
                ),
            )
            self.assertEqual(r["baseline"], self.result["baseline"])

    def test_points_boundary_and_nonsample(self):
        for p, want in [
            (["3/2", "5/2", "1"], "unsat"),
            (["3/2", "12/5", "1"], "sat"),
            (["3/2", "5/2", "1/2"], "sat"),
            (["7/4", "8/3", "5/7"], "sat"),
        ]:
            code, r = self.post("/api/polyhedral", self.args(point=p))
            self.assertEqual(code, 200, r)
            self.assertEqual(r["status"], "complete", r)
            self.assertEqual(r["representative_agreement"], "validated")
            self.assertEqual(r["cell"]["id"], locate(self.result, p)["id"])
            self.assertIn(r["cell"]["id"], [c["id"] for c in r["slice"]["cells"]])
            qs = {q["name"]: q for q in r["result"]["queries"]}
            self.assertEqual(qs["both_cross_age_rejections"]["status"], want)
            for q in qs.values():
                if q["status"] == "sat":
                    self.assertEqual(
                        q["witness"]["audit"], "exact_guard_reset_check_validated"
                    )
                    self.assertIn("Selected exact point only", q["witness"]["scope"])
            if p[-1] == "5/7":
                ref = check_task(
                    (
                        model_dir(self.model),
                        self.result["request"],
                        {**r["result"], "status": "complete", "id": r["cell"]["id"]},
                        None,
                        p,
                    )
                )
                self.assertEqual(ref["queries_checked"], 8)
                print("INDEPENDENT API POINT:", json.dumps(ref), flush=True)

    def test_bad_requests(self):
        for q in [
            self.args(section_g="1/0"),
            self.args(section_g=1.5),
            self.args(section_g="4"),
            self.args(point=["1", "2"]),
            self.args(point=["1", "2", "-1"]),
            self.args(point=["1", "2", "1"], section_g="1"),
            {**self.req, "section_g": "1"},
            {
                **self.req,
                "assignments": {
                    "deadline": {"2:2": "d"},
                    "max_age": {"2:2": "f", "9:9": "g"},
                },
            },
        ]:
            code, r = self.post("/api/polyhedral", q)
            self.assertEqual(code, 400, r)
        code, r = self.post(
            "/api/polyhedral",
            json.dumps(self.req)[:-1] + ',"box":{"d":1,"f":1,"g":1}}',
            True,
        )
        self.assertEqual(code, 400, r)

    def test_pinned_baseline(self):
        bad = {**self.result["baseline"], "metadata_sha256": "0" * 64}
        for x in ({"section_g": "1"}, {"point": ["1", "1", "1"]}):
            code, r = self.post(
                "/api/polyhedral", self.args(**x) | {"expected_baseline": bad}
            )
            self.assertEqual(code, 200, r)
            self.assertEqual(r["status"], "unknown")
            self.assertIn("Baseline has changed", r["error"])

    def test_limits_and_timeout(self):
        for k in ("max_prefixes", "max_cells"):
            code, r = self.post("/api/polyhedral", {**self.req, k: 1})
            self.assertEqual(code, 200, r)
            self.assertEqual(r["status"], "unknown")
            self.assertNotIn("cells", r)
        with patch(
            "kp_polyhedral_api.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 45),
        ):
            r = solve_polyhedral(
                self.req, app.SSTIS_MODELS, model_dir, app.validate_selected
            )
            self.assertEqual(r["status"], "unknown")
            self.assertNotIn("cells", r)

    def test_static_assets(self):
        for path, needle in [
            ("/", "Three parameters (d, f, g)"),
            ("/affine_workbench.js", "/api/polyhedral"),
        ]:
            with urlopen(self.url + path, timeout=5) as r:
                self.assertIn(needle, r.read().decode())


if __name__ == "__main__":
    unittest.main()
