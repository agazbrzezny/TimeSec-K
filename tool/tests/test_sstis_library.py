"""SSTIS import regression: source integrity, observer semantics and live C++ smoke."""

import hashlib, json, sys, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sstis_engine
from sstis_engine import MODELS, validate, compile_query, map_for_group, solve_sstis


class StaticCatalogTests(unittest.TestCase):
    def test_model_inventory_from_source(self):
        # Catalogue sources only: projects imported locally (for example by running the guided demo)
        # register further source names and must not change this inventory.
        names = {
            r["source_protocol"] for r in MODELS.values() if not r.get("user_import")
        }
        self.assertEqual(len(names), 21)
        self.assertEqual(
            len(
                [
                    k
                    for k, v in MODELS.items()
                    if not v.get("user_import") and not v.get("derived_scenario")
                ]
            ),
            27,
        )
        self.assertEqual(
            {
                k
                for k, v in MODELS.items()
                if v["timed_variant"]
                and not v.get("derived_scenario")
                and not v.get("user_import")
            },
            {
                "sstis_sp2sp_lf9",
                "sstis_nspkt_lf9",
                "sstis_yahalom_lf9",
                "sstis_andrew_lf9",
                "sstis_andrew_BAN_lf9",
                "sstis_andrew_lowe_lf9",
            },
        )

    def test_packaged_hashes_and_role_ownership(self):
        for key, entry in (
            (k, v) for k, v in MODELS.items() if not v.get("user_import")
        ):
            with self.subTest(model=key):
                p = sstis_engine.LIB / "models" / key
                self.assertEqual(
                    hashlib.sha256((p / "model.nta").read_bytes()).hexdigest(),
                    entry["model_sha256"],
                )
                if entry.get("kp_experiment"):
                    from kp_finite_knowledge import verify_compiled

                    verify_compiled(p, entry)
                    continue
                if entry.get("full_core_experiment"):
                    from full_core_audit import verify_compiled

                    self.assertTrue(verify_compiled(p, entry))
                    continue
                if entry.get("mixed_experiment"):
                    from mixed_replay_audit import verify_compiled

                    self.assertTrue(verify_compiled(p, entry))
                    continue
                if entry.get("replay_experiment"):
                    from replay_audit import verify_compiled

                    self.assertTrue(verify_compiled(p, entry)["verified"])
                    continue
                for agent in ("A", "B"):
                    self.assertIn(f"{agent}: ", (p / "role_flags.obs").read_text())
                own = (p / "observer_metadata.json").read_text()
                meta = json.loads(own)
                self.assertTrue(meta["owners"].get("A"))
                self.assertTrue(meta["owners"].get("B"))
                self.assertTrue(meta["events"])
                for ev in meta["events"]:
                    self.assertEqual(
                        ev["owner"],
                        ev["sender"] if ev["phase"] == "send" else ev["receiver"],
                    )

    def test_operator_expansions(self):
        for group in ("A", "B", "AB"):
            for key in (
                "reach",
                "know_good",
                "not_know_good",
                "know_b",
                "not_know_b",
                "everyone",
                "not_everyone",
                "distributed",
                "not_distributed",
            ):
                self.assertIn("p1", compile_query(key, group)[0])
        for k in ("common", "not_common"):
            self.assertIn("C[A]", compile_query(k, "A")[0])
            self.assertIn("C[A,B]", compile_query(k, "AB")[0])

    def test_group_observer_union(self):
        for model in ("sstis_sp2sp", "sstis_nspkt", "sstis_yahalom_lf9"):
            p = sstis_engine.LIB / "models" / model / "role_ages.obs"

            def parse_m(text, a):
                item = next(x for x in text.splitlines() if x.startswith(a + ":"))
                comps, _, ages = item.partition("| ages")
                return set(map(int, comps.split(":", 1)[1].split())), set(ages.split())

            base = p.read_text()
            A = parse_m(base, "A")
            B = parse_m(base, "B")
            AB = parse_m(map_for_group(p, "AB"), "G")
            only_A = parse_m(map_for_group(p, "A"), "G")
            self.assertEqual(AB, (A[0] | B[0], A[1] | B[1]))
            self.assertEqual(A, only_A)

    def test_invalid_queries_fail_closed(self):
        for bad in (
            {"model": "../../etc/passwd"},
            {"model": "sstis_sp2sp", "formula": "fail_good"},
            {
                "model": "sstis_sp2sp",
                "formula": "common",
                "group": "AB",
                "profile": "role_ages",
            },
            {"model": "sstis_sp2sp", "profile": "role_flags", "quantum": "1/1000000"},
            {"model": "sstis_sp2sp", "engine": "evil"},
            {"model": "sstis_sp2sp", "profile": "bad"},
            {"model": ["sstis_sp2sp"], "formula": "reach"},
            {"model": "sstis_sp2sp", "group": ["A", "B"]},
        ):
            with self.subTest(payload=bad), self.assertRaises(ValueError):
                validate(bad)


class LiveNativeTests(unittest.TestCase):
    def test_real_native_k_e_d(self):
        expected = {
            "know_good": "sat",
            "know_b": "unsat",
            "everyone": "unsat",
            "distributed": "sat",
            "not_distributed": "unsat",
        }
        for model in ("sstis_sp2sp", "sstis_nspkt"):
            for key, expected_status in expected.items():
                with self.subTest(model=model, query=key):
                    result = solve_sstis(
                        {
                            "model": model,
                            "engine": "tis",
                            "formula": key,
                            "profile": "role_flags",
                        },
                        {},
                        threading.Lock(),
                    )
                    self.assertEqual(result["status"], expected_status)
                    self.assertTrue(result["smt_sha256"])
                    self.assertIn("p1", result["formula"])
                    self.assertIn(
                        "NOT a verified attack",
                        (
                            result["interpretation"]
                            if result["status"] == "sat"
                            else "NOT a verified attack"
                        ),
                    )


if __name__ == "__main__":
    unittest.main()
