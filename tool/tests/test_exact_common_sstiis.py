"""Native C closure and SSTIIS restricted interleaving regressions."""

import sys, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from exact_common_finite import exact_check, read_observers
from sstiis_semantics import verify_split_interleaved
from sstis_engine import solve_sstis, MODELS
from archive_engine import solve_archive


class ExactClosureTests(unittest.TestCase):
    def test_three_link_counterexample_is_not_c2(self):
        fixture = ROOT / "tests/fixtures/c3_chain"
        obs = (fixture / "agents.obs").read_text()
        for eng in ("tis", "tiis"):
            with self.subTest(engine=eng):
                report = exact_check(
                    fixture / "model.nta", obs, eng, 6, negated=True, root_depth=0
                )
                self.assertEqual(report["status"], "sat")
                w = report["worlds"]
                self.assertEqual(len(w), 4)
                start = next(z for z in w if z["root"])
                # All endpoints within distance <= 2 have p=True; the false one
                # requires a three-link indistinguishability chain A/B/A.
                layer = {start["id"]}
                seen = set(layer)
                for _ in range(2):
                    nxt = {
                        z["id"]
                        for z in w
                        if any(
                            z["A"] == w[i]["A"] or z["B"] == w[i]["B"] for i in layer
                        )
                    }
                    seen |= nxt
                    layer = nxt
                self.assertTrue(all(w[i]["p"] for i in seen))
                self.assertFalse(w[report["falsifying_world_index"]]["p"])
                self.assertNotIn(report["falsifying_world_index"], seen)
                self.assertEqual(len(report["witness_agent_links"]), 3)
                self.assertEqual(report["witness_path"][0], start["id"])
                self.assertEqual(
                    exact_check(fixture / "model.nta", obs, eng, 6, root_depth=0)[
                        "status"
                    ],
                    "unsat",
                )

    def test_native_sp2sp_tis_tiis_sstiis_and_polarities(self):
        for eng in ("tis", "tiis", "sstiis"):
            for key, status in [("common", "unsat"), ("not_common", "sat")]:
                with self.subTest(engine=eng, formula=key):
                    out = solve_sstis(
                        {
                            "model": "sstis_sp2sp",
                            "engine": eng,
                            "formula": key,
                            "profile": "role_flags",
                        },
                        {},
                        threading.Lock(),
                    )
                    self.assertEqual(out["status"], status)
                    self.assertTrue(out["exact_bounded_common"])
                    self.assertGreaterEqual(out["finite_world_classes"], 2)
                    self.assertEqual(out["finite_components"], 1)
                    if eng == "sstiis":
                        self.assertGreater(out["sstiis_audit"]["phase_pairs"], 0)

    def test_native_archive_multiagent_common(self):
        for eng in ("tis", "tiis"):
            a = solve_archive(
                {"model": "test1", "engine": eng, "formula": "common"},
                {},
                threading.Lock(),
            )
            b = solve_archive(
                {"model": "test1", "engine": eng, "formula": "not_common"},
                {},
                threading.Lock(),
            )
            self.assertEqual((a["status"], b["status"]), ("sat", "unsat"))

    def test_reject_infinite_clocks_and_partial_quotient(self):
        for bad in ("A: 0 | ages 0@0\nB: 1", "A: 0\nB: 1 | ages 1@3"):
            with self.assertRaisesRegex(ValueError, "age observations"):
                read_observers(bad)
        with self.assertRaises(ValueError):
            solve_sstis(
                {
                    "model": "sstis_sp2sp",
                    "engine": "tis",
                    "formula": "common",
                    "group": "AB",
                    "profile": "role_ages",
                },
                {},
                threading.Lock(),
            )
        with self.assertRaises(ValueError):
            solve_sstis(
                {
                    "model": "sstis_sp2sp",
                    "engine": "sstiis",
                    "formula": "common",
                    "group": "AB",
                    "profile": "role_flags",
                    "quantum": "1/1000000",
                },
                {},
                threading.Lock(),
            )


class SSTIISTests(unittest.TestCase):
    def test_all_packaged_split_step_sources_have_send_deliver_pairs(self):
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
        for model in [k for k, v in MODELS.items() if not v.get("user_import")]:
            with self.subTest(model=model):
                path = ROOT / "sstis_library/models" / model / "source.nta"
                result = verify_split_interleaved(path)
                self.assertTrue(result["verified"])
                self.assertEqual(result["phase_pairs"], len(result["pairs"]))
                self.assertEqual(result["send_labels"], result["deliver_labels"])

    def test_broken_phase_models_are_rejected(self):
        path = ROOT / "sstis_library/models/sstis_sp2sp/source.nta"
        s = path.read_text()
        for malformed in (
            s.replace("PHASE=deliver", "PHASE=unknown", 1),
            s.replace("reset x0", "", 1),
            s.replace("x0 >= 0", "x0 <= 0", 1),
            "network\nautomaton\nlocation 0\nend\nend\nend",
        ):
            with self.subTest(type=malformed[:50]), self.assertRaises(ValueError):
                verify_split_interleaved(malformed)

    def test_split_step_progress_matches_tiis(self):
        for source in ("sstis_sp2sp", "sstis_nspkt", "sstis_yahalom"):
            x = solve_sstis(
                {"model": source, "engine": "tiis", "formula": "reach"},
                {},
                threading.Lock(),
            )
            y = solve_sstis(
                {"model": source, "engine": "sstiis", "formula": "reach"},
                {},
                threading.Lock(),
            )
            self.assertEqual(x["status"], y["status"])
            self.assertEqual(x["smt_sha256"], y["smt_sha256"])
            self.assertEqual(y["native_backend"], "TIIS")
            self.assertTrue(y["sstiis_audit"]["verified"])


if __name__ == "__main__":
    unittest.main()
