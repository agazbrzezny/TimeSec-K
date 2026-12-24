"""Independent root-path replay for generated shared-clock split-step NTA.

Checks exact rational delay values, location/action synchronisation, source
clock guards, resets, target invariants (only empty invariants supported),
and root proposition. Does not check quantified epistemic alternatives or
prove the translator correct. Fail closed on unsupported model features.
"""

from __future__ import annotations
from fractions import Fraction
import collections, re
from scenario_tools import parse_nta


def rational(value):
    if not isinstance(value, str):
        raise ValueError("Missing rational delay")
    value = value.strip()
    if re.fullmatch(r"-?\d+(?:\.\d+)?", value):
        return Fraction(value)
    m = re.fullmatch(r"\(/\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)", value)
    if m:
        return Fraction(m[1]) / Fraction(m[2])
    raise ValueError("Unsupported rational representation: " + value[:80])


def fmt(v):
    return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"


def replay(text, rows, engine, root_atom, metadata):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing root trace")
    clock_match = re.search(r"(?m)^clocks\s+(\d+)\s*$", text)
    if not clock_match:
        raise ValueError("Only explicit shared-clock NTA supported")
    nclocks = int(clock_match[1])
    _, blocks, _ = parse_nta(text)
    locations = {}
    transitions = collections.defaultdict(list)
    participants = collections.defaultdict(set)
    truth = set()
    clock_names = {
        int(x[1]): x[0]
        for x in re.findall(r"(?m)^#\s+c\[([^\]]+)\] -> x(\d+)\s*$", text)
    }
    for i, (block, edges) in enumerate(blocks, 1):
        matches = re.findall(
            r"(?m)^location\s+(\d+)\s*\n(.*?)^end\s*$", block, re.S | re.M
        )
        if not matches or any(body.strip() for _, body in matches):
            raise ValueError("Nonempty invariants require an extended replay checker")
        locations[i] = {int(loc) for loc, _ in matches}
        v = re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)
        if not v:
            raise ValueError("Missing valuation block")
        for line in v[1].splitlines():
            if line.strip():
                l, *props = map(int, line.split())
                if root_atom in props:
                    truth.add((i, l))
        for e in edges:
            guards = []
            resets = set()
            for raw in e.body.splitlines():
                line = raw.strip()
                if not line:
                    continue
                if line.startswith("reset "):
                    for token in line.split()[1:]:
                        if not re.fullmatch(r"x\d+", token):
                            raise ValueError("Unsupported reset syntax")
                        c = int(token[1:])
                        resets.add(c)
                else:
                    m = re.fullmatch(r"x(\d+)\s*(<=|>=|<|>|=|==)\s*(-?\d+)", line)
                    if not m:
                        raise ValueError("Unsupported source guard " + line)
                    guards.append((int(m[1]), m[2], Fraction(m[3])))
            if any(not 0 <= c < nclocks for c in resets | {g[0] for g in guards}):
                raise ValueError("Unknown guard/reset clock")
            transitions[(i, e.src, e.dst, e.label)].append((guards, resets))
            participants[e.label].add(i)
    expected = set(locations)

    def row_state(r):
        l = {int(i): v for i, v in r["locations"].items()}
        a = {int(i): v for i, v in r["actions"].items()}
        if set(l) != expected or (r["depth"] > 0 and set(a) != expected):
            raise ValueError("Incomplete root state")
        if any(type(x) is not int or x not in locations[i] for i, x in l.items()):
            raise ValueError("Invalid root location")
        return l, a

    prev, _ = row_state(rows[0])
    if (
        rows[0]["depth"] != 0
        or any(v != 0 for v in prev.values())
        or rational(rows[0]["time_value"]) != 0
    ):
        raise ValueError("Initial state mismatch")
    clocks = [Fraction(0)] * nclocks
    elapsed = Fraction(0)
    events = []
    timeline = []
    labels = {int(l): x for x in metadata.get("events", []) for l in x["labels"]}
    joint = metadata.get("joint_steps")
    if joint and engine not in ("tis", "sstis"):
        raise ValueError("Joint bundles are not an interleaved model")
    outcomes = {
        int(x["good_label"]): (x, "freshness check passed")
        for x in metadata.get("delivery_outcomes", [])
    }
    outcomes.update(
        {
            int(x["fail_label"]): (x, "freshness check rejected")
            for x in metadata.get("delivery_outcomes", [])
        }
    )
    active_branches = {}
    for b in metadata.get("active_delivery", {}).get("branches", []):
        if b["kind"] == "drop":
            active_branches[b["label"]] = (
                "Original message suppressed; no receiver acquisition"
            )
        else:
            active_branches[b["send_label"]] = (
                "Derivability-gated intruder injection in transit"
            )
            active_branches[b["deliver_label"]] = (
                "Matching raw delivery resumes reference"
                if b["match"]
                else "Unmatched raw receipt; reference session ends (not a receiver-decision claim)"
            )
    for d in metadata.get("active_delivery", {}).get("decisions", []):
        active_branches[d["delivery_label"]] = "Raw receipt; receiver check pending"
        active_branches[d["decision_label"]] = (
            (
                "Receiver accepted matching nonce"
                if d["match"]
                else "Receiver accepted wrong ground term (terminal)"
            )
            if d["outcome"] == "accept"
            else "Receiver rejected wrong ground term (terminal)"
        )
    for r in metadata.get("active_delivery", {}).get("binding_paths", []):
        active_branches[r["decision_label"]] = (
            "Local binding recorded: " + r["bound_value"]
        )
        active_branches[r["send_label"]] = (
            "SEND uses recorded binding: " + r["bound_value"]
        )
    deadline_labels = {}
    age_labels = {}
    generation_times = {}
    timing_policy = (
        metadata.get("kp_knowledge", {})
        .get("key_policy", {})
        .get("receiver_timing_observations", {})
    )
    report_decisions = {}
    report_memory = {
        a: {} for a in metadata.get("kp_knowledge", {}).get("components", {})
    }
    if timing_policy:
        for d in metadata.get("active_delivery", {}).get("decisions", []):
            slot = f'{d["session"]}:{d["step"]}'
            if slot in timing_policy:
                for label in ("decision_label", "timeout_label", "age_reject_label"):
                    if label in d:
                        report_decisions[d[label]] = d
    for d in metadata.get("active_delivery", {}).get("decisions", []):
        if "deadline" in d:
            deadline_labels[d["decision_label"]] = (d, False)
            if "timeout_label" in d:
                deadline_labels[d["timeout_label"]] = (d, True)
                active_branches[d["timeout_label"]] = (
                    "Receiver rejected late response (terminal)"
                )
        if "received_age" in d:
            age_labels[d["decision_label"]] = (d, "accept")
            age_labels[d["age_reject_label"]] = (d, "age_reject")
            active_branches[d["age_reject_label"]] = (
                "Receiver rejected expired actual payload (terminal; idealised age guard)"
            )
            if "timeout_label" in d:
                age_labels[d["timeout_label"]] = (d, "deadline_reject")
                deadline_labels[d["age_reject_label"]] = (d, False)

    def guard_ok(g):
        c, op, b = g
        a = clocks[c]
        return {
            "<=": a <= b,
            ">=": a >= b,
            "<": a < b,
            ">": a > b,
            "=": a == b,
            "==": a == b,
        }[op]

    for depth, row in enumerate(rows[1:], 1):
        if row["depth"] != depth:
            raise ValueError("Nonconsecutive trace")
        now, acts = row_state(row)
        dt = rational(row["time_value"])
        active = {l for l in acts.values() if l != 0}
        if dt < 0:
            raise ValueError("Negative time step")
        if dt > 0:
            if active or now != prev:
                raise ValueError("Time step changed discrete state")
            clocks = [v + dt for v in clocks]
            elapsed += dt
            timeline.append(
                {
                    "depth": depth,
                    "kind": "time",
                    "delta": fmt(dt),
                    "elapsed": fmt(elapsed),
                }
            )
        else:
            if not active:
                raise ValueError("Null discrete action")
            if engine in ("tiis", "sstiis") and len(active) != 1:
                raise ValueError("Multiple global actions in interleaved step")
            resets = set()
            for lab in active:
                if {i for i, l in acts.items() if l == lab} != participants[lab]:
                    raise ValueError("Label synchronization mismatch")
            for i, l in acts.items():
                if l == 0:
                    if now[i] != prev[i]:
                        raise ValueError("Stuttering component changed location")
                    continue
                choices = [
                    rr
                    for guards, rr in transitions[(i, prev[i], now[i], l)]
                    if all(guard_ok(g) for g in guards)
                ]
                if not choices:
                    raise ValueError(
                        f"No enabled source transition at depth {depth}, component {i}, action L{l}"
                    )
                if len({frozenset(x) for x in choices}) != 1:
                    raise ValueError("Ambiguous reset choice")
                resets.update(choices[0])
            if joint:
                if len(active) != 1:
                    raise ValueError("Expected exactly one encoded joint label")
                encoded = next(iter(active))
                original = joint["bundles"].get(str(encoded))
                if not original:
                    raise ValueError("Unknown joint bundle")
                expanded = [(lab, encoded) for lab in original]
                if len({labels[l]["execution_component"] for l in original}) != len(
                    original
                ):
                    raise ValueError("Conflicting events in joint bundle")
            else:
                expanded = [(lab, lab) for lab in sorted(active)]
            for lab, encoded in expanded:
                if lab not in labels:
                    continue
                e = labels[lab]
                c = int(e["execution_component"]) + 1
                if acts.get(c) != encoded:
                    raise ValueError(
                        "Event label not performed by its declared execution automaton"
                    )
                event = {
                    "depth": depth,
                    "elapsed": fmt(elapsed),
                    "label": lab,
                    "session": e["sid"],
                    "step": e["step"],
                    "phase": e["phase"],
                    "sender": e["sender"],
                    "receiver": e["receiver"],
                    "source": prev[c],
                    "target": now[c],
                }
                if joint:
                    event.update(encoded_label=encoded, joint_size=len(expanded))
                if metadata.get("kp_knowledge"):
                    event["message"] = e["message"]
                if metadata.get("mixed_experiment") or metadata.get(
                    "full_core_experiment"
                ):
                    event.update(variant=e["variant"], message=e["message"])
                if lab in outcomes:
                    outcome, meaning = outcomes[lab]
                    ci = int(outcome["guard"]["clock"][1:])
                    age = clocks[ci]
                    event.update(
                        outcome=meaning,
                        age_clock=f"x{ci}",
                        term=clock_names.get(ci, f"x{ci}"),
                        age=fmt(age),
                        lifetime=outcome["guard"]["threshold"],
                    )
                elif lab in active_branches:
                    event["outcome"] = active_branches[lab]
                elif (
                    not metadata.get("full_core_experiment")
                    and not metadata.get("kp_knowledge")
                    and e["phase"] == "deliver"
                    and now[c] % 2
                ):
                    event["outcome"] = "FAIL location reached (shared-label model)"
                if lab in deadline_labels:
                    d, late = deadline_labels[lab]
                    t = d["deadline"]
                    age = clocks[int(t["clock"][1:])]
                    limit = t["limit"]
                    if (late and age <= limit) or (
                        not late and d["outcome"] == "accept" and age > limit
                    ):
                        raise ValueError(
                            "Receiver deadline inconsistent with reconstructed age"
                        )
                    event.update(
                        response_age=fmt(age),
                        response_deadline=limit,
                        deadline_clock=t["clock"],
                        deadline_expired=age > limit,
                        timeout_rejection=late,
                    )
                if e["phase"] == "send" and e.get("generated"):
                    generation_times[lab] = (elapsed, depth)
                if lab in age_labels:
                    d, kind = age_labels[lab]
                    t = d["received_age"]
                    age = clocks[int(t["clock"][1:])]
                    limit = t["limit"]
                    source = generation_times.get(t["generation_label"])
                    if (
                        source is None
                        or source[1] >= depth
                        or elapsed - source[0] != age
                    ):
                        raise ValueError(
                            "Actual term age does not agree with original generation event"
                        )
                    if (kind == "accept" and age > limit) or (
                        kind == "age_reject" and age <= limit
                    ):
                        raise ValueError("Actual payload age inconsistent with verdict")
                    event.update(
                        received_term=t["term"],
                        received_term_age=fmt(age),
                        received_term_max_age=limit,
                        received_term_age_clock=t["clock"],
                        generation_label=t["generation_label"],
                        generation_session=t["generation_session"],
                        generation_depth=source[1],
                        generation_elapsed=fmt(source[0]),
                        age_rejection=kind == "age_reject",
                    )
                if lab in report_decisions:
                    d = report_decisions[lab]
                    slot = f'{d["session"]}:{d["step"]}'
                    chosen = timing_policy[slot]
                    observed = {}
                    # Derive from exact reconstructed clocks, not the compiler's
                    # local transition map. A content failure skips timing; a
                    # failed deadline skips the age test even if its age is audited.
                    if d["outcome"] == "accept":
                        timely = True
                        if "deadline" in d:
                            timely = (
                                Fraction(event["response_age"])
                                <= d["deadline"]["limit"]
                            )
                            if "deadline" in chosen:
                                observed["deadline"] = "pass" if timely else "fail"
                        if timely and "received_age" in chosen:
                            observed["received_age"] = (
                                "pass"
                                if Fraction(event["received_term_age"])
                                <= d["received_age"]["limit"]
                                else "fail"
                            )
                    event["local_timing_reports"] = observed
                    report_memory[d["receiver"]].update(
                        {slot + ":" + name: value for name, value in observed.items()}
                    )
                events.append(event)
            for c in resets:
                clocks[c] = Fraction(0)
            timeline.append(
                {
                    "depth": depth,
                    "kind": "action",
                    "labels": sorted(active),
                    "elapsed": fmt(elapsed),
                    **({"original_event_labels": original} if joint else {}),
                }
            )
        prev = now
    if root_atom is not None and not any(prev.get(i) == l for i, l in truth):
        raise ValueError("Root proposition not true at final state")
    replay_result = None
    if metadata.get("replay_experiment"):
        from replay_audit import audit_events

        replay_result = audit_events(metadata["replay_experiment"], events, rows)
    if metadata.get("mixed_experiment"):
        from mixed_replay_audit import audit_events

        replay_result = audit_events(metadata["mixed_experiment"], events, rows)
    if metadata.get("full_core_experiment"):
        from full_core_audit import audit_events

        replay_result = audit_events(metadata["full_core_experiment"], events, rows)
    term_audit = None
    if metadata.get("kp_knowledge"):
        from kp_finite_knowledge import audit_trace

        term_audit = audit_trace(metadata, rows)
        if timing_policy:
            actual = {
                a: {
                    k: v
                    for k, v in mem.items()
                    if k.rsplit(":", 1)[-1] in ("deadline", "received_age")
                    and k.count(":") == 2
                }
                for a, mem in term_audit["final_decision_memory"].items()
            }
            if actual != report_memory:
                raise ValueError(
                    "Local reports differ from exact-rational sampled clock checks"
                )
            term_audit["timing_report_audit"] = {
                "status": "validated",
                "scope": "Independently reconstructed performed threshold reports from exact clock values; skipped checks remain absent.",
                "final_reports": actual,
            }
    return {
        "term_knowledge_audit": term_audit,
        "replay_provenance": replay_result,
        "status": "validated",
        "scope": "Independent exact-rational replay of the concrete root path against declared NTA transitions, clocks, synchronization and final location predicate when requested. Modal alternatives and full protocol semantics not checked.",
        "root_atom": ("p" + str(root_atom) if root_atom is not None else None),
        "steps": len(rows) - 1,
        "total_elapsed": fmt(elapsed),
        "events": events,
        "timeline": timeline,
    }


def audit_root(path, rows, engine, root_atom, metadata):
    if not rows:
        return None
    try:
        return replay(
            path.read_text(encoding="utf-8"), rows, engine, root_atom, metadata
        )
    except (ValueError, TypeError, KeyError, IndexError, ZeroDivisionError) as exc:
        return {
            "status": "not_validated",
            "scope": "Root replay did not establish source consistency; solver status is unchanged.",
            "reason": str(exc)[:240],
        }
