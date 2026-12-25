"""Binding + time: compiler differential, explicit epistemic oracle and ND sections."""

import copy, json, shutil, sys, unittest
from pathlib import Path
from project_import import import_project, model_dir
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, atoms, schedule, path_for, verify_schedule
from kp_epistemic_partitions import parse
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_source_interpreter import Adapter
from kp_timed_lab_api import preset, call
from kp_source_nd import synthesize, at_point
from kp_source_section import section
from kp_nd_synthesis import locate
from test_kp_timed_evidence import oracle, load


class UnifiedTests(unittest.TestCase):
    def test_compiled_differential(self):
        rows = []
        for cat in ["kp_binding", "kp_multibinding"]:
            for name in ["nonce", "shape", "timed_nonce", "timed_shape"]:
                request = load(f"{cat}/{name}_request")
                src = source_from_request(request, allow_bindings=True)
                g = explore(src)
                full = explore(src, project_clocks=False)
                self.assertEqual(g["layers"], full["layers"])
                self.assertEqual(g["edges"], full["edges"])
                p = copy.deepcopy(request)
                p["key_policy"] = json.dumps(p["key_policy"])
                r = import_project(p, {})
                folder = model_dir(r["model"])
                try:
                    m = Model(folder)
                    ex = LiveClockExploration(m)
                    a = Adapter(src, m)
                    layers = {
                        k: {a.location(s) for s in ss} for k, ss in g["layers"].items()
                    }
                    self.assertEqual(
                        layers, {k: set(v) for k, v in ex.by_count.items()}
                    )
                    for k, ss in g["layers"].items():
                        self.assertEqual(len(ss), len(layers[k]))
                    expected = {
                        (k, a.location(s), a.events[ev], a.location(t))
                        for k, s, ev, t in g["edges"]
                    }
                    actual = {
                        (ex.nodes[i][2], ex.nodes[i][0], lab, ex.nodes[j][0])
                        for i, lab, j in ex.edges
                    }
                    self.assertEqual(expected, actual)
                    an = Analysis(src, g["layers"])
                    check = oracle(an.worlds, src.agents)
                    comp = 0
                    ws = 0
                    paths = m.meta["active_delivery"]["binding_paths"]
                    wrong_final = {
                        r["completion_location"]
                        for r in paths
                        if not r["match"] and r["next_step"] == src.m
                    }
                    for k, s in g["representatives"]:
                        a.world(s)
                        self.assertEqual(
                            6 in atoms(src, s),
                            a.location(s)[src.binding[0] - 1] in wrong_final,
                        )
                        witness, end = schedule(src, path_for(g, k, s))
                        self.assertEqual(end, s)
                        self.assertEqual(verify_schedule(src, witness), s)
                        ws += 1
                    for p in an.vocabulary:
                        for op in (
                            "K[A]",
                            "K[B]",
                            "K[I]",
                            "E[A,B]",
                            "D[A,B]",
                            "C[A,B]",
                        ):
                            for f in (
                                f"EF({op}(p{p}))",
                                f"EF(p{p} & ~{op}(p{p}))",
                                f"EF(K[A](~{op}(p{p})))",
                            ):
                                ast = parse(f)
                                self.assertEqual(check(ast), an.index.evaluate(ast))
                                comp += len(an.states)
                    rows.append(
                        {
                            "model": cat + "/" + name,
                            "cut_worlds": len(g["representatives"]),
                            "edges": len(expected),
                            "zones": g["zone_nodes"],
                            "full_clock_zones": full["zone_nodes"],
                            "world_formula_comparisons": comp,
                            "replayed_witnesses": ws,
                        }
                    )
                finally:
                    shutil.rmtree(folder)
        print("DIFFERENTIAL", json.dumps(rows))

    def test_private_relay_and_witness_mutation(self):
        p = preset("binding")
        src = source_from_request(p["source"], allow_bindings=True)
        g = explore(src)
        a = Analysis(src, g["layers"])
        r = a.query("EF(p6 & ~K[A](p6))", g)
        self.assertEqual(r["status"], "reachable")
        w = next(w for w in r["witness"]["worlds"] if w["id"] == r["witness"]["root"])
        self.assertEqual(w["observations"]["A"]["decisions"]["2:2:binding"], "Nonce#1")
        self.assertEqual(w["observations"]["B"]["decisions"]["2:3:binding"], "Nonce#1")
        self.assertNotIn("2:2:binding", w["observations"]["I"]["decisions"])
        self.assertNotIn("2:3:binding", w["observations"]["A"]["decisions"])
        rows = w["execution"]
        suffix = [
            r
            for r in rows
            if r["event"][0] == 2 and r["event"][1] > 2 and r["event"][2] == "send"
        ]
        self.assertEqual(
            [r["message"] for r in suffix], ["<KB,Nonce#1>", "<KA,Nonce#1>"]
        )
        bad = copy.deepcopy(rows)
        next(r for r in bad if r["event"] == suffix[0]["event"])[
            "message"
        ] = "<KB,Nonce#2>"
        with self.assertRaises(ValueError):
            verify_schedule(src, bad)
        # For a policy without B's decryption key, a relay cannot bind even
        # if the payload is otherwise known. The checked response requires
        # B to know the challenge, so construct a local transition control.
        from dataclasses import replace

        s = next(s for s in a.states if s.phases[1][:2] == ("pending", 3))
        ts = list(s.terms)
        ts[src.ai["B"]] = frozenset(t for t in ts[src.ai["B"]] if t != ("a", "KB-"))
        bad = replace(s, terms=tuple(ts))
        self.assertFalse(
            any(ev[:3] == (2, 3, "receive") for ev, *_ in src.actions(bad))
        )

    def test_reject_invalid_bindings(self):
        p = preset("binding")["source"]
        for change in (
            {"binding_relays": []},
            {"binding_relays": ["2:4"]},
            {"receiver_bindings": {"2:2": "Nonce#1"}},
            {"observe_receiver_decisions": False},
            {"receiver_bindings": {"2:2": "Nonce#2", "1:2": "Nonce#1"}},
        ):
            q = copy.deepcopy(p)
            q["key_policy"].update(change)
            self.assertEqual(
                call({"operation": "vocabulary", "source": q})["status"], "unknown"
            )

    def test_sections_and_binding_synthesis(self):
        for name in ["binding", "binding_nonce", "timing", "five"]:
            p = preset(name)
            s = p["source"]
            q = p["synthesis"]
            r = synthesize(s, q)
            names = r["certificate"]["parameter_order"]
            axes = names[:2]
            for fixed in [0, "1/2", 1]:
                cut = section(r, axes, {k: fixed for k in names})
                self.assertTrue(cut["cells"])
                self.assertEqual(
                    sum(cut["dimension_counts"].values()), len(cut["cells"])
                )
                for c in cut["cells"]:
                    parent = locate(r, c["representative"])
                    self.assertEqual(parent["id"], c["id"])
                    self.assertEqual(parent["goals"], c["goals"])
                for dim in range(3):
                    c = next((c for c in cut["cells"] if c["dimension"] == dim), None)
                    if c:
                        self.assertEqual(
                            at_point(s, q, c["representative"], result=r)[
                                "region_agreement"
                            ],
                            "validated",
                        )
            if name.startswith("binding"):
                self.assertEqual(r["certificate"]["cell_count"], 11)
                self.assertEqual(r["counts"]["unknown"], 0)
                self.assertEqual(
                    at_point(s, q, [1, 1], result=r)["result"]["queries"][1]["status"],
                    "sat" if name == "binding" else "unsat",
                )
                self.assertEqual(
                    at_point(s, q, [0, 1], result=r)["result"]["queries"][1]["status"],
                    "unsat",
                )
        print("Section parent/DBM checks passed for 2D, 4D and 5D.")


if __name__ == "__main__":
    unittest.main()
