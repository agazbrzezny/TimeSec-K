"""Finite guarded source-product export to the existing shared-clock NTA grammar.

This is not the independent legacy compositional compiler. Discrete operational
rules are shared with the source interpreter; no timed reachability result is
used to construct the network. All clock guards, including infeasible branches,
are retained. Each edge has a unique synchronization label. Agent components
are indexed by exactly the source local observation, not by global locations.
"""

from collections import defaultdict, deque
from pathlib import Path
import hashlib, json, re
from kp_timed_evidence import atoms, binding_atoms, describe, vocabulary, state_key
from kp_clock_zones import Move, Exploration
from scenario_tools import parse_nta
from kp_epistemic_partitions import parse, PartitionIndex

SCOPE = (
    "Finite guarded source-product NTA, positive-delay split-step SSTIIS, "
    "zero clocks, hidden clock valuations, endpoint local term/decision observations. "
    "Shared discrete source rules; independent native SMT timing translation only when executed."
)
MAX_STATES = 1500
MAX_EDGES = 5000
MAX_CLOCKS = 16


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def observation(s, j):
    return (s.terms[j], s.memory[j])


def block(i, loc_count, edges, vals):
    out = [f"automaton #{i+1}"]
    for loc in range(loc_count):
        out += [f"location {loc}", "end"]
    for u, v, label, lines in edges:
        out += [f"transition {u} {v} {label}", *lines, "end"]
    out += ["valuation"]
    for loc, ps in sorted(vals.items()):
        if ps:
            out.append(" ".join(map(str, [loc, *sorted(ps)])))
    return "\n".join(out + ["end", f"end #automaton {i+1}"])


def compile_source(src, *, max_states=MAX_STATES, max_edges=MAX_EDGES):
    """Explore *discrete* rules only; retain all symbolic guards and resets.

    Location 0 is initial in every component. No observation location IDs are
    shared across agents semantically. Each global edge has one execution label
    and one edge in every agent automaton, including self-loops. This forces
    synchronization and forbids joint execution actions without modifying C++.
    """
    need(
        type(max_states) is int and 1 <= max_states <= MAX_STATES,
        "Invalid NTA state cap",
    )
    need(type(max_edges) is int and 1 <= max_edges <= MAX_EDGES, "Invalid NTA edge cap")
    need(
        all(re.fullmatch(r"[A-Z]", a) for a in src.agents),
        "Native observer names require single upper-case letters",
    )
    states = [src.initial]
    ids = {src.initial: 0}
    history = {src.initial: frozenset()}
    out = []
    local = [{observation(src.initial, j): 0} for j in range(len(src.agents))]
    # Clock indices are assigned only after the finite graph is compiled; they
    # include every term read by a guard, not just terms read on feasible paths.
    clocks = set()
    indegree = defaultdict(int)
    graph = defaultdict(list)
    for u, s in enumerate(states):
        hist = history[s]
        for ev, t, guards, gen in sorted(
            src.actions(s), key=lambda a: (a[0], state_key(a[1]), a[2], a[3])
        ):
            need(
                all(
                    name in hist and op in ("<=", ">") and type(b) is int and b >= 0
                    for name, op, b in guards
                ),
                "Unsupported NTA guard or generation history",
            )
            need(not set(gen) & hist, "Duplicate generation")
            nh = hist | frozenset(gen)
            if t not in ids:
                need(
                    len(states) < max_states,
                    "NTA discrete state cap exceeded; no export",
                )
                ids[t] = len(states)
                states.append(t)
                history[t] = nh
            else:
                need(history[t] == nh, "Source state has ambiguous generation history")
            v = ids[t]
            need(len(out) < max_edges, "NTA discrete edge cap exceeded; no export")
            out.append((u, v, tuple(ev), tuple(guards), tuple(gen)))
            graph[u].append(v)
            indegree[v] += 1
            clocks.update(name for name, _, _ in guards)
        for j, d in enumerate(local):
            key = observation(s, j)
            if key not in d:
                d[key] = len(d)
    todo = deque(i for i in range(len(states)) if not indegree[i])
    depths = {0: 0}
    count = 0
    while todo:
        u = todo.popleft()
        count += 1
        for v in graph[u]:
            depths[v] = max(depths.get(v, 0), depths[u] + 1)
            indegree[v] -= 1
            if not indegree[v]:
                todo.append(v)
    need(count == len(states), "Cyclic execution graph outside finite NTA export scope")
    names = sorted(clocks)
    need(len(names) <= MAX_CLOCKS, "NTA clock cap exceeded; no export")
    clock = {g: i for i, g in enumerate(names)}
    nclocks = max(1, len(names))
    eds = [[] for _ in range(1 + len(src.agents))]
    eventmap = {}
    mapping = {}
    for i, s in enumerate(states):
        mapping[i] = [i, *[d[observation(s, j)] for j, d in enumerate(local)]]
    for label, (u, v, ev, guards, gen) in enumerate(out, 1):
        lines = [f"x{clock[g]} {op} {b}" for g, op, b in guards]
        resets = [f"x{clock[g]}" for g in gen if g in clock]
        if resets:
            lines.append("reset " + " ".join(resets))
        eds[0].append((u, v, label, lines))
        for j in range(len(src.agents)):
            eds[j + 1].append((mapping[u][j + 1], mapping[v][j + 1], label, []))
        eventmap[label] = {
            "from": u,
            "to": v,
            "event": list(ev),
            "guards": [list(x) for x in guards],
            "generated": list(gen),
        }
    br = binding_atoms(src)
    values = {i: atoms(src, s, br) for i, s in enumerate(states)}
    loc_counts = [len(states), *[len(d) for d in local]]
    text = (
        "network\n\nclocks "
        + str(nclocks)
        + "\n"
        + "".join(f"# c[{g}] -> x{i}\n" for g, i in clock.items())
        + "\n"
    )
    text += (
        "\n\n".join(
            block(i, n, eds[i], values if i == 0 else {})
            for i, n in enumerate(loc_counts)
        )
        + "\n\nend #network\n"
    )
    obs = "".join(f"{a}: {j+1}\n" for j, a in enumerate(src.agents))
    meta = {
        "format": "TimeSec-K guarded source-product NTA v1",
        "scope": SCOPE,
        "model_sha256": digest(text),
        "observers_sha256": digest(obs),
        "agents": {a: j + 1 for j, a in enumerate(src.agents)},
        "clock_names": names,
        "clock_count": nclocks,
        "location_counts": loc_counts,
        "max_actions": max(depths.values()),
        "native_max_even_cut": 2 * max(depths.values()),
        "vocabulary": vocabulary(src),
        "events": eventmap,
        "worlds": [
            {"location": i, "tuple": mapping[i], **describe(src, s)}
            for i, s in enumerate(states)
        ],
    }
    return {"text": text, "observers": obs, "metadata": meta, "states": states}


class ParsedNetwork:
    """Read exported bytes, not in-memory compiler edges. Generic NTA moves."""

    def __init__(self, text, obs):
        self.text = text
        self.clocks = int(re.search(r"(?m)^clocks (\d+)$", text)[1])
        _, blocks, _ = parse_nta(text)
        self.components = len(blocks)
        self.agents = {a: int(c) for a, c in re.findall(r"(?m)^([A-Z]): (\d+)$", obs)}
        need(
            len(set(self.agents.values())) == len(self.agents)
            and set(self.agents.values()) == set(range(1, self.components)),
            "Malformed bridge observer map",
        )
        self.out = defaultdict(dict)
        self.participants = defaultdict(set)
        self.values = []
        self.locations = []
        for c, (b, edges) in enumerate(blocks):
            locs = set(map(int, re.findall(r"(?m)^location (\d+)$", b)))
            need(0 in locs, "Missing initial location")
            need(
                all(
                    not v.strip()
                    for v in re.findall(
                        r"(?m)^location \d+\s*\n(.*?)^end\s*$", b, re.M | re.S
                    )
                ),
                "Nonempty invariant",
            )
            self.locations.append(locs)
            vals = defaultdict(set)
            for line in re.search(r"(?m)^valuation\s*\n(.*?)^end\s*$", b, re.M | re.S)[
                1
            ].splitlines():
                if line.strip():
                    l, *ps = map(int, line.split())
                    need(l in locs, "Unknown valuation location")
                    vals[l].update(ps)
            self.values.append(vals)
            for e in edges:
                need(
                    e.src in locs
                    and e.dst in locs
                    and e.label > 0
                    and e.label not in self.out[c, e.src],
                    "Invalid NTA edge",
                )
                gs = []
                rs = []
                for line in e.body.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if re.fullmatch(r"reset(?: x\d+)+", line):
                        rs += list(map(lambda x: int(x[1:]), line.split()[1:]))
                        continue
                    m = re.fullmatch(r"x(\d+) (<=|>) (\d+)", line)
                    need(m is not None, "Unsupported NTA clock condition")
                    gs.append((int(m[1]), m[2], int(m[3])))
                need(
                    all(0 <= i < self.clocks for i in rs + [g[0] for g in gs]),
                    "Invalid NTA clock index",
                )
                need(
                    c == 0 or not (gs or rs),
                    "Agent components must not guard or reset clocks",
                )
                self.out[c, e.src][e.label] = (e.dst, tuple(gs), tuple(rs))
                self.participants[e.label].add(c)
        need(
            all(p == set(range(self.components)) for p in self.participants.values()),
            "Every edge must synchronize all components",
        )

    def atoms(self, loc):
        return sorted(set().union(*(v[l] for v, l in zip(self.values, loc))))

    def moves(self, loc):
        for label, (v, gs, rs) in sorted(self.out[0, loc[0]].items()):
            dest = [v]
            for c in range(1, self.components):
                e = self.out[c, loc[c]].get(label)
                if e is None:
                    break
                dest.append(e[0])
            else:
                yield Move(tuple(dest), label, tuple(range(self.components)), gs, rs)


def validate_compilation(src, b, *, prefix_oracle=False):
    """Check parsed labels/guards/resets, all reachable cuts and observation classes.

    This is not a second implementation of the source transition relation.
    Prefix oracle (optional) independently validates time feasibility.
    """
    from kp_source_timed_lazy import explore
    from kp_timed_evidence import Analysis

    m = ParsedNetwork(b["text"], b["observers"])
    meta = b["metadata"]
    states = b["states"]
    locmap = {w["location"]: tuple(w["tuple"]) for w in meta["worlds"]}
    evs = meta["events"]
    names = meta["clock_names"]
    clock = {g: i for i, g in enumerate(names)}
    need(
        digest(b["text"]) == meta["model_sha256"]
        and digest(b["observers"]) == meta["observers_sha256"],
        "Export hash mismatch",
    )
    # Check source actions directly, including infeasible edges and identical observations.
    all_labels = set()
    for u, s in enumerate(states):
        got = []
        for move in m.moves(locmap[u]):
            ev = evs[move.label]
            all_labels.add(move.label)
            need(
                move.destination == locmap[ev["to"]] and ev["from"] == u,
                "Bad edge mapping",
            )
            want_guards = tuple((clock[g], op, b) for g, op, b in ev["guards"])
            want_resets = tuple(clock[g] for g in ev["generated"] if g in clock)
            need(
                move.guards == want_guards and move.resets == want_resets,
                "Guard/reset mismatch",
            )
            got.append(
                (
                    tuple(ev["event"]),
                    states[ev["to"]],
                    tuple(tuple(g) for g in ev["guards"]),
                    tuple(ev["generated"]),
                )
            )
        need(
            set(got) == set(src.actions(s)) and len(got) == len(set(got)),
            "Source action mismatch",
        )
        need(m.atoms(locmap[u]) == sorted(atoms(src, s)), "Source valuation mismatch")
    need(all_labels == set(evs) == set(m.participants), "Unused or missing labels")
    for j, a in enumerate(src.agents):
        by_obs = {}
        by_loc = {}
        for i, s in enumerate(states):
            key = observation(s, j)
            l = locmap[i][m.agents[a]]
            need(
                by_obs.setdefault(key, l) == l and by_loc.setdefault(l, key) == key,
                "Local observation partition mismatch",
            )
    e = Exploration(m, max_zones=50000)
    g = explore(src, max_nodes=50000)
    layers = {k: {states[loc[0]] for loc in ls} for k, ls in e.by_count.items()}
    edges = {
        (
            e.nodes[u][2],
            states[e.nodes[u][0][0]],
            tuple(evs[label]["event"]),
            states[e.nodes[v][0][0]],
        )
        for u, label, v in e.edges
    }
    for loc in e.representatives:
        need(loc == locmap[loc[0]], "Unintended observer tuple reached")
    need(
        layers == g["layers"] and edges == g["edges"],
        "Timed NTA and source DBM disagree",
    )
    p = None
    if prefix_oracle:
        p = src.explore(max_prefixes=500000)
        need(
            layers == p["layers"] and edges == p["edges"],
            "Timestamp-prefix oracle disagrees",
        )
    # Test the source and parsed location quotient with identical cut semantics.
    formulas = 0
    truth_values = 0
    vocab = vocabulary(src)
    for cut in (None, 0, max(layers) // 2, max(layers)):
        a = Analysis(src, g["layers"], cut)
        ids = {s: i for i, s in enumerate(states)}
        worlds = [
            {
                "observations": {
                    agent: locmap[ids[s]][c] for agent, c in m.agents.items()
                },
                "atoms": m.atoms(locmap[ids[s]]),
            }
            for s in a.states
        ]
        idx = PartitionIndex(worlds, src.agents, vocab)
        for prop in vocab:
            for operator, group in [("K", x) for x in src.agents] + [
                (x, ",".join(src.agents[:2])) for x in ("E", "D", "C")
            ]:
                for f in (
                    f"EF({operator}[{group}](p{prop}))",
                    f"EF(p{prop} & ~{operator}[{group}](p{prop}))",
                    f"EF(K[{src.agents[0]}](~{operator}[{group}](p{prop})))",
                ):
                    ast = parse(f)
                    need(
                        idx.evaluate(ast) == a.index.evaluate(ast),
                        "Epistemic valuation mismatch",
                    )
                    formulas += 1
                    truth_values += len(worlds)
    return {
        "status": "validated",
        "scope": "Parsed NTA vs source DBM; same discrete rules and DBM primitives. Optional independent timestamp-prefix oracle. Not native BMC.",
        "discrete_locations": len(states),
        "discrete_edges": len(evs),
        "reachable_worlds": len(e.representatives),
        "timed_edges": len(edges),
        "cuts": {k: len(v) for k, v in layers.items()},
        "nta_zones": len(e.nodes),
        "source_zones": g["zone_nodes"],
        "prefixes": p["prefixes"] if p else None,
        "formula_comparisons": formulas,
        "world_truth_comparisons": truth_values,
    }


def export(b, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "model.nta").write_text(b["text"])
    (folder / "kp_message.obs").write_text(b["observers"])
    (folder / "bridge_metadata.json").write_text(
        json.dumps(b["metadata"], indent=2, ensure_ascii=False) + "\n"
    )


def native_formula(src, formula, atom_rewrite=None, *, nested=False):
    """Strict adapter for existing C++ fragment, no implicit weakening.

    Return normalized formula and optional G projection. The experimental variant
    permits modal depth two; exact multi-agent C remains source-only. One D group per query.
    """
    ast = parse(formula)
    vocab = vocabulary(src)
    dg = set()

    def walk(a, inside=0):
        kind = a[0]
        if kind == "atom":
            need(a[1] in vocab, "Undeclared source proposition")
            name = "p" + str(a[1])
            return (atom_rewrite or {}).get(name, name)
        if kind == "not":
            return "~(" + walk(a[1], inside) + ")"
        if kind in ("and", "or"):
            return (
                "("
                + walk(a[1], inside)
                + (" & " if kind == "and" else " + ")
                + walk(a[2], inside)
                + ")"
            )
        op, group, child = a[1:]
        need(
            inside < (2 if nested else 1),
            "Nested modalities exceed selected native fragment; no native verdict",
        )
        need(
            len(group) == len(set(group))
            and bool(group)
            and set(group) <= set(src.agents)
            and set(group) <= set("ABIS")
            and (op != "K" or len(group) == 1),
            "Invalid or unsupported native agent group",
        )
        need(
            op != "C" or len(group) == 1,
            "Multi-agent common knowledge requires source DBM; no native verdict",
        )
        if op == "D" and len(group) > 1:
            dg.add(tuple(sorted(group)))
        return op + "[" + ",".join(group) + "](" + walk(child, inside + 1) + ")"

    text = "EF(" + walk(ast) + ")"
    need(
        len(dg) <= 1, "Multiple distinct D groups require source DBM; no native verdict"
    )
    return text, next(iter(dg), ())


def native_binary(variant="archive"):
    need(variant in ("archive", "nested"), "Unknown native translator variant")
    return Path(__file__).resolve().parent / (
        "bmc_archive/bin/smtreach4tiis-K-" + variant
    )


def native_available(variant="archive"):
    import os

    binary = native_binary(variant)
    return binary.is_file() and os.access(binary, os.X_OK)


def compare_native(
    src,
    formula,
    cut,
    *,
    compiled=None,
    max_nodes=50000,
    timeout_ms=12000,
    artifact_dir=None,
    native_variant="archive",
):
    """Compare a *single exact action cut* with native archived SSTIIS.

    Roots at native depth 2k; native epistemic alternatives 0..2k. With hidden
    clocks odd delay-only endpoints do not create new discrete observations.
    No result at another depth is inferred. Native SAT root paths are replayed.
    """
    import subprocess, sys, tempfile
    from time import perf_counter
    from trace_audit import replay, rational
    from kp_source_timed_lazy import explore
    from kp_timed_evidence import Analysis

    need(
        type(cut) is int and 0 <= cut <= 40,
        "Native comparison requires exact action cut 0..40",
    )
    need(
        type(timeout_ms) is int and 100 <= timeout_ms <= 20000,
        "Invalid native solver timeout",
    )
    nested = native_variant == "nested"
    native_formula(
        src, formula, nested=nested
    )  # Reject unsupported syntax before resource checks.
    if nested:
        need(cut <= 6, "Experimental nested translator: action cut 0..6")
    binary = native_binary(native_variant)
    need(
        native_available(native_variant),
        "The native translator is not built in this copy; run 'make native' "
        "in the source folder (it needs a C++ compiler and Z3)",
    )
    b = compiled if compiled is not None else compile_source(src)
    m = b["metadata"]
    bound = 2 * cut
    if nested:
        need(
            len(b["text"]) <= 20000 and len(formula) <= 512,
            "Experimental nested translator: model text <= 20,000 characters, formula <= 512 characters",
        )
    factorised = "session_count" in m
    formula_native, dg = native_formula(
        src, formula, m.get("atom_rewrite"), nested=nested
    )
    need(bool(m["events"]), "No discrete transitions: native translation not supported")
    # The native formula translator uses only one synthetic G observer.
    obs = b["observers"] + (
        "G: "
        + " ".join(
            map(
                str,
                sorted(
                    {
                        c
                        for a in dg
                        for c in (
                            m["agents"][a]
                            if isinstance(m["agents"][a], list)
                            else [m["agents"][a]]
                        )
                    }
                ),
            )
        )
        + "\n"
        if dg
        else ""
    )
    source_start = perf_counter()
    g = explore(src, max_nodes=max_nodes)
    a = Analysis(src, g["layers"], cut)
    source = a.query(formula)
    source_elapsed = perf_counter() - source_start
    expected = "sat" if source["status"] == "reachable" else "unsat"
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="timesec-nta-bridge-") as td:
        d = Path(td)
        (d / "model.nta").write_text(b["text"])
        (d / "views.obs").write_text(obs)
        (d / "query.efo").write_text(formula_native + "\nend\n")
        start = perf_counter()
        p = subprocess.run(
            [
                str(binary),
                "--only-last",
                "--k-agent-map",
                "views.obs",
                "model",
                "query",
                str(bound),
            ],
            cwd=d,
            capture_output=True,
            text=True,
            timeout=30,
        )
        translation_elapsed = perf_counter() - start
        smt = d / f"model-k{bound}.smt"
        need(
            p.returncode == 0 and smt.is_file(),
            "Native translation failed: " + (p.stderr + p.stdout)[-500:],
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(here / "solver_worker.py"),
                str(smt),
                str(d / "solver.log"),
                "--timeout-ms",
                str(timeout_ms),
                "--witness",
            ],
            cwd=d,
            capture_output=True,
            text=True,
            timeout=timeout_ms / 1000 + 25,
        )
        need(
            proc.returncode == 0,
            "Native solver failed: " + (proc.stderr + proc.stdout)[-500:],
        )
        res = json.loads(proc.stdout.strip().splitlines()[-1])
        got = res["status"]
        r = {
            "status": (
                "complete" if got in ("sat", "unsat") and got == expected else "unknown"
            ),
            "source_status": expected,
            "native_status": got,
            "agreement": got == expected,
            "formula": formula,
            "native_formula": formula_native,
            "native_variant": native_variant,
            "action_cut": cut,
            "native_depth": bound,
            "alternative_depths": f"0..{bound}",
            "source_worlds": source["worlds"],
            "source_roots": source["roots"],
            "source_zones": g["zone_nodes"],
            "model_sha256": m["model_sha256"],
            "observers_sha256": digest(obs),
            "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "smt_sha256": hashlib.sha256(smt.read_bytes()).hexdigest(),
            "smt_bytes": smt.stat().st_size,
            "elapsed_s": round(perf_counter() - start, 3),
            "translation_s": round(translation_elapsed, 6),
            "solver_s": res.get("solver_s"),
            "source_s": round(source_elapsed, 6),
            "scope": m["scope"],
            "witness_status": "not_applicable" if got != "sat" else "unavailable",
        }
        if r["status"] == "unknown":
            r["error"] = (
                "Native/source mismatch or inconclusive native solver; no combined verdict"
            )
        if got == "sat" and res.get("root_witness"):
            rows = res["root_witness"]
            audit = replay(b["text"], rows, "sstiis", None, {})
            need(len(rows) == bound + 1, "Wrong native witness depth")
            evs = m["events"]
            states = b.get("states")
            s = src.initial
            origin = {}
            t = 0
            path = []
            if factorised:
                if m.get("observer_factorisation"):
                    from kp_factored_observers import encode
                else:
                    from kp_compositional_nta import encode
            for i, row in enumerate(rows[1:], 1):
                dt = rational(row["time_value"])
                active = {l for l in row["actions"].values() if l}
                need(len(active) <= 1, "Unexpected joint native action")
                label = next(iter(active), 0)
                if i % 2:
                    need(
                        dt > 0 and label == 0, "Native witness not positive split-step"
                    )
                    t += dt
                    continue
                need(dt == 0 and label in evs, "Native witness not discrete split-step")
                ev = evs[label]
                if not factorised:
                    need(states[ev["from"]] == s, "Wrong mapped source state")
                choices = [
                    x
                    for x in src.actions(s)
                    if x[0] == tuple(ev["event"])
                    and (factorised or x[1] == states[ev["to"]])
                ]
                need(len(choices) == 1, "Ambiguous mapped source event")
                _, s, guards, gen = choices[0]
                for name, op, boundary in guards:
                    need(
                        name in origin
                        and (
                            t - origin[name] <= boundary
                            if op == "<="
                            else t - origin[name] > boundary
                        ),
                        "Native witness violates source guard",
                    )
                need(not set(gen) & origin.keys(), "Native witness repeats generation")
                origin.update({name: t for name in gen})
                path.append({"event": ev["event"], "time": str(t)})
                need(
                    [
                        row["locations"][str(j + 1)]
                        for j in range(len(m["location_counts"]))
                    ]
                    == (
                        list(encode(b, src, s))
                        if factorised
                        else m["worlds"][ev["to"]]["tuple"]
                    ),
                    "Native observer location mismatch",
                )
            need(
                s in a.states
                and a.states.index(s) in (a.roots & a.index.evaluate(parse(formula))),
                "Native witness root fails source formula",
            )
            r.update(
                witness_status="validated",
                native_witness={
                    "trace": rows,
                    "source_events": path,
                    "source_endpoint": describe(src, s),
                    "replay": audit,
                },
            )
        if got == "sat" and r["witness_status"] != "validated":
            r.update(
                status="unknown",
                error="Native solver reported SAT, but no independently replayed root witness is available; no combined verdict",
            )
        if artifact_dir is not None:
            out = Path(artifact_dir)
            out.mkdir(parents=True, exist_ok=True)
            for file in ("model.nta", "views.obs", "query.efo", smt.name, "solver.log"):
                (out / file).write_bytes((d / file).read_bytes())
            (out / "generator.log").write_text(p.stdout + "\n" + p.stderr)
            (out / "result.json").write_text(json.dumps(r, indent=2) + "\n")
        return r


def main():
    import argparse
    from kp_timed_lab_api import checked_source
    from kp_source_normalization import strict_json
    from subprocess import TimeoutExpired

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--validate", action="store_true")
    p.add_argument("--prefix-oracle", action="store_true")
    p.add_argument("--formula")
    p.add_argument("--cut", type=int)
    p.add_argument("--native-variant", choices=("archive", "nested"), default="archive")
    p.add_argument(
        "--mode", choices=("product", "compositional", "factored"), default="product"
    )
    a = p.parse_args()
    try:
        req = strict_json(a.source.read_text())
        src = checked_source(req)
        if a.mode in ("compositional", "factored"):
            from kp_compositional_nta import compile_compositional, validate

            if a.mode == "factored":
                from kp_factored_observers import (
                    compile_factored as compile_compositional,
                )
            need(
                not a.prefix_oracle,
                "Prefix oracle currently available with product mode only",
            )
            b = compile_compositional(src)
        else:
            b = compile_source(src)
        export(b, a.output)
        (a.output / "source.json").write_text(
            json.dumps(req, indent=2, ensure_ascii=False) + "\n"
        )
        r = {
            "status": "complete",
            "scope": b["metadata"]["scope"],
            "location_counts": b["metadata"]["location_counts"],
            "clocks": b["metadata"]["clock_count"],
            "max_actions": b["metadata"]["max_actions"],
        }
        if a.validate or a.prefix_oracle:
            r["validation"] = (
                validate(src, b)
                if a.mode in ("compositional", "factored")
                else validate_compilation(src, b, prefix_oracle=a.prefix_oracle)
            )
        if a.formula is not None:
            r["native"] = compare_native(
                src,
                a.formula,
                a.cut,
                compiled=b,
                artifact_dir=a.output / "native",
                native_variant=a.native_variant,
            )
            r["status"] = r["native"]["status"]
    except (
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        OSError,
        TimeoutExpired,
    ) as exc:
        r = {"status": "unknown", "error": str(exc), "scope": SCOPE}
    a.output.mkdir(parents=True, exist_ok=True)
    (a.output / "report.json").write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "native"}, indent=2))
    return 0 if r["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
