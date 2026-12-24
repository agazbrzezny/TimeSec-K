#!/usr/bin/env python3
"""Independent byte-preservation check for V55's 9 fixed-cut queries.

The audited claim is narrowly syntactic: each QF query differs from the
original generator output only by selecting one branch of its *specific*
9-way existential disjunction, opening its binders as fresh constants, and
omitting diagnostic get-value commands. No Z3 result is inferred here.
"""

from __future__ import annotations
import argparse, hashlib, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from regression_cut_decomposition_v55 import make_decision_query
from regression_local_recall_v54 import generate, save_progress, CORE
from regression_native_quantization_v51 import ENGINES, FORMULAS

MARK = "; Translated formula\n"


def blank(s: str, i: int) -> int:
    while i < len(s):
        if s[i].isspace():
            i += 1
        elif s[i] == ";":
            j = s.find("\n", i)
            i = len(s) if j < 0 else j + 1
        else:
            break
    return i


def end_expr(s: str, i: int) -> int:
    i = blank(s, i)
    if i >= len(s):
        raise ValueError("missing expression")
    if s[i] != "(":
        if s[i] in '"|':
            quote = s[i]
            j = i + 1
            while j < len(s):
                if s[j] == "\\" and quote == '"':
                    j += 2
                    continue
                if s[j] == quote:
                    return j + 1
                j += 1
            raise ValueError("unclosed quoted token")
        j = i
        while j < len(s) and not s[j].isspace() and s[j] not in "();":
            j += 1
        if j == i:
            raise ValueError("bad atom")
        return j
    level = 0
    j = i
    quote = None
    while j < len(s):
        ch = s[j]
        if quote is not None:
            if ch == "\\" and quote == '"':
                j += 2
                continue
            if ch == quote:
                quote = None
        elif ch in '"|':
            quote = ch
        elif ch == ";":
            k = s.find("\n", j)
            if k < 0:
                raise ValueError("unclosed expression")
            j = k
        elif ch == "(":
            level += 1
        elif ch == ")":
            level -= 1
            if level == 0:
                return j + 1
            if level < 0:
                raise ValueError("unbalanced parentheses")
        j += 1
    raise ValueError("unclosed expression")


def children(s: str, i: int) -> tuple[int, list[tuple[int, int]]]:
    i = blank(s, i)
    if s[i] != "(":
        raise ValueError("expected S-expression")
    end = end_expr(s, i)
    pos = i + 1
    spans = []
    while True:
        pos = blank(s, pos)
        if pos >= end:
            raise ValueError("missing close")
        if s[pos] == ")":
            break
        j = end_expr(s, pos)
        spans.append((pos, j))
        pos = j
    if pos != end - 1:
        raise ValueError("invalid trailing content in expression")
    return end, spans


def atom(s, span):
    return s[span[0] : span[1]].strip()


def inspect_smt(source: str):
    if (
        source.count(MARK) != 1
        or source.count("(check-sat)") != 1
        or "(get-value" in source
    ):
        raise ValueError("Expected exactly one translated native formula and check-sat")
    marker = source.index(MARK)
    pos = blank(source, marker + len(MARK))
    assertion_end, ass = children(source, pos)
    if len(ass) != 2 or atom(source, ass[0]) != "assert":
        raise ValueError("Expected (assert ...)")
    _, conj = children(source, ass[1][0])
    if len(conj) != 3 or atom(source, conj[0]) != "and":
        raise ValueError("Expected (and base-status existential-disjunction)")
    if not re.fullmatch(r"\(= w_0_8_24 [12]\)", atom(source, conj[1])):
        raise ValueError("Unexpected target status or global cut")
    or_start, or_end = conj[2]
    _, alts = children(source, or_start)
    if len(alts) != 10 or atom(source, alts[0]) != "or":
        raise ValueError("Expected exactly nine existential cut branches")
    if source.count("(exists (") != 9 or source.count("(forall ("):
        raise ValueError("Unexpected or nested quantifier")
    branches = []
    for depth, span in enumerate(alts[1:]):
        _, expr = children(source, span[0])
        if len(expr) != 3 or atom(source, expr[0]) != "exists":
            raise ValueError(f"Cut {depth}: expected a single exists with body")
        _, decl_nodes = children(source, expr[1][0])
        decls = []
        for dn in decl_nodes:
            _, parts = children(source, dn[0])
            if len(parts) != 2 or atom(source, parts[1]) not in ("Int", "Real"):
                raise ValueError(f"Cut {depth}: invalid binder")
            name = atom(source, parts[0])
            kind = atom(source, parts[1])
            m = re.fullmatch(r"[wax]_1_(\d+)_\d+|t_1_(\d+)", name)
            if not m or int(m.group(1) or m.group(2)) > depth:
                raise ValueError(f"Cut {depth}: suspicious binder name {name}")
            decls.append((name, kind))
        if len(decls) < 8 or len({n for n, _ in decls}) != len(decls):
            raise ValueError(f"Cut {depth}: duplicate or missing binders")
        _, body_children = children(source, expr[2][0])
        if not body_children or atom(source, body_children[0]) != "and":
            raise ValueError(f"Cut {depth}: body must be a conjunction")
        body = source[expr[2][0] : expr[2][1]]
        if f"(= w_1_{depth}_24 1)" not in body and f"(= w_1_{depth}_24 2)" not in body:
            raise ValueError(f"Cut {depth}: missing expected terminal status")
        branches.append({"depth": depth, "decls": decls, "body": body})
    return {
        "marker": marker,
        "original_bytes": len(source),
        "or_span": (or_start, or_end),
        "branches": branches,
        "assert_sha256": hashlib.sha256(source[pos:assertion_end].encode()).hexdigest(),
    }


def audit_one(source: str, formula: str):
    info = inspect_smt(source)
    ostart, oend = info["or_span"]
    rows = []
    for branch in info["branches"]:
        depth = branch["depth"]
        const = "".join(f"(declare-const {n} {sort})\n" for n, sort in branch["decls"])
        replacement = source[:ostart] + branch["body"] + source[oend:]
        expected = replacement.replace(MARK, const + "\n" + MARK, 1)
        candidate = make_decision_query(source, formula, depth)
        if candidate != expected:
            raise ValueError(
                f"Cut {depth} changed more than the existential branch/binders"
            )
        if (
            candidate.count("(check-sat)") != 1
            or "(exists (" in candidate
            or "(forall (" in candidate
        ):
            raise ValueError(f"Cut {depth} not a single QF decision query")
        rows.append(
            {
                "cut": depth,
                "bytes": len(candidate),
                "sha256": hashlib.sha256(candidate.encode()).hexdigest(),
                "binders": len(branch["decls"]),
                "exact_byte_preservation": True,
            }
        )
    return {
        "original_bytes": len(source),
        "original_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "translated_assert_sha256": info["assert_sha256"],
        "cuts": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--all",
        action="store_true",
        help="Check 16 TIS/TIIS native formulas, not just 8",
    )
    args = ap.parse_args()
    dest = ROOT / "validation/v56_proof_boundary"
    dest.mkdir(parents=True, exist_ok=True)
    rows = []
    for eng in ENGINES:
        for f in (FORMULAS if args.all else FORMULAS[:1]):
            for profile, delta, _ in CORE:
                source = generate(eng, f, profile, delta)
                audit = audit_one(source, f)
                rows.append(
                    {
                        "engine": eng,
                        "formula": f,
                        "profile": profile,
                        "quantum": delta,
                        **audit,
                    }
                )
                save_progress(
                    dest / "structural_progress.json",
                    {"completed": len(rows), "rows": rows},
                )
                print("PASS STRUCTURE", eng, profile, delta, "cuts=9", flush=True)
    save_progress(
        dest / "structural_summary.json",
        {
            "version": "V56",
            "scope": "V55 fixed 9 positive Kbar cuts, k=8",
            "cases": len(rows),
            "cut_queries": 9 * len(rows),
            "rows": rows,
            "claim": "Byte-exact expression replacement and binder lifting relative to native C++ SMT; not a proof of SMT correctness or Lean kernel acceptance.",
        },
    )
    print(
        "PASS V56 structural audit:",
        len(rows),
        "native formulas",
        len(rows) * 9,
        "cuts",
    )


if __name__ == "__main__":
    main()
