"""Fail-closed compilation of pure timed-delivery restrictions.

Only one honest stale(term) override, on a same-session previously generated
clock with a single complementary freshness check, is supported. Preserve the
original source and apply the scenario constraint to BOTH delivery outcomes;
it is not a success guard. Other scenario types are deliberately not compiled.
"""

from __future__ import annotations
import re, collections, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "native/tools"))
from lift_sstis_acceptance import BLOCK, TRANS, VAL, parse_nta, lift
from lift_sstis_role_observations_v48 import EVENT, augment


def classify(run):
    ovs = run.get("overrides", [])
    if not ovs:
        return "reference", "No overrides."
    if len(ovs) == 1 and isinstance(ovs[0], dict):
        o = ovs[0]
        if (
            set(o) <= {"sid", "step", "kind", "tc_extra", "comment"}
            and o.get("kind", "honest") == "honest"
            and isinstance(o.get("tc_extra"), str)
            and re.fullmatch(r"stale\([A-Za-z_][A-Za-z0-9_]*(?:#\d+)?\)", o["tc_extra"])
        ):
            return (
                "pure_stale",
                "Pure network-delay restriction; requires explicit lifetime and a matching prior reset and delivery guard.",
            )
    if any("tc_extra" in o for o in ovs):
        return (
            "active_timed",
            "Active or compound timed scenario: requires separate provenance, attacker, and timing semantics.",
        )
    return (
        "active",
        "Message or role replacement: requires attacker derivability and session-binding validation.",
    )


def select_stale(run, sessions, step_count, lifetimes):
    if classify(run)[0] != "pure_stale":
        raise ValueError(
            "Only a single honest stale(term) scenario constraint is supported; replacements and active intruder cases remain source-only"
        )
    o = run["overrides"][0]
    sid = o.get("sid", 1)
    step = o.get("step", 1)
    if (
        type(sid) is not int
        or type(step) is not int
        or not 1 <= sid <= sessions
        or not 1 <= step <= step_count
    ):
        raise ValueError("Stale scenario session/step outside the declared model")
    term = o["tc_extra"][6:-1]
    base, _, instance = term.partition("#")
    if instance and int(instance) != sid:
        raise ValueError(
            "Cross-session stale term requires separate replay provenance; not supported"
        )
    if base not in lifetimes:
        raise ValueError("Stale scenario needs an explicit lifetime for " + base)
    if type(lifetimes[base]) is not int or not 0 <= lifetimes[base] <= 10000:
        raise ValueError("Invalid lifetime")
    return {
        "session": sid,
        "step": step,
        "term": f"{base}#{sid}",
        "lifetime": lifetimes[base],
        "source_constraint": o["tc_extra"],
        "restriction": "age >= lifetime + 1 (integer threshold from original JSON converter; not all dense-time expiry values)",
    }


def duplicate_edges(text):
    _, blocks, _ = parse_nta(text)
    return [
        {"component": c + 1, "from": s, "to": t, "label": l, "count": n}
        for c, (_, edges) in enumerate(blocks)
        for (s, t, l), n in collections.Counter(
            (e.src, e.dst, e.label) for e in edges
        ).items()
        if n > 1
    ]


def constrain_stale(text, target):
    """Apply a common scenario guard to both branches, without changing the synchronization alphabet."""
    if duplicate_edges(text):
        raise ValueError(
            "Duplicate transition keys in source model; cannot safely refine"
        )
    clock_matches = re.findall(
        r"(?m)^#\s+c\[" + re.escape(target["term"]) + r"\] -> (x\d+)\s*$", text
    )
    if len(clock_matches) != 1:
        raise ValueError("Expected unique age clock for " + target["term"])
    clock = clock_matches[0]
    lf = target["lifetime"]
    tags = [
        (int(l), r, int(sid), int(st), a, b, ph)
        for l, r, sid, st, a, b, ph in EVENT.findall(text)
    ]
    matches = [
        x
        for x in tags
        if x[2:4] == (target["session"], target["step"]) and x[-1] == "deliver"
    ]
    if len(matches) != 1:
        raise ValueError("No unique target delivery")
    label, run, sid, step, sender, receiver, _ = matches[0]
    bm = list(BLOCK.finditer(text))
    _, blocks, _ = parse_nta(text)
    execs = [
        i
        for i, (_, edges) in enumerate(blocks)
        if any(
            e.label == label and e.src == 2 * step - 1 and e.dst == 2 * step
            for e in edges
        )
    ]
    # The execution component has both a normal and a failure target at this phase.
    candidates = []
    for i in execs:
        edges = [e for e in blocks[i][1] if e.label == label]
        if (
            len(edges) == 2
            and len({e.src for e in edges}) == 1
            and len({e.dst for e in edges}) == 2
        ):
            candidates.append((i, edges))
    if len(candidates) != 1:
        raise ValueError(
            "Expected unique binary target delivery; multiple failure alternatives not supported"
        )
    ci, edges = candidates[0]
    good = next(e for e in edges if e.dst == 2 * step)
    bad = next(e for e in edges if e != good)
    good_lines = [x.strip() for x in good.body.splitlines() if x.strip()]
    bad_lines = [x.strip() for x in bad.body.splitlines() if x.strip()]
    g = f"{clock} <= {lf}"
    b = f"{clock} > {lf}"
    if (
        g not in good_lines
        or b not in bad_lines
        or sorted(x for x in good_lines if x != g)
        != sorted(x for x in bad_lines if x != b)
    ):
        raise ValueError(
            "No matching complementary freshness guard for " + target["term"]
        )
    # A clock must be reset exactly at an earlier SEND of the same session.
    resets = [
        (i, e)
        for i, (_, es) in enumerate(blocks)
        for e in es
        if any(
            clock in line.split()[1:]
            for line in e.body.splitlines()
            if line.strip().startswith("reset ")
        )
    ]
    previous_sends = {
        x[0] for x in tags if x[2] == sid and x[3] < step and x[-1] == "send"
    }
    if (
        len(resets) != 1
        or resets[0][0] != ci
        or resets[0][1].label not in previous_sends
    ):
        raise ValueError(
            "Stale age must refer to a uniquely generated earlier same-session term"
        )
    restrict = f"{clock} >= {lf+1}"

    def patch(m):
        if int(m[3]) != label:
            return m[0]
        return f"transition {m[1]} {m[2]} {m[3]}\n{m[4]}{restrict}\nend"

    block = bm[ci]
    new = TRANS.sub(patch, block[0])
    result = text[: block.start()] + new + text[block.end() :]
    return result, {
        **target,
        "run": run,
        "clock": clock,
        "original_label": label,
        "execution_component": ci,
        "receiver": receiver,
        "sender": sender,
        "constraint": restrict,
        "generation_label": resets[0][1].label,
        "normal_location": good.dst,
        "fail_location": bad.dst,
    }


def valuations(text):
    _, blocks, _ = parse_nta(text)
    out = {}
    for i, (block, _) in enumerate(blocks):
        v = re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", block, re.S | re.M)
        if not v:
            raise ValueError("Missing valuation")
        for loc, p in VAL.findall(v[1]):
            out[(i, int(loc))] = int(p)
    return out


def make_outcomes(text, target=None):
    """Refine only the proven binary-branch shape using existing v46/v48 tools.
    Status is a separate observation; term acquisition still models receipt,
    including rejected messages, not trusted/accepted message contents.
    """
    if duplicate_edges(text):
        raise ValueError("Duplicate native transition keys: unsafe model")
    if target is not None:
        text, target = constrain_stale(text, target)
    refined, branch = lift(text)
    model, metadata, obs = augment(refined, branch, include_ages=True)
    props = valuations(model)
    by_label = {
        int(l): {
            "run": run,
            "session": int(sid),
            "step": int(step),
            "sender": a,
            "receiver": b,
        }
        for l, run, sid, step, a, b, phase in EVENT.findall(text)
        if phase == "deliver"
    }
    outcomes = []
    for lab, row in branch["branches"].items():
        c = row["monitor_component"]
        orig = int(lab)
        outcomes.append(
            {
                **by_label[orig],
                **row,
                "original_label": orig,
                "pending_atom": "p" + str(props[(c, 0)]),
                "accepted_atom": "p" + str(props[(c, 1)]),
                "rejected_atom": "p" + str(props[(c, 2)]),
            }
        )
    chosen = None
    if target:
        selected = [
            x for x in outcomes if x["original_label"] == target["original_label"]
        ]
        if len(selected) != 1:
            raise ValueError("Missing target outcome monitor")
        chosen = {**target, **selected[0]}
    audit = audit_observers(model, metadata, obs, branch, outcomes)
    metadata["delivery_outcomes"] = outcomes
    metadata["observation_audit"] = audit
    return (
        text,
        model,
        metadata,
        obs,
        {"outcomes": outcomes, "scenario_target": chosen, "observation_audit": audit},
    )


def audit_observers(model, metadata, obs, branch, outcomes):
    """Structural ownership and event/branch checks; not a full epistemic adequacy proof."""
    _, blocks, _ = parse_nta(model)
    if duplicate_edges(model):
        raise ValueError("Duplicate native transition keys in lifted model")
    owners = {int(x["monitor_component"]): x["owner"] for x in metadata["events"]}
    owners.update({int(x["monitor_component"]): x["receiver"] for x in outcomes})
    for x in metadata["events"]:
        i = x["monitor_component"]
        expected = {(a, b, l) for l in x["labels"] for a, b in [(0, 1), (1, 1)]}
        if {(e.src, e.dst, e.label) for e in blocks[i][1]} != expected:
            raise ValueError("Event monitor mismatch")
        if any(
            any(
                s.strip() and not s.strip().startswith("reset ")
                for s in e.body.splitlines()
            )
            for e in blocks[i][1]
        ):
            raise ValueError("Event monitor has a blocking guard")
    for x in outcomes:
        i = x["monitor_component"]
        edges = blocks[i][1]
        if {(e.src, e.dst, e.label) for e in edges} != {
            (0, 1, x["good_label"]),
            (0, 2, x["fail_label"]),
        } or any(e.body.strip() for e in edges):
            raise ValueError(
                "Outcome monitor is not the expected passive one-shot observer"
            )
    headers = {
        int(n) - 1: a
        for n, a in re.findall(r"(?m)^# Automaton #(\d+)[^\n]*?K\(([A-Z]),", model)
    }
    owners.update(headers)
    for mode in ("message", "role_flags", "role_ages", "role_status"):
        amap = {}
        for line in obs[mode].splitlines():
            if not re.match(r"^[A-Z]:", line):
                continue
            agent, body = line.split(":", 1)
            comps, _, ages = body.partition("| ages")
            values = {int(x) for x in comps.split()}
            if any(not 0 <= i < len(blocks) or owners.get(i) != agent for i in values):
                raise ValueError(f"Foreign or unowned component in {agent}/{mode}")
            expected = {i for i, a in headers.items() if a == agent}
            if mode != "message":
                expected |= {
                    x["monitor_component"]
                    for x in metadata["events"]
                    if x["owner"] == agent
                }
            if mode == "role_status":
                expected |= {
                    x["monitor_component"] for x in outcomes if x["receiver"] == agent
                }
            if values != expected:
                raise ValueError(f"Missing or extra component in {agent}/{mode}")
            if mode == "role_ages" and set(ages.split()) != {
                f"{x['monitor_component']}@{x['age_clock']}"
                for x in metadata["events"]
                if x["owner"] == agent
            }:
                raise ValueError("Event age ownership mismatch")
            amap[agent] = len(values)
        if not {"A", "B"} <= amap.keys():
            raise ValueError("Missing agent")
    return {
        "checked": True,
        "owned_components": len(owners),
        "event_monitors": len(metadata["events"]),
        "outcome_monitors": len(outcomes),
        "scope": "Ownership and passive-monitor structure verified; not full protocol local-state or perfect-recall adequacy.",
    }
