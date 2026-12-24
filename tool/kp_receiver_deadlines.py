"""Finite active delivery with receiver-local response deadlines.

Clock resets on the receiver's SEND of its own challenge; age is tested at
ACCEPT/REJECT, NOT at raw receipt and NOT against the age of an old ciphertext.
Clocks remain hidden from epistemic observation; only optional verdict memory
is observed. No urgency: the deadline gates a decision, not an autonomous timer.
"""

from collections import Counter, defaultdict
import re
from kp_finite_knowledge import Event
from scenario_tools import parse_nta, BLOCK, TRANS


def validate_policy(policy):
    ds = policy.get("receiver_deadlines")
    if ds is None and "receiver_deadlines" not in policy:
        return {}
    if (
        not isinstance(ds, dict)
        or not ds
        or not set(ds) <= set(policy.get("receiver_checks", {}))
    ):
        raise ValueError(
            "receiver_deadlines must be a nonempty object on checked slots"
        )
    if any(type(v) is not int or not 0 <= v <= 10000 for v in ds.values()):
        raise ValueError("Receiver deadlines must be integers in 0..10000")
    return ds


def clock_count(text):
    m = re.findall(r"(?m)^clocks (\d+)\s*$", text)
    if len(m) != 1:
        raise ValueError("Expected one clock declaration")
    return int(m[0])


def generation(base_events, slot):
    sid, step = map(int, slot.split(":"))
    delivery = next(
        e
        for e in base_events
        if e.session == sid and e.step == step and e.phase == "deliver"
    )
    matches = [
        e
        for e in base_events
        if e.phase == "send"
        and e.session == sid
        and e.step < step
        and e.actor == delivery.receiver
        and delivery.term.payload in e.generated
    ]
    if len(matches) != 1:
        raise ValueError(
            "Deadline needs exactly one earlier receiver challenge generation"
        )
    return matches[0]


def valuation(block):
    return re.search(r"(?m)^valuation\n(.*?)^end\s*$", block, re.S | re.M)


def extend(env, events, active, policy):
    deadlines = validate_policy(policy)
    if not deadlines:
        return env, events, active
    n = clock_count(env)
    _, blocks, _ = parse_nta(env + "end #network\n")
    timers = {}
    resets = defaultdict(list)
    for i, slot in enumerate(
        sorted(deadlines, key=lambda s: tuple(map(int, s.split(":"))))
    ):
        e = generation(events, slot)
        clock = f"x{n+i}"
        timers[slot] = {
            "clock": clock,
            "limit": deadlines[slot],
            "generation_label": e.label,
            "component": e.component,
            "receiver": e.actor,
        }
        resets[e.label].append(clock)
    lab = max(e.label for e in events) + 1
    prop = 1 + max(
        int(p) for block, _ in blocks for p in re.findall(r"(?m)^\d+ (\d+)\s*$", block)
    )
    by_label = {e.label: e for e in events}
    extra = []
    replacements = {}
    for c, (block, edges) in enumerate(blocks):
        loc = 1 + max(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
        guards = {}
        newloc = []
        newedges = []
        newval = []
        for d in active["decisions"]:
            slot = f"{d['session']}:{d['step']}"
            if slot not in timers or d["component"] != c:
                continue
            timer = timers[slot]
            clock = timer["clock"]
            limit = timer["limit"]
            d["deadline"] = dict(timer)
            if d["outcome"] != "accept":
                continue  # structurally invalid input always rejects
            guards[d["decision_label"]] = f"{clock} <= {limit}"
            # A dedicated rejection state distinguishes timeout from content rejection.
            newloc.append(f"location {loc}\nend\n\n")
            newval.append(f"{loc} {prop}\n")
            newedges.append(
                f'transition {d["receipt_location"]} {loc} {lab}\n{clock} > {limit}\nend\n\n'
            )
            d.update(timeout_label=lab, timeout_location=loc, timeout_atom=f"p{prop}")
            active["descriptions"][
                f"p{prop}"
            ] = f'Session {d["session"]}, step {d["step"]}: receiver rejected late response: {d["message"]}'
            e = by_label[d["decision_label"]]
            extra.append(
                Event(
                    lab,
                    "reject",
                    e.actor,
                    e.receiver,
                    e.term,
                    frozenset(),
                    e.session,
                    e.step,
                    e.component,
                )
            )
            lab += 1
            prop += 1
            loc += 1

        def patch(m):
            l = int(m[3])
            body = m[4]
            if l in resets:
                lines = body.splitlines()
                rr = [j for j, s in enumerate(lines) if s.startswith("reset ")]
                if len(rr) != 1:
                    raise ValueError("Missing unique generation reset")
                lines[rr[0]] += " " + " ".join(resets[l])
                body = "\n".join(lines) + "\n"
            if l in guards:
                body += guards[l] + "\n"
            return f"transition {m[1]} {m[2]} {l}\n{body}end"

        block = TRANS.sub(patch, block)
        if newloc:
            block = block.replace(
                "transition ", "".join(newloc) + "transition ", 1
            ).replace("valuation\n", "".join(newedges) + "valuation\n", 1)
            v = valuation(block)
            block = block[: v.start(1)] + v[1] + "".join(newval) + block[v.end(1) :]
        replacements[c] = block.rstrip() + "\n\n"
    for c, m in reversed(list(enumerate(BLOCK.finditer(env)))):
        env = env[: m.start()] + replacements[c] + env[m.end() :]
    env = re.sub(r"(?m)^clocks \d+$", f"clocks {n+len(timers)}", env, count=1)
    active["receiver_deadlines"] = timers
    active["scope"] = (
        "Finite active delivery with a receiver response deadline measured from its own challenge SEND to the decision. Content-valid responses accept at age <= limit, reject at age > limit; invalid content always rejects. No urgency, no timestamp-origin or unbounded security claim. Clocks are hidden from agents."
    )
    return env.rstrip() + "\n\n", sorted(events + extra, key=lambda e: e.label), active


def audit(reference, model, base_events, active, policy):
    """Check every new clock use, reset, timed edge, valuation and label.

    Strip the audited extension and defer to the independent untimed receiver
    and active audit. Their local-transition audit then uses the augmented
    event list. This checks translation shape, not an unbounded theorem.
    """
    from kp_receiver_acceptance import audit_checks
    from kp_active_delivery import parse_candidate

    ds = validate_policy(policy)
    n = clock_count(reference)
    if not ds or clock_count(model) != n + len(ds):
        raise ValueError("Deadline clock count mismatch")
    expected = {}
    reset_by_label = defaultdict(list)
    for i, slot in enumerate(sorted(ds, key=lambda s: tuple(map(int, s.split(":"))))):
        g = generation(base_events, slot)
        clock = f"x{n+i}"
        expected[slot] = {
            "clock": clock,
            "limit": ds[slot],
            "generation_label": g.label,
            "component": g.component,
            "receiver": g.actor,
        }
        reset_by_label[g.label].append(clock)
    if active.get("receiver_deadlines") != expected:
        raise ValueError("Deadline timer metadata differs from source")
    _, blocks, _ = parse_nta(model)
    newclock = {t["clock"] for t in expected.values()}
    # All timed decisions must correspond to the original decision table.
    timed = {}
    guards = {}
    remove_labs = set()
    remove_props = set()
    events = []
    existing_labels = {e.label for e in base_events} | {
        d["decision_label"] for d in active["decisions"]
    }
    for b in active["branches"]:
        existing_labels.update(
            [b["label"]]
            if b["kind"] == "drop"
            else [b["send_label"], b["deliver_label"]]
        )
    for d in active["decisions"]:
        slot = f"{d['session']}:{d['step']}"
        t = expected.get(slot)
        if d.get("deadline") != t:
            raise ValueError("Decision deadline differs from source")
        if not t or d["outcome"] != "accept":
            if any(
                k in d for k in ("timeout_label", "timeout_location", "timeout_atom")
            ):
                raise ValueError("Unexpected timeout edge")
            continue
        l = d.get("timeout_label")
        loc = d.get("timeout_location")
        atom = d.get("timeout_atom")
        if (
            type(l) is not int
            or l <= 0
            or l in existing_labels
            or l in remove_labs
            or type(loc) is not int
            or not isinstance(atom, str)
            or not re.fullmatch(r"p\d+", atom)
            or atom in remove_props
        ):
            raise ValueError("Invalid timeout identifiers")
        remove_labs.add(l)
        remove_props.add(atom)
        clock = t["clock"]
        limit = t["limit"]
        c = d["component"]
        timed[l] = (c, d["receipt_location"], loc, f"{clock} > {limit}", atom)
        dst = d["accepted_location"]
        guards[d["decision_label"]] = (
            c,
            d["receipt_location"],
            dst,
            f"{clock} <= {limit}",
        )
        events.append(
            Event(
                l,
                "reject",
                d["receiver"],
                d["receiver"],
                parse_candidate(d["message"]),
                frozenset(),
                d["session"],
                d["step"],
                c,
            )
        )
    # Each timeout proposition must occur exactly once in the entire network,
    # including knowledge valuations. Do not let stripping hide a collision.
    all_vals = Counter(
        int(p)
        for block, _ in blocks
        for line in valuation(block)[1].splitlines()
        if line.strip()
        for p in line.split()[1:]
    )
    if any(all_vals[int(a[1:])] != 1 for a in remove_props):
        raise ValueError("Timeout proposition collision in network")
    seen_guards = Counter()
    seen_timeouts = Counter()
    seen_resets = Counter()
    replacement = {}
    nexec = len({e.component for e in base_events})
    for c, (block, edges) in enumerate(blocks):
        # Knowledge automata must not contain deadline clock guards or resets.
        if c >= nexec:
            if re.search(r"\b(?:" + "|".join(sorted(newclock)) + r")\b", block):
                raise ValueError("Deadline clock leaked into agent component")
            continue
        locations = set(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
        v = valuation(block)
        vals = {
            int(s.split()[0]): tuple(map(int, s.split()[1:]))
            for s in v[1].splitlines()
            if s.strip()
        }
        remove_loc = {x[2] for x in timed.values() if x[0] == c}
        if len(remove_loc) != sum(x[0] == c for x in timed.values()):
            raise ValueError("Aliased timeout locations")
        for l, (cc, src, dst, guard, atom) in timed.items():
            if cc != c:
                continue
            if dst not in locations or vals.get(dst) != (int(atom[1:]),):
                raise ValueError("Timeout location or valuation mismatch")
            if any(e.src == dst or (e.dst == dst and e.label != l) for e in edges):
                raise ValueError("Timeout location not terminal or has extra entry")
            if sum(int(atom[1:]) in ps for ps in vals.values()) != 1:
                raise ValueError("Timeout valuation collision")
        if any(
            body.strip()
            for body in re.findall(
                r"(?m)^location \d+\s*\n(.*?)^end\s*$", block, re.S | re.M
            )
        ):
            raise ValueError("Unexpected timed execution invariant")

        def strip(m):
            src, dst, lab = map(int, m.groups()[:3])
            body = m[4]
            lines = body.splitlines()
            if lab in timed:
                cc, ss, dd, guard, _ = timed[lab]
                if (c, src, dst, body.strip()) != (cc, ss, dd, guard):
                    raise ValueError("Timeout edge or strict guard mismatch")
                seen_timeouts[lab] += 1
                return ""
            if lab in guards:
                cc, ss, dd, guard = guards[lab]
                if (c, src, dst, body.strip()) != (cc, ss, dd, guard):
                    raise ValueError("Acceptance deadline edge mismatch")
                seen_guards[lab] += 1
                lines = []
            if lab in reset_by_label:
                expected_resets = reset_by_label[lab]
                rr = [i for i, line in enumerate(lines) if line.startswith("reset ")]
                if len(rr) != 1:
                    raise ValueError("Missing generation clock reset")
                i = rr[0]
                tokens = lines[i].split()[1:]
                if Counter(x for x in tokens if x in newclock) != Counter(
                    expected_resets
                ):
                    raise ValueError("Deadline reset mismatch")
                lines[i] = "reset " + " ".join(x for x in tokens if x not in newclock)
                seen_resets[lab] += 1
            if any(
                re.search(r"\b" + x + r"\b", line) for x in newclock for line in lines
            ):
                raise ValueError("Undeclared deadline clock use")
            return (
                f"transition {src} {dst} {lab}\n"
                + "".join(x + "\n" for x in lines)
                + "end"
            )

        block = TRANS.sub(strip, block)
        block = re.sub(
            r"(?m)^location (\d+)\s*\n(.*?)^end\s*$",
            lambda m: "" if int(m[1]) in remove_loc else m[0],
            block,
            flags=re.S | re.M,
        )
        v = valuation(block)
        block = (
            block[: v.start(1)]
            + "".join(
                s + "\n"
                for s in v[1].splitlines()
                if s.strip() and int(s.split()[0]) not in remove_loc
            )
            + block[v.end(1) :]
        )
        replacement[c] = block.rstrip() + "\n\n"
    if (
        seen_guards != Counter({l: 1 for l in guards})
        or seen_timeouts != Counter({l: 1 for l in timed})
        or seen_resets != Counter({l: 1 for l in reset_by_label})
    ):
        raise ValueError("Incomplete timing edge/reset coverage")
    for c, m in reversed(list(enumerate(BLOCK.finditer(model)))):
        if c in replacement:
            model = model[: m.start()] + replacement[c] + model[m.end() :]
    model = re.sub(r"(?m)^clocks \d+$", f"clocks {n}", model, count=1)
    es, count, decisions = audit_checks(reference, model, base_events, active, policy)
    return (
        sorted(es + events, key=lambda e: e.label),
        count,
        decisions,
        {
            "receiver_deadline_clocks_checked": len(ds),
            "deadline_accept_edges_checked": len(guards),
            "deadline_timeout_edges_checked": len(timed),
            "deadline_reset_edges_checked": len(reset_by_label),
        },
    )
