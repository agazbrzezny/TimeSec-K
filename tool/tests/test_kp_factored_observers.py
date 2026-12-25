import copy, json, os, unittest
from pathlib import Path
from kp_factored_observers import compile_factored
from kp_compositional_nta import validate, compile_compositional, ParsedCompositional
from kp_nta_bridge import compare_native, native_available, digest
from kp_timed_lab_api import checked_source, preset, call
from kp_segment_generator import generate


class FactoredObservers(unittest.TestCase):
    def test_graphs_all_cuts_and_partitions(self):
        for name in (
            "fresh",
            "segment_shape",
            "segment_nonce",
            "segment_shape_nonce",
            "segment_nonce_shape",
            "independent_shape",
            "independent_nonce",
            "timing",
            "binding",
            "five",
        ):
            with self.subTest(name=name):
                s = checked_source(preset(name)["source"])
                b = compile_factored(s)
                r = validate(s, b)
                old = compile_compositional(s)["metadata"]
                r.update(
                    old_location_counts=old["location_counts"],
                    old_edge_count=sum(old["edge_counts"]),
                    dense_edge_count=b["metadata"]["dense_edge_count"],
                )
                print("OBSERVER_VALIDATION", name, json.dumps(r), flush=True)

    def test_dense_sparse_and_two_sessions_four_bindings(self):
        s = checked_source(generate(2, 2))
        b = compile_factored(s)
        r = validate(s, b)
        self.assertEqual(r["discrete_worlds"], 2401)
        self.assertEqual(r["timed_worlds"], 1849)
        old = compile_compositional(s)["metadata"]
        r.update(
            old_location_counts=old["location_counts"],
            old_edge_count=sum(old["edge_counts"]),
            dense_edge_count=b["metadata"]["dense_edge_count"],
        )
        print("OBSERVER_VALIDATION four_bindings", json.dumps(r), flush=True)
        s = checked_source(preset("independent_shape")["source"])
        dense = compile_factored(s, sparse=False)
        d = validate(s, dense)
        sparse = compile_factored(s)
        q = validate(s, sparse)
        self.assertEqual(d["location_counts"], q["location_counts"])
        self.assertEqual(d["timed_edges"], q["timed_edges"])
        self.assertLess(sum(q["edge_counts"]), sum(d["edge_counts"]))

    def test_compile_scaling_and_caps(self):
        for n in range(1, 6):
            s = checked_source(generate(n, min(n, 3)))
            b = compile_factored(s)
            m = b["metadata"]
            self.assertLessEqual(max(m["location_counts"][n:]), 5)
            self.assertEqual(len(m["agents"]), 3)
            self.assertTrue(
                all(m["sync_anchor"] in cs for cs in m["participants"].values())
            )
            print(
                "OBSERVER_SCALE",
                n,
                json.dumps(
                    {
                        k: m[k]
                        for k in (
                            "location_counts",
                            "edge_counts",
                            "dense_edge_count",
                            "clock_count",
                            "max_actions",
                        )
                    }
                ),
                flush=True,
            )
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            compile_factored(checked_source(generate(1, 1)), max_edges=5)
        with self.assertRaisesRegex(ValueError, "cap exceeded"):
            compile_factored(checked_source(generate(1, 1)), max_locations=1)

    def test_api_determinism_and_tampered_export(self):
        req = preset("independent_shape")["source"]
        s = checked_source(req)
        b = compile_factored(s)
        self.assertEqual(b["metadata"], compile_factored(s)["metadata"])
        self.assertEqual(b["text"], compile_factored(s)["text"])
        r = call({"operation": "nta", "source": req, "nta_mode": "factored"})
        self.assertEqual(r["model"], b["text"])
        self.assertTrue(r["metadata"]["observer_factorisation"])
        self.assertIn("Agent A", r["components"][2]["name"])
        self.assertEqual(
            call({"operation": "nta", "source": req})["components"][0]["name"],
            "Execution product",
        )
        bad = copy.deepcopy(b)
        bad["text"] = bad["text"].replace("x0 <= 5", "x0 <= 4", 1)
        self.assertNotEqual(bad["text"], b["text"])
        bad["metadata"]["model_sha256"] = digest(bad["text"])
        with self.assertRaisesRegex(ValueError, "transition mismatch"):
            validate(s, bad)
        bad = copy.deepcopy(b)
        bad["observers"] = bad["observers"].replace("A: 2 ", "A: ")
        bad["metadata"]["observers_sha256"] = digest(bad["observers"])
        with self.assertRaisesRegex(ValueError, "Observer map mismatch"):
            ParsedCompositional(bad)

    def test_fixed_target_atom(self):
        req = copy.deepcopy(preset("fresh")["source"])
        req["key_policy"]["target_term"] = "A"
        s = checked_source(req)
        b = compile_factored(s)
        self.assertIn(
            0,
            ParsedCompositional(b).atoms((0,) * len(b["metadata"]["location_counts"])),
        )
        validate(s, b)

    @unittest.skipUnless(
        native_available() and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in native test",
    )
    def test_native(self):
        # Fresh native output is a run log, not a tracked fixture: write it to the git-ignored results/ tree.
        out = (
            Path(__file__).resolve().parents[2] / "results/kp_factored_observers_native"
        )
        out.mkdir(parents=True, exist_ok=True)
        results = []
        for name, f, k in [
            ("fresh", "EF(p1)", 8),
            ("fresh", "EF(p1)", 0),
            ("fresh", "EF(K[A](p1))", 8),
            ("fresh", "EF(D[A,B](p1))", 8),
            ("fresh", "EF(E[A,B](p1))", 8),
            ("segment_shape", "EF(p2 & ~K[B](p2))", 6),
            ("segment_shape", "EF(p2 & K[B](p2))", 6),
            ("independent_shape", "EF(p10 & p11)", 16),
            ("segment_nonce", "EF(p11 & p12)", 16),
        ]:
            s = checked_source(preset(name)["source"])
            b = compile_factored(s)
            r = compare_native(s, f, k, compiled=b, timeout_ms=6000)
            results.append({"model": name, **r})
            (out / "native_results.json").write_text(json.dumps(results, indent=2))
            print(
                "OBSERVER_NATIVE",
                name,
                f,
                k,
                r["source_status"],
                r["native_status"],
                r["witness_status"],
                flush=True,
            )
            if r["native_status"] in ("sat", "unsat"):
                self.assertTrue(r["agreement"])
                self.assertEqual(
                    r["witness_status"],
                    "validated" if r["native_status"] == "sat" else "not_applicable",
                )
        self.assertTrue(all(r["status"] == "complete" for r in results[:4]))
        self.assertTrue(
            any(
                r["native_status"] == "sat" and r["witness_status"] == "validated"
                for r in results
            )
        )


if __name__ == "__main__":
    unittest.main()
