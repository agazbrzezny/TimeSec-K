#!/usr/bin/env python3
"""SSTIS v46: guarded GOOD/FAIL label refinement + receiving-agent status monitors.

Input: exported real-delay SP2SP-style NTA with unambiguous guarded binary
    GOOD/FAIL splits sharing a delivery label, and explicit PHASE=deliver
    metadata containing receiver A/B/...
Output: synchronized NTA using two globally fresh labels per split, status
    monitor per split, and a backward map pi(new_label)=old_label.

Raises on unsupported/ambiguous shapes. No silent guessing of receiver.
This is a *model refinement* step, not yet a complete epistemic observation
semantics nor a theorem for arbitrary input protocols.
"""

from __future__ import annotations
import argparse, collections, json, re
from dataclasses import dataclass
from pathlib import Path

BLOCK = re.compile(
    r"(?m)^automaton(?:\s+#\d+)?\s*\n.*?^end\s+#automaton\s+\d+\s*$", re.S | re.M
)
TRANS = re.compile(
    r"(?m)^transition\s+(\d+)\s+(\d+)\s+(\d+)\s*\n(.*?)^end\s*$", re.S | re.M
)
COND = re.compile(r"^\s*(x\d+)\s*(<=|>=|<|>)\s*(\d+)\s*$")
DELIVER = re.compile(
    r"(?m)^#\s+(\d+)\s+->\s+[^\n]*?,([A-Z])->([A-Z]),[^\n]*?PHASE=deliver\s*$"
)
KNOW = re.compile(r"Automaton\s+#\d+.*?K\(([A-Z]),")
VAL = re.compile(r"(?m)^\s*(\d+)\s+(\d+)\s*$")


@dataclass(frozen=True)
class Edge:
    src: int
    dst: int
    label: int
    body: str


def parse_nta(text):
    matches = list(BLOCK.finditer(text))
    if not matches:
        raise ValueError("No complete automaton blocks")
    if any(
        text[matches[i].end() : matches[i + 1].start()].strip()
        and not text[matches[i].end() : matches[i + 1].start()].strip().startswith("#")
        for i in range(len(matches) - 1)
    ):
        raise ValueError("Unrecognized content between automata")
    head = text[: matches[0].start()]
    blocks = []
    tail = text[matches[-1].end() :]
    for m in matches:
        block = m.group(0)
        edges = [Edge(int(a), int(b), int(c), d) for a, b, c, d in TRANS.findall(block)]
        blocks.append((block, edges))
    if "end #network" not in tail:
        raise ValueError("Missing end #network")
    return head, blocks, tail


def compatible_guards(left: Edge, right: Edge):
    a = [s.strip() for s in left.body.splitlines() if s.strip()]
    b = [s.strip() for s in right.body.splitlines() if s.strip()]
    for i, x in enumerate(a):
        m = COND.fullmatch(x)
        if not m or m.group(2) not in ("<", "<="):
            continue
        complement = ">=" if m.group(2) == "<" else ">"
        remove = a[:i] + a[i + 1 :]
        for j, y in enumerate(b):
            n = COND.fullmatch(y)
            if (
                n
                and (m.group(1), complement, m.group(3))
                == (n.group(1), n.group(2), n.group(3))
                and remove == b[:j] + b[j + 1 :]
            ):
                return {
                    "clock": m.group(1),
                    "good_operator": m.group(2),
                    "threshold": int(m.group(3)),
                    "bad_operator": complement,
                }
    return None


def lift(text):
    head, blocks, tail = parse_nta(text)
    # scan comments inside header, plus the comments directly preceding subsequent blocks
    meta = {int(l): {"sender": s, "receiver": r} for l, s, r in DELIVER.findall(text)}
    all_edges = [e for _, es in blocks for e in es]
    max_label = max(e.label for e in all_edges)
    branch = {}
    keys = collections.defaultdict(list)
    for c, (_, edges) in enumerate(blocks):
        for e in edges:
            keys[(c, e.src, e.label)].append(e)
    for (c, s, l), edges in keys.items():
        if len(edges) == 1:
            continue
        if len(edges) != 2 or l not in meta:
            raise ValueError(
                f"Unsupported duplicate source/label c={c} src={s} label={l}"
            )
        pairs = []
        for x, y in ((edges[0], edges[1]), (edges[1], edges[0])):
            guard = compatible_guards(x, y)
            if guard:
                pairs.append((x, y, guard))
        if len(pairs) != 1:
            raise ValueError(f"Cannot distinguish GOOD/FAIL c={c} src={s} label={l}")
        if l in branch:
            raise ValueError(
                f"Delivery label {l} belongs to multiple execution branches"
            )
        good, bad, g = pairs[0]
        branch[l] = {
            "exec_idx": c,
            "src": s,
            "good": good,
            "fail": bad,
            "guard": g,
            "receiver": meta[l]["receiver"],
            "sender": meta[l]["sender"],
        }
    if not branch:
        raise ValueError("No guarded GOOD/FAIL branches found")
    # exactly one branching source automaton for each label
    for label, b in branch.items():
        for e in blocks[b["exec_idx"]][1]:
            if e.label == label and e not in (b["good"], b["fail"]):
                raise ValueError(
                    f"Label {label} appears elsewhere in branching automaton"
                )
    # A one-shot monitor must not block a second occurrence of the same
    # branch label. Restrict to acyclic execution models at the split points.
    # For a path from either target back to the source, a later occurrence
    # could be possible and the simple monitor would not be conservative.
    for label, b in branch.items():
        graph = collections.defaultdict(list)
        for e in blocks[b["exec_idx"]][1]:
            graph[e.src].append(e.dst)
        for target in (b["good"].dst, b["fail"].dst):
            seen = set()
            todo = [target]
            while todo:
                node = todo.pop()
                if node == b["src"]:
                    raise ValueError(
                        f"Potential repeated delivery label {label}: execution automaton contains a return path"
                    )
                if node not in seen:
                    seen.add(node)
                    todo.extend(graph[node])
    # Assign action labels fresh to prevent GOOD/FAIL from synchronizing under one label.
    for label, b in sorted(branch.items()):
        max_label += 1
        b["new_good"] = max_label
        max_label += 1
        b["new_fail"] = max_label

    def transform_block(block, c):
        def transform(m):
            s, t, l = int(m.group(1)), int(m.group(2)), int(m.group(3))
            body = m.group(4)
            if l not in branch:
                return m.group(0)
            b = branch[l]

            def make(n):
                return f"transition {s} {t} {n}\n{body}end"

            if c == b["exec_idx"]:
                e = Edge(s, t, l, body)
                if e == b["good"]:
                    return make(b["new_good"])
                if e == b["fail"]:
                    return make(b["new_fail"])
                raise ValueError("Unexpected branching transition")
            return make(b["new_good"]) + "\n\n" + make(b["new_fail"])

        return TRANS.sub(transform, block)

    # Retain source comments for auditing, add a precise new status monitor component.
    new_blocks = [transform_block(block, i) for i, (block, _) in enumerate(blocks)]
    num_before = len(new_blocks)
    vals = [int(v) for _, v in VAL.findall(text)]
    max_val = max(vals, default=-1)
    mon = {}
    for label, b in sorted(branch.items()):
        c = num_before + len(mon)
        v0 = max_val + 1
        max_val += 3
        mon[label] = c
        description = f'SSTIS_RECEIVER_STATUS receiver={b["receiver"]} original_label={label} GOOD={b["new_good"]} FAIL={b["new_fail"]}'
        new_blocks.append(
            "\n".join(
                [
                    f"# Automaton #{c+1} — {description}",
                    f"automaton #{c+1}",
                    "location 0",
                    "end",
                    "",
                    "location 1",
                    "end",
                    "",
                    "location 2",
                    "end",
                    "",
                    f'transition 0 1 {b["new_good"]}',
                    "end",
                    "",
                    f'transition 0 2 {b["new_fail"]}',
                    "end",
                    "",
                    "valuation",
                    f"0 {v0}",
                    f"1 {v0+1}",
                    f"2 {v0+2}",
                    "end",
                    "",
                    f"end #automaton {c+1}",
                ]
            )
        )
    # Explicit component map: the K(A,message) automata are preserved, as are status monitors for their receiver.
    agents = collections.defaultdict(list)
    # comment owner stored in text preceding each block; nearest Automaton header
    matches = list(BLOCK.finditer(text))
    for c, m in enumerate(matches):
        pre = text[matches[c - 1].end() : m.start()] if c else text[: m.start()]
        found = KNOW.search(pre)
        if found:
            agents[found.group(1)].append(c)
    for label, b in branch.items():
        agents[b["receiver"]].append(mon[label])
    # Preserve all original comments and provenance between automata.
    result = head
    for c in range(num_before):
        result += new_blocks[c]
        result += (
            text[matches[c].end() : matches[c + 1].start()]
            if c + 1 < num_before
            else "\n\n"
        )
    result += "\n\n".join(new_blocks[num_before:]) + "\n\n" + tail
    metadata = {
        "original_automata": num_before,
        "lifted_automata": len(new_blocks),
        "original_clocks": int(re.search(r"(?m)^clocks\s+(\d+)", head).group(1)),
        "branches": {
            str(label): {
                "source_component": b["exec_idx"],
                "source_location": b["src"],
                "receiver": b["receiver"],
                "sender": b["sender"],
                "good_label": b["new_good"],
                "fail_label": b["new_fail"],
                "monitor_component": mon[label],
                "guard": b["guard"],
            }
            for label, b in sorted(branch.items())
        },
        "agents": dict(sorted(agents.items())),
        "caution": "The observer includes message acquisition and status of the local freshness check, not full agent execution semantics. Project GOOD/FAIL new labels back to original delivery labels to compare operational traces.",
    }
    return result, metadata


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--map", type=Path, required=True)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    converted, metadata = lift(args.model.read_text(encoding="utf-8"))
    for p in (args.out, args.map, args.json):
        p.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(converted, encoding="utf-8")
    args.map.write_text(
        "# SSTIS v46 derived observations: message state + receiver local GOOD/FAIL result. Not complete agent state.\n"
        + "".join(
            f"{a}: " + " ".join(map(str, indices)) + "\n"
            for a, indices in metadata["agents"].items()
        ),
        encoding="utf-8",
    )
    args.json.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"LIFTED {metadata['original_automata']} -> {metadata['lifted_automata']} automata, {len(metadata['branches'])} guarded splits"
    )
    for l, b in metadata["branches"].items():
        print(
            f'  old label {l} -> GOOD {b["good_label"]}, FAIL {b["fail_label"]}, receiver {b["receiver"]}'
        )


if __name__ == "__main__":
    main()
