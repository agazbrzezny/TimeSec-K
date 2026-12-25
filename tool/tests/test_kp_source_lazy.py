"""Lazy graph equality, cut semantics, rejection and resource bounds."""

import json, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
ROOT = HERE.parent
from kp_source_interpreter import source_from_request
from kp_source_lazy import explore, run, path, audit_witness


def request(n):
    return json.loads((ROOT / f"examples/kp_source_lazy/fresh_{n}.json").read_text())


class LazyTests(unittest.TestCase):
    def test_full_prefix_equivalence(self):
        for n in (1, 2, 3):
            s = source_from_request(request(n))
            a = s.explore()
            b = explore(s)
            self.assertEqual(a["layers"], b["layers"])
            self.assertEqual(a["edges"], b["edges"])
            self.assertEqual(set(a["paths"]), set(b["first"]))
            for st in b["first"]:
                self.assertEqual(
                    audit_witness(s, path(b, st), st)["audit"],
                    "validated_source_event_replay",
                )

    def test_extended_scope_is_opt_in(self):
        r = request(4)
        with self.assertRaises(ValueError):
            source_from_request(r)
        result = run(r)
        self.assertEqual(result["reachable_worlds"], 1000)
        self.assertEqual(result["queries"]["normal_all_sessions"]["status"], "sat")
        self.assertEqual(
            result["queries"]["intruder_derives_target"]["status"], "unsat"
        )

    def test_refuse_timed_and_cap(self):
        r = json.loads((ROOT / "examples/aamas_demo/timing.json").read_text())
        with self.assertRaisesRegex(ValueError, "Timed checks"):
            run(r)
        with self.assertRaisesRegex(ValueError, "state-depth cap"):
            run(request(4), max_nodes=1)
        with self.assertRaisesRegex(ValueError, "edge cap"):
            run(request(4), max_edges=1)
        with self.assertRaisesRegex(ValueError, "schedule"):
            run(request(4), max_session_steps=2)


if __name__ == "__main__":
    unittest.main()
