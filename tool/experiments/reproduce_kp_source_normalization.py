#!/usr/bin/env python3
"""Re-import every packaged finite AB request and audit normalization.

Run from the new trusted workbench. To compare with the predecessor, run this
script via runpy with that trusted workbench's tool directory on PYTHONPATH
and --baseline-only; compare its JSON with --baseline-json in the new version.
Only direct import requests (not sweep/synthesis requests) are considered.
"""

import _paths  # noqa: F401
import argparse, hashlib, json, shutil
from pathlib import Path
from project_import import import_project, model_dir, load_projects

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    "protocol.ab",
    "interpretations.json",
    "source.protoc",
    "model.protoc",
    "model.nta",
    "source.nta",
    "kp_message.obs",
    "observer_metadata.json",
)


def run(baseline_only=False, start=0, stop=None):
    rows = []
    index = 0
    for f in sorted((ROOT / "examples").rglob("*request.json")):
        p = json.loads(f.read_text())
        if p.get("knowledge_mode") not in (
            "active",
            "singleton",
            "joint",
        ) or not isinstance(p.get("ab"), str):
            continue
        i = index
        index += 1
        if i < start or (stop is not None and i >= stop):
            continue
        if isinstance(p["key_policy"], dict):
            p["key_policy"] = json.dumps(p["key_policy"], indent=2)
        models = {}
        r = import_project(p, models)
        k = r["model"]
        d = model_dir(k)
        try:
            record = r["record"]
            row = {
                "example": f.relative_to(ROOT).as_posix(),
                "mode": p["knowledge_mode"],
                "sessions": record["sessions"],
                "steps": record["steps"],
                "hashes": {
                    x: hashlib.sha256((d / x).read_bytes()).hexdigest() for x in FILES
                },
            }
            if not baseline_only:
                c = json.loads((d / "source_normalization_audit.json").read_text())
                assert c["status"] == "validated"
                assert c["ground_steps"] == record["sessions"] * record["steps"]
                recovered = {}
                load_projects(recovered)
                assert recovered.get(k) == record
                row["certificate"] = c
                row["reload"] = "validated"
            rows.append(row)
            print(
                row["example"], row["mode"], row["sessions"], row["steps"], flush=True
            )
        finally:
            shutil.rmtree(d)
    totals = {
        "direct_import_requests": len(rows),
        "ground_steps": sum(x["sessions"] * x["steps"] for x in rows),
    }
    if not baseline_only:
        for k in (
            "timed_generation_count",
            "extra_generation_count",
            "age_guard_count",
        ):
            totals[k] = sum(x["certificate"][k] for x in rows)
    return {
        "status": "validated",
        "scope": "All packaged direct finite Alice--Bob import requests; not arbitrary interpretations, unbounded attackers, or a proof assistant. Duplicate examples are separate requests.",
        "totals": totals,
        "models": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--baseline-only", action="store_true")
    p.add_argument("--baseline-json", type=Path)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int)
    a = p.parse_args()
    r = run(a.baseline_only, a.start, a.stop)
    if a.baseline_json:
        b = json.loads(a.baseline_json.read_text())
        old = {x["example"]: x["hashes"] for x in b["models"]}
        assert set(old) == {x["example"] for x in r["models"]}
        for x in r["models"]:
            assert x["hashes"] == old[x["example"]], x["example"]
        r["baseline_comparison"] = {
            "status": "validated",
            "requests": len(old),
            "byte_identical_artifact_hashes": len(old) * len(FILES),
            "files_per_request": list(FILES),
        }
    a.output.write_text(json.dumps(r, indent=2, sort_keys=True) + "\n")
    print(json.dumps(r["totals"], indent=2))
    print(r.get("baseline_comparison", ""))


if __name__ == "__main__":
    main()
