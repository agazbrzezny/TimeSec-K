"""Receiver decision extension: paired native tests, oracle and negative cases."""

import copy, json, shutil, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import solve
from project_import import import_project, model_dir, PROJECTS, load_projects
from sstis_engine import MODELS
from kp_active_oracle import check
from kp_finite_knowledge import verify_compiled
from kp_joint_oracle import audit_singleton
from model_inspector import inspect


def sample(rule="session_nonce"):
    p = json.loads(
        (ROOT.parent / "examples/kp_receiver" / (rule + "_request.json")).read_text()
    )
    p["key_policy"] = json.dumps(p["key_policy"], indent=2)
    p["bound"] = 18
    return p


class ReceiverAcceptance(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def imported(self, req=None):
        k = import_project(req or sample(), MODELS)["model"]
        self.created.append(k)
        d = model_dir(k)
        m = json.loads((d / "observer_metadata.json").read_text())
        return k, d, m

    def run_atom(self, k, atom, depth, expected):
        out = solve(
            {
                "model": k,
                "engine": "sstiis",
                "formula_text": "EF(" + atom + ")",
                "bound": depth,
                "depth_mode": "exact",
                "trace": True,
            }
        )
        self.assertEqual(
            out["status"], expected, (atom, depth, out.get("interpretation"))
        )
        if expected == "sat":
            self.assertEqual(out["witness_audit"]["status"], "validated")
            self.assertEqual(
                out["witness_audit"]["term_knowledge_audit"]["status"], "validated"
            )
        return out

    def test_paired_native_replay_decisions_and_nonvacuity(self):
        ids = None
        for rule in ("ciphertext_shape", "session_nonce"):
            with self.subTest(rule=rule):
                k, d, m = self.imported(sample(rule))
                a = m["active_delivery"]
                replay = next(
                    x for x in a["decisions"] if x["message"] == "<KA,Nonce#1>"
                )
                atoms = (
                    replay["receipt_atom"],
                    replay["accepted_atom"],
                    replay["rejected_atom"],
                )
                strict = rule == "session_nonce"
                if ids is not None:
                    self.assertEqual(atoms, ids)
                ids = atoms
                self.run_atom(
                    k, MODELS[k]["kp_experiment"]["completion_atoms"]["2"], 10, "sat"
                )
                raw = self.run_atom(k, atoms[0], 16, "sat")["witness_audit"]
                self.assertEqual(raw["events"][-1]["phase"], "deliver")
                self.assertEqual(raw["term_knowledge_audit"]["receiver_decisions"], [])
                self.assertEqual(
                    len(raw["term_knowledge_audit"]["pending_receipts"]), 1
                )
                for atom, ok in [(atoms[1], not strict), (atoms[2], strict)]:
                    out = self.run_atom(k, atom, 18, "sat" if ok else "unsat")
                    if ok:
                        w = out["witness_audit"]
                        es = w["events"]
                        rec = w["term_knowledge_audit"]["receiver_decisions"][-1]
                        self.assertEqual(
                            rec["decision"], "reject" if strict else "accept"
                        )
                        self.assertFalse(rec["matches_expected"])
                        self.assertTrue(rec["expected_nonce_known_before_receipt"])
                        self.assertEqual(rec["expected"], "<KA,Nonce#2>")
                        self.assertEqual(rec["received"], "<KA,Nonce#1>")
                        self.assertLess(rec["receipt_depth"], rec["decision_depth"])
                        self.assertNotIn(
                            "Nonce#1", w["term_knowledge_audit"]["final_knowledge"]["I"]
                        )
                        capture = next(
                            e
                            for e in es
                            if e["session"] == 1
                            and e["step"] == 2
                            and e["phase"] == "send"
                            and e["sender"] == "B"
                        )
                        inject = next(
                            e
                            for e in es
                            if e["session"] == 2
                            and e["phase"] == "send"
                            and e["sender"] == "I"
                        )
                        self.assertLess(capture["depth"], inject["depth"])

    def test_global_quotient_and_reload(self):
        for rule in ("ciphertext_shape", "session_nonce"):
            k, d, m = self.imported(sample(rule))
            a = m["active_delivery"]
            r = MODELS[k]
            verify_compiled(d, r)
            loaded = {}
            load_projects(loaded)
            self.assertEqual(loaded[k], r)
            self.assertEqual(inspect(k)["kp_experiment"]["active_delivery"], a)
            self.assertEqual(
                json.loads((d / "local_audit.json").read_text())[
                    "receiver_decisions_checked"
                ],
                4,
            )
            o = check((d / "model.nta").read_text(), m)
            self.assertEqual(o["status"], "validated")
            self.assertEqual(o["states"], 66)
            self.assertEqual(o["edges"], 117)
            replay = next(
                x for x in o["receiver_outcomes"] if x["message"] == "<KA,Nonce#1>"
            )
            self.assertTrue(replay["receipt_reachable"])
            self.assertEqual(
                replay["wrong_acceptance_reachable"], rule == "ciphertext_shape"
            )
            self.assertEqual(
                replay["wrong_rejection_reachable"], rule == "session_nonce"
            )
            self.assertTrue(replay["term_observations_unchanged"])
            plain = next(x for x in o["receiver_outcomes"] if x["message"] == "A")
            self.assertFalse(plain["wrong_acceptance_reachable"])
            self.assertTrue(plain["wrong_rejection_reachable"])
            self.assertTrue(all(o["matching_relay_completion_paths"].values()))

    def test_other_ciphertext_shapes_rejected(self):
        for rule in ("ciphertext_shape", "session_nonce"):
            req = sample(rule)
            p = json.loads(req["key_policy"])
            p["delivery_choices"]["2:2"]["inject"] = ["<KB,Nonce#2>", "<KA,A|B>", "A"]
            req["key_policy"] = json.dumps(p)
            k, d, m = self.imported(req)
            o = check((d / "model.nta").read_text(), m)
            for x in o["receiver_outcomes"]:
                if x["wrong_rejection_reachable"] is not None:
                    self.assertTrue(x["receipt_reachable"])
                    self.assertTrue(x["wrong_rejection_reachable"])
                    self.assertFalse(x["wrong_acceptance_reachable"])

    def test_checks_in_both_sessions(self):
        req = sample()
        p = json.loads(req["key_policy"])
        p["delivery_choices"]["1:2"] = {"drop": False, "inject": ["<KA,Nonce#2>"]}
        p["receiver_checks"]["1:2"] = "ciphertext_shape"
        req["key_policy"] = json.dumps(p)
        k, d, m = self.imported(req)
        o = check((d / "model.nta").read_text(), m)
        self.assertEqual(len(m["active_delivery"]["decisions"]), 6)
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "receiver_decisions_checked"
            ],
            6,
        )
        self.assertEqual(len(o["receiver_outcomes"]), 6)
        self.assertTrue(
            any(x["wrong_acceptance_reachable"] for x in o["receiver_outcomes"])
        )
        self.assertTrue(
            any(x["wrong_rejection_reachable"] for x in o["receiver_outcomes"])
        )

    def test_reject_invalid_declarations_atomically(self):
        req = sample()
        base = json.loads(req["key_policy"])
        before = set(MODELS)
        existing = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        cases = []
        for mutate in (
            "bad_rule",
            "empty",
            "outside",
            "no_choices",
            "wrong_sender_nonce",
            "no_inverse_owner",
            "no_generation",
        ):
            p = copy.deepcopy(base)
            if mutate == "bad_rule":
                p["receiver_checks"]["2:2"] = "whatever"
            elif mutate == "empty":
                p["receiver_checks"] = {}
            elif mutate == "outside":
                p["receiver_checks"] = {"2:1": "session_nonce"}
            elif mutate == "no_choices":
                p.pop("delivery_choices")
            elif mutate == "wrong_sender_nonce":
                p["receiver_checks"] = {"2:1": "session_nonce"}
                p["delivery_choices"] = {"2:1": {"drop": True, "inject": []}}
            elif mutate == "no_inverse_owner":
                p["initial"]["A"] = []
            elif mutate == "no_generation":
                p["extra_generation"].pop("2:1")
            cases.append(dict(req, key_policy=json.dumps(p)))
        cases.extend(
            [
                dict(req, knowledge_mode="singleton"),
                dict(req, lifetimes="Nonce:9"),
                dict(req, delays="1:1"),
            ]
        )
        for x in cases:
            with self.subTest(case=x), self.assertRaises(ValueError):
                import_project(x, MODELS)
        self.assertEqual(set(MODELS), before)
        self.assertEqual(set(PROJECTS.iterdir()), existing)

    def test_mutated_decision_graph_rejected(self):
        k, d, m = self.imported()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        r = next(
            x
            for x in m["active_delivery"]["decisions"]
            if x["message"] == "<KA,Nonce#1>"
        )
        line = f"transition {r['receipt_location']} {r['rejected_location']} {r['decision_label']}\nend"
        bad = line.replace(
            " " + str(r["rejected_location"]) + " ",
            " " + str(r["accepted_location"]) + " ",
            1,
        )
        with self.assertRaisesRegex(ValueError, "Receiver decision edge"):
            audit_singleton(model.replace(line, bad, 1), obs, m, src)
        meta = copy.deepcopy(m)
        meta["active_delivery"]["decisions"][1]["outcome"] = "accept"
        with self.assertRaisesRegex(ValueError, "Receiver verdict"):
            audit_singleton(model, obs, meta, src)
        # Removal of the decision (raw receipt can no longer be followed by it).
        with self.assertRaisesRegex(ValueError, "Receiver decision edge"):
            audit_singleton(model.replace(line, "", 1), obs, m, src)

    def test_legacy_active_mode_unchanged(self):
        req = sample()
        p = json.loads(req["key_policy"])
        p.pop("receiver_checks")
        req["key_policy"] = json.dumps(p)
        k, d, m = self.imported(req)
        self.assertNotIn("decisions", m["active_delivery"])
        self.assertNotIn(
            "receiver_decisions_checked",
            json.loads((d / "local_audit.json").read_text()),
        )
        self.assertEqual(check((d / "model.nta").read_text(), m)["status"], "validated")


if __name__ == "__main__":
    unittest.main()
