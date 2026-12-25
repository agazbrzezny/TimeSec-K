"""Relay chain compilation, exhaustive local/global audits and mutation tests."""

import copy, json, shutil, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_multibinding import sample
from project_import import import_project, model_dir, load_projects
from sstis_engine import MODELS
from kp_joint_oracle import audit_singleton
from kp_active_oracle import check
from kp_finite_knowledge import verify_compiled
from scenario_tools import parse_nta


class MultiBinding(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def imported(self, case="shape", req=None):
        k = import_project(req or sample(case), MODELS)["model"]
        self.created.append(k)
        d = model_dir(k)
        return k, d, json.loads((d / "observer_metadata.json").read_text())

    def test_import_reload_and_private_bindings(self):
        k, d, m = self.imported()
        verify_compiled(d, MODELS[k])
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[k], MODELS[k])
        a = m["active_delivery"]
        p = m["kp_knowledge"]["properties"]
        wrong = [v for v in a["binding_paths"] if not v["match"]]
        self.assertEqual(
            [(r["receiver"], r["slot"], r["message"]) for r in wrong],
            [("A", "2:2", "<KB,Nonce#1>"), ("B", "2:3", "<KA,Nonce#1>")],
        )
        self.assertEqual(wrong[1]["decision_label"], wrong[0]["deliver_label"])
        self.assertEqual(
            {k for k in p if ":binding:" in k},
            {
                f"{a}:binding:{s}:Nonce#{i}"
                for a, s in [("A", "2:2"), ("B", "2:3")]
                for i in [1, 2]
            },
        )
        self.assertTrue(
            all(not v for v in m["kp_knowledge"]["components"]["I"]["decision_memory"])
        )

    def test_value_gates_and_receive_binding(self):
        _, d, m = self.imported()
        paths = m["active_delivery"]["binding_paths"]
        kp = m["kp_knowledge"]
        _, blocks, _ = parse_nta((d / "model.nta").read_text())
        for a, slot in [("A", "2:2"), ("B", "2:3")]:
            c = kp["components"][a]
            edges = blocks[c["component"]][1]
            both = [
                i for i, t in enumerate(c["states"]) if {"Nonce#1", "Nonce#2"} <= set(t)
            ]
            self.assertTrue(both)
            for i in both:
                mem = c["decision_memory"][i]
                sent = {e.label for e in edges if e.src == i}
                for r in paths:
                    if r["receiver"] == a:
                        self.assertEqual(
                            r["send_label"] in sent,
                            mem.get(slot + ":binding") == r["bound_value"],
                        )
        b = kp["components"]["B"]
        edges = blocks[b["component"]][1]
        wrong = next(r for r in paths if r["receiver"] == "B" and not r["match"])
        bound = [
            e
            for e in edges
            if e.label == wrong["decision_label"] and e.src < len(b["states"])
        ]
        self.assertTrue(bound)
        for e in bound:
            self.assertNotIn("2:3:binding", b["decision_memory"][e.src])
            self.assertIn("KB-", b["states"][e.src])
            self.assertEqual(b["decision_memory"][e.dst]["2:3:binding"], "Nonce#1")

    def test_discrete_shape_nonce_comparison(self):
        for case in ("shape", "nonce"):
            _, d, m = self.imported(case)
            r = check((d / "model.nta").read_text(), m)
            self.assertEqual(r["status"], "validated")
            paths = m["active_delivery"]["binding_paths"]
            self.assertEqual(any(not p["match"] for p in paths), case == "shape")
            self.assertTrue(
                all(p["completion_reachable"] for p in r["binding_paths_reachable"])
            )
            old = next(
                v for v in r["receiver_outcomes"] if v["message"] == "<KA,Nonce#1>"
            )
            self.assertTrue(old["receipt_reachable"])
            self.assertEqual(old["wrong_acceptance_reachable"], case == "shape")

    def test_longer_three_relay_suffix(self):
        req = sample("shape")
        p = json.loads(req["key_policy"])
        p["binding_relays"] = ["2:3", "2:4", "2:5"]
        req["ab"] += "\n5. A -> B : {Nonce}KB\n6. B -> A : {Nonce}KA"
        req["key_policy"] = json.dumps(p)
        _, d, m = self.imported(req=req)
        r = check((d / "model.nta").read_text(), m)
        wrong = [v for v in m["active_delivery"]["binding_paths"] if not v["match"]]
        self.assertEqual([x["receiver"] for x in wrong], ["A", "B", "A", "B"])
        self.assertTrue(
            all(x["successor_delivery_reachable"] for x in r["binding_paths_reachable"])
        )

    def test_relay_requires_decryption_not_just_known_payload(self):
        req = sample("shape")
        req["ab"] = req["ab"].replace("3. A -> B : {Nonce}KB", "3. A -> B : {Nonce}KI")
        _, d, m = self.imported(req=req)
        r = check((d / "model.nta").read_text(), m)
        self.assertTrue(
            all(not v["completion_reachable"] for v in r["binding_paths_reachable"])
        )
        b = m["kp_knowledge"]["components"]["B"]
        self.assertTrue(any("Nonce#2" in v for v in b["states"]))
        self.assertTrue(
            all(
                not any(k.startswith("2:3:binding") for k in mem)
                for mem in b["decision_memory"]
            )
        )

    def test_invalid_declarations(self):
        req = sample("shape")
        p = json.loads(req["key_policy"])
        before = set(MODELS)
        for relays in ([], ["2:4"], ["2:3", "2:3"], ["1:3"], ["2:3", "2:4"]):
            with self.subTest(relays=relays), self.assertRaises(ValueError):
                import_project(
                    dict(req, key_policy=json.dumps({**p, "binding_relays": relays})),
                    MODELS,
                )
        for ab in (
            req["ab"].replace("3. A -> B : {Nonce}KB", "3. A -> B : {Nonce, A}KB"),
            req["ab"].replace("4. B -> A", "4. A -> B"),
        ):
            with self.subTest(ab=ab), self.assertRaises(ValueError):
                import_project(dict(req, ab=ab), MODELS)
        self.assertEqual(before, set(MODELS))

    def test_mutation_rejected(self):
        _, d, m = self.imported("timed_shape")
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        wrong = [r for r in m["active_delivery"]["binding_paths"] if not r["match"]][-1]
        changed = copy.deepcopy(m)
        next(
            r
            for r in changed["active_delivery"]["binding_paths"]
            if r["send_label"] == wrong["send_label"]
        )["message"] = "<KA,Nonce#2>"
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)
        needle = f'transition {wrong["accepted_location"]} {wrong["transit_location"]} {wrong["send_label"]}\nreset x1'
        self.assertIn(needle, model)
        # Attempt to reset the original nonce timer on relay SEND.
        clock = m["active_delivery"]["received_term_timers"]["Nonce#1"]["clock"]
        self.assertNotEqual(clock, "x1")
        with self.assertRaises(ValueError):
            audit_singleton(
                model.replace(needle, needle + "\nreset " + clock, 1), obs, m, src
            )
        changed = copy.deepcopy(m)
        changed["kp_knowledge"]["components"]["I"]["decision_memory"][0] = {
            "2:3:binding": "Nonce#1"
        }
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)


if __name__ == "__main__":
    unittest.main()
