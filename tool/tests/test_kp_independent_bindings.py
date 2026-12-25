"""Independent cross-session private bindings and exact dead-clock forgetting."""

import copy, json, unittest
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, schedule, path_for, verify_schedule
from kp_epistemic_partitions import parse
from kp_timed_lab_api import preset, call
from test_kp_timed_evidence import oracle, load


class IndependentBindingsTests(unittest.TestCase):
    def test_exact_reachability_and_modal(self):
        rows = []
        for name in ("shape", "nonce", "relay"):
            src = source_from_request(
                load("kp_independent_bindings/" + name + "_request"),
                allow_bindings=True,
            )
            g = explore(src)
            full = explore(src, project_clocks=False)
            old = explore(src, forget_dead=False)
            for b in (full, old):
                self.assertEqual(g["layers"], b["layers"])
                self.assertEqual(g["edges"], b["edges"])
            prefixes = None
            if name != "relay":
                b = src.explore()
                prefixes = b["prefixes"]
                self.assertEqual(g["layers"], b["layers"])
                self.assertEqual(g["edges"], b["edges"])
            a = Analysis(src, g["layers"])
            checks = 0
            for depth in (None, 0, 5, max(g["layers"])):
                c = Analysis(src, g["layers"], depth)
                ref = oracle(c.worlds, src.agents)
                for p in c.vocabulary:
                    for op in ("K[A]", "K[B]", "K[I]", "E[A,B]", "D[A,B]", "C[A,B]"):
                        for f in (
                            f"EF({op}(p{p}))",
                            f"EF(p{p} & ~{op}(p{p}))",
                            f"EF(K[A](~{op}(p{p})))",
                        ):
                            ast = parse(f)
                            self.assertEqual(ref(ast), c.index.evaluate(ast))
                            checks += len(c.states)
            for k, s in g["representatives"]:
                execution, end = schedule(src, path_for(g, k, s))
                self.assertEqual(end, s)
                self.assertEqual(verify_schedule(src, execution), s)
            self.assertEqual(
                a.query("EF(p10 & p11)")["status"],
                "unreachable" if name == "nonce" else "reachable",
            )
            self.assertEqual(a.query("EF(p1)")["status"], "reachable")
            rows.append(
                dict(
                    model=name,
                    zones=g["zone_nodes"],
                    old_zones=old["zone_nodes"],
                    full_zones=full["zone_nodes"],
                    cut_worlds=len(g["representatives"]),
                    edges=len(g["edges"]),
                    prefixes=prefixes,
                    modal_comparisons=checks,
                    witnesses=len(g["representatives"]),
                )
            )
        print("INDEPENDENT_BINDINGS", json.dumps(rows), flush=True)

    def test_witness_private_slots_and_mutation(self):
        for name in ("shape", "relay"):
            src = source_from_request(
                load("kp_independent_bindings/" + name + "_request"),
                allow_bindings=True,
            )
            g = explore(src)
            a = Analysis(src, g["layers"])
            r = a.query("EF(p10 & p11)", g)
            w = next(
                w for w in r["witness"]["worlds"] if w["id"] == r["witness"]["root"]
            )
            mem = w["observations"]["A"]["decisions"]
            self.assertEqual(mem["1:2:binding"], "Nonce#2")
            self.assertEqual(mem["2:2:binding"], "Nonce#1")
            self.assertFalse(
                any(k.endswith(":binding") for k in w["observations"]["I"]["decisions"])
            )
            if name == "relay":
                mem = w["observations"]["B"]["decisions"]
                self.assertEqual(mem["1:3:binding"], "Nonce#2")
                self.assertEqual(mem["2:3:binding"], "Nonce#1")
            sends = {
                (e["event"][0], e["event"][1]): e["message"]
                for e in w["execution"]
                if e["event"][2] == "send"
            }
            self.assertEqual(sends[1, 3], "<KB,Nonce#2>")
            self.assertEqual(sends[2, 3], "<KB,Nonce#1>")
            if name == "relay":
                self.assertEqual(sends[1, 4], "<KA,Nonce#2>")
                self.assertEqual(sends[2, 4], "<KA,Nonce#1>")
            bad = copy.deepcopy(w["execution"])
            next(e for e in bad if e["event"][:3] == [1, 3, "send"])[
                "message"
            ] = "<KB,Nonce#1>"
            with self.assertRaises(ValueError):
                verify_schedule(src, bad)

    def test_api_and_negative_controls(self):
        for name, status in [
            ("independent_shape", "sat"),
            ("independent_nonce", "unsat"),
        ]:
            p = preset(name)
            self.assertEqual(p["formula"], "EF(p10 & p11)")
            self.assertEqual(
                call(
                    {
                        "operation": "query",
                        "source": p["source"],
                        "formula": p["formula"],
                    }
                )["status"],
                status,
            )
            self.assertEqual(
                call(
                    {
                        "operation": "query",
                        "source": p["source"],
                        "formula": p["formula"],
                        "max_nodes": 1,
                    }
                )["status"],
                "unknown",
            )
        p = load("kp_independent_bindings/relay_request")
        for change in (
            {"binding_relays": ["1:3"]},
            {"binding_relays": ["1:3", "2:3", "2:4"]},
            {"receiver_bindings": {"1:2": "Nonce#2", "2:2": "Nonce#2"}},
            {"observe_receiver_decisions": False},
        ):
            q = copy.deepcopy(p)
            q["key_policy"].update(change)
            self.assertEqual(
                call({"operation": "vocabulary", "source": q})["status"], "unknown"
            )

    def test_explicit_world_limit(self):
        src = source_from_request(
            load("kp_independent_bindings/shape_request"), allow_bindings=True
        )
        g = explore(src)
        with self.assertRaisesRegex(ValueError, "Modal world cap exceeded"):
            Analysis(src, g["layers"], max_worlds=1)
        with self.assertRaisesRegex(ValueError, "Invalid modal world cap"):
            Analysis(src, g["layers"], max_worlds=50001)
        self.assertEqual(
            Analysis(src, g["layers"], max_worlds=50000).query("EF(p10 & p11)")[
                "status"
            ],
            "reachable",
        )

    def test_exact_forgetting_previous_models(self):
        for name in (
            "aamas_demo/timing",
            "kp_nd_synthesis/five_parameter_model",
            "kp_multibinding/timed_shape_request",
            "kp_multibinding/timed_nonce_request",
        ):
            src = source_from_request(load(name), allow_bindings=True)
            g = explore(src)
            old = explore(src, forget_dead=False)
            self.assertEqual(g["layers"], old["layers"])
            self.assertEqual(g["edges"], old["edges"])
            self.assertLessEqual(g["zone_nodes"], old["zone_nodes"])
        print("CLOCK_FORGETTING previous-model differential passed", flush=True)


if __name__ == "__main__":
    unittest.main()
