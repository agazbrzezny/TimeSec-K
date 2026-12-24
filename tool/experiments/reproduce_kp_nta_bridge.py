"""Reproduce the NTA bridge cases; UNKNOWN remains a separate outcome."""

import _paths  # noqa: F401
import argparse, json, subprocess
from pathlib import Path
from kp_nta_bridge import compile_source, validate_compilation, compare_native, export
from kp_timed_lab_api import checked_source, preset

CASES = [
    ("0", "segment_shape", "EF(p11 & p12)", 16, 12000),
    ("1", "segment_shape", "EF(p11 & p12)", 14, 12000),
    ("2", "segment_shape", "EF(p1)", 14, 12000),
    ("3", "segment_shape", "EF(p2 & ~K[B](p2))", 6, 12000),
    ("4", "segment_shape", "EF(p2 & K[A](p2))", 6, 12000),
    ("5", "segment_shape", "EF(p2 & K[B](p2))", 6, 12000),
    ("group0", "segment_shape", "EF(~E[A,B](p1))", 2, 3000),
    ("group1", "segment_shape", "EF(~D[A,B](p1))", 2, 3000),
    ("group2", "segment_shape", "EF(~C[A](p1))", 2, 3000),
    ("group_limit0", "segment_shape", "EF(p2 & E[A,B](p2))", 6, 1000),
    ("group_limit1", "segment_shape", "EF(p2 & D[A,B](p2))", 6, 1000),
    ("concurrent0", "independent_shape", "EF(p1)", 2, 6000),
    ("concurrent1", "independent_shape", "EF(~p1)", 2, 6000),
    ("concurrent_extra0", "independent_shape", "EF(p2)", 8, 6000),
    ("concurrent_extra1", "independent_shape", "EF(p10)", 9, 6000),
    ("concurrent_sat0", "independent_shape", "EF(p2)", 9, 6000),
    ("concurrent_sat1", "independent_shape", "EF(p10)", 11, 6000),
    ("nonce0", "segment_nonce", "EF(p11 & p12)", 14, 6000),
    ("nonce1", "segment_nonce", "EF(p1)", 14, 6000),
    ("nonce2", "segment_nonce", "EF(~p1)", 0, 6000),
]
MODELS = (
    "segment_shape",
    "segment_nonce",
    "segment_shape_nonce",
    "segment_nonce_shape",
    "independent_shape",
    "independent_nonce",
    "timing",
    "fresh",
)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--native", action="store_true")
    p.add_argument("--case", action="append", default=[])
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    models = {}
    results = []
    compiled = {}
    for name in MODELS:
        req = preset(name)["source"]
        src = checked_source(req)
        b = compile_source(src)
        compiled[name] = (src, b)
        d = a.output / "models" / name
        export(b, d)
        (d / "source.json").write_text(json.dumps(req, indent=2) + "\n")
        models[name] = validate_compilation(src, b, prefix_oracle=True)
        print(name, models[name]["status"], flush=True)
    (a.output / "validation.json").write_text(json.dumps(models, indent=2) + "\n")
    if a.native:
        for id, name, f, k, timeout in CASES:
            if a.case and id not in a.case:
                continue
            src, b = compiled[name]
            try:
                r = compare_native(
                    src,
                    f,
                    k,
                    compiled=b,
                    timeout_ms=timeout,
                    artifact_dir=a.output / "native" / id,
                )
            except (
                ValueError,
                RuntimeError,
                subprocess.TimeoutExpired,
                OSError,
            ) as exc:
                r = {"status": "unknown", "error": str(exc)}
            results.append(
                {
                    "id": id,
                    "preset": name,
                    "formula": f,
                    "action_cut": k,
                    "timeout_ms": timeout,
                    **r,
                }
            )
            print(id, r["status"], r.get("native_status"), flush=True)
            (a.output / "native_results.json").write_text(
                json.dumps(results, indent=2) + "\n"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
