"""Three-agent group evaluation, distinct root/target, and native pooled-map guard."""

import itertools, random, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from exact_common_finite import evaluate_worlds, enumerated_quotient
from app import solve
from sstis_engine import model_dir, map_for_group, ENGINES
from formula_input import interpret


class GroupRelations(unittest.TestCase):
    def test_root_target_differ_and_chain(self):
        # Three equivalence links; at root E p is true but C p is false.
        worlds = [
            dict(A="a", B="b", I="i", p=True, q=True, root=True),
            dict(A="a", B="c", I="j", p=True, q=False, root=False),
            dict(A="d", B="c", I="k", p=True, q=False, root=False),
            dict(A="e", B="f", I="k", p=False, q=False, root=False),
        ]
        g = ("A", "B", "I")
        self.assertFalse(evaluate_worlds(worlds, g, "E", True)["exists_root"])
        r = evaluate_worlds(worlds, g, "C", True)
        self.assertEqual(r["witness_path"], [0, 1, 2, 3])
        self.assertEqual(r["witness_agent_links"], ["A", "B", "I"])
        # A root satisfying q may itself falsify p. Old checker incorrectly
        # filtered every root by p, even for negated modal formulas.
        worlds = [dict(A="a", B="b", I="i", p=False, q=True, root=True)]
        for op in ("E", "D", "C", "KI"):
            self.assertTrue(evaluate_worlds(worlds, g, op, True)["exists_root"])
            self.assertFalse(evaluate_worlds(worlds, g, op, False)["exists_root"])

    def test_random_relation_matrices(self):
        rng = random.Random(257)
        for size in (1, 2, 5, 9, 16):
            worlds = [
                {
                    **{a: str(rng.randrange(3)) for a in "ABI"},
                    "p": bool(rng.randrange(2)),
                    "q": bool(rng.randrange(2)),
                    "root": bool(rng.randrange(2)),
                }
                for _ in range(size)
            ]
            for count in (1, 2, 3):
                for group in itertools.combinations("ABI", count):
                    for op in ("E", "D", "C", "K" + group[0]):
                        for neg in (False, True):
                            with self.subTest(size=size, group=group, op=op, neg=neg):
                                x = evaluate_worlds(worlds, group, op, neg)
                                self.assertEqual(
                                    x["independent_relation_check"], "validated"
                                )

    def test_native_group_guard(self):
        d = model_dir("sstis_kp_compromised")
        obs = d / "kp_message.obs"
        for engine in ("sstis", "sstiis"):
            exe = ROOT / "bmc_archive/bin" / (ENGINES[engine] + "-K-archive")
            with tempfile.TemporaryDirectory() as t:
                w = Path(t)
                (w / "model.nta").write_bytes((d / "model.nta").read_bytes())
                (w / "q.efo").write_text("EF(p11 & D[A,I](p30))\nend\n")
                correct = map_for_group(obs, "AI")
                (w / "o.obs").write_text(correct)
                cmd = [
                    str(exe),
                    "--only-last",
                    "--k-agent-map",
                    str(w / "o.obs"),
                    str(w / "model"),
                    str(w / "q"),
                    "2",
                ]
                p = subprocess.run(
                    cmd, cwd=t, capture_output=True, text=True, timeout=10
                )
                self.assertEqual(p.returncode, 0, p.stderr)
                for broken in ("G: 1", "G: 0 1 3", "G: 1 2 3"):
                    (w / "o.obs").write_text(
                        "\n".join(
                            x for x in correct.splitlines() if not x.startswith("G:")
                        )
                        + "\n"
                        + broken
                        + "\n"
                    )
                    p = subprocess.run(
                        cmd, cwd=t, capture_output=True, text=True, timeout=10
                    )
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn("must equal the union", p.stderr)

    def test_grammar_and_model_scope(self):
        m = "sstis_kp_compromised"
        x = interpret("EF(p11 & ~C{I,A,B}(p30))", m, "kp_message")
        self.assertEqual(
            (x["group"], x["root_atom"], x["target_atom"]), ("ABI", 11, 30)
        )
        self.assertEqual(x["formula"], "EF(p11 & ~C[A,B,I](p30))")
        for text in (
            "EF(p11 & E[A,A](p30))",
            "EF(p11 & K[A,I](p30))",
            "EF(p11 & C2[A,I](p30))",
            "EF(p11 & C[Z](p30))",
        ):
            with self.assertRaises(ValueError):
                interpret(text, m, "kp_message")
        with self.assertRaises(ValueError):
            interpret("EF(p1 & E[A,I](p1))", "sstis_sp2sp", "role_flags")

    def test_complete_native_quotient_and_crosscheck(self):
        m = "sstis_kp_compromised"
        for e in ("sstis", "sstiis"):
            for op, expect in [("E", "unsat"), ("D", "unsat"), ("C", "sat")]:
                x = solve(
                    dict(
                        model=m,
                        profile="kp_message",
                        engine=e,
                        bound=8,
                        formula_text=f"EF(p11 & ~{op}[A,B,I](p30))",
                        analysis_method="finite",
                    )
                )
                self.assertEqual(x["status"], expect)
                self.assertTrue(x["exact_finite_modal"])
                self.assertEqual(
                    x["finite_relation"]["independent_relation_check"], "validated"
                )
                self.assertEqual(len(x["per_depth"]), 9)
                if op == "C":
                    self.assertEqual(
                        len(x["finite_relation"]["witness_agent_links"]), 3
                    )
                else:
                    y = solve(
                        dict(
                            model=m,
                            profile="kp_message",
                            engine=e,
                            bound=8,
                            formula_text=f"EF(p11 & ~{op}[A,B,I](p30))",
                        )
                    )
                    self.assertEqual(y["status"], expect)
                    self.assertTrue(y["finite_crosscheck"]["agrees"])
            # At depth 2 the nonce is known to A, not I. Root target false is valid.
            x = solve(
                dict(
                    model=m,
                    profile="kp_message",
                    engine=e,
                    bound=2,
                    formula_text="EF(p11 & ~C[A,I](p30))",
                    analysis_method="finite",
                )
            )
            self.assertEqual(x["status"], "sat")
            w = x["finite_relation"]["quotient_worlds"][
                x["finite_relation"]["root_index"]
            ]
            self.assertTrue(w["q"])
            self.assertFalse(w["p"])

    def test_singleton_equivalence(self):
        m = "sstis_kp_compromised"
        d = model_dir(m)
        obs = (d / "kp_message.obs").read_text()
        x = enumerated_quotient(
            d / "model.nta", obs, "sstiis", 8, 30, members=("I",), root_proposition=11
        )
        for op in ("K", "E", "D", "C"):
            r = evaluate_worlds(x["worlds"], ("I",), op, True)
            self.assertFalse(r["exists_root"])


if __name__ == "__main__":
    unittest.main()
