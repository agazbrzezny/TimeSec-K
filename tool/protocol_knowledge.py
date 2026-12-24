"""Protocol-level epistemic query macros for the unchanged native TIS/TIIS translator.

This file does NOT claim native support for nested epistemic operators or
multi-agent common knowledge.  E and D expand to equivalent formulas for the
explicit, endpoint-observation equivalence relations. No model is fabricated.
"""

from __future__ import annotations
from pathlib import Path

GROUPS = {"AB": ("A", "B"), "A": ("A",), "B": ("B",)}

# B's event monitors are the role-local monitors of the same bundled SP2SP
# export.  We make these additions explicit because early V48 minimal files
# declare only A. No world/trace enumeration or implicit global observer.
B_LOCAL = {
    "minimal_flags": "B: 29 30",
    "minimal_send_age": "B: 29 30 | ages 29@7",
    "minimal_pair": "B: 29 30 | ages 29@7 30@8",
}

BASE_FORMULAS = {
    "fail_good": "EF(p62 & Kbar[A](p61))",
    "good_fail": "EF(p61 & Kbar[A](p62))",
    "know_good": "EF(p62 & K[A](p61))",
    "not_know_good": "EF(p62 & ~K[A](p61))",
    "know_b": "EF(p62 & K[B](p61))",
    "not_know_b": "EF(p62 & ~K[B](p61))",
}
GROUP_QUERY_KEYS = (
    "everyone",
    "not_everyone",
    "distributed",
    "not_distributed",
    "common",
    "not_common",
)
ALL_QUERY_KEYS = (*BASE_FORMULAS, *GROUP_QUERY_KEYS)


def parse_observers(text: str) -> dict[str, tuple[set[int], set[tuple[int, int]]]]:
    out = {}
    for ln in text.splitlines():
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        name, sep, desc = ln.partition(":")
        if not sep or name.strip() not in ("A", "B", "I", "G"):
            raise ValueError("Unexpected named observer map line")
        left, ages_sep, right = desc.partition("| ages")
        components = {int(s) for s in left.split()}
        ages = set()
        if ages_sep:
            for s in right.split():
                mon, clock = s.split("@")
                ages.add((int(mon), int(clock)))
        if name in out:
            raise ValueError("Duplicate observer definition: " + name)
        out[name] = (components, ages)
    return out


def make_observer_map(original: Path, profile: str, group: str = "AB") -> str:
    if group not in GROUPS:
        raise ValueError("Unsupported group")
    raw = original.read_text(encoding="utf-8")
    items = parse_observers(raw)
    if "B" not in items:
        if profile not in B_LOCAL:
            raise ValueError("No B observation policy exists")
        items.update(parse_observers(B_LOCAL[profile]))
    if not all(a in items for a in ("A", "B")):
        raise ValueError("Missing protocol observer")
    components = set().union(*(items[a][0] for a in GROUPS[group]))
    ages = set().union(*(items[a][1] for a in GROUPS[group]))
    items["G"] = (components, ages)
    lines = ["# TimeSec-K generated, per-run protocol observation map."]
    lines.append("# G is the union projection for D_G, not a third agent.")
    for name in ("A", "B", "I", "G"):
        if name not in items:
            continue
        comps, age_set = items[name]
        if not comps:
            raise ValueError("Empty observer component set")
        line = name + ": " + " ".join(str(v) for v in sorted(comps))
        if age_set:
            line += " | ages " + " ".join(
                f"{mon}@{clk}" for mon, clk in sorted(age_set)
            )
        lines.append(line)
    return "\n".join(lines) + "\n"


def compile_formula(key: str, group: str = "AB") -> tuple[str, str]:
    if group not in GROUPS:
        raise ValueError("Unsupported knowledge group")
    if key in BASE_FORMULAS:
        return BASE_FORMULAS[key], "Individual-agent K or possibility (native C++/SMT)"
    if key not in GROUP_QUERY_KEYS:
        raise ValueError("Unsupported protocol formula")
    members = GROUPS[group]
    atom = "p61"
    if key in ("everyone", "not_everyone"):
        neg = key == "not_everyone"
        clauses = [("~" if neg else "") + f"K[{a}]({atom})" for a in members]
        expr = (" + " if neg else " & ").join(clauses)
        return (
            f"EF(p62 & ({expr}))",
            "E_G as "
            + ("disjunction of negated K_a" if neg else "conjunction of K_a")
            + " over the same bounded protocol model",
        )
    if key in ("distributed", "not_distributed"):
        return (
            f"EF(p62 & {'~' if key=='not_distributed' else ''}K[G]({atom}))",
            "D_G as knowledge under pooled A/B protocol observations",
        )
    # With one observer R_a is already an equivalence relation, and
    # (R_a)* = R_a.  Hence C_{a} = K_a and its classical negation.
    if len(members) != 1:
        raise ValueError(
            "Exact C_{A,B} is not implemented for protocol traces. The separate finite-model laboratory supports it; native TIS currently supports only K, E and D for the two-agent group."
        )
    a = members[0]
    return (
        f"EF(p62 & {'~' if key=='not_common' else ''}K[{a}]({atom}))",
        "Exact singleton C_{a}=K_a under the declared equivalence relation",
    )


def descriptions() -> dict[str, str]:
    return {
        "fail_good": "Possibility: successful alternative compatible with A in a failure state",
        "good_fail": "Possibility: failing alternative compatible with A in a success state",
        "know_good": "K_A: A knows the success predicate in a failing state",
        "not_know_good": "¬K_A: A does not know the success predicate",
        "know_b": "K_B: B knows the success predicate in a failing state",
        "not_know_b": "¬K_B: B does not know the success predicate",
        "everyone": "E_G: each selected agent individually knows p61",
        "not_everyone": "¬E_G: at least one selected agent lacks knowledge of p61",
        "distributed": "D_G: pooled local observations determine p61",
        "not_distributed": "¬D_G: pooled observations do not determine p61",
        "common": "C_G: exact native only for one-agent groups",
        "not_common": "¬C_G: exact native only for one-agent groups",
    }
