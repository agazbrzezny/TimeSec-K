"""Independent matrix comparison and adversarial epistemic cases."""

import random, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_epistemic_partitions import PartitionAnalysis, PartitionIndex, parse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_epistemic_partitions import MatrixReference, compare_matrix
from kp_live_clocks import LiveClockExploration
from kp_clock_zones import Model


def worlds(rows):
    return [
        dict(id=i, observations={"A": a, "B": b}, atoms=[1] if p else [])
        for i, (a, b, p) in enumerate(rows)
    ]


class EpistemicPartitions(unittest.TestCase):
    def test_chain_common_not_everyone(self):
        ws = worlds([(0, 0, True), (0, 1, True), (2, 1, False)])
        ix = PartitionIndex(ws, ("A", "B"), {1})
        p = ix.evaluate(("atom", 1))
        self.assertIn(0, ix.evaluate(parse("EF(E[A,B](p1))")))
        self.assertNotIn(0, ix.evaluate(parse("EF(C[A,B](p1))")))
        self.assertEqual(ix.counterexample("C", ("A", "B"), 0, p), [0, 1, 2])
        self.assertIn(0, ix.evaluate(parse("EF(D[A,B](p1))")))
        self.assertNotIn(1, ix.evaluate(parse("EF(K[B](p1))")))

    def test_nested_and_factivity(self):
        ws = worlds([(0, 0, True), (0, 1, True), (2, 1, False)])
        ix = PartitionIndex(ws, ("A", "B"), {1})
        ev = lambda s: ix.evaluate(parse("EF(" + s + ")"))
        self.assertEqual(ev("K[A](p1)"), ev("K[A](K[A](p1))"))
        self.assertEqual(ev("C[A,B](p1)"), ev("C[B,A](C[A,B](p1))"))
        self.assertEqual(ev("~K[A](p1)"), ev("K[A](~K[A](p1))"))
        self.assertEqual(ev("K[A](p1) & ~p1"), frozenset())
        self.assertEqual(ev("~p1 | p1 & ~p1"), frozenset({2}))
        self.assertIn(0, ev("E[A,B](p1) & ~K[A](K[B](p1))"))

    def test_reject_invalid_queries(self):
        ix = PartitionIndex(worlds([(0, 0, True)]), ("A", "B"), {1})
        for f in (
            "p1",
            "EF(EF(p1))",
            "EF(p1 -> p1)",
            "EF(p1) junk",
            "EF()",
            "EF(K[A](p1)",
            "EF(K[](p1))",
            "EF(p1)\x00",
        ):
            with self.subTest(f=f), self.assertRaises(ValueError):
                parse(f)
        for f in (
            "EF(p2)",
            "EF(K[A,B](p1))",
            "EF(D[A,A](p1))",
            "EF(K[I](p1))",
            "EF(p1 | p2)",
        ):
            with self.subTest(f=f), self.assertRaises(ValueError):
                ix.evaluate(parse(f))
        with self.assertRaises(ValueError):
            parse("EF(" + ("~" * 257) + "p1)")

    def test_fail_closed_cap(self):
        ws = worlds([(0, 0, True), (0, 1, False)])
        with self.assertRaisesRegex(ValueError, "no verdict"):
            PartitionIndex(ws, ("A", "B"), {1}, 1)
        with self.assertRaises(ValueError):
            PartitionIndex([], ("A", "B"), {1})
        with self.assertRaises(ValueError):
            PartitionIndex(ws, ("A", "B"), {1}, 20001)

    def test_random_nested_matrix_and_paths(self):
        rng = random.Random(70931)
        checked = 0
        paths = 0

        def formula(depth):
            if depth == 0 or rng.random() < 0.25:
                return ("atom", rng.choice([1, 2, 3]))
            k = rng.choice(["not", "and", "or", "modal", "modal"])
            if k == "not":
                return (k, formula(depth - 1))
            if k in ("and", "or"):
                return (k, formula(depth - 1), formula(depth - 1))
            op = rng.choice(["K", "E", "D", "C"])
            g = (
                (rng.choice(["A", "B"]),)
                if op == "K"
                else rng.choice([("A",), ("B",), ("A", "B")])
            )
            return (k, op, g, formula(depth - 1))

        for _ in range(120):
            n = rng.randrange(1, 36)
            ws = [
                dict(
                    id=i,
                    observations={a: rng.randrange(7) for a in ("A", "B")},
                    atoms=[p for p in (1, 2, 3) if rng.random() < 0.5],
                )
                for i in range(n)
            ]
            ix = PartitionIndex(ws, ("A", "B"), {1, 2, 3})
            ref = MatrixReference(ws, ("A", "B"), {1, 2, 3})
            for _ in range(20):
                ast = formula(4)
                actual = ix.evaluate(ast)
                expected = ref.evaluate(ast)
                self.assertEqual(actual, {i for i in range(n) if expected & (1 << i)})
                checked += 1
                op = rng.choice(["K", "E", "D", "C"])
                g = ("A",) if op == "K" else ("A", "B")
                truth = ix.modal_truth(op, g, actual)
                self.assertEqual(
                    truth,
                    {
                        i
                        for i in range(n)
                        if not ref.relation(op, g)[i] & (ref.all ^ expected)
                    },
                )
                if truth != ix.universe:
                    start = min(ix.universe - truth)
                    path = ix.counterexample(op, g, start, actual)
                    self.assertEqual(path[0], start)
                    self.assertNotIn(path[-1], actual)
                    r = ref.relation("E" if op == "C" else op, g)
                    self.assertTrue(
                        all(r[x] & (1 << y) for x, y in zip(path, path[1:]))
                    )
                    paths += 1
        self.assertEqual(checked, 2400)
        self.assertGreater(paths, 1000)

    def test_exact_cut_and_odd_witness(self):
        folder = HERE.parent / "evidence/kp_live_clocks_2026-12-05/large_shape"
        e = LiveClockExploration(Model(folder))
        a = PartitionAnalysis(e, 27)
        ref = MatrixReference(a.worlds, e.model.agents, e.model.declared)
        r = a.query("EF(p54 & ~K[A](K[B](p146)))")
        compare_matrix(a, ref, r["formula"], r)
        self.assertEqual(r["status"], "reachable")
        self.assertEqual(r["root_witness"]["native_cut_depth"], 27)
        self.assertEqual(r["root_witness"]["audit"]["status"], "validated")
        # Full cut has >1500 worlds; old method raises instead of returning UNSAT.
        with self.assertRaisesRegex(ValueError, "no verdict"):
            e.modal(54, 146, "K", ("A",), True)
        full = PartitionAnalysis(e)
        self.assertEqual(len(full.worlds), 2430)
        self.assertEqual(
            full.query("EF(p54 & ~K[A](p146))", include_witness=False)["status"],
            "reachable",
        )
        future = PartitionAnalysis(e, 1000)
        self.assertEqual(future.query("EF(p54)")["status"], "unreachable")

    def test_linear_memberships_large_universe(self):
        n = 20000
        ws = worlds([(i // 2, (i + 1) // 2, i < n - 1) for i in range(n)])
        ix = PartitionIndex(ws, ("A", "B"), {1})
        self.assertEqual(ix.evaluate(parse("EF(C[A,B](p1))")), frozenset())
        self.assertEqual(ix.stats()["class_memberships"], 2 * n)
        self.assertEqual(
            len(ix.counterexample("C", ("A", "B"), 0, ix.evaluate(("atom", 1)))), n
        )


if __name__ == "__main__":
    unittest.main()
