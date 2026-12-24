"""Finite single assignment at a checked receive, followed by explicit relays.

Only an atomic decrypted payload is bound. The ground expected payload is a
placeholder in the final outgoing message of that receiver. Its replacement
is capture-free (terms contain no binders); key positions are not supported.
Branches retain distinct execution endpoints and a private local binding.
"""

from collections import Counter
import re
from kp_finite_knowledge import Atom, Enc, Concat, Event
from kp_active_delivery import parse_candidate
from scenario_tools import parse_nta, BLOCK, TRANS


def validate_policy(policy):
    if "binding_ends" in policy:
        raise ValueError(
            "Explicit binding segments (binding_ends) require the source DBM backend; NTA translation is not implemented"
        )
    if "receiver_bindings" not in policy:
        if "binding_relays" in policy:
            raise ValueError("binding_relays requires receiver_bindings")
        return {}
    bindings = policy["receiver_bindings"]
    if (
        policy.get("observe_receiver_decisions") is not True
        or not isinstance(bindings, dict)
        or len(bindings) != 1
    ):
        raise ValueError(
            "receiver_bindings requires own decision memory and exactly one checked slot"
        )
    for slot, placeholder in bindings.items():
        if (
            slot not in policy.get("receiver_checks", {})
            or not isinstance(placeholder, str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:#\d{1,2})?", placeholder)
        ):
            raise ValueError(
                "Binding must map a checked slot to its expected atomic payload"
            )
    if "binding_relays" in policy:
        relays = policy["binding_relays"]
        if (
            not isinstance(relays, list)
            or not relays
            or any(
                not isinstance(x, str) or not re.fullmatch(r"[1-9]\d?:[1-9]\d?", x)
                for x in relays
            )
            or len(set(relays)) != len(relays)
        ):
            raise ValueError(
                "binding_relays must be a nonempty ordered list of distinct session:step slots"
            )
    return bindings


def substitute(term, old, new):
    if isinstance(term, Atom):
        return new if term == old else term
    if isinstance(term, Enc):
        if old in term.key.atoms():
            raise ValueError(
                "Binding substitution in encryption key position is unsupported"
            )
        return Enc(term.key, substitute(term.payload, old, new))
    if isinstance(term, Concat):
        return Concat(tuple(substitute(t, old, new) for t in term.parts))
    raise ValueError("Unsupported successor term")


def plan(base, active, policy):
    bindings = validate_policy(policy)
    if not bindings:
        return None, []
    slot, placeholder = next(iter(bindings.items()))
    sid, step = map(int, slot.split(":"))
    events = {
        (e.session, e.step, e.phase): e
        for e in base
        if e.actor != "I" and e.phase in ("send", "deliver")
    }
    target = events.get((sid, step, "deliver"))
    old = Atom(placeholder)
    last = max(e.step for e in base if e.session == sid)
    if (
        not target
        or step >= last
        or not isinstance(target.term, Enc)
        or target.term.payload != old
    ):
        raise ValueError(
            "Binding requires checked atomic encrypted payload and a successor"
        )
    relays = policy.get("binding_relays", [])
    if relays != [f"{sid}:{i}" for i in range(step + 1, last)]:
        raise ValueError(
            "Binding relays must explicitly list all intermediate suffix slots in order; without relays only one final successor is supported"
        )
    pairs = []
    owner = target.receiver
    for i in range(step + 1, last + 1):
        send = events.get((sid, i, "send"))
        deliver = events.get((sid, i, "deliver"))
        if (
            not send
            or not deliver
            or send.actor != owner
            or send.generated
            or old not in send.term.atoms()
            or f"{sid}:{i}" in policy.get("delivery_choices", {})
        ):
            raise ValueError(
                "Bound suffix requires reference-only consecutive sends by previous receiver, placeholder occurrence and no fresh generation"
            )
        if i < last and (not isinstance(send.term, Enc) or send.term.payload != old):
            raise ValueError("Intermediate relay requires one atomic encrypted payload")
        substitute(send.term, old, old)
        pairs.append((send, deliver))
        owner = send.receiver
    variants = []
    for d in active["decisions"]:
        if (d["session"], d["step"]) != (sid, step) or d["outcome"] != "accept":
            continue
        t = parse_candidate(d["message"])
        if not isinstance(t, Enc) or not isinstance(t.payload, Atom):
            raise ValueError("Binding requires a decrypted atomic payload")
        variants.append(
            (d, t.payload, [substitute(send.term, old, t.payload) for send, _ in pairs])
        )
    if not variants or not any(d["match"] for d, _, _ in variants):
        raise ValueError("Binding lacks normal continuation")
    return (slot, pairs, old), variants


def _vals(block):
    return re.search(r"(?m)^valuation\n(.*?)^end\s*$", block, re.S | re.M)


def extend(env, events, active, policy, base_events):
    spec, variants = plan(base_events, active, policy)
    if not spec:
        return env, events, active
    slot, pairs, old = spec
    c = pairs[0][0].component
    _, blocks, _ = parse_nta(env + "end #network\n")
    block, edges = blocks[c]
    loc = 1 + max(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
    prop = 1 + max(
        int(p) for b, _ in blocks for p in re.findall(r"(?m)^\d+ (\d+)\s*$", b)
    )
    label = max(e.label for e in events) + 1
    records = []
    newloc = []
    newedges = []
    newval = []
    extra = []
    seen = set()
    refvals = {
        int(s.split()[0]): int(s.split()[1])
        for s in _vals(block)[1].splitlines()
        if s.strip()
    }
    for d, value, msgs in variants:
        source = d["accepted_location"]
        bind_label = d["decision_label"]
        bind_slot = slot
        for (send, deliver), msg in zip(pairs, msgs):
            common = dict(
                slot=bind_slot,
                component=c,
                receiver=send.actor,
                placeholder=old.pretty(),
                bound_value=value.pretty(),
                decision_label=bind_label,
                accepted_location=source,
                message=msg.pretty(),
                match=d["match"],
                next_step=send.step,
            )
            if d["match"]:
                rec = dict(
                    common,
                    send_label=send.label,
                    deliver_label=deliver.label,
                    transit_location=2 * send.step - 1,
                    completion_location=2 * send.step,
                    transit_atom="p" + str(refvals[2 * send.step - 1]),
                    completion_atom="p" + str(refvals[2 * send.step]),
                )
            else:
                transit, done = loc, loc + 1
                p, q = "p" + str(prop), "p" + str(prop + 1)
                newloc.extend(
                    [f"location {transit}\nend\n\n", f"location {done}\nend\n\n"]
                )
                newval.extend([f"{transit} {prop}\n", f"{done} {prop+1}\n"])
                newedges.extend(
                    [
                        f"transition {source} {transit} {label}\nreset x{c}\nend\n\n",
                        f"transition {transit} {done} {label+1}\nx{c} >= 0\nend\n\n",
                    ]
                )
                extra.extend(
                    [
                        Event(
                            label,
                            "send",
                            send.actor,
                            send.receiver,
                            msg,
                            frozenset(),
                            send.session,
                            send.step,
                            c,
                        ),
                        Event(
                            label + 1,
                            "deliver",
                            send.actor,
                            send.receiver,
                            msg,
                            frozenset(),
                            send.session,
                            send.step,
                            c,
                        ),
                    ]
                )
                rec = dict(
                    common,
                    send_label=label,
                    deliver_label=label + 1,
                    transit_location=transit,
                    completion_location=done,
                    transit_atom=p,
                    completion_atom=q,
                )
                active["descriptions"][
                    d["accepted_atom"]
                ] = f"Session {send.session}, step {pairs[0][0].step-1}: accepted and bound {value.pretty()} (wrong payload); continuation enabled"
                active["descriptions"][
                    p
                ] = f"Session {send.session}, step {send.step}: bound successor SEND {msg.pretty()}"
                active["descriptions"][q] = (
                    f"Session {send.session}, step {send.step}: bound successor DELIVER {msg.pretty()} (wrong binding completed)"
                    if len(pairs) == 1
                    else f"Session {send.session}, step {send.step}: bound successor DELIVER {msg.pretty()} (wrong binding)"
                )
                loc += 2
                prop += 2
                label += 2
            if (bind_label, rec["send_label"]) not in seen:
                records.append(rec)
                seen.add((bind_label, rec["send_label"]))
            source = rec["completion_location"]
            bind_label = rec["deliver_label"]
            bind_slot = f"{send.session}:{send.step}"
    if newloc:
        block = block.replace(
            "transition ", "".join(newloc) + "transition ", 1
        ).replace("valuation\n", "".join(newedges) + "valuation\n", 1)
        v = _vals(block)
        block = block[: v.start(1)] + v[1] + "".join(newval) + block[v.end(1) :]
        m = list(BLOCK.finditer(env))[c]
        env = env[: m.start()] + block.rstrip() + "\n\n" + env[m.end() :]
    active["receiver_bindings"] = validate_policy(policy)
    active["binding_paths"] = records
    if policy.get("binding_relays"):
        active["binding_relays"] = policy["binding_relays"]
    if not policy.get("binding_relays"):
        active[
            "scope"
        ] += " Optional single atomic binding at a checked penultimate receipt; the receiver records the actual accepted payload and the final outgoing message uses that value. Rejections never bind. The substituted path ends after raw delivery, not a further receiver authentication claim."
    else:
        active[
            "scope"
        ] += " A checked atomic acceptance starts the declared relay chain. Rejections never bind."
    active["scope"] = active["scope"].replace(
        "a wrong accepted ground term is terminal, not a continuation or a general authentication verdict",
        "a wrong accepted ground term can continue only at the explicitly bound slot, not a general authentication verdict",
    )
    if policy.get("binding_relays"):
        active[
            "scope"
        ] += " Explicit consecutive relay chain: intermediate encrypted atomic receipts bind the receiving agent only if decryptable; each next send uses the recorded value. No extra attacker choices on the suffix."
    return env.rstrip() + "\n\n", sorted(events + extra, key=lambda e: e.label), active


def local_maps(active):
    reports = {}
    requirements = {}
    for r in (active or {}).get("binding_paths", []):
        key = r["slot"] + ":binding"
        v = r["bound_value"]
        reports[r["decision_label"]] = {key: v}
        want = (r["receiver"], key, v)
        previous = requirements.setdefault(r["send_label"], want)
        if previous != want:
            raise ValueError("Inconsistent binding SEND requirements")
    return reports, requirements


def audit_strip(model, base, active, policy):
    """Independently verify and remove just the continuation suffix.

    Previous audits then verify the reduced graph, original decisions and
    timing guards. All new locations must have exactly the declared edges.
    """
    spec, variants = plan(base, active, policy)
    if not spec or active.get("receiver_bindings") != validate_policy(policy):
        raise ValueError("Binding declaration/metadata mismatch")
    if active.get("binding_relays", []) != policy.get("binding_relays", []):
        raise ValueError("Relay metadata differs from policy")
    if policy.get("binding_relays"):
        return audit_chain(model, base, active, policy, spec, variants)
    slot, pairs, old = spec
    send, deliver = pairs[0]
    c = send.component
    variants = [(d, v, msgs[0]) for d, v, msgs in variants]
    records = active.get("binding_paths", [])
    expected = {d["decision_label"]: (d, value, msg) for d, value, msg in variants}
    if Counter(r["decision_label"] for r in records) != Counter(expected.keys()):
        raise ValueError("Binding decision coverage mismatch")
    _, blocks, _ = parse_nta(model)
    block, edges = blocks[c]
    vals = {
        int(s.split()[0]): tuple(map(int, s.split()[1:]))
        for s in _vals(block)[1].splitlines()
        if s.strip()
    }
    locs = set(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
    existing = {e.label for e in base}
    for b in active["branches"]:
        existing.update(
            [b["label"]]
            if b["kind"] == "drop"
            else [b["send_label"], b["deliver_label"]]
        )
    for d in active["decisions"]:
        existing.update(
            d[k]
            for k in ("decision_label", "timeout_label", "age_reject_label")
            if k in d
        )
    removed = set()
    labels = set()
    props = set()
    extra = []
    want = []
    sources = set()
    for r in records:
        d, value, msg = expected[r["decision_label"]]
        # Cross-check AST substitution against an independent token-level
        # rewrite of the source term. The policy prohibits substitution in keys.
        from protoc_to_nta_real_delay import parse_L

        token = r"(?<![A-Za-z0-9_#-])" + re.escape(old.pretty()) + r"(?![A-Za-z0-9_#-])"
        if parse_L(re.sub(token, lambda _: value.pretty(), send.term.pretty())) != msg:
            raise ValueError("Independent binding substitution mismatch")
        fields = dict(
            slot=slot,
            component=c,
            receiver=send.actor,
            placeholder=old.pretty(),
            bound_value=value.pretty(),
            accepted_location=d["accepted_location"],
            message=msg.pretty(),
            match=d["match"],
            next_step=send.step,
        )
        if any(r.get(k) != v for k, v in fields.items()):
            raise ValueError("Binding path differs from source and accepted payload")
        a, b = r["transit_location"], r["completion_location"]
        l, m = r["send_label"], r["deliver_label"]
        for loc, atom in [(a, r["transit_atom"]), (b, r["completion_atom"])]:
            if (
                type(loc) is not int
                or loc not in locs
                or not isinstance(atom, str)
                or not re.fullmatch(r"p\d+", atom)
                or vals.get(loc) != (int(atom[1:]),)
            ):
                raise ValueError("Binding location valuation mismatch")
        if d["match"]:
            if (a, b, l, m) != (
                2 * send.step - 1,
                2 * send.step,
                send.label,
                deliver.label,
            ):
                raise ValueError("Normal binding must retain reference successor")
        else:
            if (
                a == b
                or {a, b} & removed
                or a <= 2 * send.step
                or b <= 2 * send.step
                or l == m
                or any(
                    type(x) is not int or x <= 0 or x in existing | labels
                    for x in (l, m)
                )
            ):
                raise ValueError("Binding location or label collision")
            if {r["transit_atom"], r["completion_atom"]} & props or r[
                "transit_atom"
            ] == r["completion_atom"]:
                raise ValueError("Binding proposition collision")
            props.update((r["transit_atom"], r["completion_atom"]))
            removed.update((a, b))
            labels.update((l, m))
            sources.add(d["accepted_location"])
            want.extend(
                [(d["accepted_location"], a, l, f"reset x{c}"), (a, b, m, f"x{c} >= 0")]
            )
            extra.extend(
                [
                    Event(
                        l,
                        "send",
                        send.actor,
                        send.receiver,
                        msg,
                        frozenset(),
                        send.session,
                        send.step,
                        c,
                    ),
                    Event(
                        m,
                        "deliver",
                        send.actor,
                        send.receiver,
                        msg,
                        frozenset(),
                        send.session,
                        send.step,
                        c,
                    ),
                ]
            )
    actual = Counter(
        (e.src, e.dst, e.label, e.body.strip())
        for e in edges
        if e.label in labels or e.src in removed | sources or e.dst in removed
    )
    if actual != Counter(want):
        raise ValueError("Unexpected binding continuation edges")
    for loc, body in re.findall(
        r"(?m)^location (\d+)\s*\n(.*?)^end\s*$", block, re.S | re.M
    ):
        if int(loc) in removed and body.strip():
            raise ValueError("Unexpected binding continuation invariant")
    for j, (b, es) in enumerate(blocks):
        if j == c:
            continue
        # New labels also appear on local knowledge components; the independent
        # local audit checks those. They must not appear in another execution.
        if j < len({e.component for e in base}) and any(e.label in labels for e in es):
            raise ValueError("Binding label shared by another session")
    all_exec_props = [
        p
        for j, (b, _) in enumerate(blocks[: len({e.component for e in base})])
        for line in _vals(b)[1].splitlines()
        if line.strip()
        for p in line.split()[1:]
    ]
    if len(all_exec_props) != len(set(all_exec_props)):
        raise ValueError("Binding execution proposition collision")
    b = TRANS.sub(lambda m: "" if int(m[3]) in labels else m[0], block)
    b = re.sub(
        r"(?m)^location (\d+)\s*\n(.*?)^end\s*$",
        lambda m: "" if int(m[1]) in removed else m[0],
        b,
        flags=re.S | re.M,
    )
    v = _vals(b)
    b = (
        b[: v.start(1)]
        + "".join(
            s + "\n"
            for s in v[1].splitlines()
            if s.strip() and int(s.split()[0]) not in removed
        )
        + b[v.end(1) :]
    )
    m = list(BLOCK.finditer(model))[c]
    reduced = model[: m.start()] + b.rstrip() + "\n\n" + model[m.end() :]
    return (
        reduced,
        extra,
        {
            "binding_paths_checked": len(records),
            "binding_continuation_edges_checked": len(want),
        },
    )


def audit_chain(model, base, active, policy, spec, variants):
    """Check every suffix record against reference terms and candidate payload.
    Reconstruct all expected wrong-branch edges, strip them and pass the base
    graph to existing independent receiver/timing audits.
    """
    from protoc_to_nta_real_delay import parse_L

    if active.get("binding_relays") != policy["binding_relays"]:
        raise ValueError("Relay metadata differs from policy")
    slot, pairs, old = spec
    c = pairs[0][0].component
    _, blocks, _ = parse_nta(model)
    block, edges = blocks[c]
    vals = {
        int(s.split()[0]): tuple(map(int, s.split()[1:]))
        for s in _vals(block)[1].splitlines()
        if s.strip()
    }
    locs = set(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
    records = active["binding_paths"]
    by = {r["decision_label"]: r for r in records}
    if len(by) != len(records):
        raise ValueError("Duplicate relay source label")
    existing = {e.label for e in base}
    for b in active["branches"]:
        existing.update(
            [b["label"]]
            if b["kind"] == "drop"
            else [b["send_label"], b["deliver_label"]]
        )
    for d in active["decisions"]:
        existing.update(
            d[k]
            for k in ("decision_label", "timeout_label", "age_reject_label")
            if k in d
        )
    removed = set()
    labels = set()
    props = set()
    extra = []
    want = []
    sources = set()
    visited = set()
    token = r"(?<![A-Za-z0-9_#-])" + re.escape(old.pretty()) + r"(?![A-Za-z0-9_#-])"
    for d, value, msgs in variants:
        source = d["accepted_location"]
        bind_label = d["decision_label"]
        bind_slot = slot
        for (send, deliver), msg in zip(pairs, msgs):
            if bind_label not in by:
                raise ValueError("Missing relay continuation")
            r = by[bind_label]
            visited_before = bind_label in visited
            visited.add(bind_label)
            if (
                parse_L(re.sub(token, lambda _: value.pretty(), send.term.pretty()))
                != msg
            ):
                raise ValueError("Independent relay substitution mismatch")
            fields = dict(
                slot=bind_slot,
                component=c,
                receiver=send.actor,
                placeholder=old.pretty(),
                bound_value=value.pretty(),
                accepted_location=source,
                message=msg.pretty(),
                match=d["match"],
                next_step=send.step,
            )
            if any(r.get(k) != v for k, v in fields.items()):
                raise ValueError("Relay record contradicts source or actual payload")
            a, b, l, m = (
                r[k]
                for k in (
                    "transit_location",
                    "completion_location",
                    "send_label",
                    "deliver_label",
                )
            )
            for i, atom in [(a, r["transit_atom"]), (b, r["completion_atom"])]:
                if (
                    type(i) is not int
                    or i not in locs
                    or not isinstance(atom, str)
                    or not re.fullmatch(r"p\d+", atom)
                    or vals.get(i) != (int(atom[1:]),)
                ):
                    raise ValueError("Relay valuation mismatch")
            if d["match"]:
                if (a, b, l, m) != (
                    2 * send.step - 1,
                    2 * send.step,
                    send.label,
                    deliver.label,
                ):
                    raise ValueError("Normal relay must retain reference edge")
            else:
                if (
                    visited_before
                    or a == b
                    or {a, b} & removed
                    or min(a, b) <= 2 * pairs[-1][0].step
                    or l == m
                    or any(
                        type(x) is not int or x <= 0 or x in existing | labels
                        for x in (l, m)
                    )
                ):
                    raise ValueError("Relay location or label collision")
                if {r["transit_atom"], r["completion_atom"]} & props or r[
                    "transit_atom"
                ] == r["completion_atom"]:
                    raise ValueError("Relay proposition collision")
                props.update((r["transit_atom"], r["completion_atom"]))
                removed.update((a, b))
                labels.update((l, m))
                sources.add(source)
                want.extend([(source, a, l, f"reset x{c}"), (a, b, m, f"x{c} >= 0")])
                extra.extend(
                    [
                        Event(
                            l,
                            "send",
                            send.actor,
                            send.receiver,
                            msg,
                            frozenset(),
                            send.session,
                            send.step,
                            c,
                        ),
                        Event(
                            m,
                            "deliver",
                            send.actor,
                            send.receiver,
                            msg,
                            frozenset(),
                            send.session,
                            send.step,
                            c,
                        ),
                    ]
                )
            source = b
            bind_label = m
            bind_slot = f"{send.session}:{send.step}"
    if visited != set(by):
        raise ValueError("Undeclared relay record")
    actual = Counter(
        (e.src, e.dst, e.label, e.body.strip())
        for e in edges
        if e.label in labels or e.src in removed | sources or e.dst in removed
    )
    if actual != Counter(want):
        raise ValueError("Unexpected relay continuation edges")
    for loc, body in re.findall(
        r"(?m)^location (\d+)\s*\n(.*?)^end\s*$", block, re.S | re.M
    ):
        if int(loc) in removed and body.strip():
            raise ValueError("Unexpected relay invariant")
    n = len({e.component for e in base})
    if any(
        e.label in labels for j, (_, es) in enumerate(blocks[:n]) if j != c for e in es
    ):
        raise ValueError("Relay label shared by another session")
    all_props = [
        p
        for b, _ in blocks[:n]
        for line in _vals(b)[1].splitlines()
        if line.strip()
        for p in line.split()[1:]
    ]
    if len(all_props) != len(set(all_props)):
        raise ValueError("Relay execution proposition collision")
    b = TRANS.sub(lambda m: "" if int(m[3]) in labels else m[0], block)
    b = re.sub(
        r"(?m)^location (\d+)\s*\n(.*?)^end\s*$",
        lambda m: "" if int(m[1]) in removed else m[0],
        b,
        flags=re.S | re.M,
    )
    v = _vals(b)
    b = (
        b[: v.start(1)]
        + "".join(
            s + "\n"
            for s in v[1].splitlines()
            if s.strip() and int(s.split()[0]) not in removed
        )
        + b[v.end(1) :]
    )
    m = list(BLOCK.finditer(model))[c]
    reduced = model[: m.start()] + b.rstrip() + "\n\n" + model[m.end() :]
    return (
        reduced,
        extra,
        {
            "binding_paths_checked": len(records),
            "binding_continuation_edges_checked": len(want),
            "binding_relays_checked": len(policy["binding_relays"]),
        },
    )
