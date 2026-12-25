import copy, json, os, unittest
from kp_nta_bridge import (
    compile_source,
    validate_compilation,
    compare_native,
    native_available,
    digest,
)
from kp_timed_lab_api import checked_source, preset, call
from kp_segment_generator import generate


class BridgeTests(unittest.TestCase):
    def test_graphs_all_cuts_and_observation_partitions(self):
        for name in (
            "segment_shape",
            "segment_nonce",
            "segment_shape_nonce",
            "segment_nonce_shape",
            "independent_shape",
            "independent_nonce",
            "timing",
            "fresh",
        ):
            s = checked_source(preset(name)["source"])
            b = compile_source(s)
            r = validate_compilation(s, b, prefix_oracle=True)
            self.assertEqual(r["status"], "validated")
            print("NTA_VALIDATION", name, json.dumps(r), flush=True)

    def test_guard_and_observation_corruption_rejected(self):
        s = checked_source(generate())
        b = compile_source(s)
        bad = copy.deepcopy(b)
        bad["text"] = bad["text"].replace("x0 <= 5", "x0 <= 4", 1)
        self.assertNotEqual(bad["text"], b["text"])
        bad["metadata"]["model_sha256"] = digest(bad["text"])
        with self.assertRaisesRegex(ValueError, "Guard/reset mismatch"):
            validate_compilation(s, bad)
        bad = copy.deepcopy(b)
        bad["observers"] = bad["observers"].replace("A: 1", "A: 2")
        bad["metadata"]["observers_sha256"] = digest(bad["observers"])
        with self.assertRaisesRegex(ValueError, "observer map"):
            validate_compilation(s, bad)
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            compile_source(s, max_states=2)

    def test_export_deterministic_and_api(self):
        req = generate()
        s = checked_source(req)
        b = compile_source(s)
        c = compile_source(checked_source(req))
        self.assertEqual(b["text"], c["text"])
        self.assertEqual(b["metadata"], c["metadata"])
        r = call({"operation": "nta", "source": req})
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["model"], b["text"])
        self.assertEqual(r["observers"], b["observers"])
        self.assertEqual(len(r["components"]), 4)
        for f in (
            "EF(C[A,B](p1))",
            "EF(K[A](K[B](p1)))",
            "EF(D[A,B](p1) & D[A,I](p1))",
            "EF(p9999)",
        ):
            self.assertEqual(
                call(
                    {
                        "operation": "compare_native",
                        "source": req,
                        "formula": f,
                        "depth": 3,
                    }
                )["status"],
                "unknown",
            )
        self.assertEqual(
            call({"operation": "compare_native", "source": req, "formula": "EF(p1)"})[
                "status"
            ],
            "unknown",
        )

    @unittest.skipUnless(
        native_available() and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in C++/SMT integration; build first",
    )
    def test_actual_cpp(self):
        s = checked_source(generate())
        b = compile_source(s)
        for f, k in [
            ("EF(p11 & p12)", 16),
            ("EF(p11 & p12)", 14),
            ("EF(p1)", 14),
            ("EF(p2 & ~K[B](p2))", 6),
            ("EF(p2 & K[B](p2))", 6),
        ]:
            r = compare_native(s, f, k, compiled=b)
            self.assertTrue(r["agreement"])
            self.assertEqual(r["status"], "complete")
            self.assertIn(r["witness_status"], ("validated", "not_applicable"))
            print(
                "NATIVE_VALIDATION",
                f,
                k,
                r["native_status"],
                r["witness_status"],
                flush=True,
            )


if __name__ == "__main__":
    unittest.main()
