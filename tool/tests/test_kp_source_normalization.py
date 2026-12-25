"""Independent first-stage certificate, mutation and source-language tests."""

import copy, hashlib, json, random, shutil, threading, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from kp_source_normalization import (
    parse_message,
    instantiate,
    render,
    audit,
    term_from_downstream,
)
from project_import import import_project, model_dir, load_projects, PROJECTS
from kp_finite_knowledge import verify_compiled
from protoc_to_nta_real_delay import parse_L
from sstis_library.converters.ab_to_protoc_verified_candidate import (
    ab_msg_to_internal,
    instantiate_vars_in_msg,
)

ROOT = Path(__file__).resolve().parents[2]


def sample():
    return json.loads((ROOT / "examples/kp_import/challenge_request.json").read_text())


def timed_sample():
    p = sample()
    p.update(
        name="Nested timed reference",
        sessions=2,
        ab="1. A -> B: A, {Ta, {Nonce}KAB}KAB\n2. B -> A: {Ta, Nonce}KAB\n3. A -> B: {Nonce, Ta}KAB.\n",
        lifetimes="Ta:4",
        delays="1:1;2:2",
    )
    policy = json.loads(p["key_policy"])
    policy["extra_generation"] = {"1:1": ["Nonce#1"], "2:1": ["Nonce#2"]}
    policy["timed_generation"] = {"1:1": ["Ta#1"], "2:1": ["Ta#2"]}
    p["key_policy"] = json.dumps(policy)
    return p


class SourceNormalization(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for k in self.created:
            shutil.rmtree(model_dir(k), ignore_errors=True)

    def build(self, p=None, models=None):
        r = import_project(p or sample(), {} if models is None else models)
        self.created.append(r["model"])
        return model_dir(r["model"]), r["record"]

    def test_nested_grammar(self):
        t = parse_message("A, {Ta, {Nonce}KAB}KAB.", 2)
        self.assertEqual(render(t), "A|<KAB,Ta|<KAB,Nonce>>")
        self.assertEqual(t, parse_message(render(t), 2, internal=True))
        self.assertEqual(
            render(instantiate(t, 2, {"Ta", "Nonce"}, 2)), "A|<KAB,Ta#2|<KAB,Nonce#2>>"
        )

    def test_ground_references_and_key_direction(self):
        t = parse_message("<K-,Nonce#1|Nonce>|K", 3)
        self.assertEqual(
            render(instantiate(t, 3, {"K", "Nonce"}, 3)), "<K#3-,Nonce#1|Nonce#3>|K#3"
        )

    def test_reject_malformed_messages(self):
        for s in (
            "<K,Nonce||A>",
            "<K,>",
            "<K,,Nonce>",
            "<K,Nonce#0>",
            "<K,Nonce#01>",
            "<K,Nonce#3>",
            "<K,Nonce@1>",
            "<K,Nonce;A>",
            "{Nonce}K..",
            "A,",
            "<K,Nonce,,A>",
            "<<K,A>,Nonce>",
        ):
            with self.subTest(s=s), self.assertRaises(ValueError):
                parse_message(s, 2)

    def test_timed_nested_import(self):
        d, r = self.build(timed_sample())
        cert = json.loads((d / "source_normalization_audit.json").read_text())
        self.assertEqual(cert["ground_steps"], 6)
        self.assertEqual(cert["timed_generation_count"], 2)
        self.assertEqual(cert["extra_generation_count"], 2)
        self.assertEqual(cert["age_guard_count"], 4)
        self.assertEqual(cert["rows"][0]["term"], "A|<KAB,Ta#1|<KAB,Nonce#1>>")
        self.assertEqual(cert["rows"][1]["uses"], [["Ta#1", 4]])
        self.assertEqual(cert["rows"][1]["delay"], 2)
        self.assertEqual(cert["rows"][4]["uses"], [["Ta#2", 4]])
        verify_compiled(d, r)
        loaded = {}
        load_projects(loaded)
        self.assertEqual(loaded[r["id"]], r)

    def test_duplicate_and_ambiguous_source_not_published(self):
        before = set(PROJECTS.iterdir()) if PROJECTS.exists() else set()
        catalog = {}
        p = sample()
        cases = [
            dict(p, delays="1:2;01:4"),
            dict(p, delays="01:4"),
            dict(p, session_vars="Nonce;Nonce"),
            dict(
                p,
                session_vars="A;Nonce",
                ab="1. A -> B: A,{Nonce}KAB\n2. B -> A: {Nonce}KAB",
            ),
            dict(p, ab="1. A -> B: <KAB,Nonce||A>\n2. B -> A: {Nonce}KAB"),
            dict(
                p,
                interpretations='{"runs":[{"name":"honest","overrides":[{"sid":1,"step":1,"kind":"intruder"}],"overrides":[]}]}',
            ),
        ]
        q = copy.deepcopy(p)
        q.update(
            sessions=2,
            session_vars="",
            ab="1. A -> B: {Nonce#2}KAB\n2. B -> A: {Nonce#2}KAB",
        )
        pol = json.loads(q["key_policy"])
        pol["extra_generation"] = {"1:1": ["Nonce#2"]}
        pol["target_term"] = "Nonce#2"
        q["key_policy"] = json.dumps(pol)
        cases.append(q)
        q = timed_sample()
        q["ab"] = q["ab"].replace("Ta,", "Ta#1,", 1)
        cases.append(q)
        for i, q in enumerate(cases):
            with self.subTest(i=i), self.assertRaises(ValueError):
                import_project(q, catalog)
        self.assertEqual(catalog, {})
        self.assertEqual(
            set(PROJECTS.iterdir()) if PROJECTS.exists() else set(), before
        )

    def test_mutated_normalized_text(self):
        d, r = self.build(timed_sample())
        src = d / "source.protoc"
        old = src.read_text()
        s = r["import_settings"]
        p = s["key_policy"]
        mutations = [
            ("D=1;kind=honest", "D=2;kind=honest"),
            ("G=Ta#1;", "G=Ta#2;"),
            ("c - c[Ta#1] <= 4", "c - c[Ta#1] <= 5"),
            ("c - c[Ta#1] <= 4", "c - c[Ta#1] < 4"),
            ("c - c[Ta#1] <= 4", "c - c[Ta#1] <= 4, reset c[Ta#2]"),
            ("L:A|<KAB,Ta#1|<KAB,Nonce#1>>", "L:A|<KAB,Ta#1|Nonce#1>"),
            ("sid=1;step=1;", "sid=01;step=1;"),
            ("// run r2  # honest [sid=2]", "// run r2  # honest [sid=1]"),
            ("A,B;L:A|<KAB,Ta|<KAB,Nonce>>", "B,A;L:A|<KAB,Ta|<KAB,Nonce>>"),
        ]
        for x, y in mutations:
            self.assertIn(x, old)
            with self.subTest(x=x, y=y):
                src.write_text(old.replace(x, y, 1))
                with self.assertRaises(ValueError):
                    audit(d, s, p)
        src.write_text(old + "unparsed metadata\n")
        with self.assertRaises(ValueError):
            audit(d, s, p)
        src.write_text(old)
        self.assertEqual(audit(d, s, p)["status"], "validated")

    def test_forged_certificate_even_with_updated_manifest_hash(self):
        d, r = self.build()
        cert = d / "source_normalization_audit.json"
        c = json.loads(cert.read_text())
        c["rows"][0]["term"] = "A"
        cert.write_text(json.dumps(c))
        h = hashlib.sha256(cert.read_bytes()).hexdigest()
        r["policy_artifact_sha256"][cert.name] = h
        r["source_normalization"]["sha256"] = h
        with self.assertRaisesRegex(ValueError, "does not reproduce"):
            verify_compiled(d, r)

    def test_raw_policy_changed_even_with_updated_manifest_hash(self):
        d, r = self.build()
        f = d / "key_policy.json"
        p = json.loads(f.read_text())
        p["initial"]["I"] = ["KAB"]
        f.write_text(json.dumps(p))
        r["policy_artifact_sha256"][f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError, "raw and checked key policies disagree"
        ):
            verify_compiled(d, r)

    def test_compiler_input_not_replaced(self):
        d, r = self.build()
        f = d / "model.protoc"
        f.write_text(f.read_text().replace("L:<KAB,Nonce#1>;", "L:<KAB,A>;"))
        r["kp_experiment"]["model_protoc_sha256"] = hashlib.sha256(
            f.read_bytes()
        ).hexdigest()
        with self.assertRaisesRegex(ValueError, "compiled input changed"):
            verify_compiled(d, r)

    def test_random_structural_substitution(self):
        rng = random.Random(20261206)
        atoms = ["A", "B", "Nonce", "Key", "Key-", "Nonce#1", "Key#2-", "NonceX"]
        keys = ["Key", "Key-", "Key#2-", "KAB"]

        def make(depth):
            if depth == 0 or rng.random() < 0.45:
                return ("a", rng.choice(atoms))
            return ("e", rng.choice(keys), seq(depth - 1))

        def seq(depth):
            xs = tuple(make(depth) for _ in range(rng.randint(1, 3)))
            return xs[0] if len(xs) == 1 else ("c", xs)

        def ab(t):
            if t[0] == "a":
                return t[1]
            if t[0] == "e":
                return "{" + ab(t[2]) + "}" + t[1]
            return ", ".join(ab(x) for x in t[1])

        count = 0
        for _ in range(500):
            t = seq(3)
            s = ab(t)
            self.assertEqual(parse_message(s, 3), t)
            for i in (1, 2, 3):
                old = instantiate_vars_in_msg(
                    ab_msg_to_internal(s), i, ["Nonce", "Key"]
                )
                self.assertEqual(
                    term_from_downstream(parse_L(old)),
                    instantiate(t, i, {"Nonce", "Key"}, 3),
                )
                count += 1
        self.assertEqual(count, 1500)

    def test_http_export_and_rejection(self):
        from app import Handler
        from sstis_engine import MODELS

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"

        def post(data):
            with urlopen(
                Request(
                    base + "/api/import",
                    data=json.dumps(data).encode(),
                    headers={"Content-Type": "application/json"},
                ),
                timeout=30,
            ) as f:
                return f.status, json.load(f)

        k = None
        try:
            status, r = post(sample())
            self.assertEqual(status, 201)
            k = r["model"]
            self.created.append(k)
            with urlopen(base + "/api/model-files?model=" + k, timeout=10) as f:
                files = json.load(f)["files"]
            self.assertEqual(
                json.loads(files["source_normalization_audit.json"])["status"],
                "validated",
            )
            with urlopen(base + "/api/config", timeout=10) as f:
                config = json.load(f)
            self.assertEqual(
                config["sstis_models"][k]["source_normalization"]["status"], "validated"
            )
            with self.assertRaises(HTTPError) as e:
                post(dict(sample(), delays="1:2;01:4"))
            self.assertEqual(e.exception.code, 400)
        finally:
            if k:
                MODELS.pop(k, None)
            server.shutdown()
            server.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
