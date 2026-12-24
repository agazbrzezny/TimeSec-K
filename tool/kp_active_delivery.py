"""Finite, explicitly enumerated active delivery choices (untimed ground runs).
No attacker generation, variable binding, receiver parsing or acceptance inference.
Ordinary delivery remains enabled. An injected term must be derivable at its
SEND; matching terms resume the reference schedule, mismatches end that session
at a raw-delivery observation (not a claim about a real receiver's rejection).
"""

from __future__ import annotations
import re
from collections import Counter

ATOM = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:#\d{1,2})?-?")
SCOPE = (
    "Explicit finite delivery alternatives on untimed ground reference runs: direct delivery, "
    "intruder suppression and derivability-gated injection. Exact ground-term equality resumes "
    "the reference schedule; unmatched raw receipt terminates the modeled session without "
    "asserting a real receiver decision. No arbitrary message generation, timing or authentication verdict."
)


def parse_candidate(raw):
    from kp_finite_knowledge import Atom, Concat, Enc
    from protoc_to_nta_real_delay import parse_L

    if (
        not isinstance(raw, str)
        or not 1 <= len(raw) <= 200
        or not re.fullmatch(r"[A-Za-z0-9_#\-|<>,]+", raw)
    ):
        raise ValueError(
            "Injection candidates must use ground internal syntax, e.g. <KAB,Nonce#1>"
        )
    if raw.count("<") > 8:
        raise ValueError("Injection term exceeds nesting limit")
    t = parse_L(raw)

    def valid(term):
        if isinstance(term, Atom):
            return bool(ATOM.fullmatch(term.name))
        if isinstance(term, Concat):
            return len(term.parts) >= 2 and all(valid(p) for p in term.parts)
        if isinstance(term, Enc):
            return (
                isinstance(term.key, Atom) and valid(term.key) and valid(term.payload)
            )
        return False

    if not valid(t) or t.pretty() != raw or t.size() > 25:
        raise ValueError("Noncanonical or unsupported injection term: " + raw)
    return t


def validate_choices(choices, sessions, steps):
    if not isinstance(choices, dict) or not 1 <= len(choices) <= min(
        6, sessions * steps
    ):
        raise ValueError(
            "delivery_choices must declare 1–6 selected session:step slots"
        )
    total = 0
    for slot, choice in choices.items():
        if not isinstance(slot, str) or not re.fullmatch(r"[1-9]\d?:[1-9]\d?", slot):
            raise ValueError("delivery_choices requires session:step keys")
        sid, st = map(int, slot.split(":"))
        if not (1 <= sid <= sessions and 1 <= st <= steps):
            raise ValueError("Delivery choice outside selected reference schedule")
        if (
            not isinstance(choice, dict)
            or set(choice) != {"drop", "inject"}
            or type(choice["drop"]) is not bool
        ):
            raise ValueError(
                "Each delivery choice requires boolean drop and inject array"
            )
        candidates = choice["inject"]
        if not isinstance(candidates, list) or len(candidates) > 4:
            raise ValueError(
                "At most four explicitly listed injection candidates per slot"
            )
        parsed = [parse_candidate(x) for x in candidates]
        if len(set(parsed)) != len(parsed) or not (choice["drop"] or parsed):
            raise ValueError("Empty delivery choice or duplicate candidate")
        total += len(parsed) + int(choice["drop"])
    if total > 12:
        raise ValueError("At most 12 alternative branches per model")
    return choices


def extend(env, runs, base_events, choices):
    from kp_finite_knowledge import Event
    from scenario_tools import parse_nta
    from lift_sstis_acceptance import BLOCK

    if (
        not 1 <= len(runs) <= 3
        or sum(len(r.steps) for r in runs) > 12
        or not all(1 <= len(r.steps) <= 6 for r in runs)
    ):
        raise ValueError(
            "Active delivery supports 1–3 sessions, at most six steps per session and twelve session-steps total"
        )
    if any(
        s.kind != "honest" or s.D or s.G or s.resets or s.uses or s.uses_ge
        for r in runs
        for s in r.steps
    ):
        raise ValueError(
            "Active delivery only supports untimed honest reference runs (no ages or nonzero delays)"
        )
    validate_choices(choices, len(runs), len(runs[0].steps))
    ref = {f"{e.session}:{e.step}": e for e in base_events if e.phase == "deliver"}
    if not set(choices) <= set(ref):
        raise ValueError("Unknown delivery slot")
    _, blocks, _ = parse_nta(env + "end #network\n")
    if len(blocks) != len(runs):
        raise ValueError("Unexpected environment structure")
    # Each new location has one new valuation; old labels and locations stay stable.
    label = max(e.label for e in base_events) + 1
    prop = 1 + max(
        int(p) for block, _ in blocks for p in re.findall(r"(?m)^\d+ (\d+)\s*$", block)
    )
    events = list(base_events)
    branches = []
    descriptions = {}
    replacements = {}
    for c, (block, edges) in enumerate(blocks):
        loc = 1 + max(map(int, re.findall(r"(?m)^location (\d+)\s*$", block)))
        newloc = []
        newedges = []
        newval = []

        def location(description):
            nonlocal loc, prop
            n, p = loc, prop
            loc += 1
            prop += 1
            newloc.append(f"location {n}\nend\n\n")
            newval.append(f"{n} {p}\n")
            descriptions["p" + str(p)] = description
            return n, "p" + str(p)

        for slot in sorted(choices, key=lambda k: tuple(map(int, k.split(":")))):
            e = ref[slot]
            if e.component != c:
                continue
            step = e.step
            pending = 2 * step - 1
            success = 2 * step
            if not any(
                x.src == pending
                and x.dst == success
                and x.label == e.label
                and x.body.strip() == f"x{c} >= 0"
                for x in edges
            ):
                raise ValueError("Unexpected reference delivery edge")
            common = {
                "session": e.session,
                "step": step,
                "component": c,
                "expected": e.term.pretty(),
                "receiver": e.receiver,
            }
            if choices[slot]["drop"]:
                end, atom = location(
                    f"Session {e.session}, step {step}: original message suppressed (terminal)"
                )
                newedges.append(f"transition {pending} {end} {label}\nend\n\n")
                events.append(
                    Event(
                        label,
                        "drop",
                        "I",
                        e.receiver,
                        e.term,
                        frozenset(),
                        e.session,
                        step,
                        c,
                    )
                )
                branches.append(
                    dict(common, kind="drop", label=label, location=end, atom=atom)
                )
                label += 1
            for raw in choices[slot]["inject"]:
                term = parse_candidate(raw)
                match = term == e.term
                transit, atom = location(
                    f"Session {e.session}, step {step}: intruder injection in transit: {raw}"
                )
                if match:
                    end, end_atom = success, None
                else:
                    end, end_atom = location(
                        f"Session {e.session}, step {step}: unmatched raw receipt (terminal): {raw}"
                    )
                newedges.extend(
                    [
                        f"transition {pending} {transit} {label}\nreset x{c}\nend\n\n",
                        f"transition {transit} {end} {label+1}\nx{c} >= 0\nend\n\n",
                    ]
                )
                events.extend(
                    [
                        Event(
                            label,
                            "send",
                            "I",
                            e.receiver,
                            term,
                            frozenset(),
                            e.session,
                            step,
                            c,
                        ),
                        Event(
                            label + 1,
                            "deliver",
                            "I",
                            e.receiver,
                            term,
                            frozenset(),
                            e.session,
                            step,
                            c,
                        ),
                    ]
                )
                branches.append(
                    dict(
                        common,
                        kind="inject",
                        message=raw,
                        match=match,
                        send_label=label,
                        deliver_label=label + 1,
                        transit_location=transit,
                        transit_atom=atom,
                        delivery_location=end,
                        unmatched_atom=end_atom,
                    )
                )
                label += 2
        if newloc:
            # Insert before existing transitions; preserve reference comments, edges and valuations.
            b = block.replace("transition ", "".join(newloc) + "transition ", 1)
            b = b.replace("valuation\n", "".join(newedges) + "valuation\n", 1)
            v = re.search(r"(?m)^valuation\n(.*?)^end\s*$", b, re.S | re.M)
            b = b[: v.start(1)] + v[1] + "".join(newval) + b[v.end(1) :]
            replacements[c] = b
    for c, m in reversed(list(enumerate(BLOCK.finditer(env)))):
        if c in replacements:
            env = env[: m.start()] + replacements[c] + env[m.end() :]
    return (
        env,
        sorted(events, key=lambda e: e.label),
        {
            "scope": SCOPE,
            "choices": choices,
            "branches": branches,
            "descriptions": descriptions,
        },
    )


def audit_environment(reference, model, base_events, meta, choices):
    """Independent structural checks against a reference-only compiler output.
    Enumerate declared alternatives and verify label binding, guards, locations,
    valuations, exclusive paths and terminal states. No trusting the branch list
    as a substitute for the declared policy.
    """
    from scenario_tools import parse_nta
    from kp_finite_knowledge import Event

    _, old, _ = parse_nta(reference)
    _, new, _ = parse_nta(model)
    refs = {(e.session, e.step): e for e in base_events if e.phase == "deliver"}
    expected = []
    for slot, ch in choices.items():
        sid, st = map(int, slot.split(":"))
        if ch["drop"]:
            expected.append((sid, st, "drop", ""))
        expected.extend((sid, st, "inject", raw) for raw in ch["inject"])
    branches = meta["branches"]
    if Counter(expected) != Counter(
        (b["session"], b["step"], b["kind"], b.get("message", "")) for b in branches
    ):
        raise ValueError("Branch coverage differs from declaration")
    extras = {}
    all_labels = {e.label for e in base_events}
    new_events = list(base_events)
    n = len({e.component for e in base_events})
    if (
        len(new) != len(old)
        or re.search(r"(?m)^clocks (\d+)$", reference)[1]
        != re.search(r"(?m)^clocks (\d+)$", model)[1]
    ):
        raise ValueError("Active component or clock count changed")
    seen_props = set()
    for c in range(n):
        # Only execution blocks are audited here; knowledge checked separately.
        ob, oe = old[c]
        nb, ne = new[c]
        existing_locs = set(map(int, re.findall(r"(?m)^location (\d+)\s*$", ob)))
        locs = set(existing_locs)
        terminals = set()
        extra = []

        def valuations(b):
            v = re.search(r"(?m)^valuation\n(.*?)^end\s*$", b, re.S | re.M)[1]
            return {
                int(xs[0]): tuple(map(int, xs[1:]))
                for line in v.splitlines()
                if (xs := line.split())
            }

        ov = valuations(ob)
        nv = valuations(nb)
        if any(
            body.strip()
            for body in re.findall(
                r"(?m)^location \d+\s*\n(.*?)^end\s*$", nb, re.S | re.M
            )
        ):
            raise ValueError("Unexpected active execution invariant")
        if (
            any(len(ps) != 1 for ps in nv.values())
            or len(set(nv.values())) != len(nv)
            or seen_props.intersection(ps[0] for ps in nv.values())
        ):
            raise ValueError("Ambiguous active execution valuation")
        seen_props.update(ps[0] for ps in nv.values())
        if any(nv.get(l) != p for l, p in ov.items()):
            raise ValueError("Reference valuation changed")

        def add_location(loc, atom, terminal=False):
            if type(loc) is not int or loc in locs or nv.get(loc) != (int(atom[1:]),):
                raise ValueError("Unexpected branch location or valuation")
            locs.add(loc)
            if terminal:
                terminals.add(loc)

        def add_label(l):
            if type(l) is not int or l <= 0 or l in all_labels:
                raise ValueError("Branch label collision")
            all_labels.add(l)

        for b in branches:
            e = refs[(b["session"], b["step"])]
            if (
                b["component"] != e.component
                or b["expected"] != e.term.pretty()
                or b["receiver"] != e.receiver
            ):
                raise ValueError("Branch metadata disagrees with source")
            if e.component != c:
                continue
            p = 2 * e.step - 1
            s = p + 1
            if b["kind"] == "drop":
                l = b["label"]
                add_label(l)
                add_location(b["location"], b["atom"], True)
                extra.append((p, b["location"], l, ""))
                new_events.append(
                    Event(
                        l,
                        "drop",
                        "I",
                        e.receiver,
                        e.term,
                        frozenset(),
                        e.session,
                        e.step,
                        c,
                    )
                )
            else:
                t = parse_candidate(b["message"])
                matches = t == e.term
                if b["match"] != matches:
                    raise ValueError("Incorrect ground matching decision")
                l, d = b["send_label"], b["deliver_label"]
                add_label(l)
                add_label(d)
                add_location(b["transit_location"], b["transit_atom"])
                if matches:
                    if b["delivery_location"] != s or b["unmatched_atom"] is not None:
                        raise ValueError("Matching relay must resume reference")
                else:
                    add_location(b["delivery_location"], b["unmatched_atom"], True)
                extra.extend(
                    [
                        (p, b["transit_location"], l, f"reset x{c}"),
                        (
                            b["transit_location"],
                            b["delivery_location"],
                            d,
                            f"x{c} >= 0",
                        ),
                    ]
                )
                new_events.extend(
                    [
                        Event(
                            l,
                            "send",
                            "I",
                            e.receiver,
                            t,
                            frozenset(),
                            e.session,
                            e.step,
                            c,
                        ),
                        Event(
                            d,
                            "deliver",
                            "I",
                            e.receiver,
                            t,
                            frozenset(),
                            e.session,
                            e.step,
                            c,
                        ),
                    ]
                )
        if (
            set(map(int, re.findall(r"(?m)^location (\d+)\s*$", nb))) != locs
            or set(nv) != locs
        ):
            raise ValueError("Unexpected active execution locations")
        if Counter((e.src, e.dst, e.label, e.body.strip()) for e in ne) != Counter(
            [(e.src, e.dst, e.label, e.body.strip()) for e in oe] + extra
        ):
            raise ValueError(
                "Active execution edges differ from reference plus declared branches"
            )
        if any(e.src in terminals for e in ne):
            raise ValueError("Terminal branch has outgoing action")
        extras[c] = extra
    return sorted(new_events, key=lambda e: e.label), sum(map(len, extras.values()))
