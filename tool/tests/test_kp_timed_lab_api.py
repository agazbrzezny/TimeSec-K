import sys, unittest, copy
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_timed_lab_api import call, preset


class LabAPI(unittest.TestCase):
    def test_query_and_unknown(self):
        p = preset("timing")
        s = p["source"]
        r = call({"operation": "query", "source": s, "formula": p["formula"]})
        self.assertEqual(r["status"], "sat")
        self.assertTrue(r["witness"]["worlds"])
        for fields in (
            {"formula": "EF(p999)"},
            {"formula": "EF(p1)", "max_nodes": 1},
            {"formula": "EF(p1)", "depth": -1},
        ):
            self.assertEqual(
                call({"operation": "query", "source": s, **fields})["status"], "unknown"
            )

    def test_point_and_immutable_source(self):
        p = preset("five")
        s = p["source"]
        q = p["synthesis"]
        before = copy.deepcopy(s)
        r = call({"operation": "synthesis", "source": s, "synthesis": q})
        self.assertEqual(r["certificate"]["cell_count"], 363)
        for p in (["1/2", "1", "2", "1", "1"], ["0", "0", "0", "0", "0"]):
            self.assertEqual(
                call({"operation": "point", "source": s, "synthesis": q, "point": p})[
                    "region_agreement"
                ],
                "validated",
            )
        self.assertEqual(s, before)
        for p in (
            ["1e999999999999", "0", "0", "0", "0"],
            ["1/0", "0", "0", "0", "0"],
            [1.2, 0, 0, 0, 0],
        ):
            self.assertEqual(
                call({"operation": "point", "source": s, "synthesis": q, "point": p})[
                    "status"
                ],
                "unknown",
            )

    def test_unsupported_binding(self):
        s = preset("timing")["source"]
        s["key_policy"]["receiver_bindings"] = {"1:2": "x"}
        self.assertEqual(
            call({"operation": "vocabulary", "source": s})["status"], "unknown"
        )


if __name__ == "__main__":
    unittest.main()
