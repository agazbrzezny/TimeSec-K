#!/usr/bin/env python3
"""Controlled chain-length experiment: two sessions, 4/5/6 messages each.

Freshly compile each policy via the public project importer, hold both
limits at 5 and check propagation of the old nonce at the exact cut.
The expected SAT is the test hypothesis, not an archived native verdict.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, csv, json, shutil
from pathlib import Path
from benchmark_kp_clock_zones import (
    ROOT,
    ENGINES,
    environment,
    manifest,
    run_trial,
    sha,
    summarize,
)


def prepare(out):
    from project_import import import_project, model_dir

    queries = []
    for steps in (4, 5, 6):
        req = json.loads(
            (ROOT / "examples/kp_multibinding/timed_shape_request.json").read_text()
        )
        req["name"] = f"Controlled chain length {steps}"
        policy = req["key_policy"]
        policy["binding_relays"] = [f"2:{n}" for n in range(3, steps)]
        for n in range(5, steps + 1):
            req["ab"] += f"\n{n}. " + (
                "A -> B : {Nonce}KB" if n % 2 else "B -> A : {Nonce}KA"
            )
        req["key_policy"] = json.dumps(policy, indent=2)
        models = {}
        key = import_project(req, models)["model"]
        d = model_dir(key)
        try:
            folder = out / f"messages_{steps}"
            folder.mkdir()
            for f in (
                "model.nta",
                "model.protoc",
                "kp_message.obs",
                "observer_metadata.json",
                "protocol.ab",
                "key_policy.json",
                "checked_policy.json",
                "local_audit.json",
            ):
                shutil.copyfile(d / f, folder / f)
            m = json.loads((folder / "observer_metadata.json").read_text())
            paths = [x for x in m["active_delivery"]["binding_paths"] if not x["match"]]
            final = max(paths, key=lambda v: v["next_step"])
            assert final["next_step"] == steps and final["bound_value"] == "Nonce#1"
            (folder / "request.json").write_text(
                json.dumps({**req, "key_policy": policy}, indent=2) + "\n"
            )
            # Four actions in session 1 to acquire the old response, then
            # 2*steps actions and one explicit ACCEPT in session 2.
            k = 2 * (4 + 2 * steps + 1)
            queries.append(
                {
                    "id": f"chain/{steps}/wrong_completion",
                    "folder": str(folder.relative_to(ROOT)),
                    "formula": f'EF({final["completion_atom"]})',
                    "bound": k,
                    "expected": "sat",
                    "kind": "reach",
                    "hashes": manifest(folder),
                    "steps_per_session": steps,
                    "sessions": 2,
                    "relay_bindings": len(policy["binding_relays"]),
                }
            )
        finally:
            shutil.rmtree(d)
    return queries


def reproduce(out, repeats, timeout):
    if not out.is_relative_to(ROOT):
        raise ValueError(
            "Output must be inside Workbench for relative input identifiers"
        )
    out.mkdir(parents=True, exist_ok=False)
    queries = prepare(out)
    result = {
        "status": "running",
        "profile": "chain_length",
        "repeats": repeats,
        "trial_timeout_s": timeout,
        "environment": environment(),
        "scaling_script_sha256": sha(__file__),
        "scope": "Two sessions, same weak shape receiver with deadline=age=5; messages per session 4,5,6. Exact cut grows with chain; SAT expected, not assumed. Cold sequential workers; no concrete witness extraction in timed trials.",
        "queries": queries,
        "trials": [],
    }

    def save():
        rows, pairs = summarize(queries, result["trials"], repeats)
        result.update(summary=rows, paired=pairs)
        for p in pairs:
            q = next(q for q in queries if q["id"] == p["id"])
            p["steps_per_session"] = q["steps_per_session"]
            d = next(
                t["detail"]
                for t in result["trials"]
                if t["query_id"] == q["id"]
                and t["engine"] == "dbm"
                and t["status"] == "sat"
            )
            p.update(
                zones=d["zones"], locations=d["locations"], clock_count=d["clock_count"]
            )
        (out / "benchmark.json").write_text(
            json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
        if pairs:
            with (out / "paired.csv").open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(pairs[0]))
                w.writeheader()
                w.writerows(pairs)

    save()
    for i, q in enumerate(queries):
        for r in range(repeats):
            for e in ENGINES if (i + r) % 2 == 0 else ENGINES[::-1]:
                t = run_trial(q, e, r + 1, timeout)
                result["trials"].append(t)
                save()
                print(q["id"], r + 1, e, t["status"], f'{t["wall_s"]:.3f}s', flush=True)
    result["status"] = "completed"
    save()
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--timeout", type=float, default=45)
    a = p.parse_args()
    if not 1 <= a.repeats <= 20 or not 1 <= a.timeout <= 180:
        p.error("Invalid repetition count or timeout")
    r = reproduce(a.output.resolve(), a.repeats, a.timeout)
    print("Complete matched pairs:", len(r["paired"]), "/", len(r["queries"]))
