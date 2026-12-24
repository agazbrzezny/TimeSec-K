#!/usr/bin/env python3
"""Unroll the sole positive named Kbar existential from V53 aligned mode.

Restricted to one EF(pN & Kbar[A](pM)) at --only-last with exactly one
same-depth alternative existential. The unrolled formula is quantifier free;
SAT of this formula verifies a witness in the original native translation.
No general ECTLK, perfect recall, or SMT refinement claim is made.
"""

from __future__ import annotations
import re
from fixed_cut_witness_v47 import matching


def unroll(
    source: str,
    formula: str,
    depth: int,
    components: tuple[int, ...],
    clocks: tuple[tuple[int, int], ...],
):
    if not re.fullmatch(r"EF\(p\d+ & Kbar\[A\]\(p\d+\)\)", formula):
        raise ValueError(
            "V53 witness extractor supports a single positive Kbar[A] only"
        )
    marker = "; Translated formula\n"
    pos = source.find(marker)
    if pos < 0:
        raise ValueError("Translated-formula marker missing")
    start = source.find("(exists (", pos)
    if start < 0 or source.count("(exists (") != 1 or source.count("(forall ("):
        raise ValueError("Expected exactly one V53 aligned existential, no forall")
    stop = matching(source, start)
    exp = source[start:stop]
    binder_start = exp.find("(", len("(exists "))
    binder_end = matching(exp, binder_start)
    b = exp[binder_start:binder_end]
    decl = re.findall(r"\(\s*([waxt]_1_\d+(?:_\d+)?)\s+(Int|Real)\s*\)", b)
    if len(decl) < 8 or len(decl) != len(set(name for name, _ in decl)):
        raise ValueError("Bad bound-variable declarations")
    if len(decl) != b.count("(w_") + b.count("(a_") + b.count("(x_") + b.count("(t_"):
        raise ValueError("Unexpected syntax in bound variables")
    body = exp[binder_end:].strip()
    if not body.endswith(")"):
        raise ValueError("Malformed existential body")
    body = body[:-1].strip()
    if not body.startswith("(and "):
        raise ValueError("Unexpected existential body")
    if f"w_1_{depth}_24" not in body:
        raise ValueError("Expected end-status witness missing")
    new = source[:start] + body + source[stop:]
    declares = "".join(f"(declare-const {name} {typ})\n" for name, typ in decl)
    new = new.replace(marker, declares + "\n" + marker, 1)
    if "(exists (" in new or "(forall (" in new:
        raise ValueError("Quantified formula after extraction")
    watches = [f"w_{p}_{depth}_24" for p in (0, 1)]
    for j in range(depth + 1):
        for comp in components:
            watches.extend([f"w_0_{j}_{comp}", f"w_1_{j}_{comp}"])
        for mon, clk in clocks:
            watches.extend([f"x_0_{j}_{clk}", f"x_1_{j}_{clk}"])
    watches = list(dict.fromkeys(watches))
    if new.count("(check-sat)") != 1:
        raise ValueError("Expected one check-sat")
    new = new.replace(
        "(check-sat)", "(check-sat)\n(get-value (" + " ".join(watches) + "))", 1
    )
    return new, {
        "alt_depth": depth,
        "number_of_declarations": len(decl),
        "number_of_probes": len(watches),
        "components": components,
        "event_clocks": clocks,
    }
