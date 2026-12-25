"""Benchmark protocol and fail-closed aggregation checks."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from benchmark_kp_clock_zones import query_catalog, summarize, solve_worker, ROOT
from kp_clock_zones import Model, Exploration


class Benchmark(unittest.TestCase):
    def test_catalog(self):
        pilot = query_catalog("pilot")
        full = query_catalog("full")
        self.assertEqual(len(pilot), 9)
        self.assertEqual(len(full), 71)
        self.assertEqual(len({q["id"] for q in full}), len(full))
        self.assertEqual({q["expected"] for q in pilot}, {"sat", "unsat"})
        self.assertEqual({q["kind"] for q in pilot}, {"reach", "modal"})
        self.assertTrue(all(len(q["hashes"]) == 4 for q in full))

    def test_verdict_only_preserves_semantics(self):
        q = query_catalog("pilot")[0]
        m = Model(ROOT / q["folder"])
        e = Exploration(m)
        with_witness = e.reach(4, 10)
        without = e.reach(4, 10, include_witness=False)
        self.assertEqual(with_witness["status"], without["status"])
        self.assertIn("witness", with_witness)
        self.assertNotIn("witness", without)
        with_witness = e.modal(13, 20, "K", ("A",), False, 10)
        without = e.modal(13, 20, "K", ("A",), False, 10, include_witness=False)
        self.assertEqual(with_witness["status"], without["status"])
        self.assertIn("root_witness", with_witness)
        self.assertNotIn("root_witness", without)
        self.assertEqual(with_witness["truth_values"], without["truth_values"])

    def test_summary_excludes_missing_wrong_and_timeout(self):
        q = query_catalog("pilot")[0]
        base = {
            "query_id": q["id"],
            "status": q["expected"],
            "matches_expected": True,
            "wall_s": 1.0,
            "core_s": 0.5,
            "max_individual_rss_kib": 10,
        }
        trials = [
            {**base, "engine": e, "repeat": r}
            for e in ("dbm", "native")
            for r in (1, 2, 3)
        ]
        rows, pairs = summarize([q], trials, 3)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["native_over_dbm_wall"], 1.0)
        for change in (
            {"status": "timeout"},
            {"matches_expected": False},
            {"status": "unknown"},
        ):
            bad = [*trials[:-1], {**trials[-1], **change}]
            rows, pairs = summarize([q], bad, 3)
            self.assertEqual(pairs, [])
            self.assertNotIn("wall_s_median", rows[1])
        self.assertEqual(summarize([q], trials[:-1], 3)[1], [])

    def test_input_hash_mismatch(self):
        q = query_catalog("pilot")[0]
        q["hashes"]["model.nta"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            solve_worker(q, "dbm")


if __name__ == "__main__":
    unittest.main()
