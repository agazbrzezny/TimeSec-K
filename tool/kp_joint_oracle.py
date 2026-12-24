"""Independent Horn-rule audit of compiled finite joint-step models.

Checks every explicit local transition, including permanently blocked labels,
against the declared pre-state send gate and simultaneous update. The audit
checks compilation relative to the supplied finite schedule and universe;
it is not an independent proof of the cryptographic model or SMT encoder.
"""

from collections import Counter
from itertools import product
import re
from kp_finite_knowledge import (
    Atom,
    Concat,
    Enc,
    INVERSES,
    make_events,
    parse_protoc,
    metadata_parameters,
)
from protoc_to_nta_real_delay import parse_L
from scenario_tools import parse_nta


def horn_rules(u, inverses=INVERSES):
    rules = set()
    for t in u:
        if isinstance(t, Concat):
            rules.add((frozenset(t.parts), t))
            rules.update((frozenset({t}), p) for p in t.parts)
        elif isinstance(t, Enc):
            rules.add((frozenset({t.key, t.payload}), t))
            rules.add((frozenset({t, inverses[t.key]}), t.payload))
    return tuple((pre, result) for pre, result in rules if pre <= u and result in u)


def saturate(seed, rules):
    known = set(seed)
    while True:
        size = len(known)
        for pre, t in rules:
            if pre.issubset(known):
                known.add(t)
        if size == len(known):
            return frozenset(known)


def expected(agent, state, events, rules):
    added = set()
    for e in events:
        if e.phase == "send":
            if e.actor == agent:
                if e.term not in saturate(state | e.generated, rules):
                    return None
                added.update(e.generated)
                added.add(e.term)
            if agent == "I":
                added.add(e.term)
        elif e.phase == "deliver" and e.receiver == agent:
            added.add(e.term)
    return saturate(state | added, rules)


def audit_compilation(serial, model, obs, metadata, protoc):
    kp = metadata["kp_knowledge"]
    j = metadata["joint_steps"]
    agents, inverses = metadata_parameters(kp)
    u = frozenset(parse_L(t) for t in kp["universe"])
    rules = horn_rules(u, inverses)
    es = make_events(
        parse_protoc(str(protoc)),
        agents,
        kp.get("key_policy", {}).get("extra_generation"),
    )
    by_lab = {e.label: e for e in es}
    n = len({e.component for e in es})
    scheduler = j["scheduler_component"]
    _, old, _ = parse_nta(serial)
    _, new, _ = parse_nta(model)
    if len(new) != len(old) + 1 or scheduler != len(old):
        raise ValueError("Selector layout mismatch")
    if re.findall(r"(?m)^clocks\s+(\d+)\s*$", serial) != re.findall(
        r"(?m)^clocks\s+(\d+)\s*$", model
    ):
        raise ValueError("Shared clock count changed")

    def loc_and_val(block):
        return (
            re.findall(r"(?m)^location\s+(\d+)\s*\n(.*?)^end\s*$", block, re.S | re.M),
            re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)[1],
        )

    for i, (b, _) in enumerate(old):
        if loc_and_val(b) != loc_and_val(new[i][0]):
            raise ValueError("Existing locations, invariants or valuations changed")
    combinations = {
        tuple(sorted(e.label for e in choice if e is not None))
        for choice in product(
            *[[None] + [e for e in es if e.component == c] for c in range(n)]
        )
    }
    combinations.discard(())
    bm = {int(k): tuple(v) for k, v in j["bundles"].items()}
    if set(bm.values()) != combinations or len(bm) != len(combinations):
        raise ValueError(
            "Joint bundles are not exactly all nonempty distinct-component choices"
        )
    if any(bm.get(l) != (l,) for l in by_lab):
        raise ValueError("Singleton label changed")
    # Exact environment transition replication, including alternative guards.
    checked_env = 0
    for c in range(n):
        exp = Counter(
            (e.src, e.dst, lab, e.body.strip())
            for lab, ls in bm.items()
            for e in old[c][1]
            if e.label in ls
        )
        actual = Counter((e.src, e.dst, e.label, e.body.strip()) for e in new[c][1])
        if actual != exp:
            raise ValueError("Execution edge/guard/reset mismatch")
        checked_env += sum(actual.values())
    checked = 0
    blocked = 0
    for a in agents:
        d = kp["components"][a]
        c = d["component"]
        dead = d["unreachable_reserved_location"]
        states = [frozenset(parse_L(t) for t in row) for row in d["states"]]
        ids = {st: i for i, st in enumerate(states)}
        if saturate({parse_L(t) for t in kp["initial"][a]}, rules) != states[0]:
            raise ValueError("Initial knowledge mismatch")
        exp = Counter()
        exp_labels = set()
        for lab, ls in bm.items():
            events = [by_lab[l] for l in ls]
            participates = any(
                (e.phase == "send" and a in (e.actor, "I"))
                or (e.phase == "deliver" and a == e.receiver)
                for e in events
            )
            if not participates:
                continue
            exp_labels.add(lab)
            enabled = 0
            for src, state in enumerate(states):
                dest = expected(a, state, events, rules)
                checked += 1
                if dest is None:
                    blocked += 1
                    continue
                if dest not in ids:
                    raise ValueError("Missing closed state")
                exp[(src, ids[dest], lab, "")] += 1
                enabled += 1
            if not enabled:
                exp[(dead, dead, lab, "")] += 1
        actual = Counter((e.src, e.dst, e.label, e.body.strip()) for e in new[c][1])
        if actual != exp:
            raise ValueError("Agent joint transition table mismatch: " + a)
        if any(e.dst == dead and e.src != dead for e in new[c][1]):
            raise ValueError("Reserved dead location reachable")
        # Original proposition valuations must be preserved exactly.
        val = lambda b: re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", b, re.S | re.M)[
            1
        ]
        if val(old[c][0]) != val(new[c][0]):
            raise ValueError("Agent valuation changed")
        if any(
            scheduler in map(int, line.split(":", 1)[1].split())
            for line in obs.splitlines()
            if line.startswith(a + ":")
        ):
            raise ValueError("Selector is visible to an agent")
    if Counter(
        (e.src, e.dst, e.label, e.body.strip()) for e in new[scheduler][1]
    ) != Counter(
        (src, int(len(ls) > 1), lab, "") for lab, ls in bm.items() for src in (0, 1)
    ):
        raise ValueError("Selector is not total over all labels")
    return {
        "status": "validated",
        "bundles": len(bm),
        "multi_event_bundles": sum(len(v) > 1 for v in bm.values()),
        "environment_edges_checked": checked_env,
        "local_gate_updates_checked": checked,
        "disabled_prestate_cases": blocked,
        "scope": "Exhaustive local finite compilation audit using an independent Horn-rule saturation algorithm; no claim about unbounded term algebra or all TIS models.",
    }


def observed_local_states(kp, agent):
    """Independent decoding of local term/decision pairs; no execution label.

    This is also used by the discrete reachability oracle. Empty memory is the
    old semantics; it must not be added when observation is disabled.
    """
    d = kp["components"][agent]
    observe = bool(kp.get("decision_observation"))
    slots = set(kp.get("key_policy", {}).get("receiver_checks", {}))
    timing_keys = {
        slot + ":" + name
        for slot, names in kp.get("key_policy", {})
        .get("receiver_timing_observations", {})
        .items()
        for name in names
    }
    binding_keys = {
        slot + ":binding"
        for slot in (
            *kp.get("key_policy", {}).get("receiver_bindings", {}),
            *kp.get("key_policy", {}).get("binding_relays", []),
        )
    }
    if observe:
        memories = d.get("decision_memory")
        if not isinstance(memories, list) or len(memories) != len(d["states"]):
            raise ValueError("Missing local decision memory")
        for mem in memories:
            if (
                not isinstance(mem, dict)
                or not set(mem) <= slots | timing_keys | binding_keys
                or any(
                    (
                        (
                            not isinstance(v, str)
                            or v not in kp["universe"]
                            or not isinstance(parse_L(v), Atom)
                        )
                        if k in binding_keys
                        else v
                        not in (
                            ("pass", "fail")
                            if k in timing_keys
                            else ("accept", "reject")
                        )
                    )
                    for k, v in mem.items()
                )
            ):
                raise ValueError("Invalid local decision or timing memory")
    else:
        if "decision_memory" in d:
            raise ValueError("Undeclared decision memory")
        memories = [{} for _ in d["states"]]
    return [
        (frozenset(parse_L(t) for t in terms), frozenset(mem.items()))
        for terms, mem in zip(d["states"], memories)
    ]


def expected_observed(
    agent,
    state,
    event,
    rules,
    observe,
    timing_reports=None,
    binding_requirements=None,
    inverses=None,
):
    terms, memory = state
    req = (binding_requirements or {}).get(event.label)
    if req and req[0] == agent and dict(memory).get(req[1]) != req[2]:
        return None
    dest = expected(agent, terms, [event], rules)
    if dest is None:
        return None
    report = (timing_reports or {}).get(event.label, {})
    if observe and event.phase == "deliver" and agent == event.receiver and report:
        new = dict(memory)
        if (
            not isinstance(event.term, Enc)
            or not isinstance(event.term.payload, Atom)
            or inverses is None
            or inverses.get(event.term.key) not in terms
            or any(
                k in new
                or not k.endswith(":binding")
                or v != event.term.payload.pretty()
                for k, v in report.items()
            )
        ):
            return None
        new.update(report)
        return dest, frozenset(new.items())
    if observe and event.phase in ("accept", "reject") and agent == event.receiver:
        new = dict(memory)
        slot = str(event.session) + ":" + str(event.step)
        if slot in new:
            return None
        new[slot] = event.phase
        new.update((timing_reports or {}).get(event.label, {}))
        return dest, frozenset(new.items())
    return dest, memory


def audit_singleton(model, obs, metadata, protoc):
    """Independent Horn check of every local single-event transition."""
    kp = metadata["kp_knowledge"]
    agents, inverses = metadata_parameters(kp)
    u = frozenset(parse_L(t) for t in kp["universe"])
    rules = horn_rules(u, inverses)
    es = make_events(
        parse_protoc(str(protoc)),
        agents,
        kp.get("key_policy", {}).get("extra_generation"),
    )
    active = metadata.get("active_delivery")
    extra_audit = {}
    binding_requirements = {}
    binding_audit = {}
    binding_extra = []
    if active:
        from kp_active_delivery import audit_environment
        from kp_finite_knowledge import build

        policy = dict(kp["key_policy"])
        choices = policy.pop("delivery_choices")
        checks = policy.pop("receiver_checks", None)
        policy.pop("observe_receiver_decisions", None)
        deadlines = policy.pop("receiver_deadlines", None)
        ages = policy.pop("received_term_max_age", None)
        policy.pop("receiver_timing_observations", None)
        bindings = policy.pop("receiver_bindings", None)
        policy.pop("binding_relays", None)
        reference, _, _ = build(protoc, policy=policy)
        from kp_translation_certificate import (
            reference_skeleton,
            local_valuations,
            timing_rules,
        )

        reference_edges = reference_skeleton(reference, parse_protoc(str(protoc)))
        timing_audit = {}
        reduced = model
        if bindings is not None:
            from kp_receiver_binding import audit_strip

            reduced, binding_extra, binding_audit = audit_strip(
                model, es, active, kp["key_policy"]
            )
        elif active.get("binding_paths") or active.get("receiver_bindings"):
            raise ValueError("Undeclared binding extension")
        if ages is not None:
            from kp_received_age import audit as audit_age

            es, count, decisions, timing_audit = audit_age(
                reference, reduced, es, active, kp["key_policy"]
            )
        elif deadlines is not None:
            from kp_receiver_deadlines import audit as audit_deadlines

            es, count, decisions, timing_audit = audit_deadlines(
                reference, reduced, es, active, kp["key_policy"]
            )
        elif checks is not None:
            from kp_receiver_acceptance import audit_checks

            es, count, decisions = audit_checks(
                reference, reduced, es, active, kp["key_policy"]
            )
        else:
            if active.get("decisions") or active.get("receiver_checks"):
                raise ValueError("Undeclared receiver decision")
            es, count = audit_environment(reference, reduced, es, active, choices)
            decisions = 0
        es = sorted(es + binding_extra, key=lambda e: e.label)
        if [
            (
                e.label,
                e.phase,
                e.actor,
                e.receiver,
                e.term.pretty(),
                e.session,
                e.step,
                e.component,
                sorted(t.pretty() for t in e.generated),
            )
            for e in es
        ] != [
            (
                x["labels"][0],
                x["phase"],
                x["sender"],
                x["receiver"],
                x["message"],
                x["sid"],
                x["step"],
                x["execution_component"],
                x["generated"],
            )
            for x in metadata["events"]
        ]:
            raise ValueError("Active event metadata mismatch")
        extra_audit = {
            **timing_audit,
            **binding_audit,
            "active_branches_checked": len(active["branches"]),
            "active_environment_edges_checked": count,
            **({"receiver_decisions_checked": decisions} if checks is not None else {}),
        }
    _, blocks, _ = parse_nta(model)
    checked = blocked = 0
    observe = bool(kp.get("decision_observation"))
    if observe != bool(kp.get("key_policy", {}).get("observe_receiver_decisions")):
        raise ValueError("Observation policy and metadata differ")
    policy = kp.get("key_policy", {})
    timing = policy.get("receiver_timing_observations", {})
    if timing != kp.get("timing_observation", {}).get("slots", {}):
        raise ValueError("Timing observation policy and metadata differ")
    # Independent outcome-to-report reconstruction from the already audited
    # environment edges. No shared compiler report-generation helper.
    reports = {}
    for d in (active or {}).get("decisions", []):
        slot = f'{d["session"]}:{d["step"]}'
        names = timing.get(slot, [])
        if not names or d["outcome"] != "accept":
            continue
        for label in [
            d["decision_label"],
            d.get("timeout_label"),
            d.get("age_reject_label"),
        ]:
            if label is None:
                continue
            values = {}
            if "deadline" in names and "deadline" in d:
                values[slot + ":deadline"] = (
                    "fail" if label == d.get("timeout_label") else "pass"
                )
            if (
                "received_age" in names
                and "received_age" in d
                and label != d.get("timeout_label")
            ):
                values[slot + ":received_age"] = (
                    "fail" if label == d.get("age_reject_label") else "pass"
                )
            reports[label] = values
    for path in (active or {}).get("binding_paths", []):
        key = path["slot"] + ":binding"
        v = path["bound_value"]
        reports.setdefault(path["decision_label"], {})[key] = v
        req = (path["receiver"], key, v)
        if binding_requirements.setdefault(path["send_label"], req) != req:
            raise ValueError("Inconsistent binding sender gate")
    if policy.get("receiver_bindings", {}) != kp.get("binding_observation", {}).get(
        "slots", {}
    ):
        raise ValueError("Binding observation policy and metadata differ")
    decision_cases = 0
    timing_cases = 0
    binding_cases = 0
    maps = {
        k: tuple(map(int, v.split()))
        for k, v in (l.split(":", 1) for l in obs.splitlines() if ":" in l)
    }
    for a in agents:
        d = kp["components"][a]
        c = d["component"]
        dead = d["unreachable_reserved_location"]
        states = observed_local_states(kp, a)
        ids = {s: i for i, s in enumerate(states)}
        if maps.get(a) != (c,):
            raise ValueError("Observation component mismatch")
        if (
            len(ids) != len(states)
            or (saturate({parse_L(t) for t in kp["initial"][a]}, rules), frozenset())
            != states[0]
        ):
            raise ValueError("Initial or unique local knowledge mismatch")
        if observe:
            own_slots = {
                f"{e.session}:{e.step}"
                for e in es
                if e.receiver == a and e.phase in ("accept", "reject")
            }
            own_timing = {
                slot + ":" + name for slot in own_slots for name in timing.get(slot, [])
            }
            own_bindings = {
                (p["slot"] + ":binding", p["bound_value"])
                for p in (active or {}).get("binding_paths", [])
                if p["receiver"] == a
            }
            if any(
                not {slot for slot, _ in mem}
                <= own_slots | own_timing | {k for k, _ in own_bindings}
                or any(
                    (k, v) not in own_bindings for k, v in mem if k.endswith(":binding")
                )
                for _, mem in states
            ):
                raise ValueError(
                    "Agent observes another receiver decision or timing report"
                )
            decision_props = {
                key: val
                for key, val in kp["properties"].items()
                if key.startswith(a + ":decision:")
            }
            expected_keys = {
                f"{a}:decision:{slot}:{verdict}"
                for slot in own_slots
                for verdict in ("accept", "reject")
            }
            if set(decision_props) != expected_keys:
                raise ValueError("Incorrect local verdict propositions")
            vals = {
                int(v.split()[0]): set(map(int, v.split()[1:]))
                for v in re.search(
                    r"(?m)^valuation\s*\n(.*?)^end\s*$", blocks[c][0], re.S | re.M
                )[1].splitlines()
                if v.strip()
            }
            timing_props = {
                key: val
                for key, val in kp["properties"].items()
                if key.startswith(a + ":timing:")
            }
            if set(timing_props) != {
                f"{a}:timing:{slot}:{report}"
                for slot in own_timing
                for report in ("pass", "fail")
            }:
                raise ValueError("Incorrect timing report propositions")
            binding_props = {
                key: val
                for key, val in kp["properties"].items()
                if key.startswith(a + ":binding:")
            }
            if set(binding_props) != {
                f'{a}:binding:{k.removesuffix(":binding")}:{v}' for k, v in own_bindings
            }:
                raise ValueError("Incorrect local binding propositions")
            for key, prop in {
                **decision_props,
                **timing_props,
                **binding_props,
            }.items():
                slot, verdict = key.split(":", 2)[2].rsplit(":", 1)
                slot += ":binding" if key in binding_props else ""
                pnum = int(prop[1:])
                expected_locs = {
                    i for i, (_, mem) in enumerate(states) if (slot, verdict) in mem
                }
                if not expected_locs:
                    expected_locs = {dead}
                if {i for i, ps in vals.items() if pnum in ps} != expected_locs:
                    raise ValueError("Local verdict proposition valuation mismatch")
                for j, (block, _) in enumerate(blocks):
                    if j != c and any(
                        pnum in map(int, v.split()[1:])
                        for v in re.search(
                            r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M
                        )[1].splitlines()
                        if v.strip()
                    ):
                        raise ValueError(
                            "Local verdict proposition leaks into another component"
                        )
                if key in binding_props:
                    binding_cases += len(states)
                elif key in timing_props:
                    timing_cases += len(states)
                else:
                    decision_cases += len(states)
        exp = Counter()
        for e in es:
            if not (
                (e.phase == "send" and a in (e.actor, "I"))
                or (e.phase in ("deliver", "accept", "reject") and a == e.receiver)
                or (e.phase == "drop" and a == "I")
            ):
                continue
            enabled = 0
            for src, s in enumerate(states):
                dest = expected_observed(
                    a, s, e, rules, observe, reports, binding_requirements, inverses
                )
                checked += 1
                if dest is None:
                    blocked += 1
                    continue
                if dest not in ids:
                    raise ValueError("Missing closed state")
                exp[(src, ids[dest], e.label, "")] += 1
                enabled += 1
            if not enabled:
                exp[(dead, dead, e.label, "")] += 1
        actual = Counter((e.src, e.dst, e.label, e.body.strip()) for e in blocks[c][1])
        if exp != actual:
            raise ValueError("Agent singleton transition table mismatch: " + a)
        if observe and any(e.dst == dead and e.src != dead for e in blocks[c][1]):
            raise ValueError("Reserved dead location reachable")
    if active:
        extra_audit["translation_certificate"] = {
            "reference_edges_checked": reference_edges,
            **timing_rules(model, metadata, es, parse_protoc(str(protoc))),
            **local_valuations(
                model,
                obs,
                kp,
                es,
                parse_protoc(str(protoc)),
                {a: observed_local_states(kp, a) for a in agents},
                rules,
                saturate,
            ),
        }
    return {
        "status": "validated",
        **extra_audit,
        "local_gate_updates_checked": checked,
        "disabled_prestate_cases": blocked,
        **({"local_decision_valuations_checked": decision_cases} if observe else {}),
        **({"local_timing_valuations_checked": timing_cases} if timing else {}),
        **(
            {"local_binding_valuations_checked": binding_cases}
            if binding_requirements
            else {}
        ),
        "scope": "Exhaustive local singleton table check using independent Horn saturation.",
    }
