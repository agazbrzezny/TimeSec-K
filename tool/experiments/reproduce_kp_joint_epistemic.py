#!/usr/bin/env python3
"""Reproduce the six exact finite epistemic queries on the joint two-session model."""

import _paths  # noqa: F401
from sstis_engine import solve_sstis, MODELS
from threading import Lock
import argparse, json, concurrent.futures
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    a = p.parse_args()
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=False)
    m = "sstis_kp_two_honest_joint"
    e = MODELS[m]
    root = int(e["predicate"][1:])
    target = int(e["kp_experiment"]["properties"]["I:<KB,Ta#1|A>"][1:])
    cases = [
        ("know_i", "I", "sat"),
        ("not_know_i", "I", "unsat"),
        ("everyone", "ABI", "unsat"),
        ("distributed", "ABI", "sat"),
        ("not_common", "ABI", "sat"),
        ("common", "ABI", "unsat"),
    ]

    def run(x):
        f, g, expected = x
        artifacts = {}
        r = solve_sstis(
            dict(
                model=m,
                engine="sstis",
                profile="kp_message",
                formula=f,
                group=g,
                bound=2,
                root_atom=root,
                target_atom=target,
                analysis_method="finite",
            ),
            artifacts,
            Lock(),
        )
        print(f, r["status"], r.get("finite_world_classes"), flush=True)
        for token, entry in artifacts.items():
            folder = out / f
            folder.mkdir(exist_ok=True)
            for name, content in entry.items():
                if isinstance(content, str):
                    (folder / (name + ".txt")).write_text(content)
        return dict(query=f, group=g, expected=expected, result=r)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(run, cases))
    (out / "results.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
    )
    if any(r["result"]["status"] != r["expected"] for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
