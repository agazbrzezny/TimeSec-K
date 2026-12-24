"""Independent finite global *discrete* check of active interleaved models.
No modal or dense-time claim. Every clock guard is x>=0; positive time does
not change any projected location or term state, hence ignore it here.
The NTA synchronisation enumeration is compared with Horn-state execution.
"""

from collections import defaultdict, deque
import re, json, hashlib
from kp_finite_knowledge import Event, Atom, metadata_parameters
from kp_joint_oracle import (
    horn_rules,
    saturate,
    expected_observed,
    observed_local_states,
)
from protoc_to_nta_real_delay import parse_L
from scenario_tools import parse_nta


def check(model, metadata, max_states=10000, *, include_graph=False):
    kp = metadata["kp_knowledge"]
    a = metadata["active_delivery"]
    agents, inv = metadata_parameters(kp)
    if a.get("receiver_deadlines") or a.get("received_term_max_age"):
        raise ValueError(
            "Untimed discrete oracle cannot audit deadline models; use the timed structural and exact-rational witness audit"
        )
    _, blocks, _ = parse_nta(model)
    n = len(blocks) - len(agents)
    rules = horn_rules(frozenset(parse_L(t) for t in kp["universe"]), inv)
    observe = bool(kp.get("decision_observation"))
    state_ids = {
        x: {state: i for i, state in enumerate(observed_local_states(kp, x))}
        for x in agents
    }
    ids_states = {x: {v: k for k, v in state_ids[x].items()} for x in agents}
    ev = {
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
    nfa = defaultdict(lambda: defaultdict(dict))
    participants = defaultdict(set)
    for c, (block, edges) in enumerate(blocks):
        if any(
            body.strip()
            for body in re.findall(
                r"(?m)^location \d+\s*\n(.*?)^end\s*$", block, re.S | re.M
            )
        ):
            raise ValueError("Nonempty invariant outside untimed oracle scope")
        for e in edges:
            if any(
                not (
                    re.fullmatch(r"x\d+ >= 0", line.strip())
                    or re.fullmatch(r"reset x\d+", line.strip())
                )
                for line in e.body.splitlines()
                if line.strip()
            ):
                raise ValueError("Nontrivial clock guard outside untimed oracle scope")
            if e.label not in ev or e.label in nfa[c][e.src]:
                raise ValueError("Unknown or nondeterministic local label")
            nfa[c][e.src][e.label] = e.dst
            participants[e.label].add(c)
    # The independent environment semantics are specified by the reference phase
    # indices and audited branch descriptors, not read from the NTA edges.
    sem = {}
    for e in ev.values():
        if e.phase == "send" and e.actor != "I":
            sem[e.label] = (e.component, 2 * e.step - 2, 2 * e.step - 1)
        elif e.phase == "deliver" and e.actor != "I":
            sem[e.label] = (e.component, 2 * e.step - 1, 2 * e.step)
    for b in a["branches"]:
        c = b["component"]
        pending = 2 * b["step"] - 1
        if b["kind"] == "drop":
            sem[b["label"]] = (c, pending, b["location"])
        else:
            sem[b["send_label"]] = (c, pending, b["transit_location"])
            sem[b["deliver_label"]] = (c, b["transit_location"], b["delivery_location"])
    decisions = {d["delivery_label"]: d for d in a.get("decisions", [])}
    for dl, d in decisions.items():
        c, src, _ = sem[dl]
        sem[dl] = (c, src, d["receipt_location"])
        sem[d["decision_label"]] = (
            c,
            d["receipt_location"],
            (
                d["accepted_location"]
                if d["outcome"] == "accept"
                else d["rejected_location"]
            ),
        )
    # Continuation SEND/DELIVER have distinct locations, not the reference indices.
    binding_reports = {}
    binding_requirements = {}
    for r in a.get("binding_paths", []):
        key = r["slot"] + ":binding"
        v = r["bound_value"]
        binding_reports[r["decision_label"]] = {key: v}
        binding_requirements[r["send_label"]] = (r["receiver"], key, v)
        sem[r["send_label"]] = (
            r["component"],
            r["accepted_location"],
            r["transit_location"],
        )
        sem[r["deliver_label"]] = (
            r["component"],
            r["transit_location"],
            r["completion_location"],
        )
    if set(sem) != set(ev):
        raise ValueError("Incomplete independent event semantics")
    start = (0,) * len(blocks)
    seen = {start: ()}
    todo = deque([start])
    graph = {}
    first = {}
    transitions = 0
    for x in agents:
        if ids_states[x][0] != (
            saturate({parse_L(t) for t in kp["initial"][x]}, rules),
            frozenset(),
        ):
            raise ValueError("Initial Horn closure mismatch")
    while todo:
        w = todo.popleft()
        actual = {}
        theory = {}
        for l, cs in participants.items():
            if all(l in nfa[c][w[c]] for c in cs):
                actual[l] = tuple(
                    nfa[c][w[c]][l] if c in cs else w[c] for c in range(len(w))
                )
        for l, (c, src, dst) in sem.items():
            if w[c] != src:
                continue
            if l in decisions:
                d = decisions[l]
                t = parse_L(d["expected"])
                ks = ids_states[d["receiver"]][w[n + agents.index(d["receiver"])]][0]
                if t.payload not in ks or inv[t.key] not in ks:
                    raise ValueError(
                        "Receiver lacks expected nonce or inverse key before raw receipt"
                    )
            v = list(w)
            v[c] = dst
            enabled = True
            for i, x in enumerate(agents, n):
                k = expected_observed(
                    x,
                    ids_states[x][w[i]],
                    ev[l],
                    rules,
                    observe,
                    binding_reports,
                    binding_requirements,
                    inv,
                )
                if k is None:
                    enabled = False
                    break
                if k not in state_ids[x]:
                    raise ValueError("Missing Horn destination state")
                v[i] = state_ids[x][k]
            if enabled:
                theory[l] = tuple(v)
        if actual != theory:
            raise ValueError(
                "Global synchronized transition relation differs from Horn semantics"
            )
        graph[w] = theory
        transitions += len(theory)
        for l, v in theory.items():
            path = seen[w] + (l,)
            if l not in first:
                first[l] = path
            if v not in seen:
                if len(seen) >= max_states:
                    raise ValueError("Global discrete oracle state cap exceeded")
                seen[v] = path
                todo.append(v)
    # Verify a matching relay can reach normal completion after its own delivery,
    # without inferring completion just from an unrelated SAT query.
    relay_paths = {}
    for b in a["branches"]:
        if b["kind"] != "inject" or not b["match"]:
            continue
        l = b["deliver_label"]
        c = b["component"]
        target = max(e.step for e in ev.values() if e.component == c) * 2
        starts = [
            (v, seen[w] + (l,))
            for w, edges in graph.items()
            for lab, v in edges.items()
            if lab == l
        ]
        q = deque(starts)
        visited = {v for v, _ in starts}
        witness = None
        while q:
            w, path = q.popleft()
            if w[c] == target:
                witness = path
                break
            for lab, v in graph[w].items():
                if v not in visited:
                    visited.add(v)
                    q.append((v, path + (lab,)))
        relay_paths[str(l)] = list(witness) if witness is not None else None
    # Explicit outcomes are evaluated over ALL reachable quotient states,
    # not inferred from the presence of a syntactic edge.
    decisions_reachable = []
    for d in a.get("decisions", []):
        c = d["component"]
        reach = lambda l: l is not None and any(w[c] == l for w in seen)
        # A receiver decision adds no term and must preserve every term-set projection.
        for w, edges in graph.items():
            if d["decision_label"] not in edges:
                continue
            v = edges[d["decision_label"]]
            for i, x in enumerate(agents, n):
                old, new = ids_states[x][w[i]], ids_states[x][v[i]]
                if old[0] != new[0]:
                    raise ValueError("Decision changed a term-set projection")
                if observe and x == d["receiver"]:
                    if dict(new[1]) != {
                        **dict(old[1]),
                        f"{d['session']}:{d['step']}": d["outcome"],
                        **binding_reports.get(d["decision_label"], {}),
                    }:
                        raise ValueError("Missing own decision or binding observation")
                elif old != new:
                    raise ValueError("Decision leaks to another agent")
        decisions_reachable.append(
            {
                "delivery_label": d["delivery_label"],
                "decision_label": d["decision_label"],
                "message": d["message"],
                "receipt_reachable": reach(d["receipt_location"]),
                "wrong_acceptance_reachable": (
                    reach(d["accepted_location"]) if not d["match"] else None
                ),
                "wrong_rejection_reachable": (
                    reach(d["rejected_location"]) if not d["match"] else None
                ),
                "decision_label_reachable": d["decision_label"] in first,
                "term_observations_unchanged": True,
                **(
                    {
                        "own_verdict_recorded_only": not bool(
                            binding_reports.get(d["decision_label"])
                        )
                    }
                    if observe
                    else {}
                ),
            }
        )

    # Compare versions by projection to environment locations and closed term sets.
    # The digest covers all projected vertices and labelled edges, not just counts.
    def project(w):
        return [
            list(w[:n]),
            [
                sorted(t.pretty() for t in ids_states[a][w[i]][0])
                for i, a in enumerate(agents, n)
            ],
        ]

    vertices = {json.dumps(project(w), separators=(",", ":")) for w in seen}
    edges = {
        json.dumps([project(w), lab, project(v)], separators=(",", ":"))
        for w, ds in graph.items()
        for lab, v in ds.items()
    }
    projection = {
        "states": len(vertices),
        "edges": len(edges),
        "sha256": hashlib.sha256(
            json.dumps(
                [sorted(vertices), sorted(edges)], separators=(",", ":")
            ).encode()
        ).hexdigest(),
    }
    # Global branch reachability/shortest discrete labels; no native k conversion.
    result = {
        "status": "validated",
        "scope": "Complete discrete interleaved location/term quotient for the declared untimed model; clock steps projected out. Not a proof for arbitrary TIS joint actions or general attacker.",
        "states": len(seen),
        "edges": transitions,
        "execution_term_projection": projection,
        "reachable_labels": sorted(first),
        "unreachable_labels": sorted(set(ev) - set(first)),
        "first_label_paths": {str(k): list(v) for k, v in sorted(first.items())},
        **(
            {
                "binding_paths_reachable": [
                    {
                        "decision_label": r["decision_label"],
                        "bound_value": r["bound_value"],
                        "successor_send_reachable": r["send_label"] in first,
                        "successor_delivery_reachable": r["deliver_label"] in first,
                        "completion_reachable": any(
                            w[r["component"]] == r["completion_location"] for w in seen
                        ),
                    }
                    for r in a["binding_paths"]
                ]
            }
            if a.get("binding_paths")
            else {}
        ),
        "matching_relay_completion_paths": relay_paths,
        **({"receiver_outcomes": decisions_reachable} if decisions_reachable else {}),
    }

    if include_graph:
        # Preserve the BFS order (shortest action traces, not native SMT depth).
        order = list(seen)
        ids = {w: i for i, w in enumerate(order)}
        result["graph"] = {
            "agents": list(agents),
            "initial": ids[start],
            "worlds": [
                {
                    "id": i,
                    "locations": list(w),
                    "observations": {a: w[n + j] for j, a in enumerate(agents)},
                    "shortest_actions": list(seen[w]),
                }
                for i, w in enumerate(order)
            ],
            "edges": [
                [ids[w], l, ids[v]]
                for w, ds in graph.items()
                for l, v in sorted(ds.items())
            ],
        }
    return result
