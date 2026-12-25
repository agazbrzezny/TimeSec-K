"""Malformed requests are answered with a reason, and a copy without the
optional C++ engines says how to build them.

The cases come from a run in which every request of the interface was sent
with one field damaged at a time.
"""

import http.client, json, sys, threading, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import Handler
from native_status import EnginesNotBuilt


class RequestValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def post(self, path, body):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            c.request(
                "POST", path, body=data, headers={"Content-Type": "application/json"}
            )
            r = c.getresponse()
            return r.status, json.loads(r.read().decode())
        finally:
            c.close()

    def test_fields_of_the_wrong_type_are_rejected_with_a_reason(self):
        good = {
            "model": "sstis_sp2sp",
            "profile": "role_flags",
            "formula_text": "EF(p1)",
        }
        for path in ("/api/run", "/api/interpret"):
            for key in good:
                for bad in ({}, [], [[]], 7, None, True):
                    with self.subTest(path=path, key=key, bad=bad):
                        status, answer = self.post(path, {**good, key: bad})
                        self.assertEqual(status, 400)
                        self.assertIn("must be a string", answer["error"])

    def test_bodies_that_are_not_a_json_object_are_rejected(self):
        for path in ("/api/run", "/api/timed-lab", "/api/demo-prepare", "/api/import"):
            for body in (b"{not json", b"[1, 2]", b'"text"'):
                with self.subTest(path=path, body=body):
                    status, answer = self.post(path, body)
                    self.assertEqual(status, 400)
                    self.assertTrue(answer["error"])

    def test_a_copy_without_engines_says_how_to_build_them(self):
        with mock.patch("app.solve", side_effect=EnginesNotBuilt()):
            status, answer = self.post(
                "/api/run",
                {
                    "model": "sstis_sp2sp",
                    "profile": "role_flags",
                    "formula_text": "EF(p1)",
                },
            )
        self.assertEqual(status, 503)
        self.assertIs(answer["engines_missing"], True)
        self.assertIn("make native", answer["error"])


if __name__ == "__main__":
    unittest.main()
