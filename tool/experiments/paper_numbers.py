#!/usr/bin/env python3
"""Recompute the numbers quoted in the AAMAS 2027 demonstration paper.

    make paper-numbers                                    # about seven minutes
    python3 tool/experiments/paper_numbers.py --quick     # under a minute

The script starts the local service on a free port, sends the requests that
the guided demonstration and the Timed Epistemic Lab send, and compares every
answer with the value printed in the paper.  It needs the Python standard
library only and exits with status 1 if a value differs.

--quick leaves out the slow part: the re-evaluation of every synthesised cell
at its rational representative (the 5,848 and 688 agreeing verdicts of
Section 4).  --url uses a service that is already running.

Not covered here: the comparison with the native SMT engine at selected
points (benchmark_native_points.py; it needs `make native` and its outcome
depends on the time limit) and the number of tests (`make test-all`).
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]

# Table 1: property, curated query of the guided page, verdict for the shape
# check and for the nonce check.
TABLE_1 = (
    ("Wrong acceptance", "EF(p36)", "sat", "unsat"),
    ("Normal completion", "EF(p26)", "sat", "sat"),
    ("Raw foreign receipt", "EF(p29)", "sat", "sat"),
    ("Content rejection", "EF(p37)", "unsat", "sat"),
)
KNOWLEDGE_GAP = "EF(E[A,B](p76) & ~C[A,B](p76))"
TIMING = {
    "assignments": {"deadline": {"2:2": "d"}, "max_age": {"2:2": "f"}},
    "box": {"d": 5, "f": 5},
    "queries": {
        "q1": "EF(p34 & p36)",
        "q2": "EF(p36 & ~K[A](p36))",
        "q3": "EF(p20 & p36)",
    },
    "goals": {"target": {"q1": "sat", "q2": "unsat"}},
    "depth_mode": "all",
    "depth": None,
    "trace": True,
    "max_prefixes": 250000,
    "max_cells": 1000,
}
# Lab preset -> cells, and the number of cells meeting 'normal_without_wrong'.
CONCURRENT = {"independent_shape": (799, 0), "independent_nonce": (663, 466)}
SEGMENTS = (
    "segment_shape",
    "segment_nonce",
    "segment_shape_nonce",
    "segment_nonce_shape",
)
AGREEING = {"concurrent": 5848, "segments": 688}


class Report:
    def __init__(self):
        self.failed = 0
        self.rows = 0

    def row(self, where, what, paper, found):
        ok = paper == found
        self.rows += 1
        self.failed += not ok
        print(
            f"{'ok  ' if ok else 'FAIL'} {where:<12} {what:<58} "
            f"paper {paper!s:<8} recomputed {found!s}",
            flush=True,
        )


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_service():
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, str(TOOL / "app.py"), "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/demo", timeout=1).close()
            return process, base
        except (urllib.error.URLError, OSError):
            if process.poll() is not None:
                break
            time.sleep(0.2)
    process.kill()
    sys.exit("The local service did not start.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--quick", action="store_true", help="skip the re-evaluation at representatives"
    )
    parser.add_argument(
        "--url", help="use a running service, for example http://127.0.0.1:8765"
    )
    args = parser.parse_args()
    process, base = (None, args.url.rstrip("/")) if args.url else start_service()

    def call(path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(
            base + path, data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=900) as response:
            return json.load(response)

    report = Report()
    started = time.perf_counter()
    try:
        model = {
            k: call("/api/demo-prepare", {"case": k})["model"]
            for k in ("shape", "nonce", "timing")
        }

        # Section 2, replay and repair.
        r = call(
            "/api/compare",
            {
                "baseline": {"model": model["shape"], "scenario": "honest"},
                "candidate": {"model": model["nonce"], "scenario": "honest"},
                "queries": [q for _, q, _, _ in TABLE_1],
                "depth_mode": "all",
                "depth": None,
                "trace": True,
                "max_zones": 20000,
            },
        )
        report.row(
            "Table 1", "number of compared queries", len(TABLE_1), len(r["rows"])
        )
        for (name, _, shape, nonce), row in zip(TABLE_1, r["rows"]):
            report.row(
                "Table 1",
                name + ", shape check",
                shape.upper(),
                row["baseline"]["status"].upper(),
            )
            report.row(
                "Table 1",
                name + ", nonce check",
                nonce.upper(),
                row["candidate"]["status"].upper(),
            )
        report.row(
            "Section 2",
            "reachable worlds, shape model",
            2430,
            r["models"]["baseline"]["worlds"],
        )
        report.row(
            "Section 2",
            "reachable worlds, nonce model",
            1782,
            r["models"]["candidate"]["worlds"],
        )

        # Section 2, knowledge gap.
        r = call(
            "/api/dbm",
            {
                "model": model["shape"],
                "scenario": "honest",
                "formula_text": KNOWLEDGE_GAP,
                "depth_mode": "all",
                "depth": None,
                "trace": True,
                "max_zones": 20000,
            },
        )
        chain = r["result"]["epistemic_counterexamples"][0]
        report.row("Section 2", "E p and not C p reachable", "SAT", r["status"].upper())
        report.row(
            "Section 2", "symbolic zones", 13757, r["analysis"]["symbolic_nodes"]
        )
        report.row(
            "Section 2",
            "worlds satisfying the expression",
            162,
            r["result"]["satisfying_root_count"],
        )
        report.row(
            "Section 2",
            "reachable observation worlds",
            2430,
            r["result"]["world_count"],
        )
        report.row("Figure 1", "worlds in the chain", 3, len(chain["world_path"]))
        report.row(
            "Figure 1",
            "p fails in the last world",
            True,
            chain["falsifying_world"] == chain["world_path"][-1],
        )

        report.row("Figure 1", "world identifiers", [601, 307, 25], chain["world_path"])
        report.row(
            "Figure 1",
            "observers on consecutive links",
            [["A"], ["B"]],
            chain["equal_observers"],
        )
        report.row(
            "Figure 1",
            "truth values of p",
            [True, True, False],
            [w["child_holds"] for w in chain["worlds"]],
        )
        report.row(
            "Figure 1",
            "A and B binding records for nonce 1",
            [(True, True), (True, False), (False, False)],
            [(76 in w["atoms"], 146 in w["atoms"]) for w in chain["worlds"]],
        )

        # Section 2, timing synthesis.
        request = {"model": model["timing"], "scenario": "honest", **TIMING}
        r = call("/api/affine", request)
        report.row(
            "Section 2",
            "exact cells of the parameter box",
            77,
            r["certificate"]["cell_count"],
        )
        report.row(
            "Section 2",
            "cells meeting both requirements",
            16,
            len(r["goals"]["target"]["meets"]),
        )
        verdicts = [{q["name"]: q["status"] for q in c["queries"]} for c in r["cells"]]
        feasible = [v for v in verdicts if v["q1"] == "sat"]
        report.row(
            "Section 2", "cells permitting both age rejections", 40, len(feasible)
        )
        report.row(
            "Section 2",
            "of these, cells with a knowledge counterexample",
            24,
            sum(v["q2"] == "sat" for v in feasible),
        )
        for limit, expected, counterexample in (
            ("7/5", "SAT", "SAT"),
            ("3/2", "SAT", "UNSAT"),
            ("12/5", "SAT", "UNSAT"),
            ("5/2", "UNSAT", "UNSAT"),
        ):
            point = ["3/2", limit]
            a = call(
                "/api/affine",
                {**request, "point": point, "expected_baseline": r["baseline"]},
            )
            actual = {q["name"]: q["status"] for q in a["result"]["queries"]}
            found = actual["q1"]
            report.row(
                "Section 2",
                f"knowledge counterexample at (3/2, {limit})",
                counterexample,
                actual["q2"].upper(),
            )
            report.row(
                "Section 2",
                f"both age rejections at (d,f) = ({', '.join(point)})",
                expected,
                found.upper(),
            )

        # Section 4, the lab.
        def lab(name):
            preset = call("/api/timed-lab/preset?name=" + urllib.parse.quote(name))
            return preset["source"], preset["synthesis"]

        def query(name, formula):
            return call(
                "/api/timed-lab",
                {
                    "operation": "query",
                    "source": lab(name)[0],
                    "formula": formula,
                    "depth": None,
                },
            )["status"].upper()

        report.row(
            "Section 4",
            "normal completion, shape check",
            "SAT",
            query("independent_shape", "EF(p1)"),
        )
        report.row(
            "Section 4",
            "normal completion, nonce check",
            "SAT",
            query("independent_nonce", "EF(p1)"),
        )
        report.row(
            "Section 4",
            "both foreign completions, shape check",
            "SAT",
            query("independent_shape", "EF(p10 & p11)"),
        )
        report.row(
            "Section 4",
            "both foreign completions, nonce check",
            "UNSAT",
            query("independent_nonce", "EF(p10 & p11)"),
        )
        report.row(
            "Section 4",
            "both foreign values, shape at both segments",
            "SAT",
            query("segment_shape", "EF(p11 & p12)"),
        )
        report.row(
            "Section 4",
            "both foreign values, nonce at both segments",
            "UNSAT",
            query("segment_nonce", "EF(p11 & p12)"),
        )
        report.row(
            "Section 4",
            "normal completion, nonce at both segments",
            "SAT",
            query("segment_nonce", "EF(p1)"),
        )

        def synthesis(name):
            source, config = lab(name)
            result = call(
                "/api/timed-lab",
                {"operation": "synthesis", "source": source, "synthesis": config},
            )
            return source, config, result

        def agreement(source, config, result):
            """Every query of every cell, evaluated again at the cell's representative."""
            order = result["certificate"]["parameter_order"]
            agree = total = 0
            for cell in result["cells"]:
                fresh = call(
                    "/api/timed-lab",
                    {
                        "operation": "point",
                        "source": source,
                        "synthesis": config,
                        "point": dict(zip(order, cell["representative"])),
                    },
                )
                verdicts = {q["name"]: q["status"] for q in fresh["result"]["queries"]}
                for q in cell["queries"]:
                    total += 1
                    agree += verdicts.get(q["name"]) == q["status"]
            return agree, total

        totals = {"concurrent": [0, 0], "segments": [0, 0]}
        for name, (cells, meets) in CONCURRENT.items():
            source, config, result = synthesis(name)
            policy = name.split("_")[1]
            report.row(
                "Section 4",
                f"cells, {policy} check, four parameters",
                cells,
                len(result["cells"]),
            )
            report.row(
                "Section 4",
                f"cells meeting the goal, {policy} check",
                meets,
                sum(
                    c["goals"].get("normal_without_wrong") == "meets"
                    for c in result["cells"]
                ),
            )
            if not args.quick:
                agree, total = agreement(source, config, result)
                totals["concurrent"][0] += agree
                totals["concurrent"][1] += total
        for name in SEGMENTS:
            source, config, result = synthesis(name)
            report.row(
                "Section 4",
                f"cells, {name.replace('_', ' ')}",
                43,
                len(result["cells"]),
            )
            if not args.quick:
                agree, total = agreement(source, config, result)
                totals["segments"][0] += agree
                totals["segments"][1] += total
        if args.quick:
            print(
                "skip Section 4    verdicts at the representatives (5,848 and 688): run without --quick"
            )
        else:
            for label, (agree, total) in totals.items():
                report.row(
                    "Section 4",
                    f"verdicts agreeing at representatives, {label}",
                    AGREEING[label],
                    agree,
                )
                report.row(
                    "Section 4", f"verdicts compared, {label}", AGREEING[label], total
                )
    finally:
        if process:
            process.terminate()
            process.wait()
    print(
        f"\n{report.rows - report.failed} of {report.rows} values agree with the paper "
        f"({time.perf_counter() - started:.0f} s)."
    )
    sys.exit(1 if report.failed else 0)


if __name__ == "__main__":
    main()
