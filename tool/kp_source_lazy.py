#!/usr/bin/env python3
"""On-demand untimed source reachability for a caller-bounded number of sessions.

No local knowledge automaton construction, no NTA required. The exact state
key is (complete source phase vector, closed term sets, local decision memory,
action depth). This preserves all finite traces at their respective cuts;
no permutation or term-name quotient is applied. Reject timed guards instead
of discarding them. The original source prefix interpreter is unchanged by
this opt-in route; its fixed timestamp scale is never used here.
"""

from __future__ import annotations
import argparse, json, time
from collections import defaultdict, deque
from pathlib import Path
from kp_source_interpreter import source_from_request, atom, phase
from kp_source_normalization import strict_json

SCOPE = (
    "Exact reachable source graph for finite untimed singleton active reference schedules, "
    "with explicitly declared delivery choices, no bindings or timing checks, "
    "positive delays possible before every action. No unbounded-session verdict; "
    "resource caps return UNKNOWN. No local automaton construction."
)


def explore(src, max_nodes=50000, max_edges=500000):
    if (
        type(max_nodes) is not int
        or not 1 <= max_nodes <= 500000
        or type(max_edges) is not int
        or not 1 <= max_edges <= 5000000
    ):
        raise ValueError("Invalid source graph resource caps")
    if src.deadlines or src.ages:
        raise ValueError("Timed checks require timed exploration; no verdict")
    start = (0, src.initial)
    parents = {start: None}
    first = {src.initial: start}
    layers = defaultdict(set, {0: {src.initial}})
    queue = deque([start])
    edges = set()
    while queue:
        k, s = queue.popleft()
        for ev, t, guards, gen in src.actions(s):
            if guards:
                raise RuntimeError("Unexpected timed guard; no verdict")
            # For this strictly untimed fragment, no hidden time history can
            # influence enabledness: Source.actions is a function of State.
            dst = (k + 1, t)
            edges.add((k, s, ev, t))
            if len(edges) > max_edges:
                raise ValueError("Source edge cap exceeded; no verdict")
            if dst not in parents:
                if len(parents) >= max_nodes:
                    raise ValueError("Source state-depth cap exceeded; no verdict")
                parents[dst] = ((k, s), ev)
                queue.append(dst)
                layers[k + 1].add(t)
                first.setdefault(t, dst)
    return {"layers": dict(layers), "edges": edges, "parents": parents, "first": first}


def path(g, state, depth=None):
    key = g["first"][state] if depth is None else (depth, state)
    events = []
    while g["parents"][key] is not None:
        key, ev = g["parents"][key]
        events.append(ev)
    return tuple(reversed(events))


def audit_witness(src, events, expected):
    # Unit delays witness the dense-time semantics for every untimed action.
    # Independent replay of the concrete source event, not cover edges.
    s = src.initial
    trace = []
    for i, ev in enumerate(events, 1):
        matches = [row for row in src.actions(s) if row[0] == ev]
        if len(matches) != 1 or matches[0][2]:
            raise RuntimeError("Invalid source witness")
        s = matches[0][1]
        trace.append({"action": list(ev), "time": i, "delay": 1})
    if s != expected:
        raise RuntimeError("Source witness endpoint mismatch")
    return {"audit": "validated_source_event_replay", "actions": trace}


def run(req, *, max_nodes=50000, max_edges=500000, max_session_steps=1000):
    start = time.monotonic()
    if type(max_session_steps) is not int or not 1 <= max_session_steps <= 10000:
        raise ValueError("Invalid schedule resource cap")
    # The number of sessions is supplied by the caller, not an enumerated set
    # of 1/2/3 templates. The schedule-size cap is still enforced.
    n = req.get("sessions", 1)
    if type(n) is not int or not 1 <= n <= max_session_steps:
        raise ValueError("Session count exceeds schedule cap")
    src = source_from_request(
        req, max_sessions=max_session_steps, max_session_steps=max_session_steps
    )
    g = explore(src, max_nodes, max_edges)
    states = list(g["first"])
    queries = {}
    target = atom(src.policy["target_term"])
    i = src.ai["I"]
    if target not in src.universe:
        raise ValueError("Target outside source vocabulary")
    predicates = {
        "normal_all_sessions": lambda w: all(
            x == phase("ready", src.m + 1) for x in w.phases
        ),
        "intruder_derives_target": lambda w: target in w.terms[i],
    }
    for name, predicate in predicates.items():
        hits = [w for w in states if predicate(w)]
        q = {"status": "sat" if hits else "unsat", "satisfying_worlds": len(hits)}
        if hits:
            q["witness"] = audit_witness(src, path(g, hits[0]), hits[0])
        queries[name] = q
    return {
        "status": "complete",
        "scope": SCOPE,
        "sessions": src.n,
        "steps_per_session": src.m,
        "state_depth_nodes": len(g["parents"]),
        "reachable_worlds": len(states),
        "labelled_edges": len(g["edges"]),
        "counts_by_action_depth": {
            str(k): len(v) for k, v in sorted(g["layers"].items())
        },
        "queries": queries,
        "max_nodes": max_nodes,
        "max_edges": max_edges,
        "max_session_steps": max_session_steps,
        "elapsed_s": round(time.monotonic() - start, 6),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--max-nodes", type=int, default=50000)
    p.add_argument("--max-edges", type=int, default=500000)
    p.add_argument("--max-session-steps", type=int, default=1000)
    a = p.parse_args()
    try:
        r = run(
            strict_json(a.request.read_text()),
            max_nodes=a.max_nodes,
            max_edges=a.max_edges,
            max_session_steps=a.max_session_steps,
        )
    except (ValueError, RuntimeError, KeyError, OSError) as exc:
        r = {"status": "unknown", "scope": SCOPE, "error": str(exc)}
    a.output.write_text(json.dumps(r, indent=2, sort_keys=True) + "\n")
    print(r["status"], r.get("reachable_worlds", r.get("error")))
    return 0 if r["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
