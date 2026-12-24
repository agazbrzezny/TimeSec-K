#!/usr/bin/env python3
"""Run controlled SP2SP core reachability and modal experiments; retain actual statuses."""

import _paths  # noqa: F401
import argparse, json, concurrent.futures
from pathlib import Path
from app import solve, SAVE

p = argparse.ArgumentParser()
p.add_argument("--output", default="evidence/full_core_reproduction")
p.add_argument("--modal", action="store_true")
p.add_argument("--bound", type=int, default=20)
args = p.parse_args()
out = Path(args.output)
out.mkdir(parents=True, exist_ok=True)
if (out / "results.jsonl").exists():
    raise SystemExit("Choose a new output directory")
cases = []
for engine in ("sstis", "sstiis"):
    if args.modal:
        for profile in ("core_decision", "core_decoded"):
            for f, expected in [
                (
                    "EF(p27 & ~K[A](p27))",
                    "sat" if profile == "core_decision" else "unsat",
                ),
                ("EF(p32 & ~K[A](p32))", "sat"),
            ]:
                cases.append((engine, "age", profile, f, expected))
        cases.append((engine, "age", "core_decoded", "EF(p32 & ~K[B](p32))", "unsat"))
    else:
        for policy in ("age", "b_binding", "both_binding"):
            for prop, expected in [
                ("p32", "sat"),
                ("p33", "sat" if policy == "age" else "unsat"),
                ("p28", "unsat" if policy == "both_binding" else "sat"),
                ("p35", "sat" if policy == "b_binding" else "unsat"),
                ("p30", "sat" if policy == "both_binding" else "unsat"),
            ]:
                cases.append((engine, policy, "core_decision", f"EF({prop})", expected))


def go(item):
    i, (engine, policy, profile, f, expect) = item
    payload = {
        "model": "sstis_full_core_" + policy,
        "engine": engine,
        "formula_text": f,
        "profile": profile,
        "bound": args.bound,
        "trace": not args.modal,
    }
    try:
        r = solve(payload)
        folder = out / f"{i+1:02d}_{engine}_{policy}_{profile}"
        folder.mkdir(exist_ok=True)
        art = SAVE[r["artifact"]]
        for key in ("smt", "solver", "formula", "observers"):
            (folder / (key + (".smt2" if key == "smt" else ".txt"))).write_text(
                art[key]
            )
        return {
            "payload": payload,
            "expected": expect,
            "result": r,
            "artifacts": folder.name,
        }
    except Exception as e:
        return {"payload": payload, "expected": expect, "error": str(e)}


with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    for r in ex.map(go, enumerate(cases)):
        z = r.get("result", {})
        print(
            r["payload"]["engine"],
            r["payload"]["model"],
            r["payload"]["profile"],
            r["payload"]["formula_text"],
            z.get("status"),
            (z.get("witness_audit") or {}).get("status"),
            r.get("error", ""),
            flush=True,
        )
        with (out / "results.jsonl").open("a") as f:
            f.write(json.dumps(r) + "\n")
rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]
print(
    "Summary",
    len(rows),
    "expected",
    sum(x.get("result", {}).get("status") == x["expected"] for x in rows),
    "unknown",
    sum(x.get("result", {}).get("status") == "unknown" for x in rows),
    "validated SAT paths",
    sum(
        (x.get("result", {}).get("witness_audit") or {}).get("status") == "validated"
        for x in rows
    ),
    flush=True,
)
if any(
    x.get("result", {}).get("status") not in (x["expected"], "unknown") for x in rows
):
    raise SystemExit(1)
