#!/usr/bin/env python3
"""Complete finite, untimed interleaved KP graph analysis, NOT native BMC.

Input must pass the existing source/observer/Horn audit. Clocks are ignored
only after the active oracle has rejected nontrivial guards/invariants.
No conclusions about timed models, joint actions, or unbounded sessions.
"""

from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path
from collections import defaultdict, deque
from kp_active_oracle import check
from kp_finite_knowledge import build
from kp_joint_oracle import audit_singleton
from scenario_tools import parse_nta
from finite_relation_oracle import evaluate

SCOPE = (
    "Complete reachable discrete graph of one declared finite, untimed, "
    "interleaved KP active-delivery model. Action paths omit time steps. "
    "Epistemic alternatives range over the whole reachable graph, not "
    "exact or bounded native SMT endpoints. No general protocol security claim."
)
MAX_MODAL_WORLDS = 1500


def load_graph(folder, *, max_states=MAX_MODAL_WORLDS):
    folder = Path(folder)
    model = (folder / "model.nta").read_text()
    obs = (folder / "kp_message.obs").read_text()
    meta = json.loads((folder / "observer_metadata.json").read_text())
    if not meta.get("active_delivery") or meta.get("joint_experiment"):
        raise ValueError("Requires a finite singleton active-delivery model")
    policy = meta.get("kp_knowledge", {}).get("key_policy")
    if not isinstance(policy, dict):
        raise ValueError("Explicit finite key policy required")
    expected_model, expected_obs, expected_meta = build(
        folder / "model.protoc", policy=policy
    )
    if (model, obs, meta) != (expected_model, expected_obs, expected_meta):
        raise ValueError(
            "Source/policy does not reproduce model, observer map and metadata"
        )
    audit = audit_singleton(model, obs, meta, folder / "model.protoc")
    if audit["status"] != "validated":
        raise ValueError("Independent source and local-state audit did not validate")
    result = check(model, meta, max_states=max_states, include_graph=True)
    graph = result["graph"]
    _, blocks, _ = parse_nta(model)
    valuations = []
    declared = set()
    for block, _ in blocks:
        v = re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)
        if not v:
            raise ValueError("Missing component valuation")
        by_loc = defaultdict(set)
        for line in v[1].splitlines():
            if line.strip():
                loc, *ps = map(int, line.split())
                by_loc[loc].update(ps)
                declared.update(ps)
        valuations.append(by_loc)
    for w in graph["worlds"]:
        w["atoms"] = sorted(
            set().union(*(valuations[i][loc] for i, loc in enumerate(w["locations"])))
        )
    graph["declared_atoms"] = sorted(declared)
    graph["scope"] = SCOPE
    graph["model_sha256"] = hashlib.sha256(model.encode()).hexdigest()
    graph["observation_sha256"] = hashlib.sha256(obs.encode()).hexdigest()
    graph["source_sha256"] = hashlib.sha256(
        (folder / "model.protoc").read_bytes()
    ).hexdigest()
    graph["metadata_sha256"] = hashlib.sha256(
        (folder / "observer_metadata.json").read_bytes()
    ).hexdigest()
    graph["audits"] = {
        "local": audit,
        "global": {k: v for k, v in result.items() if k != "graph"},
    }
    return graph


def analyze(graph, root, *, target=None, operator=None, members=(), negated=False):
    """Existential root condition q, optionally conjoined with +/- M_G p.

    Return a shortest root action trace and, for failed knowledge, a concrete
    indistinguishability path. No incomplete graph is returned by load_graph.
    """
    if type(root) is not int or root not in graph["declared_atoms"]:
        raise ValueError("Unknown root proposition")
    ws = graph["worlds"]
    ids = {w["id"]: w for w in ws}
    if len(ws) > MAX_MODAL_WORLDS:
        raise ValueError("Finite modal graph cap exceeded; no verdict")
    eligible = [w["id"] for w in ws if root in w["atoms"]]
    result = {"scope": SCOPE, "root": f"p{root}", "world_count": len(ws)}
    if operator is None:
        if target is not None or members or negated:
            raise ValueError("Reachability has no modal arguments")
        roots = eligible
        truth = None
    else:
        if type(target) is not int or target not in graph["declared_atoms"]:
            raise ValueError("Unknown target proposition")
        if (
            operator not in ("K", "E", "D", "C")
            or not members
            or len(set(members)) != len(members)
            or not set(members) <= set(graph["agents"])
            or (operator == "K" and len(members) != 1)
        ):
            raise ValueError("Invalid modal operator or group")
        members = tuple(members)
        # Explicit equivalence classes, with independent bit-matrix validation.
        partitions = {a: defaultdict(set) for a in members}
        for w in ws:
            for a in members:
                partitions[a][w["observations"][a]].add(w["id"])

        def direct(i):
            classes = [partitions[a][ids[i]["observations"][a]] for a in members]
            return (
                set.intersection(*classes) if operator == "D" else set.union(*classes)
            )

        false = {w["id"] for w in ws if target not in w["atoms"]}
        truth = {}
        if operator == "C":
            unseen = set(ids)
            while unseen:
                c = {min(unseen)}
                todo = deque(c)
                while todo:
                    j = todo.popleft()
                    for nxt in sorted(direct(j) - c):
                        c.add(nxt)
                        todo.append(nxt)
                for j in c:
                    truth[j] = not bool(c & false)
                unseen -= c
        else:
            truth = {i: not bool(direct(i) & false) for i in ids}
        roots = [i for i in eligible if truth[i] != negated]
        ref = [
            {
                **{a: w["observations"][a] for a in members},
                "p": target in w["atoms"],
                "q": root in w["atoms"],
                "root": True,
            }
            for w in ws
        ]
        independent = evaluate(ref, members, operator, negated)
        if [truth[w["id"]] for w in ws] != independent["truth_values"] or roots != [
            ws[i]["id"] for i in independent["eligible_roots"]
        ]:
            raise RuntimeError("Independent relation matrix disagrees; no verdict")
        result.update(
            operator=operator,
            group=list(members),
            target=f"p{target}",
            negated=negated,
            relation_check="validated",
            truth_values=[truth[w["id"]] for w in ws],
        )
    result.update(
        status="reachable" if roots else "unreachable",
        eligible_root_count=len(eligible),
        satisfying_root_count=len(roots),
    )
    if roots:
        i = min(roots, key=lambda j: (len(ids[j]["shortest_actions"]), j))
        result.update(root_world=i, root_actions=ids[i]["shortest_actions"])
        if operator and negated:
            # Include a separate execution witness for the indistinguishable
            # false world: epistemic links themselves are NOT execution steps.
            prev = {i: None}
            todo = deque([i])
            end = None
            while todo:
                j = todo.popleft()
                if j in false:
                    end = j
                    break
                if operator != "C" and j != i:
                    continue
                for nxt in sorted(direct(j) - prev.keys()):
                    prev[nxt] = j
                    todo.append(nxt)
            if end is None:
                raise RuntimeError("False knowledge has no witness")
            path = [end]
            while prev[path[-1]] is not None:
                path.append(prev[path[-1]])
            path.reverse()
            links = [
                [
                    a
                    for a in members
                    if ids[x]["observations"][a] == ids[y]["observations"][a]
                ]
                for x, y in zip(path, path[1:])
            ]
            result.update(
                epistemic_world_path=path,
                epistemic_equal_observers=links,
                falsifying_world=end,
                falsifying_actions=ids[end]["shortest_actions"],
            )
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model_folder", type=Path)
    ap.add_argument("--root", required=True, type=int)
    ap.add_argument("--target", type=int)
    ap.add_argument("--operator", choices=["K", "E", "D", "C"])
    ap.add_argument("--group", default="")
    ap.add_argument("--negated", action="store_true")
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    g = load_graph(args.model_folder)
    r = analyze(
        g,
        args.root,
        target=args.target,
        operator=args.operator,
        members=tuple(args.group),
        negated=args.negated,
    )
    data = {"graph": g, "result": r}
    if args.output:
        args.output.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "truth_values"}, indent=2))


if __name__ == "__main__":
    main()
