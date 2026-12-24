"""Sound negative counterpair certificate for the *audited* core models.
Drop clocks, invariants, depths and guards. Explore the asynchronous product
of all synchronised labels. Time preserves locations. A native TIS joint
step with distinct labels has disjoint participating components (one action
per component); serialising those labels preserves the final local locations
in this unguarded product. Hence all timed reachable location vectors are in
this overapproximation, including interleaved TIIS. An abstract pair is NOT
necessarily a timed counterexample. Absence of an abstract pair proves absence
of a timed counterpair under the selected discrete endpoint projection.
"""

from collections import defaultdict, deque
from itertools import product
from scenario_tools import parse_nta
from exact_common_finite import valuations, read_observers


def check(nta, obs, root, target, agent, cap=10000):
    text = nta.read_text()
    _, blocks, _ = parse_nta(text)
    agents = read_observers(obs)
    projection = agents[agent]
    participants = defaultdict(set)
    edges = defaultdict(list)
    for i, (_, es) in enumerate(blocks):
        for e in es:
            participants[e.label].add(i)
            edges[(i, e.src, e.label)].append(e.dst)
    initial = (0,) * len(blocks)
    seen = {initial}
    q = deque([initial])
    labels = sorted(participants)
    while q:
        state = q.popleft()
        for label in labels:
            comps = sorted(participants[label])
            choices = [edges[(i, state[i], label)] for i in comps]
            if not all(choices):
                continue
            for options in product(*choices):
                nxt = list(state)
                for i, l in zip(comps, options):
                    nxt[i] = l
                nxt = tuple(nxt)
                if nxt not in seen:
                    if len(seen) >= cap:
                        return {
                            "status": "unknown",
                            "complete": False,
                            "states": len(seen),
                            "scope": "Discrete overapproximation state cap reached; no verdict.",
                        }
                    seen.add(nxt)
                    q.append(nxt)
    r = valuations(text, root)
    t = valuations(text, target)

    def holds(s, p):
        return any(s[i] == v for i, v in p)

    def project(s):
        return tuple(s[i] for i in projection)

    roots = {project(s) for s in seen if holds(s, r)}
    alts = {project(s) for s in seen if not holds(s, t)}
    overlap = roots & alts
    result = {
        "status": "inconclusive" if overlap else "no_counterpair",
        "complete": True,
        "states": len(seen),
        "root_projection_count": len(roots),
        "falsifying_projection_count": len(alts),
        "overlap_count": len(overlap),
        "agent": agent,
        "root_atom": "p" + str(root),
        "target_atom": "p" + str(target),
        "observer_components": [i + 1 for i in projection],
        "scope": "Complete unguarded discrete product overapproximates timed reachable endpoint locations; absence of an abstract counterpair rules out a timed counterpair. An abstract overlap is inconclusive, not SAT. Native SMT status remains separate.",
    }
    if overlap:
        result["example_abstract_projection"] = list(min(overlap))
    return result
