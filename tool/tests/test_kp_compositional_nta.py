import copy, json, os, unittest
from pathlib import Path
from kp_compositional_nta import compile_compositional, validate, ParsedCompositional
from kp_nta_bridge import (
    compile_source,
    compare_native,
    native_available,
    digest,
    native_formula,
)
from kp_timed_lab_api import checked_source, preset, call
from kp_segment_generator import generate


class Compositional(unittest.TestCase):
    def test_graphs_all_cuts_and_partitions(self):
        for name in (
            "segment_shape",
            "segment_nonce",
            "segment_shape_nonce",
            "segment_nonce_shape",
            "independent_shape",
            "independent_nonce",
            "timing",
            "fresh",
            "binding",
            "five",
        ):
            with self.subTest(name=name):
                s = checked_source(preset(name)["source"])
                b = compile_compositional(s)
                r = validate(s, b)
                old = compile_source(s)["metadata"]
                r["old_location_counts"] = old["location_counts"]
                r["old_edge_count"] = len(old["events"]) * len(old["location_counts"])
                print("FACTOR_VALIDATION", name, json.dumps(r), flush=True)

    def test_two_sessions_four_bindings(self):
        s = checked_source(generate(2, 2))
        b = compile_compositional(s)
        r = validate(s, b)
        self.assertEqual(r["discrete_worlds"], 2401)
        self.assertEqual(r["location_counts"][:2], [49, 49])
        self.assertEqual(r["timed_worlds"], 1849)
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            compile_source(s)
        print("FACTOR_VALIDATION four_bindings", json.dumps(r), flush=True)

    def test_scaling_caps(self):
        b = compile_compositional(checked_source(generate(3, 2)))
        m = b["metadata"]
        self.assertEqual(m["location_counts"][:3], [49, 49, 13])
        print(
            "FACTOR_EXPORT three_sessions",
            json.dumps(
                {
                    k: m[k]
                    for k in (
                        "location_counts",
                        "edge_counts",
                        "observer_abstract_states",
                    )
                }
            ),
            flush=True,
        )
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            compile_compositional(checked_source(generate(4, 2)), max_abstract=500)

    def test_determinism_api_and_corruption(self):
        req = preset("independent_shape")["source"]
        s = checked_source(req)
        b = compile_compositional(s)
        self.assertEqual(
            b["metadata"], compile_compositional(checked_source(req))["metadata"]
        )
        self.assertEqual(b["text"], compile_compositional(s)["text"])
        r = call({"operation": "nta", "source": req, "nta_mode": "compositional"})
        self.assertEqual(r["model"], b["text"])
        self.assertEqual(len(r["components"]), 5)
        self.assertEqual(r["components"][1]["name"], "Session 2 execution")
        self.assertEqual(
            call({"operation": "nta", "source": req})["components"][0]["name"],
            "Execution product",
        )
        self.assertEqual(
            call({"operation": "nta", "source": req, "nta_mode": "bad"})["status"],
            "unknown",
        )
        self.assertIn(
            b["metadata"]["atom_rewrite"]["p1"],
            native_formula(s, "EF(K[A](p1))", b["metadata"]["atom_rewrite"])[0],
        )
        bad = copy.deepcopy(b)
        bad["text"] = bad["text"].replace("x0 <= 5", "x0 <= 4", 1)
        self.assertNotEqual(bad["text"], b["text"])
        bad["metadata"]["model_sha256"] = digest(bad["text"])
        with self.assertRaisesRegex(ValueError, "transition mismatch"):
            validate(s, bad)
        bad = copy.deepcopy(b)
        bad["observers"] = bad["observers"].replace("A: 2", "A: 3")
        bad["metadata"]["observers_sha256"] = digest(bad["observers"])
        with self.assertRaisesRegex(ValueError, "Observer map mismatch"):
            ParsedCompositional(bad)

    @unittest.skipUnless(
        native_available() and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in native test",
    )
    def test_native(self):
        # Fresh native output is a run log, not a tracked fixture: write it to the git-ignored results/ tree.
        out = Path(__file__).resolve().parents[2] / "results/kp_compositional_native"
        out.mkdir(parents=True, exist_ok=True)
        results = []
        for name, f, k, expected in [
            ("fresh", "EF(p1)", 8, "sat"),
            ("fresh", "EF(p1)", 0, "unsat"),
            ("segment_shape", "EF(p11 & p12)", 16, "sat"),
            ("segment_shape", "EF(p11 & p12)", 14, "unsat"),
            ("independent_shape", "EF(p10 & p11)", 16, "sat"),
            ("independent_shape", "EF(p2 & ~K[B](p2))", 6, "unsat"),
            ("segment_shape", "EF(p2 & ~K[B](p2))", 6, "sat"),
            ("segment_shape", "EF(p2 & K[B](p2))", 6, "unsat"),
        ]:
            with self.subTest(name=name, f=f, k=k):
                s = checked_source(preset(name)["source"])
                b = compile_compositional(s)
                r = compare_native(s, f, k, compiled=b, timeout_ms=12000)
                results.append({"model": name, **r})
                (out / "native_results.json").write_text(json.dumps(results, indent=2))
                print(
                    "FACTOR_NATIVE",
                    name,
                    f,
                    k,
                    r["source_status"],
                    r["native_status"],
                    r["witness_status"],
                    flush=True,
                )
                self.assertEqual(r["source_status"], expected)
                self.assertEqual(r["status"], "complete")
                self.assertEqual(r["native_status"], expected)
                self.assertEqual(
                    r["witness_status"],
                    "validated" if expected == "sat" else "not_applicable",
                )


if __name__ == "__main__":
    unittest.main()
