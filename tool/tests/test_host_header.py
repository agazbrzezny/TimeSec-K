"""The local service answers only requests addressed to it by a local name.

Regression test for DNS rebinding: a foreign page whose domain resolves to
127.0.0.1 sends same-origin requests, so the Origin check passes, but the Host
header still carries the foreign name.
"""

import http.client, json, sys, threading, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import Handler


class HostHeader(unittest.TestCase):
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

    def request(self, method, path, host, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest(method, path, skip_host=True)
            if host is not None:
                c.putheader("Host", host)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            data = body.encode() if body is not None else b""
            if body is not None:
                c.putheader("Content-Length", str(len(data)))
            c.endheaders(data if body is not None else None)
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def test_local_names_are_served(self):
        for host in (
            f"127.0.0.1:{self.port}",
            f"localhost:{self.port}",
            f"LOCALHOST:{self.port}",
            f"[::1]:{self.port}",
        ):
            with self.subTest(host=host):
                self.assertEqual(self.request("GET", "/demo.css", host)[0], 200)

    def test_foreign_missing_or_wrong_port_host_is_rejected(self):
        for host in (
            f"evil.example:{self.port}",
            "evil.example",
            f"127.0.0.1.evil.example:{self.port}",
            f"127.0.0.1:{self.port+1}",
            "127.0.0.1",
            f"127.0.0.1:{self.port}:1",
            "",
            None,
        ):
            with self.subTest(host=host):
                status, raw = self.request("GET", "/api/config", host)
                self.assertEqual(status, 403)
                self.assertIn("Host header", json.loads(raw)["error"])
                # Static assets are refused as well, not only API routes.
                self.assertEqual(self.request("GET", "/", host)[0], 403)

    def test_rebinding_shaped_post_is_rejected_before_any_work(self):
        # Origin equals Host, exactly as after DNS rebinding; the former Origin check accepted this.
        host = f"evil.example:{self.port}"
        status, raw = self.request(
            "POST",
            "/api/interpret",
            host,
            body=json.dumps({"formula_text": "EF(p1)"}),
            headers={"Content-Type": "application/json", "Origin": "http://" + host},
        )
        self.assertEqual(status, 403)
        self.assertIn("Host header", json.loads(raw)["error"])

    def test_local_cross_origin_post_is_still_rejected(self):
        status, raw = self.request(
            "POST",
            "/api/interpret",
            f"127.0.0.1:{self.port}",
            body="{}",
            headers={
                "Content-Type": "application/json",
                "Origin": "http://evil.example",
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("Cross-origin", json.loads(raw)["error"])

    def test_explicitly_allowed_name(self):
        host = f"lab.example:{self.port}"
        self.assertEqual(self.request("GET", "/demo.css", host)[0], 403)
        previous = Handler.extra_hosts
        Handler.extra_hosts = frozenset({"lab.example"})
        try:
            self.assertEqual(self.request("GET", "/demo.css", host)[0], 200)
        finally:
            Handler.extra_hosts = previous
        self.assertEqual(self.request("GET", "/demo.css", host)[0], 403)


if __name__ == "__main__":
    unittest.main()
