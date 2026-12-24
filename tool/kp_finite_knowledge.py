"""Finite symbolic term knowledge for the Kurkowski--Penczek automata architecture.

This is an experimental, explicit local-product encoding for FIXED ground
message schedules. It is not a general Dolev--Yao protocol explorer. Public
network SEND is visible to I; DELIVER is raw receipt, even on a freshness FAIL.
A SEND must be derivable before transmission (plus explicitly generated terms
for honest senders). No name-based guessing of private-key ownership.
Each agent component represents its entire closed finite term set. In TIS a
shared component synchronises on one label at a time; this deliberately
serialises otherwise simultaneous events using that component. TIIS already
uses single-label interleaving. No equivalence to all original TIS behaviours
is asserted.
"""

from __future__ import annotations
from dataclasses import dataclass
from collections import deque
from pathlib import Path
import hashlib, json, re, sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "sstis_library" / "converters"))
from protoc_to_nta_real_delay import Atom, Concat, Enc, parse_protoc, emit_network

SCOPE = "Finite ground Dolev–Yao term closure on a prescribed message schedule; explicit initial key ownership, no arbitrary message invention or unbounded intruder. Environment is the execution automata and shared clocks; each agent is a product of its finite term-knowledge flags. Shared knowledge components serialise their participating actions in TIS."
AGENTS = ("A", "B", "I")
PUBLIC = frozenset(Atom(x) for x in ("A", "B", "I", "KA", "KB", "KI"))
INVERSES = {Atom(k): Atom(k + "-") for k in ("KA", "KB", "KI")}
INVERSES.update({v: k for k, v in list(INVERSES.items())})


def subterms(t):
    out = {t}
    if isinstance(t, Concat):
        for p in t.parts:
            out.update(subterms(p))
    elif isinstance(t, Enc):
        out.update(subterms(t.key))
        out.update(subterms(t.payload))
    return out


def closed(seed, universe, inverses=INVERSES):
    """Least fixed point of projection, inverse-key decryption, constructors.
    Only terms in the declared finite subterm universe are represented.
    """
    known = set(seed)
    if not known <= universe:
        raise ValueError("Term outside declared finite universe")
    while True:
        more = set()
        for t in known:
            if isinstance(t, Concat):
                more.update(t.parts)
            elif isinstance(t, Enc) and inverses.get(t.key, t.key) in known:
                more.add(t.payload)
        for t in universe - known:
            if isinstance(t, Concat) and all(p in known for p in t.parts):
                more.add(t)
            elif isinstance(t, Enc) and t.key in known and t.payload in known:
                more.add(t)
        new = (known | more) & universe
        if new == known:
            return frozenset(known)
        known = new


@dataclass(frozen=True)
class Event:
    label: int
    phase: str
    actor: str
    receiver: str
    term: object
    generated: frozenset
    session: int
    step: int
    component: int


def make_events(runs, agents=AGENTS, extra_generation=None):
    allsteps = [s for r in runs for s in r.steps]
    n = len(allsteps)
    gen = {}
    events = []
    extra_generation = extra_generation or {}
    used_extra = set()
    for i, r in enumerate(runs):
        for s in r.steps:
            if (
                s.sender not in agents
                or s.receiver not in agents
                or s.sender == s.receiver
            ):
                raise ValueError("Undeclared or identical event endpoints")
            if s.kind not in ("honest", "replace", "intruder"):
                raise ValueError("Unsupported source step kind")
            if (s.sender == "I") != (s.kind == "intruder"):
                raise ValueError("Intruder actor and kind disagree")
            slot = f"{s.sid}:{s.step}"
            untimed = extra_generation.get(slot, [])
            if slot in extra_generation:
                used_extra.add(slot)
            generated = list(s.G) + list(untimed)
            if len(set(generated)) != len(generated):
                raise ValueError("Duplicate generation in event")
            if s.sender == "I" and generated:
                raise ValueError("This finite attacker has no fresh-generation actions")
            if any(Atom(g) not in s.L_term.atoms() for g in generated):
                raise ValueError("Generated term not present in outgoing message")
            for g in generated:
                if g in gen:
                    raise ValueError("Duplicate generation " + g)
                gen[g] = s.label
            if set(s.resets) != set(s.G):
                raise ValueError("Age resets must match explicitly generated terms")
            events.append(
                Event(
                    n + s.label,
                    "send",
                    s.sender,
                    s.receiver,
                    s.L_term,
                    frozenset(Atom(g) for g in generated),
                    s.sid,
                    s.step,
                    i,
                )
            )
            events.append(
                Event(
                    s.label,
                    "deliver",
                    s.sender,
                    s.receiver,
                    s.L_term,
                    frozenset(),
                    s.sid,
                    s.step,
                    i,
                )
            )
    if set(extra_generation) != used_extra:
        raise ValueError("Extra generation references absent schedule event")
    return sorted(events, key=lambda e: e.label)


def relevant(e, agent):
    return agent in (
        (e.actor, "I")
        if e.phase == "send"
        else (("I",) if e.phase == "drop" else (e.receiver,))
    )


def step_knowledge(agent, old, e, universe, inverses=INVERSES):
    if not relevant(e, agent) or e.phase in ("drop", "accept", "reject"):
        return old
    if e.phase == "send" and agent == e.actor:
        available = closed(old | e.generated, universe, inverses)
        if e.term not in available:
            return None  # cannot send a term learned only AFTER sending
        return closed(available | {e.term}, universe, inverses)
    return closed(old | {e.term}, universe, inverses)


def update_decision_memory(
    memory, e, agent, timing_reports=None, terms=None, inverses=INVERSES
):
    # Only the receiver's own verdict and local slot; not the candidate,
    # sender identity, execution label or actual global match/provenance.
    if e.receiver != agent:
        return memory
    report = (timing_reports or {}).get(e.label, {})
    if e.phase == "deliver" and report:
        if (
            not isinstance(e.term, Enc)
            or not isinstance(e.term.payload, Atom)
            or terms is None
            or inverses.get(e.term.key) not in terms
            or any(
                k in dict(memory)
                or v != e.term.payload.pretty()
                or not k.endswith(":binding")
                for k, v in report.items()
            )
        ):
            return None
        return memory | frozenset(report.items())
    if e.phase not in ("accept", "reject"):
        return memory
    slot = f"{e.session}:{e.step}"
    if any(x[0] == slot for x in memory):
        return None
    return (
        memory
        | {(slot, e.phase)}
        | frozenset((timing_reports or {}).get(e.label, {}).items())
    )


def compile_agent(
    agent,
    events,
    universe,
    initial,
    max_states=1024,
    *,
    inverses=INVERSES,
    observe_decisions=False,
    timing_reports=None,
    binding_requirements=None,
):
    own = [e for e in events if relevant(e, agent)]
    states = [(closed(initial, universe, inverses), frozenset())]
    ids = {states[0]: 0}
    edges = []
    todo = deque([0])
    while todo:
        src = todo.popleft()
        for e in own:
            terms, memory = states[src]
            requirement = (binding_requirements or {}).get(e.label)
            if (
                requirement
                and requirement[0] == agent
                and (requirement[1], requirement[2]) not in memory
            ):
                continue
            dest = step_knowledge(agent, terms, e, universe, inverses)
            if dest is None:
                continue
            new_memory = (
                update_decision_memory(
                    memory, e, agent, timing_reports, terms, inverses
                )
                if observe_decisions
                else memory
            )
            if new_memory is None:
                continue
            dest = (dest, new_memory)
            if dest not in ids:
                if len(states) >= max_states:
                    raise ValueError(
                        "Finite knowledge state limit exceeded (including decision memory)"
                    )
                ids[dest] = len(states)
                states.append(dest)
                todo.append(ids[dest])
            edges.append((src, ids[dest], e.label))
    # Preserve the native synchronization alphabet for permanently disabled actions.
    blocked = sorted({e.label for e in own} - {e[2] for e in edges})
    dead = len(states)
    edges.extend((dead, dead, l) for l in blocked)
    if observe_decisions:
        return states, edges, dead, blocked
    return [terms for terms, _ in states], edges, dead, blocked


def policy_parameters(policy):
    """Explicit key inventory; no name-based private or symmetric key inference.
    Keys are atoms, inverse mapping is an involution, and session keys may be
    declared but initially unknown. A fresh key is a term, not a clock.
    """
    if not isinstance(policy, dict):
        raise ValueError("Expected explicit key policy")
    agents = tuple(policy["agents"])
    if agents not in (AGENTS, ("A", "B", "I", "S")):
        raise ValueError("Unsupported agent inventory")
    public = set(map(Atom, policy["public"]))
    inv = {Atom(k): Atom(v) for k, v in policy["inverses"].items()}
    if any(inv.get(v) != k for k, v in inv.items()):
        raise ValueError("Key inverse mapping must be involutive")
    if set(policy["initial"]) != set(agents):
        raise ValueError("Missing initial owner declaration")
    init = {a: public | set(map(Atom, policy["initial"][a])) for a in agents}
    if not set(map(Atom, agents)) <= public:
        raise ValueError("Agent identities must be public")
    if any(k not in inv for k in set().union(*(v - public for v in init.values()))):
        raise ValueError("Private initial items must be declared keys")
    if any(k in public and v in public and k != v for k, v in inv.items()):
        raise ValueError("Both asymmetric key directions must not be public")
    return agents, inv, init


def metadata_parameters(kp):
    return (
        policy_parameters(kp["key_policy"])[:2]
        if "key_policy" in kp
        else (AGENTS, INVERSES)
    )


def build(protoc: Path, *, compromised=False, policy=None):
    runs = parse_protoc(str(protoc))
    if policy is None:
        agents = AGENTS
        inverses = INVERSES
        init = {a: set(PUBLIC) | {Atom("K" + a + "-")} for a in agents}
        if compromised:
            init["I"].add(Atom("KA-"))
    else:
        if compromised:
            raise ValueError("Explicit policy must declare all key disclosures itself")
        agents, inverses, init = policy_parameters(policy)
    events = make_events(
        runs, agents, policy.get("extra_generation") if policy else None
    )
    env = emit_network(
        runs,
        include_knowledge_for="all",
        intruder_branching=False,
        intruder_gating=False,
        delay_model="intransit",
        delay_attack_branches=True,
    )
    # Use the inherited execution construction verbatim; replace ONLY the
    # branch-agnostic knowledge automata by the exact local closure products.
    first_knowledge = re.search(r"(?m)^# Automaton #\d+[^\n]*K\(", env)
    if not first_knowledge:
        raise ValueError("Missing inherited knowledge section")
    env = env[: first_knowledge.start()].rstrip() + "\n\n"
    observe = bool(policy and policy.get("observe_receiver_decisions"))
    if (
        policy
        and "observe_receiver_decisions" in policy
        and (
            type(policy["observe_receiver_decisions"]) is not bool
            or not policy.get("receiver_checks")
        )
    ):
        raise ValueError(
            "observe_receiver_decisions must be boolean and requires receiver_checks"
        )
    if policy and "receiver_deadlines" in policy:
        from kp_receiver_deadlines import validate_policy as validate_deadlines

        validate_deadlines(policy)
    if policy and "received_term_max_age" in policy:
        from kp_received_age import validate_policy as validate_age

        validate_age(policy)
    from kp_timing_observations import (
        validate_policy as validate_timing_observations,
        reports_by_label,
    )

    timing_observations = validate_timing_observations(policy or {})
    from kp_receiver_binding import (
        validate_policy as validate_bindings,
        extend as extend_bindings,
        local_maps,
    )

    bindings = validate_bindings(policy or {})
    base_events = list(events)
    active = None
    if policy and "delivery_choices" in policy:
        from kp_active_delivery import extend

        env, events, active = extend(env, runs, events, policy["delivery_choices"])
        if "receiver_checks" in policy:
            from kp_receiver_acceptance import extend_checks

            env, events, active = extend_checks(env, events, active, policy)
            if "receiver_deadlines" in policy:
                from kp_receiver_deadlines import extend as extend_deadlines

                env, events, active = extend_deadlines(env, events, active, policy)
            if "received_term_max_age" in policy:
                from kp_received_age import extend as extend_age

                env, events, active = extend_age(env, events, active, policy)
    elif policy and "receiver_checks" in policy:
        raise ValueError("Receiver checks require active delivery choices")
    if bindings:
        env, events, active = extend_bindings(env, events, active, policy, base_events)
    binding_reports, binding_requirements = local_maps(active)
    timing_reports = reports_by_label(active, policy or {})
    for lab, report in binding_reports.items():
        timing_reports.setdefault(lab, {}).update(report)
    universe = set(inverses) | set().union(*init.values())
    for e in events:
        universe.update(subterms(e.term))
        universe.update(e.generated)
    if any(isinstance(t, Enc) and t.key not in inverses for t in universe):
        raise ValueError(
            "Explicit inverse-key declaration required for every encryption key"
        )
    if policy is not None:
        generated = set().union(*(e.generated for e in events))
        initial = set().union(*init.values())
        if generated & initial:
            raise ValueError("Fresh term already declared initially known")
        unknown = {t for t in universe if isinstance(t, Atom)} - generated - initial
        if unknown:
            raise ValueError(
                "Atoms without explicit initial ownership or generation: "
                + ", ".join(sorted(t.pretty() for t in unknown))
            )
        # Every age guard must refer to an explicitly generated timed item.
        timed = {g for r in runs for s in r.steps for g in s.G}
        if any(
            t not in timed for r in runs for s in r.steps for t, _ in s.uses + s.uses_ge
        ):
            raise ValueError("Age guard refers to ungenerated timed item")
    universe = frozenset(universe)
    # p0.. allocated by inherited environment. Keep those stable.
    from scenario_tools import parse_nta

    _, blocks, _ = parse_nta(env + "end #network\n")
    next_prop = 1 + max(
        int(p) for block, _ in blocks for p in re.findall(r"(?m)^\d+ (\d+)\s*$", block)
    )
    metadata = {
        "scope": SCOPE,
        "initial": {a: sorted(t.pretty() for t in init[a]) for a in agents},
        "universe": sorted(t.pretty() for t in universe),
        "components": {},
        "descriptions": {},
        "properties": {},
        "compromised_KA_private": compromised,
    }
    if policy is not None:
        metadata["key_policy"] = policy
        metadata["scope"] = (
            "Explicit finite key ownership and term generation on a prescribed message schedule; no name-based key inference. Environment is execution automata and shared clocks; agents observe finite closed term sets."
        )
    if active:
        metadata["scope"] = active["scope"] + " Agents observe finite closed term sets."
    if observe:
        active["scope"] = (
            active["scope"].replace(" Agent observations remain term sets.", "")
            + " Agent observations include own slot verdicts."
        )
        metadata["scope"] = (
            active["scope"]
            + " Agents observe their closed term sets and own slot verdicts, not global provenance or full history."
        )
        metadata["decision_observation"] = {
            "enabled": True,
            "scope": "Per receiver and checked local session:step, initially none, then accept or reject. No candidate identity or global match flag is added by the verdict.",
        }
    if timing_observations:
        metadata["timing_observation"] = {
            "slots": timing_observations,
            "scope": "Own configured threshold reports sampled at decision, only for performed checks. Raw clocks, actual age values and provenance remain hidden. Actual-age report assumes a trusted idealised sensor.",
        }
        metadata[
            "scope"
        ] += " Optional local threshold reports; no raw clocks, exact ages or global provenance."
    if bindings:
        metadata["binding_observation"] = {
            "slots": bindings,
            "scope": "Private single assignment of the actual decrypted atomic payload on acceptance; not global correctness. The final SEND requires this local binding.",
        }
        metadata["scope"] += " Receiver additionally observes its own accepted binding."
        if policy.get("binding_relays"):
            metadata["binding_observation"][
                "scope"
            ] = "Private bindings at the checked ACCEPT and explicit decryptable intermediate relay DELIVER events; subsequent SEND requires the local value."
    obs = []
    out = [env]
    event_metadata = []
    for e in events:
        event_metadata.append(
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
        )
    # Selected primitives and actual ciphertexts, not arbitrary synthetic
    # terms: all secret atoms with session ids, and network messages.
    selected = sorted(
        {t for t in universe if isinstance(t, Atom) and "#" in t.name}
        | {e.term for e in events},
        key=lambda t: t.pretty(),
    )
    for i, a in enumerate(agents, len(runs)):
        product_states, edges, dead, blocked = compile_agent(
            a,
            events,
            universe,
            init[a],
            inverses=inverses,
            observe_decisions=observe,
            timing_reports=timing_reports,
            binding_requirements=binding_requirements,
        )
        aid = i + 1
        states = [t for t, _ in product_states] if observe else product_states
        memories = (
            [m for _, m in product_states] if observe else [frozenset() for _ in states]
        )
        obs.append(f"{a}: {i}")
        out.append(
            f"# Automaton #{aid} - Finite term-knowledge product for agent {a}\nautomaton #{aid}\n"
        )
        for l in range(dead + 1):
            out.append(f"location {l}\nend\n")
        for x, y, l in edges:
            out.append(f"transition {x} {y} {l}\nend\n")
        props = {}
        for t in selected:
            p = next_prop
            next_prop += 1
            props[t] = p
            metadata["properties"][a + ":" + t.pretty()] = "p" + str(p)
            metadata["descriptions"][
                "p" + str(p)
            ] = f"Agent {a} can derive term {t.pretty()} (finite symbolic term possession, not modal knowledge)"
        decision_props = {}
        if observe:
            slots = sorted(
                {
                    f"{e.session}:{e.step}"
                    for e in events
                    if e.receiver == a and e.phase in ("accept", "reject")
                }
            )
            for slot in slots:
                for verdict in ("accept", "reject"):
                    p = next_prop
                    next_prop += 1
                    decision_props[(slot, verdict)] = p
                    metadata["properties"][f"{a}:decision:{slot}:{verdict}"] = (
                        "p" + str(p)
                    )
                    metadata["descriptions"][
                        "p" + str(p)
                    ] = f"Agent {a} recorded own {verdict} decision at session:step {slot} (not global correctness)"
        if timing_observations:
            for slot in slots:
                for name in sorted(timing_observations.get(slot, [])):
                    for report in ("pass", "fail"):
                        p = next_prop
                        next_prop += 1
                        decision_props[(slot + ":" + name, report)] = p
                        metadata["properties"][f"{a}:timing:{slot}:{name}:{report}"] = (
                            "p" + str(p)
                        )
                        metadata["descriptions"][
                            "p" + str(p)
                        ] = f"Agent {a} recorded own {name} check {report} at session:step {slot} (sampled at decision, not a current clock value)"
        for path in (active or {}).get("binding_paths", []):
            if path["receiver"] != a:
                continue
            key = path["slot"] + ":binding"
            value = path["bound_value"]
            if (key, value) in decision_props:
                continue
            p = next_prop
            next_prop += 1
            decision_props[(key, value)] = p
            metadata["properties"][f'{a}:binding:{path["slot"]}:{value}'] = "p" + str(p)
            metadata["descriptions"][
                "p" + str(p)
            ] = f'Agent {a} recorded binding {value} at session:step {path["slot"]}'
        out.append("valuation\n")
        missing = {t for t in selected if not any(t in s for s in states)}
        absent_verdicts = set(decision_props) - set().union(*memories)
        for l, s in enumerate(states + [frozenset(missing)]):
            memory = memories[l] if l < dead else absent_verdicts
            vp = next_prop
            next_prop += 1
            ps = (
                [vp]
                + [p for t, p in props.items() if t in s]
                + [p for x, p in decision_props.items() if x in memory]
            )
            out.append(f"{l} " + " ".join(map(str, ps)) + "\n")
            metadata["descriptions"]["p" + str(vp)] = (
                f"Agent {a}: finite knowledge state {l}"
                + (" (unreachable reserved valuation)" if l == dead else "")
            )
        out.append(f"end\nend #automaton {aid}\n\n")
        metadata["components"][a] = {
            "component": i,
            "states": [sorted(t.pretty() for t in s) for s in states],
            "unreachable_reserved_location": dead,
            "permanently_blocked_labels": blocked,
            "transitions": len(edges),
        }
        if observe:
            metadata["components"][a]["decision_memory"] = [
                dict(sorted(m)) for m in memories
            ]
    obs.append(f"G: {len(runs)} {len(runs)+1}")
    return (
        "".join(out) + "end #network\n",
        "\n".join(obs) + "\n",
        {
            **({"active_delivery": active} if active else {}),
            "events": event_metadata,
            "kp_knowledge": metadata,
            "observation_audit": {
                "checked": True,
                "scope": (
                    "Environment and clocks hidden; agent observations include their own accepted atomic bindings. "
                    if bindings
                    else ""
                )
                + "Environment execution automata and clocks excluded; "
                + ("/".join(agents))
                + (
                    (
                        " observations exactly their declared finite term-knowledge, own-decision and threshold-report products. Raw clocks hidden. Not full local history or a general protocol agent adequacy proof."
                        if timing_observations
                        else " observations exactly their declared finite term-knowledge and own-decision products. Not full local history or a general protocol agent adequacy proof."
                    )
                    if observe
                    else " observations exactly their declared finite term-knowledge products. Not full local history or a general protocol agent adequacy proof."
                ),
            },
        },
    )


def audit_trace(metadata, rows):
    """Independently replay term updates using actual action labels and verify
    all finite knowledge component locations. Checks every SEND prerequisite.
    """
    kp = metadata["kp_knowledge"]
    from protoc_to_nta_real_delay import parse_L

    agents, inverses = metadata_parameters(kp)
    universe = frozenset(parse_L(t) for t in kp["universe"])
    init = {
        a: closed({parse_L(t) for t in kp["initial"][a]}, universe, inverses)
        for a in agents
    }
    em = {
        e["labels"][0]: Event(
            e["labels"][0],
            e["phase"],
            e["sender"],
            e["receiver"],
            parse_L(e["message"]),
            frozenset(Atom(t) for t in e["generated"]),
            e["sid"],
            e["step"],
            e["execution_component"],
        )
        for e in metadata["events"]
    }
    local = init.copy()
    changes = []
    observe = bool(kp.get("decision_observation"))
    memory = {a: {} for a in agents}
    from kp_timing_observations import reports_by_label

    timing_reports = reports_by_label(
        metadata.get("active_delivery"), kp.get("key_policy", {})
    )
    from kp_receiver_binding import local_maps

    binding_reports, binding_requirements = local_maps(metadata.get("active_delivery"))
    for lab, report in binding_reports.items():
        timing_reports.setdefault(lab, {}).update(report)
    binding_trace = []
    receiver_checks = metadata.get("active_delivery", {}).get("decisions", [])
    receipts = {d["delivery_label"]: d for d in receiver_checks}
    verdicts = {d["decision_label"]: d for d in receiver_checks}
    verdicts.update(
        {d["timeout_label"]: d for d in receiver_checks if "timeout_label" in d}
    )
    pending = {}
    decisions = []
    verdicts.update(
        {d["age_reject_label"]: d for d in receiver_checks if "age_reject_label" in d}
    )
    for row in rows:
        if row["depth"] > 0:
            active = sorted({int(v) for v in row["actions"].values() if v})
            if metadata.get("joint_steps"):
                from kp_joint_steps import joint_update

                if len(active) > 1:
                    raise ValueError("Multiple encoded joint labels in one step")
                if active:
                    labs = metadata["joint_steps"]["bundles"].get(str(active[0]))
                    if not labs:
                        raise ValueError("Unknown joint bundle")
                    events = [em[l] for l in labs]
                    for a in agents:
                        old = local[a]
                        new = joint_update(a, old, events, universe, inverses)
                        if new is None:
                            raise ValueError(
                                "Underivable SEND in pre-step knowledge of " + a
                            )
                        local[a] = new
                        if new != old:
                            changes.append(
                                {
                                    "depth": row["depth"],
                                    "label": active[0],
                                    "original_labels": labs,
                                    "agent": a,
                                    "new_terms": sorted(t.pretty() for t in new - old),
                                }
                            )
                active = []  # do not replay constituent events sequentially
            for lab in active:
                if lab not in em:
                    raise ValueError("Unknown finite-schedule action")
                e = em[lab]
                if lab in binding_requirements:
                    owner, key, value = binding_requirements[lab]
                    if e.actor != owner or memory[owner].get(key) != value:
                        raise ValueError(
                            "Successor SEND disagrees with recorded binding"
                        )
                    binding_trace.append(
                        {
                            "depth": row["depth"],
                            "label": lab,
                            "owner": owner,
                            "binding": key,
                            "value": value,
                            "message": e.term.pretty(),
                        }
                    )
                if lab in receipts:
                    d = receipts[lab]
                    t = parse_L(d["expected"])
                    ks = local[d["receiver"]]
                    if t.payload not in ks or inverses[t.key] not in ks:
                        raise ValueError(
                            "Receiver comparison prerequisites absent before receipt"
                        )
                    if e.component in pending:
                        raise ValueError("Receiver has a previous undecided receipt")
                    pending[e.component] = (d, row["depth"])
                if lab in verdicts:
                    d = verdicts[lab]
                    previous = pending.pop(e.component, None)
                    t = parse_L(d["expected"])
                    candidate = e.term
                    if previous is None or previous[0] != d:
                        raise ValueError(
                            "Receiver decision has no corresponding raw receipt"
                        )
                    shape = (
                        isinstance(candidate, Enc)
                        and candidate.key == t.key
                        and isinstance(candidate.payload, Atom)
                    )
                    verdict = (
                        "accept"
                        if shape
                        and (
                            d["rule"] == "ciphertext_shape"
                            or candidate.payload == t.payload
                        )
                        else "reject"
                    )
                    timed_out = lab == d.get("timeout_label")
                    aged_out = lab == d.get("age_reject_label")
                    if timed_out or aged_out:
                        if verdict != "accept" or e.phase != "reject":
                            raise ValueError("Invalid timeout verdict")
                        verdict = "reject"  # exact clock guard independently replayed by trace_audit
                    elif verdict != e.phase or verdict != d["outcome"]:
                        raise ValueError("Receiver decision contradicts declared check")
                    decisions.append(
                        {
                            "session": e.session,
                            "step": e.step,
                            "receiver": e.receiver,
                            "rule": d["rule"],
                            "expected": d["expected"],
                            "received": candidate.pretty(),
                            "receipt_depth": previous[1],
                            "decision_depth": row["depth"],
                            "decision": verdict,
                            "matches_expected": candidate == t,
                            "expected_nonce_known_before_receipt": True,
                            **(
                                {"timeout": timed_out, "deadline": d["deadline"]}
                                if "deadline" in d
                                else {}
                            ),
                            **(
                                {
                                    "age_rejection": aged_out,
                                    "received_age": d["received_age"],
                                }
                                if "received_age" in d
                                else {}
                            ),
                        }
                    )
                for a in agents:
                    old = local[a]
                    new = step_knowledge(a, old, e, universe, inverses)
                    if new is None:
                        raise ValueError("Underivable SEND " + e.term.pretty())
                    local[a] = new
                    if observe:
                        updated = update_decision_memory(
                            frozenset(memory[a].items()),
                            e,
                            a,
                            timing_reports,
                            old,
                            inverses,
                        )
                        if updated is None:
                            raise ValueError(
                                "Invalid repeated or undecryptable local binding or decision"
                            )
                        # Sorted, as in the compiled metadata, so that reports are
                        # listed in the same order on every run.
                        memory[a] = dict(sorted(updated))
                    if new != old:
                        changes.append(
                            {
                                "depth": row["depth"],
                                "label": lab,
                                "agent": a,
                                "new_terms": sorted(t.pretty() for t in new - old),
                            }
                        )
        for a in agents:
            d = kp["components"][a]
            loc = int(row["locations"][str(d["component"] + 1)])
            if (
                loc >= len(d["states"])
                or sorted(t.pretty() for t in local[a]) != d["states"][loc]
            ):
                raise ValueError("Finite term-knowledge state mismatch " + a)
            if observe and memory[a] != d["decision_memory"][loc]:
                raise ValueError("Local decision observation mismatch " + a)
    return {
        "status": "validated",
        "scope": "Replayed symbolic term derivability along the concrete root witness; distinct from epistemic quantification.",
        "knowledge_changes": changes,
        **({"binding_sends": binding_trace} if binding_requirements else {}),
        **({"final_decision_memory": memory} if observe else {}),
        "final_knowledge": {a: sorted(t.pretty() for t in local[a]) for a in agents},
        **(
            {
                "receiver_decisions": decisions,
                "pending_receipts": [
                    {"session": d["session"], "step": d["step"], "receipt_depth": depth}
                    for d, depth in pending.values()
                ],
            }
            if receiver_checks
            else {}
        ),
    }


def verify_compiled(root, entry):
    kp = entry["kp_experiment"]
    root = Path(root)
    lib = HERE / "sstis_library"
    if entry.get("user_import"):
        for f in ("key_policy.json", "checked_policy.json", "local_audit.json"):
            if (
                hashlib.sha256((root / f).read_bytes()).hexdigest()
                != entry["policy_artifact_sha256"][f]
            ):
                raise ValueError("Finite import artifact changed: " + f)
    for field, digest in [("ab", "ab"), ("interpretations", "json")]:
        if (
            hashlib.sha256((lib / entry[field]).read_bytes()).hexdigest()
            != entry["source_sha256"][digest]
        ):
            raise ValueError("Original source changed: " + field)
    files = {
        "source.protoc": "source_protoc_sha256",
        "model.protoc": "model_protoc_sha256",
        "observer_metadata.json": "metadata_sha256",
        "kp_message.obs": "obs_sha256",
    }
    for f, k in files.items():
        if hashlib.sha256((root / f).read_bytes()).hexdigest() != kp[k]:
            raise ValueError("Finite knowledge artifact has changed: " + f)
    # New imports carry a first-stage source certificate; retain compatibility
    # with historical packages but never claim they have this certificate.
    if entry.get(
        "source_normalization"
    ) is not None or "source_normalization_audit.json" in entry.get(
        "policy_artifact_sha256", {}
    ):
        from kp_source_normalization import audit as audit_source

        cert = root / "source_normalization_audit.json"
        digest = hashlib.sha256(cert.read_bytes()).hexdigest()
        if (
            digest != entry["policy_artifact_sha256"][cert.name]
            or digest != entry["source_normalization"]["sha256"]
        ):
            raise ValueError("Source normalization certificate changed")
        if (root / "source.protoc").read_bytes() != (
            root / "model.protoc"
        ).read_bytes():
            raise ValueError("Source normalization: compiled input changed")
        checked = json.loads((root / "checked_policy.json").read_text())
        if (
            checked != kp["key_policy"]
            or checked != entry["import_settings"]["key_policy"]
        ):
            raise ValueError("Source normalization: checked policy mismatch")
        actual = audit_source(root, entry["import_settings"], checked)
        if actual != json.loads(cert.read_text()):
            raise ValueError("Source normalization certificate does not reproduce")
        if entry["source_normalization"] != {
            "status": "validated",
            "version": actual["version"],
            "ground_steps": actual["ground_steps"],
            "sha256": digest,
        }:
            raise ValueError("Source normalization summary mismatch")
    stored_metadata = json.loads((root / "observer_metadata.json").read_text())
    if stored_metadata.get("active_delivery") != kp.get("active_delivery"):
        raise ValueError("Active delivery manifest and model metadata disagree")
    meta = stored_metadata["kp_knowledge"]
    if meta["properties"] != kp["properties"] or meta["initial"] != kp["initial"]:
        raise ValueError("Inconsistent finite term-knowledge manifest")
    if entry.get("joint_experiment"):
        from kp_joint_steps import verify_joint

        verify_joint(root, entry)
    else:
        if (root / "source.nta").read_bytes() != (root / "model.nta").read_bytes():
            raise ValueError("Finite source and BMC model differ")
        if kp.get("key_policy") is not None:
            model, obs, metadata = build(root / "model.protoc", policy=kp["key_policy"])
            if (
                model != (root / "model.nta").read_text()
                or obs != (root / "kp_message.obs").read_text()
                or metadata != json.loads((root / "observer_metadata.json").read_text())
            ):
                raise ValueError(
                    "Explicit-policy compilation does not reproduce the archived model"
                )
