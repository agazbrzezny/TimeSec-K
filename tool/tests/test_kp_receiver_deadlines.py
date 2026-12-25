"""Receiver deadlines: native bounded regression and independent negative tests."""

import copy, json, shutil, sys, unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_deadlines import sample
from project_import import import_project, model_dir, PROJECTS, load_projects
from sstis_engine import MODELS
from kp_joint_oracle import audit_singleton
from kp_finite_knowledge import verify_compiled
from kp_active_oracle import check
from trace_audit import replay, rational
from app import solve


class ReceiverDeadlines(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def imported(self, case="single", req=None):
        k = import_project(req or sample(case), MODELS)["model"]
        self.created.append(k)
        d = model_dir(k)
        m = json.loads((d / "observer_metadata.json").read_text())
        return k, d, m

    def test_import_reload_deadline_and_hidden_clock(self):
        k, d, m = self.imported()
        verify_compiled(d, MODELS[k])
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[k], MODELS[k])
        self.assertTrue(MODELS[k]["timed_variant"])
        self.assertEqual(
            m["active_delivery"]["receiver_deadlines"]["1:2"]["clock"], "x1"
        )
        self.assertNotIn("x1", (d / "kp_message.obs").read_text())
        self.assertNotIn("| ages", (d / "kp_message.obs").read_text())
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "deadline_timeout_edges_checked"
            ],
            2,
        )
        with self.assertRaisesRegex(ValueError, "Untimed discrete oracle"):
            check((d / "model.nta").read_text(), m)

    def test_malformed_deadline_policy_rejected_atomically(self):
        req = sample("single")
        p = json.loads(req["key_policy"])
        before = set(MODELS)
        existing = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        for value in (
            None,
            [],
            {},
            {"1:2": True},
            {"1:2": -1},
            {"1:2": 1.5},
            {"1:2": "5"},
            {"1:2": 10001},
            {"1:1": 5},
            {"2:2": 5},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                import_project(
                    dict(
                        req, key_policy=json.dumps({**p, "receiver_deadlines": value})
                    ),
                    MODELS,
                )
        self.assertEqual(set(MODELS), before)
        self.assertEqual(
            set(PROJECTS.iterdir()) if PROJECTS.exists() else set(), existing
        )

    def test_mutated_timing_edges_and_reset_rejected(self):
        k, d, m = self.imported()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        self.assertIn("reset x0 x1", model)
        for old, new in [
            ("reset x0 x1", "reset x0"),
            ("x1 <= 5", "x1 < 5"),
            ("x1 > 5", "x1 >= 5"),
            ("x1 <= 5", "x1 <= 6"),
            ("x0 >= 0", "x0 >= 0\nx1 <= 5"),
        ]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                audit_singleton(model.replace(old, new, 1), obs, m, src)
        bad = copy.deepcopy(m)
        bad["active_delivery"]["receiver_deadlines"]["1:2"]["limit"] = 6
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            audit_singleton(model, obs, bad, src)

    def test_boundary_and_exact_rational_replay(self):
        k, d, m = self.imported()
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
        age = Fraction(v["witness_audit"]["events"][-1]["response_age"])
        last_delay = w[-2]
        self.assertEqual(last_delay["depth"], 9)
        # Change only the last positive delay, after raw receipt. The same
        # action path then reaches the inclusive endpoint exactly.
        delay = rational(last_delay["time_value"]) + 5 - age
        last_delay["time_value"] = f"(/ {delay.numerator} {delay.denominator})"
        result = replay(model, w, "sstiis", root, m)
        self.assertEqual(result["events"][-1]["response_age"], "5")
        late = delay + Fraction(1, 1000)
        last_delay["time_value"] = f"(/ {late.numerator} {late.denominator})"
        with self.assertRaisesRegex(ValueError, "No enabled source transition"):
            replay(model, w, "sstiis", root, m)
        # The separate timeout trace must reject exact equality.
        d0 = m["active_delivery"]["decisions"][0]
        timeout = int(d0["timeout_atom"][1:])
        t = solve(
            dict(
                model=k,
                engine="sstiis",
                profile="kp_message",
                formula_text=f"EF(p{timeout})",
                bound=10,
                depth_mode="exact",
                trace=True,
            )
        )
        self.assertEqual(t["status"], "sat")
        self.assertEqual(t["witness_audit"]["status"], "validated")
        self.assertGreater(
            Fraction(t["witness_audit"]["events"][-1]["response_age"]), 5
        )
        # Copy the time schedule of the valid ACCEPT path at the exact limit
        # onto the same direct timeout path; reject it at equality.
        last_delay["time_value"] = f"(/ {delay.numerator} {delay.denominator})"
        tw = copy.deepcopy(t["root_witness"])
        self.assertEqual(
            [x["actions"] for x in tw[:-1]], [x["actions"] for x in w[:-1]]
        )
        for a, b in zip(tw, w):
            a["time_value"] = b["time_value"]
        with self.assertRaisesRegex(ValueError, "No enabled source transition"):
            replay(model, tw, "sstiis", timeout, m)

    def test_distinct_session_clocks_and_verdict_observation(self):
        req = sample("replay_nonce_deadline")
        p = json.loads(req["key_policy"])
        p["delivery_choices"]["1:2"] = {"drop": True, "inject": ["A"]}
        p["receiver_checks"]["1:2"] = "session_nonce"
        p["receiver_deadlines"]["1:2"] = 3
        req["key_policy"] = json.dumps(p)
        k, d, m = self.imported(req=req)
        timers = m["active_delivery"]["receiver_deadlines"]
        self.assertEqual({t["clock"] for t in timers.values()}, {"x2", "x3"})
        self.assertNotEqual(
            timers["1:2"]["generation_label"], timers["2:2"]["generation_label"]
        )
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "receiver_deadline_clocks_checked"
            ],
            2,
        )
        self.assertTrue(
            all(not v for v in m["kp_knowledge"]["components"]["I"]["decision_memory"])
        )
        self.assertTrue(
            all(not v for v in m["kp_knowledge"]["components"]["B"]["decision_memory"])
        )


if __name__ == "__main__":
    unittest.main()
