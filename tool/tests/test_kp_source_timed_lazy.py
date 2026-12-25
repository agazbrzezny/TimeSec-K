import json, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_source_timed_lazy import explore, query
from kp_source_interpreter import source_from_request


class TimedLazyTests(unittest.TestCase):
    def test_graph(self):
        for f in [
            "aamas_demo/timing",
            "kp_source_interpreter/cross_below_request",
            "kp_source_interpreter/cross_boundary_request",
            "kp_source_lazy/fresh_1",
            "kp_source_lazy/fresh_2",
        ]:
            s = source_from_request(
                json.loads((HERE.parent / "examples" / (f + ".json")).read_text())
            )
            a = s.explore()
            b = explore(s)
            self.assertEqual(a["layers"], b["layers"], f)
            self.assertEqual(a["edges"], b["edges"], f)
            for op in ["K[A]", "E[A,B]", "D[A,B]", "C[A,B]"]:
                r = query(s, b, "EF(" + op + "(p0) & ~p0)")
                self.assertEqual(r["status"], "unreachable")
            print(f, b["zone_nodes"], len(b["edges"]))

    def test_cap(self):
        s = source_from_request(
            json.loads((HERE.parent / "examples/aamas_demo/timing.json").read_text())
        )
        with self.assertRaises(ValueError):
            explore(s, max_nodes=1)


if __name__ == "__main__":
    unittest.main()
