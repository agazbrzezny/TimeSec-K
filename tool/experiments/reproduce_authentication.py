#!/usr/bin/env python3
"""Reproduce the audited core event correspondence experiments."""

import _paths  # noqa: F401
import argparse, concurrent.futures, json
from pathlib import Path
from app import solve, SAVE
from authentication import PROPERTIES

p = argparse.ArgumentParser()
p.add_argument("--output", required=True)
p.add_argument("--within", action="store_true")
args = p.parse_args()
out = Path(args.output)
out.mkdir(parents=True, exist_ok=True)
if (out / "results.jsonl").exists():
    raise SystemExit("Choose a new directory")
cases = []
for engine in ("sstis", "sstiis"):
    for policy in ("age", "b_binding", "both_binding"):
        for name in PROPERTIES:
            if args.within and (policy, name) not in [
                ("age", "bad_payload_injective_A"),
                ("both_binding", "bad_agreement_A"),
                ("b_binding", "bad_agreement_B"),
            ]:
                continue
            expected = (
                "sat"
                if (
                    name.startswith("complete_")
                    or name
                    in ("bad_agreement_A", "bad_injective_A", "bad_payload_injective_A")
                    and policy != "both_binding"
                    or name in ("bad_agreement_B", "bad_injective_B")
                    and policy == "age"
                )
                else "unsat"
            )
            cases.append((engine, policy, name, expected))


def run(case):
    i, (engine, policy, name, expected) = case
    payload = {
        "model": "sstis_full_core_" + policy,
        "engine": engine,
        "formula_text": f"EF({name})",
        "profile": "core_decision",
        "bound": 24,
        "depth_mode": "within" if args.within else "exact",
        "trace": True,
    }
    try:
        r = solve(payload)
        folder = out / f"{i:02d}_{engine}_{policy}_{name}"
        folder.mkdir()
        art = SAVE[r["artifact"]]
        for k in ("smt", "solver", "formula", "observers"):
            (folder / (k + (".smt2" if k == "smt" else ".txt"))).write_text(art[k])
        return {
            "payload": payload,
            "expected": expected,
            "result": r,
            "artifacts": folder.name,
        }
    except Exception as e:
        return {"payload": payload, "expected": expected, "error": str(e)}


with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    for row in ex.map(run, enumerate(cases, 1)):
        r = row.get("result", {})
        print(
            row["payload"]["engine"],
            row["payload"]["model"],
            row["payload"]["formula_text"],
            r.get("status"),
            r.get("checked_depth"),
            (r.get("witness_audit") or {}).get("status"),
            row.get("error", ""),
            flush=True,
        )
        with (out / "results.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")
rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]
print(
    "Total",
    len(rows),
    "expected",
    sum(x.get("result", {}).get("status") == x["expected"] for x in rows),
    "validated SAT paths",
    sum(
        (x.get("result", {}).get("witness_audit") or {}).get("status") == "validated"
        for x in rows
    ),
    flush=True,
)
