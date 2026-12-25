"""Threshold observations: policy, projection, native trace and mutation checks."""

import copy, json, shutil, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_timing_observations import sample, projection
from project_import import import_project, model_dir, PROJECTS, load_projects
from sstis_engine import MODELS
from kp_joint_oracle import audit_singleton
from kp_finite_knowledge import verify_compiled
from property_atoms import atoms
from app import solve


class TimingKnowledge(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def imported(self, case="both_reports", req=None):
        k = import_project(req or sample(case), MODELS)["model"]
        self.created.append(k)
        d = model_dir(k)
        return k, d, json.loads((d / "observer_metadata.json").read_text())

    def test_reload_and_report_properties(self):
        k, d, m = self.imported()
        verify_compiled(d, MODELS[k])
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[k], MODELS[k])
        kp = m["kp_knowledge"]
        self.assertEqual(
            kp["timing_observation"]["slots"], {"2:2": ["deadline", "received_age"]}
        )
        for key, p in kp["properties"].items():
            if ":timing:" in key:
                self.assertTrue(key.startswith("A:"))
                self.assertEqual(
                    atoms(d / "model.nta")[int(p[1:])]["kind"], "local_timing_report"
                )
        self.assertTrue(
            all(
                not v
                for a in ("B", "I")
                for v in kp["components"][a]["decision_memory"]
            )
        )
        self.assertNotRegex((d / "kp_message.obs").read_text(), r"\bx\d+\b")
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "local_timing_valuations_checked"
            ],
            80,
        )

    def test_projection_preserves_every_outgoing_label(self):
        _, base, _ = self.imported("verdict_only")
        for case in ("deadline_only", "both_reports"):
            _, rich, _ = self.imported(case)
            r = projection(base, rich)
            self.assertEqual(r["status"], "validated")
            self.assertEqual(r["agents"]["A"]["base_states"], 12)
            self.assertEqual(r["agents"]["A"]["refined_states"], 20)

    def test_invalid_policies_atomically_rejected(self):
        req = sample("both_reports")
        p = json.loads(req["key_policy"])
        before = set(MODELS)
        existing = set(PROJECTS.iterdir())
        for value in (
            None,
            True,
            {},
            [],
            {"2:2": []},
            {"2:2": "deadline"},
            {"2:2": ["deadline", "deadline"]},
            {"2:2": ["clock"]},
            {"1:2": ["deadline"]},
            {"2:2": [{}]},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                import_project(
                    dict(
                        req,
                        key_policy=json.dumps(
                            {**p, "receiver_timing_observations": value}
                        ),
                    ),
                    MODELS,
                )
        for change in (
            {"observe_receiver_decisions": False},
            {
                "receiver_deadlines": {"2:2": 5},
                "receiver_timing_observations": {"2:2": ["deadline", "received_age"]},
                "received_term_max_age": None,
            },
        ):
            with self.assertRaises(ValueError):
                import_project(
                    dict(req, key_policy=json.dumps({**p, **change})), MODELS
                )
        q = copy.deepcopy(p)
        q.pop("receiver_deadlines")
        with self.assertRaisesRegex(ValueError, "unconfigured timing check"):
            import_project(dict(req, key_policy=json.dumps(q)), MODELS)
        self.assertEqual(set(MODELS), before)
        self.assertEqual(set(PROJECTS.iterdir()), existing)

    def test_mutated_report_state_and_properties_fail_audit(self):
        _, d, m = self.imported()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        changed = copy.deepcopy(m)
        changed["kp_knowledge"]["components"]["I"]["decision_memory"][0] = {
            "2:2:deadline": "pass"
        }
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)
        changed = copy.deepcopy(m)
        a = changed["kp_knowledge"]["components"]["A"]["decision_memory"]
        i = next(i for i, v in enumerate(a) if v.get("2:2:deadline") == "fail")
        a[i]["2:2:received_age"] = "fail"
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)
        changed = copy.deepcopy(m)
        p = changed["kp_knowledge"]["properties"]
        x = "A:timing:2:2:received_age:pass"
        y = "A:timing:2:2:received_age:fail"
        p[x], p[y] = p[y], p[x]
        with self.assertRaises(ValueError):
            audit_singleton(model, obs, changed, src)
        changed = copy.deepcopy(m)
        changed["kp_knowledge"]["timing_observation"]["slots"] = {"2:2": ["deadline"]}
        with self.assertRaisesRegex(ValueError, "policy and metadata differ"):
            audit_singleton(model, obs, changed, src)

    def test_exact_native_trace_reports_and_skipped_checks(self):
        k, d, m = self.imported()
        a = m["active_delivery"]
        old = next(v for v in a["decisions"] if v["message"] == "<KA,Nonce#1>")
        plain = next(v for v in a["decisions"] if v["message"] == "A")
        for target, bound, want in [
            (
                old["age_reject_atom"],
                18,
                {"2:2:deadline": "pass", "2:2:received_age": "fail"},
            ),
            (old["timeout_atom"], 18, {"2:2:deadline": "fail"}),
            (
                old["accepted_atom"],
                18,
                {"2:2:deadline": "pass", "2:2:received_age": "pass"},
            ),
            (plain["rejected_atom"], 12, {}),
        ]:
            with self.subTest(target=target):
                v = solve(
                    dict(
                        model=k,
                        engine="sstiis",
                        profile="kp_message",
                        formula_text=f"EF({target})",
                        bound=bound,
                        depth_mode="exact",
                        trace=True,
                    )
                )
                self.assertEqual(v["status"], "sat")
                a = v["witness_audit"]
                self.assertEqual(a["status"], "validated", a)
                t = a["term_knowledge_audit"]["timing_report_audit"]
                self.assertEqual(t["status"], "validated")
                self.assertEqual(t["final_reports"], {"A": want, "B": {}, "I": {}})

    def test_age_only_sensor_never_requires_deadline(self):
        req = sample("both_reports")
        p = json.loads(req["key_policy"])
        p.pop("receiver_deadlines")
        p["receiver_timing_observations"] = {"2:2": ["received_age"]}
        req["key_policy"] = json.dumps(p)
        _, _, m = self.imported(req=req)
        kp = m["kp_knowledge"]
        self.assertNotIn("A:timing:2:2:deadline:fail", kp["properties"])
        self.assertTrue(
            any(
                x.get("2:2:received_age") == "fail"
                for x in kp["components"]["A"]["decision_memory"]
            )
        )


if __name__ == "__main__":
    unittest.main()
