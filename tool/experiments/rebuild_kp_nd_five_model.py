#!/usr/bin/env python3
"""Recompile the checked five-parameter example in a new output directory."""

import _paths  # noqa: F401
import argparse, json, shutil
from pathlib import Path
from project_import import import_project, model_dir
from kp_clock_zones import Model
from kp_affine_synthesis import baseline

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    r = json.loads(
        (ROOT / "examples/kp_nd_synthesis/five_parameter_model.json").read_text()
    )
    models = {}
    key = import_project({**r, "key_policy": json.dumps(r["key_policy"])}, models)[
        "model"
    ]
    folder = model_dir(key)
    try:
        for f in (
            "model.nta",
            "source.nta",
            "model.protoc",
            "source.protoc",
            "kp_message.obs",
            "observer_metadata.json",
            "protocol.ab",
            "interpretations.json",
            "key_policy.json",
            "checked_policy.json",
            "local_audit.json",
            "source_normalization_audit.json",
        ):
            shutil.copyfile(folder / f, a.output / f)
        b = baseline(Model(a.output))
        ref = baseline(
            Model(ROOT / "evidence/kp_nd_synthesis_2026-12-07/five_parameter_model")
        )
        assert b == ref, "Rebuilt baseline differs from archived model"
        print(json.dumps({"status": "validated", "baseline": b}, indent=2))
    finally:
        shutil.rmtree(folder)
