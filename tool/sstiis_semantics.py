"""Executable SSTIIS input contract (split-step SSTIS NTA + TIIS BMC).

SSTIIS here denotes *the declared composition* of split-step SEND/in-transit/
DELIVER transitions with TIIS interleaved global-action semantics. It is not a
new independently proved equivalence theorem or a second dedicated translator.
This validator rejects a source model without the required phase structure.
"""

from __future__ import annotations
import re
from pathlib import Path

STEP = re.compile(
    r"(?m)^#\s+\d+\s+->\s+.*?\bstep=(\d+),.*?\bPHASE=(send|deliver)", re.I
)
# The actual generator uses comments '#     7 -> r1:sid=1,step=1,...'.
TAG = re.compile(
    r"(?m)^#\s+(\d+)\s+->\s+(r\d+):sid=(\d+),step=(\d+),.*?PHASE=(send|deliver)\s*$",
    re.I,
)
TRANS = re.compile(
    r"(?m)^transition\s+(\d+)\s+(\d+)\s+(\d+)\s*\n(.*?)^end\s*$", re.S | re.M
)


def verify_split_interleaved(nta: Path | str) -> dict:
    text = nta.read_text(encoding="utf-8") if isinstance(nta, Path) else nta
    if "\x00" in text or len(text) > 12000000:
        raise ValueError("Unsafe NTA text")
    sections = re.split(r"(?m)^automaton(?:\s*#.*)?\s*$", text)
    if len(sections) < 2:
        raise ValueError("SSTIIS requires execution automata")
    starts = list(
        re.finditer(
            r"(?m)^# Automaton #(\d+) .*(?:automat wykonaniowy|execution automaton)",
            text,
        )
    )
    if not starts:
        raise ValueError("No split-step execution automata")
    phase_count = 0
    send_labels = set()
    deliver_labels = set()
    pairs = []
    for head in starts:
        start = head.start()
        # The next automaton header is the end of the current logical segment.
        nexthead = re.search(r"(?m)^# Automaton #\d+", text[head.end() :])
        end = head.end() + nexthead.start() if nexthead else len(text)
        fragment = text[start:end]
        tags = {}
        for label, run, sid, step, phase in TAG.findall(fragment):
            tag = (run, sid, step)
            tags.setdefault(tag, {})[phase] = int(label)
        if not tags:
            raise ValueError(
                "Split-step execution automaton missing SEND/DELIVER metadata"
            )
        transitions = {}
        for source, target, label, body in TRANS.findall(fragment):
            transitions.setdefault(int(label), []).append(
                (int(source), int(target), body)
            )
        for tag, labels in tags.items():
            if set(labels) != {"send", "deliver"}:
                raise ValueError(f"Incomplete SEND/DELIVER pair for {tag}")
            send = labels["send"]
            delivery = labels["deliver"]
            if send == delivery:
                raise ValueError("SEND and DELIVER use the same action label")
            se = transitions.get(send, [])
            de = transitions.get(delivery, [])
            if not se or not de:
                raise ValueError(f"Missing executable SEND/DELIVER edge {tag}")
            if not any("reset x" in edge[2] for edge in se):
                raise ValueError(f"Missing SEND delay-clock reset {tag}")
            # The transition out of in-transit has an explicit nonnegative
            # delay guard, allowing time to elapse before delivery.
            if not any(
                (edge[0] == sedge[1] and re.search(r"\bx\d+\s*>=\s*\d+", edge[2]))
                for sedge in se
                for edge in de
            ):
                raise ValueError(f"Broken in-transit delivery edge {tag}")
            send_labels.add(send)
            deliver_labels.add(delivery)
            phase_count += 1
            pairs.append(
                {
                    "run": tag[0],
                    "session": tag[1],
                    "step": tag[2],
                    "send_label": send,
                    "deliver_label": delivery,
                }
            )
    if send_labels & deliver_labels:
        raise ValueError("SEND/DELIVER labels are not disjoint")
    # TIIS enforces one global discrete action at a time (participants sharing
    # its label synchronize, all other automata stutter). The model includes
    # split edges explicitly, hence split phases are interleaved, not atomic.
    return {
        "verified": True,
        "semantics": "SSTIIS split-step NTA / native TIIS global-action interleaving",
        "phase_pairs": phase_count,
        "send_labels": len(send_labels),
        "deliver_labels": len(deliver_labels),
        "participating_execution_automata": len(starts),
        "pairs": pairs,
    }
