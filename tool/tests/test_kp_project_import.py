"""Finite KP import: explicit policy, live HTTP, source retention and native controls."""

import copy, json, shutil, sys, threading, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import Handler, solve
from project_import import import_project, model_dir, load_projects, PROJECTS
from sstis_engine import MODELS
from model_inspector import inspect


def sample(sessions=1, mode="singleton", compromised=False):
    p = {
        "agents": ["A", "B", "I", "S"],
        "public": ["A", "B", "I", "S"],
        "inverses": {"KAS": "KAS", "KBS": "KBS"},
        "initial": {
            "A": ["KAS"],
            "B": ["KBS"],
            "I": ["KAS"] if compromised else [],
            "S": ["KAS", "KBS"],
        },
        "extra_generation": {f"{i}:1": [f"KAB#{i}"] for i in range(1, sessions + 1)},
        "timed_generation": {
            f"{i}:{j}": [f"{t}#{i}"]
            for i in range(1, sessions + 1)
            for j, t in [(1, "Ta"), (2, "Ts")]
        },
        "target_term": "KAB#1",
    }
    return {
        "name": "User WMF test",
        "ab": "1. A -> S: A, {Ta, B, KAB}KAS\n2. S -> B: {Ts, A, KAB}KBS",
        "lifetimes": "Ta:9;Ts:9",
        "session_vars": "KAB",
        "knowledge_mode": mode,
        "key_policy": json.dumps(p, indent=2),
        "sessions": sessions,
        "bound": 4,
    }


class KPImport(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)
            MODELS.pop(k, None)

    def build(self, **kwargs):
        p = sample()
        p.update(kwargs)
        k = import_project(p, MODELS)["model"]
        self.created.append(k)
        return k

    def test_singleton_matches_packaged_reference(self):
        k = self.build()
        d = model_dir(k)
        old = model_dir("sstis_kpp_wmf_one_protected")
        r = MODELS[k]
        for f in ("model.nta", "source.nta", "kp_message.obs", "model.protoc"):
            self.assertEqual((d / f).read_bytes(), (old / f).read_bytes(), f)
        self.assertEqual(
            json.loads((d / "local_audit.json").read_text())["status"], "validated"
        )
        self.assertEqual(
            inspect(k)["source_files"]["key_policy"], sample()["key_policy"]
        )
        self.assertEqual(r["predicate"], "p23")
        self.assertEqual(r["profile_names"], ["kp_message"])
        recovered = {}
        load_projects(recovered)
        self.assertEqual(recovered[k], r)

    def test_two_session_joint_matches_packaged_reference(self):
        k = self.build(**sample(2, "joint"))
        d = model_dir(k)
        old = model_dir("sstis_kpp_wmf_two_joint")
        for f in ("model.nta", "source.nta", "kp_message.obs", "model.protoc"):
            self.assertEqual((d / f).read_bytes(), (old / f).read_bytes(), f)
        self.assertGreater(MODELS[k]["joint_experiment"]["multi_event_bundles"], 0)
        with self.assertRaisesRegex(ValueError, "joint|Joint"):
            solve(
                {
                    "model": k,
                    "engine": "sstiis",
                    "formula_text": "EF(" + MODELS[k]["predicate"] + ")",
                    "bound": 2,
                }
            )

    def test_invalid_policy_atomic_failure(self):
        before = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        catalog = set(MODELS)
        p = sample()
        base = json.loads(p["key_policy"])
        cases = []
        for mutation in (
            "bad_inverse",
            "missing_owner",
            "bad_timed",
            "fresh_initial",
            "unknown_key",
            "out_of_range",
            "target_missing",
            "duplicate",
        ):
            x = copy.deepcopy(base)
            if mutation == "bad_inverse":
                x["inverses"]["KAS"] = "KBS"
            if mutation == "missing_owner":
                x["initial"].pop("S")
            if mutation == "bad_timed":
                x["timed_generation"] = {}
            if mutation == "fresh_initial":
                x["public"].append("KAB#1")
            if mutation == "unknown_key":
                x["initial"]["A"].remove("KAS")
                x["inverses"].pop("KAS")
                x["initial"]["S"].remove("KAS")
            if mutation == "out_of_range":
                x["extra_generation"]["2:1"] = ["KAB#2"]
            if mutation == "target_missing":
                x["target_term"] = "Fake#1"
            raw = (
                json.dumps(x)
                if mutation != "duplicate"
                else p["key_policy"].replace(
                    '"target_term": "KAB#1"',
                    '"target_term": "KAB#1", "target_term": "KAB#1"',
                )
            )
            cases.append((mutation, dict(p, key_policy=raw)))
        cases.extend(
            [
                (
                    "override",
                    dict(
                        p,
                        interpretations=json.dumps(
                            {
                                "runs": [
                                    {
                                        "name": "honest",
                                        "overrides": [
                                            {"sid": 1, "step": 1, "kind": "honest"}
                                        ],
                                    }
                                ]
                            }
                        ),
                    ),
                ),
                ("mode", dict(p, knowledge_mode="legacy")),
                ("outcomes", dict(p, outcome_observers=True)),
            ]
        )
        for n, data in cases:
            with self.subTest(case=n), self.assertRaises(ValueError):
                import_project(data, MODELS)
        self.assertEqual(set(MODELS), catalog)
        self.assertEqual(set(PROJECTS.iterdir()), before)

    def test_tampered_policy_is_not_reloaded(self):
        k = self.build()
        (model_dir(k) / "key_policy.json").write_text("{}")
        r = {}
        load_projects(r)
        self.assertNotIn(k, r)

    def test_real_native_protected_disclosed_and_modal(self):
        good = self.build()
        bad = self.build(**sample(compromised=True))
        joint = self.build(**sample(2, "joint"))
        for eng in ("tis", "tiis", "sstis", "sstiis"):
            for k, status in ((good, "unsat"), (bad, "sat")):
                with self.subTest(engine=eng, model=k):
                    r = solve(
                        {
                            "model": k,
                            "engine": eng,
                            "formula_text": "EF(" + MODELS[k]["predicate"] + ")",
                            "bound": 2,
                            "trace": True,
                        }
                    )
                    self.assertEqual(r["status"], status)
                    if status == "sat":
                        self.assertEqual(
                            r["witness_audit"]["term_knowledge_audit"]["status"],
                            "validated",
                        )
        p = MODELS[joint]["kp_experiment"]["properties"]["S:KAB#1"]
        for op, expected in [
            ("K[S]", "sat"),
            ("D[A,B,I,S]", "sat"),
            ("E[A,B,I,S]", "unsat"),
            ("C[A,B,I,S]", "unsat"),
        ]:
            with self.subTest(operator=op):
                q = f"EF({p} & {op}({p}))"
                r = solve(
                    {
                        "model": joint,
                        "engine": "sstis",
                        "formula_text": q,
                        "bound": 4,
                        "analysis_method": "finite",
                    }
                )
                self.assertEqual(r["status"], expected)

    def test_independent_untimed_user_protocol(self):
        for compromised, expected in [(False, "unsat"), (True, "sat")]:
            p = {
                "agents": ["A", "B", "I"],
                "public": ["A", "B", "I"],
                "inverses": {"KAB": "KAB"},
                "initial": {
                    "A": ["KAB"],
                    "B": ["KAB"],
                    "I": ["KAB"] if compromised else [],
                },
                "extra_generation": {"1:1": ["Nonce#1"]},
                "timed_generation": {},
                "target_term": "Nonce#1",
            }
            k = self.build(
                name="Independent challenge example",
                ab="1. A -> B : {Nonce}KAB\n2. B -> A : {Nonce}KAB",
                key_policy=json.dumps(p),
                lifetimes="",
                session_vars="Nonce",
            )
            r = MODELS[k]
            self.assertEqual(
                set(r["kp_experiment"]["component_counts"]), {"A", "B", "I"}
            )
            self.assertFalse(r["timed_variant"])
            self.assertEqual(
                solve(
                    {
                        "model": k,
                        "engine": "sstiis",
                        "formula_text": "EF(" + r["predicate"] + ")",
                        "bound": 2,
                    }
                )["status"],
                expected,
            )
            with self.assertRaisesRegex(ValueError, "Observer absent"):
                solve(
                    {
                        "model": k,
                        "engine": "sstiis",
                        "formula_text": f"EF({r['predicate']} & K[S]({r['predicate']}))",
                        "bound": 2,
                    }
                )

    def test_non_vacuity_completion_control(self):
        good = self.build()
        payload = sample()
        p = json.loads(payload["key_policy"])
        p["initial"]["A"] = []
        bad = self.build(key_policy=json.dumps(p))
        for k, expected in [(good, "sat"), (bad, "unsat")]:
            atom = MODELS[k]["kp_experiment"]["completion_atoms"]["1"]
            self.assertEqual(atom, "p4")
            r = solve(
                {
                    "model": k,
                    "engine": "sstiis",
                    "formula_text": "EF(" + atom + ")",
                    "bound": 8,
                    "depth_mode": "within",
                }
            )
            self.assertEqual(r["status"], expected)

    def test_http_and_export(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:

            def post(path, data):
                with urlopen(
                    Request(
                        base + path,
                        data=json.dumps(data).encode(),
                        headers={"Content-Type": "application/json"},
                    ),
                    timeout=60,
                ) as f:
                    return f.status, json.load(f)

            def get(path):
                with urlopen(base + path, timeout=10) as f:
                    return json.load(f)

            status, x = post("/api/import", sample())
            self.assertEqual(status, 201)
            k = x["model"]
            self.created.append(k)
            self.assertEqual(
                get("/api/config")["sstis_models"][k]["import_settings"][
                    "knowledge_mode"
                ],
                "singleton",
            )
            data = get("/api/model-files?model=" + k)["files"]
            self.assertIn("kp_message.obs", data)
            self.assertEqual(data["key_policy.json"], sample()["key_policy"])
            self.assertIn("validated", data["local_audit.json"])
            status, r = post(
                "/api/run",
                {
                    "model": k,
                    "engine": "sstiis",
                    "formula_text": "EF(" + MODELS[k]["predicate"] + ")",
                    "bound": 2,
                },
            )
            self.assertEqual(r["status"], "unsat")
            with self.assertRaises(HTTPError) as e:
                post("/api/import", dict(sample(), key_policy="{}"))
            self.assertEqual(e.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
