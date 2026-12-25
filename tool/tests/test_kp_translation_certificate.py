"""Independent translation certificate and mutation-based negative tests."""

import copy, json, re, unittest, sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from kp_joint_oracle import audit_singleton
from kp_translation_certificate import reference_skeleton, timing_rules
from kp_finite_knowledge import build, Event, Atom, parse_protoc
from protoc_to_nta_real_delay import parse_L
from scenario_tools import BLOCK

ROOT = HERE.parent
BASE = ROOT / "evidence/kp_affine_synthesis_2026-12-06/cross_model"


def load(folder=BASE):
    return (
        (folder / "model.nta").read_text(),
        (folder / "kp_message.obs").read_text(),
        json.loads((folder / "observer_metadata.json").read_text()),
        folder / "model.protoc",
    )


def change_value(model, component, location, transform):
    b = list(BLOCK.finditer(model))[component]
    block = b[0]
    v = re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)
    lines = []
    for line in v[1].splitlines():
        if line.strip() and int(line.split()[0]) == location:
            l, *ps = map(int, line.split())
            line = " ".join(map(str, [l, *transform(ps)]))
        lines.append(line)
    block = block[: v.start(1)] + "\n".join(lines) + "\n" + block[v.end(1) :]
    return model[: b.start()] + block + model[b.end() :]


def forged_intruder_fact(model, meta):
    kp = meta["kp_knowledge"]
    a = kp["components"]["I"]
    p = int(kp["properties"]["I:Nonce#1"][1:])
    assert "Nonce#1" not in a["states"][0]
    return change_value(model, a["component"], 0, lambda ps: ps + [p])


def typed_events(meta):
    return [
        Event(
            e["labels"][0],
            e["phase"],
            e["sender"],
            e["receiver"],
            parse_L(e["message"]),
            frozenset(Atom(t) for t in e["generated"]),
            e["sid"],
            e["step"],
            e["execution_component"],
        )
        for e in meta["events"]
    ]


class Certificate(unittest.TestCase):
    def setUp(self):
        self.model, self.obs, self.meta, self.src = load()

    def check(self, model=None, obs=None, meta=None):
        return audit_singleton(
            self.model if model is None else model,
            self.obs if obs is None else obs,
            self.meta if meta is None else meta,
            self.src,
        )

    def test_all_archived_active_models(self):
        count = 0
        for f in sorted((ROOT / "evidence").rglob("observer_metadata.json")):
            m = json.loads(f.read_text())
            d = f.parent
            if not m.get("active_delivery") or not all(
                (d / p).exists()
                for p in ("model.nta", "model.protoc", "kp_message.obs")
            ):
                continue
            with self.subTest(folder=str(d)):
                c = audit_singleton(*load(d))["translation_certificate"]
                self.assertGreater(c["term_valuation_checks"], 0)
                self.assertGreater(c["final_execution_edges_checked"], 0)
                count += 1
        self.assertGreaterEqual(count, 39)

    def test_forged_initial_intruder_fact(self):
        with self.assertRaisesRegex(ValueError, "term valuation mismatch"):
            self.check(model=forged_intruder_fact(self.model, self.meta))

    def test_missing_known_term_fact(self):
        k = self.meta["kp_knowledge"]
        p = int(k["properties"]["A:Nonce#1"][1:])
        a = k["components"]["A"]
        loc = next(i for i, s in enumerate(a["states"]) if "Nonce#1" in s)
        with self.assertRaisesRegex(ValueError, "term valuation mismatch"):
            self.check(
                model=change_value(
                    self.model,
                    a["component"],
                    loc,
                    lambda ps: [x for x in ps if x != p],
                )
            )

    def test_semantic_alias(self):
        m = copy.deepcopy(self.meta)
        p = m["kp_knowledge"]["properties"]
        p["I:Nonce#1"] = p["I:Nonce#2"]
        with self.assertRaisesRegex(ValueError, "semantic atom alias"):
            self.check(meta=m)

    def test_incomplete_vocabulary(self):
        m = copy.deepcopy(self.meta)
        m["kp_knowledge"]["universe"].append("Fabricated#1")
        m["kp_knowledge"]["universe"].sort()
        with self.assertRaises(ValueError):
            self.check(meta=m)

    def test_initial_inventory(self):
        m = copy.deepcopy(self.meta)
        m["kp_knowledge"]["initial"]["I"].remove("KI-")
        with self.assertRaises(ValueError):
            self.check(meta=m)

    def test_duplicate_group_or_observer(self):
        for obs in (
            self.obs + "I: 4\n",
            self.obs + "Z: 0\n",
            self.obs.replace("G: 2 3", "G: 2 3 4"),
        ):
            with self.subTest(obs=obs), self.assertRaises(ValueError):
                self.check(obs=obs)

    def test_alias_location_marker(self):
        k = self.meta["kp_knowledge"]
        a = k["components"]["I"]
        c = a["component"]
        block = list(BLOCK.finditer(self.model))[c][0]
        v = re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)[1]
        rows = {
            int(x.split()[0]): list(map(int, x.split()[1:]))
            for x in v.splitlines()
            if x.strip()
        }
        known = {int(x[1:]) for x in k["properties"].values()}
        p0 = next(p for p in rows[0] if p not in known)
        p1 = next(p for p in rows[1] if p not in known)
        with self.assertRaisesRegex(ValueError, "state marker"):
            self.check(
                model=change_value(
                    self.model, c, 1, lambda ps: [p0 if p == p1 else p for p in ps]
                )
            )

    def test_independent_reference_skeleton(self):
        p = copy.deepcopy(self.meta["kp_knowledge"]["key_policy"])
        for k in (
            "delivery_choices",
            "receiver_checks",
            "observe_receiver_decisions",
            "receiver_deadlines",
            "received_term_max_age",
            "receiver_timing_observations",
        ):
            p.pop(k, None)
        ref, _, _ = build(self.src, policy=p)
        runs = parse_protoc(str(self.src))
        self.assertEqual(reference_skeleton(ref, runs), 8)
        for x, y in [
            ("reset x0", "reset x1"),
            ("x0 >= 0", "x0 >= 1"),
            ("transition 0 1 5", "transition 0 2 5"),
        ]:
            with (
                self.subTest(x=x),
                self.assertRaisesRegex(ValueError, "reference SEND/DELIVER"),
            ):
                reference_skeleton(ref.replace(x, y, 1), runs)

    def test_independent_guards_and_origins(self):
        es = typed_events(self.meta)
        runs = parse_protoc(str(self.src))
        self.assertEqual(
            timing_rules(self.model, self.meta, es, runs)["clock_origins_checked"], 4
        )
        for x, y in [
            ("x4 <= 1", "x5 <= 1"),
            ("x2 <= 2", "x2 < 2"),
            ("x2 > 2", "x2 >= 2"),
            ("reset x0 x2 x4", "reset x0 x2"),
            ("x4 > 1", "x4 >= 1"),
            ("reset x0\nend", "reset x0 x4\nend"),
        ]:
            self.assertIn(x, self.model)
            with (
                self.subTest(x=x),
                self.assertRaisesRegex(ValueError, "guard/reset mismatch"),
            ):
                timing_rules(self.model.replace(x, y, 1), self.meta, es, runs)

    def test_event_metadata_owner(self):
        m = copy.deepcopy(self.meta)
        m["events"][0]["owner"] = "I"
        with self.assertRaisesRegex(ValueError, "event metadata"):
            self.check(meta=m)

    def test_finite_source_semantics_scope(self):
        cert = self.check()["translation_certificate"]
        self.assertEqual(cert["reference_edges_checked"], 8)
        self.assertEqual(
            cert["final_execution_edges_checked"], len(self.meta["events"])
        )
        self.assertGreater(cert["memory_valuation_checks"], 0)


if __name__ == "__main__":
    unittest.main()
