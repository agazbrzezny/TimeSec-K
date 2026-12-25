import json, sys, unittest, tempfile, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_finite_knowledge import (
    Atom,
    Enc,
    Event,
    PUBLIC,
    INVERSES,
    closed,
    verify_compiled,
)
from kp_joint_steps import joint_update, batches
from kp_joint_oracle import audit_compilation
from sstis_engine import MODELS, model_dir, validate
from model_inspector import inspect


class JointSteps(unittest.TestCase):
    def test_no_same_step_capture_and_replay(self):
        n = Atom("N#1")
        cipher = Enc(Atom("KB"), n)
        u = PUBLIC | set(INVERSES) | {n, cipher}
        a = Event(1, "send", "A", "B", cipher, frozenset({n}), 1, 1, 0)
        r = Event(2, "send", "I", "B", cipher, frozenset(), 2, 1, 1)
        initial = closed(PUBLIC, u)
        self.assertIsNone(joint_update("I", initial, (a, r), u))
        self.assertIsNone(joint_update("I", initial, (r, a), u))
        self.assertIsNotNone(
            joint_update("I", joint_update("I", initial, (a,), u), (r,), u)
        )

    def test_simultaneous_independent_generation_and_receipt(self):
        a, b = Atom("N#1"), Atom("N#2")
        u = PUBLIC | set(INVERSES) | {a, b}
        es = (
            Event(1, "send", "A", "B", a, frozenset({a}), 1, 1, 0),
            Event(2, "send", "A", "B", b, frozenset({b}), 2, 1, 1),
        )
        initial = closed(PUBLIC, u)
        self.assertEqual(joint_update("A", initial, es, u), initial | {a, b})
        self.assertEqual(joint_update("I", initial, es, u), initial | {a, b})
        self.assertEqual(len(batches(es)), 3)

    def test_reject_same_component_pair(self):
        es = [
            Event(i, "send", "A", "B", Atom("A"), frozenset(), 1, i, 0) for i in (1, 2)
        ]
        self.assertEqual(len(batches(es)), 2)

    def test_compile_oracle_and_inspector(self):
        for key, entry in MODELS.items():
            if not entry.get("joint_experiment"):
                continue
            d = model_dir(key)
            verify_compiled(d, entry)
            meta = json.loads((d / "observer_metadata.json").read_text())
            result = audit_compilation(
                (d / "source.nta").read_text(),
                (d / "model.nta").read_text(),
                (d / "kp_message.obs").read_text(),
                meta,
                d / "model.protoc",
            )
            self.assertEqual(result["status"], "validated")
            self.assertGreater(result["local_gate_updates_checked"], 0)
            self.assertEqual(
                inspect(key)["joint_experiment"]["scheduler_atom"],
                entry["joint_experiment"]["scheduler_atom"],
            )

    def test_oracle_detects_tampered_guard_or_observation(self):
        d = model_dir("sstis_kp_two_honest_joint")
        meta = json.loads((d / "observer_metadata.json").read_text())
        serial = (d / "source.nta").read_text()
        model = (d / "model.nta").read_text()
        obs = (d / "kp_message.obs").read_text()
        with self.assertRaisesRegex(ValueError, "guard/reset mismatch"):
            audit_compilation(
                serial,
                model.replace("x0 >= 0", "x0 >= 1", 1),
                obs,
                meta,
                d / "model.protoc",
            )
        with self.assertRaisesRegex(ValueError, "visible"):
            audit_compilation(
                serial, model, obs.replace("A: 2", "A: 2 5"), meta, d / "model.protoc"
            )

    def test_fail_closed_engine_selection(self):
        for engine in ("tiis", "sstiis"):
            with self.assertRaisesRegex(ValueError, "TIS/SSTIS"):
                validate(
                    dict(
                        model="sstis_kp_two_honest_joint",
                        engine=engine,
                        formula="reach",
                        profile="kp_message",
                    )
                )
        # The direct interleaved C++ CLI is protected too, not just the UI.
        binary = HERE / "bmc_archive/bin/smtreach4tiis-K-archive"
        if binary.is_file():
            with tempfile.TemporaryDirectory() as td:
                wd = Path(td)
                (wd / "model.nta").write_bytes(
                    (model_dir("sstis_kp_two_honest_joint") / "model.nta").read_bytes()
                )
                (wd / "query.efo").write_text("EF(p1)\nend\n")
                p = subprocess.run(
                    [
                        str(binary),
                        "--only-last",
                        str(wd / "model"),
                        str(wd / "query"),
                        "2",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("Joint-event compilation requires", p.stderr)


if __name__ == "__main__":
    unittest.main()
