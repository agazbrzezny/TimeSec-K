"""Independent bit-matrix oracle for finite endpoint epistemic relations.

Uses Boolean matrices encoded by integer bit sets; transitive closure is
Warshall, rather than the connected-component BFS in the native C++ checker.
This verifies modal evaluation, NOT completeness of the SMT enumeration.
"""


def evaluate(worlds, members, operator="C", negated=False):
    n = len(worlds)
    if not n or not members or len(set(members)) != len(members):
        raise ValueError("Empty or repeated finite group")
    matrices = {
        a: [sum(1 << j for j, v in enumerate(worlds) if w[a] == v[a]) for w in worlds]
        for a in members
    }
    if operator.startswith("K"):
        a = operator[1:] if len(operator) > 1 else members[0]
        if a not in members or (operator == "K" and len(members) != 1):
            raise ValueError("Invalid individual operator")
        r = matrices[a][:]
    elif operator == "D":
        r = [(1 << n) - 1] * n
        for m in matrices.values():
            r = [x & y for x, y in zip(r, m)]
    elif operator in ("C", "E"):
        r = [0] * n
        for m in matrices.values():
            r = [x | y for x, y in zip(r, m)]
        if operator == "C":
            for k in range(n):
                b = 1 << k
                for i in range(n):
                    if r[i] & b:
                        r[i] |= r[k]
    else:
        raise ValueError("Unsupported operator")
    false = sum(1 << i for i, w in enumerate(worlds) if not w["p"])
    truth = [not bool(row & false) for row in r]
    roots = [
        i
        for i, w in enumerate(worlds)
        if w["root"] and w.get("q", w["p"]) and truth[i] != negated
    ]
    return {"truth_values": truth, "exists_root": bool(roots), "eligible_roots": roots}
