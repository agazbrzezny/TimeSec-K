"""Finite binding import, local gates, independent graph and mutation checks."""

import copy, json, shutil, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_binding import sample
from project_import import import_project, model_dir, PROJECTS, load_projects
from sstis_engine import MODELS
from kp_joint_oracle import audit_singleton
from kp_active_oracle import check
from kp_finite_knowledge import verify_compiled
from scenario_tools import parse_nta
from property_atoms import atoms
from app import solve


class Binding(unittest.TestCase):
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

    def test_import_reload_and_binding_scope(self):
        k, d, m = self.imported()
        verify_compiled(d, MODELS[k])
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[k], MODELS[k])
        kp = m["kp_knowledge"]
        paths = m["active_delivery"]["binding_paths"]
        wrong = next(r for r in paths if not r["match"])
        self.assertEqual(wrong["message"], "<KB,Nonce#1|A>")
        self.assertEqual(wrong["bound_value"], "Nonce#1")
        self.assertEqual(kp["binding_observation"]["slots"], {"2:2": "Nonce#2"})
        props = kp["properties"]
        self.assertEqual(
            atoms(d / "model.nta")[int(props["A:binding:2:2:Nonce#1"][1:])]["kind"],
            "local_binding",
        )
        self.assertFalse(
            any(":binding:" in k and not k.startswith("A:") for k in props)
        )
        self.assertTrue(
            all(
                not v
                for a in ("B", "I")
                for v in kp["components"][a]["decision_memory"]
            )
        )
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "binding_continuation_edges_checked"
            ],
            2,
        )

    def test_local_send_requires_value_even_if_both_known(self):
        _, d, m = self.imported()
        kp = m["kp_knowledge"]
        a = kp["components"]["A"]
        _, blocks, _ = parse_nta((d / "model.nta").read_text())
        edges = blocks[a["component"]][1]
        paths = m["active_delivery"]["binding_paths"]
        normal = next(r for r in paths if r["match"])
        wrong = next(r for r in paths if not r["match"])
        both = [
            i for i, t in enumerate(a["states"]) if {"Nonce#1", "Nonce#2"} <= set(t)
        ]
        self.assertTrue(both)
        for i in both:
            mem = a["decision_memory"][i]
            sent = {e.label for e in edges if e.src == i}
            value = mem.get("2:2:binding")
            self.assertEqual(normal["send_label"] in sent, value == "Nonce#2")
            self.assertEqual(wrong["send_label"] in sent, value == "Nonce#1")
        self.assertTrue(
            any(a["decision_memory"][i].get("2:2:binding") == "Nonce#1" for i in both)
        )
        self.assertTrue(
            any(a["decision_memory"][i].get("2:2:binding") == "Nonce#2" for i in both)
        )

    def test_discrete_global_shape_vs_nonce(self):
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
            self.assertEqual(old["wrong_rejection_reachable"], case == "nonce")

    def test_invalid_policies_atomically_rejected(self):
        req = sample("shape")
        req["name"] = "Finite binding: invalid"
        p = json.loads(req["key_policy"])
        before = set(PROJECTS.iterdir())
        before_models = set(MODELS)
        for change in (
            {"receiver_bindings": {}},
            {"receiver_bindings": {"2:2": "Nonce#1"}},
            {"receiver_bindings": {"1:2": "Nonce#1"}},
            {"receiver_bindings": {"2:2": []}},
            {"observe_receiver_decisions": False},
            {
                "delivery_choices": {
                    **p["delivery_choices"],
                    "2:3": {"drop": True, "inject": []},
                }
            },
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                import_project(
                    dict(req, key_policy=json.dumps({**p, **change})), MODELS
                )
        for ab in (
            req["ab"].rsplit("\n", 1)[0],
            req["ab"].replace("3. A -> B", "3. B -> A"),
            req["ab"].replace("{Nonce, A}KB", "A"),
            req["ab"] + "\n4. B -> A : A",
        ):
            with self.subTest(ab=ab), self.assertRaises(ValueError):
                import_project(dict(req, ab=ab), MODELS)
        # Concurrency-safe check: none of our invalid names were published.
        self.assertFalse(
            any(
                (d / "record.json").exists()
                and json.loads((d / "record.json").read_text()).get("label")
                == "Finite binding: invalid"
                for d in set(PROJECTS.iterdir()) - before
            )
        )
        self.assertEqual(set(MODELS), before_models)

    def test_mutated_paths_edges_memory_and_props_rejected(self):
        _, d, m = self.imported()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        wrong = next(r for r in m["active_delivery"]["binding_paths"] if not r["match"])
        changed = copy.deepcopy(m)
        next(r for r in changed["active_delivery"]["binding_paths"] if not r["match"])[
            "message"
        ] = "<KB,Nonce#2|A>"
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)
        needle = f'transition {wrong["accepted_location"]} {wrong["transit_location"]} {wrong["send_label"]}\nreset x1'
        self.assertIn(needle, model)
        with self.assertRaises(ValueError):
            audit_singleton(
                model.replace(needle, needle.replace("reset x1", "reset x0"), 1),
                obs,
                m,
                src,
            )
        changed = copy.deepcopy(m)
        changed["kp_knowledge"]["components"]["I"]["decision_memory"][0] = {
            "2:2:binding": "Nonce#1"
        }
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)
        changed = copy.deepcopy(m)
        p = changed["kp_knowledge"]["properties"]
        x = "A:binding:2:2:Nonce#1"
        y = "A:binding:2:2:Nonce#2"
        p[x], p[y] = p[y], p[x]
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)

    def test_timing_guard_and_binding_audited(self):
        k, d, m = self.imported("timed_shape")
        wrong = next(p for p in m["active_delivery"]["binding_paths"] if not p["match"])
        old = next(
            d
            for d in m["active_delivery"]["decisions"]
            if d["message"] == "<KA,Nonce#1>"
        )
        for atom, bound, expected in [
            (wrong["completion_atom"], 24, "Nonce#1"),
            (old["age_reject_atom"], 18, None),
        ]:
            v = solve(
                dict(
                    model=k,
                    engine="sstiis",
                    profile="kp_message",
                    formula_text=f"EF({atom})",
                    bound=bound,
                    depth_mode="exact",
                    trace=True,
                )
            )
            self.assertEqual(v["status"], "sat")
            a = v["witness_audit"]
            self.assertEqual(a["status"], "validated")
            t = a["term_knowledge_audit"]
            self.assertEqual(t["timing_report_audit"]["status"], "validated")
            self.assertEqual(
                t["final_decision_memory"]["A"].get("2:2:binding"), expected
            )
            if expected:
                self.assertEqual(t["binding_sends"][0]["message"], "<KB,Nonce#1|A>")
            else:
                self.assertFalse(t["binding_sends"])


if __name__ == "__main__":
    unittest.main()
