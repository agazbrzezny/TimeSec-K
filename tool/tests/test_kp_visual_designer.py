"""Fail-closed source designer API and legacy binding boundary."""

import copy, unittest
from kp_timed_lab_api import preset, call, PRESETS
from kp_receiver_binding import validate_policy
from kp_project_import import validate_policy as legacy_import
import json


class DesignerAPI(unittest.TestCase):
    def test_presets_and_boundary(self):
        for name in PRESETS:
            p = preset(name)
            r = call({"operation": "vocabulary", "source": p["source"]})
            self.assertEqual(r["status"], "complete", name)
            self.assertEqual(r["backend"], p["backend"])
            self.assertEqual(
                r["backend"]["legacy_nta"],
                (
                    "unsupported"
                    if name.startswith(("segment_", "independent_"))
                    else "not checked"
                ),
            )

    def test_explicit_single_binding_rejected_by_legacy(self):
        p = copy.deepcopy(preset("binding")["source"]["key_policy"])
        self.assertEqual(len(validate_policy(p)), 1)
        slot = next(iter(p["receiver_bindings"]))
        p["binding_ends"] = {slot: 3}
        with self.assertRaisesRegex(ValueError, "NTA translation"):
            validate_policy(p)
        with self.assertRaisesRegex(ValueError, "NTA translation"):
            legacy_import(json.dumps(p), {"A", "B"}, 2, 4)

    def test_multi_binding_rejected_by_legacy(self):
        p = preset("independent_shape")["source"]["key_policy"]
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_policy(p)

    def test_invalid_source_fails_closed(self):
        s = preset("segment_shape")["source"]
        for field, value in [
            ("target_term", "Missing#1"),
            ("receiver_checks", []),
            ("delivery_choices", {"1:2": {"drop": False, "inject": "x"}}),
            ("fake_policy", True),
        ]:
            p = copy.deepcopy(s)
            p["key_policy"][field] = value
            self.assertEqual(
                call({"operation": "vocabulary", "source": p})["status"],
                "unknown",
                field,
            )
        p = copy.deepcopy(s)
        p["unknown_option"] = True
        self.assertEqual(
            call({"operation": "vocabulary", "source": p})["status"], "unknown"
        )

    def test_policy_edit_changes_verdict(self):
        s = copy.deepcopy(preset("segment_shape")["source"])
        q = "EF(p11 & p12)"
        self.assertEqual(
            call({"operation": "query", "source": s, "formula": q})["status"], "sat"
        )
        s["key_policy"]["receiver_checks"] = {
            k: "session_nonce" for k in s["key_policy"]["receiver_checks"]
        }
        self.assertEqual(
            call({"operation": "query", "source": s, "formula": q})["status"], "unsat"
        )
        self.assertEqual(
            call({"operation": "query", "source": s, "formula": "EF(p1)"})["status"],
            "sat",
        )


if __name__ == "__main__":
    unittest.main()
