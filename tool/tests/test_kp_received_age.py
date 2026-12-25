"""Actual payload age: structural mutation tests and exact-rational replay."""

import copy, json, shutil, sys, unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_received_age import sample
from project_import import import_project, model_dir, PROJECTS, load_projects
from sstis_engine import MODELS
from kp_joint_oracle import audit_singleton
from kp_finite_knowledge import verify_compiled
from kp_active_oracle import check
from trace_audit import replay, rational
from app import solve
from scenario_tools import TRANS


class ReceivedTermAge(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def imported(self, case="shape_both", req=None):
        k = import_project(req or sample(case), MODELS)["model"]
        self.created.append(k)
        d = model_dir(k)
        return k, d, json.loads((d / "observer_metadata.json").read_text())

    def test_provenance_reload_hidden_clocks(self):
        k, d, m = self.imported()
        verify_compiled(d, MODELS[k])
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[k], MODELS[k])
        self.assertTrue(MODELS[k]["timed_variant"])
        a = m["active_delivery"]
        t = a["received_term_timers"]
        self.assertEqual(set(t), {"Nonce#1", "Nonce#2"})
        self.assertEqual({v["clock"] for v in t.values()}, {"x3", "x4"})
        self.assertEqual(t["Nonce#1"]["generation_session"], 1)
        self.assertEqual(t["Nonce#2"]["generation_session"], 2)
        old = next(v for v in a["decisions"] if v["message"] == "<KA,Nonce#1>")
        self.assertEqual(old["received_age"]["clock"], t["Nonce#1"]["clock"])
        self.assertNotEqual(
            old["deadline"]["generation_label"], old["received_age"]["generation_label"]
        )
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "received_age_generation_resets_checked"
            ],
            2,
        )
        self.assertNotRegex((d / "kp_message.obs").read_text(), r"\bx[34]\b")
        self.assertTrue(
            all(not v for v in m["kp_knowledge"]["components"]["I"]["decision_memory"])
        )
        self.assertTrue(
            all(not v for v in m["kp_knowledge"]["components"]["B"]["decision_memory"])
        )
        with self.assertRaisesRegex(ValueError, "Untimed discrete oracle"):
            check((d / "model.nta").read_text(), m)

    def test_atomic_validation_and_undefined_age(self):
        req = sample("shape_both")
        p = json.loads(req["key_policy"])
        before = set(MODELS)
        existing = set(PROJECTS.iterdir())
        for v in (
            None,
            [],
            {},
            {"2:2": True},
            {"2:2": -1},
            {"2:2": 1.5},
            {"2:2": "5"},
            {"2:2": 10001},
            {"2:1": 5},
            {"3:2": 5},
        ):
            with self.subTest(v=v), self.assertRaises(ValueError):
                import_project(
                    dict(req, key_policy=json.dumps({**p, "received_term_max_age": v})),
                    MODELS,
                )
        p["delivery_choices"]["2:2"]["inject"].append("<KA,A>")
        with self.assertRaisesRegex(ValueError, "unique explicit generation"):
            import_project(dict(req, key_policy=json.dumps(p)), MODELS)
        self.assertEqual(set(MODELS), before)
        self.assertEqual(set(PROJECTS.iterdir()), existing)

    def test_mutated_guard_reset_and_provenance(self):
        k, d, m = self.imported()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        active = m["active_delivery"]
        old = next(v for v in active["decisions"] if v["message"] == "<KA,Nonce#1>")
        clock = old["received_age"]["clock"]
        lim = old["received_age"]["limit"]
        gen = old["received_age"]["generation_label"]
        send = next(
            v["send_label"]
            for v in active["branches"]
            if v.get("message") == old["message"]
        )

        def mutate(label, func):
            return TRANS.sub(
                lambda a: (
                    f"transition {a[1]} {a[2]} {a[3]}\n{func(a[4])}end"
                    if int(a[3]) == label
                    else a[0]
                ),
                model,
            )

        cases = [
            mutate(gen, lambda s: s.replace(" " + clock, "")),
            mutate(send, lambda s: s + "reset " + clock + "\n"),
            mutate(
                old["decision_label"],
                lambda s: s.replace(clock + " <= " + str(lim), "x4 <= " + str(lim)),
            ),
            mutate(
                old["decision_label"], lambda s: s.replace(clock + " <=", clock + " <")
            ),
            mutate(
                old["age_reject_label"],
                lambda s: s.replace(clock + " >", clock + " >="),
            ),
            mutate(old["age_reject_label"], lambda s: s.replace("x2 <= 5\n", "")),
        ]
        for i, v in enumerate(cases):
            self.assertNotEqual(v, model)
            with self.subTest(i=i), self.assertRaises(ValueError):
                audit_singleton(v, obs, m, src)
        bad = copy.deepcopy(m)
        bad["active_delivery"]["received_term_timers"]["Nonce#1"][
            "generation_label"
        ] = 7
        with self.assertRaisesRegex(ValueError, "differs from source"):
            audit_singleton(model, obs, bad, src)
        bad = copy.deepcopy(m)
        next(
            x
            for x in bad["active_delivery"]["decisions"]
            if x["message"] == old["message"]
        )["received_age"]["generation_session"] = 2
        with self.assertRaisesRegex(ValueError, "provenance differs"):
            audit_singleton(model, obs, bad, src)

    def test_age_boundary_exact_rational(self):
        k, d, m = self.imported("age_only")
        model = (d / "model.nta").read_text()
        root = int(MODELS[k]["kp_experiment"]["completion_atoms"]["1"][1:])
        v = solve(
            dict(
                model=k,
                engine="sstiis",
                profile="kp_message",
                formula_text=f"EF(p{root})",
                bound=10,
                depth_mode="exact",
                trace=True,
            )
        )
        self.assertEqual(v["status"], "sat")
        self.assertEqual(v["witness_audit"]["status"], "validated")
        w = copy.deepcopy(v["root_witness"])
        age = Fraction(v["witness_audit"]["events"][-1]["received_term_age"])
        last = w[-2]
        delay = rational(last["time_value"]) + 3 - age
        last["time_value"] = f"(/ {delay.numerator} {delay.denominator})"
        res = replay(model, w, "sstiis", root, m)
        self.assertEqual(res["events"][-1]["received_term_age"], "3")
        self.assertEqual(res["events"][-1]["generation_session"], 1)
        late = delay + Fraction(1, 1000)
        last["time_value"] = f"(/ {late.numerator} {late.denominator})"
        with self.assertRaisesRegex(ValueError, "No enabled source transition"):
            replay(model, w, "sstiis", root, m)
        d0 = m["active_delivery"]["decisions"][0]
        target = int(d0["age_reject_atom"][1:])
        t = solve(
            dict(
                model=k,
                engine="sstiis",
                profile="kp_message",
                formula_text=f"EF(p{target})",
                bound=10,
                depth_mode="exact",
                trace=True,
            )
        )
        self.assertEqual(t["status"], "sat")
        self.assertEqual(t["witness_audit"]["status"], "validated")
        self.assertGreater(
            Fraction(t["witness_audit"]["events"][-1]["received_term_age"]), 3
        )
        tw = copy.deepcopy(t["root_witness"])
        last["time_value"] = f"(/ {delay.numerator} {delay.denominator})"
        self.assertEqual(
            [x["actions"] for x in tw[:-1]], [x["actions"] for x in w[:-1]]
        )
        for a, b in zip(tw, w):
            a["time_value"] = b["time_value"]
        with self.assertRaisesRegex(ValueError, "No enabled source transition"):
            replay(model, tw, "sstiis", target, m)

    def test_nonce_binding_and_shared_clock_across_slots(self):
        k, d, m = self.imported("nonce_both")
        a = m["active_delivery"]
        self.assertEqual(set(a["received_term_timers"]), {"Nonce#2"})
        old = next(v for v in a["decisions"] if v["message"] == "<KA,Nonce#1>")
        self.assertEqual(old["outcome"], "reject")
        self.assertNotIn("received_age", old)
        self.assertNotIn("age_reject_atom", old)
        req = sample("shape_both")
        p = json.loads(req["key_policy"])
        p["delivery_choices"]["1:2"] = {"drop": True, "inject": ["<KA,Nonce#1>"]}
        p["receiver_checks"]["1:2"] = "session_nonce"
        p["received_term_max_age"]["1:2"] = 3
        req["key_policy"] = json.dumps(p)
        k, d, m = self.imported(req=req)
        a = m["active_delivery"]
        self.assertEqual(len(a["received_term_timers"]), 2)
        shared = [
            x["received_age"]
            for x in a["decisions"]
            if x.get("received_age", {}).get("term") == "Nonce#1"
        ]
        self.assertEqual(len({x["clock"] for x in shared}), 1)
        self.assertEqual({x["limit"] for x in shared}, {3, 5})
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "received_age_generation_resets_checked"
            ],
            2,
        )


if __name__ == "__main__":
    unittest.main()
