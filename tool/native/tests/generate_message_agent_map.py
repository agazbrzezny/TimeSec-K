#!/usr/bin/env python3
"""Generate a conservative observation map from K(A,message) automata.
No protocol-role execution automata are assigned automatically. This is only
an operational message-acquisition-state projection, not a full agent view.
"""

from __future__ import annotations
import argparse, re
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("model")
p.add_argument("--out", required=True)
a = p.parse_args()
content = Path(a.model).read_text(encoding="utf8")
# Observe the same parser order that the C++ model reader uses, not the labels
# printed in comments (which can be shifted by .nta -> .tis environment).
# Easier and safer for generator exports: locate actual automaton start lines;
# last preceding comment must identify the knowledge automaton.
lines = content.splitlines()
current = []
agents = {}
ordinal = 0
for line in lines:
    s = line.strip()
    if s.startswith("#"):
        current.append(s)
        if len(current) > 100:
            current = current[-100:]
        continue
    if re.fullmatch(r"automaton(?:\s+#\d+)?", s):
        owner = None
        for comment in reversed(current):
            m = re.search(r"Automaton\s+#\d+.*?K\(([A-Z]),", comment)
            if m:
                owner = m.group(1)
                break
            if re.search(r"Automaton\s+#\d+", comment):
                break
        if owner:
            agents.setdefault(owner, []).append(ordinal)
        ordinal += 1
        current = []
    elif s and not s.startswith("network"):
        current = []
if not agents:
    raise SystemExit("No K(A,message) automata found; refusing to infer agents")
out = Path(a.out)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(
    "# Machine-generated MESSAGE-STATE-ONLY observer; role/local clocks omitted.\n"
    + "".join(
        f"{id}: " + " ".join(map(str, idx)) + "\n" for id, idx in sorted(agents.items())
    )
)
print(
    f"{ordinal} components; observers: "
    + ", ".join(f"{key}={len(val)}" for key, val in sorted(agents.items()))
)
