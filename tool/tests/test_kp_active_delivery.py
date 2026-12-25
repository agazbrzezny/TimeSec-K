"""Finite active delivery: source import, native reachability, trace & integrity."""

import copy, json, shutil, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import solve
from project_import import import_project, model_dir, load_projects, PROJECTS
from sstis_engine import MODELS
from kp_finite_knowledge import verify_compiled
from kp_joint_oracle import audit_singleton
from model_inspector import inspect


def sample(compromised=False, sessions=1):
    p = {
        "agents": ["A", "B", "I"],
        "public": ["A", "B", "I", "KA", "KB", "KI"],
        "inverses": {
            "KA": "KA-",
            "KA-": "KA",
            "KB": "KB-",
            "KB-": "KB",
            "KI": "KI-",
            "KI-": "KI",
        },
        "initial": {
            "A": ["KA-"],
            "B": ["KB-"],
            "I": ["KI-"] + (["KB-"] if compromised else []),
        },
        "extra_generation": {f"{i}:1": [f"Nonce#{i}"] for i in range(1, sessions + 1)},
        "timed_generation": {},
        "target_term": "Nonce#1",
        "delivery_choices": {
            "1:1": {"drop": True, "inject": ["<KB,Nonce#1>", "<KI,Nonce#1>", "A"]}
        },
        "description": "Ground nonce example; private KB inverse "
        + ("disclosed." if compromised else "protected."),
    }
    if sessions == 2:
        p["delivery_choices"]["2:1"] = {"drop": False, "inject": ["<KB,Nonce#1>"]}
    return {
        "name": "Active nonce experiment",
        "ab": "1. A -> B : {Nonce}KB\n2. B -> A : {Nonce}KA",
        "knowledge_mode": "active",
        "key_policy": json.dumps(p, indent=2),
        "session_vars": "Nonce",
        "sessions": sessions,
        "bound": 10,
    }


class ActiveDelivery(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def import_model(self, p=None):
        k = import_project(p or sample(), MODELS)["model"]
        self.created.append(k)
        return k

    def run_atom(self, k, atom, depth, expected, engine="sstiis", within=False):
        r = solve(
            {
                "model": k,
                "engine": engine,
                "formula_text": "EF(" + atom + ")",
                "bound": depth,
                "depth_mode": "within" if within else "exact",
                "trace": True,
            }
        )
        self.assertEqual(
            r["status"], expected, (atom, engine, depth, r.get("interpretation"))
        )
        if expected == "sat":
            self.assertEqual(
                r["witness_audit"]["status"], "validated", r.get("witness_note")
            )
            self.assertEqual(
                r["witness_audit"]["term_knowledge_audit"]["status"], "validated"
            )
        return r

    def test_import_metadata_and_compatibility(self):
        k = self.import_model()
        r = MODELS[k]
        d = model_dir(k)
        a = r["kp_experiment"]["active_delivery"]
        self.assertEqual(len(a["branches"]), 4)
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())[
                "active_environment_edges_checked"
            ],
            7,
        )
        self.assertEqual(r["kp_experiment"]["completion_atoms"], {"1": "p4"})
        self.assertEqual(len(inspect(k)["messages"]), 6)
        recovered = {}
        load_projects(recovered)
        self.assertEqual(recovered[k], r)
        verify_compiled(d, r)
        p = sample()
        pol = json.loads(p["key_policy"])
        pol.pop("delivery_choices")
        p.update(knowledge_mode="singleton", key_policy=json.dumps(pol))
        reference = self.import_model(p)
        from scenario_tools import parse_nta

        _, b0, _ = parse_nta((model_dir(reference) / "model.nta").read_text())
        _, b1, _ = parse_nta((d / "model.nta").read_text())
        self.assertTrue(set(b0[0][1]) <= set(b1[0][1]))

    def test_protected_relay_drop_injection_and_completion(self):
        k = self.import_model()
        r = MODELS[k]["kp_experiment"]
        drop, relay, forge, pub = r["active_delivery"]["branches"]
        # Original SEND then I suppress: no receiver acquisition, although I has captured the ciphertext.
        for engine in ("tis", "tiis", "sstis", "sstiis"):
            with self.subTest(engine=engine):
                x = self.run_atom(k, drop["atom"], 4, "sat", engine)
                self.assertEqual(x["witness_audit"]["events"][-1]["phase"], "drop")
                self.assertNotIn(
                    "Nonce#1",
                    x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["B"],
                )
                x = self.run_atom(k, relay["transit_atom"], 4, "sat", engine)
                self.assertNotIn(
                    "Nonce#1",
                    x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["I"],
                )
                self.run_atom(k, forge["transit_atom"], 4, "unsat", engine)
        x = self.run_atom(k, pub["unmatched_atom"], 6, "sat")
        self.assertIn(
            "Unmatched raw receipt", x["witness_audit"]["events"][-1]["outcome"]
        )
        self.assertNotIn(
            "Nonce#1",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["B"],
        )
        self.run_atom(k, r["completion_atoms"]["1"], 8, "sat")
        self.run_atom(k, r["properties"]["I:Nonce#1"], 10, "unsat", within=True)
        # A longer native cut still admits completion. It does not by itself prove a relay was used.
        self.run_atom(k, r["completion_atoms"]["1"], 10, "sat")

    def test_disclosure_enables_new_ciphertext(self):
        k = self.import_model(sample(True))
        r = MODELS[k]["kp_experiment"]
        forge = r["active_delivery"]["branches"][2]
        x = self.run_atom(k, forge["transit_atom"], 4, "sat")
        self.assertIn(
            "Nonce#1",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["I"],
        )
        self.assertIn(
            "<KI,Nonce#1>",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["I"],
        )
        x = self.run_atom(k, forge["unmatched_atom"], 6, "sat")
        self.assertEqual(x["witness_audit"]["events"][-1]["message"], "<KI,Nonce#1>")
        self.assertIn(
            "<KI,Nonce#1>",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["B"],
        )
        self.assertNotIn(
            "Nonce#1",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["B"],
        )
        self.run_atom(k, r["properties"]["I:Nonce#1"], 2, "sat")

    def test_cross_session_capture_before_replay(self):
        k = self.import_model(sample(sessions=2))
        r = MODELS[k]["kp_experiment"]
        replay = r["active_delivery"]["branches"][-1]
        self.assertFalse(replay["match"])
        self.run_atom(k, replay["transit_atom"], 4, "unsat")
        x = self.run_atom(k, replay["unmatched_atom"], 8, "sat")
        es = x["witness_audit"]["events"]
        capture = next(
            e
            for e in es
            if e["session"] == 1
            and e["step"] == 1
            and e["phase"] == "send"
            and e["sender"] == "A"
        )
        injection = next(e for e in es if e["label"] == replay["send_label"])
        self.assertLess(capture["depth"], injection["depth"])
        self.assertNotIn(
            "Nonce#1",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["I"],
        )
        self.assertIn(
            "Nonce#1",
            x["witness_audit"]["term_knowledge_audit"]["final_knowledge"]["B"],
        )

    def test_independent_global_discrete_oracle(self):
        from kp_active_oracle import check

        for compromised, sessions in [(False, 1), (True, 1), (False, 2)]:
            k = self.import_model(sample(compromised, sessions))
            d = model_dir(k)
            meta = json.loads((d / "observer_metadata.json").read_text())
            b = meta["active_delivery"]["branches"]
            audit = check((d / "model.nta").read_text(), meta)
            self.assertEqual(audit["status"], "validated")
            self.assertIn(b[0]["label"], audit["reachable_labels"])
            self.assertIn(b[1]["deliver_label"], audit["reachable_labels"])
            self.assertIsNotNone(
                audit["matching_relay_completion_paths"][str(b[1]["deliver_label"])]
            )
            self.assertEqual(
                b[2]["send_label"] in audit["reachable_labels"], compromised
            )
            if sessions == 2:
                path = audit["first_label_paths"][str(b[-1]["deliver_label"])]
                capture = next(
                    e["labels"][0]
                    for e in meta["events"]
                    if e["sid"] == 1
                    and e["step"] == 1
                    and e["sender"] == "A"
                    and e["phase"] == "send"
                )
                self.assertLess(path.index(capture), path.index(b[-1]["send_label"]))

    def test_epistemic_projection_does_not_observe_drop_history(self):
        k = self.import_model()
        r = MODELS[k]["kp_experiment"]
        atom = r["active_delivery"]["branches"][0]["atom"]
        # Even I does not observe its own suppression in this deliberately
        # term-set-only projection. Knowledge of action history is not claimed.
        for operator in ("K[I]", "E[A,B,I]", "D[A,B,I]", "C[A,B,I]"):
            with self.subTest(operator=operator):
                query = f"EF({atom} & ~{operator}({atom}))"
                out = solve(
                    {
                        "model": k,
                        "engine": "sstiis",
                        "formula_text": query,
                        "bound": 4,
                        "analysis_method": "finite",
                    }
                )
                self.assertEqual(out["status"], "sat", out.get("interpretation"))
                self.assertTrue(out["exact_finite_modal"])

    def test_invalid_declarations_not_published(self):
        before = set(MODELS)
        existing = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        base = sample()
        p = json.loads(base["key_policy"])
        cases = []
        for mutate in (
            "bad_slot",
            "duplicate",
            "unknown",
            "bad_syntax",
            "no_inverse",
            "empty",
            "fresh",
            "no_choices",
        ):
            q = copy.deepcopy(p)
            c = q["delivery_choices"]["1:1"]
            if mutate == "bad_slot":
                q["delivery_choices"]["3:1"] = c
            elif mutate == "duplicate":
                c["inject"].append("A")
            elif mutate == "unknown":
                c["inject"] = ["Unknown#1"]
            elif mutate == "bad_syntax":
                c["inject"] = ["<KB,,Nonce#1>"]
            elif mutate == "no_inverse":
                c["inject"] = ["<A,Nonce#1>"]
            elif mutate == "empty":
                c.update(drop=False, inject=[])
            elif mutate == "fresh":
                q["public"].append("Nonce#1")
            elif mutate == "no_choices":
                q.pop("delivery_choices")
            cases.append(dict(base, key_policy=json.dumps(q)))
        cases.extend(
            [
                dict(base, knowledge_mode="joint"),
                dict(base, knowledge_mode="singleton"),
                dict(base, delays="1:1"),
                dict(base, lifetimes="Nonce:9"),
                dict(base, sessions=4),
            ]
        )
        for i, x in enumerate(cases):
            with self.subTest(i=i), self.assertRaises(ValueError):
                import_project(x, MODELS)
        self.assertEqual(set(MODELS), before)
        self.assertEqual(set(PROJECTS.iterdir()), existing)

    def test_mutated_environment_and_local_gate_detected(self):
        k = self.import_model()
        d = model_dir(k)
        meta = json.loads((d / "observer_metadata.json").read_text())
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        src = d / "model.protoc"
        drop = meta["active_delivery"]["branches"][0]
        bad = model.replace(
            f"transition 1 {drop['location']} {drop['label']}\nend",
            f"transition 0 {drop['location']} {drop['label']}\nend",
            1,
        )
        with self.assertRaisesRegex(ValueError, "execution edges"):
            audit_singleton(bad, obs, meta, src)
        # Change only a manifest branch label.
        r = copy.deepcopy(MODELS[k])
        r["kp_experiment"]["active_delivery"]["branches"][0]["label"] = 100
        with self.assertRaisesRegex(ValueError, "active|Active"):
            verify_compiled(d, r)
        # Add an impossible transition to the intruder's local component.
        forge = meta["active_delivery"]["branches"][2]
        lab = forge["send_label"]
        head = "valuation\n"
        idx = model.index("automaton #4")
        x = model[:idx] + model[idx:].replace(
            head, f"transition 0 0 {lab}\nend\n" + head, 1
        )
        with self.assertRaisesRegex(ValueError, "Agent singleton"):
            audit_singleton(x, obs, meta, src)


if __name__ == "__main__":
    unittest.main()
