"""Exact three-dimensional geometry, projection and model regressions."""

import json, random, subprocess, sys, tempfile, unittest
from fractions import Fraction as Q
from math import lcm
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_polyhedral_synthesis import (
    NAMES,
    UNITS,
    ZERO,
    arrangement,
    box_planes,
    dimension,
    feasible,
    geometry,
    point,
    synthesize,
    inspect_point,
    value,
)
from kp_affine_synthesis import (
    project,
    timestamp_constraints,
    holds,
    canonical_line,
    Move,
    rational_schedule,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_polyhedral_synthesis import BASE, REQUEST, expected, validate_geometry


class Geometry(unittest.TestCase):
    def test_cube_faces(self):
        box = {k: 2 for k in NAMES}
        v = arrangement([], box, 100)
        self.assertEqual(
            [sum(dimension(x) == d for x in v) for d in range(4)], [8, 12, 6, 1]
        )

    def test_generic_planes_exact_geometry(self):
        box = {k: 3 for k in NAMES}
        planes = [
            (1, 1, -1, -1),
            (1, 0, 0, -1),
            (0, 1, -1, 0),
            (1, -1, 1, -2),
            (0, 0, 1, -2),
        ]
        v = arrangement(planes, box, 5000)
        classification = sorted(
            set(planes) | {canonical_line(a) for a in box_planes(box)}
        )
        r = {
            "request": {"box": box},
            "certificate": {"classification_planes": classification},
            "cells": [geometry(i, w, classification) for i, w in enumerate(v)],
        }
        self.assertEqual(validate_geometry(r)["reconstructed_cells"], len(v))
        self.assertGreater(len(v), 27)

    def test_strict_feasibility_and_faces(self):
        box = {k: 3 for k in NAMES}
        a = (1, -1, 1, 0)
        b = tuple(-x for x in a)
        self.assertTrue(feasible(((a, False), (b, False)), box))
        self.assertFalse(feasible(((a, True), (b, False)), box))
        self.assertFalse(feasible((((1, 0, 0, -3), True),), box))
        self.assertTrue(feasible((((1, 0, 0, -3), False),), box))

    def test_projection_random(self):
        rng = random.Random(6122026)
        checked = 0
        good = bad = 0
        forms = [ZERO, (0, 0, 0, 1), (0, 0, 0, 3), *UNITS.values()]
        for _ in range(500):
            history = (0,) * 3
            edges = ()
            moves = []
            for i in range(1, rng.randint(2, 8)):
                guards = tuple(
                    (
                        rng.randrange(3),
                        rng.choice(("<", "<=", ">", ">=", "=")),
                        rng.choice(forms),
                    )
                    for _ in range(rng.randrange(3))
                )
                resets = tuple(j for j in range(3) if rng.random() < 0.3)
                ext, history = timestamp_constraints(history, guards, resets, i, ZERO)
                edges += ext
                moves.append((guards, resets))
            pred = project(edges)
            for _ in range(6):
                p = tuple(
                    Q(rng.randrange(13), rng.choice((1, 2, 3, 5))) for _ in range(3)
                )
                scale = lcm(*(x.denominator for x in p))
                native = []
                for i, (g, r) in enumerate(moves):
                    native.append(
                        Move(
                            (i,),
                            i + 1,
                            (),
                            tuple((j, op, int(value(a, p) * scale)) for j, op, a in g),
                            r,
                        )
                    )
                try:
                    rational_schedule(3, native)
                    want = True
                    good += 1
                except ValueError:
                    want = False
                    bad += 1
                self.assertEqual(pred is not None and holds(pred, p), want, (edges, p))
                checked += 1
        self.assertEqual(checked, 3000)
        self.assertGreater(good, 100)
        self.assertGreater(bad, 100)
        print("3D random projection:", checked, "feasible:", good, "infeasible:", bad)

    def test_limits_and_exact_coordinates(self):
        with self.assertRaises(ValueError):
            arrangement([], dict.fromkeys(NAMES, 1), 26)
        for p in ([1.0, 2, 3], [True, 1, 2], [1, 2]):
            with self.assertRaises(ValueError):
                point(p)


class RealModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.req = json.loads(REQUEST.read_text())
        cls.result = synthesize(BASE, cls.req)

    def test_complete_real_model(self):
        r = self.result
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["certificate"]["cell_count"], 461)
        self.assertEqual(r["counts"], {"sat": 2166, "unsat": 1522, "unknown": 0})
        for c in r["cells"]:
            for q in c["queries"]:
                self.assertEqual(
                    q["status"] == "sat",
                    expected(q["name"], *point(c["representative"])),
                )
                if q["status"] == "sat":
                    self.assertEqual(
                        q["witness"]["audit"], "exact_guard_reset_check_validated"
                    )

    def test_selected_boundary_witness(self):
        r = inspect_point(BASE, self.req, ["3/2", "5/2", "1"])
        self.assertEqual(r["representative_agreement"], "validated")
        q = {q["name"]: q for q in r["result"]["queries"]}
        self.assertEqual(q["both_cross_age_rejections"]["status"], "unsat")
        self.assertEqual(
            q["first_cross_accept_second_cross_age_reject"]["status"], "sat"
        )
        self.assertIn(
            "Selected exact point only",
            q["first_cross_accept_second_cross_age_reject"]["witness"]["scope"],
        )

    def test_malformed_request_and_cli_unknown(self):
        for r in (
            {**self.req, "max_prefixes": 1},
            {**self.req, "max_cells": 26},
            {**self.req, "box": {"d": 5, "f": 5, "g": True}},
            {
                **self.req,
                "assignments": {
                    "deadline": {"2:2": "d"},
                    "max_age": {"2:2": "f", "99:2": "g"},
                },
            },
        ):
            with self.assertRaises(ValueError):
                synthesize(BASE, r)
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "request.json"
            o = Path(td) / "result.json"
            f.write_text(json.dumps({**self.req, "max_prefixes": 1}))
            p = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "kp_polyhedral_synthesis.py"),
                    str(BASE),
                    "--request",
                    str(f),
                    "--output",
                    str(o),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(o.read_text())["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
