"""Exact affine projection, rational geometry, model typing and end-to-end checks."""

import json, random, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_affine_synthesis import (
    Q,
    ZERO,
    UNITS,
    project,
    timestamp_constraints,
    holds,
    feasible,
    arrangement,
    center,
    point,
    locate,
    value,
    template,
    synthesize,
    strict_json,
    Move,
    rational_schedule,
    lcm,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_affine_synthesis import (
    make_model,
    request,
    scaled_policy,
    expected_fixed,
    CASE_ASSIGNMENTS,
)
from reproduce_kp_parameter_synthesis import CASES, request as old_request
from kp_parameter_synthesis import synthesize as old_synthesize, locate as old_locate
from kp_parameter_sweep import compile_point


class Geometry(unittest.TestCase):
    def test_strict_affine_projection(self):
        # t1-t0<=d, t2-t1<=1, t2-t0>f and both positive.
        edges = (
            (0, 1, (1, 0, 0), False),
            (1, 2, (0, 0, 1), False),
            (2, 0, (0, -1, 0), True),
        )
        p = project(edges)
        self.assertIsNotNone(p)
        for d, f in [(1, 2), (1, Q(199, 100)), (Q(1, 2), Q(3, 2)), (0, 0), (2, 0)]:
            self.assertEqual(holds(p, (Q(d), Q(f))), d > 0 and f < d + 1)
        self.assertIsNone(project(((0, 1, ZERO, False),)))

    def test_projection_against_independent_timestamp_solver(self):
        rng = random.Random(61026)
        checked = 0
        feasible_count = 0
        impossible_count = 0
        forms = [ZERO, (0, 0, 1), (0, 0, 3), UNITS["d"], UNITS["f"]]
        for _ in range(500):
            c = 3
            edges = ()
            history = (0,) * c
            moves = []
            for i in range(1, rng.randint(2, 8)):
                guards = tuple(
                    (
                        rng.randrange(c),
                        rng.choice(("<", "<=", ">", ">=", "=")),
                        rng.choice(forms),
                    )
                    for _ in range(rng.randrange(3))
                )
                resets = tuple(j for j in range(c) if rng.random() < 0.3)
                ext, history = timestamp_constraints(history, guards, resets, i)
                edges += ext
                moves.append((guards, resets))
            pred = project(edges)
            for _ in range(6):
                p = tuple(
                    Q(rng.randrange(13), rng.choice((1, 2, 3, 5))) for _ in range(2)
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
                    rational_schedule(c, native)
                    want = True
                    feasible_count += 1
                except ValueError:
                    want = False
                    impossible_count += 1
                self.assertEqual(pred is not None and holds(pred, p), want, (edges, p))
                checked += 1
        self.assertEqual(checked, 3000)
        self.assertGreater(feasible_count, 100)
        self.assertGreater(impossible_count, 100)
        print(
            "Random projection comparisons:",
            checked,
            "feasible:",
            feasible_count,
            "infeasible:",
            impossible_count,
        )

    def test_affine_arrangement_strict_boundaries(self):
        lines = [(1, 0, -1), (0, 1, -1), (1, -1, 0), (1, -1, 1), (1, 1, -2)]
        box = {"d": 3, "f": 3}
        vs = arrangement(lines, box, 1000)
        cells = [
            {"id": i, "closure_vertices": [[str(x), str(y)] for x, y in v]}
            for i, v in enumerate(vs)
        ]
        for i in range(19):
            for j in range(19):
                p = (Q(i, 6), Q(j, 6))
                hit = locate(cells, p)
                rep = center(vs[hit["id"]])
                self.assertEqual(
                    [(value(a, p) > 0) - (value(a, p) < 0) for a in lines],
                    [(value(a, rep) > 0) - (value(a, rep) < 0) for a in lines],
                )
        self.assertFalse(feasible((((1, 0, -1), True), ((-1, 0, 1), False)), box))
        self.assertTrue(feasible((((1, 0, -1), False), ((-1, 0, 1), False)), box))
        for p in [(-1, 1), (4, 1), (1.0, 2)]:
            with self.assertRaises(ValueError):
                locate(cells, p)
        with self.assertRaises(ValueError):
            arrangement(lines, box, 10)

    def test_no_duplicate_boundary_cells(self):
        v = arrangement(
            [(1, 0, 0), (1, 0, -3), (0, 1, 0), (0, 1, -3)], {"d": 3, "f": 3}, 100
        )
        self.assertEqual(len(v), 9)
        self.assertEqual(sum(len(x) == 1 for x in v), 4)


class RealModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.tmp.name)
        cls.m = make_model(cls.folder)
        cls.req = request(cls.m, "fixed")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_exact_affine_results_and_model_unchanged(self):
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        r = synthesize(self.folder, self.req)
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["certificate"]["cell_count"], 77)
        self.assertEqual(r["counts"], {"sat": 386, "unsat": 230, "unknown": 0})
        for c in r["cells"]:
            for q in c["queries"]:
                self.assertEqual(
                    q["status"] == "sat",
                    expected_fixed(q["name"], point(c["representative"])),
                )
                if q["status"] == "sat":
                    self.assertEqual(
                        q["witness"]["audit"], "exact_guard_reset_check_validated"
                    )
        self.assertEqual(
            before, {p.name: p.read_bytes() for p in self.folder.iterdir()}
        )

    def test_rational_scaling_and_fixed_constant_identity(self):
        identity, _ = template(self.m, self.req["assignments"])
        scale, p = scaled_policy(self.m, self.req, (Q(7, 3), Q(9, 4)))
        with tempfile.TemporaryDirectory() as td:
            m = compile_point(self.folder, p, Path(td))
            self.assertEqual(
                template(m, self.req["assignments"], scale=scale)[0], identity
            )
        p["receiver_deadlines"]["1:2"] += scale
        with tempfile.TemporaryDirectory() as td:
            m = compile_point(self.folder, p, Path(td))
            self.assertNotEqual(
                template(m, self.req["assignments"], scale=scale)[0], identity
            )

    def test_linked_parameters_and_odd_cut(self):
        r = synthesize(self.folder, request(self.m, "linked", 25))
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["certificate"]["cell_count"], 15)
        for c in r["cells"]:
            for q in c["queries"]:
                if q["status"] == "sat":
                    self.assertEqual(q["witness"]["trailing_positive_delay"], "1")
                    self.assertEqual(len(q["witness"]["actions"]), 12)

    def test_bad_assignments_caps_and_cli_unknown(self):
        for change in (
            {"assignments": {"deadline": {"99:2": "d"}, "max_age": {"2:2": "f"}}},
            {"max_prefixes": 1},
            {"max_cells": 8},
            {"box": {"d": 0, "f": 5}},
            {"box": {"d": True, "f": 5}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                synthesize(self.folder, {**self.req, **change})
        with self.assertRaises(ValueError):
            strict_json('{"d":1,"d":2}')
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "r.json"
            o = Path(td) / "result.json"
            f.write_text(json.dumps({**self.req, "max_prefixes": 1}))
            p = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "kp_affine_synthesis.py"),
                    str(self.folder),
                    "--request",
                    str(f),
                    "--output",
                    str(o),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p.returncode, 2)
            res = json.loads(o.read_text())
            self.assertEqual(res["status"], "unknown")
            self.assertNotIn("cells", res)

    def test_homogeneous_regression(self):
        folder = CASES["both_reports"]
        req = old_request(folder)
        old = old_synthesize(folder, req)
        self.assertEqual(old["status"], "complete")
        new = {k: req[k] for k in ("queries", "goals", "depth_mode", "depth", "trace")}
        new.update(
            assignments=CASE_ASSIGNMENTS["fixed"],
            box={"d": 5, "f": 5},
            max_cells=1000,
            max_prefixes=250000,
        )
        r = synthesize(folder, new)
        self.assertEqual(r["status"], "complete")
        for c in r["cells"]:
            oldc = old_locate(old["regions"], *point(c["representative"]))
            self.assertEqual(c["worlds"], oldc["worlds"])
            self.assertEqual(
                {q["name"]: q["status"] for q in c["queries"]},
                {q["name"]: q["status"] for q in oldc["queries"]},
            )


if __name__ == "__main__":
    unittest.main()
