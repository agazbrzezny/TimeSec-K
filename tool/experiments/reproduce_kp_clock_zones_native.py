#!/usr/bin/env python3
"""Fresh selected native SSTIIS checks against the independent DBM analyser.

Requires the archive binaries built by BUILD_ARCHIVE_EXTENDED.sh and Z3.
Checks source/policy and matching archived model before calling the native tool.
"""

import _paths  # noqa: F401
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from exact_common_finite import exact_check
from trace_audit import replay
from kp_clock_zones import Exploration, Model
from reproduce_kp_clock_zones import ROOT, run_query, REACH, MODAL

CASES = (
    ("kp_deadlines_2026-12-05/reproduction", "zero", "completion"),
    ("kp_deadlines_2026-12-05/reproduction", "single", "completion"),
    (
        "kp_received_age_2026-12-05/reproduction",
        "shape_both",
        "old_age_rejection_while_timely",
    ),
    ("kp_received_age_2026-12-05/reproduction", "nonce_both", "wrong_acceptance"),
    ("kp_multibinding_2026-12-05", "timed_shape", "wrong_binding_completion"),
    ("kp_deadlines_2026-12-05/reproduction", "single", "own_rejection_unknown"),
)
HERE = Path(__file__).resolve().parents[1]
BINARY = HERE / "bmc_archive/bin/smtreach4tiis-K-archive"


def reproduce(out):
    out.mkdir(parents=True, exist_ok=False)
    results = {
        "status": "running",
        "scope": "Fresh native selected exact-depth comparisons, same hashed model; DBM result separately recomputed.",
        "binary_sha256": hashlib.sha256(BINARY.read_bytes()).hexdigest(),
        "queries": [],
    }

    def save():
        (out / "fresh_native_results.json").write_text(
            json.dumps(results, indent=2, allow_nan=False) + "\n"
        )

    for suite, case, test in CASES:
        folder = ROOT / "evidence" / suite
        arch = json.loads((folder / "verified_results.json").read_text())
        q = next(x for x in arch["queries"] if x["case"] == case and x["test"] == test)
        d = folder / case
        m = Model(d)
        e = Exploration(m)
        assert m.digest == arch["models"][case]["model_sha256"]
        expected = run_query(e, q, True)
        status = "sat" if expected["status"] == "reachable" else "unsat"
        print("START", case, test, q["formula"], q["bound"], flush=True)
        row = {
            "case": case,
            "test": test,
            "formula": q["formula"],
            "bound": q["bound"],
            "dbm": status,
            "model_sha256": m.digest,
        }
        if a := REACH.fullmatch(q["formula"]):
            with tempfile.TemporaryDirectory(prefix="kp-dbm-native-") as td:
                p = Path(td)
                (p / "model.nta").write_text(m.text)
                (p / "query.efo").write_text(q["formula"] + "\nend\n")
                (p / "observers.obs").write_text((d / "kp_message.obs").read_text())
                cmd = [
                    str(BINARY),
                    "--only-last",
                    "--k-agent-map",
                    str(p / "observers.obs"),
                    str(p / "model"),
                    str(p / "query"),
                    str(q["bound"]),
                ]
                subprocess.run(
                    cmd, cwd=td, capture_output=True, text=True, timeout=40, check=True
                )
                smt = p / f'model-k{q["bound"]}.smt'
                solver = p / "z3-output.txt"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(HERE / "solver_worker.py"),
                        str(smt),
                        str(solver),
                        "--witness",
                    ],
                    cwd=td,
                    capture_output=True,
                    text=True,
                    timeout=42,
                    check=True,
                )
                v = json.loads(proc.stdout.strip().splitlines()[-1])
                row.update(
                    native=v["status"],
                    smt_sha256=hashlib.sha256(smt.read_bytes()).hexdigest(),
                )
                if v["status"] == "sat":
                    row["native_witness_audit"] = replay(
                        m.text, v["root_witness"], "sstiis", int(a[1]), m.meta
                    )
                    row["native_witness"] = v["root_witness"]
        elif a := MODAL.fullmatch(q["formula"]):
            v = exact_check(
                d / "model.nta",
                (d / "kp_message.obs").read_text(),
                "sstiis",
                q["bound"],
                negated=bool(a[2]),
                proposition=int(a[5]),
                root_depth=q["bound"],
                operator=a[3],
                members=tuple(a[4].split(",")),
                root_proposition=int(a[1]),
                allow_bound24=True,
            )
            row.update(
                native=v["status"],
                native_world_count=v["world_count"],
                native_relation_check=v["independent_relation_check"],
            )
        else:
            raise ValueError("Unsupported formula")
        results["queries"].append(row)
        save()
        print("DONE", case, test, row["native"], flush=True)
        if row["native"] != status or row["native"] != q["status"]:
            raise AssertionError("Fresh native result mismatch")
    results["status"] = "validated"
    save()
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(
        "Matched", len(reproduce(a.output.resolve())["queries"]), "fresh native queries"
    )
