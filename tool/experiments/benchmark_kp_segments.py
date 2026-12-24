"""Finite family benchmark; fresh source for each run, exact cache differential."""

import _paths  # noqa: F401
import argparse, json, statistics
from pathlib import Path
from time import perf_counter
from kp_segment_generator import generate
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis


def run(repeats):
    out = []
    for n, active in [(1, 1), (2, 1), (2, 2), (3, 1)]:
        times = {False: [], True: []}
        first = None
        record = None
        for i in range(repeats):
            for cache in ([False, True] if i % 2 == 0 else [True, False]):
                s = source_from_request(
                    generate(n, active),
                    allow_bindings=True,
                    max_sessions=5,
                    max_session_steps=30,
                )
                t = perf_counter()
                g = explore(s, cache_actions=cache)
                elapsed = perf_counter() - t
                times[cache].append(elapsed)
                if first is None:
                    first = g
                else:
                    assert (
                        g["layers"] == first["layers"]
                        and g["edges"] == first["edges"]
                        and g["zone_nodes"] == first["zone_nodes"]
                    )
                if cache:
                    a = Analysis(s, g["layers"])
                    record = {
                        "sessions": n,
                        "active_sessions": active,
                        "binding_slots": 2 * active,
                        "zones": g["zone_nodes"],
                        "worlds": len(a.states),
                        "edges": len(g["edges"]),
                        "cache_hits": g["action_cache"]["hits"],
                        "cache_misses": g["action_cache"]["misses"],
                        "normal": a.query("EF(p1)")["status"],
                    }
        record.update(
            {
                "uncached_seconds": times[False],
                "cached_seconds": times[True],
                "uncached_median_s": statistics.median(times[False]),
                "cached_median_s": statistics.median(times[True]),
                "exact_graph_agreement": True,
            }
        )
        out.append(record)
        print(json.dumps(record), flush=True)
    return {
        "scope": "Generated six-message family; shape policy; all thresholds 5; timing measures graph exploration only; fresh source for each run; finite resource caps; no extrapolation",
        "repeats": repeats,
        "results": out,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--repeats", type=int, default=3)
    a = p.parse_args()
    a.output.write_text(json.dumps(run(a.repeats), indent=2) + "\n")
