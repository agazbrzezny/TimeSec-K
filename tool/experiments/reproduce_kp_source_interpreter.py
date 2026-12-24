#!/usr/bin/env python3
"""Differential comparison of independent source prefixes and compiled DBM.

The adapter assigns numeric NTA locations/labels to source-semantic names
*after* source exploration. No NTA artifacts are inputs to Source.actions.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, json, shutil, time
from pathlib import Path
from fractions import Fraction
from collections import defaultdict
from trace_audit import replay
from kp_source_interpreter import (
    source_from_request,
    phase,
    require,
    render,
    parse_message,
)
from project_import import import_project, model_dir
from kp_clock_zones import Model
from kp_live_clocks import LiveClockExploration
from kp_epistemic_partitions import PartitionAnalysis, parse
from reproduce_kp_epistemic_partitions import MatrixReference

ROOT = Path(__file__).resolve().parents[2]


class Adapter:
    def __init__(self, src, model):
        require(
            len(src.bindings) <= 1 and "binding_ends" not in src.policy,
            "compiled differential adapter supports at most one binding chain",
        )
        self.src = src
        self.model = model
        kp = model.meta["kp_knowledge"]
        a = model.meta["active_delivery"]
        self.props = kp["properties"]
        self.loc = {}
        self.events = {}
        self.local = {}
        require(src.policy == kp["key_policy"], "different checked policy")
        require(
            set(map(render, src.universe)) == set(kp["universe"]),
            "finite vocabulary disagreement",
        )
        by_delivery = {d["delivery_label"]: d for d in a.get("decisions", [])}

        def put(sid, ph, l):
            require(l is not None, "missing phase encoding")
            k = (sid, ph)
            require(
                k not in self.loc or self.loc[k] == l, "inconsistent phase encoding"
            )
            self.loc[k] = l

        def event(sid, st, kind, branch, reason, label):
            k = (sid, st, kind, branch, reason)
            require(k not in self.events, "duplicate event encoding")
            self.events[k] = label

        def receive(sid, st, branch, label, end):
            event(sid, st, "receive", branch, "", label)
            if f"{sid}:{st}" not in src.checks:
                put(sid, src.destination(sid, st, branch, "deliver"), end)
                return
            d = by_delivery[label]
            put(sid, phase("receipt", st, branch), d["receipt_location"])
            if d["outcome"] == "accept":
                event(sid, st, "decision", branch, "accept", d["decision_label"])
                put(
                    sid,
                    src.destination(sid, st, branch, "accept"),
                    d["accepted_location"],
                )
                for reason, lkey, pkey in [
                    ("timeout", "timeout_label", "timeout_location"),
                    ("age", "age_reject_label", "age_reject_location"),
                ]:
                    if lkey in d:
                        event(sid, st, "decision", branch, reason, d[lkey])
                        put(sid, src.destination(sid, st, branch, reason), d[pkey])
            else:
                event(sid, st, "decision", branch, "content", d["decision_label"])
                put(
                    sid,
                    src.destination(sid, st, branch, "content"),
                    d["rejected_location"],
                )

        for sid in range(1, src.n + 1):
            for st in range(1, src.m + 1):
                l = (sid - 1) * src.m + st
                put(sid, phase("ready", st), 2 * st - 2)
                put(sid, phase("pending", st), 2 * st - 1)
                event(sid, st, "send", -1, "", src.n * src.m + l)
                receive(sid, st, -1, l, 2 * st)
        for b in a["branches"]:
            sid, st = b["session"], b["step"]
            drop, xs = src.choices[sid, st]
            if b["kind"] == "drop":
                require(drop, "unrequested drop")
                event(sid, st, "drop", -1, "", b["label"])
                put(sid, phase("terminal", st, -1, "drop"), b["location"])
            else:
                j = [render(t) for t in xs].index(b["message"])
                event(sid, st, "inject", j, "", b["send_label"])
                put(sid, phase("transit", st, j), b["transit_location"])
                receive(sid, st, j, b["deliver_label"], b["delivery_location"])
        if src.binding:
            sid, st, old = src.binding
            for r in a.get("binding_paths", []):
                if r["match"]:
                    continue
                branch = next(
                    i
                    for i, t in enumerate(src.choices[sid, st][1])
                    if t[0] == "e" and t[2] == ("a", r["bound_value"])
                )
                j = r["next_step"]
                put(sid, phase("ready", j, branch), r["accepted_location"])
                put(sid, phase("pending", j, branch), r["transit_location"])
                put(sid, phase("ready", j + 1, branch), r["completion_location"])
                event(sid, j, "send", branch, "", r["send_label"])
                event(sid, j, "receive", branch, "", r["deliver_label"])
        require(
            len(self.events) == len(set(self.events.values()))
            and set(self.events.values()) == set(model.participants),
            "event encoding not bijective",
        )
        for sid in range(1, src.n + 1):
            vals = [l for (i, p), l in self.loc.items() if i == sid]
            require(len(vals) == len(set(vals)), "phase encoding not injective")
        for a in src.agents:
            d = kp["components"][a]
            mem = d.get("decision_memory", [{} for _ in d["states"]])
            require(len(mem) == len(d["states"]), "missing local memory")
            mapping = {}
            for l, (ts, ms) in enumerate(zip(d["states"], mem)):
                k = (
                    frozenset(parse_message(t, src.n, internal=True) for t in ts),
                    frozenset(ms.items()),
                )
                require(k not in mapping, "duplicate local observation encoding")
                mapping[k] = l
            self.local[a] = mapping
        selected = (
            {t for t in src.universe if t[0] == "a" and "#" in t[1]}
            | {r["term"] for r in src.rows.values()}
            | {t for _, xs in src.choices.values() for t in xs}
        )
        inventory = {a + ":" + render(t) for a in src.agents for t in selected}
        if src.observe:
            for slot in src.checks:
                receiver = src.rows[tuple(map(int, slot.split(":")))]["receiver"]
                inventory.update(
                    f"{receiver}:decision:{slot}:{v}" for v in ("accept", "reject")
                )
                inventory.update(
                    f"{receiver}:timing:{slot}:{name}:{v}"
                    for name in src.reports.get(slot, ())
                    for v in ("pass", "fail")
                )
        if src.binding:
            inventory.update(
                a + ":" + render(t)
                for a in src.agents
                for t in src.suffix_terms.values()
            )
            inventory.update(
                f'{r["receiver"]}:binding:{r["slot"]}:{r["bound_value"]}'
                for r in model.meta["active_delivery"]["binding_paths"]
            )
        require(
            set(self.props) == inventory
            and len(set(self.props.values())) == len(inventory),
            "semantic proposition inventory mismatch",
        )
        self.semantic_props = {int(p[1:]) for p in self.props.values()}
        self.prop_tests = []
        for key, p in self.props.items():
            a, rest = key.split(":", 1)
            i = src.ai[a]
            if rest.startswith(("decision:", "timing:")):
                slot, val = rest.split(":", 1)[1].rsplit(":", 1)
                self.prop_tests.append((int(p[1:]), i, "mem", (slot, val)))
            elif rest.startswith("binding:"):
                slot, val = rest.split(":", 1)[1].rsplit(":", 1)
                self.prop_tests.append((int(p[1:]), i, "mem", (slot + ":binding", val)))
            else:
                self.prop_tests.append(
                    (int(p[1:]), i, "term", parse_message(rest, src.n, internal=True))
                )

    def location(self, s):
        return tuple(self.loc[i, p] for i, p in enumerate(s.phases, 1)) + tuple(
            self.local[a][s.terms[i], s.memory[i]]
            for i, a in enumerate(self.src.agents)
        )

    def world(self, s):
        # Semantic facts independently evaluated from source state. The remaining
        # atoms are numeric location markers; use only their encoding in NTA.
        loc = self.location(s)
        expected = {
            p
            for p, i, k, t in self.prop_tests
            if t in (s.terms[i] if k == "term" else s.memory[i])
        }
        actual = set(self.model.atoms(loc))
        require(
            expected == actual & self.semantic_props,
            "source term/memory valuation mismatch",
        )
        return {
            "observations": {
                a: (s.terms[i], s.memory[i]) for i, a in enumerate(self.src.agents)
            },
            "atoms": sorted(expected | (actual - self.semantic_props)),
        }

    def replay_source(self, source_trace):
        """Use source timestamps, not DBM's own witness scheduler."""
        s = self.src.initial
        loc = self.location(s)
        m = self.model
        clocks = [Fraction(0)] * m.clocks

        def row(dt, move=None):
            v = (
                str(dt.numerator)
                if dt.denominator == 1
                else f"(/ {dt.numerator} {dt.denominator})"
            )
            return {
                "depth": len(rows),
                "locations": {str(i + 1): l for i, l in enumerate(loc)},
                "actions": {
                    str(i + 1): move.label if move and i in move.participants else 0
                    for i in range(m.components)
                },
                "time_value": v,
            }

        rows = []
        rows.append(row(Fraction(0)))
        for item in source_trace:
            ev = tuple(item["event"])
            dt = Fraction(item["delay_numerator"], item["denominator"])
            require(dt > 0, "nonpositive source trace delay")
            rows.append(row(dt))
            clocks = [x + dt for x in clocks]
            lab = self.events[ev]
            source_moves = [x for x in self.src.actions(s) if x[0] == ev]
            require(len(source_moves) == 1, "ambiguous source trace action")
            s = source_moves[0][1]
            candidates = [x for x in m.moves(loc) if x.label == lab]
            require(len(candidates) == 1, "source trace action absent from NTA")
            move = candidates[0]
            require(
                move.destination == self.location(s),
                "NTA trace destination differs from source",
            )
            for c, op, b in move.guards:
                x = clocks[c]
                require(
                    {
                        "<": x < b,
                        "<=": x <= b,
                        ">": x > b,
                        ">=": x >= b,
                        "=": x == b,
                        "==": x == b,
                    }[op],
                    "source trace violates compiled guard",
                )
            for c in move.resets:
                clocks[c] = Fraction(0)
            loc = move.destination
            rows.append(row(Fraction(0), move))
        return rows


def compare(src, graph, m, exp):
    a = Adapter(src, m)
    source_layers = {
        k: {a.location(s): s for s in ss} for k, ss in graph["layers"].items()
    }
    for k, ss in graph["layers"].items():
        require(len(ss) == len(source_layers[k]), "source state encoding aliases")
    require(
        {k: set(v) for k, v in source_layers.items()}
        == {k: set(v) for k, v in exp.by_count.items()},
        "global reachable states differ at action depth",
    )
    expected = {
        (k, a.location(s), a.events[ev], a.location(t))
        for k, s, ev, t in graph["edges"]
    }
    actual = {
        (exp.nodes[i][2], exp.nodes[i][0], lab, exp.nodes[j][0])
        for i, lab, j in exp.edges
    }
    require(
        expected == actual, "global reachable labelled edges differ at action depth"
    )
    all_states = {a.location(s): s for s in graph["paths"]}
    require(
        len(all_states) == len(graph["paths"]),
        "source state encoding aliases across depths",
    )
    require(
        set(all_states) == set(exp.representatives),
        "global reachable world disagreement",
    )
    worlds = {loc: a.world(s) for loc, s in all_states.items()}
    # Audit every first source witness against the operational rules independently
    # of the NTA. The edge sets above compare all prefixes existentially by layer.
    witness_count = 0
    witness_steps = 0
    sample = []
    for s, (path, cs) in graph["paths"].items():
        w, end = src.witness(path, cs)
        require(end == s, "source witness endpoint mismatch")
        nta_rows = a.replay_source(w)
        require(
            tuple(nta_rows[-1]["locations"].values()) == a.location(s),
            "source trace endpoint differs from NTA",
        )
        witness_count += 1
        witness_steps += len(w)
        if len(sample) < 2 or len(path) > len(sample[-1]["trace"]):
            if len(sample) >= 2:
                sample.pop()
            sample.append(
                {"locations": list(a.location(s)), "trace": w, "nta_trace": nta_rows}
            )
    for entry in sample:
        entry["nta_trace_audit"] = replay(
            m.text, entry["nta_trace"], "sstiis", None, m.meta
        )
    # Select semantic term, decision and execution atoms. These queries are not
    # inferred from solver outcomes. Evaluate full source worlds with independent
    # bit matrices and compare every world truth value with partition DBM.
    props = a.props
    target = int(props["I:" + src.policy["target_term"]][1:])
    local = int(props.get("A:" + src.policy["target_term"], "p" + str(target))[1:])
    good = next(iter(m.values[src.n - 1][2 * src.m]))
    candidates = [int(p[1:]) for k, p in props.items() if ":decision:" in k]
    r = candidates[0] if candidates else good
    queries = [
        f"EF(p{target})",
        f"EF(p{good})",
        f"EF(p{r})",
        f"EF(p{good} & ~K[A](p{target}))",
        f"EF(p{local} & ~K[I](p{local}))",
        f"EF(K[A](p{target}) & ~p{target})",
        f"EF(E[A,B](p{r}) & ~C[A,B](p{r}))",
        f"EF(D[A,B](p{local}) & ~E[A,B](p{local}))",
        f"EF(p{good} & ~K[A](K[B](p{local})))",
        f"EF(C[A,B](p{local}) | ~D[A,B](p{r}))",
    ]
    # Include all configured wrong-acceptance, late, age and receipt atoms, not
    # merely a few convenient expected-SAT queries.
    active = m.meta["active_delivery"]
    for d in active.get("decisions", []):
        for key in (
            "accepted_atom",
            "rejected_atom",
            "timeout_atom",
            "age_reject_atom",
        ):
            if d.get(key):
                p = d[key]
                queries += [f"EF({p})", f'EF({p} & ~K[{d["receiver"]}]({p}))']
    foreign_age = defaultdict(list)
    for d in active.get("decisions", []):
        if not d["match"] and d.get("age_reject_atom"):
            foreign_age[d["session"]].append(d["age_reject_atom"])
    joint_formula = None
    if len(foreign_age) >= 2:
        joint_formula = (
            "EF("
            + " & ".join(
                "(" + " | ".join(ps) + ")" for _, ps in sorted(foreign_age.items())
            )
            + ")"
        )
        queries.append(joint_formula)
    queries = list(dict.fromkeys(queries))
    results = []
    valuation_count = 0
    for depth in dict.fromkeys(
        (
            None,
            0,
            max(0, 2 * max(source_layers) - 2),
            max(0, 2 * max(source_layers) - 1),
            2 * max(source_layers) + 2,
        )
    ):
        analysis = PartitionAnalysis(exp, depth)
        source_alternatives = set().union(
            *(
                set(ls)
                for k, ls in source_layers.items()
                if depth is None or k <= depth // 2
            )
        )
        require(
            set(analysis.locs) == source_alternatives,
            "exact-cut epistemic alternatives differ",
        )
        ref = MatrixReference(
            [worlds[loc] for loc in analysis.locs], src.agents, m.declared
        )
        elig = {
            j
            for j, loc in enumerate(analysis.locs)
            if depth is None or loc in source_layers.get(depth // 2, {})
        }
        require(elig == analysis.eligible, "exact cut root eligibility mismatch")
        for q in queries:
            bits = ref.evaluate(parse(q))
            truth = [bool(bits & (1 << i)) for i in range(len(analysis.locs))]
            roots = {j for j in elig if truth[j]}
            result = analysis.query(q, include_witness=False)
            require(
                result["truth_values"] == truth
                and result["satisfying_root_count"] == len(roots)
                and (result["status"] == "reachable") == bool(roots),
                "source modal query mismatch: " + q,
            )
            valuation_count += len(truth)
            results.append(
                {
                    "formula": q,
                    "depth": depth,
                    "status": "sat" if roots else "unsat",
                    "satisfying_roots": len(roots),
                    "worlds": len(truth),
                }
            )
    return {
        "status": "validated",
        "source_prefixes": graph["prefixes"],
        "guard_checks": graph["guard_checks"],
        "infeasible_guards": graph["infeasible_guards"],
        "worlds": len(worlds),
        "layered_worlds": sum(map(len, source_layers.values())),
        "layered_edges": len(expected),
        "term_memory_valuations": len(worlds) * len(a.prop_tests),
        "source_witnesses": witness_count,
        "source_witness_actions": witness_steps,
        "nta_source_witnesses": witness_count,
        "full_trace_audits": len(sample),
        "query_comparisons": len(results),
        "modal_world_valuations": valuation_count,
        "dbm_zones": len(exp.nodes),
        "max_action_count": max(source_layers),
        "layer_counts": {str(k): len(v) for k, v in sorted(source_layers.items())},
        "model_sha256": m.digest,
        "source_sample_witnesses": sample,
        "queries": results,
        "joint_foreign_age_query": next(
            (
                r
                for r in results
                if r["formula"] == joint_formula and r["depth"] is None
            ),
            None,
        ),
    }


def run_request(payload, max_prefixes=500000):
    p = dict(payload)
    if isinstance(p["key_policy"], dict):
        p["key_policy"] = json.dumps(p["key_policy"])
    start = time.monotonic()
    src = source_from_request(p)
    graph = src.explore(max_prefixes)
    elapsed = time.monotonic() - start
    r = import_project(p, {})
    folder = model_dir(r["model"])
    try:
        m = Model(folder)
        exp = LiveClockExploration(m, 20000)
        result = compare(src, graph, m, exp)
        result.update(source_seconds=elapsed, total_seconds=time.monotonic() - start)
        return result
    finally:
        shutil.rmtree(folder)


def cases():
    for f in sorted((ROOT / "examples").rglob("*request.json")):
        p = json.loads(f.read_text())
        q = p.get("key_policy", {})
        q = json.loads(q) if isinstance(q, str) else q
        if (
            p.get("knowledge_mode") == "active"
            and not q.get("receiver_bindings")
            and not q.get("binding_relays")
        ):
            yield f.relative_to(ROOT).as_posix(), p


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--request", type=Path)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--stop", type=int)
    ap.add_argument("--max-prefixes", type=int, default=500000)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    rows = []
    items = (
        list(cases())
        if a.request is None
        else [(str(a.request), json.loads(a.request.read_text()))]
    )
    for name, p in items[a.start : a.stop]:
        try:
            r = run_request(p, a.max_prefixes)
        except ValueError as exc:
            if "prefix cap exceeded" not in str(exc):
                raise
            r = {"status": "unknown", "reason": str(exc)}
        rows.append({"example": name, **r})
        print(
            name,
            r["status"],
            r.get("source_prefixes"),
            r.get("worlds"),
            r.get("query_comparisons"),
            flush=True,
        )
        a.output.write_text(
            json.dumps(
                {
                    "status": (
                        "complete"
                        if all(x["status"] == "validated" for x in rows)
                        else "incomplete"
                    ),
                    "models": rows,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )


if __name__ == "__main__":
    main()
