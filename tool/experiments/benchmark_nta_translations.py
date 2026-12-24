#!/usr/bin/env python3
"""Reproducible, sequential comparison on identical source, formula and exact cut.
All attempts retained, including translation errors, solver UNKNOWN, and missing witnesses.
Solver time excludes witness recovery; total native time includes it. No speedup claim.
"""

import _paths  # noqa: F401
import argparse, json, platform, sys, subprocess, hashlib
from pathlib import Path
from time import perf_counter
from kp_timed_lab_api import checked_source, preset
from kp_nta_bridge import (
    compile_source,
    compare_native,
    native_available,
    native_binary,
)
from kp_compositional_nta import compile_compositional
from kp_factored_observers import compile_factored

MODES = {
    "product": compile_source,
    "compositional": compile_compositional,
    "factored": compile_factored,
}
ARCHIVE = [
    ("fresh", "EF(p1)", 8),
    ("fresh", "EF(D[A,B](p1))", 8),
    ("segment_shape", "EF(p2 & K[B](p2))", 6),
    ("independent_shape", "EF(p10 & p11)", 16),
    ("nested_one", "EF(p1 & K[B](p1))", 2),
]
NESTED = [
    ("nested_one", "EF(p1 & K[A](K[B](p1)))", 2),
    ("nested_one", "EF(p1 & ~K[A](K[B](p1)))", 2),
    ("nested_one", "EF(p1 & K[B](~K[A](p1)))", 2),
    ("nested_one", "EF(p1 & K[B](D[A,B](p1)))", 2),
    ("nested_one", "EF(p1 & ~E[A,B](K[I](p1)))", 2),
    ("nested_one", "EF(p1 & D[A,B](K[B](p1)))", 2),
    ("fresh", "EF(K[A](p0 | ~K[B](p1)))", 1),
    ("fresh", "EF(K[A](K[B](~p1)))", 2),
]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--variant", choices=["archive", "nested"], default="archive")
    p.add_argument("--timeout-ms", type=int, default=2000)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--mode", choices=list(MODES) + ["all"], default="all")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument(
        "--case",
        type=int,
        action="append",
        help="0-based case index; repeat to select multiple",
    )
    a = p.parse_args()
    if not native_available(a.variant):
        p.error("Selected native translator not built")
    if not 100 <= a.timeout_ms <= 20000 or not 1 <= a.repeats <= 10:
        p.error("Invalid timeout or repeats")
    cases = ARCHIVE if a.variant == "archive" else NESTED
    ids = a.case if a.case is not None else list(range(len(cases)))
    if len(set(ids)) != len(ids) or any(i < 0 or i >= len(cases) for i in ids):
        p.error("Invalid case indices")
    modes = list(MODES) if a.mode == "all" else [a.mode]
    result = {
        "schema": 1,
        "variant": a.variant,
        "timeout_ms": a.timeout_ms,
        "repeats": a.repeats,
        "platform": platform.platform(),
        "python": sys.version,
        "binary_sha256": hashlib.sha256(
            native_binary(a.variant).read_bytes()
        ).hexdigest(),
        "cases": ids,
        "modes": modes,
        "rows": [],
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    for i in ids:
        name, f, cut = cases[i]
        for repeat in range(a.repeats):
            # Rotate order across repeats, rather than always putting product first.
            for mode in modes[repeat % len(modes) :] + modes[: repeat % len(modes)]:
                row = {
                    "case": i,
                    "model": name,
                    "mode": mode,
                    "formula": f,
                    "cut": cut,
                    "repeat": repeat,
                }
                t = perf_counter()
                try:
                    src = checked_source(preset(name)["source"])
                    start = perf_counter()
                    b = MODES[mode](src)
                    row.update(
                        compile_s=round(perf_counter() - start, 6),
                        locations=sum(b["metadata"]["location_counts"]),
                        components=len(b["metadata"]["location_counts"]),
                        nta_bytes=len(b["text"].encode()),
                        edges=b["text"].count("\ntransition "),
                    )
                    r = compare_native(
                        src,
                        f,
                        cut,
                        compiled=b,
                        timeout_ms=a.timeout_ms,
                        native_variant=a.variant,
                    )
                    row.update(r)
                    # Retain trace, but not a second copy of very large raw SMT artifacts.
                except (
                    ValueError,
                    RuntimeError,
                    KeyError,
                    TypeError,
                    OSError,
                    ArithmeticError,
                    subprocess.TimeoutExpired,
                ) as exc:
                    row.update(
                        status="error",
                        native_status="no_result",
                        agreement=False,
                        error=str(exc),
                    )
                row["attempt_s"] = round(perf_counter() - t, 6)
                result["rows"].append(row)
                a.output.write_text(json.dumps(result, indent=2) + "\n")
                print(
                    i,
                    name,
                    mode,
                    row.get("source_status"),
                    row["native_status"],
                    row.get("solver_s"),
                    row.get("witness_status"),
                    flush=True,
                )
    return int(
        any(
            r["status"] == "error"
            or r.get("native_status") in ("sat", "unsat")
            and not r["agreement"]
            for r in result["rows"]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
