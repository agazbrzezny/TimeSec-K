"""Release-gate tests: result provenance, epistemic scope and exact boundaries."""

import copy, json, os, unittest
from unittest.mock import patch
from kp_timed_lab_api import call, preset, checked_source
from kp_source_nd import synthesize, at_point, synthesis_identity
from kp_native_point import check_point
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, path_for, schedule, verify_schedule
from kp_epistemic_partitions import parse
from kp_nta_bridge import compare_native, native_available
from test_kp_timed_evidence import oracle


class ReleaseAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = preset("segment_shape")
        cls.source = p["source"]
        cls.req = p["synthesis"]
        cls.result = synthesize(cls.source, cls.req)

    def test_synthesis_identity(self):
        s, q, r = self.source, self.req, self.result
        self.assertEqual(r["identity"], synthesis_identity(s, q))
        self.assertEqual(
            at_point(s, {**q, "trace": True}, [1, 1, 1], result=r)["region_agreement"],
            "validated",
        )
        # Same formula and same point verdict do not establish provenance.
        for altered in (
            {**s, "name": "different artifact"},
            preset("segment_nonce")["source"],
        ):
            with self.assertRaisesRegex(ValueError, "source/configuration mismatch"):
                at_point(altered, q, [0, 0, 0], result=r)
            with self.assertRaisesRegex(ValueError, "source/configuration mismatch"):
                check_point(altered, q, [0, 0, 0], "normal", cut=0, result=r)
        q2 = copy.deepcopy(q)
        q2["box"]["d1"] = 6
        with self.assertRaisesRegex(ValueError, "source/configuration mismatch"):
            at_point(s, q2, [1, 1, 1], result=r)
        old = copy.deepcopy(r)
        del old["identity"]
        with self.assertRaisesRegex(ValueError, "missing identity"):
            at_point(s, q, [1, 1, 1], result=old)

    def test_result_request_snapshot(self):
        q = copy.deepcopy(self.req)
        r = synthesize(self.source, q)
        q["box"]["d1"] = 9
        self.assertEqual(r["request"]["box"]["d1"], 5)
        with self.assertRaises(ValueError):
            at_point(self.source, q, [1, 1, 1], result=r)

    def test_query_scope_metadata(self):
        s = preset("nested_one")["source"]
        v = call({"operation": "vocabulary", "source": s})
        self.assertEqual(v["status"], "complete")
        for depth, want, roots, alts in [
            (None, "sat", "all_reachable", "all_reachable"),
            (0, "unsat", "exact_action_cut", "up_to_action_cut"),
            (2, "sat", "exact_action_cut", "up_to_action_cut"),
        ]:
            r = call(
                {"operation": "query", "source": s, "formula": "EF(p1)", "depth": depth}
            )
            self.assertEqual(
                (
                    r["status"],
                    r["root_scope"],
                    r["alternative_scope"],
                    r["source_sha256"],
                ),
                (want, roots, alts, v["source_sha256"]),
            )
        # The inherited 'bound' is metadata, not the cut for this engine.
        r = call(
            {
                "operation": "query",
                "source": {**s, "bound": 0},
                "formula": "EF(p1)",
                "depth": None,
            }
        )
        self.assertEqual(r["status"], "sat")

    def test_epistemic_invariants_and_time_partition(self):
        count = 0
        certs = 0
        models = 0
        for name in ("nested_one", "segment_shape", "segment_nonce", "timing"):
            src = checked_source(preset(name)["source"])
            g = explore(src)
            full = explore(src, project_clocks=False)
            self.assertEqual(g["layers"], full["layers"])
            self.assertEqual(g["edges"], full["edges"])
            for k, states in g["layers"].items():
                for state in states:
                    rows, end = schedule(src, path_for(g, k, state))
                    self.assertEqual(verify_schedule(src, rows), end)
                    self.assertEqual(end, state)
                    certs += 1
            for depth in (None, 0, min(6, max(g["layers"])), max(g["layers"])):
                a = Analysis(src, g["layers"], depth)
                ref = oracle(a.worlds, src.agents)
                ev = lambda f: a.index.evaluate(parse("EF(" + f + ")"))
                for p in a.vocabulary:
                    atom = "p" + str(p)
                    for f in (
                        f"K[A]({atom})",
                        f"K[A](K[A]({atom}))",
                        f"K[A](~K[A]({atom}))",
                        f"E[A,B]({atom})",
                        f"D[A,B]({atom})",
                        f"C[A,B]({atom})",
                        f"~K[A]({atom})",
                    ):
                        got = ev(f)
                        self.assertEqual(got, ref(parse("EF(" + f + ")")))
                        count += len(a.states)
                    self.assertLessEqual(ev(f"C[A,B]({atom})"), ev(f"E[A,B]({atom})"))
                    self.assertLessEqual(ev(f"E[A,B]({atom})"), ev(f"K[A]({atom})"))
                    self.assertLessEqual(ev(f"K[A]({atom})"), ev(f"D[A,B]({atom})"))
                    self.assertLessEqual(ev(f"D[A,B]({atom})"), ev(atom))
                    self.assertEqual(ev(f"K[A]({atom})"), ev(f"K[A](K[A]({atom}))"))
                    self.assertEqual(ev(f"~K[A]({atom})"), ev(f"K[A](~K[A]({atom}))"))
            models += 1
        print(
            "RELEASE_AUDIT",
            json.dumps(
                {
                    "models": models,
                    "world_formula_comparisons": count,
                    "timed_witnesses": certs,
                }
            ),
            flush=True,
        )

    def test_resource_limit_is_not_unsat(self):
        r = call(
            {
                "operation": "query",
                "source": self.source,
                "formula": "EF(p1)",
                "max_nodes": 1,
            }
        )
        self.assertEqual(r["status"], "unknown")

    @unittest.skipUnless(
        native_available() and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in native test",
    )
    def test_sat_without_root_is_not_combined_verdict(self):
        # Execute real BMC once. Simulate only loss of the secondary witness
        # retrieval to exercise the conservative adapter branch.
        from subprocess import run as actual_run

        def no_witness(*a, **kw):
            p = actual_run(*a, **kw)
            if any(str(x).endswith("solver_worker.py") for x in a[0]):
                result = json.loads(p.stdout.strip().splitlines()[-1])
                self.assertEqual(result["status"], "sat")
                result.pop("root_witness", None)
                p.stdout = json.dumps(result)
            return p

        src = checked_source(preset("nested_one")["source"])
        with patch("subprocess.run", side_effect=no_witness):
            r = compare_native(src, "EF(p1)", 2, timeout_ms=6000)
        self.assertEqual(r["native_status"], "sat")
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["witness_status"], "unavailable")
        self.assertIn("no independently replayed", r["error"])


if __name__ == "__main__":
    unittest.main()
