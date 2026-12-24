"""Idealised age guard for the actual fresh atom in a received ciphertext.

This is a global semantic predicate, NOT a receiver ability to read a remote
clock or unauthenticated timestamp. Resets occur only at explicit generation.
With a response deadline, deadline rejection takes priority; the disjoint age
rejection is enabled only when the response deadline still holds.
"""

from collections import Counter, defaultdict
import copy
import re
from kp_finite_knowledge import Event, Atom, Enc
from kp_active_delivery import parse_candidate
from kp_receiver_deadlines import clock_count, valuation
from scenario_tools import parse_nta, BLOCK, TRANS


def validate_policy(policy):
    if "received_term_max_age" not in policy:
        return {}
    limits = policy["received_term_max_age"]
    if (
        not isinstance(limits, dict)
        or not limits
        or not set(limits) <= set(policy.get("receiver_checks", {}))
    ):
        raise ValueError(
            "received_term_max_age must be a nonempty object on checked slots"
        )
    if any(type(v) is not int or not 0 <= v <= 10000 for v in limits.values()):
        raise ValueError("Received-term age limits must be integers in 0..10000")
    return limits


def plan(events, decisions, policy, first_clock):
    """Derive timer provenance from actual content, never from expected slot."""
    limits = validate_policy(policy)
    selected = {}
    for d in decisions:
        slot = f'{d["session"]}:{d["step"]}'
        if slot not in limits or d["outcome"] != "accept":
            continue
        candidate = parse_candidate(d["message"])
        if not isinstance(candidate, Enc) or not isinstance(candidate.payload, Atom):
            raise ValueError("Age check requires a single atomic ciphertext payload")
        term = candidate.payload
        sources = [e for e in events if e.phase == "send" and term in e.generated]
        if len(sources) != 1:
            raise ValueError(
                "Age-eligible payload must have unique explicit generation: "
                + term.pretty()
            )
        g = sources[0]
        if any(
            term.pretty() in items
            for items in [policy["public"], *policy["initial"].values()]
        ):
            raise ValueError(
                "Age-eligible payload is initially known: " + term.pretty()
            )
        selected[d["decision_label"]] = (slot, term.pretty(), g)
    if not selected:
        raise ValueError("No content-valid age-checked decisions")
    terms = {term: g for _, term, g in selected.values()}
    timers = {
        term: {
            "clock": f"x{first_clock+i}",
            "term": term,
            "generation_label": g.label,
            "generation_session": g.session,
            "generation_step": g.step,
            "generator": g.actor,
            "component": g.component,
        }
        for i, (term, g) in enumerate(sorted(terms.items()))
    }
    checks = {
        lab: {**timers[term], "limit": limits[slot]}
        for lab, (slot, term, _) in selected.items()
    }
    return timers, checks


def guards(d, age):
    prefix = []
    if d.get("deadline"):
        t = d["deadline"]
        prefix.append(f'{t["clock"]} <= {t["limit"]}')
    return (
        "\n".join(prefix + [f'{age["clock"]} <= {age["limit"]}']),
        "\n".join(prefix + [f'{age["clock"]} > {age["limit"]}']),
    )


def extend(env, events, active, policy):
    if not validate_policy(policy):
        return env, events, active
    n = clock_count(env)
    _, blocks, _ = parse_nta(env + "end #network\n")
    timers, checks = plan(events, active["decisions"], policy, n)
    resets = defaultdict(list)
    for t in timers.values():
        resets[t["generation_label"]].append(t["clock"])
    lab = max(e.label for e in events) + 1
    prop = 1 + max(
        int(p) for block, _ in blocks for p in re.findall(r"(?m)^\d+ (\d+)\s*$", block)
    )
    extra = []
    replacements = {}
    by_label = {e.label: e for e in events}
    for c, (block, edges) in enumerate(blocks):
        loc = 1 + max(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
        accept_guards = {}
        newloc = []
        newedges = []
        newval = []
        for d in active["decisions"]:
            dl = d["decision_label"]
            age = checks.get(dl)
            if age is None or d["component"] != c:
                continue
            accept, reject = guards(d, age)
            accept_guards[dl] = accept
            newloc.append(f"location {loc}\nend\n\n")
            newval.append(f"{loc} {prop}\n")
            newedges.append(
                f'transition {d["receipt_location"]} {loc} {lab}\n{reject}\nend\n\n'
            )
            d.update(
                received_age=age,
                age_reject_label=lab,
                age_reject_location=loc,
                age_reject_atom=f"p{prop}",
            )
            active["descriptions"][
                f"p{prop}"
            ] = f'Session {d["session"]}, step {d["step"]}: idealised age rejection of {age["term"]} (actual payload)'
            e = by_label[dl]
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
                    raise ValueError(
                        "Missing unique generation reset for received term"
                    )
                lines[rr[0]] += " " + " ".join(resets[l])
                body = "\n".join(lines) + "\n"
            if l in accept_guards:
                body = accept_guards[l] + "\n"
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
    active["received_term_max_age"] = validate_policy(policy)
    active["received_term_timers"] = timers
    active[
        "scope"
    ] += " Acceptance additionally requires the idealised actual-payload age guard at decision, reset only at declared fresh-atom generation; no timestamp implementation or observable clock. If both limits fail, response-deadline rejection takes priority."
    return env.rstrip() + "\n\n", sorted(events + extra, key=lambda e: e.label), active


def audit(reference, model, base_events, active, policy):
    """Check every new clock use, guard partition, label, reset and valuation.

    Reconstruct expected provenance from base events. Strip checked additions
    then run the preceding independent deadline/receiver/active audits. The
    caller audits all final local knowledge transitions using returned events.
    """
    from kp_receiver_deadlines import (
        audit as deadline_audit,
        validate_policy as deadline_policy,
    )
    from kp_receiver_acceptance import audit_checks

    ds = deadline_policy(policy)
    n = clock_count(reference) + len(ds)
    timers, checks = plan(base_events, active["decisions"], policy, n)
    if (
        active.get("received_term_max_age") != validate_policy(policy)
        or active.get("received_term_timers") != timers
        or clock_count(model) != n + len(timers)
    ):
        raise ValueError("Received-term timer metadata or count differs from source")
    resets = defaultdict(list)
    for t in timers.values():
        resets[t["generation_label"]].append(t["clock"])
    newclock = {t["clock"] for t in timers.values()}
    _, blocks, _ = parse_nta(model)
    existing = {e.label for e in base_events}
    for b in active["branches"]:
        existing.update(
            [b["label"]]
            if b["kind"] == "drop"
            else [b["send_label"], b["deliver_label"]]
        )
    for d in active["decisions"]:
        existing.add(d["decision_label"])
        if "timeout_label" in d:
            existing.add(d["timeout_label"])
    accepted = {}
    rejected = {}
    props = set()
    events = []
    restored = copy.deepcopy(active)
    restored.pop("received_term_max_age")
    restored.pop("received_term_timers")
    for d, old in zip(active["decisions"], restored["decisions"]):
        dl = d["decision_label"]
        age = checks.get(dl)
        keys = (
            "received_age",
            "age_reject_label",
            "age_reject_location",
            "age_reject_atom",
        )
        if age is None:
            if any(k in d for k in keys):
                raise ValueError(
                    "Unexpected received-age check on invalid or unchecked content"
                )
            continue
        if d.get("received_age") != age:
            raise ValueError("Actual payload provenance differs from source")
        l, loc, atom = (d.get(k) for k in keys[1:])
        if (
            type(l) is not int
            or l <= 0
            or l in existing
            or l in rejected
            or type(loc) is not int
            or not isinstance(atom, str)
            or not re.fullmatch(r"p\d+", atom)
            or atom in props
        ):
            raise ValueError("Invalid age-rejection identifiers")
        props.add(atom)
        yes, no = guards(d, age)
        original = (
            f'{d["deadline"]["clock"]} <= {d["deadline"]["limit"]}'
            if d.get("deadline")
            else ""
        )
        accepted[dl] = (
            d["component"],
            d["receipt_location"],
            d["accepted_location"],
            yes,
            original,
        )
        rejected[l] = (d["component"], d["receipt_location"], loc, no, atom)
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
                d["component"],
            )
        )
        for k in keys:
            old.pop(k)
        restored["descriptions"].pop(atom, None)
    all_vals = Counter(
        int(p)
        for block, _ in blocks
        for line in valuation(block)[1].splitlines()
        if line.strip()
        for p in line.split()[1:]
    )
    if any(all_vals[int(a[1:])] != 1 for a in props):
        raise ValueError("Age-rejection proposition collision")
    seen_accept = Counter()
    seen_reject = Counter()
    seen_reset = Counter()
    replacement = {}
    nexec = len({e.component for e in base_events})
    for c, (block, edges) in enumerate(blocks):
        if c >= nexec:
            if any(re.search(r"\b" + x + r"\b", block) for x in newclock):
                raise ValueError("Received-term clock leaked into agent component")
            continue
        locations = set(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
        v = valuation(block)
        vals = {
            int(s.split()[0]): tuple(map(int, s.split()[1:]))
            for s in v[1].splitlines()
            if s.strip()
        }
        remove_loc = {x[2] for x in rejected.values() if x[0] == c}
        if len(remove_loc) != sum(x[0] == c for x in rejected.values()):
            raise ValueError("Aliased age rejection locations")
        for l, (cc, src, dst, guard, atom) in rejected.items():
            if cc != c:
                continue
            if dst not in locations or vals.get(dst) != (int(atom[1:]),):
                raise ValueError("Invalid age rejection location or valuation")
            if any(e.src == dst or (e.dst == dst and e.label != l) for e in edges):
                raise ValueError("Age rejection not terminal or has extra entry")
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
            if lab in rejected:
                cc, ss, dd, guard, _ = rejected[lab]
                if (c, src, dst, body.strip()) != (cc, ss, dd, guard):
                    raise ValueError("Age rejection guard mismatch")
                seen_reject[lab] += 1
                return ""
            if lab in accepted:
                cc, ss, dd, guard, original = accepted[lab]
                if (c, src, dst, body.strip()) != (cc, ss, dd, guard):
                    raise ValueError("Actual-payload acceptance guard mismatch")
                seen_accept[lab] += 1
                lines = original.splitlines()
            if lab in resets:
                rr = [i for i, line in enumerate(lines) if line.startswith("reset ")]
                if len(rr) != 1:
                    raise ValueError("Missing actual-payload generation reset")
                i = rr[0]
                tokens = lines[i].split()[1:]
                if Counter(x for x in tokens if x in newclock) != Counter(resets[lab]):
                    raise ValueError("Actual-payload generation reset mismatch")
                lines[i] = "reset " + " ".join(x for x in tokens if x not in newclock)
                seen_reset[lab] += 1
            if any(
                re.search(r"\b" + x + r"\b", line) for x in newclock for line in lines
            ):
                raise ValueError("Undeclared received-term clock use")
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
        seen_accept != Counter({l: 1 for l in accepted})
        or seen_reject != Counter({l: 1 for l in rejected})
        or seen_reset != Counter({l: 1 for l in resets})
    ):
        raise ValueError("Incomplete received-term age edge/reset coverage")
    for c, m in reversed(list(enumerate(BLOCK.finditer(model)))):
        if c in replacement:
            model = model[: m.start()] + replacement[c] + model[m.end() :]
    model = re.sub(r"(?m)^clocks \d+$", f"clocks {n}", model, count=1)
    if ds:
        es, count, decisions, extra = deadline_audit(
            reference, model, base_events, restored, policy
        )
    else:
        es, count, decisions = audit_checks(
            reference, model, base_events, restored, policy
        )
        extra = {}
    extra.update(
        received_term_clocks_checked=len(timers),
        received_age_accept_edges_checked=len(accepted),
        received_age_reject_edges_checked=len(rejected),
        received_age_generation_resets_checked=len(resets),
    )
    return sorted(es + events, key=lambda e: e.label), count, decisions, extra
