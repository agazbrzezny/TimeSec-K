"""HTTP integration tests: actual server endpoints (no browser mock)."""

import json, sys, threading, unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from pathlib import Path
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import Handler


class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def get(self, path):
        with urlopen(self.url + path, timeout=10) as r:
            return r.status, json.load(r)

    def test_config_exposes_separate_epistemic_mode(self):
        status, data = self.get("/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(data["group_lab_operators"], ["K_A", "K_B", "E", "D", "C"])
        self.assertIn("know_good", data["formulas"])

    def test_group_not_common_and_explicit_witness(self):
        status, data = self.get(
            "/api/group?scenario=relay&quantum=exact&world=w0&expression=%21C%28accepted%29"
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["expression_result"]["holds"])
        self.assertEqual(data["expression_result"]["details"]["witness"], "w2")
        self.assertEqual(len(data["expression_result"]["details"]["path"]), 2)

    def test_invalid_formula_is_http_400(self):
        with self.assertRaises(HTTPError) as e:
            urlopen(self.url + "/api/group?expression=__import__", timeout=10)
        self.assertEqual(e.exception.code, 400)

    def test_original_protocol_endpoint_still_runs(self):
        req = Request(
            self.url + "/api/run",
            data=json.dumps(
                {
                    "engine": "tis",
                    "profile": "minimal_send_age",
                    "formula": "not_know_good",
                    "quantum": "exact",
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=40) as response:
            data = json.load(response)
        self.assertEqual(data["status"], "sat")
        with urlopen(
            self.url + "/api/artifact/smt/" + data["artifact"], timeout=10
        ) as response:
            smt = response.read()
        self.assertIn(b"(check-sat)", smt)
