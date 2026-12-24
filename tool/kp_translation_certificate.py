"""Additional independent obligations for the finite active KP translation.

The typed ProToc parser and the audited extension descriptors are trusted
interfaces. This module does not invoke build(), emit_network(), compile_agent()
or closed(). It checks the reference execution skeleton directly from the
parsed schedule, the finite vocabulary, local seed ownership, location layout,
and ALL atomic valuations in the final network. The existing independent Horn
transition audit checks the transition relation separately.
"""

from collections import Counter, defaultdict, deque
import re
from kp_finite_knowledge import Atom, Concat, Enc
from protoc_to_nta_real_delay import parse_L
from scenario_tools import parse_nta


def require(condition, message):
    if not condition:
        raise ValueError("Translation certificate: " + message)


def read_locations(block):
    rows = re.findall(r"(?m)^location\s+(\d+)\s*\n(.*?)^end\s*$", block, re.S | re.M)
    ids = [int(x) for x, _ in rows]
    require(
        ids and len(ids) == len(set(ids)) and not any(b.strip() for _, b in rows),
        "invalid location set or nonempty invariant",
    )
    return set(ids)


def read_values(block):
    locs = read_locations(block)
    matches = re.findall(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)
    require(len(matches) == 1, "missing or duplicate valuation block")
    vals = {}
    for row in matches[0].splitlines():
        if not row.strip():
            continue
        loc, *ps = map(int, row.split())
        require(
            loc in locs
            and loc not in vals
            and len(ps) == len(set(ps))
            and all(p >= 0 for p in ps),
            "invalid valuation row",
        )
        vals[loc] = set(ps)
    require(set(vals) == locs, "valuation must cover every location")
    return vals


def reference_skeleton(reference, runs):
    """Independent reference specification for active mode (zero min latency).

    This is deliberately not the general inherited timed ProToc converter.
    Numbering is an encoding convention; steps are from the parsed source.
    """
    _, blocks, _ = parse_nta(reference)
    n = len(runs)
    count = sum(len(r.steps) for r in runs)
    require(1 <= n <= 3 and 1 <= count <= 12, "active source outside certified bounds")
    require(
        re.findall(r"(?m)^clocks (\d+)$", reference) == [str(n)],
        "reference clock count",
    )
    require(len(blocks) >= n, "missing reference sessions")
    label = 1
    prop = 0
    edges_checked = 0
    for c, r in enumerate(runs):
        require(1 <= len(r.steps) <= 6, "unsupported session length")
        block, edges = blocks[c]
        m = len(r.steps)
        locs = set(range(2 * m + 1))
        require(read_locations(block) == locs, "reference phase locations")
        exp = Counter()
        for i, s in enumerate(r.steps, 1):
            require(
                s.sid == c + 1 and s.step == i and s.label == label,
                "reference session/step/label sequence",
            )
            require(
                s.kind == "honest"
                and s.D == 0
                and not (s.G or s.resets or s.uses or s.uses_ge),
                "active source must have zero min latency and no inherited ages",
            )
            exp[(2 * i - 2, 2 * i - 1, count + label, f"reset x{c}")] += 1
            exp[(2 * i - 1, 2 * i, label, f"x{c} >= 0")] += 1
            label += 1
        require(
            Counter((e.src, e.dst, e.label, e.body.strip()) for e in edges) == exp,
            "reference SEND/DELIVER guard, reset or order mismatch",
        )
        require(
            read_values(block) == {l: {prop + l} for l in locs},
            "reference phase valuation mismatch",
        )
        prop += len(locs)
        edges_checked += len(edges)
    return edges_checked


def term_tree(t):
    """Traverse independently of compiler subterms()."""
    stack = [t]
    result = set()
    while stack:
        item = stack.pop()
        result.add(item)
        if isinstance(item, Concat):
            stack.extend(item.parts)
        elif isinstance(item, Enc):
            stack.extend((item.key, item.payload))
        else:
            require(isinstance(item, Atom), "unsupported term")
    return result


def atomic_id(s):
    require(
        isinstance(s, str) and re.fullmatch(r"p(?:0|[1-9][0-9]*)", s) is not None,
        "invalid atom identifier",
    )
    return int(s[1:])


def local_valuations(model, obs, kp, events, runs, states_by_agent, rules, saturate):
    """Check concrete source semantics against every local proposition.

    Reserved sinks may hold otherwise absent facts, solely to keep symbols in
    the NTA alphabet. They have no incoming edge from ordinary states.
    """
    policy = kp["key_policy"]
    agents = tuple(policy["agents"])
    n = len(runs)
    require(
        agents in (("A", "B", "I"), ("A", "B", "I", "S"))
        and set(kp["components"]) == set(agents),
        "agent inventory",
    )
    public = {Atom(t) for t in policy["public"]}
    inverses = {Atom(k): Atom(v) for k, v in policy["inverses"].items()}
    require(
        set(policy["initial"]) == set(agents)
        and all(inverses.get(v) == k for k, v in inverses.items()),
        "explicit ownership/involution",
    )
    require({Atom(a) for a in agents} <= public, "nonpublic identity")
    require(
        all(v == k or not (k in public and v in public) for k, v in inverses.items()),
        "both directions public",
    )
    seeds = {a: public | {Atom(t) for t in policy["initial"][a]} for a in agents}
    require(
        all((s - public) <= set(inverses) for s in seeds.values()),
        "private item is not a declared key",
    )
    require(
        kp["initial"] == {a: sorted(t.pretty() for t in s) for a, s in seeds.items()},
        "initial inventory differs from policy",
    )
    universe = set(inverses) | set().union(*seeds.values())
    gen = Counter(t for e in events for t in e.generated)
    require(
        all(v == 1 for v in gen.values())
        and not set(gen) & set().union(*seeds.values()),
        "fresh generation is not unique/disjoint",
    )
    for e in events:
        universe.update(term_tree(e.term))
        universe.update(e.generated)
        require(
            not e.generated
            or (
                e.phase == "send"
                and e.actor != "I"
                and e.generated <= term_tree(e.term)
            ),
            "invalid generation event",
        )
    require(
        all(t.key in inverses for t in universe if isinstance(t, Enc)),
        "undeclared encryption key",
    )
    require(
        {t for t in universe if isinstance(t, Atom)}
        <= set(gen) | set().union(*seeds.values()),
        "undeclared atom",
    )
    require(
        kp["universe"] == sorted(t.pretty() for t in universe),
        "finite vocabulary differs from source/events",
    )
    require(len(set(e.label for e in events)) == len(events), "event label collision")
    _, blocks, _ = parse_nta(model)
    require(
        len(blocks) == n + len(agents), "unexpected execution or observation component"
    )
    require(
        {a: kp["components"][a]["component"] for a in agents}
        == {a: n + i for i, a in enumerate(agents)},
        "component assignment",
    )
    lines = obs.splitlines()
    require(
        lines == [f"{a}: {n+i}" for i, a in enumerate(agents)] + [f"G: {n} {n+1}"],
        "observer declarations differ from intended partition",
    )
    values = [read_values(b) for b, _ in blocks]
    owner = {}
    for c, vals in enumerate(values):
        for loc, ps in vals.items():
            if c < n:
                require(len(ps) == 1, "nonunique execution location marker")
            for p in ps:
                require(owner.setdefault(p, c) == c, "atom appears in two components")
    execution = [p for vals in values[:n] for ps in vals.values() for p in ps]
    require(
        len(execution) == len(set(execution)), "duplicate execution location marker"
    )
    selected = {t for t in universe if isinstance(t, Atom) and "#" in t.name} | {
        e.term for e in events
    }
    term_keys = {f"{a}:{t.pretty()}" for a in agents for t in selected}
    props = kp["properties"]
    other_keys = {
        k
        for k in props
        if k.count(":") >= 2 and k.split(":", 2)[1] in ("decision", "timing", "binding")
    }
    require(
        set(props) == term_keys | other_keys
        and not term_keys & other_keys
        and all(k.split(":", 1)[0] in agents for k in other_keys),
        "missing or extra term proposition",
    )
    pids = {k: atomic_id(v) for k, v in props.items()}
    require(
        len(set(pids.values())) == len(pids) and set(pids.values()) <= set(owner),
        "semantic atom alias or undeclared atom",
    )
    term_values = 0
    memory_values = 0
    local_states = 0
    location_markers = set(execution)
    for a in agents:
        d = kp["components"][a]
        c = d["component"]
        states = states_by_agent[a]
        dead = d["unreachable_reserved_location"]
        vals = values[c]
        require(
            type(dead) is int
            and dead == len(states)
            and set(vals) == set(range(dead + 1)),
            "local location numbering or reserved sink",
        )
        require(
            states and states[0] == (saturate(seeds[a], rules), frozenset()),
            "initial closed state",
        )
        require(
            all(
                terms <= universe and saturate(terms, rules) == terms
                for terms, _ in states
            ),
            "nonclosed or out-of-universe local state",
        )
        _, edges = blocks[c]
        adj = defaultdict(set)
        require(
            all(
                e.src in vals
                and e.dst in vals
                and not (e.src != dead and e.dst == dead)
                and not (e.src == dead and e.dst != dead)
                for e in edges
            ),
            "reachable reserved sink or invalid local edge",
        )
        for e in edges:
            adj[e.src].add(e.dst)
        seen = {0}
        q = deque([0])
        while q:
            for l in adj[q.popleft()] - seen:
                seen.add(l)
                q.append(l)
        require(
            seen == set(range(dead)),
            "ordinary local state is not constructively reachable",
        )
        blocked = {e.label for e in edges if e.src == dead}
        require(
            blocked == set(d["permanently_blocked_labels"])
            and not blocked & {e.label for e in edges if e.src != dead}
            and len(edges) == d["transitions"],
            "reserved synchronization metadata",
        )
        expected = [set() for _ in vals]

        def check_fact(key, truth, kind):
            p = pids[key]
            truth = set(truth) or {dead}
            require(
                owner.get(p) == c and {l for l, ps in vals.items() if p in ps} == truth,
                kind + " valuation mismatch: " + key,
            )
            for l in truth:
                expected[l].add(p)

        for t in selected:
            check_fact(
                a + ":" + t.pretty(),
                [l for l, (terms, _) in enumerate(states) if t in terms],
                "term",
            )
            term_values += len(states) + 1
        for k in sorted(other_keys):
            if not k.startswith(a + ":"):
                continue
            # The existing independent outcome/slot audit checks the exact key
            # inventory. Here independently ensure that all such valuations
            # and location-marker complements are exact.
            _, kind, rest = k.split(":", 2)
            slot, value = rest.rsplit(":", 1)
            if kind == "binding":
                slot += ":binding"
            check_fact(
                k,
                [l for l, (_, mem) in enumerate(states) if (slot, value) in mem],
                "memory",
            )
            memory_values += len(states) + 1
        for l, ps in vals.items():
            remainder = ps - expected[l]
            require(
                len(remainder) == 1
                and expected[l] <= ps
                and not remainder & set(pids.values())
                and not remainder & location_markers,
                "unexpected or aliased local state marker",
            )
            location_markers.update(remainder)
        local_states += len(states)
    return {
        "certificate_version": 1,
        "term_valuation_checks": term_values,
        "memory_valuation_checks": memory_values,
        "ordinary_local_states": local_states,
        "location_markers": len(location_markers),
        "finite_terms": len(universe),
        "semantic_atoms": len(pids),
        "unique_event_labels": len(events),
    }


def timing_rules(model, metadata, events, runs):
    """Independent guard/reset obligations for the FINAL active network.

    Recompute clock origins and complementary acceptance/rejection predicates
    from the typed source and explicit policy. Does not use any of the shared
    deadline/age planners or guard-construction helpers. Existing extension
    audits check control-flow endpoints and binding substitution separately.
    """
    kp = metadata["kp_knowledge"]
    a = metadata["active_delivery"]
    policy = kp["key_policy"]
    n = len(runs)
    refs = {f"{s.sid}:{s.step}": s for r in runs for s in r.steps}
    by_label = {e.label: e for e in events}
    expected_metadata = [
        {
            "run": f"r{e.component+1}",
            "sid": e.session,
            "step": e.step,
            "phase": e.phase,
            "sender": e.actor,
            "receiver": e.receiver,
            "owner": e.actor if e.phase in ("send", "drop") else e.receiver,
            "source_label": e.label,
            "labels": [e.label],
            "execution_component": e.component,
            "message": e.term.pretty(),
            "generated": sorted(t.pretty() for t in e.generated),
        }
        for e in events
    ]
    require(
        metadata["events"] == expected_metadata,
        "event metadata does not match typed events",
    )
    gen = {}
    source_generation = policy.get("extra_generation", {})
    for e in events:
        for t in e.generated:
            require(t not in gen, "duplicate clock origin")
            gen[t] = e
        # All generation in active mode is from the explicit source slot.
        if e.phase == "send" and e.actor != "I" and e.label <= 2 * len(refs):
            require(
                e.generated
                == frozenset(
                    Atom(t) for t in source_generation.get(f"{e.session}:{e.step}", [])
                ),
                "generation differs from source policy",
            )
        elif e.generated:
            require(False, "generation outside original honest SEND")
    clocks = n
    deadline_by_slot = {}
    resets = defaultdict(set)
    for slot, limit in sorted(
        policy.get("receiver_deadlines", {}).items(),
        key=lambda x: tuple(map(int, x[0].split(":"))),
    ):
        require(
            slot in refs and isinstance(refs[slot].L_term, Enc),
            "invalid deadline source",
        )
        s = refs[slot]
        e = gen.get(s.L_term.payload)
        require(
            e is not None
            and e.session == s.sid
            and e.step < s.step
            and e.actor == s.receiver,
            "deadline origin is not the earlier receiver challenge",
        )
        deadline_by_slot[slot] = (clocks, limit)
        resets[e.label].add(clocks)
        clocks += 1
    decisions = a.get("decisions", [])
    valid = {}
    age_terms = set()
    for d in decisions:
        slot = f'{d["session"]}:{d["step"]}'
        ref = refs[slot]
        t = parse_L(d["message"])
        rule = policy["receiver_checks"][slot]
        ok = (
            isinstance(t, Enc)
            and isinstance(t.payload, Atom)
            and t.key == ref.L_term.key
            and (rule == "ciphertext_shape" or t.payload == ref.L_term.payload)
        )
        require(
            d["outcome"] == ("accept" if ok else "reject"),
            "content decision differs from rule",
        )
        valid[d["decision_label"]] = ok
        if ok and slot in policy.get("received_term_max_age", {}):
            age_terms.add(t.payload)
    age_clock = {}
    for t in sorted(age_terms, key=lambda x: x.pretty()):
        e = gen.get(t)
        require(e is not None, "actual payload has no generation clock origin")
        age_clock[t] = clocks
        resets[e.label].add(clocks)
        clocks += 1
    require(
        re.findall(r"(?m)^clocks (\d+)$", model) == [str(clocks)],
        "final clock count mismatch",
    )
    # Independently derive the only permitted guard/reset set for every event.
    guards = {}
    writes = {}
    for e in events:
        guards[e.label] = set()
        writes[e.label] = set()
        if e.phase == "send":
            writes[e.label] = {e.component} | resets[e.label]
        elif e.phase == "deliver":
            guards[e.label] = {(e.component, ">=", 0)}
        elif e.phase not in ("drop", "accept", "reject"):
            require(False, "unsupported phase")
    checked_decisions = 0
    for d in decisions:
        slot = f'{d["session"]}:{d["step"]}'
        lab = d["decision_label"]
        dl = deadline_by_slot.get(slot)
        require(lab in by_label, "missing decision event")
        if not valid[lab]:
            require(
                by_label[lab].phase == "reject"
                and not any(k in d for k in ("timeout_label", "age_reject_label")),
                "invalid content may not take timing outcomes",
            )
            checked_decisions += 1
            continue
        require(
            by_label[lab].phase == "accept", "valid content missing acceptance event"
        )
        if dl:
            c, b = dl
            guards[lab].add((c, "<=", b))
            l = d["timeout_label"]
            require(
                l in by_label and by_label[l].phase == "reject", "missing timeout event"
            )
            guards[l] = {(c, ">", b)}
            checked_decisions += 1
        else:
            require("timeout_label" not in d, "undeclared timeout")
        if slot in policy.get("received_term_max_age", {}):
            t = parse_L(d["message"]).payload
            c = age_clock[t]
            b = policy["received_term_max_age"][slot]
            guards[lab].add((c, "<=", b))
            l = d["age_reject_label"]
            require(
                l in by_label and by_label[l].phase == "reject",
                "missing actual-age rejection event",
            )
            guards[l] = {(c, ">", b)} | ({(dl[0], "<=", dl[1])} if dl else set())
            checked_decisions += 1
        else:
            require("age_reject_label" not in d, "undeclared actual-age rejection")
        checked_decisions += 1
    # The complete label alphabet includes one execution edge for each event.
    # No extra clock reader or reset can escape the local table checks.
    _, blocks, _ = parse_nta(model)
    seen = set()
    checks = 0
    for c, (_, edges) in enumerate(blocks[:n]):
        for e in edges:
            require(
                e.label in by_label
                and e.label not in seen
                and by_label[e.label].component == c,
                "missing/duplicate execution event label",
            )
            seen.add(e.label)
            gs = []
            rs = []
            for raw in e.body.splitlines():
                raw = raw.strip()
                if not raw:
                    continue
                if re.fullmatch(r"reset(?: x\d+)+", raw):
                    rs.extend(int(x[1:]) for x in raw.split()[1:])
                else:
                    m = re.fullmatch(r"x(\d+) (<=|>=|<|>|=|==) (-?\d+)", raw)
                    require(m is not None, "invalid guard syntax")
                    gs.append((int(m[1]), m[2], int(m[3])))
            require(
                Counter(gs) == Counter(guards[e.label])
                and Counter(rs) == Counter(writes[e.label]),
                "independent guard/reset mismatch at label " + str(e.label),
            )
            checks += 1
    require(seen == set(by_label), "incomplete execution event alphabet")
    return {
        "final_execution_edges_checked": checks,
        "clock_origins_checked": len(deadline_by_slot) + len(age_clock),
        "decision_outcome_edges_checked": checked_decisions,
    }
