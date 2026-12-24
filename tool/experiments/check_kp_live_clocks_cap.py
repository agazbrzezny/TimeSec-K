#!/usr/bin/env python3
"""Reproduce the same-cap comparison; an incomplete run emits no verdict."""

import _paths  # noqa: F401
import argparse, json, time
from pathlib import Path
from kp_clock_zones import Model
from kp_zone_antichain import AntichainExploration
from kp_live_clocks import LiveClockExploration


def run(folder, cap):
    m = Model(folder)
    rows = []
    for name, cls in [
        ("antichain", AntichainExploration),
        ("live", LiveClockExploration),
    ]:
        start = time.perf_counter()
        try:
            e = cls(m, cap)
            row = {
                "method": name,
                "status": "complete",
                "zones": len(e.nodes),
                "locations": len(e.representatives),
            }
        except ValueError as ex:
            if "no verdict" not in str(ex):
                raise
            row = {"method": name, "status": "incomplete", "reason": str(ex)}
        row["seconds"] = time.perf_counter() - start
        rows.append(row)
    return {"model_sha256": m.digest, "cap": cap, "results": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--cap", type=int, default=20000)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    r = run(a.folder, a.cap)
    s = json.dumps(r, indent=2, sort_keys=True) + "\n"
    print(s, end="")
    if a.output:
        a.output.write_text(s)
