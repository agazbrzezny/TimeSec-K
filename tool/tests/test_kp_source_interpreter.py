"""Independent source interpreter: negative controls and exact timing."""

import json, random, shutil, subprocess, sys, unittest
from pathlib import Path
from kp_source_interpreter import source_from_request, feasible, SCALE, atom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from reproduce_kp_source_interpreter import compare, run_request
from project_import import import_project, model_dir
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration

ROOT = Path(__file__).resolve().parents[2]


def request(path):
    return json.loads((ROOT / "examples" / path).read_text())


def reference_feasible(n, cs):
    # Independent lexicographic closure of timestamp inequalities. None means
    # infinity. A path is strict if any edge is strict. No epsilon perturbation.
    a = [[None] * (n + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        a[i][i] = (0, False)

    def add(u, v, b, strict):
        x = (b, not strict)  # strict sorts first
        if a[u][v] is None or x < a[u][v]:
            a[u][v] = x

    # Non-strict zero diagonal: True in the encoding above.
    for i in range(n + 1):
        a[i][i] = (0, True)
    for j in range(1, n + 1):
        add(j, j - 1, 0, True)
    for u, v, b, strict in cs:
        add(u, v, b, strict)
    for k in range(n + 1):
        for i in range(n + 1):
            if a[i][k] is None:
                continue
            for j in range(n + 1):
                if a[k][j] is None:
                    continue
                x = (a[i][k][0] + a[k][j][0], a[i][k][1] and a[k][j][1])
                if a[i][j] is None or x < a[i][j]:
                    a[i][j] = x
    return all(a[i][i] >= (0, True) for i in range(n + 1))


class SourceInterpreter(unittest.TestCase):
    def source(self, name):
        return source_from_request(request(name))

    def test_strict_timestamp_boundary(self):
        # t1 > t0 and t2 > t1, t2-t0 <= 0 impossible.
        self.assertFalse(feasible(2, ((0, 2, 0),)))
        # t2-t0 <= 1 and t2-t0 > 1 impossible, equality itself feasible.
        self.assertFalse(feasible(2, ((0, 2, SCALE), (2, 0, -SCALE - 1))))
        self.assertTrue(feasible(2, ((0, 2, SCALE), (2, 0, -SCALE))))
        t = feasible(2, ((0, 2, SCALE), (2, 0, -SCALE)), True)
        self.assertEqual(t[2], SCALE)
        self.assertGreater(t[1], 0)

    def test_random_strict_constraints(self):
        rng = random.Random(20261206)
        for trial in range(3000):
            n = rng.randrange(1, 13)
            cs = [
                (
                    rng.randrange(n + 1),
                    rng.randrange(n + 1),
                    rng.randrange(-5, 6),
                    rng.choice((False, True)),
                )
                for _ in range(rng.randrange(0, 20))
            ]
            scaled = tuple((u, v, b * SCALE - int(strict)) for u, v, b, strict in cs)
            with self.subTest(trial=trial):
                want = reference_feasible(n, cs)
                self.assertEqual(feasible(n, scaled), want)
                if want:
                    ts = feasible(n, scaled, True)
                    self.assertEqual(ts[0], 0)
                    self.assertTrue(all(x < y for x, y in zip(ts, ts[1:])))
                    self.assertTrue(all(ts[v] - ts[u] <= b for u, v, b in scaled))

    def test_protected_and_disclosed(self):
        for name, expected in [
            ("nested_server_protected", False),
            ("nested_server_disclosed", True),
        ]:
            s = self.source("kp_source_interpreter/" + name + "_request.json")
            g = s.explore()
            i = s.ai["I"]
            self.assertEqual(
                any(atom("Nonce#1") in w.terms[i] for w in g["paths"]), expected
            )
            self.assertTrue(
                any(w.phases == (("ready", 4, -1, ""),) for w in g["paths"])
            )

    def test_zero_deadline_nonvacuity(self):
        s = self.source("kp_deadlines/zero_request.json")
        g = s.explore()
        self.assertFalse(any(w.phases == (("ready", 3, -1, ""),) for w in g["paths"]))
        self.assertTrue(any(w.phases[0][-1] == "timeout" for w in g["paths"]))

    def test_affine_boundary(self):
        for name, expected in [("cross_below", True), ("cross_boundary", False)]:
            s = self.source("kp_source_interpreter/" + name + "_request.json")
            g = s.explore()

            def both(w):
                return all(
                    p[0] == "terminal"
                    and p[3] == "age"
                    and p[2] >= 0
                    and s.term(i, p[1], p[2]) != s.rows[i, p[1]]["term"]
                    for i, p in enumerate(w.phases, 1)
                )

            self.assertEqual(any(map(both, g["paths"])), expected)

    def test_content_before_timing(self):
        s = self.source("kp_timing_observations/both_reports_request.json")
        g = s.explore()
        i = s.ai["A"]
        for w in g["paths"]:
            if w.phases[1][3] == "content":
                self.assertEqual(dict(w.memory[i]).get("2:2"), "reject")
                self.assertNotIn("2:2:deadline", dict(w.memory[i]))
                self.assertNotIn("2:2:received_age", dict(w.memory[i]))
            if w.phases[1][3] == "timeout":
                self.assertEqual(dict(w.memory[i]).get("2:2:deadline"), "fail")
                self.assertNotIn("2:2:received_age", dict(w.memory[i]))

    def test_cap_fails_closed(self):
        s = self.source("kp_active/protected_request.json")
        with self.assertRaisesRegex(ValueError, "prefix cap exceeded"):
            s.explore(1)

    def test_unsupported_binding(self):
        with self.assertRaisesRegex(ValueError, "bindings/relays"):
            self.source("kp_binding/shape_request.json")

    def test_unknown_origin_rejected(self):
        p = request("kp_received_age/age_only_request.json")
        q = p["key_policy"]
        q["extra_generation"] = {}
        with self.assertRaises(ValueError):
            source_from_request(p)

    def test_no_generated_model_or_compiler_required(self):
        # Isolated interpreter process imports the source module only; trap
        # accidental imports of compilation/DBM modules after source parsing.
        cmd = """import sys,json\nfrom kp_source_interpreter import source_from_request\np=json.load(open(sys.argv[1])); s=source_from_request(p); g=s.explore(); assert g['prefixes']>1\nfor m in ('kp_finite_knowledge','kp_clock_zones','kp_live_clocks','project_import','scenario_tools','protoc_to_nta_real_delay'): assert m not in sys.modules,m\n"""
        # The isolated interpreter must start in tool/, where the modules live; ROOT is the repository root.
        subprocess.run(
            [
                sys.executable,
                "-c",
                cmd,
                str(ROOT / "examples/kp_active/protected_request.json"),
            ],
            check=True,
            cwd=Path(__file__).resolve().parents[1],
        )

    def test_differential_negative_control(self):
        p = request("kp_active/protected_request.json")
        s = source_from_request(p)
        g = s.explore()
        p["key_policy"] = json.dumps(p["key_policy"])
        r = import_project(p, {})
        folder = model_dir(r["model"])
        try:
            m = Model(folder)
            ex = LiveClockExploration(m)
            self.assertEqual(compare(s, g, m, ex)["status"], "validated")
            # Mutation of the DBM graph only: removes a reachable edge.
            ex.edges = [e for e in ex.edges if e[0] != 0 or e[1] != ex.edges[0][1]]
            with self.assertRaisesRegex(ValueError, "labelled edges differ"):
                compare(s, g, m, ex)
        finally:
            shutil.rmtree(folder)

    def test_differential_source_witnesses(self):
        r = run_request(request("kp_protocol_designer/custom_request.json"))
        self.assertEqual(r["status"], "validated")
        self.assertEqual(r["nta_source_witnesses"], r["worlds"])
        self.assertGreaterEqual(r["full_trace_audits"], 1)


if __name__ == "__main__":
    unittest.main()
