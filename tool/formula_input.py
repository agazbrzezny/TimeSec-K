"""Strict, semantics-preserving interpretation of supported TimeSec-K queries.

Only selects vetted native formula templates; no user-supplied EFO is ever
passed directly to C++ or SMT. The interpretation is deterministic. A separate
opt-in LLM can *explain* the same fixed interpretation but cannot rewrite it.
"""

from __future__ import annotations
import re
from archive_engine import compile_archive_query, MODELS as ARCHIVE_MODELS
from sstis_engine import compile_query, MODELS as SSTIS_MODELS
from protocol_knowledge import compile_formula, ALL_QUERY_KEYS
from project_import import model_dir
from property_atoms import atoms

ATOMS = {
    "p1": "the designated first-SEND progress proposition (not an attack or authentication verdict)",
    "p61": "the selected successful outcome monitor in the curated SP2SP example",
    "p62": "the selected failing outcome monitor in the curated SP2SP example",
}

OP_LABELS = {
    "reach": "there is a bounded execution reaching the progress proposition",
    "fail_good": "agent A considers a successful alternative possible in a failing state",
    "good_fail": "agent A considers a failing alternative possible in a successful state",
    "know_good": "agent A knows the queried proposition",
    "not_know_good": "agent A does not know the queried proposition",
    "know_b": "agent B knows the queried proposition",
    "not_know_b": "agent B does not know the queried proposition",
    "everyone": "every selected agent individually knows the queried proposition",
    "not_everyone": "at least one selected agent does not know the queried proposition",
    "distributed": "the combined observations of the selected agents determine the proposition",
    "not_distributed": "even combined observations do not determine the proposition",
    "common": "the proposition is common knowledge among the selected agents, under the finite-quotient assumptions",
    "not_common": "the proposition is not common knowledge among the selected agents, under the finite-quotient assumptions",
    "common_depth1": "the proposition survives one round of epistemic indistinguishability, not the full fixed point",
    "not_common_depth1": "one-round epistemic indistinguishability does not establish the proposition",
    "common_depth2": "the proposition survives two rounds of epistemic indistinguishability, not the full fixed point",
    "not_common_depth2": "two-round epistemic indistinguishability does not establish the proposition",
}
GROUPS = ("A", "B", "AB")
CATALOG_KEYS = (
    "reach",
    "know_good",
    "not_know_good",
    "know_b",
    "not_know_b",
    "everyone",
    "not_everyone",
    "distributed",
    "not_distributed",
    "common",
    "not_common",
    "common_depth1",
    "not_common_depth1",
    "common_depth2",
    "not_common_depth2",
)
ARCHIVE_KEYS = CATALOG_KEYS + ("fail_good", "good_fail")


def _normalize(source: str) -> str:
    if not isinstance(source, str) or not source or len(source) > 220:
        raise ValueError("Enter a nonempty formula up to 220 characters.")
    t = source.replace("¬", "~").replace("∧", "&").replace("∨", "+")
    t = t.replace("K̄", "Kbar").replace("Ḱ", "Kbar").replace("ᴱ", "E")
    # Human-friendly braces for the set of agents.
    t = re.sub(
        r"(C[12]|[EDC])\s*_?\s*\{\s*([ABIS](?:\s*,\s*[ABIS]){0,3})\s*\}",
        r"\1[\2]",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s+", "", t)
    return t.upper()


def _canonical_query(key: str, group: str, model: str) -> str:
    if model in SSTIS_MODELS:
        return compile_query(key, group)[0]
    if model in ARCHIVE_MODELS:
        return compile_archive_query(key, group)
    if model == "sp2sp":
        return compile_formula(key, group)[0]
    raise ValueError("Select a supported model before entering a query.")


def _readable(key: str, group: str, model: str) -> str:
    if model == "sp2sp":
        base = "p62"
        target = "p61"
        if key == "good_fail":
            base, target = "p61", "p62"
    else:
        base = target = "p1"
    members = "A,B" if group == "AB" else group
    if key == "reach":
        return "EF(p1)"
    if key in ("fail_good", "good_fail"):
        return f"EF({base} & Kbar[A]({target}))"
    if key in ("know_good", "not_know_good", "know_b", "not_know_b"):
        agent = "B" if "know_b" in key else "A"
        neg = "~" if key.startswith("not_") else ""
        return f"EF({base} & {neg}K[{agent}]({target}))"
    op = {
        "everyone": "E",
        "not_everyone": "E",
        "distributed": "D",
        "not_distributed": "D",
        "common": "C",
        "not_common": "C",
        "common_depth1": "C1",
        "not_common_depth1": "C1",
        "common_depth2": "C2",
        "not_common_depth2": "C2",
    }[key]
    neg = "~" if key.startswith("not_") else ""
    return f"EF({base} & {neg}{op}[{members}]({target}))"


def valid_query(model: str, key: str, group: str) -> bool:
    if group not in GROUPS:
        return False
    if model == "sp2sp":
        allowed = ALL_QUERY_KEYS
    elif model in ARCHIVE_MODELS:
        allowed = ARCHIVE_KEYS
    elif model in SSTIS_MODELS:
        allowed = CATALOG_KEYS
    else:
        return False
    try:
        return key in allowed and bool(_canonical_query(key, group, model))
    except ValueError:
        return False


def _interpret_catalog(value: str, model: str, profile: str) -> dict:
    # Grammar is parsed, not executed. Build the native string from validated
    # integer propositions, known modalities and the A/B group enumeration.
    pattern = r"EF\(P(\d{1,6})(?:&(~)?(K|E|D|C|C1|C2)\[([ABIS](?:,[ABIS]){0,3})\]\(P(\d{1,6})\))?\)"
    m = re.fullmatch(pattern, value)
    if not m:
        raise ValueError(
            "Unsupported formula. Use EF(pN) or EF(pN & K/E/D/C[A,B](pM)); K takes one agent. I and S are available only on models with the respective agent. No arbitrary nesting."
        )
    root, neg, op, members, target = m.groups()
    root = int(root)
    target = int(target) if target is not None else root
    if profile not in SSTIS_MODELS[model]["profile_names"]:
        raise ValueError("Observation profile unavailable for this model")
    props = atoms(model_dir(model) / "model.nta")
    if root not in props or target not in props:
        raise ValueError(
            "The formula names a proposition not present in the selected model. Choose one from Properties."
        )
    if members is not None:
        names = members.split(",")
        if len(set(names)) != len(names):
            raise ValueError("Repeated agent in group")
        members = ",".join(sorted(names))
    group = "AB" if members is None else members.replace(",", "")
    kp = bool(SSTIS_MODELS[model].get("kp_experiment"))
    if "I" in group and not kp:
        raise ValueError(
            "Intruder I is supported only by finite term-knowledge models."
        )
    available = set(
        SSTIS_MODELS[model].get("kp_experiment", {}).get("component_counts", {})
    ) or {"A", "B"}
    if not set(group) <= available:
        raise ValueError("Observer absent from selected model.")
    if op == "K" and len(group) != 1:
        raise ValueError("K takes a single agent. Use E for everyone.")
    if op in ("C1", "C2") and group != "AB":
        raise ValueError("C1/C2 are supported only for group A,B.")
    if op == "C" and len(group) > 1:
        if profile == "role_ages":
            raise ValueError(
                "Exact C is unavailable with real-valued age observations; choose a discrete profile."
            )
        if root != target and not kp:
            raise ValueError(
                "Distinct root and target propositions for exact C are enabled on finite term-knowledge models."
            )
    if op is None:
        key = "reach"
        group = "AB"
    elif op == "K":
        key = (
            "know_s"
            if group == "S"
            else "know_i" if group == "I" else "know_b" if group == "B" else "know_good"
        )
    else:
        key = {
            "E": "everyone",
            "D": "distributed",
            "C": "common",
            "C1": "common_depth1",
            "C2": "common_depth2",
        }[op]
    if neg:
        key = "not_" + key
    formula = (
        f"EF(p{root})"
        if op is None
        else f'EF(p{root} & {"~" if neg else ""}{op}[{members}](p{target}))'
    )
    root_desc = props[root]["description"]
    target_desc = props[target]["description"]
    if root == 1 and not SSTIS_MODELS[model].get("full_core_experiment"):
        root_desc += " (first-SEND location, not a persistent sent flag)"
    if target == 1 and not SSTIS_MODELS[model].get("full_core_experiment"):
        target_desc += " (first-SEND location)"
    modal = {
        "K": f"agent {group} knows",
        "E": f"every agent in {members} individually knows",
        "D": f"the pooled observations of {members} establish",
        "C": f"it is common knowledge among {members} that",
        "C1": "one round of indistinguishability establishes",
        "C2": "two rounds of indistinguishability establish",
    }.get(op, "")
    explanation = f"This asks whether a bounded execution has the selected root location proposition p{root} ({root_desc}) at its checked endpoint."
    if op:
        explanation += f' At that endpoint, {"it is not the case that " if neg else ""}{modal} p{target} ({target_desc}) under the declared observations.'
    if op == "C" and len(group) > 1:
        explanation += " Exact common knowledge is restricted to the complete discrete quotient at this bound."
    if op in ("C1", "C2"):
        explanation += " This is a finite unfolding, not full common knowledge."
    explanation += " SAT means a bounded witness exists; UNSAT means no such witness at this checked bound. Neither result alone proves an unbounded security property."
    return {
        "formula": formula,
        "native_formula": formula,
        "formula_key": key,
        "group": group,
        "root_atom": root,
        "target_atom": target,
        "english": explanation,
        "mode": "deterministic",
        "warning": "Location predicates and endpoint observations only; arbitrary nesting and complete authentication semantics are not implemented.",
    }


def interpret(formula_text: str, model: str, profile: str = "role_flags") -> dict:
    value = _normalize(formula_text)
    if model in SSTIS_MODELS:
        if SSTIS_MODELS[model].get("full_core_experiment"):
            from authentication import PROPERTIES as AUTH_PROPERTIES, property_info

            for name in AUTH_PROPERTIES:
                if value == f"EF({name.upper()})":
                    if profile not in SSTIS_MODELS[model]["profile_names"]:
                        raise ValueError("Observation profile unavailable")
                    info = property_info(name)
                    return {
                        "formula": info["formula"],
                        "native_formula": "EF(true) + compiled event correspondence",
                        "formula_key": "reach",
                        "group": "AB",
                        "auth_property": name,
                        "english": info["english"],
                        "mode": "deterministic",
                        "warning": "Audited core event correspondence, not general authentication or an epistemic proposition.",
                    }
        return _interpret_catalog(value, model, profile)
    if model == "sp2sp":
        allowed = ALL_QUERY_KEYS
    elif model in ARCHIVE_MODELS:
        allowed = ARCHIVE_KEYS
    elif model in SSTIS_MODELS:
        allowed = CATALOG_KEYS
    else:
        raise ValueError("Unknown model")
    for group in ("AB", "A", "B"):
        for key in allowed:
            if not valid_query(model, key, group):
                continue
            equivalents = {
                _normalize(_readable(key, group, model)),
                _normalize(_canonical_query(key, group, model)),
            }
            if value not in equivalents:
                continue
            if key == "reach":
                group = "AB"
            elif key in (
                "know_good",
                "not_know_good",
                "know_b",
                "not_know_b",
                "fail_good",
                "good_fail",
            ):
                group = "B" if "know_b" in key else "A"
            if (
                model in SSTIS_MODELS
                and key in ("common", "not_common")
                and group == "AB"
                and profile == "role_ages"
            ):
                raise ValueError(
                    "Exact C[A,B] is unavailable with real-valued age observations; choose role_flags or message."
                )
            target = "p61/p62" if model == "sp2sp" else "p1"
            meaning = OP_LABELS[key]
            explanation = (
                f"This asks whether some execution within the selected BMC bound reaches a state where {meaning}. "
                f'The atomic proposition is {("the declared location proposition p1 in the archived automata fixture" if model in ARCHIVE_MODELS else ATOMS["p1"]) if target=="p1" else "the SP2SP outcome monitors (p61/p62)"}. '
                "SAT means a bounded witness exists; UNSAT means no such witness was found at this bound. "
                "Neither result alone proves an unbounded security property."
            )
            return {
                "formula": _readable(key, group, model),
                "native_formula": _canonical_query(key, group, model),
                "formula_key": key,
                "group": group,
                "english": explanation,
                "mode": "deterministic",
                "warning": "Only the displayed, supported fragment can be verified; arbitrary nested formulas are not supported.",
            }
    example = "EF(p62 & Kbar[A](p61))" if model == "sp2sp" else "EF(p1 & E[A,B](p1))"
    raise ValueError(
        "The typed formula is outside the verified fragment for this model. Example: "
        + example
        + ". No query was sent to the solver. Use the template menu or select a supported formula."
    )


def examples(model: str, group: str = "AB") -> list[str]:
    if model == "sp2sp":
        keys = ("fail_good", "know_good", "not_know_good", "everyone", "distributed")
    else:
        keys = (
            "reach",
            "know_good",
            "not_know_good",
            "everyone",
            "not_everyone",
            "distributed",
            "not_distributed",
            "common",
            "not_common",
            "common_depth2",
        )
    return [
        _readable(key, group, model) for key in keys if valid_query(model, key, group)
    ]
