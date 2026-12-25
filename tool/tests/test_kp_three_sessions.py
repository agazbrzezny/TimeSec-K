"""Three-session importer boundary, independent audits and replay gating."""

import shutil, tempfile, unittest, sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_three_sessions import request, payload, compile_case
from project_import import import_project, model_dir, PROJECTS
from kp_clock_zones import Model
from kp_zone_antichain import AntichainExploration
from kp_active_oracle import check
from kp_joint_oracle import audit_singleton


class ThreeSessions(unittest.TestCase):
    def test_exact_import_boundary_and_relay(self):
        models = {}
        r = request(4, False, "ciphertext_shape")
        k = import_project(payload(r), models)["model"]
        d = model_dir(k)
        try:
            self.assertEqual(models[k]["sessions"], 3)
            self.assertEqual(models[k]["steps"], 4)
            m = Model(d)
            self.assertEqual(m.clocks, 3)
            self.assertEqual(m.env, {0, 1, 2})
            paths = m.meta["active_delivery"]["binding_paths"]
            for i in (1, 2):
                rows = [x for x in paths if x["bound_value"] == f"Nonce#{i}"]
                self.assertEqual([x["next_step"] for x in rows], [3, 4])
                self.assertEqual(rows[1]["decision_label"], rows[0]["deliver_label"])
        finally:
            shutil.rmtree(d)

    def test_reject_out_of_scope_atomically(self):
        before = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        models = {}
        r = request(4, False, "ciphertext_shape")
        r["ab"] += "\n5. A -> B : {Nonce}KB"
        for bad in (r, dict(request(2, False, "ciphertext_shape"), sessions=4)):
            with self.assertRaises(ValueError):
                import_project(payload(bad), models)
        self.assertFalse(models)
        self.assertEqual(before, set(PROJECTS.iterdir()))

    def test_clock_provenance_and_private_memory(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "case"
            compile_case(d, request(2, True, "ciphertext_shape"))
            m = Model(d)
            a = m.meta["active_delivery"]
            self.assertEqual(m.clocks, 7)
            timers = a["received_term_timers"]
            self.assertEqual(set(timers), {"Nonce#1", "Nonce#2", "Nonce#3"})
            self.assertEqual(len({t["clock"] for t in timers.values()}), 3)
            self.assertEqual(
                {t["generation_session"] for t in timers.values()}, {1, 2, 3}
            )
            c = m.meta["kp_knowledge"]["components"]
            self.assertTrue(all(not row for row in c["B"]["decision_memory"]))
            self.assertTrue(all(not row for row in c["I"]["decision_memory"]))
            self.assertTrue(
                any(
                    row.get("3:2:received_age") == "fail"
                    for row in c["A"]["decision_memory"]
                )
            )

    def test_corrupt_origin_clock_detected(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "case"
            compile_case(d, request(2, True, "ciphertext_shape"))
            m = Model(d)
            meta = m.meta
            timers = meta["active_delivery"]["received_term_timers"]
            timers["Nonce#1"]["generation_session"] = 2
            with self.assertRaises(ValueError):
                audit_singleton(
                    m.text, (d / "kp_message.obs").read_text(), meta, d / "model.protoc"
                )

    def test_independent_horn_gate_and_modal(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "case"
            compile_case(d, request(3, False, "ciphertext_shape"))
            m = Model(d)
            e = AntichainExploration(m)
            g = check(m.text, m.meta, include_graph=True)
            self.assertEqual(
                set(e.representatives),
                {tuple(w["locations"]) for w in g["graph"]["worlds"]},
            )
            p = m.meta["kp_knowledge"]["properties"]
            a = m.meta["active_delivery"]
            for i in (1, 2):
                b = next(
                    x for x in a["branches"] if x.get("message") == f"<KA,Nonce#{i}>"
                )
                self.assertEqual(
                    e.reach(int(b["transit_atom"][1:]), 4)["status"], "unreachable"
                )
                path = next(
                    x for x in a["binding_paths"] if x["bound_value"] == f"Nonce#{i}"
                )
                v = e.reach(int(path["completion_atom"][1:]))
                self.assertEqual(v["witness"]["audit"]["status"], "validated")
                self.assertEqual(
                    e.modal(
                        int(path["completion_atom"][1:]),
                        int(p[f"A:binding:3:2:Nonce#{i}"][1:]),
                        "K",
                        ("A",),
                        True,
                    )["status"],
                    "unreachable",
                )


if __name__ == "__main__":
    unittest.main()
