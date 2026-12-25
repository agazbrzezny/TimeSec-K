"""Complete untimed oracle, modal relation and fail-closed regression tests."""

import json, sys, tempfile, shutil, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kp_complete_graph import load_graph, analyze
from kp_active_oracle import check

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_multibinding import sample
from project_import import import_project, model_dir
from sstis_engine import MODELS


class CompleteGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.created = []
        cls.graphs = {}
        cls.folders = {}
        try:
            for case in ("shape", "nonce", "timed_shape"):
                key = import_project(sample(case), MODELS)["model"]
                cls.created.append(key)
                cls.folders[case] = model_dir(key)
                if not case.startswith("timed"):
                    cls.graphs[case] = load_graph(cls.folders[case])
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        for k in cls.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def test_graph_counts_and_replay_all_paths(self):
        for case, n, e in [("shape", 186, 349), ("nonce", 162, 305)]:
            g = self.graphs[case]
            self.assertEqual((len(g["worlds"]), len(g["edges"])), (n, e))
            edges = {(s, l): d for s, l, d in g["edges"]}
            self.assertEqual(len(edges), e)
            # Independently replay every shortest action certificate and compare BFS distances.
            from collections import deque, defaultdict

            adj = defaultdict(list)
            for s, l, d in g["edges"]:
                adj[s].append(d)
            depths = {g["initial"]: 0}
            q = deque(depths)
            while q:
                i = q.popleft()
                for j in adj[i]:
                    if j not in depths:
                        depths[j] = depths[i] + 1
                        q.append(j)
            self.assertEqual(len(depths), n)
            for w in g["worlds"]:
                curr = g["initial"]
                for l in w["shortest_actions"]:
                    curr = edges[curr, l]
                self.assertEqual(curr, w["id"])
                self.assertEqual(len(w["shortest_actions"]), depths[curr])

    def test_reachability_and_nonvacuity(self):
        for case in ("shape", "nonce"):
            g = self.graphs[case]
            self.assertEqual(analyze(g, 17)["status"], "reachable")
            self.assertEqual(analyze(g, 20)["status"], "reachable")
            self.assertEqual(
                analyze(g, 25)["status"],
                "reachable" if case == "shape" else "unreachable",
            )
        self.assertEqual(analyze(self.graphs["shape"], 33)["status"], "reachable")

    def test_modal_matrix_and_witness(self):
        g = self.graphs["shape"]
        ws = g["worlds"]
        for root in (31, 33):
            for op, group, status in [
                ("K", "B", "unreachable"),
                ("K", "A", "reachable"),
                ("E", "AB", "reachable"),
                ("D", "AB", "unreachable"),
                ("C", "AB", "reachable"),
                ("C", "ABI", "reachable"),
            ]:
                r = analyze(
                    g, root, target=70, operator=op, members=tuple(group), negated=True
                )
                self.assertEqual(r["status"], status)
                self.assertEqual(r["relation_check"], "validated")
                self.assertGreater(r["eligible_root_count"], 0)
                if status == "reachable":
                    self.assertIn(root, ws[r["root_world"]]["atoms"])
                    self.assertNotIn(70, ws[r["falsifying_world"]]["atoms"])
                    path = r["epistemic_world_path"]
                    for a, b, shared in zip(
                        path, path[1:], r["epistemic_equal_observers"]
                    ):
                        self.assertTrue(shared)
                        self.assertTrue(
                            all(
                                ws[a]["observations"][x] == ws[b]["observations"][x]
                                for x in shared
                            )
                        )

    def test_common_knowledge_needs_transitive_closure(self):
        # Synthetic three-link epistemic witness, independent of protocol fixture.
        ws = [
            dict(id=i, observations={"A": a, "B": b}, atoms=p, shortest_actions=[])
            for i, (a, b, p) in enumerate(
                [(0, 0, [1, 2]), (0, 1, [2]), (1, 1, [2]), (1, 2, [])]
            )
        ]
        g = {"worlds": ws, "agents": ["A", "B"], "declared_atoms": [1, 2]}
        self.assertEqual(
            analyze(g, 1, target=2, operator="E", members=("A", "B"), negated=True)[
                "status"
            ],
            "unreachable",
        )
        r = analyze(g, 1, target=2, operator="C", members=("A", "B"), negated=True)
        self.assertEqual(r["epistemic_world_path"], [0, 1, 2, 3])
        self.assertEqual(r["epistemic_equal_observers"], [["A"], ["B"], ["A"]])
        # Reflexivity: a false target at the root also falsifies K.
        r = analyze(g, 1, target=2, operator="K", members=("A",), negated=False)
        self.assertEqual(r["status"], "reachable")

    def test_timing_and_cap_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "Untimed discrete oracle"):
            load_graph(self.folders["timed_shape"])
        with self.assertRaisesRegex(ValueError, "state cap"):
            load_graph(self.folders["shape"], max_states=2)

    def test_mutated_private_observation_refused(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "m"
            shutil.copytree(self.folders["shape"], d)
            p = d / "observer_metadata.json"
            m = json.loads(p.read_text())
            m["kp_knowledge"]["components"]["I"]["decision_memory"][0] = {
                "2:3:binding": "Nonce#1"
            }
            p.write_text(json.dumps(m))
            with self.assertRaises(ValueError):
                load_graph(d)

    def test_invalid_queries_and_backward_compatible_oracle(self):
        g = self.graphs["shape"]
        d = self.folders["shape"]
        m = json.loads((d / "observer_metadata.json").read_text())
        old = check((d / "model.nta").read_text(), m)
        self.assertNotIn("graph", old)
        self.assertEqual(g["audits"]["global"], old)
        for kwargs in (
            dict(root=99999),
            dict(root=31, target=70, operator="K", members=("A", "B")),
            dict(root=31, target=70, operator="D", members=("A", "A")),
            dict(root=31, target=70, operator="C", members=("Z",)),
        ):
            with self.assertRaises(ValueError):
                analyze(g, **kwargs)


if __name__ == "__main__":
    unittest.main()
