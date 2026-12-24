#!/usr/bin/env python3
"""Exact finite C checks for an audited three-message core, including full enumeration reports."""

import _paths  # noqa: F401
import argparse, json, concurrent.futures
from pathlib import Path
from app import solve, SAVE

p = argparse.ArgumentParser()
p.add_argument("--output", required=True)
a = p.parse_args()
out = Path(a.output)
out.mkdir(parents=True, exist_ok=True)


def run(case):
    engine, profile = case
    payload = {
        "model": "sstis_full_core_age",
        "engine": engine,
        "formula_text": "EF(p27 & ~C[A,B](p27))",
        "bound": 20,
        "profile": profile,
    }
    r = solve(payload)
    folder = out / (engine + "_" + profile)
    folder.mkdir()
    art = SAVE.get(r.get("artifact"), {})
    for key, v in art.items():
        (folder / (key + (".smt2" if key == "smt" else ".txt"))).write_text(v)
    row = {"payload": payload, "result": r}
    (folder / "result.json").write_text(json.dumps(row, indent=2))
    return row


with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    for x in ex.map(
        run,
        [
            (e, p)
            for e in ("sstis", "sstiis")
            for p in ("core_decision", "core_decoded")
        ],
    ):
        print(
            x["payload"]["engine"],
            x["payload"]["profile"],
            x["result"]["status"],
            x["result"].get("finite_world_classes"),
            x["result"]["elapsed_s"],
            flush=True,
        )
