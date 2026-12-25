import copy, json, sys, unittest
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, verify_schedule, schedule, path_for
from kp_epistemic_partitions import parse


def load(name):
    return json.loads((HERE.parent / "examples" / f"{name}.json").read_text())


def oracle(worlds, agents):
    """Explicit Kripke relations, independent of partition and union-find code."""
    U = frozenset(range(len(worlds)))
    rel = {
        a: tuple(
            frozenset(
                j
                for j in U
                if worlds[i]["observations"][a] == worlds[j]["observations"][a]
            )
            for i in U
        )
        for a in agents
    }

    @lru_cache(None)
    def accessible(op, group):
        if op == "D":
            return tuple(frozenset.intersection(*(rel[a][i] for a in group)) for i in U)
        adjacency = tuple(frozenset.union(*(rel[a][i] for a in group)) for i in U)
        if op in ("K", "E"):
            return adjacency
        # Explicit BFS of the union relation, once per connected component.
        result = {}
        remaining = set(U)
        while remaining:
            i = min(remaining)
            seen = {i}
            front = [i]
            while front:
                x = front.pop()
                for j in adjacency[x] - seen:
                    seen.add(j)
                    front.append(j)
            component = frozenset(seen)
            for j in component:
                result[j] = component
            remaining -= component
        return tuple(result[i] for i in U)

    @lru_cache(None)
    def evaluate(ast):
        kind = ast[0]
        if kind == "atom":
            return frozenset(i for i in U if ast[1] in worlds[i]["atoms"])
        if kind == "not":
            return U - evaluate(ast[1])
        if kind == "and":
            return evaluate(ast[1]) & evaluate(ast[2])
        if kind == "or":
            return evaluate(ast[1]) | evaluate(ast[2])
        op, group, child = ast[1:]
        truth = evaluate(child)
        return frozenset(
            i for i, adj in enumerate(accessible(op, group)) if adj <= truth
        )

    return evaluate


class EvidenceTests(unittest.TestCase):
    def test_explicit_relations_and_paths(self):
        comparisons = 0
        world_checks = 0
        for name in [
            "aamas_demo/timing",
            "kp_source_interpreter/cross_below_request",
            "kp_source_interpreter/cross_boundary_request",
            "kp_source_lazy/fresh_1",
            "kp_source_lazy/fresh_2",
        ]:
            src = source_from_request(load(name))
            g = explore(src)
            brute = src.explore()
            self.assertEqual(g["layers"], brute["layers"])
            self.assertEqual(g["edges"], brute["edges"])
            for k, states in g["layers"].items():
                for s in states:
                    rows, final = schedule(src, path_for(g, k, s))
                    self.assertEqual(final, s)
                    self.assertEqual(verify_schedule(src, rows), s)
                    world_checks += 1
            for depth in [None, 0, 3, max(g["layers"]), max(g["layers"]) + 1]:
                a = Analysis(src, brute["layers"], depth)
                b = Analysis(src, g["layers"], depth)
                check = oracle(a.worlds, src.agents)
                self.assertEqual(a.states, b.states)
                self.assertEqual(a.roots, b.roots)
                forms = []
                for p in a.vocabulary:
                    for op in (
                        "K[A]",
                        "K[B]",
                        "K[I]",
                        "E[A,B]",
                        "D[A,B]",
                        "C[A,B]",
                        "C[A,B,I]",
                    ):
                        forms.extend([f"{op}(p{p})", f"{op}(~p{p})"])
                    forms.extend(
                        [
                            f"K[A](~K[B](p{p}))",
                            f"E[A,B](p{p}) & ~C[A,B](p{p})",
                            f"D[A,B](p{p}) | ~K[I](p{p})",
                            f"~C[A,B](K[I](p{p}) & p{p})",
                        ]
                    )
                for f in forms:
                    ast = parse("EF(" + f + ")")
                    x = check(ast)
                    y = b.index.evaluate(ast)
                    self.assertEqual(x, y, (name, depth, f))
                    self.assertEqual(
                        len(x & a.roots), b.query("EF(" + f + ")")["satisfying_roots"]
                    )
                    comparisons += len(b.states)
        print(
            "independent world/formula truth comparisons:",
            comparisons,
            "replayed reachable cut/world pairs:",
            world_checks,
        )

    def test_counterexample_and_tamper(self):
        src = source_from_request(load("aamas_demo/timing"))
        g = explore(src)
        a = Analysis(src, g["layers"])
        check = oracle(a.worlds, src.agents)
        for f in [
            "EF(p1 & ~K[A](p1))",
            "EF(p7 & ~C[A,B](p7))",
            "EF(p4 & ~D[A,B](p4))",
            "EF(p4 & ~K[B](K[A](p4)))",
        ]:
            r = a.query(f, g)
            self.assertEqual(r["status"], "reachable")
            w = r["witness"]
            self.assertIn(w["root"], check(parse(f)))
            self.assertFalse(w["truncated"])
            for v in w["worlds"]:
                self.assertEqual(
                    verify_schedule(src, v["execution"]), a.states[v["id"]]
                )
            for v in w["worlds"]:
                if v["execution"]:
                    bad = copy.deepcopy(v["execution"])
                    bad[0]["time"] = "0"
                    with self.assertRaises(ValueError):
                        verify_schedule(src, bad)
        r = a.query("EF(K[A](p0) & ~p0)", g)
        self.assertEqual(r["status"], "unreachable")
        self.assertNotIn("witness", r)

    def test_invalid_queries(self):
        src = source_from_request(load("kp_source_lazy/fresh_1"))
        a = Analysis(src, explore(src)["layers"])
        for f in (
            "EF(p999)",
            "EF(K[A,B](p0))",
            "EF(C[Z](p0))",
            "EF(E[A,A](p0))",
            "EF(EF(p0))",
        ):
            with self.assertRaises(ValueError):
                a.query(f)


if __name__ == "__main__":
    unittest.main()
