"""The interface fonts are local files served from a fixed list."""

import http.client, re, sys, threading, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import FONT_FILES, Handler


class StaticFonts(unittest.TestCase):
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

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("GET", path)
            r = c.getresponse()
            return r.status, r.getheader("Content-Type"), r.read()
        finally:
            c.close()

    def test_every_listed_font_is_served_as_woff2(self):
        for name in sorted(FONT_FILES):
            with self.subTest(font=name):
                status, content_type, body = self.get("/fonts/" + name)
                self.assertEqual((status, content_type), (200, "font/woff2"))
                self.assertEqual(body[:4], b"wOF2")

    def test_stylesheets_reference_only_listed_local_fonts(self):
        for sheet in ("demo.css", "style.css", "studio.css", "timed_lab.css"):
            text = (ROOT / "web" / sheet).read_text(encoding="utf-8")
            urls = re.findall(r"url\(\s*['\"]?([^'\")]+)", text)
            with self.subTest(sheet=sheet):
                self.assertTrue(all(u.startswith("/fonts/") for u in urls), urls)
                self.assertLessEqual({u[len("/fonts/") :] for u in urls}, FONT_FILES)

    def test_license_texts_ship_with_the_fonts(self):
        for name in ("OFL-Libertinus.txt", "OFL-Inconsolata.txt", "README.md"):
            self.assertTrue((ROOT / "web/fonts" / name).is_file(), name)

    def test_nothing_else_is_reachable_under_fonts(self):
        for path in (
            "/fonts/README.md",
            "/fonts/",
            "/fonts/../app.py",
            "/fonts/x.woff2",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)


if __name__ == "__main__":
    unittest.main()
