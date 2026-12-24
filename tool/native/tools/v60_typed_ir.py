#!/usr/bin/env python3
"""V60 fail-closed typed IR for the native local-recall SMT-LIB *subterm*.

This is an INDEPENDENT type checker/evaluator for the restricted SMT DP term.
It neither parses arbitrary SMT-LIB files nor certifies the C++ -> SMT emitter.
Each symbol is typed by its documented naming convention, not by a verified
source-language typing theorem. All checked code must remain within this subset.
"""

from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
import re

SORTS = ("Bool", "Int", "Real")
_NUM = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_VAR = re.compile(r"(?:w|x)_[01]_[0-9]+_[0-9]+")
_DP = re.compile(r"__v54_(?:ch[01]_[0-9]+|eq_[0-9]+_[0-9]+)")


@dataclass(frozen=True)
class Term:
    op: str
    sort: str
    children: tuple["Term", ...] = ()
    value: object = None


class TypeErrorSMT(ValueError):
    pass


def _fail(msg):
    raise TypeErrorSMT(msg)


def _numeral(s):
    if s.startswith("-"):
        _fail("noncanonical numeral: " + s)
    if not _NUM.fullmatch(s):
        return None
    return Term("lit", "Real" if "." in s else "Int", value=Fraction(s))


def lower(ast, bindings=None):
    """Convert V59 S-expression AST into typed, scoped IR. No implicit casts.

    SMT-LIB Int-to-Real coercion is accepted only in arithmetic/equality involving
    numeric types. For all other cases sort equality is exact. Every native DP
    variable must be introduced by a preceding nested `let` expression.
    """
    bindings = {} if bindings is None else bindings
    if isinstance(ast, str):
        if ast in ("true", "false"):
            return Term("lit", "Bool", value=(ast == "true"))
        num = _numeral(ast)
        if num is not None:
            return num
        if ast in bindings:
            return Term("sym", bindings[ast], value=ast)
        if _VAR.fullmatch(ast):
            return Term("sym", "Int" if ast.startswith("w_") else "Real", value=ast)
        _fail("unbound or unsupported symbol: " + ast)
    if not isinstance(ast, list) or not ast or not isinstance(ast[0], str):
        _fail("malformed S-expression")
    op = ast[0]
    if op == "let":
        if len(ast) != 3 or not isinstance(ast[1], list) or len(ast[1]) != 1:
            _fail("only one nested let binding supported")
        pair = ast[1][0]
        if not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str):
            _fail("invalid let binding")
        name = pair[0]
        if not _DP.fullmatch(name) or name in bindings:
            _fail("invalid/shadowed DP binding " + name)
        init = lower(pair[1], bindings)
        if init.sort != "Bool":
            _fail("DP binding must be Boolean")
        body = lower(ast[2], {**bindings, name: "Bool"})
        if body.sort != "Bool":
            _fail("DP body must be Boolean")
        return Term("let", "Bool", (init, body), name)
    args = tuple(lower(t, bindings) for t in ast[1:])
    if op == "not":
        if len(args) != 1 or args[0].sort != "Bool":
            _fail("not: expected Bool")
        return Term(op, "Bool", args)
    if op in ("and", "or", "=>"):
        if (op == "=>" and len(args) != 2) or any(a.sort != "Bool" for a in args):
            _fail(op + ": Boolean operands expected")
        return Term(op, "Bool", args)
    if op == "=":
        if len(args) < 2:
            _fail("equality needs >=2 operands")
        sorts = set(a.sort for a in args)
        if len(sorts) > 1 and not sorts.issubset({"Real", "Int"}):
            _fail("mixed Bool/numeric equality")
        return Term(op, "Bool", args)
    if op == "/":
        if len(args) != 2 or any(a.sort not in ("Int", "Real") for a in args):
            _fail("division expects two numerics")
        return Term(op, "Real", args)
    if op == "to_int":
        if len(args) != 1 or args[0].sort != "Real":
            _fail("to_int requires Real")
        return Term(op, "Int", args)
    _fail("unsupported operator: " + op)


def evaluate(term: Term, env, trace=None, local=None):
    """Evaluate strictly typed IR using exact Fraction rational arithmetic.
    No Python eval, no solver calls, no floating-point arithmetic.
    """
    local = {} if local is None else local
    if term.op == "lit":
        return term.value
    if term.op == "sym":
        s = term.value
        if s in local:
            v = local[s]
        elif s in env:
            v = env[s]
        else:
            _fail("valuation missing " + s)
        if term.sort == "Bool" and type(v) is not bool:
            _fail("Bool valuation expected")
        if term.sort in ("Int", "Real") and (
            type(v) is bool or not isinstance(v, (int, Fraction))
        ):
            _fail("numeric valuation expected")
        if term.sort == "Int" and Fraction(v).denominator != 1:
            _fail("noninteger Int valuation")
        return v
    if term.op == "let":
        init, body = term.children
        v = evaluate(init, env, trace, local)
        if type(v) is not bool:
            _fail("DP binding not Bool")
        if trace is not None:
            if term.value in trace:
                _fail("duplicate trace entry")
            trace[term.value] = v
        return evaluate(body, env, trace, {**local, term.value: v})
    vals = [evaluate(x, env, trace, local) for x in term.children]
    if term.op == "not":
        return not vals[0]
    if term.op == "and":
        return all(vals)
    if term.op == "or":
        return any(vals)
    if term.op == "=>":
        return not vals[0] or vals[1]
    if term.op == "=":
        return all(v == vals[0] for v in vals[1:])
    if term.op == "/":
        if vals[1] == 0:
            _fail("division by zero")
        return Fraction(vals[0]) / Fraction(vals[1])
    if term.op == "to_int":
        return (
            vals[0].numerator // vals[0].denominator
            if isinstance(vals[0], Fraction)
            else vals[0]
        )
    _fail("unrecognized IR operator " + term.op)


def size(t):
    return 1 + sum(size(c) for c in t.children)


def count_ops(t, acc=None):
    acc = {} if acc is None else acc
    acc[t.op] = acc.get(t.op, 0) + 1
    for child in t.children:
        count_ops(child, acc)
    return acc
