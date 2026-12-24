#!/usr/bin/env python3
"""Run three historical accepted ambiguity controls or verify new rejection.
Run against a trusted predecessor via runpy and its tool directory on PYTHONPATH.
Never treat old accepted cases as security verdicts.
"""

import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from project_import import import_project, model_dir

ROOT = Path(__file__).resolve().parents[2]


def cases():
    p = json.loads((ROOT / "examples/kp_import/challenge_request.json").read_text())
    return {
        "duplicate_delay_alias": dict(p, delays="1:2;01:4"),
        "duplicate_interpretation_member": dict(
            p,
            interpretations='{"runs":[{"name":"honest","overrides":[{"sid":1,"step":1,"kind":"intruder"}],"overrides":[]}]}',
        ),
        "empty_internal_tuple_item": dict(
            p, ab="1. A -> B: <KAB,Nonce||A>\n2. B -> A: {Nonce}KAB"
        ),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--predecessor", action="store_true")
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    rows = []
    for tag, p in cases().items():
        models = {}
        r = {"case": tag, "request": p}
        try:
            x = import_project(p, models)
            k = x["model"]
            d = model_dir(k)
        except ValueError as exc:
            r.update(status="rejected", error=str(exc))
            assert not models
        else:
            try:
                from kp_finite_knowledge import parse_protoc

                r.update(
                    status="accepted",
                    source_protoc=(d / "source.protoc").read_text(),
                    parsed=[
                        {
                            "session": s.sid,
                            "step": s.step,
                            "delay": s.D,
                            "term": s.L_term.pretty(),
                        }
                        for run in parse_protoc(str(d / "source.protoc"))
                        for s in run.steps
                    ],
                )
            finally:
                shutil.rmtree(d)
        assert r["status"] == ("accepted" if a.predecessor else "rejected"), r
        rows.append(r)
        print(tag, r["status"], r.get("error", ""), flush=True)
    a.output.write_text(
        json.dumps(
            {
                "scope": "Controlled import ambiguity tests; not solver results",
                "status": "validated",
                "predecessor": a.predecessor,
                "cases": rows,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
