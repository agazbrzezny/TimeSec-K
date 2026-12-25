"""Finite symbolic term closure, source ownership, compiler and fail-closed checks."""

import json, sys, unittest, tempfile, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kp_finite_knowledge import (
    Atom,
    Enc,
    Concat,
    closed,
    compile_agent,
    Event,
    build,
    verify_compiled,
    INVERSES,
    PUBLIC,
)
from sstis_engine import MODELS, model_dir
from property_atoms import atoms
from formula_input import interpret
from model_inspector import inspect
from scenarios import scenarios
from scenario_tools import parse_nta


class FiniteKnowledge(unittest.TestCase):
    def setUp(self):
        self.a = Atom("Ta#1")
        self.b = Atom("Tb#1")
        self.ka = Atom("KA")
        self.kb = Atom("KB")
        self.pair = Concat((self.a, self.b))
        self.cipher = Enc(self.ka, self.pair)
        self.new = Enc(self.kb, self.pair)
        self.u = frozenset(
            set(PUBLIC)
            | set(INVERSES)
            | {self.a, self.b, self.pair, self.cipher, self.new}
        )

    def test_ciphertext_not_plaintext(self):
        k = closed(PUBLIC | {self.cipher}, self.u)
        self.assertIn(self.cipher, k)
        self.assertNotIn(self.a, k)
        self.assertNotIn(self.b, k)
        self.assertNotIn(self.new, k)

    def test_decrypt_then_construct(self):
        k = closed(PUBLIC | {self.cipher, Atom("KA-")}, self.u)
        self.assertTrue({self.a, self.b, self.pair, self.new} <= k)
        self.assertNotIn(Atom("KB-"), k)

    def test_public_key_does_not_decrypt_and_no_key_invention(self):
        k = closed(PUBLIC | {self.new}, self.u)
        self.assertNotIn(self.a, k)
        self.assertNotIn(Atom("KA-"), k)
        self.assertNotIn(Atom("KB-"), k)

    def test_gate_requires_prior_derivability(self):
        events = [Event(1, "send", "I", "B", self.new, frozenset(), 2, 1, 1)]
        states, edges, dead, blocked = compile_agent("I", events, self.u, PUBLIC)
        self.assertEqual(blocked, [1])
        self.assertEqual(edges, [(dead, dead, 1)])
        states, edges, dead, blocked = compile_agent(
            "I", events, self.u, PUBLIC | {self.cipher, Atom("KA-")}
        )
        self.assertEqual(blocked, [])
        self.assertIn((0, 0, 1), edges)

    def test_capture_before_replay(self):
        events = [
            Event(1, "send", "B", "A", self.cipher, frozenset(), 1, 1, 0),
            Event(2, "send", "I", "A", self.cipher, frozenset(), 2, 1, 1),
        ]
        states, edges, dead, blocked = compile_agent("I", events, self.u, PUBLIC)
        self.assertNotIn(2, {l for x, y, l in edges if x == 0})
        self.assertTrue(any(x != 0 and l == 2 for x, y, l in edges))

    def test_source_and_reproducibility(self):
        for key, entry in MODELS.items():
            if not entry.get("kp_experiment") or entry["kp_experiment"].get(
                "key_policy"
            ):
                continue
            d = model_dir(key)
            verify_compiled(d, entry)
            if entry.get("joint_experiment"):
                from kp_joint_steps import build_joint

                _, model, obs, meta = build_joint(
                    d / "model.protoc",
                    compromised=entry["kp_experiment"]["compromised_KA_private"],
                )
            else:
                model, obs, meta = build(
                    d / "model.protoc",
                    compromised=entry["kp_experiment"]["compromised_KA_private"],
                )
            self.assertEqual(model, (d / "model.nta").read_text())
            self.assertEqual(obs, (d / "kp_message.obs").read_text())
            self.assertEqual(
                meta, json.loads((d / "observer_metadata.json").read_text())
            )
            self.assertEqual(set(meta["kp_knowledge"]["components"]), {"A", "B", "I"})
            self.assertTrue(
                all(
                    c["component"] >= entry["sessions"]
                    for c in meta["kp_knowledge"]["components"].values()
                )
            )
            self.assertEqual(set(inspect(key)["observers"]), {"kp_message"})
            self.assertTrue(scenarios(key)["selected"] == entry["run"])

    def test_no_hidden_information_and_reserved_states(self):
        for key, entry in MODELS.items():
            if not entry.get("kp_experiment") or entry["kp_experiment"].get(
                "key_policy"
            ):
                continue
            d = model_dir(key)
            meta = json.loads((d / "observer_metadata.json").read_text())[
                "kp_knowledge"
            ]
            _, blocks, _ = parse_nta((d / "model.nta").read_text())
            for a, c in meta["components"].items():
                dead = c["unreachable_reserved_location"]
                self.assertFalse(
                    any(
                        e.dst == dead and e.src != dead
                        for e in blocks[c["component"]][1]
                    )
                )
                self.assertTrue(
                    all("KB-" not in s for s in c["states"]) if a != "B" else True
                )
            if not entry["kp_experiment"]["compromised_KA_private"]:
                self.assertTrue(
                    all(
                        "Ta#1" not in s and "Tb#1" not in s
                        for s in meta["components"]["I"]["states"]
                    )
                )

    def test_tampering_and_typed_formula(self):
        d = model_dir("sstis_kp_compromised")
        r = MODELS["sstis_kp_compromised"]
        p = r["predicate"]
        self.assertEqual(
            interpret(f"EF({p} & K[I]({p}))", r["id"], "kp_message")["group"], "I"
        )
        with self.assertRaises(ValueError):
            interpret("EF(p1 & K[I](p1))", "sstis_sp2sp", "role_flags")
        with tempfile.TemporaryDirectory() as td:
            x = Path(td) / "m"
            shutil.copytree(d, x)
            (x / "kp_message.obs").write_text("A: 0\nB: 1\nI: 2\n")
            with self.assertRaisesRegex(ValueError, "changed"):
                verify_compiled(x, r)

    def test_constructor_atom(self):
        for n in ("sstis_kp_construction", "sstis_kp_construction_compromised"):
            r = MODELS[n]
            a = int(r["kp_experiment"]["constructor_send_atom"][1:])
            self.assertEqual(
                atoms(model_dir(n) / "model.nta")[a]["locations"][0]["location"], 1
            )
            self.assertEqual(
                atoms(model_dir(n) / "model.nta")[a]["locations"][0]["component"], 2
            )


if __name__ == "__main__":
    unittest.main()
