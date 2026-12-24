#!/usr/bin/env python3
"""Strict export-level control: change one explicit freshness threshold pair.
NOT a regeneration from Alice--Bob/ProToc. Refuses any unexpected occurrence count.
"""

import argparse, re
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("source", type=Path)
p.add_argument("--out", type=Path, required=True)
p.add_argument("--clock", default="x2")
p.add_argument("--old", type=int, default=7)
p.add_argument("--new", type=int, default=9)
a = p.parse_args()
if a.old < 0 or a.new < 0 or a.old == a.new:
    raise SystemExit("Invalid control thresholds")
s = a.source.read_text()
for op in ("<=", ">"):
    before = rf"(?m)^{re.escape(a.clock)}\s*{re.escape(op)}\s*{a.old}\s*$"
    m = list(re.finditer(before, s))
    if len(m) != 1:
        raise SystemExit(
            f"Expected exactly one guard {a.clock} {op} {a.old}, found {len(m)}"
        )
    s = re.sub(before, f"{a.clock} {op} {a.new}", s, count=1)
a.out.parent.mkdir(parents=True, exist_ok=True)
a.out.write_text(s)
print("Controlled export-only freshness change:", a.clock, a.old, "->", a.new)
