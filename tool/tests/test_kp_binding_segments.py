"""Finite disjoint same-session binding segments: independent path and modal checks."""

import copy, json, unittest
from kp_segment_generator import generate, configuration
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis, schedule, path_for, verify_schedule
from kp_epistemic_partitions import parse
from kp_source_nd import synthesize, prepare, evaluate
from fractions import Fraction
from test_kp_timed_evidence import oracle


def src(p):
    return source_from_request(
        p, allow_bindings=True, max_sessions=5, max_session_steps=30
    )


class SegmentTests(unittest.TestCase):
    def test_graphs_modal_and_certificates(self):
        results = []
        for mode, expected in {
            "shape": (True, True, True),
            "nonce": (False, False, False),
            "shape_nonce": (False, True, False),
            "nonce_shape": (False, False, True),
        }.items():
            s = src(generate(policy=mode))
            g = explore(s)
            full = explore(s, project_clocks=False, cache_actions=False)
            prefix = s.explore()
            for b in (full, prefix):
                self.assertEqual(g["layers"], b["layers"])
                self.assertEqual(g["edges"], b["edges"])
            a = Analysis(s, g["layers"])
            self.assertEqual(a.query("EF(p1)")["status"], "reachable")
            self.assertEqual(a.query("EF(p0)")["status"], "unreachable")
            for f, truth in zip(
                ("EF(p11 & p12)", "EF(p10 & p11 & ~p12)", "EF(p10 & ~p11 & p12)"),
                expected,
            ):
                self.assertEqual(a.query(f)["status"] == "reachable", truth)
            self.assertEqual(a.query("EF(p1 & p10)")["status"], "unreachable")
            count = 0
            for depth in (None, 0, 7, max(g["layers"])):
                c = Analysis(s, g["layers"], depth)
                ref = oracle(c.worlds, s.agents)
                for p in c.vocabulary:
                    for op in ("K[A]", "K[B]", "K[I]", "E[A,B]", "D[A,B]", "C[A,B]"):
                        for f in (
                            f"EF({op}(p{p}))",
                            f"EF(p{p} & ~{op}(p{p}))",
                            f"EF(K[A](~{op}(p{p})))",
                        ):
                            ast = parse(f)
                            self.assertEqual(ref(ast), c.index.evaluate(ast))
                            count += len(c.states)
            for k, state in g["representatives"]:
                rows, end = schedule(s, path_for(g, k, state))
                self.assertEqual(end, state)
                self.assertEqual(verify_schedule(s, rows), state)
            results.append(
                {
                    "policy": mode,
                    "zones": g["zone_nodes"],
                    "full_zones": full["zone_nodes"],
                    "worlds": len(a.states),
                    "edges": len(g["edges"]),
                    "prefixes": prefix["prefixes"],
                    "modal_comparisons": count,
                    "witnesses": len(g["representatives"]),
                }
            )
        print("SEGMENT_VALIDATION", json.dumps(results), flush=True)

    def test_both_wrong_and_persistent_first(self):
        s = src(generate())
        g = explore(s)
        a = Analysis(s, g["layers"])
        for f, second in [("EF(p11 & p12)", "Y#1"), ("EF(p10 & p11 & ~p12)", "M#1")]:
            w = a.query(f, g)["witness"]
            root = next(x for x in w["worlds"] if x["id"] == w["root"])
            m = root["observations"]
            self.assertEqual(m["A"]["decisions"]["1:2:binding"], "X#1")
            self.assertEqual(m["B"]["decisions"]["1:5:binding"], second)
            self.assertFalse(any(k.endswith(":binding") for k in m["I"]["decisions"]))
            sends = {
                e["event"][1]: e["message"]
                for e in root["execution"]
                if e["event"][2] == "send"
            }
            self.assertEqual(sends[3], "<KB,X#1>")
            self.assertEqual(sends[6], "<KA," + second + ">")
            self.assertIn("p2", root["atoms"])
            self.assertNotIn("p4", root["atoms"])
            self.assertNotIn("p1", root["atoms"])
            if second == "M#1":
                self.assertIn("p8", root["atoms"])
                self.assertNotIn("p6", root["atoms"])
            bad = copy.deepcopy(root["execution"])
            next(e for e in bad if e["event"][1:3] == [3, "send"])[
                "message"
            ] = "<KB,N#1>"
            with self.assertRaises(ValueError):
                verify_schedule(s, bad)

    def test_reject_ambiguous_segments(self):
        p = generate()
        for ends in (
            {"1:2": 6, "1:5": 6},
            {"1:2": 3},
            {"1:2": 2, "1:5": 6},
            {"1:2": True, "1:5": 6},
            None,
        ):
            q = copy.deepcopy(p)
            q["key_policy"]["binding_ends"] = ends
            with self.assertRaises(ValueError):
                src(q)
        q = copy.deepcopy(p)
        q["ab"] = q["ab"].replace("6. B -> A : {M}KA", "6. B -> A : {M}KA | {N}KA")
        with self.assertRaisesRegex(ValueError, "bound name used after"):
            src(q)
        with self.assertRaises(ValueError):
            source_from_request(p)
        with self.assertRaises(ValueError):
            src(generate(1, 1, deadline=-1))

    def test_two_sessions_four_slots_and_cache(self):
        s = src(generate(2, 2))
        a = explore(s, cache_actions=True)
        b = explore(s, cache_actions=False)
        self.assertEqual(a["layers"], b["layers"])
        self.assertEqual(a["edges"], b["edges"])
        self.assertEqual(a["zone_nodes"], b["zone_nodes"])
        self.assertGreater(a["action_cache"]["hits"], 0)
        c = Analysis(s, a["layers"])
        v = c.vocabulary
        ps = [
            p
            for p, label in v.items()
            if "completed with foreign payload" in label and ": binding " in label
        ]
        self.assertEqual(len(ps), 4)
        f = "EF(" + " & ".join("p" + str(p) for p in ps) + ")"
        w = c.query(f, a)["witness"]
        r = next(x for x in w["worlds"] if x["id"] == w["root"])
        m = r["observations"]
        self.assertEqual(m["A"]["decisions"]["1:2:binding"], "X#1")
        self.assertEqual(m["A"]["decisions"]["2:2:binding"], "X#2")
        self.assertEqual(m["B"]["decisions"]["1:5:binding"], "Y#1")
        self.assertEqual(m["B"]["decisions"]["2:5:binding"], "Y#2")
        self.assertEqual(verify_schedule(s, r["execution"]), c.states[r["id"]])
        print(
            "FOUR_SLOTS",
            a["zone_nodes"],
            len(c.states),
            len(a["edges"]),
            a["action_cache"],
            flush=True,
        )

    def test_generator_api(self):
        from kp_timed_lab_api import call, preset

        for mode, expected in [
            ("shape", "sat"),
            ("nonce", "unsat"),
            ("shape_nonce", "unsat"),
            ("nonce_shape", "unsat"),
        ]:
            p = preset("segment_" + mode)
            self.assertEqual(
                call(
                    {
                        "operation": "query",
                        "source": p["source"],
                        "formula": p["formula"],
                    }
                )["status"],
                expected,
            )
        p = call(
            {"operation": "generate", "sessions": 2, "active": 2, "policy": "shape"}
        )
        self.assertEqual(p["status"], "complete")
        self.assertEqual(len(p["source"]["key_policy"]["binding_ends"]), 4)
        self.assertIsNone(p["synthesis"])
        self.assertEqual(
            call(
                {"operation": "query", "source": p["source"], "formula": p["formula"]}
            )["status"],
            "sat",
        )
        for fields in (
            {"sessions": 6},
            {"sessions": 1, "active": 2},
            {"sessions": True},
            {"policy": "invalid"},
            {"age": -1},
            {"source": {}},
        ):
            self.assertEqual(
                call({"operation": "generate", **fields})["status"], "unknown"
            )

    def test_synthesis_all_representatives(self):
        for mode in ("shape", "nonce", "shape_nonce", "nonce_shape"):
            p = generate(policy=mode)
            req = configuration()
            r = synthesize(p, req)
            s, names = prepare(p, req)
            count = 0
            for cell in r["cells"]:
                point = dict(zip(names, map(Fraction, cell["representative"])))
                for kind, slots in req["assignments"].items():
                    for slot, name in slots.items():
                        (s.deadlines if kind == "deadline" else s.ages)[slot] = point[
                            name
                        ]
                g = explore(s, project_clocks=False, cache_actions=False)
                v = evaluate(s, g["layers"], req)
                self.assertEqual(
                    {q["name"]: q["status"] for q in v["queries"]},
                    {q["name"]: q["status"] for q in cell["queries"]},
                )
                self.assertEqual(v["goals"], cell["goals"])
                count += len(v["queries"])
            print(
                "SEGMENT_SYNTHESIS",
                mode,
                r["certificate"]["cell_count"],
                r["counts"],
                r["goals"],
                "verified",
                count,
                flush=True,
            )


if __name__ == "__main__":
    unittest.main()
