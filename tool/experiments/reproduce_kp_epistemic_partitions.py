#!/usr/bin/env python3
"""Differential validation of partition epistemics, including nested formulas.

The independent reference explicitly builds Boolean relation rows and uses
Warshall for C. It deliberately does not use observation partitions or DSU.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, csv, json, platform, statistics, time
from pathlib import Path
from kp_epistemic_partitions import PartitionAnalysis, parse
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration
from reproduce_kp_clock_zones import ROOT, SUITES, MODAL
from reproduce_kp_zone_antichain import query


class MatrixReference:
    def __init__(self, worlds, agents, declared):
        self.worlds = worlds
        self.agents = agents
        self.declared = set(declared)
        self.n = len(worlds)
        self.all = (1 << self.n) - 1
        self.matrices = {}
        self.relations = {}
        self.memo = {}

    def individual(self, a):
        if a not in self.matrices:
            vals = [w["observations"][a] for w in self.worlds]
            self.matrices[a] = [
                sum(1 << j for j, y in enumerate(vals) if x == y) for x in vals
            ]
        return self.matrices[a]

    def relation(self, op, group):
        group = tuple(sorted(group))
        key = op, group
        if key not in self.relations:
            if op == "K":
                r = self.individual(group[0])
            else:
                r = [self.all if op == "D" else 0] * self.n
                for a in group:
                    r = [
                        x & y if op == "D" else x | y
                        for x, y in zip(r, self.individual(a))
                    ]
                if op == "C":
                    for k in range(self.n):
                        b = 1 << k
                        for i in range(self.n):
                            if r[i] & b:
                                r[i] |= r[k]
            self.relations[key] = r
        return self.relations[key]

    def evaluate(self, ast):
        if ast not in self.memo:
            k = ast[0]
            if k == "atom":
                assert ast[1] in self.declared
                r = sum(
                    1 << i for i, w in enumerate(self.worlds) if ast[1] in w["atoms"]
                )
            elif k == "not":
                r = self.all ^ self.evaluate(ast[1])
            elif k == "and":
                r = self.evaluate(ast[1]) & self.evaluate(ast[2])
            elif k == "or":
                r = self.evaluate(ast[1]) | self.evaluate(ast[2])
            elif k == "modal":
                bad = self.all ^ self.evaluate(ast[3])
                r = sum(
                    1 << i
                    for i, row in enumerate(self.relation(ast[1], ast[2]))
                    if not row & bad
                )
            else:
                raise ValueError(k)
            self.memo[ast] = r
        return self.memo[ast]


def compare_matrix(analysis, reference, formula, result):
    ast = parse(formula)
    truth = reference.evaluate(ast)
    expected = [bool(truth & (1 << i)) for i in range(reference.n)]
    assert result["truth_values"] == expected, (formula, "world truth")
    roots = {i for i, v in enumerate(expected) if v and i in analysis.eligible}
    assert result["satisfying_root_count"] == len(roots) and (
        result["status"] == "reachable"
    ) == bool(roots)
    if roots:
        assert result["root_world"] in roots
    for w in result.get("epistemic_counterexamples", []):
        path = w["world_path"]
        assert path[0] == result["root_world"] and path[-1] == w["falsifying_world"]
        # For C, each link is in the union, not the closure.
        rel = reference.relation(
            "E" if w["operator"] == "C" else w["operator"], w["group"]
        )
        assert all(rel[x] & (1 << y) for x, y in zip(path, path[1:]))
        assert not reference.evaluate(w["child_ast"]) & (1 << path[-1])
    return len(expected)


def verify_hashes(m, info):
    assert all(
        getattr(m, a) == info[k]
        for a, k in [
            ("digest", "model_sha256"),
            ("source_digest", "source_sha256"),
            ("obs_digest", "observation_sha256"),
            ("meta_digest", "metadata_sha256"),
        ]
    )


def compare_archived(folder, info, queries, name):
    m = Model(folder)
    verify_hashes(m, info)
    e = LiveClockExploration(m, 20000)
    contexts = {}
    rows = []
    for q in queries:
        f, d = q["formula"], q["depth"]
        if d not in contexts:
            a = PartitionAnalysis(e, d)
            contexts[d] = (a, MatrixReference(a.worlds, m.agents, m.declared))
        a, ref = contexts[d]
        r = a.query(f, include_witness=True)
        expected = {"sat": "reachable", "unsat": "unreachable"}.get(
            q["status"], q["status"]
        )
        assert r["status"] == expected, (name, f, d)
        n = compare_matrix(a, ref, f, r)
        old = query(e, f, d, False)
        assert r["status"] == old["status"]
        if "worlds" in old:
            modal = MODAL.fullmatch(f)
            assert modal
            # Legacy truth vector is of M p (without root atom and negation).
            assert [
                v and (t != bool(modal[2]))
                for v, t in zip(
                    [int(modal[1]) in w["atoms"] for w in old["worlds"]],
                    old["truth_values"],
                )
            ] == r["truth_values"]
            assert old["satisfying_root_count"] == r["satisfying_root_count"]
            assert [w["locations"] for w in old["worlds"]] == [
                w["locations"] for w in a.worlds
            ]
        rows.append(
            dict(
                formula=f,
                depth=d,
                status=r["status"],
                world_values_checked=n,
                root_count=r["satisfying_root_count"],
                root_witness_checked="root_witness" in r,
                epistemic_witnesses=len(r.get("epistemic_counterexamples", [])),
            )
        )
    print(name, len(rows), "queries", flush=True)
    return dict(
        name=name, model_sha256=m.digest, worlds=len(e.representatives), queries=rows
    )


def large_experiments(folder, info, repeats):
    m = Model(folder)
    verify_hashes(m, info)
    e = LiveClockExploration(m, 20000)
    a = PartitionAnalysis(e)
    ref = MatrixReference(a.worlds, m.agents, m.declared)
    weak = folder.name == "large_shape"
    p = m.meta["kp_knowledge"]["properties"]
    a_meta = m.meta["active_delivery"]
    tests = []
    if weak:
        for sid in (1, 2):
            atom = next(
                x["completion_atom"]
                for x in a_meta["binding_paths"]
                if x["bound_value"] == f"Nonce#{sid}" and x["next_step"] == 4
            )
            bind = p[f"B:binding:3:3:Nonce#{sid}"]
            for name, expr, expected in [
                ("B_own", f"~K[B]({bind})", "unreachable"),
                ("A_ignorance", f"~K[A]({bind})", "reachable"),
                ("everyone", f"~E[A,B]({bind})", "reachable"),
                ("distributed", f"~D[A,B]({bind})", "unreachable"),
                ("common", f"~C[A,B]({bind})", "reachable"),
                ("nested_self", f"~K[B](K[B]({bind}))", "unreachable"),
                ("nested_other", f"~K[A](K[B]({bind}))", "reachable"),
                ("nested_distributed", f"~D[A,B](K[B]({bind}))", "unreachable"),
            ]:
                tests.append((f"{name}_{sid}", f"EF({atom} & {expr})", expected))
    else:
        for sid in (1, 2):
            atom = next(
                x["accepted_atom"]
                for x in a_meta["decisions"]
                if x["message"] == f"<KA,Nonce#{sid}>"
            )
            tests.append((f"blocked_{sid}", f"EF({atom})", "unreachable"))
        # Nonvacuous full-model K/E/D/C tests in the protected receiver.
        atom = next(
            x["rejected_atom"]
            for x in a_meta["decisions"]
            if x["message"] == "<KA,Nonce#1>"
        )
        prop = p["A:decision:3:2:reject"]
        for op, group, expected in [
            ("K", "A", "unreachable"),
            ("K", "B", "reachable"),
            ("E", "A,B", "reachable"),
            ("D", "A,B", "unreachable"),
            ("C", "A,B", "reachable"),
        ]:
            tests.append(
                (
                    f"rejection_{op}_{group}",
                    f"EF({atom} & ~{op}[{group}]({prop}))",
                    expected,
                )
            )
    rows = []
    for name, f, expected in tests:
        r = a.query(f, include_worlds=False)
        assert r["status"] == expected, (name, f, r["status"], expected)
        n = compare_matrix(a, ref, f, r)
        rows.append(
            dict(name=name, expected=expected, world_values_checked=n, result=r)
        )
    # Cold relation indexes only; excludes DBM exploration, world extraction and witnesses.
    # The same compound formula is evaluated in both implementations, interleaved.
    f = next(f for _, f, _ in tests if "~C[" in f)
    ast = parse(f)
    timings = []
    from kp_epistemic_partitions import PartitionIndex

    for i in range(repeats):
        for method in (
            ("partition", "matrix") if i % 2 == 0 else ("matrix", "partition")
        ):
            t = time.perf_counter()
            if method == "partition":
                ix = PartitionIndex(a.worlds, m.agents, m.declared)
                v = ix.evaluate(ast)
                values = [j in v for j in range(len(a.worlds))]
            else:
                ix = MatrixReference(a.worlds, m.agents, m.declared)
                v = ix.evaluate(ast)
                values = [bool(v & (1 << j)) for j in range(len(a.worlds))]
            dt = time.perf_counter() - t
            assert values == [
                bool(ref.evaluate(ast) & (1 << j)) for j in range(len(a.worlds))
            ]
            timings.append(dict(repetition=i + 1, method=method, seconds=dt))
    stats = a.index.stats()
    n = len(a.worlds)
    result = dict(
        name=folder.name,
        model_sha256=m.digest,
        worlds=n,
        zones=len(e.nodes),
        queries=rows,
        index_stats=stats,
        benchmark_formula=f,
        timings=timings,
        median_seconds={
            method: statistics.median(
                t["seconds"] for t in timings if t["method"] == method
            )
            for method in ("partition", "matrix")
        },
        per_agent_pair_positions=n * n,
        individual_class_memberships=n * len(m.agents),
    )
    print(
        folder.name,
        len(rows),
        "full queries",
        n,
        "worlds",
        result["median_seconds"],
        flush=True,
    )
    return result


def reproduce(out, repeats):
    out.mkdir(parents=True, exist_ok=False)
    prior = ROOT / "evidence/kp_live_clocks_2026-12-05"
    arch = json.loads((prior / "verified_results.json").read_text())
    assert arch["status"] == "validated"
    folders = {}
    for suite in SUITES:
        base = ROOT / "evidence" / suite
        d = json.loads((base / "verified_results.json").read_text())
        for case in d["models"]:
            folders[suite.split("/")[0] + "/" + case] = base / case
    three = ROOT / "evidence/kp_three_sessions_2026-12-05"
    d = json.loads((three / "verified_results.json").read_text())
    for case in d["models"]:
        folders["three/" + case] = three / case
    scale = json.loads(
        (ROOT / "evidence/kp_benchmark_2026-12-05/scaling/benchmark.json").read_text()
    )
    for q in scale["queries"]:
        folders[q["id"]] = ROOT / q["folder"]
    r = dict(
        status="running",
        environment=dict(
            platform=platform.platform(), python=platform.python_version()
        ),
        historical=[],
        large=[],
    )

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(r, sort_keys=True, indent=2, allow_nan=False) + "\n"
        )

    for info in arch["models"]:
        name = info["name"]
        r["historical"].append(
            compare_archived(folders[name], info, info["queries"], name)
        )
        save()
    for info in arch["large"]:
        folder = prior / info["case"]
        r["historical"].append(
            compare_archived(folder, info["analysis"], info["queries"], info["case"])
        )
        save()
        r["large"].append(large_experiments(folder, info["analysis"], repeats))
        save()
    r["status"] = "validated"
    save()
    with (out / "scaling.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "model",
                "worlds",
                "zones",
                "partition_median_s",
                "matrix_median_s",
                "individual_memberships",
                "per_agent_pair_positions",
            ]
        )
        for x in r["large"]:
            writer.writerow(
                [
                    x["name"],
                    x["worlds"],
                    x["zones"],
                    x["median_seconds"]["partition"],
                    x["median_seconds"]["matrix"],
                    x["individual_class_memberships"],
                    x["per_agent_pair_positions"],
                ]
            )
    return r


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    a = p.parse_args()
    if not 1 <= a.repeats <= 10:
        p.error("Repetitions outside 1..10")
    reproduce(a.output, a.repeats)
