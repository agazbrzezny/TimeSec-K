"""Experimental dependency-factorised endpoint observers for finite guarded NTA.

Term factors are connected components of the *variable* Horn closure
hypergraph, after removing permanently true/false terms. Memory factors
record individual immutable slot values. No joint phase vector is explored
when constructing observers. Event preconditions and updates are projected
onto factors, with synchronization requiring every factor to agree.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from kp_source_interpreter import atom, State, phase
from kp_source_normalization import render
from kp_nta_bridge import need, block, digest, MAX_CLOCKS
from kp_compositional_nta import controls
from kp_timed_evidence import vocabulary, binding_atoms
import re

SCOPE = (
    "Experimental dependency-factorised guarded NTA; independent session controls, "
    "Horn dependency blocks of local terms, immutable per-key memory factors, "
    "hidden clocks and positive-delay split-step SSTIIS. No joint control-vector "
    "exploration during compilation; shared source rules; finite scope."
)


@dataclass(frozen=True)
class Plan:
    before: frozenset
    add: frozenset
    after: frozenset
    post: frozenset
    memory_before: tuple
    memory_add: tuple


def plan(src, j, event):
    sid, st, kind, b, _ = event.event
    row = src.rows[sid, st]
    slot = f"{sid}:{st}"
    a = src.ai[row["sender"]]
    r = src.ai[row["receiver"]]
    i = src.ai["I"]
    before = set()
    add = set()
    after = set()
    post = set()
    mem = []
    if kind == "send":
        term = src.term(sid, st, b)
        if j == a:
            if src.in_suffix(sid, st):
                mem.append((f"{sid}:{st-1}:binding", src.bound_value(b, sid, st)))
            add.update(atom(g) for g in event.generated)
            after.add(term)
        if j == i:
            post.add(term)
    elif kind == "inject" and j == i:
        before.add(src.term(sid, st, b))
    elif kind in ("receive", "decision") and j == r:
        if slot in src.checks:
            expected = row["term"]
            before.update((expected[2], atom(src.inv[expected[1]])))
        if kind == "receive":
            term = src.term(sid, st, b)
            if slot in src.relay_slots:
                before.add(atom(src.inv[term[1]]))
            post.add(term)
    return Plan(
        *map(frozenset, (before, add, after, post)), tuple(mem), event.memory[j]
    )


def horn_rules(src):
    """Exactly the finite constructor/deconstructor rules of source closure."""
    for t in src.universe:
        if t[0] == "c":
            yield frozenset(t[1]), t
            for u in t[1]:
                yield frozenset((t,)), u
        elif t[0] == "e":
            yield frozenset((atom(t[1]), t[2])), t
            yield frozenset((t, atom(src.inv[t[1]]))), t[2]


def term_blocks(src, initial, plans):
    upper = src._close(
        initial | frozenset().union(*(p.add | p.post for p in plans.values()))
    )
    variable = upper - initial
    parent = {t: t for t in variable}

    def find(t):
        while parent[t] != t:
            parent[t] = parent[parent[t]]
            t = parent[t]
        return t

    for prem, con in horn_rules(src):
        if con not in variable or not prem <= upper:
            continue
        for t in prem & variable:
            parent[find(t)] = find(con)
    groups = defaultdict(set)
    for t in variable:
        groups[find(t)].add(t)
    return upper, sorted(
        (frozenset(v) for v in groups.values()),
        key=lambda g: tuple(sorted(map(render, g))),
    )


def enumerate_factor(initial, updates, cap):
    states = [initial]
    ids = {initial: 0}
    edges = []
    for u, x in enumerate(states):
        for label, update in updates:
            y = update(x)
            if y is None:
                continue
            if y not in ids:
                need(
                    len(states) < cap,
                    "Observer factor location cap exceeded; no export",
                )
                ids[y] = len(states)
                states.append(y)
            need(
                len(edges) < 500000,
                "Intermediate observer edge cap exceeded; no export",
            )
            edges.append((u, ids[y], label, []))
    return states, edges


def factor_agent(src, j, events, cap):
    plans = {l: plan(src, j, e) for l, e in events.items()}
    initial = src.initial.terms[j]
    upper, blocks = term_blocks(src, initial, plans)
    enabled = {l for l, p in plans.items() if (p.before | p.after) <= upper}
    factors = []
    edge_total = 0
    for group in blocks:
        updates = []
        for label, p in plans.items():
            if label not in enabled:
                continue
            before = p.before & group
            add = p.add & group
            after = p.after & group
            post = p.post & group

            def update(x, before=before, add=add, after=after, post=post, group=group):
                if not before <= x:
                    return None
                y = src._close(initial | x | add) & group if add else x
                if not after <= y:
                    return None
                return src._close(initial | y | post) & group if post else y

            updates.append((label, update))
        states, edges = enumerate_factor(frozenset(), updates, cap)
        edge_total += len(edges)
        need(edge_total <= 1000000, "Intermediate observer cap exceeded; no export")
        factors.append(
            {"kind": "terms", "group": group, "states": states, "edges": edges}
        )
    keys = sorted(
        {k for p in plans.values() for k, v in p.memory_before + p.memory_add}
        | set(dict(src.initial.memory[j]))
    )
    for key in keys:
        updates = []
        for label, p in plans.items():
            if label not in enabled:
                continue
            before = dict(p.memory_before).get(key)
            add = dict(p.memory_add).get(key)

            def update(x, before=before, add=add):
                if before is not None and x != before:
                    return None
                if add is not None and x is not False:
                    return None
                return x if add is None else add

            updates.append((label, update))
        # None is reserved for a disabled transition; False denotes empty slot.
        states, edges = enumerate_factor(
            dict(src.initial.memory[j]).get(key, False), updates, cap
        )
        edge_total += len(edges)
        need(edge_total <= 1000000, "Intermediate observer cap exceeded; no export")
        factors.append({"kind": "memory", "key": key, "states": states, "edges": edges})
    if not factors:
        factors.append(
            {
                "kind": "constant",
                "states": [False],
                "edges": [(0, 0, l, []) for l in sorted(enabled)],
            }
        )
    return initial, upper, factors, enabled


def compile_factored(src, *, max_locations=10000, max_edges=500000, sparse=True):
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
        indeg = defaultdict(int)
        for u, v, ev in edges:
            if ev not in event_ids:
                event_ids[ev] = len(event_ids) + 1
                events[event_ids[ev]] = ev
            label = event_ids[ev]
            table[u].append(v)
            ee.append((u, v, label))
            indeg[v] += 1
        queue = deque(i for i in range(len(states)) if not indeg[i])
        count = 0
        while queue:
            u = queue.popleft()
            count += 1
            for v in table[u]:
                depth[v] = max(depth.get(v, 0), depth[u] + 1)
                indeg[v] -= 1
                if indeg[v] == 0:
                    queue.append(v)
        need(count == len(states), "Cyclic control graph")
        max_actions += max(depth.values())
        exec_edges.append(ee)
    factors = []
    constants = []
    uppers = []
    amap = {}
    enabled = set(events)
    intermediate = 0
    for j, a in enumerate(src.agents):
        initial, upper, fs, possible = factor_agent(src, j, events, max_locations)
        constants.append(initial)
        uppers.append(upper)
        enabled &= possible
        amap[a] = list(range(src.n + len(factors), src.n + len(factors) + len(fs)))
        for f in fs:
            intermediate += len(f["edges"])
            need(
                intermediate <= 1000000, "Intermediate network cap exceeded; no export"
            )
            f["owner"] = a
            factors.append(f)
            enabled &= {l for _, _, l, _ in f["edges"]}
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
    target = atom(src.policy["target_term"])
    const_target = target in constants[src.ai["I"]]
    if const_target:
        for ps in vals[0].values():
            ps.append(0)
    local_states = [
        [{"phase": list(p), "foreign_bindings": sorted(w)} for p, w in ss]
        for ss in local
    ]
    factor_meta = []
    for f in factors:
        a = f["owner"]
        kind = f["kind"]
        vv = {}
        desc = []
        for l, x in enumerate(f["states"]):
            if kind == "terms":
                vv[l] = [0] if a == "I" and target in x else []
                desc.append({"terms": sorted(map(render, x)), "decisions": {}})
            elif kind == "memory":
                vv[l] = [
                    p
                    for p, _, owner, fact in br
                    if owner == a and fact == (f["key"], x)
                ]
                desc.append(
                    {"terms": [], "decisions": {} if x is False else {f["key"]: x}}
                )
            else:
                vv[l] = []
                desc.append({"terms": [], "decisions": {}})
        vals.append(vv)
        all_edges.append([e for e in f["edges"] if e[2] in enabled])
        local_states.append(desc)
        factor_meta.append(
            {
                "owner": a,
                "kind": kind,
                "terms": sorted(map(render, f.get("group", ()))),
                "key": f.get("key"),
            }
        )
    counts = [len(x) for x in local] + [len(f["states"]) for f in factors]
    # Drop a label from a factor only if every local state has its self-loop.
    # One shared anchor retains all labels to serialize distinct session events.
    anchor = src.n
    dense_edges = sum(map(len, all_edges))
    if sparse:
        for c in range(src.n + 1, len(all_edges)):
            self_counts = defaultdict(int)
            for u, v, l, _ in all_edges[c]:
                if u == v:
                    self_counts[l] += 1
            inert = {l for l, n in self_counts.items() if n == counts[c]}
            all_edges[c] = [e for e in all_edges[c] if e[2] not in inert]
    participants = defaultdict(list)
    for c, edges in enumerate(all_edges):
        for l in sorted({e[2] for e in edges}):
            participants[l].append(c)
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
    obs_text = "".join(
        f"{a}: " + " ".join(map(str, cs)) + "\n" for a, cs in amap.items()
    )
    meta = {
        "format": "TimeSec-K dependency-factorised NTA v1",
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
        "session_count": src.n,
        "observer_factorisation": True,
        "sparse_observers": sparse,
        "sync_anchor": anchor,
        "dense_edge_count": dense_edges,
        "participants": dict(participants),
        "observer_factors": factor_meta,
        "constant_terms": {
            a: sorted(map(render, constants[j])) for j, a in enumerate(src.agents)
        },
        "possible_terms": {a: len(uppers[j]) for j, a in enumerate(src.agents)},
        "events": {
            l: {
                "event": list(e.event),
                "guards": [list(x) for x in e.guards],
                "generated": list(e.generated),
            }
            for l, e in events.items()
        },
        "local_states": local_states,
    }
    return {
        "text": text,
        "observers": obs_text,
        "metadata": meta,
        "local": local,
        "factors": factors,
        "constants": constants,
        "agent_order": tuple(src.agents),
    }


def encode(b, src, s):
    loc = []
    for sid, p in enumerate(s.phases, 1):
        wrong = frozenset(
            st for i, st in src.bindings if i == sid and src.foreign_binding(s, i, st)
        )
        loc.append(b["local"][sid - 1].index((p, wrong)))
    for f in b["factors"]:
        j = src.ai[f["owner"]]
        kind = f["kind"]
        value = (
            s.terms[j] & f["group"]
            if kind == "terms"
            else dict(s.memory[j]).get(f["key"], False) if kind == "memory" else False
        )
        loc.append(f["states"].index(value))
    return tuple(loc)


def decode(b, loc):
    n = len(b["local"])
    terms = [set(x) for x in b["constants"]]
    mem = [set() for _ in terms]
    for f, l in zip(b["factors"], loc[n:]):
        j = b["agent_order"].index(f["owner"])
        x = f["states"][l]
        if f["kind"] == "terms":
            terms[j].update(x)
        elif f["kind"] == "memory" and x is not False:
            mem[j].add((f["key"], x))
    return State(
        tuple(ss[l][0] for ss, l in zip(b["local"], loc)),
        tuple(map(frozenset, terms)),
        tuple(map(frozenset, mem)),
    )
