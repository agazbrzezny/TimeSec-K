#!/usr/bin/env python3
"""Create a quantifier-free *fixed alternative cut* witness from a native
C++/SMT exact-8 primary, positive single Kbar[A] formula.
RESTRICTED to EF(pN & Kbar[A](pM)) and the form emitted by v46.
SAT gives a genuine witness to the original formula; UNSAT proves only the
selected cut UNSAT. This tool does not pretend to implement general ECTLK.
"""

import re, argparse, pathlib, json


def matching(s, start):
    if s[start] != "(":
        raise ValueError("expected opening paren")
    depth = 0
    for j in range(start, len(s)):
        if s[j] == "(":
            depth += 1
        elif s[j] == ")":
            depth -= 1
            if depth == 0:
                return j + 1
    raise ValueError("unbalanced sexp")


def make_pair(source, formula, alt_depth):
    fm = re.fullmatch(r"EF\(p(\d+) & Kbar\[A\]\(p(\d+)\)\)", formula.strip())
    if not fm:
        raise ValueError("Only positive EF(pN & Kbar[A](pM)) can be transformed")
    prefix = "; Translated formula\n"
    marker = source.find(prefix)
    if marker < 0:
        raise ValueError("Cannot find native translated formula")
    apos = source.find("(assert (and ", marker)
    if apos < 0:
        raise ValueError("Unexpected translated formula syntax")
    begin = source.find("(or (exists ", apos)
    if begin < 0:
        raise ValueError("Expected existential alternatives")
    end = matching(source, begin)
    expression = source[begin:end]
    es = []
    cursor = 0
    while True:
        idx = expression.find("(exists (", cursor)
        if idx < 0:
            break
        eend = matching(expression, idx)
        es.append(expression[idx:eend])
        cursor = eend
    if not es or alt_depth < 0 or alt_depth >= len(es):
        raise ValueError("Invalid alternative depth")
    selected = es[alt_depth]
    if selected.count("(exists ") != 1:
        raise ValueError("Unsupported nested quantifier")
    binder_start = selected.find("(", 7)
    binder_end = matching(selected, binder_start)
    binders = selected[binder_start:binder_end]
    decls = re.findall(r"\(\s*([waxt]_1_\d+(?:_\d+)?)\s+(Int|Real)\s*\)", binders)
    if len(decls) < 8 or len(set(name for name, _ in decls)) != len(decls):
        raise ValueError("Invalid binder list")
    body = selected[binder_end:].strip()
    if not body.endswith(")"):
        raise ValueError("Invalid exists closing")
    body = body[:-1].strip()
    if not body.startswith("(and "):
        raise ValueError("Unexpected witness body")
    expected_good = f"(= w_1_{alt_depth}_24 1)"
    if expected_good not in body and f"(= w_1_{alt_depth}_24 2)" not in body:
        # For this SP2SP case, GOOD/FAIL are monitor locations 1/2.
        raise ValueError("Expected endpoint status valuation missing")
    # all alt occurrences before depth k? only chosen cut in current formula.
    keep = source[:begin] + body + source[end:]
    const = "".join(f"(declare-const {name} {typ})\n" for name, typ in decls)
    keep = keep.replace(prefix, const + "\n" + prefix, 1)
    if keep.count("(exists ") or keep.count("(forall "):
        raise ValueError("Result still quantified; refuse")
    keep = keep.replace(
        "(check-sat)",
        "(check-sat)\n(get-value ("
        + " ".join(
            [f"w_{p}_{alt_depth}_{c}" for p in [0, 1] for c in [0, 1, 24]]
            + [f"t_{p}_{j}" for p in [0, 1] for j in [1, 3, 5, 7]]
            + [f"a_{p}_{j}_{c}" for p in [0, 1] for j in [2, 4, 6, 8] for c in [0, 1]]
        )
        + "))",
        1,
    )
    return keep, {
        "formula": formula,
        "alt_depth": alt_depth,
        "binders": len(decls),
        "note": "SAT of fixed-cut query implies SAT of original, UNSAT of fixed-cut does not imply UNSAT of original",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input")
    p.add_argument("--formula", required=True)
    p.add_argument("--alt-depth", type=int, default=8)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    src = pathlib.Path(a.input).read_text()
    qf, info = make_pair(src, a.formula, a.alt_depth)
    pathlib.Path(a.output).write_text(qf)
    print(json.dumps(info))
