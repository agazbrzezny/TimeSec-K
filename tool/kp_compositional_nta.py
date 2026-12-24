"""Experimental session-factorised guarded NTA, no global source-product compilation.

Each session retains its own phase and persistent foreign-binding flags. Local
observer automata are independently constructed by projecting an abstract
(single observer + session controls) exploration. No timed feasibility used.
All events synchronize their session and every observer, including stutters.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
import re
from kp_source_interpreter import State, atom, phase
from kp_source_normalization import render
from kp_timed_evidence import (
    atoms,
    binding_atoms,
    vocabulary,
    Analysis,
)
from kp_nta_bridge import block, digest, need, MAX_CLOCKS
from kp_clock_zones import Move, Exploration
from kp_epistemic_partitions import PartitionIndex, parse
from scenario_tools import parse_nta

SCOPE = "Experimental session-factorised guarded NTA; local observer projection, shared source control rules, hidden clocks, positive-delay split-step SSTIIS. No global source-product compilation or time pre-solving."


@dataclass(frozen=True)
class Event:
    event: tuple
    guards: tuple
    generated: tuple
    memory: tuple


def controls(src, sid):
    """Finite local control graph; all terms available to enumerate structural
    actions, with actual derivability checked in the observer transitions."""
    initial = (phase("ready", 1), frozenset())
    states = [initial]
    ids = {initial: 0}
    edges = []
    for u, (p, wrong) in enumerate(states):
        st = p[1]
        mem = [frozenset() for _ in src.agents]
        if p[0] == "ready" and src.in_suffix(sid, st):
            actor = src.ai[src.rows[sid, st]["sender"]]
            mem[actor] = frozenset(
                {(f"{sid}:{st-1}:binding", src.bound_value(p[2], sid, st))}
            )
        phases = [phase("terminal", 1) for _ in range(src.n)]
        phases[sid - 1] = p
        fake = State(tuple(phases), tuple(src.universe for _ in src.agents), tuple(mem))
        for ev, t, gs, gen in sorted(src.actions(fake), key=lambda x: x[0]):
            nw = wrong
            if (
                ev[2] == "decision"
                and ev[4] == "accept"
                and src.is_binding(sid, st)
                and src.term(sid, st, ev[3]) != src.rows[sid, st]["term"]
            ):
                nw = wrong | {st}
            target = (t.phases[sid - 1], nw)
            if target not in ids:
                ids[target] = len(states)
                states.append(target)
            delta = tuple(
                tuple(sorted(t.memory[j] - fake.memory[j])) for j in range(len(mem))
            )
            edges.append(
                (u, ids[target], Event(tuple(ev), tuple(gs), tuple(gen), delta))
            )
    return states, edges


def update_observer(src, j, obs, event):
    """Local enabling and update; None means event is not locally enabled."""
    terms, mem = obs
    sid, st, kind, b, _ = event.event
    row = src.rows[sid, st]
    a = src.ai[row["sender"]]
    r = src.ai[row["receiver"]]
    i = src.ai["I"]
    slot = f"{sid}:{st}"
    if kind == "send":
        term = src.term(sid, st, b)
        if j == a:
            if src.in_suffix(sid, st) and dict(mem).get(
                f"{sid}:{st-1}:binding"
            ) != src.bound_value(b, sid, st):
                return None
            terms = src._close(terms | frozenset(atom(g) for g in event.generated))
            if term not in terms:
                return None
        if j == i:
            terms = src._close(terms | {term})
    elif kind == "inject" and j == i:
        if src.term(sid, st, b) not in terms:
            return None
    elif kind in ("receive", "decision") and j == r:
        if slot in src.checks:
            expected = row["term"]
            if expected[2] not in terms or atom(src.inv[expected[1]]) not in terms:
                return None
        if kind == "receive":
            t = src.term(sid, st, b)
            if slot in src.relay_slots and atom(src.inv[t[1]]) not in terms:
                return None
            terms = src._close(terms | {t})
    delta = event.memory[j]
    if set(dict(delta)) & set(dict(mem)):
        return None
    return (terms, mem | frozenset(delta))


def observer(src, j, session_edges, *, cap, location_cap):
    """Project a single-observer/control abstraction, never combine observations
    from distinct agents. Dropping hidden control in the output is sound because
    a local event's precondition and update depend only on its observation."""
    initial = (src.initial.terms[j], src.initial.memory[j])
    obs = [initial]
    ids = {initial: 0}
    edges = set()
    root = ((0,) * src.n, 0)
    todo = [root]
    seen = {root}
    for loc, u in todo:
        for sid, table in enumerate(session_edges):
            for v, label, ev in table[loc[sid]]:
                nxt = update_observer(src, j, obs[u], ev)
                if nxt is None:
                    continue
                if nxt not in ids:
                    need(
                        len(obs) < location_cap,
                        "Observer location cap exceeded; no export",
                    )
                    ids[nxt] = len(obs)
                    obs.append(nxt)
                dest = ids[nxt]
                edges.add((u, dest, label))
                key = (loc[:sid] + (v,) + loc[sid + 1 :], dest)
                if key not in seen:
                    need(
                        len(seen) < cap, "Observer abstraction cap exceeded; no export"
                    )
                    seen.add(key)
                    todo.append(key)
    return obs, sorted(edges), len(seen)


def compile_compositional(
    src, *, max_abstract=100000, max_locations=10000, max_edges=150000
):
    need(
        type(max_abstract) is int and 1 <= max_abstract <= 500000,
        "Invalid observer abstraction cap",
    )
    need(
        type(max_locations) is int and 1 <= max_locations <= 20000,
        "Invalid local location cap",
    )
    need(type(max_edges) is int and 1 <= max_edges <= 500000, "Invalid edge cap")
    need(
        all(re.fullmatch(r"[A-Z]", a) for a in src.agents),
        "Native observer names require single upper-case letters",
    )
    local = []
    tables = []
    events = {}
    event_ids = {}
    exec_edges = []
    max_actions = 0
    for sid in range(1, src.n + 1):
        states, edges = controls(src, sid)
        local.append(states)
        table = defaultdict(list)
        ee = []
        depth = {0: 0}
        # Control graph acyclic (step + action phase); compute longest path independent of numbering.
        for u, v, ev in edges:
            if ev not in event_ids:
                event_ids[ev] = len(event_ids) + 1
                events[event_ids[ev]] = ev
            label = event_ids[ev]
            table[u].append((v, label, ev))
            ee.append((u, v, label))
        indeg = defaultdict(int)
        for u, v, _ in ee:
            indeg[v] += 1
        queue = deque(i for i in range(len(states)) if not indeg[i])
        count = 0
        while queue:
            u = queue.popleft()
            count += 1
            for v, _, _ in table[u]:
                depth[v] = max(depth.get(v, 0), depth[u] + 1)
                indeg[v] -= 1
                if indeg[v] == 0:
                    queue.append(v)
        need(count == len(states), "Cyclic control graph")
        max_actions += max(depth.values())
        tables.append(table)
        exec_edges.append(ee)
    observers = []
    oe = []
    abstract = []
    for j in range(len(src.agents)):
        obs, edges, n = observer(
            src, j, tables, cap=max_abstract, location_cap=max_locations
        )
        observers.append(obs)
        oe.append(edges)
        abstract.append(n)
    # The NTA grammar derives participants from occurrences. Remove an event
    # entirely if some required component has no local edge for that label.
    enabled = set(events)
    for edges in oe:
        enabled &= {l for _, _, l in edges}
    events = {l: e for l, e in events.items() if l in enabled}
    clocks = sorted({g for e in events.values() for g, _, _ in e.guards})
    need(len(clocks) <= MAX_CLOCKS, "Clock cap exceeded")
    clock = {g: i for i, g in enumerate(clocks)}
    all_edges = []
    vals = []
    vocab = vocabulary(src)
    normal = [max(vocab) + 1 + i for i in range(src.n)]
    br = binding_atoms(src)
    checks = list(sorted(src.checks, key=lambda s: tuple(map(int, s.split(":")))))
    for sid, states in enumerate(local, 1):
        vv = {}
        for l, (p, wrong) in enumerate(states):
            stage, step, b, reason = p
            props = []
            if p == phase("ready", src.m + 1) and not wrong:
                props.append(normal[sid - 1])
            for i, slot in enumerate(checks):
                s, st = map(int, slot.split(":"))
                if s != sid:
                    continue
                if step > st:
                    props.append(2 + 4 * i + (0 if st in wrong else 2))
                if (
                    stage == "terminal"
                    and step == st
                    and b >= 0
                    and src.term(sid, st, b) != src.rows[sid, st]["term"]
                    and reason in ("accept", "age", "timeout")
                ):
                    props.append(
                        2 + 4 * i + {"accept": 0, "age": 1, "timeout": 3}[reason]
                    )
            for prop, _, a, fact in br:
                if a is not None:
                    continue
                if isinstance(fact, tuple):
                    s, st = fact
                    if s == sid and step > src.binding_ends[sid, st] and st in wrong:
                        props.append(prop)
                elif fact == sid and stage == "ready" and step == src.m + 1 and wrong:
                    props.append(prop)
            vv[l] = props
        vals.append(vv)
        eds = []
        for u, v, l in exec_edges[sid - 1]:
            if l not in enabled:
                continue
            ev = events[l]
            lines = [f"x{clock[g]} {op} {b}" for g, op, b in ev.guards]
            rs = [f"x{clock[g]}" for g in ev.generated if g in clock]
            if rs:
                lines.append("reset " + " ".join(rs))
            eds.append((u, v, l, lines))
        all_edges.append(eds)
    for j, obs in enumerate(observers):
        a = src.agents[j]
        vv = {}
        for l, (terms, mem) in enumerate(obs):
            vv[l] = (
                [0] if a == "I" and atom(src.policy["target_term"]) in terms else []
            ) + [p for p, _, owner, fact in br if a == owner and fact in mem]
        vals.append(vv)
        all_edges.append([(u, v, l, []) for u, v, l in oe[j] if l in enabled])
    counts = [len(x) for x in local + observers]
    need(
        max(counts) <= max_locations and sum(map(len, all_edges)) <= max_edges,
        "Local network cap exceeded; no export",
    )
    text = (
        "network\n\nclocks "
        + str(max(1, len(clocks)))
        + "\n"
        + "".join(f"# c[{g}] -> x{i}\n" for g, i in clock.items())
        + "\n"
        + "\n\n".join(block(i, n, all_edges[i], vals[i]) for i, n in enumerate(counts))
        + "\n\nend #network\n"
    )
    amap = {a: src.n + j for j, a in enumerate(src.agents)}
    obs_text = "".join(f"{a}: {i}\n" for a, i in amap.items())
    metadata = {
        "format": "TimeSec-K session-factorised NTA v1",
        "scope": SCOPE,
        "model_sha256": digest(text),
        "observers_sha256": digest(obs_text),
        "agents": amap,
        "clock_names": clocks,
        "clock_count": max(1, len(clocks)),
        "location_counts": counts,
        "edge_counts": list(map(len, all_edges)),
        "max_actions": max_actions,
        "native_max_even_cut": 2 * max_actions,
        "vocabulary": vocab,
        "normal_atoms": normal,
        "atom_rewrite": {"p1": "(" + " & ".join("p" + str(x) for x in normal) + ")"},
        "observer_abstract_states": abstract,
        "session_count": src.n,
        "events": {
            l: {
                "event": list(e.event),
                "guards": [list(x) for x in e.guards],
                "generated": list(e.generated),
            }
            for l, e in events.items()
        },
        "local_states": [
            [{"phase": list(p), "foreign_bindings": sorted(w)} for p, w in ss]
            for ss in local
        ]
        + [
            [
                {"terms": sorted(map(render, t)), "decisions": dict(sorted(m))}
                for t, m in ss
            ]
            for ss in observers
        ],
    }
    return {
        "text": text,
        "observers": obs_text,
        "metadata": metadata,
        "local": local,
        "observations": observers,
    }


class ParsedCompositional:
    def __init__(self, b):
        self.text = b["text"]
        self.meta = b["metadata"]
        m = self.meta
        self.n = m["session_count"]
        self.agents = m["agents"]
        self.clocks = int(re.search(r"(?m)^clocks (\d+)$", self.text)[1])
        _, blocks, _ = parse_nta(self.text)
        self.components = len(blocks)
        self.out = defaultdict(dict)
        self.participants = defaultdict(set)
        self.values = []
        self.locations = []
        need(
            digest(self.text) == m["model_sha256"]
            and digest(b["observers"]) == m["observers_sha256"],
            "Export hash mismatch",
        )
        parsed_agents = {
            a: [int(x) for x in cs.split()]
            for a, cs in re.findall(r"(?m)^([A-Z]): (\d+(?: \d+)*)$", b["observers"])
        }
        self.agent_components = {
            a: ([cs] if isinstance(cs, int) else cs) for a, cs in self.agents.items()
        }
        need(parsed_agents == self.agent_components, "Observer map mismatch")
        self.observer_components = tuple(
            c for cs in self.agent_components.values() for c in cs
        )
        need(
            len(set(self.observer_components)) == len(self.observer_components)
            and set(self.observer_components) == set(range(self.n, self.components)),
            "Observer components mismatch",
        )
        for c, (raw, edges) in enumerate(blocks):
            locs = set(map(int, re.findall(r"(?m)^location (\d+)$", raw)))
            need(locs == set(range(m["location_counts"][c])), "Location mismatch")
            need(
                all(
                    not v.strip()
                    for v in re.findall(
                        r"(?m)^location \d+\s*\n(.*?)^end\s*$", raw, re.M | re.S
                    )
                ),
                "Nonempty invariant",
            )
            self.locations.append(locs)
            vv = defaultdict(set)
            for line in re.search(
                r"(?m)^valuation\s*\n(.*?)^end\s*$", raw, re.M | re.S
            )[1].splitlines():
                if line.strip():
                    l, *ps = map(int, line.split())
                    need(l in locs, "Unknown valuation location")
                    vv[l].update(ps)
            self.values.append(vv)
            for e in edges:
                need(
                    e.src in locs
                    and e.dst in locs
                    and e.label > 0
                    and e.label not in self.out[c, e.src],
                    "Invalid local transition",
                )
                gs = []
                rs = []
                for line in e.body.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("reset "):
                        rs.extend(int(x[1:]) for x in line.split()[1:])
                        continue
                    g = re.fullmatch(r"x(\d+) (<=|>) (\d+)", line)
                    need(g is not None, "Bad guard")
                    gs.append((int(g[1]), g[2], int(g[3])))
                need(c < self.n or not (gs or rs), "Observer guard/reset")
                need(
                    all(0 <= i < self.clocks for i in rs + [g[0] for g in gs]),
                    "Bad clock",
                )
                self.out[c, e.src][e.label] = (e.dst, tuple(gs), tuple(rs))
                self.participants[e.label].add(c)
        need(set(self.participants) == set(m["events"]), "Event map mismatch")
        for l, cs in self.participants.items():
            sid = m["events"][l]["event"][0] - 1
            if m.get("sparse_observers"):
                need(
                    cs == set(m["participants"][l])
                    and cs & set(range(self.n)) == {sid}
                    and m["sync_anchor"] in cs
                    and m["sync_anchor"] in self.observer_components,
                    "Incorrect sparse synchronization participants",
                )
            else:
                need(
                    cs == {sid, *self.observer_components},
                    "Incorrect synchronization participants",
                )

    def atoms(self, loc):
        ps = set().union(*(v[l] for v, l in zip(self.values, loc)))
        normal = set(self.meta["normal_atoms"])
        return sorted((ps - normal) | ({1} if normal <= ps else set()))

    def moves(self, loc):
        for c in range(self.n):
            for l, (v, gs, rs) in self.out[c, loc[c]].items():
                dest = list(loc)
                dest[c] = v
                for j in sorted(self.participants[l] - {c}):
                    e = self.out[j, loc[j]].get(l)
                    if e is None:
                        break
                    dest[j] = e[0]
                else:
                    yield Move(
                        tuple(dest), l, tuple(sorted(self.participants[l])), gs, rs
                    )


def encode(b, src, s):
    loc = []
    for sid, p in enumerate(s.phases, 1):
        wrong = frozenset(
            st for i, st in src.bindings if i == sid and src.foreign_binding(s, i, st)
        )
        loc.append(b["local"][sid - 1].index((p, wrong)))
    return tuple(
        loc
        + [
            ss.index((s.terms[j], s.memory[j]))
            for j, ss in enumerate(b["observations"])
        ]
    )


def decode(b, loc):
    return State(
        tuple(ss[l][0] for ss, l in zip(b["local"], loc)),
        tuple(ss[l][0] for ss, l in zip(b["observations"], loc[len(b["local"]) :])),
        tuple(ss[l][1] for ss, l in zip(b["observations"], loc[len(b["local"]) :])),
    )


def validate(src, b, *, max_zones=50000):
    from kp_source_timed_lazy import explore

    if b["metadata"].get("observer_factorisation"):
        from kp_factored_observers import encode as enc, decode as dec
    else:
        enc, dec = encode, decode
    m = ParsedCompositional(b)
    meta = b["metadata"]
    clock = {g: i for i, g in enumerate(meta["clock_names"])}
    initial = enc(b, src, src.initial)
    need(initial == (0,) * m.components, "Initial mismatch")
    # Exhaustive discrete bisimulation on reachable tuples, including infeasible guarded branches.
    todo = [initial]
    seen = {initial}
    edges = 0
    by_obs = {a: {} for a in src.agents}
    by_tuple = {a: {} for a in src.agents}
    for loc in todo:
        s = dec(b, loc)
        need(
            enc(b, src, s) == loc and m.atoms(loc) == sorted(atoms(src, s)),
            "Valuation/phase mismatch",
        )
        for j, a in enumerate(src.agents):
            key = (s.terms[j], s.memory[j])
            projected = tuple(loc[c] for c in m.agent_components[a])
            need(
                by_obs[a].setdefault(key, projected) == projected
                and by_tuple[a].setdefault(projected, key) == key,
                "Observation partition mismatch",
            )
        actions = list(src.actions(s))
        need(
            all(dec(b, enc(b, src, t)) == t for _, t, _, _ in actions),
            "Source encoding loses a state",
        )
        want = {
            (
                ev,
                enc(b, src, t),
                tuple((clock[g], op, k) for g, op, k in gs),
                tuple(clock[g] for g in gen if g in clock),
            )
            for ev, t, gs, gen in actions
        }
        got = {
            (tuple(meta["events"][x.label]["event"]), x.destination, x.guards, x.resets)
            for x in m.moves(loc)
        }
        need(got == want, "Local transition mismatch")
        edges += len(got)
        for _, v, _, _ in got:
            if v not in seen:
                need(len(seen) < max_zones, "Discrete validation cap exceeded")
                seen.add(v)
                todo.append(v)
    ex = Exploration(m, max_zones=max_zones)
    g = explore(src, max_nodes=max_zones)
    layers = {k: {dec(b, l) for l in ls} for k, ls in ex.by_count.items()}
    tedges = {
        (
            ex.nodes[u][2],
            dec(b, ex.nodes[u][0]),
            tuple(meta["events"][lab]["event"]),
            dec(b, ex.nodes[v][0]),
        )
        for u, lab, v in ex.edges
    }
    need(layers == g["layers"] and tedges == g["edges"], "Timed reachability mismatch")
    comparisons = 0
    for cut in (None, 0, max(layers) // 2, max(layers)):
        a = Analysis(src, g["layers"], cut)
        worlds = [
            {
                "atoms": m.atoms(enc(b, src, s)),
                "observations": {
                    x: tuple(enc(b, src, s)[c] for c in cs)
                    for x, cs in m.agent_components.items()
                },
            }
            for s in a.states
        ]
        idx = PartitionIndex(worlds, src.agents, vocabulary(src))
        for p in vocabulary(src):
            for op, grp in [("K", x) for x in src.agents] + [
                (x, ",".join(src.agents[:2])) for x in ("E", "D", "C")
            ]:
                for f in (
                    f"EF({op}[{grp}](p{p}))",
                    f"EF(K[{src.agents[0]}](~{op}[{grp}](p{p})))",
                ):
                    ast = parse(f)
                    need(
                        idx.evaluate(ast) == a.index.evaluate(ast), "Epistemic mismatch"
                    )
                    comparisons += len(worlds)
    return {
        "status": "validated",
        "discrete_worlds": len(seen),
        "discrete_edges": edges,
        "timed_worlds": len(ex.representatives),
        "timed_edges": len(tedges),
        "zones": len(ex.nodes),
        "truth_comparisons": comparisons,
        "location_counts": meta["location_counts"],
        "edge_counts": meta["edge_counts"],
        "observer_abstract_states": meta.get("observer_abstract_states"),
        "observer_factors": len(meta.get("observer_factors", [])),
    }
