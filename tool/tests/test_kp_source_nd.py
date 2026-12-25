import sys, unittest, random
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_source_nd import synthesize, at_point
from kp_nd_synthesis import locate
from test_kp_timed_evidence import load


class SourceNDTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = load("aamas_demo/timing")
        cls.req = load("kp_nd_synthesis/source_four_parameter_request")
        cls.r = synthesize(cls.source, cls.req)

    def test_four_dimensional_regions_and_points(self):
        r = self.r
        self.assertEqual(r["certificate"]["cell_count"], 1057)
        self.assertEqual(r["counts"], {"sat": 2172, "unsat": 2056, "unknown": 0})
        samples = [
            ["3/2", "12/5", 1, 2],
            ["3/2", "5/2", 1, 2],
            ["3/2", "13/5", 1, 2],
            [0, 0, 0, 0],
            [5, 5, 3, 3],
        ]
        rng = random.Random(2027)
        for dim in range(5):
            cells = [c for c in r["cells"] if c["dimension"] == dim]
            samples.extend(c["representative"] for c in rng.sample(cells, 3))
        for p in samples:
            a = at_point(self.source, self.req, p, result=r)
            self.assertEqual(a["layer_agreement"], "validated")
            self.assertEqual(a["region_agreement"], "validated")
            self.assertEqual(a["cell"]["id"], locate(r, p)["id"])
        print(
            "4D independent scaled-DBM point checks:",
            len(samples),
            "queries:",
            len(samples) * len(self.req["queries"]),
        )

    def test_five_dimensional_regions(self):
        src = load("kp_nd_synthesis/five_parameter_model")
        q = load("kp_nd_synthesis/source_five_parameter_request")
        r = synthesize(src, q)
        self.assertEqual(r["certificate"]["cell_count"], 363)
        self.assertEqual(r["counts"]["unknown"], 0)
        rng = random.Random(2027)
        samples = []
        for dim in range(6):
            cells = [c for c in r["cells"] if c["dimension"] == dim]
            samples.extend(
                c["representative"] for c in rng.sample(cells, min(2, len(cells)))
            )
        for p in samples:
            self.assertEqual(
                at_point(src, q, p, result=r)["region_agreement"], "validated"
            )
        print(
            "5D independent scaled-DBM point checks:",
            len(samples),
            "queries:",
            len(samples) * len(q["queries"]),
        )

    def test_caps_and_fraction(self):
        for q in ({**self.req, "max_prefixes": 1}, {**self.req, "max_cells": 1}):
            with self.assertRaises(ValueError):
                synthesize(self.source, q)
        with self.assertRaises(ValueError):
            at_point(self.source, self.req, [1.5, 2, 1, 2])
        with self.assertRaises(ValueError):
            at_point(self.source, self.req, [6, 2, 1, 2])
        with self.assertRaises(ValueError):
            at_point(self.source, self.req, [1, 2, 1, 2], max_nodes=1)


if __name__ == "__main__":
    unittest.main()
