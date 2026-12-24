"""Reproducible, selected-point experiments (not native region synthesis)."""

import _paths  # noqa: F401
import argparse, json
from pathlib import Path
from kp_timed_lab_api import preset
from kp_source_nd import synthesize
from kp_native_point import check_point

CASES = [
    (
        "segment_shape",
        6,
        {"accepted": "EF(p4)", "foreign": "EF(p2)", "uncertain": "EF(p2 & ~K[B](p2))"},
        [
            ("interior", {"d1": "3/2", "d2": "7/3", "f": "5/4"}, "accepted"),
            ("zero_deadline", {"d1": 0, "d2": 2, "f": "1/2"}, "accepted"),
            ("zero_age", {"d1": 2, "d2": 3, "f": 0}, "accepted"),
            ("equal_positive", {"d1": "2/3", "d2": 2, "f": "2/3"}, "foreign"),
            ("epistemic", {"d1": "3/2", "d2": "7/3", "f": "5/4"}, "uncertain"),
        ],
    ),
    (
        "independent_shape",
        6,
        {"accepted": "EF(p4)", "foreign": "EF(p2)", "uncertain": "EF(p2 & ~K[B](p2))"},
        [
            (
                "interior",
                {"d1": "3/2", "d2": "7/3", "f1": "5/4", "f2": "7/5"},
                "accepted",
            ),
            ("zero_deadline", {"d1": 0, "d2": 2, "f1": "1/2", "f2": 1}, "accepted"),
            ("zero_age", {"d1": 2, "d2": 3, "f1": 0, "f2": 2}, "accepted"),
            ("equal_positive", {"d1": "2/3", "d2": 2, "f1": "2/3", "f2": 1}, "foreign"),
            (
                "epistemic",
                {"d1": "3/2", "d2": "7/3", "f1": "5/4", "f2": "7/5"},
                "uncertain",
            ),
        ],
    ),
    (
        "five",
        5,
        {"first": "EF(p4)", "known": "EF(p4 & K[A](p4))"},
        [
            (
                "interior",
                {"d1": "1/2", "d2": "1/3", "d3": 1, "f1": "3/4", "f2": "1/5"},
                "first",
            ),
            (
                "zero_deadline",
                {"d1": 0, "d2": "1/3", "d3": 1, "f1": "3/4", "f2": "1/5"},
                "first",
            ),
            (
                "zero_age",
                {"d1": "1/2", "d2": "1/3", "d3": 1, "f1": 0, "f2": "1/5"},
                "first",
            ),
            (
                "equal_positive",
                {"d1": "2/3", "d2": 1, "d3": 1, "f1": "2/3", "f2": 1},
                "first",
            ),
            (
                "epistemic",
                {"d1": "1/2", "d2": "1/3", "d3": 1, "f1": "3/4", "f2": "1/5"},
                "known",
            ),
        ],
    ),
]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", choices=[c[0] for c in CASES], required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--timeout-ms", type=int, default=2000)
    p.add_argument(
        "--case",
        choices=(
            "interior",
            "zero_deadline",
            "zero_age",
            "equal_positive",
            "epistemic",
        ),
    )
    a = p.parse_args()
    d = a.output
    d.mkdir(parents=True, exist_ok=True)
    model, cut, queries, tests = next(x for x in CASES if x[0] == a.model)
    p = preset(model)
    q = {
        **p["synthesis"],
        "depth_mode": "exact",
        "depth": cut,
        "queries": queries,
        "goals": {name: {name: "sat"} for name in queries},
        "trace": False,
    }
    r = synthesize(p["source"], q)
    print("SYNTH", model, len(r["cells"]), r["elapsed_s"], flush=True)
    (d / (model + "_config.json")).write_text(json.dumps(q, indent=2) + "\n")
    rows = []
    for name, point, query in tests:
        if a.case and a.case != name:
            continue
        rr = check_point(
            p["source"],
            q,
            point,
            query,
            result=r,
            timeout_ms=a.timeout_ms,
            artifact_dir=d / (model + "_" + name),
        )
        rr["model"] = model
        rr["case"] = name
        rr["cell_count"] = len(r["cells"])
        rows.append(rr)
        print(
            model,
            name,
            rr["cell"]["dimension"],
            rr.get("time_scale"),
            rr["region_status"],
            rr["native_status"],
            rr.get("native", {}).get("witness_status"),
            rr.get("error", ""),
            flush=True,
        )
        (d / (model + ("_" + a.case if a.case else "") + "_results.json")).write_text(
            json.dumps(rows, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
