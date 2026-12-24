"""Finite joint-event compilation for the KP-style explicit knowledge products.

One encoded global label represents one nonempty set of original events with
at most one event per execution component.  Every sender uses the pre-step
knowledge (plus its own event's declared fresh terms); all receptions and
fresh generation are committed atomically. A scheduler synchronises on every encoded label, so no two bundles can combine.
This is a finite joint-action semantics for the specified event schedules,
not an equivalence proof for the unrestricted KP/TIS protocol formalism.
"""

from __future__ import annotations
from itertools import product
from pathlib import Path
import hashlib, json, re
from kp_finite_knowledge import (
    INVERSES,
    closed,
    build,
    make_events,
    relevant,
    parse_protoc,
    metadata_parameters,
)
from scenario_tools import parse_nta

SCOPE = (
    "Experimental finite joint-step TIS compilation. All enabled nonempty sets of "
    "distinct execution-component events are considered, with sender gates on pre-step knowledge "
    "and simultaneous knowledge updates. Only TIS/SSTIS; finite prescribed ground schedules, "
    "not an unrestricted intruder or a proof of equivalence to the original formalism."
)


def batches(events, max_batches=512):
    groups = {}
    for e in events:
        groups.setdefault(e.component, []).append(e)
    if len(groups) > 3:
        raise ValueError("Joint compiler supports at most three execution components")
    candidates = []
    for es in product(
        *[[None] + sorted(g, key=lambda e: e.label) for _, g in sorted(groups.items())]
    ):
        es = tuple(sorted((e for e in es if e is not None), key=lambda e: e.label))
        if len(es) >= 2:
            candidates.append(es)
        if len(candidates) > max_batches:
            raise ValueError("Joint-action bundle limit exceeded")
    # Keep every original singleton label stable.
    result = {e.label: (e,) for e in events}
    start = max(result) + 1
    for n, es in enumerate(
        sorted(candidates, key=lambda es: tuple(e.label for e in es)), start
    ):
        result[n] = es
    return result


def joint_update(agent, old, es, universe, inverses=INVERSES):
    additions = set()
    for e in es:
        if not relevant(e, agent):
            continue
        if e.phase == "send" and e.actor == agent:
            # Never use an item acquired in another event of the same bundle.
            if e.term not in closed(old | e.generated, universe, inverses):
                return None
            additions.update(e.generated)
        additions.add(e.term)
    return closed(old | additions, universe, inverses)


def build_joint(protoc: Path, *, compromised=False, policy=None):
    if policy and "delivery_choices" in policy:
        raise ValueError("Active delivery is not implemented for joint bundles")
    serial, obs, metadata = build(protoc, compromised=compromised, policy=policy)
    kp = metadata["kp_knowledge"]
    from protoc_to_nta_real_delay import parse_L

    agents, inverses = metadata_parameters(kp)
    runs = parse_protoc(str(protoc))
    events = make_events(
        runs, agents, policy.get("extra_generation") if policy else None
    )
    bundles = batches(events)
    universe = frozenset(parse_L(t) for t in kp["universe"])
    _, blocks, _ = parse_nta(serial)
    if len(blocks) != len(runs) + len(agents):
        raise ValueError("Unexpected source component layout")
    block_re = re.compile(
        r"(?m)^automaton(?:\s+#\d+)?\s*\n.*?^end\s+#automaton\s+\d+\s*$", re.S | re.M
    )
    bm = list(block_re.finditer(serial))
    out = []
    pos = 0
    stats = {}
    blocked_by_agent = {}
    for i, m in enumerate(bm):
        out.append(serial[pos : m.start()])
        old = m[0]
        extra = []
        if i < len(runs):
            for lab, es in bundles.items():
                if len(es) == 1:
                    continue
                member = next((e for e in es if e.component == i), None)
                if member:
                    edges = [e for e in blocks[i][1] if e.label == member.label]
                    if not edges:
                        raise ValueError("Missing source execution edge")
                    for e in edges:
                        extra.append(f"transition {e.src} {e.dst} {lab}\n{e.body}end\n")
        else:
            a = agents[i - len(runs)]
            d = kp["components"][a]
            dead = d["unreachable_reserved_location"]
            states = [frozenset(parse_L(t) for t in ts) for ts in d["states"]]
            ids = {s: j for j, s in enumerate(states)}
            blocked = []
            for lab, es in bundles.items():
                if len(es) == 1 or not any(relevant(e, a) for e in es):
                    continue
                n = 0
                for src, state in enumerate(states):
                    dest = joint_update(a, state, es, universe, inverses)
                    if dest is None:
                        continue
                    if dest not in ids:
                        raise ValueError(
                            "Joint update left the finite singleton-closure state space"
                        )
                    extra.append(f"transition {src} {ids[dest]} {lab}\nend\n")
                    n += 1
                if not n:
                    # Permanently disabled alphabet member, never reachable.
                    extra.append(f"transition {dead} {dead} {lab}\nend\n")
                    blocked.append(lab)
            blocked_by_agent[a] = blocked
            d["transitions"] += len(extra)
            d["permanently_blocked_labels"] = sorted(
                d["permanently_blocked_labels"] + blocked
            )
        stats[str(i)] = len(extra)
        if old.count("\nvaluation\n") != 1:
            raise ValueError("Unexpected valuation syntax")
        out.append(
            old.replace("\nvaluation\n", "\n" + "".join(extra) + "\nvaluation\n", 1)
        )
        pos = m.end()
    tail = serial[pos:]
    if tail.count("end #network") != 1:
        raise ValueError("Unexpected network tail")
    # The scheduler is an environment component, absent from every observation.
    # Its two locations record whether the last discrete action was joint.
    # Its alphabet is ALL labels, including singletons. One scheduler action
    # per step prevents combinations of different bundle labels.
    scheduler = len(blocks) + 1
    props = [
        int(x)
        for block, _ in blocks
        for line in re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)[
            1
        ].splitlines()
        if line.strip()
        for x in line.split()[1:]
    ]
    p = max(props) + 1
    sched = (
        f"# Automaton #{scheduler} - Joint-action selector (environment; not observed)\n"
        f"automaton #{scheduler}\nlocation 0\nend\nlocation 1\nend\n"
        + "".join(
            f"transition {src} {int(len(es)>1)} {l}\nend\n"
            for src in (0, 1)
            for l, es in bundles.items()
        )
        + f"valuation\n0 {p}\n1 {p+1}\nend\nend #automaton {scheduler}\n\n"
    )
    text = "".join(out) + tail.replace("end #network", sched + "end #network")
    text = text.replace("network\n", "network\n# TIMESEC_K_JOINT_ACTIONS_TIS_ONLY\n", 1)
    kp["scope"] = SCOPE
    kp["descriptions"][
        f"p{p}"
    ] = "Environment joint-action selector: initial or most recent discrete step is a singleton"
    kp["descriptions"][
        f"p{p+1}"
    ] = "Environment joint-action selector: most recent discrete step contains at least two original events"
    metadata["joint_steps"] = {
        "scope": SCOPE,
        "scheduler_component": scheduler - 1,
        "scheduler_atom": f"p{p+1}",
        "bundles": {str(l): [e.label for e in es] for l, es in bundles.items()},
        "multi_event_bundles": sum(len(es) > 1 for es in bundles.values()),
        "added_transitions": stats,
        "permanently_blocked_by_agent": blocked_by_agent,
    }
    metadata["observation_audit"][
        "scope"
    ] += " Joint selector belongs to the environment, excluded from every agent map."
    return serial, text, obs, metadata


def verify_joint(root, entry):
    root = Path(root)
    j = entry["joint_experiment"]
    if (
        hashlib.sha256((root / "source.nta").read_bytes()).hexdigest()
        != j["source_nta_sha256"]
    ):
        raise ValueError("Joint source model changed")
    serial, model, obs, meta = build_joint(
        root / "model.protoc",
        compromised=entry["kp_experiment"]["compromised_KA_private"],
        policy=entry["kp_experiment"].get("key_policy"),
    )
    if (
        (root / "source.nta").read_text() != serial
        or (root / "model.nta").read_text() != model
        or (root / "kp_message.obs").read_text() != obs
        or json.loads((root / "observer_metadata.json").read_text()) != meta
    ):
        raise ValueError("Joint compilation does not reproduce the archived model")
    if j["multi_event_bundles"] != meta["joint_steps"]["multi_event_bundles"]:
        raise ValueError("Joint bundle manifest mismatch")
    return True
