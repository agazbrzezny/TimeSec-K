import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import aamas_demo, project_import


class GuidedDemoTests(unittest.TestCase):
    def setUp(self):
        # Temporary project directory inside LIB for relative record paths.
        self.tmp = tempfile.TemporaryDirectory(
            prefix=".demo-test-", dir=project_import.LIB
        )
        self.patcher = patch.object(project_import, "PROJECTS", Path(self.tmp.name))
        self.patcher.start()
        self.models = {}

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_bad_request(self):
        for p in (
            {},
            {"case": "../timing"},
            {"case": "shape", "file": "bad"},
            {"case": []},
            "shape",
        ):
            with self.subTest(p=p), self.assertRaises(ValueError):
                aamas_demo.prepare(p, self.models)
        self.assertFalse(self.models)

    def test_compile_all_and_reuse(self):
        for key in aamas_demo.CASES:
            first = aamas_demo.prepare({"case": key}, self.models)
            self.assertEqual(first["status"], "validated")
            self.assertFalse(first["reused"])
            self.assertEqual(first["source_certificate"]["status"], "validated")
            second = aamas_demo.prepare({"case": key}, self.models)
            self.assertTrue(second["reused"])
            self.assertEqual(first["model"], second["model"])
        self.assertEqual(len(self.models), 3)

    def test_reject_modified_fixture(self):
        r = aamas_demo.prepare({"case": "shape"}, self.models)
        folder = project_import.model_dir(r["model"])
        entry, req = aamas_demo.fixture("shape")
        record = self.models[r["model"]]
        # Even if the file is valid JSON and the NTA remains unchanged, the
        # meaning of p76 must not silently change.
        p = folder / "observer_metadata.json"
        m = json.loads(p.read_text())
        m["kp_knowledge"]["properties"]["A:binding:3:2:Nonce#1"] = "p1"
        p.write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError, "atom correspondence"):
            aamas_demo.verify_fixture(folder, record, entry, req)
        new = aamas_demo.prepare({"case": "shape"}, self.models)
        self.assertFalse(new["reused"])
        self.assertNotEqual(new["model"], r["model"])

    def test_hash_pin(self):
        r = aamas_demo.prepare({"case": "timing"}, self.models)
        folder = project_import.model_dir(r["model"])
        entry, req = aamas_demo.fixture("timing")
        record = self.models[r["model"]]
        (folder / "model.nta").write_bytes((folder / "model.nta").read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            aamas_demo.verify_fixture(folder, record, entry, req)


if __name__ == "__main__":
    unittest.main()
