import os, unittest
from kp_nta_bridge import (
    native_formula,
    compare_native,
    native_available,
    compile_source,
)
from kp_timed_lab_api import checked_source, preset, call
from kp_timed_evidence import Analysis
from kp_source_timed_lazy import explore
from kp_compositional_nta import compile_compositional
from kp_factored_observers import compile_factored


class NestedNative(unittest.TestCase):
    def setUp(self):
        self.req = preset("nested_one")["source"]
        self.s = checked_source(self.req)

    def test_adapter_strict(self):
        self.assertIn(" + ", native_formula(self.s, "EF(p1 | ~p1)")[0])
        with self.assertRaisesRegex(ValueError, "Nested modalities"):
            native_formula(self.s, "EF(K[A](K[B](p1)))")
        f, d = native_formula(self.s, "EF(K[A](D[B,A](p1)))", nested=True)
        self.assertEqual(d, ("A", "B"))
        self.assertIn("D[B,A]", f)
        for formula in (
            "EF(K[A](K[B](K[I](p1))))",
            "EF(C[A,B](p1))",
            "EF(D[A,B](p1) & D[A,I](p1))",
            "EF(K[A](p999))",
            "EF(K[A,A](p1))",
        ):
            with self.subTest(formula=formula), self.assertRaises(ValueError):
                native_formula(self.s, formula, nested=True)
        with self.assertRaisesRegex(ValueError, "action cut 0..6"):
            compare_native(self.s, "EF(K[A](K[B](p1)))", 7, native_variant="nested")

    def test_asymmetric_knowledge(self):
        a = Analysis(self.s, explore(self.s)["layers"], 2)
        expected = {
            "EF(p1 & K[A](K[B](p1)))": "unreachable",
            "EF(p1 & ~K[A](K[B](p1)))": "reachable",
            "EF(p1 & K[B](~K[A](p1)))": "reachable",
            "EF(p1 & K[B](D[A,B](p1)))": "reachable",
            "EF(p1 & ~E[A,B](K[I](p1)))": "reachable",
        }
        for f, v in expected.items():
            self.assertEqual(a.query(f)["status"], v)

    def test_api_default_and_caps(self):
        base = {
            "operation": "compare_native",
            "source": self.req,
            "formula": "EF(K[A](K[B](p1)))",
            "depth": 2,
        }
        self.assertEqual(call(base)["status"], "unknown")
        self.assertEqual(
            call({**base, "native_variant": "nested", "depth": 7})["status"], "unknown"
        )
        self.assertEqual(
            call({**base, "native_variant": "unsupported"})["status"], "unknown"
        )
        self.assertEqual(
            call({"operation": "vocabulary", "source": self.req})["backend"][
                "nested_native_available"
            ],
            native_available("nested"),
        )

    @unittest.skipUnless(
        native_available("nested") and os.environ.get("TIMESEC_NATIVE_TESTS") == "1",
        "Opt-in native test",
    )
    def test_actual_nested_all_modes(self):
        for compile in (compile_source, compile_compositional, compile_factored):
            b = compile(self.s)
            for f, status in [
                ("EF(p1 & K[A](K[B](p1)))", "unsat"),
                ("EF(p1 & K[B](~K[A](p1)))", "sat"),
            ]:
                r = compare_native(
                    self.s, f, 2, compiled=b, timeout_ms=6000, native_variant="nested"
                )
                print(
                    compile.__name__,
                    f,
                    r["native_status"],
                    r["witness_status"],
                    flush=True,
                )
                self.assertEqual(r["native_status"], status)
                self.assertTrue(r["agreement"])
                self.assertEqual(
                    r["witness_status"],
                    "validated" if status == "sat" else "not_applicable",
                )
