"""Independent certificate for the finite Alice--Bob reference import.

This module deliberately does not use the inherited AB parser, substitution
regexes, generation inference or converter renderer.  A strict recursive
term grammar and a structural session substitution define the reference
semantics. The emitted text AND the downstream parsed rows must agree.
No claim is made for legacy/replacement interpretations or arbitrary DY runs.
"""

from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path

VERSION = "kp-reference-normalization-v1"
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
ATOM = re.compile(r"(" + NAME + r")(?:#([1-9][0-9]*))?(-?)\Z")
TOKEN = re.compile(r"\s*(" + NAME + r"(?:#[0-9]+)?-?|[{},<>|])")
STEP = re.compile(r"(?:(\d+)\s*[:.)]\s*)?([ABS])\s*->\s*([ABS])\s*:\s*(.+)\Z")
SKELETON = re.compile(r"([ABS]),([ABS]);L:(.+);D=(\d+);G=-;\Z")
ROW = re.compile(
    r"sid=(\d+);step=(\d+);([ABS])->([ABS]);D=(\d+);kind=honest;tc=([^;]+);G=([^;]+);L:(.+);\Z"
)
AGE = re.compile(r"c\s*-\s*c\[([^\]]+)\]\s*<=\s*(\d+)\Z")


def require(condition, reason):
    if not condition:
        raise ValueError("Source normalization: " + reason)


def strict_json(raw):
    def unique(pairs):
        d = {}
        for k, v in pairs:
            require(k not in d, "duplicate JSON member: " + k)
            d[k] = v
        return d

    try:
        return json.loads(
            raw,
            object_pairs_hook=unique,
            parse_constant=lambda v: require(False, "non-finite JSON value: " + v),
        )
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Source normalization: invalid JSON") from exc


def atom(name, sessions):
    m = ATOM.fullmatch(name)
    require(m is not None, "invalid atomic name: " + name)
    base, sid, direction = m.groups()
    require(
        sid is None or int(sid) <= sessions,
        "session index outside selected sessions: " + name,
    )
    return base, sid, direction


# AST: ('a', name), ('c', tuple(parts)), ('e', key-name, payload).
# The private-direction suffix belongs to the atomic name, not a constructor.
def parse_message(text, sessions, *, internal=False):
    text = text.strip()
    if not internal and text.endswith("."):
        text = text[:-1].rstrip()
    ts = []
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        require(m is not None, "invalid message token at offset " + str(pos))
        ts.append(m[1])
        pos = m.end()
    require(bool(ts), "empty message")
    i = 0

    def peek():
        return ts[i] if i < len(ts) else None

    def pop(expected=None):
        nonlocal i
        t = peek()
        require(
            t is not None and (expected is None or t == expected),
            "expected " + str(expected or "term"),
        )
        i += 1
        return t

    def key():
        t = pop()
        atom(t, sessions)
        return t

    def term(depth):
        require(depth <= 12, "message nesting limit")
        t = peek()
        if t == "{" and not internal:
            pop("{")
            p = sequence("}", depth + 1)
            pop("}")
            return ("e", key(), p)
        if t == "<":
            pop("<")
            k = key()
            pop(",")
            p = sequence(">", depth + 1, pipe_only=True)
            pop(">")
            return ("e", k, p)
        return ("a", key())

    def sequence(stop, depth, pipe_only=False):
        parts = [term(depth)]
        while peek() in (("|",) if internal or pipe_only else ("|", ",")):
            pop()
            parts.append(term(depth))
        require(peek() == stop, "trailing or malformed message syntax")
        return parts[0] if len(parts) == 1 else ("c", tuple(parts))

    return sequence(None, 0)


def names(t):
    if t[0] == "a":
        return (t[1],)
    if t[0] == "e":
        return (t[1],) + names(t[2])
    return tuple(n for p in t[1] for n in names(p))


def keys(t):
    if t[0] == "a":
        return ()
    if t[0] == "e":
        return (t[1],) + keys(t[2])
    return tuple(k for p in t[1] for k in keys(p))


def render(t):
    if t[0] == "a":
        return t[1]
    if t[0] == "e":
        return "<" + t[1] + "," + render(t[2]) + ">"
    return "|".join(render(p) for p in t[1])


def instantiate(t, sid, variables, sessions):
    def replace(name):
        base, idx, direction = atom(name, sessions)
        return f"{base}#{sid}{direction}" if idx is None and base in variables else name

    if t[0] == "a":
        return ("a", replace(t[1]))
    if t[0] == "e":
        return ("e", replace(t[1]), instantiate(t[2], sid, variables, sessions))
    return ("c", tuple(instantiate(p, sid, variables, sessions) for p in t[1]))


def reference(
    ab, interpretations, settings, policy, *, max_sessions=3, max_session_steps=12
):
    """Define the accepted reference language without invoking the converter."""
    n = settings["sessions"]
    scenario = settings["scenario"]
    require(type(n) is int and 1 <= n <= max_sessions, "unsupported session count")
    obj = strict_json(interpretations)
    require(
        isinstance(obj, dict) and isinstance(obj.get("runs"), list),
        "expected runs array",
    )
    candidates = [
        r for r in obj["runs"] if isinstance(r, dict) and r.get("name") == scenario
    ]
    require(
        len(candidates) == 1 and candidates[0].get("overrides", []) == [],
        "only one selected, unmodified reference run is supported",
    )
    steps = []
    for no, raw in enumerate(ab.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", "//")):
            continue
        m = STEP.fullmatch(line)
        require(m is not None, f"invalid reference line {no}")
        i, a, b, text = m.groups()
        require(
            a != b and (i is None or i == str(len(steps) + 1)),
            f"invalid endpoints or noncanonical step number at line {no}",
        )
        steps.append((a, b, parse_message(text, n)))
    require(
        1 <= len(steps) and n * len(steps) <= max_session_steps,
        "invalid finite schedule size",
    )
    roles = {a for s in steps for a in s[:2]}
    agents = ["A", "B", "I"] + (["S"] if "S" in roles else [])
    require(
        {"A", "B"} <= roles and policy["agents"] == agents, "role inventory mismatch"
    )
    life = settings["lifetimes"]
    delays = settings["delays"]
    variables_list = [v for v in settings["session_vars"].split(";") if v]
    require(
        len(set(variables_list)) == len(variables_list), "duplicate session variable"
    )
    variables = set(variables_list) | set(life)
    require(
        not variables.intersection(agents),
        "agent identities cannot be session variables or timed terms",
    )
    # Delays are integer-valued per message step. No alias such as 01 for 1.
    require(
        all(
            k in {str(i) for i in range(1, len(steps) + 1)}
            and type(v) is int
            and 0 <= v <= 10000
            for k, v in delays.items()
        ),
        "invalid or noncanonical delay step",
    )
    require(
        all(
            re.fullmatch(NAME, k) and type(v) is int and 0 <= v <= 10000
            for k, v in life.items()
        ),
        "invalid lifetime declaration",
    )
    source_names = {a for _, _, t in steps for a in names(t)}
    unindexed = {atom(a, n)[0] for a in source_names if atom(a, n)[1] is None}
    require(
        variables <= unindexed,
        "session variables must occur unindexed in the reference template",
    )
    # Timed variables use the existing first-occurrence convention, explicitly
    # confirmed by policy. Reject unsupported suffix/grounded timed aliases.
    for a in source_names:
        base, idx, direction = atom(a, n)
        if base in life:
            require(
                idx is None and not direction,
                "timed template variable must be bare: " + a,
            )
    require(
        not set(life).intersection({k for _, _, t in steps for k in keys(t)}),
        "timed ticket cannot be used as an encryption key",
    )
    first = {
        v: next(i for i, (_, _, t) in enumerate(steps, 1) if v in names(t))
        for v in life
    }
    expected = []
    timed = {}
    extras = policy["extra_generation"]
    generated = set()
    initial = set(policy["public"]) | {
        x for inv in policy["initial"].values() for x in inv
    }
    for sid in range(1, n + 1):
        for step, (a, b, t) in enumerate(steps, 1):
            g = instantiate(t, sid, variables, n)
            slot = f"{sid}:{step}"
            gs = sorted(f"{v}#{sid}" for v in life if first[v] == step)
            if gs:
                timed[slot] = gs
            uses = sorted(
                (f"{v}#{sid}", life[v])
                for v in life
                if first[v] != step and f"{v}#{sid}" in names(g)
            )
            gen = gs + extras.get(slot, [])
            require(len(set(gen)) == len(gen), "duplicate generation at " + slot)
            require(
                set(gen) <= set(names(g)),
                "generated term absent from outgoing message at " + slot,
            )
            for x in gen:
                base, idx, direction = atom(x, n)
                require(
                    idx is None or int(idx) == sid,
                    "fresh term assigned to a different session: " + x,
                )
                require(
                    x not in initial and x not in generated,
                    "generation is not globally fresh: " + x,
                )
                generated.add(x)
            require(
                all(k in policy["inverses"] for k in keys(g)),
                "undeclared encryption key at " + slot,
            )
            expected.append(
                {
                    "session": sid,
                    "step": step,
                    "sender": a,
                    "receiver": b,
                    "term": g,
                    "delay": delays.get(str(step), 0),
                    "timed_generation": gs,
                    "uses": uses,
                    "extra_generation": sorted(extras.get(slot, [])),
                }
            )
    require(
        set(extras) <= {f"{r['session']}:{r['step']}" for r in expected},
        "unknown generation slot",
    )
    require(
        timed == {k: sorted(v) for k, v in policy["timed_generation"].items() if v},
        "explicit timed_generation does not match first occurrence",
    )
    return steps, expected


def term_from_downstream(t):
    # Independent parse above; only this adapter inspects the downstream AST.
    from protoc_to_nta_real_delay import Atom, Concat, Enc

    if isinstance(t, Atom):
        return ("a", t.name)
    if isinstance(t, Concat):
        return ("c", tuple(term_from_downstream(p) for p in t.parts))
    if isinstance(t, Enc) and isinstance(t.key, Atom):
        return ("e", t.key.name, term_from_downstream(t.payload))
    raise ValueError("Source normalization: unsupported downstream term")


def audit(folder, settings, policy):
    folder = Path(folder)
    ab = (folder / "protocol.ab").read_text()
    interp = (folder / "interpretations.json").read_text()
    raw_policy = strict_json((folder / "key_policy.json").read_text())
    require(isinstance(raw_policy, dict), "expected a key policy object")
    raw_policy.setdefault(
        "description", "User-declared initial key ownership and term generation."
    )
    # Compare canonical JSON rather than Python equality (True == 1).
    require(
        json.dumps(raw_policy, sort_keys=True, allow_nan=False)
        == json.dumps(policy, sort_keys=True, allow_nan=False),
        "raw and checked key policies disagree",
    )
    steps, expected = reference(ab, interp, settings, policy)
    n = settings["sessions"]
    scenario = settings["scenario"]
    source = folder / "source.protoc"
    # Exact schema for all nonblank lines; no silent ignoring of extra fields,
    # duplicate rows, comments in the execution section or unknown guards.
    lines = [x.strip() for x in source.read_text().splitlines() if x.strip()]
    header = [
        "u=3;",
        "p=4;",
        "s=5;",
        f"n={n};",
        f"# sessions k={n}, interpretations expanded into per-sid runs",
        "protocol;",
    ]
    require(lines[:6] == header, "header or session count mismatch")
    pos = 6
    for step, (a, b, t) in enumerate(steps, 1):
        require(pos < len(lines), "missing skeleton row")
        m = SKELETON.fullmatch(lines[pos])
        pos += 1
        require(
            m is not None
            and (m[1], m[2], parse_message(m[3], n, internal=True), int(m[4]))
            == (a, b, t, settings["delays"].get(str(step), 0)),
            "skeleton mismatch at step " + str(step),
        )
    require(
        pos < len(lines) and lines[pos] == "executions;", "missing executions section"
    )
    pos += 1
    for r in expected:
        sid, step = r["session"], r["step"]
        slot = f"{sid}:{step}"
        if step == 1:
            require(
                pos < len(lines)
                and lines[pos] == f"// run r{sid}  # {scenario} [sid={sid}]",
                "run identity/order mismatch",
            )
            pos += 1
        require(pos < len(lines), "missing execution row " + slot)
        m = ROW.fullmatch(lines[pos])
        pos += 1
        require(m is not None, "malformed execution row " + slot)
        require(
            (m[1], m[2], m[3], m[4], m[5], parse_message(m[8], n, internal=True))
            == (
                str(sid),
                str(step),
                r["sender"],
                r["receiver"],
                str(r["delay"]),
                r["term"],
            ),
            "execution row mismatch " + slot,
        )
        gs = [] if m[7] == "-" else [x.strip() for x in m[7].split(",")]
        require(sorted(gs) == r["timed_generation"], "generation mismatch " + slot)
        uses = []
        for x in ([] if m[6] == "-" else m[6].split(",")):
            match = AGE.fullmatch(x.strip())
            require(match is not None, "unexpected time guard " + slot)
            uses.append((match[1], int(match[2])))
        require(sorted(uses) == r["uses"], "age guard mismatch " + slot)
    require(pos == len(lines), "unexpected extra normalized rows")
    from kp_finite_knowledge import parse_protoc

    runs = parse_protoc(str(source))
    require(
        len(runs) == n and all(len(r.steps) == len(steps) for r in runs),
        "downstream session structure mismatch",
    )
    for label, (s, r) in enumerate(
        zip((s for run in runs for s in run.steps), expected), 1
    ):
        require(
            (
                s.label,
                s.sid,
                s.step,
                s.sender,
                s.receiver,
                s.D,
                s.kind,
                term_from_downstream(s.L_term),
            )
            == (
                label,
                r["session"],
                r["step"],
                r["sender"],
                r["receiver"],
                r["delay"],
                "honest",
                r["term"],
            ),
            "downstream parsed event mismatch",
        )
        require(
            sorted(s.G) == sorted(s.resets) == r["timed_generation"]
            and sorted(s.uses) == r["uses"]
            and not s.uses_ge,
            "downstream parsed timing mismatch",
        )

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    rows = [
        {**r, "term": render(r["term"]), "uses": [list(x) for x in r["uses"]]}
        for r in expected
    ]
    return {
        "status": "validated",
        "version": VERSION,
        "scope": "finite unmodified reference schedule; syntactic instantiation, not a security verdict",
        "source_sha256": {
            k: sha(folder / k)
            for k in ("protocol.ab", "interpretations.json", "source.protoc")
        },
        "settings": {
            k: settings[k]
            for k in ("sessions", "scenario", "lifetimes", "delays", "session_vars")
        },
        "skeleton_steps": len(steps),
        "ground_steps": len(rows),
        "timed_generation_count": sum(len(r["timed_generation"]) for r in rows),
        "extra_generation_count": sum(len(r["extra_generation"]) for r in rows),
        "age_guard_count": sum(len(r["uses"]) for r in rows),
        "rows": rows,
    }
