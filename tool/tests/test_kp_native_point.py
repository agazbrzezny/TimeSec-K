import copy, os, unittest
from kp_native_point import integral_instance, instantiate, check_point
from kp_timed_lab_api import preset, call
from kp_source_nd import synthesize
from kp_source_timed_lazy import explore
from kp_nta_bridge import native_available


class NativePoint(unittest.TestCase):
    def setup_case(self):
        p = preset("five")
        q = {
            **p["synthesis"],
            "depth_mode": "exact",
            "depth": 5,
            "queries": {"first": "EF(p4)"},
            "goals": {"first": {"first": "sat"}},
        }
        return p["source"], q

    def test_scaling_fixed_and_assigned(self):
        s, q = self.setup_case()
        del q["assignments"]["deadline"]["1:6"]
        del q["box"]["d3"]
        before = copy.deepcopy(s)
        point = {"d1": "1/2", "d2": "2/3", "f1": "3/4", "f2": "1/5"}
        src, _ = instantiate(s, q, point)
        scaled, _, factor = integral_instance(s, q, point)
        self.assertEqual(factor, 60)
        self.assertEqual(scaled.deadlines["1:6"], src.deadlines["1:6"] * 60)
        self.assertEqual(scaled.deadlines["1:2"], 30)
        self.assertEqual(scaled.ages["1:4"], 12)
        self.assertEqual(s, before)
        original = explore(src)
        other = explore(scaled)
        self.assertEqual(original["layers"], other["layers"])
        self.assertEqual(original["edges"], other["edges"])

    def test_reject_coordinates_and_scale(self):
        s, q = self.setup_case()
        base = {"d1": "1/2", "d2": 1, "d3": 1, "f1": 1, "f2": 1}
        for bad in (1.25, True, "1/0", "-1", "3"):
            with (
                self.subTest(bad=bad),
                self.assertRaises((ValueError, ArithmeticError)),
            ):
                integral_instance(s, q, {**base, "d1": bad})
        with self.assertRaisesRegex(ValueError, "integer scaling"):
            integral_instance(s, q, {**base, "d1": "1/10001"})

    def test_exact_cut_mismatch(self):
        s, q = self.setup_case()
        r = call(
            {
                "operation": "native_point",
                "source": s,
                "synthesis": q,
                "point": [1, 1, 1, 1, 1],
                "query": "first",
                "depth": 4,
            }
        )
        self.assertEqual(r["status"], "unknown")
        self.assertIn("differs", r["error"])

    def test_unknown_preserves_region(self):
        s, q = self.setup_case()
        r = check_point(s, q, ["1/10001", 1, 1, 1, 1], "first")
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["native_status"], "unknown")
        self.assertTrue(r["region_dbm_agreement"])
        self.assertIsNone(r["native_region_agreement"])

    @unittest.skipUnless(
        native_available() and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in native test",
    )
    def test_native_rational_and_boundary(self):
        s, q = self.setup_case()
        r = synthesize(s, q)
        for point, verdict in [
            (["1/2", "1/3", 1, "3/4", "1/5"], "sat"),
            ([0, "1/3", 1, "3/4", "1/5"], "unsat"),
        ]:
            v = check_point(s, q, point, "first", result=r, timeout_ms=5000)
            self.assertEqual(v["native_status"], verdict)
            self.assertTrue(v["native_region_agreement"])
            self.assertTrue(v["scale_dbm_agreement"])
            self.assertEqual(v["status"], "complete")
            if verdict == "sat":
                self.assertEqual(v["original_unit_witness"]["status"], "validated")

    @unittest.skipUnless(
        native_available() and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in native test",
    )
    def test_all_scope_not_equated(self):
        p = preset("five")
        s = p["source"]
        q = {
            **p["synthesis"],
            "queries": {"normal": "EF(p1)"},
            "goals": {"normal": {"normal": "sat"}},
        }
        v = check_point(s, q, [1, 1, 1, 1, 1], "normal", cut=0, timeout_ms=5000)
        self.assertEqual(v["region_status"], "sat")
        self.assertEqual(v["dbm_exact_status"], "unsat")
        self.assertEqual(v["native_status"], "unsat")
        self.assertTrue(v["native_dbm_agreement"])
        self.assertFalse(v["native_region_comparable"])
        self.assertIsNone(v["native_region_agreement"])
        self.assertEqual(v["status"], "complete")
