"""Local decision products: finite native experiments and independent negative tests."""

import copy, json, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_decision import sample, reproduce
from project_import import import_project, model_dir, PROJECTS, load_projects
from sstis_engine import MODELS
from kp_joint_oracle import audit_singleton
from kp_active_oracle import check
from kp_finite_knowledge import verify_compiled
from property_atoms import atoms
from app import solve


class DecisionKnowledge(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def imported(self, case="own_decisions", req=None):
        k = import_project(req or sample(case), MODELS)["model"]
        self.created.append(k)
        d = model_dir(k)
        m = json.loads((d / "observer_metadata.json").read_text())
        return k, d, m

    def test_paired_native_and_complete_projection(self):
        with tempfile.TemporaryDirectory() as t:
            r = reproduce(Path(t) / "runs")
            self.assertEqual(r["status"], "validated")
            self.assertEqual(len(r["queries"]), 16)
            self.assertEqual(
                r["models"]["terms_only"]["projection"],
                r["models"]["own_decisions"]["projection"],
            )

    def test_recompile_reload_and_local_atom_kind(self):
        k, d, m = self.imported()
        verify_compiled(d, MODELS[k])
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[k], MODELS[k])
        kp = m["kp_knowledge"]
        p = kp["properties"]["A:decision:1:2:accept"]
        self.assertEqual(atoms(d / "model.nta")[int(p[1:])]["kind"], "local_decision")
        self.assertTrue(all(not v for v in kp["components"]["B"]["decision_memory"]))
        self.assertTrue(all(not v for v in kp["components"]["I"]["decision_memory"]))
        self.assertEqual(check((d / "model.nta").read_text(), m)["status"], "validated")

    def test_reject_invalid_observation_policies_atomically(self):
        req = sample("own_decisions")
        base = json.loads(req["key_policy"])
        before = set(MODELS)
        existing = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        for value in (1, "true", None, [], {}):
            p = copy.deepcopy(base)
            p["observe_receiver_decisions"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                import_project(dict(req, key_policy=json.dumps(p)), MODELS)
        p = copy.deepcopy(base)
        p.pop("receiver_checks")
        with self.assertRaises(ValueError):
            import_project(dict(req, key_policy=json.dumps(p)), MODELS)
        self.assertEqual(set(MODELS), before)
        self.assertEqual(set(PROJECTS.iterdir()), existing)

    def test_mutated_local_memory_and_valuation_rejected(self):
        k, d, m = self.imported()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        protoc = d / "model.protoc"
        changed = copy.deepcopy(m)
        changed["kp_knowledge"]["components"]["I"]["decision_memory"][0] = {
            "1:2": "accept"
        }
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, protoc)
        changed = copy.deepcopy(m)
        a = changed["kp_knowledge"]["components"]["A"]
        i = next(
            i for i, v in enumerate(a["decision_memory"]) if v.get("1:2") == "accept"
        )
        a["decision_memory"][i] = {"1:2": "reject"}
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, protoc)
        changed = copy.deepcopy(m)
        p = changed["kp_knowledge"]["properties"]
        p["A:decision:1:2:accept"], p["A:decision:1:2:reject"] = (
            p["A:decision:1:2:reject"],
            p["A:decision:1:2:accept"],
        )
        with self.assertRaisesRegex(ValueError, "verdict proposition"):
            audit_singleton(model, obs, changed, protoc)

    def test_two_slots_local_memory_no_foreign_decision(self):
        req = sample("replay_ambiguity")
        p = json.loads(req["key_policy"])
        p["delivery_choices"]["1:2"] = {"drop": True, "inject": ["A"]}
        p["receiver_checks"]["1:2"] = "session_nonce"
        req["key_policy"] = json.dumps(p)
        k, d, m = self.imported(req=req)
        o = check((d / "model.nta").read_text(), m)
        self.assertEqual(o["status"], "validated")
        a = m["kp_knowledge"]["components"]["A"]
        self.assertTrue(
            any(
                x.get("1:2") == "accept" and x.get("2:2") == "accept"
                for x in a["decision_memory"]
            )
        )
        self.assertEqual(o["receiver_outcomes"][0]["own_verdict_recorded_only"], True)

    def test_nonacceptance_does_not_record_accept(self):
        k, d, m = self.imported()
        a = m["active_delivery"]
        plain = next(x for x in a["decisions"] if x["message"] == "A")
        p = m["kp_knowledge"]["properties"]["A:decision:1:2:reject"]
        v = solve(
            dict(
                model=k,
                engine="sstiis",
                formula_text=f'EF({plain["rejected_atom"]})',
                bound=12,
                trace=True,
            )
        )
        self.assertEqual(v["status"], "sat")
        self.assertEqual(
            v["witness_audit"]["term_knowledge_audit"]["final_decision_memory"],
            {"A": {"1:2": "reject"}, "B": {}, "I": {}},
        )
        drop = next(x for x in a["branches"] if x["kind"] == "drop")
        v = solve(
            dict(
                model=k,
                engine="sstiis",
                formula_text=f'EF({drop["atom"]})',
                bound=8,
                trace=True,
            )
        )
        self.assertEqual(v["status"], "sat")
        self.assertEqual(
            v["witness_audit"]["term_knowledge_audit"]["final_decision_memory"],
            {"A": {}, "B": {}, "I": {}},
        )


if __name__ == "__main__":
    unittest.main()
