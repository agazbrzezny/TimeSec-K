"""ND geometry and actual-model regression tests."""

import json, sys, tempfile, unittest, subprocess
from fractions import Fraction as Q
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_nd_synthesis import (
    arrangement,
    box_planes,
    dimension,
    geometry,
    point,
    locate,
    inspect_point,
    feasible,
    validate_request,
)
from kp_affine_synthesis import canonical_line

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from verify_kp_nd_synthesis import geometry_check, EVID, BASE, ROOT


class NDTests(unittest.TestCase):
    def test_cube_faces(self):
        for n in range(1, 6):
            box = {f"p{i}": 2 for i in range(n)}
            v = arrangement([], box, 3**n)
            self.assertEqual(
                [sum(dimension(x) == d for x in v) for d in range(n + 1)],
                [comb(n, d) * 2 ** (n - d) for d in range(n + 1)],
            )

    def test_parallel_planes_not_same_plane(self):
        # The midpoint of the square diagonal is NOT a vertex. Regression for
        # erroneously matching active normals rather than complete plane equations.
        box = {"x": 3, "y": 3}
        planes = [(1, -1, 0)]
        cells = arrangement(planes, box, 100)
        diag = [v for v in cells if dimension(v) == 1 and all(x == y for x, y in v)]
        self.assertEqual(diag, [((Q(0), Q(0)), (Q(3), Q(3)))])

    def test_four_dimensional_generic_intersections(self):
        box = {k: 3 for k in "abcd"}
        planes = [
            (1, 1, -1, 0, -1),
            (0, 1, -1, 1, 0),
            (1, 0, 0, -1, 0),
            (0, 0, 1, 0, -2),
        ]
        cells = arrangement(planes, box, 5000)
        cl = sorted({canonical_line(a) for a in planes + list(box_planes(box))})
        r = {
            "request": {"box": box},
            "certificate": {"parameter_order": list(box), "classification_planes": cl},
            "cells": [geometry(i, v, cl) for i, v in enumerate(cells)],
        }
        self.assertEqual(geometry_check(r, 50)["reconstructed_cells"], len(cells))

    def test_strict_boundary(self):
        box = {k: 2 for k in "abcd"}
        a = (1, -1, 1, -1, 0)
        b = tuple(-v for v in a)
        self.assertTrue(feasible(((a, False), (b, False)), box))
        self.assertFalse(feasible(((a, True), (b, False)), box))

    def test_parameter_order_and_exact_point(self):
        r = json.loads((EVID / "four_parameter_result.json").read_text())
        self.assertEqual(
            locate(r, {"h": "2", "d": "3/2", "f": "5/2", "g": "1"})["id"],
            locate(r, ["3/2", "5/2", "1", "2"])["id"],
        )
        for bad in (
            [1.0, 2, 3, 4],
            [True, 1, 2, 3],
            {"d": 1, "f": 2, "h": 3},
            [1, 2, 3],
        ):
            with self.assertRaises(ValueError):
                point(bad, ("d", "f", "g", "h"))

    def test_caps_and_unknown(self):
        r = json.loads(
            (ROOT / "examples/kp_nd_synthesis/four_parameter_request.json").read_text()
        )
        r["max_cells"] = 80
        with self.assertRaisesRegex(ValueError, "cell cap"):
            validate_request(r)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "req.json"
            o = Path(td) / "out.json"
            p.write_text(json.dumps(r))
            run = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "kp_nd_synthesis.py"),
                    str(BASE),
                    "--request",
                    str(p),
                    "--output",
                    str(o),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 2)
            self.assertEqual(json.loads(o.read_text())["status"], "unknown")

    def test_actual_point_witness(self):
        r = json.loads(
            (ROOT / "examples/kp_nd_synthesis/five_parameter_request.json").read_text()
        )
        r["trace"] = True
        p = inspect_point(EVID / "five_parameter_model", r, ["1", "1", "1", "1", "1"])
        self.assertEqual(p["representative_agreement"], "validated")
        self.assertEqual(
            {q["name"]: q["status"] for q in p["result"]["queries"]},
            {"normal": "sat", "second_timeout": "sat"},
        )
        for q in p["result"]["queries"]:
            self.assertEqual(q["witness"]["audit"], "exact_guard_reset_check_validated")


if __name__ == "__main__":
    unittest.main()
