"""Explicit key inventory, policy model regression and independent local/modal audits."""

import itertools, json, random, subprocess, sys, tempfile, unittest, copy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kp_finite_knowledge import (
    Atom,
    Enc,
    closed,
    policy_parameters,
    verify_compiled,
    make_events,
    parse_protoc,
)
from kp_joint_oracle import audit_singleton, audit_compilation
from sstis_engine import MODELS, model_dir, map_for_group, ENGINES
from exact_common_finite import evaluate_worlds
from formula_input import interpret


class KeyPolicy(unittest.TestCase):
    def test_explicit_symmetric_asymmetric_keys(self):
        a, b, s = map(Atom, ["a", "b", "s"])
        n = Atom("n")
        cipher = Enc(a, n)
        sym = Enc(s, n)
        u = frozenset({a, b, s, n, cipher, sym})
        inv = {a: b, b: a, s: s}
        self.assertNotIn(n, closed({a, cipher}, u, inv))
        self.assertIn(n, closed({b, cipher}, u, inv))
        self.assertIn(n, closed({s, sym}, u, inv))

    def test_invalid_key_policy(self):
        x = json.loads(
            (
                model_dir("sstis_kpp_wmf_two_serial") / "observer_metadata.json"
            ).read_text()
        )["kp_knowledge"]["key_policy"]
        bad = copy.deepcopy(x)
        bad["inverses"]["KAS"] = "KBS"
        with self.assertRaisesRegex(ValueError, "involutive"):
            policy_parameters(bad)
        bad = copy.deepcopy(x)
        bad["initial"].pop("S")
        with self.assertRaisesRegex(ValueError, "owner"):
            policy_parameters(bad)

    def test_new_compilations(self):
        entries = [(m, r) for m, r in MODELS.items() if m.startswith("sstis_kpp_")]
        self.assertEqual(len(entries), 18)
        for m, r in entries:
            with self.subTest(model=m):
                d = model_dir(m)
                verify_compiled(d, r)
                meta = json.loads((d / "observer_metadata.json").read_text())
                obs = (d / "kp_message.obs").read_text()
                model = (d / "model.nta").read_text()
                result = (
                    audit_compilation(
                        (d / "source.nta").read_text(),
                        model,
                        obs,
                        meta,
                        d / "model.protoc",
                    )
                    if r.get("joint_experiment")
                    else audit_singleton(model, obs, meta, d / "model.protoc")
                )
                self.assertEqual(result["status"], "validated")
                self.assertGreater(result["local_gate_updates_checked"], 0)
                if r["source_protocol"] in ("wmf", "yahalom"):
                    self.assertIn("S", meta["kp_knowledge"]["components"])

    def test_wmf_replay_is_step_local(self):
        d = model_dir("sstis_kpp_wmf_replay_serial")
        runs = parse_protoc(str(d / "model.protoc"))
        steps = {(s.sid, s.step): s for r in runs for s in r.steps}
        self.assertIn("KAB#2", steps[2, 1].L_term.pretty())
        self.assertNotIn("KAB#1", steps[2, 1].L_term.pretty())
        self.assertIn("KAB#1", steps[2, 2].L_term.pretty())
        self.assertEqual(steps[2, 2].sender, "I")
        meta = json.loads((d / "observer_metadata.json").read_text())
        es = make_events(
            runs,
            tuple(meta["kp_knowledge"]["key_policy"]["agents"]),
            meta["kp_knowledge"]["key_policy"]["extra_generation"],
        )
        self.assertIn(
            Atom("KAB#2"),
            next(
                e for e in es if e.session == 2 and e.step == 1 and e.phase == "send"
            ).generated,
        )
        self.assertNotIn("KAB#2", steps[2, 1].resets)

    def test_four_agent_grammar_and_group_guard(self):
        m = "sstis_kpp_wmf_two_serial"
        r = MODELS[m]["kp_experiment"]
        p = r["properties"]["S:" + r["secret"]]
        x = interpret(f"EF({p} & C[S,I,B,A]({p}))", m, "kp_message")
        self.assertEqual(x["group"], "ABIS")
        self.assertEqual(
            interpret(f"EF({p} & K[S]({p}))", m, "kp_message")["group"], "S"
        )
        with self.assertRaises(ValueError):
            interpret("EF(p1 & K[S](p1))", "sstis_kp_compromised", "kp_message")
        d = model_dir(m)
        correct = map_for_group(d / "kp_message.obs", "ABIS")
        for eng in ("sstis", "sstiis"):
            with tempfile.TemporaryDirectory() as t:
                w = Path(t)
                (w / "model.nta").write_bytes((d / "model.nta").read_bytes())
                (w / "q.efo").write_text(f"EF({p} & D[A,B,I,S]({p}))\nend\n")
                exe = ROOT / "bmc_archive/bin" / (ENGINES[eng] + "-K-archive")
                cmd = [
                    str(exe),
                    "--only-last",
                    "--k-agent-map",
                    str(w / "o.obs"),
                    str(w / "model"),
                    str(w / "q"),
                    "2",
                ]
                (w / "o.obs").write_text(correct)
                res = subprocess.run(
                    cmd, cwd=t, capture_output=True, text=True, timeout=10
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                (w / "o.obs").write_text(
                    "\n".join(x for x in correct.splitlines() if not x.startswith("G:"))
                    + "\nG: 2 3 4\n"
                )
                res = subprocess.run(
                    cmd, cwd=t, capture_output=True, text=True, timeout=10
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("must equal the union", res.stderr)

    def test_four_agent_matrix(self):
        rng = random.Random(257)
        for n in (1, 5, 12):
            worlds = [
                {
                    **{a: str(rng.randrange(3)) for a in "ABIS"},
                    "p": bool(rng.randrange(2)),
                    "q": bool(rng.randrange(2)),
                    "root": bool(rng.randrange(2)),
                }
                for _ in range(n)
            ]
            for count in range(1, 5):
                for g in itertools.combinations("ABIS", count):
                    for op in ("E", "D", "C", "K" + g[-1]):
                        for neg in (False, True):
                            self.assertEqual(
                                evaluate_worlds(worlds, g, op, neg)[
                                    "independent_relation_check"
                                ],
                                "validated",
                            )


if __name__ == "__main__":
    unittest.main()
