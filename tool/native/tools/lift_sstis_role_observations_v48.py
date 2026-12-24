#!/usr/bin/env python3
"""SSTIS v48: passive, one-shot, agent-local SEND/DELIVER event monitors.

Input: v46 acceptance-refined NTA plus its JSON branch metadata. No role automaton
is assigned wholesale to an agent: an execution automaton represents a *session*
containing both parties. Instead, role-labelled events (from source comments)
are recorded by fresh passive two-state monitors, and optionally event-age clocks.

Assumptions checked at export: the session automata are acyclic, each observed
logical event has a unique source and may occur at most once, the incoming
session/actor annotations are available, and GOOD/FAIL variants for a single
receipt are grouped into one event marker. The status-monitor policy remains
an explicit choice. This is NOT a proof of full epistemic adequacy to the
original protocol source or a general solution to perfect recall.
"""

from __future__ import annotations
import argparse, collections, json, re
from pathlib import Path
from lift_sstis_acceptance import parse_nta

EVENT = re.compile(
    r"(?m)^#\s+(\d+)\s+->\s+(r\d+):sid=(\d+),step=(\d+),([A-Z])->([A-Z]),[^\n]*PHASE=(send|deliver)\s*$"
)
RUN = re.compile(
    r"(?m)^# Automaton #(\d+)\s+[^\n]*(?:automat wykonaniowy dla|execution automaton for) (r\d+)\s*$"
)
VAL = re.compile(r"(?m)^\s*(\d+)\s+(\d+)\s*$")


def is_dag(edges):
    graph = collections.defaultdict(list)
    for e in edges:
        graph[e.src].append(e.dst)
    color = {}

    def walk(u):
        if color.get(u, 0) == 1:
            raise ValueError(
                "Cyclic session automaton; one-shot local event history not certified"
            )
        if color.get(u, 0) == 2:
            return
        color[u] = 1
        for v in graph[u]:
            walk(v)
        color[u] = 2

    for v in set(graph) | {e.dst for e in edges}:
        walk(v)


def augment(text: str, branch: dict, include_ages: bool = True):
    head, blocks, tail = parse_nta(text)
    if not re.search(r"(?m)^clocks\s+\d+\s*$", head):
        raise ValueError("Missing clocks line")
    original_clocks = int(re.search(r"(?m)^clocks\s+(\d+)", head).group(1))
    run_to_comp = {run: int(number) - 1 for number, run in RUN.findall(text)}
    if not run_to_comp:
        raise ValueError("Missing execution session annotations")
    if len(run_to_comp) != len(set(run_to_comp.values())):
        raise ValueError("Repeated execution component")
    for run, comp in run_to_comp.items():
        if comp < 0 or comp >= len(blocks):
            raise ValueError(f"Bad execution component for {run}")
        is_dag(blocks[comp][1])
    split = {int(k): v for k, v in branch["branches"].items()}
    event_rows = []
    seen = set()
    owned = collections.defaultdict(list)
    for old_label, run, sid, step, sender, receiver, phase in EVENT.findall(text):
        key = (run, int(step), phase)
        if key in seen:
            raise ValueError(f"Duplicate event annotation {key}")
        seen.add(key)
        if run not in run_to_comp:
            raise ValueError(f"No execution automaton for {run}")
        original = int(old_label)
        labels = (
            tuple(
                sorted([split[original]["good_label"], split[original]["fail_label"]])
            )
            if original in split
            else (original,)
        )
        exec_c = run_to_comp[run]
        source_set = {e.src for e in blocks[exec_c][1] if e.label in labels}
        label_set = {e.label for e in blocks[exec_c][1] if e.label in labels}
        if label_set != set(labels) or len(source_set) != 1:
            raise ValueError(
                f"Event {key} not a single-source one-shot event in execution component"
            )
        owner = sender if phase == "send" else receiver
        event_rows.append(
            {
                "run": run,
                "sid": int(sid),
                "step": int(step),
                "phase": phase,
                "sender": sender,
                "receiver": receiver,
                "owner": owner,
                "source_label": original,
                "labels": list(labels),
                "execution_component": exec_c,
            }
        )
    if not event_rows:
        raise ValueError("No local event metadata")
    # Fail-closed: every execution action must have an owned send/deliver
    # annotation. Otherwise a hidden locally visible step would vanish from
    # the generated observation, making spurious knowledge claims possible.
    for run, comp in run_to_comp.items():
        annotated = {
            label for e in event_rows if e["run"] == run for label in e["labels"]
        }
        actual = {edge.label for edge in blocks[comp][1]}
        if actual != annotated:
            raise ValueError(
                f"Incomplete local event metadata for {run}: missing {sorted(actual-annotated)}, extra {sorted(annotated-actual)}"
            )
    all_defined = {e.label for _, es in blocks for e in es}
    for e in event_rows:
        if any(l not in all_defined for l in e["labels"]):
            raise ValueError("Orphaned observation label")
    existing_indices = collections.defaultdict(list)
    for a, cs in branch["agents"].items():
        existing_indices[a] = list(cs)
    # Append passive monitors. They listen to existing actions, never change
    # their labels/guards; adding reset on a *fresh* clock cannot block events.
    maxval = max((int(v) for _, v in VAL.findall(text)), default=-1)
    new_blocks = []
    for index, e in enumerate(event_rows):
        component = len(blocks) + index
        clock = original_clocks + index if include_ages else None
        e["monitor_component"] = component
        e["age_clock"] = clock
        owned[e["owner"]].append(e)
        lines = [
            f'# Automaton #{component+1} — SSTIS_ROLE_OBSERVER owner={e["owner"]} run={e["run"]} step={e["step"]} phase={e["phase"]} original={e["source_label"]}',
            f"automaton #{component+1}",
            "location 0",
            "end",
            "",
            "location 1",
            "end",
            "",
        ]
        for lab in e["labels"]:
            for src, dst in ((0, 1), (1, 1)):
                lines.append(f"transition {src} {dst} {lab}")
                if clock is not None:
                    lines.append(f"reset x{clock}")
                lines.extend(["end", ""])
        maxval += 1
        v0 = maxval
        maxval += 1
        v1 = maxval
        lines.extend(
            [
                "valuation",
                f"0 {v0}",
                f"1 {v1}",
                "end",
                "",
                f"end #automaton {component+1}",
            ]
        )
        new_blocks.append("\n".join(lines))
    # Keep all original blocks byte-identical; do not alter the source network.
    before = text[: text.rfind("end #network")]
    after = text[text.rfind("end #network") :]
    if include_ages:
        before = re.sub(
            r"(?m)^clocks\s+\d+\s*$",
            f"clocks {original_clocks+len(event_rows)}",
            before,
            count=1,
        )
    lifted = before.rstrip() + "\n\n" + "\n\n".join(new_blocks) + "\n\n" + after
    # Four explicit policies: (1) receipt/message state only; (2) messages
    # and role-event occurrence; (3) add local acceptance; (4) add event ages.
    maps = {}
    agents = sorted(existing_indices)
    for mode in ("message", "role_flags", "role_ages", "role_status", "role_timed"):
        lines = [
            f"# v48 {mode}: A/B/I owner events from SEND/DELIVER annotations; event monitors never observe the other party's actions."
        ]
        for agent in agents:
            base = list(existing_indices[agent])
            status = {
                int(b["monitor_component"])
                for b in split.values()
                if b["receiver"] == agent
            }
            if mode == "message":
                base = [c for c in base if c not in status]
            if mode in ("role_flags", "role_ages"):
                base = [c for c in base if c not in status]
            if mode != "message":
                base += [e["monitor_component"] for e in owned[agent]]
            unique = sorted(set(base))
            # Syntax extension: `| ages monitor@clock ...` (only for role_timed)
            annotation = (
                (
                    " | ages "
                    + " ".join(
                        f'{e["monitor_component"]}@{e["age_clock"]}'
                        for e in owned[agent]
                    )
                )
                if mode in ("role_ages", "role_timed") and include_ages and owned[agent]
                else ""
            )
            lines.append(agent + ": " + " ".join(map(str, unique)) + annotation)
        maps[mode] = "\n".join(lines) + "\n"
    # Optional SP2SP-specific minimal certificate candidates. These are not
    # generic role profiles: the paper's guarded decision is r1 step 2 and
    # its freshness clock is reset by r1 step 1 SEND.
    send = [
        e
        for e in event_rows
        if (e["run"], e["step"], e["phase"], e["owner"]) == ("r1", 1, "send", "A")
    ]
    recv = [
        e
        for e in event_rows
        if (e["run"], e["step"], e["phase"], e["owner"]) == ("r1", 2, "deliver", "A")
    ]
    if len(send) == len(recv) == 1 and include_ages:
        es, er = send[0], recv[0]
        ms, mr = es["monitor_component"], er["monitor_component"]
        xs, xr = es["age_clock"], er["age_clock"]
        hdr = "# v48 SP2SP-specific first-session minimal observer controls, not an agent-complete profile.\n"
        maps["minimal_flags"] = hdr + f"A: {ms} {mr}\n"
        maps["minimal_pair"] = hdr + f"A: {ms} {mr} | ages {ms}@{xs} {mr}@{xr}\n"
        maps["minimal_send_age"] = hdr + f"A: {ms} {mr} | ages {ms}@{xs}\n"
        maps["minimal_receipt_age"] = hdr + f"A: {ms} {mr} | ages {mr}@{xr}\n"
    metadata = {
        "input_components": len(blocks),
        "output_components": len(blocks) + len(event_rows),
        "original_clocks": original_clocks,
        "output_clocks": (
            original_clocks + len(event_rows) if include_ages else original_clocks
        ),
        "events": event_rows,
        "owners": {a: [x["monitor_component"] for x in ev] for a, ev in owned.items()},
        "profiles": list(maps),
        "status_components": {
            a: sorted(
                int(b["monitor_component"])
                for b in split.values()
                if b["receiver"] == a
            )
            for a in agents
        },
        "scope": "One-shot event occurrences and relative event ages; does not derive the complete protocol participant local state, nor permit stuttering-based perfect recall for repeated events.",
    }
    return lifted, metadata, maps


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("nta", type=Path)
    ap.add_argument("branches", type=Path)
    ap.add_argument("--out-prefix", type=Path, required=True)
    args = ap.parse_args()
    lifted, meta, maps = augment(
        args.nta.read_text(), json.loads(args.branches.read_text())
    )
    prefix = args.out_prefix
    prefix.parent.mkdir(parents=True, exist_ok=True)
    prefix.with_suffix(".nta").write_text(lifted)
    prefix.with_suffix(".json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n"
    )
    for key, data in maps.items():
        prefix.with_name(prefix.name + "_" + key).with_suffix(".obs").write_text(data)
    print(
        "PASS v48",
        meta["input_components"],
        "->",
        meta["output_components"],
        "components;",
        meta["original_clocks"],
        "->",
        meta["output_clocks"],
        "clocks;",
        len(meta["events"]),
        "one-shot local events",
    )


if __name__ == "__main__":
    main()
