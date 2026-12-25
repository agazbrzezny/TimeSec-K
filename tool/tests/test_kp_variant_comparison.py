"""Semantic correspondence, resource isolation, and real HTTP comparison."""

import copy, json, shutil, sys, threading, unittest, subprocess
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app
from project_import import model_dir
from kp_clock_zones import Model
from kp_epistemic_partitions import parse
from kp_variant_comparison import (
    semantic_catalog,
    translate,
    solve_comparison,
    evaluate,
)

BASE = HERE.parent / "evidence/kp_live_clocks_2026-12-05"


class Mapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a, cls.b = (Model(BASE / n) for n in ("large_shape", "large_nonce"))
        cls.ca, cls.cb = map(semantic_catalog, (cls.a, cls.b))

    def test_renumbering_and_nested(self):
        f, m, e = translate(
            parse("EF(p36 & ~K[A](D[A,B](p69)))"), self.ca, self.cb, self.b.agents
        )
        self.assertEqual(f, "EF((p36 & ~K[A](D[A,B](p57))))")
        self.assertEqual(e, [])
        self.assertEqual([x["candidate"] for x in m], ["p36", "p57"])

    def test_missing_is_not_false(self):
        f, m, e = translate(parse("EF(~K[A](p76))"), self.ca, self.cb, self.b.agents)
        self.assertIsNone(f)
        self.assertEqual(m[0]["key"], ["local", "A:binding:3:2:Nonce#1"])
        self.assertIsNone(m[0]["candidate"])
        self.assertTrue(e)
        # Candidate p76 exists but does not mean this binding.
        self.assertIn(76, self.b.declared)

    def test_ambiguity_and_aliases_excluded(self):
        m = copy.copy(self.a)
        m.meta = copy.deepcopy(m.meta)
        dec = m.meta["active_delivery"]["decisions"]
        target = next(x for x in dec if x.get("accepted_atom") == "p36")
        dec.append({**target, "accepted_atom": "p38"})
        c = semantic_catalog(m)
        self.assertNotIn(36, c.values())
        self.assertNotIn(38, c.values())
        m = copy.copy(self.a)
        m.meta = copy.deepcopy(m.meta)
        m.meta["kp_knowledge"]["properties"]["alias"] = "p69"
        self.assertNotIn(69, semantic_catalog(m).values())

    def test_unsupported_numeric_and_observer(self):
        for f in ("EF(p1)", "EF(K[S](p69))"):
            mapped, _, err = translate(parse(f), self.ca, self.cb, self.b.agents)
            self.assertIsNone(mapped)
            self.assertTrue(err)

    def test_completion_and_verdict_kind_distinct(self):
        self.assertEqual(self.ca[("normal_completion", 3)], 26)
        self.assertEqual(self.cb[("normal_completion", 3)], 26)
        for p in (29, 36, 37):
            key = next(k for k, v in self.ca.items() if v == p)
            self.assertEqual(self.cb[key], p)
        self.assertNotEqual(
            next(k for k, v in self.ca.items() if v == 36),
            next(k for k, v in self.ca.items() if v == 37),
        )

    def test_digest_and_schedule_rejected(self):
        spec = {
            "baseline": {"folder": str(BASE / "large_shape"), "digest": self.a.digest},
            "candidate": {"folder": str(BASE / "large_nonce"), "digest": "0" * 64},
        }
        req = dict(
            baseline={"model": "a", "scenario": "honest"},
            candidate={"model": "b", "scenario": "honest"},
            queries=["EF(p36)"],
            depth_mode="all",
            depth=None,
            trace=False,
            max_zones=1,
        )
        with self.assertRaisesRegex(ValueError, "digest"):
            evaluate(req, spec)
        # A changed reference schedule must not be inferred equivalent by names.
        b = copy.copy(self.b)
        b.source_digest = "different"
        spec["candidate"]["digest"] = b.digest
        with patch("kp_variant_comparison.Model", side_effect=[self.a, b]):
            with self.assertRaisesRegex(ValueError, "Different ground"):
                evaluate(req, spec)


class HTTPComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.models = []
        for n in ("large_shape", "large_nonce"):
            p = json.loads((BASE / n / "request.json").read_text())
            p["key_policy"] = json.dumps(p["key_policy"])
            code, d = cls.post("/api/import", p)
            assert code == 201, d
            cls.models.append(d["model"])

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        for m in cls.models:
            shutil.rmtree(model_dir(m))
            app.SSTIS_MODELS.pop(m, None)

    @classmethod
    def post(cls, path, data):
        r = Request(
            cls.url + path,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(r, timeout=60) as res:
                return res.status, json.load(res)
        except HTTPError as e:
            return e.code, json.load(e)

    def args(self):
        return dict(
            baseline={"model": self.models[0], "scenario": "honest"},
            candidate={"model": self.models[1], "scenario": "honest"},
            queries=[
                "EF(p36)",
                "EF(p37)",
                "EF(p26)",
                "EF(p29)",
                "EF(p69 & ~K[A](p69))",
                "EF(E[A,B](p76) & ~C[A,B](p76))",
                "EF(p38)",
                "EF(p36 & ~K[A](p69))",
            ],
            depth_mode="all",
            depth=None,
            trace=True,
            max_zones=20000,
        )

    def test_suite_and_audits(self):
        req = self.args()
        code, d = self.post("/api/compare", req)
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "partial")
        self.assertEqual(
            [(r["baseline"]["status"], r["candidate"]["status"]) for r in d["rows"]],
            [
                ("sat", "unsat"),
                ("unsat", "sat"),
                ("sat", "sat"),
                ("sat", "sat"),
                ("unsat", "unsat"),
                ("sat", "unmapped"),
                ("sat", "unsat"),
                ("unsat", "unsat"),
            ],
        )
        self.assertEqual(d["rows"][4]["candidate"]["formula"], "EF((p57 & ~K[A](p57)))")
        self.assertEqual(
            [d["models"][s]["worlds"] for s in ("baseline", "candidate")], [2430, 1782]
        )
        self.assertEqual(
            d["models"]["baseline"]["source_sha256"],
            d["models"]["candidate"]["source_sha256"],
        )
        for r in d["rows"]:
            for s in ("baseline", "candidate"):
                if r[s]["status"] == "sat":
                    self.assertEqual(
                        r[s]["result"]["root_witness"]["audit"]["status"], "validated"
                    )
        p = d["rows"][5]["baseline"]["result"]["epistemic_counterexamples"][0]
        self.assertEqual(p["equal_observers"], [["A"], ["B"]])
        self.assertEqual(p["falsifying_witness"]["audit"]["status"], "validated")
        out = HERE.parent / "results/kp_variant_comparison"
        out.mkdir(parents=True, exist_ok=True)
        (out / "http_suite.json").write_text(
            json.dumps({"request": req, "response": d}, indent=2, ensure_ascii=False)
            + "\n"
        )

    def test_exact_odd_and_direct_crosscheck(self):
        req = {
            **self.args(),
            "queries": ["EF(p69)", "EF(p69 & ~K[A](p69))"],
            "depth_mode": "exact",
            "depth": 27,
        }
        code, d = self.post("/api/compare", req)
        self.assertEqual(code, 200)
        self.assertEqual(d["status"], "complete")
        for r in d["rows"]:
            for s in ("baseline", "candidate"):
                x = r[s]
                independent = {
                    **req[s],
                    "formula_text": x["formula"],
                    "depth_mode": "exact",
                    "depth": 27,
                    "trace": False,
                    "max_zones": 20000,
                }
                _, direct = self.post("/api/dbm", independent)
                self.assertEqual(x["status"], direct["status"])
                self.assertEqual(
                    x["result"]["satisfying_root_count"],
                    direct["result"]["satisfying_root_count"],
                )
                self.assertEqual(
                    x["result"]["eligible_root_count"],
                    direct["result"]["eligible_root_count"],
                )
                if x["status"] == "sat":
                    self.assertEqual(
                        x["result"]["root_witness"]["native_cut_depth"], 27
                    )
        out = HERE.parent / "results/kp_variant_comparison"
        out.mkdir(parents=True, exist_ok=True)
        (out / "exact_odd.json").write_text(
            json.dumps({"request": req, "response": d}, indent=2, ensure_ascii=False)
            + "\n"
        )

    def test_resource_limits(self):
        req = {**self.args(), "queries": ["EF(p36)"], "max_zones": 1}
        code, d = self.post("/api/compare", req)
        self.assertEqual(code, 200)
        self.assertEqual(d["rows"][0]["comparison"], "not_comparable")
        self.assertEqual(
            [d["rows"][0][s]["status"] for s in ("baseline", "candidate")],
            ["unknown", "unknown"],
        )
        with patch(
            "kp_variant_comparison.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 45),
        ):
            d = solve_comparison(
                req, app.SSTIS_MODELS, model_dir, app.validate_selected
            )
            self.assertEqual(d["status"], "unknown")
            self.assertNotIn("rows", d)

    def test_invalid_requests(self):
        for changes in (
            {"queries": []},
            {"queries": ["EF(EF(p36))"]},
            {"queries": ["EF(p36)"] * 9},
            {"depth_mode": "exact", "depth": True},
            {"depth": 2},
            {"candidate": {"model": "../bad", "scenario": "honest"}},
            {"candidate": {"model": self.models[1], "scenario": "uncompiled"}},
            {"candidate": {"model": self.models[0], "scenario": "honest"}},
        ):
            code, d = self.post("/api/compare", {**self.args(), **changes})
            self.assertEqual(code, 400, d)

    def test_assets_and_unknown_baseline(self):
        for path, needle in [
            ("/", "Compare policy variants"),
            ("/variant_comparison.js", "createVariantComparison"),
        ]:
            with urlopen(self.url + path, timeout=5) as r:
                self.assertIn(needle, r.read().decode())
        code, d = self.post("/api/compare", {**self.args(), "queries": ["EF(p999999)"]})
        self.assertEqual(code, 200)
        self.assertEqual(d["rows"][0]["baseline"]["status"], "unknown")
        self.assertEqual(d["rows"][0]["comparison"], "not_comparable")


if __name__ == "__main__":
    unittest.main()
