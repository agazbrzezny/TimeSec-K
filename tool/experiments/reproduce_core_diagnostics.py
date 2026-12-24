#!/usr/bin/env python3
"""Reproduce prefix-union checks and native fixed-depth pairs, preserving artifacts."""

import _paths  # noqa: F401
import argparse, json, concurrent.futures
from pathlib import Path
from app import solve, SAVE
from sstis_engine import model_dir
from mixed_pair import pairs

p = argparse.ArgumentParser()
p.add_argument("--output", default="evidence/core_diagnostics")
a = p.parse_args()
out = Path(a.output)
out.mkdir(parents=True, exist_ok=True)
if (out / "results.jsonl").exists():
    raise SystemExit("Choose a new directory")
cases = [
    (e, m, profile)
    for e in ("sstis", "sstiis")
    for m, profile in [
        ("sweep_sat", "core_decision"),
        ("sweep_unsat", "core_decision"),
        ("pair", "core_decision"),
        ("pair", "core_decoded"),
    ]
]


def run(item):
    i, (engine, mode, profile) = item
    d = out / f"{i+1:02d}_{engine}_{mode}_{profile}"
    d.mkdir(exist_ok=True)
    try:
        if mode == "pair":
            folder = model_dir("sstis_full_core_age")
            detail = {
                "three_message_core": True,
                "decision_component": 3,
                "properties": {
                    "matched_accept_atom": "p27",
                    "mismatched_accept_atom": "p28",
                },
            }
            r, smt, raw = pairs(
                folder / "model.nta",
                (folder / (profile + ".obs")).read_text(),
                engine,
                20,
                detail,
            )
            (d / "pair.smt2").write_text(smt)
            (d / "solver.txt").write_text(raw)
            expected = "sat" if profile == "core_decision" else "unsat"
        else:
            payload = {
                "model": "sstis_full_core_both_binding",
                "engine": engine,
                "formula_text": "EF(p30)" if mode == "sweep_sat" else "EF(p33)",
                "profile": profile,
                "bound": 24,
                "depth_mode": "within",
                "trace": True,
            }
            r = solve(payload)
            art = SAVE[r["artifact"]]
            (d / "cuts.smt2").write_text(art["smt"])
            (d / "solver.json").write_text(art["solver"])
            expected = "sat" if mode == "sweep_sat" else "unsat"
        return {
            "engine": engine,
            "mode": mode,
            "profile": profile,
            "expected": expected,
            "result": r,
            "artifacts": d.name,
        }
    except Exception as e:
        return {"engine": engine, "mode": mode, "profile": profile, "error": str(e)}


with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    for r in ex.map(run, enumerate(cases)):
        z = r.get("result", {})
        print(
            r["engine"],
            r["mode"],
            r["profile"],
            z.get("status"),
            z.get("checked_depth"),
            z.get("witness_status"),
            r.get("error", ""),
            flush=True,
        )
        with (out / "results.jsonl").open("a") as f:
            f.write(json.dumps(r) + "\n")
