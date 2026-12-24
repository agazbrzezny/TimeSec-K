"""Independent operational interpreter for certified active AB.
Opt-in extension: private checked binding chains in disjoint explicit segments, including within a session.

Only imports the independent source-normalization AST/parser. It never uses an
NTA, compiler, transition/observation metadata, DBM, or solver during execution.
Enumerates feasible action prefixes, with integer-scaled timestamp constraints.
The differential adapter is deliberately in a separate module.
"""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from kp_source_normalization import (
    reference,
    parse_message,
    render,
    strict_json,
    atom as validate_atom,
)

SCALE = 64  # strictly larger than 4*12+1 timestamp vertices


def require(ok, msg):
    if not ok:
        raise ValueError("Source interpreter: " + msg)


def atom(name):
    return ("a", name)


def subterms(t):
    yield t
    if t[0] == "e":
        yield atom(t[1])
        yield from subterms(t[2])
    elif t[0] == "c":
        for p in t[1]:
            yield from subterms(p)


def feasible(count, constraints, witness=False):
    """Independent Bellman--Ford over t_0,...,t_count, scaled by SCALE.

    Edges (u,v,b) mean t_v-t_u <= b/SCALE. Positive inter-action gaps
    are encoded by backward edges of weight -1. Strict integer guards
    similarly subtract 1. No DBM operations or generated clock indices.
    """
    require(0 <= count < SCALE - 1, "timestamp bound exceeded")
    edges = tuple((j, j - 1, -1) for j in range(1, count + 1)) + tuple(constraints)
    d = [0] * (count + 1)
    for _ in range(count + 1):
        changed = False
        for u, v, b in edges:
            if d[v] > d[u] + b:
                d[v] = d[u] + b
                changed = True
        if not changed:
            return tuple(x - d[0] for x in d) if witness else True
    return None if witness else False


@dataclass(frozen=True)
class State:
    # phase = (stage, step, branch, reason), branch -1 = direct
    phases: tuple
    terms: tuple
    memory: tuple


def phase(stage, step, branch=-1, reason=""):
    return (stage, step, branch, reason)


class Source:
    def __init__(
        self,
        ab,
        interpretations,
        settings,
        policy,
        *,
        max_sessions=3,
        max_session_steps=12,
        allow_bindings=False,
    ):
        require(
            settings.get("knowledge_mode", "active") == "active",
            "active singleton only",
        )
        require(
            allow_bindings
            or not {"receiver_bindings", "binding_relays", "binding_ends"}.intersection(
                policy
            ),
            "bindings/relays outside scope",
        )
        require(
            not settings["lifetimes"]
            and not settings["delays"]
            and not policy["timed_generation"],
            "generic ages/delays outside scope",
        )
        _, rows = reference(
            ab,
            interpretations,
            settings,
            policy,
            max_sessions=max_sessions,
            max_session_steps=max_session_steps,
        )
        self.n = settings["sessions"]
        self.m = len(rows) // self.n
        require(
            self.n <= max_sessions
            and self.m <= 6
            and self.n * self.m <= max_session_steps,
            "finite scope exceeded",
        )
        self.agents = tuple(policy["agents"])
        self.ai = {a: i for i, a in enumerate(self.agents)}
        self.policy = policy
        self.rows = {(r["session"], r["step"]): r for r in rows}
        self.checks = policy.get("receiver_checks", {})
        self.deadlines = policy.get("receiver_deadlines", {})
        self.ages = policy.get("received_term_max_age", {})
        self.reports = policy.get("receiver_timing_observations", {})
        self.choices = {
            tuple(map(int, s.split(":"))): (
                ch["drop"],
                tuple(parse_message(t, self.n, internal=True) for t in ch["inject"]),
            )
            for s, ch in policy["delivery_choices"].items()
        }
        self.inv = policy["inverses"]
        self.observe = policy.get("observe_receiver_decisions", False)
        require(
            type(self.observe) is bool and (not self.observe or self.checks),
            "invalid decision observation",
        )
        require(
            set(self.checks) <= {f"{i}:{j}" for i, j in self.choices},
            "check outside delivery choices",
        )
        require(
            all(
                rule in ("ciphertext_shape", "session_nonce")
                for rule in self.checks.values()
            ),
            "unknown receiver rule",
        )
        require(
            all(
                set(limits) <= self.checks.keys()
                and all(type(v) is int and 0 <= v <= 10000 for v in limits.values())
                for limits in (self.deadlines, self.ages)
            ),
            "invalid timing limit",
        )
        require(
            all(
                self.observe
                and slot in self.checks
                and len(names) == len(set(names))
                and names
                and all(
                    (name == "deadline" and slot in self.deadlines)
                    or (name == "received_age" and slot in self.ages)
                    for name in names
                )
                for slot, names in self.reports.items()
            ),
            "invalid timing observation",
        )
        require(
            all(self.inv.get(v) == k for k, v in self.inv.items()),
            "non-involutive key map",
        )
        require(
            set(policy["initial"]) == set(self.agents)
            and set(self.agents) <= set(policy["public"]),
            "invalid role inventory",
        )
        require(
            all(
                set(xs) - set(policy["public"]) <= self.inv.keys()
                for xs in policy["initial"].values()
            ),
            "non-key private initial atom",
        )
        require(
            not any(
                k != v and k in policy["public"] and v in policy["public"]
                for k, v in self.inv.items()
            ),
            "both asymmetric directions public",
        )
        for name in (
            *policy["public"],
            *self.inv,
            *self.inv.values(),
            *(name for xs in policy["initial"].values() for name in xs),
        ):
            validate_atom(name, self.n)
        require(
            1 <= len(self.choices) <= 6
            and sum(int(d) + len(xs) for d, xs in self.choices.values()) <= 12,
            "invalid choice count",
        )
        require(
            all(
                (i, j) in self.rows
                and type(d) is bool
                and len(xs) <= 4
                and (d or xs)
                and len(set(xs)) == len(xs)
                for (i, j), (d, xs) in self.choices.items()
            ),
            "invalid choice slot or alternatives",
        )
        self.generated = {
            g: (r["session"], r["step"]) for r in rows for g in r["extra_generation"]
        }
        self.seeds = tuple(
            frozenset(atom(t) for t in policy["public"] + policy["initial"][a])
            for a in self.agents
        )
        u = (
            set().union(*self.seeds)
            | {atom(k) for k in self.inv}
            | {atom(g) for g in self.generated}
        )
        for r in rows:
            u.update(subterms(r["term"]))
        for _, xs in self.choices.values():
            for t in xs:
                u.update(subterms(t))
        self.universe = frozenset(u)
        require(all(t[1] in self.inv for t in u if t[0] == "e"), "undeclared key")
        require(
            {t for t in u if t[0] == "a"}
            <= set().union(*self.seeds) | {atom(g) for g in self.generated},
            "undeclared atom",
        )
        for slot, rule in self.checks.items():
            sid, st = map(int, slot.split(":"))
            row = self.rows[sid, st]
            t = row["term"]
            require(
                t[0] == "e" and t[2][0] == "a",
                "expected checked single-atom ciphertext",
            )
            nonce = t[2][1]
            r = row["receiver"]
            origin = self.generated.get(nonce)
            require(
                origin is not None
                and origin[0] == sid
                and origin[1] < st
                and self.rows[origin]["sender"] == r
                and atom(self.inv[t[1]]) in self.seeds[self.ai[r]],
                "missing earlier receiver challenge generation or key",
            )
            if slot in self.ages:
                for cand in (t, *self.choices[sid, st][1]):
                    if (
                        cand[0] == "e"
                        and cand[1] == t[1]
                        and cand[2][0] == "a"
                        and (rule == "ciphertext_shape" or cand == t)
                    ):
                        require(
                            cand[2][1] in self.generated,
                            "age-eligible payload has no explicit origin",
                        )
        self.binding = None
        self.bindings = {}
        self.binding_ends = {}
        self.suffix_owner = {}
        self.relay_slots = set()
        self.suffix_terms = {}
        self.binding_variants = {}
        if {"receiver_bindings", "binding_relays", "binding_ends"}.intersection(policy):
            self._prepare_binding()
        self._close = lru_cache(maxsize=16384)(self._closure)
        self.initial = State(
            tuple(phase("ready", 1) for _ in range(self.n)),
            tuple(self._close(s) for s in self.seeds),
            tuple(frozenset() for _ in self.agents),
        )

    def _prepare_binding(self):
        """Explicit disjoint consecutive private chains; absent ends = legacy full suffix.

        Each chain uses one checked atomic response and at least one successor.
        A final send consumes the private slot; earlier sends propagate it.
        No implicit substitution after the declared segment or across chains.
        """
        p = self.policy
        bs = p.get("receiver_bindings")
        require(
            self.observe and isinstance(bs, dict) and bool(bs),
            "checked bindings with decision memory required",
        )
        relays = p.get("binding_relays", [])
        require(
            isinstance(relays, list)
            and all(isinstance(x, str) for x in relays)
            and len(set(relays)) == len(relays),
            "invalid relay slots",
        )
        ends = p.get("binding_ends")
        require(
            "binding_ends" not in p or isinstance(ends, dict) and set(ends) == set(bs),
            "binding_ends must specify every binder",
        )
        require(
            all(
                slot in self.checks and isinstance(old, str) for slot, old in bs.items()
            ),
            "invalid binding slot",
        )
        u = set(self.universe)
        required = []
        occupied = set()
        names = set()
        for slot, old in sorted(
            bs.items(), key=lambda x: tuple(map(int, x[0].split(":")))
        ):
            sid, st = map(int, slot.split(":"))
            expected = self.rows[sid, st]["term"]
            key = (sid, st)
            end = self.m if ends is None else ends[slot]
            require(
                type(end) is int
                and st < end <= self.m
                and expected[0] == "e"
                and expected[2] == atom(old),
                "binding must name expected atomic payload with a valid successor segment",
            )
            segment = {(sid, j) for j in range(st, end + 1)}
            require(not occupied.intersection(segment), "overlapping binding segments")
            require(
                (sid, old) not in names, "repeated expected binding name within session"
            )
            occupied.update(segment)
            names.add((sid, old))
            self.bindings[key] = (sid, st, old)
            self.binding_ends[key] = end
            required.extend(f"{sid}:{j}" for j in range(st + 1, end))
            owner = self.rows[sid, st]["receiver"]

            def subst(t, v):
                if t[0] == "a":
                    return atom(v) if t == atom(old) else t
                if t[0] == "e":
                    require(t[1] != old, "binding in key position unsupported")
                    return ("e", t[1], subst(t[2], v))
                return ("c", tuple(subst(x, v) for x in t[1]))

            candidates = [(-1, expected), *enumerate(self.choices[sid, st][1])]
            variants = {
                b: t[2][1]
                for b, t in candidates
                if t[0] == "e"
                and t[1] == expected[1]
                and t[2][0] == "a"
                and (self.checks[slot] == "ciphertext_shape" or t == expected)
            }
            self.binding_variants[key] = {
                -1 if v == old else b: v for b, v in variants.items()
            }
            for j in range(st + 1, end + 1):
                row = self.rows[sid, j]
                t = row["term"]
                require(
                    row["sender"] == owner
                    and not row["extra_generation"]
                    and (sid, j) not in self.choices
                    and atom(old) in set(subterms(t)),
                    "invalid reference-only bound suffix",
                )
                if j < end:
                    require(
                        t[0] == "e" and t[2] == atom(old),
                        "relay must encrypt one atomic payload",
                    )
                owner = row["receiver"]
                self.suffix_owner[sid, j] = key
                for branch, v in self.binding_variants[key].items():
                    msg = subst(t, v)
                    self.suffix_terms[sid, j, branch] = msg
                    u.update(subterms(msg))
            # Later ordinary steps cannot silently read the old template value.
            require(
                all(
                    atom(old) not in set(subterms(self.rows[sid, j]["term"]))
                    for j in range(end + 1, self.m + 1)
                ),
                "bound name used after declared segment",
            )
        require(
            set(relays) == set(required)
            and ("binding_relays" not in p or bool(relays)),
            "explicit consecutive relay slots required",
        )
        self.relay_slots = set(relays)
        self.universe = frozenset(u)
        # The compiled differential adapter is deliberately legacy-only.
        self.binding = (
            next(iter(self.bindings.values()))
            if len(self.bindings) == 1 and ends is None
            else None
        )

    def in_suffix(self, sid, st):
        return (sid, st) in self.suffix_owner

    def is_binding(self, sid, st):
        return (sid, st) in self.bindings

    def bound_value(self, branch, sid=None, st=None):
        if st is not None:
            key = self.suffix_owner.get((sid, st), (sid, st))
        else:
            keys = [key for key in self.bindings if sid is None or key[0] == sid]
            require(len(keys) == 1, "binder step required for binding lookup")
            key = keys[0]
        return self.binding_variants[key][branch]

    def recorded_binding(self, s, sid, st):
        owner = self.rows[sid, st]["receiver"]
        return dict(s.memory[self.ai[owner]]).get(f"{sid}:{st}:binding")

    def foreign_binding(self, s, sid, st):
        v = self.recorded_binding(s, sid, st)
        return v is not None and v != self.bindings[sid, st][2]

    def _closure(self, seed):
        # Goal-directed constructor/deconstructor saturation on the finite tree set.
        known = set(seed)
        require(known <= self.universe, "term outside vocabulary")
        while True:
            add = set()
            for t in self.universe:
                if t[0] == "c":
                    if t in known:
                        add.update(t[1])
                    if all(p in known for p in t[1]):
                        add.add(t)
                elif t[0] == "e":
                    if t in known and atom(self.inv[t[1]]) in known:
                        add.add(t[2])
                    if atom(t[1]) in known and t[2] in known:
                        add.add(t)
            if add <= known:
                return frozenset(known)
            known.update(add)

    def term(self, sid, st, branch):
        if self.in_suffix(sid, st):
            return self.suffix_terms[sid, st, branch]
        return (
            self.rows[sid, st]["term"]
            if branch == -1
            else self.choices[sid, st][1][branch]
        )

    def destination(self, sid, st, branch, reason):
        if reason == "accept" and self.is_binding(sid, st):
            return phase(
                "ready",
                st + 1,
                (
                    -1
                    if self.term(sid, st, branch) == self.rows[sid, st]["term"]
                    else branch
                ),
            )
        if reason == "deliver" and self.in_suffix(sid, st):
            end = self.binding_ends[self.suffix_owner[sid, st]]
            # Legacy final phases retain the branch; earlier segments release it.
            return phase("ready", st + 1, branch if st < end or st == self.m else -1)
        if (
            reason in ("deliver", "accept")
            and self.term(sid, st, branch) == self.rows[sid, st]["term"]
        ):
            return phase("ready", st + 1)
        return phase("terminal", st, branch, reason)

    def actions(self, s):
        """Yield source event, new source state, timestamp guard specifications,
        and new generation names. No NTA state or label enters here.
        Guard tuple (generation name, <= or >, integer limit).
        """
        for sid, (stage, st, b, _) in enumerate(s.phases, 1):
            if stage == "terminal" or st > self.m:
                continue
            row = self.rows[sid, st]
            expected = row["term"]
            sender = row["sender"]
            receiver = row["receiver"]
            slot = f"{sid}:{st}"
            a = self.ai[sender]
            r = self.ai[receiver]
            i = self.ai["I"]

            def emit(
                kind, branch, reason, dst, terms=None, memory=None, guards=(), gen=()
            ):
                ps = list(s.phases)
                ps[sid - 1] = dst
                return (
                    (sid, st, kind, branch, reason),
                    State(
                        tuple(ps),
                        s.terms if terms is None else tuple(terms),
                        s.memory if memory is None else tuple(memory),
                    ),
                    tuple(guards),
                    tuple(gen),
                )

            def send(actor, t, gen):
                ts = list(s.terms)
                available = self._close(ts[actor] | frozenset(atom(g) for g in gen))
                if t not in available:
                    return None
                ts[actor] = available
                ts[i] = self._close(ts[i] | {t})
                return ts

            def receive(branch):
                t = self.term(sid, st, branch)
                ts = list(s.terms)
                if slot in self.checks:
                    require(
                        expected[2] in ts[r] and atom(self.inv[expected[1]]) in ts[r],
                        "receiver missing expected nonce or key BEFORE receipt",
                    )
                ts[r] = self._close(ts[r] | {t})
                mem = None
                if slot in self.relay_slots:
                    if atom(self.inv[t[1]]) not in s.terms[r]:
                        return None
                    val = self.bound_value(branch, sid, st)
                    require(atom(val) in ts[r], "relay did not decrypt payload")
                    mem = list(s.memory)
                    key = slot + ":binding"
                    require(key not in dict(mem[r]), "repeat binding")
                    mem[r] = mem[r] | {(key, val)}
                dst = (
                    phase("receipt", st, branch)
                    if slot in self.checks
                    else self.destination(sid, st, branch, "deliver")
                )
                return emit("receive", branch, "", dst, ts, memory=mem)

            if stage == "ready":
                gen = row["extra_generation"]
                branch = b if self.in_suffix(sid, st) else -1
                if self.in_suffix(sid, st):
                    if dict(s.memory[a]).get(
                        f"{sid}:{st-1}:binding"
                    ) != self.bound_value(branch, sid, st):
                        continue
                ts = send(a, self.term(sid, st, branch), gen)
                if ts is not None:
                    yield emit(
                        "send", branch, "", phase("pending", st, branch), ts, gen=gen
                    )
            elif stage == "pending":
                direct = receive(b)
                if direct is not None:
                    yield direct
                drop, xs = self.choices.get((sid, st), (False, ()))
                if drop:
                    yield emit("drop", -1, "", phase("terminal", st, -1, "drop"))
                for j, t in enumerate(xs):
                    ts = send(i, t, ())
                    if ts is not None:
                        yield emit("inject", j, "", phase("transit", st, j), ts)
            elif stage == "transit":
                yield receive(b)
            elif stage == "receipt":
                t = self.term(sid, st, b)
                rule = self.checks[slot]
                require(
                    expected[0] == "e" and expected[2][0] == "a",
                    "non-atomic expected checked ciphertext",
                )
                nonce = expected[2][1]
                require(
                    atom(nonce) in s.terms[r]
                    and atom(self.inv[expected[1]]) in s.terms[r],
                    "receiver missing expected nonce or key",
                )
                ok = (
                    t[0] == "e"
                    and t[1] == expected[1]
                    and t[2][0] == "a"
                    and (rule == "ciphertext_shape" or t == expected)
                )
                require(
                    rule in ("ciphertext_shape", "session_nonce"),
                    "unknown receiver rule",
                )

                def decide(reason, guards, reports):
                    mem = list(s.memory)
                    if self.observe:
                        facts = {slot: "accept" if reason == "accept" else "reject"}
                        facts.update(
                            {
                                slot + ":" + k: v
                                for k, v in reports.items()
                                if k in self.reports.get(slot, ())
                            }
                        )
                        if reason == "accept" and self.is_binding(sid, st):
                            facts[slot + ":binding"] = t[2][1]
                        require(not set(facts) & dict(mem[r]).keys(), "repeat decision")
                        mem[r] = mem[r] | frozenset(facts.items())
                    return emit(
                        "decision",
                        b,
                        reason,
                        self.destination(sid, st, b, reason),
                        memory=mem,
                        guards=guards,
                    )

                if not ok:
                    yield decide("content", (), {})
                    continue
                guards = []
                reports = {}
                if slot in self.deadlines:
                    lim = self.deadlines[slot]
                    yield decide("timeout", ((nonce, ">", lim),), {"deadline": "fail"})
                    guards.append((nonce, "<=", lim))
                    reports["deadline"] = "pass"
                if slot in self.ages:
                    name = t[2][1]
                    lim = self.ages[slot]
                    yield decide(
                        "age",
                        (*guards, (name, ">", lim)),
                        {**reports, "received_age": "fail"},
                    )
                    guards.append((name, "<=", lim))
                    reports["received_age"] = "pass"
                yield decide("accept", guards, reports)
            else:
                raise ValueError("Unknown phase " + stage)

    def explore(self, max_prefixes=500000):
        require(type(max_prefixes) is int and max_prefixes >= 1, "invalid prefix cap")
        layers = defaultdict(set, {0: {self.initial}})
        edges = set()
        paths = {self.initial: ((), ())}
        count = 0
        rejected = 0
        checked = 0

        # All paths, not only one per discrete state. Time constraints retain
        # their full history; discrete merging cannot erase a feasible history.
        @lru_cache(maxsize=65536)
        def actions(s):
            return tuple(self.actions(s))

        @lru_cache(maxsize=65536)
        def sat(k, cs):
            return feasible(k, cs)

        def visit(s, path, origins, cs):
            nonlocal count, rejected, checked
            count += 1
            if count > max_prefixes:
                raise ValueError("Source prefix cap exceeded; no complete verdict")
            k = len(path) + 1
            for ev, dst, guards, gen in actions(s):
                extra = []
                for name, op, limit in guards:
                    require(name in origins, "timing check before explicit generation")
                    start = origins[name]
                    extra.append(
                        (start, k, SCALE * limit)
                        if op == "<="
                        else (k, start, -SCALE * limit - 1)
                    )
                nxt = cs + tuple(extra)
                if extra:
                    checked += 1
                    if not sat(k, nxt):
                        rejected += 1
                        continue
                require(not set(gen) & origins.keys(), "repeat generation")
                p = path + (ev,)
                layers[k].add(dst)
                edges.add((k - 1, s, ev, dst))
                paths.setdefault(dst, (p, nxt))
                visit(dst, p, {**origins, **{g: k for g in gen}}, nxt)

        visit(self.initial, (), {}, ())
        return {
            "layers": dict(layers),
            "edges": edges,
            "paths": paths,
            "prefixes": count,
            "guard_checks": checked,
            "infeasible_guards": rejected,
            "time_cache": sat.cache_info()._asdict(),
        }

    def witness(self, path, constraints):
        ts = feasible(len(path), constraints, True)
        require(ts is not None, "infeasible witness")
        s = self.initial
        origins = {}
        prev = 0
        rows = []
        for k, ev in enumerate(path, 1):
            match = [a for a in self.actions(s) if a[0] == ev]
            require(len(match) == 1, "ambiguous witness event")
            _, dst, gs, gen = match[0]
            require(ts[k] > prev, "nonpositive delay")
            for name, op, b in gs:
                age = ts[k] - origins[name]
                require(
                    age <= SCALE * b if op == "<=" else age > SCALE * b,
                    "witness guard failed",
                )
            origins.update({g: ts[k] for g in gen})
            rows.append(
                {
                    "event": list(ev),
                    "time_numerator": ts[k],
                    "delay_numerator": ts[k] - prev,
                    "denominator": SCALE,
                }
            )
            prev = ts[k]
            s = dst
        return rows, s


def source_from_request(
    p, *, max_sessions=3, max_session_steps=12, allow_bindings=False
):
    """Source-only adapter for finite active import requests. No compiler calls.

    This is not a replacement for the public import validator. Inputs are
    expected to use its certified reference language and checked policy.
    """
    require(
        isinstance(p, dict) and p.get("knowledge_mode") == "active",
        "active request required",
    )
    require(
        not p.get("lifetimes")
        and not p.get("delays")
        and not p.get("outcome_observers")
        and not p.get("compile_stale"),
        "unsupported source options",
    )
    policy = p["key_policy"]
    policy = strict_json(policy) if isinstance(policy, str) else deepcopy(policy)
    policy.setdefault(
        "description", "User-declared initial key ownership and term generation."
    )
    settings = {
        "sessions": p.get("sessions", 1),
        "scenario": p.get("scenario", "honest"),
        "lifetimes": {},
        "delays": {},
        "session_vars": p.get("session_vars", ""),
        "knowledge_mode": "active",
    }
    interpretations = (
        p.get("interpretations") or '{"runs":[{"name":"honest","overrides":[]}]}'
    )
    return Source(
        p["ab"],
        interpretations,
        settings,
        policy,
        max_sessions=max_sessions,
        max_session_steps=max_session_steps,
        allow_bindings=allow_bindings,
    )


def main():
    import argparse, json
    from pathlib import Path

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("request", type=Path)
    ap.add_argument("--max-prefixes", type=int, default=500000)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    src = source_from_request(strict_json(a.request.read_text()))
    try:
        g = src.explore(a.max_prefixes)
    except ValueError as exc:
        if "prefix cap exceeded" not in str(exc):
            raise
        a.output.write_text(
            json.dumps({"status": "unknown", "reason": str(exc)}, indent=2) + "\n"
        )
        return

    def state(s):
        return {
            "phases": [list(p) for p in s.phases],
            "observations": {
                agent: {
                    "terms": sorted(map(render, s.terms[i])),
                    "memory": dict(s.memory[i]),
                }
                for i, agent in enumerate(src.agents)
            },
        }

    # Stable world numbering from deterministic depth-first encounter order.
    ids = {s: i for i, s in enumerate(g["paths"])}
    worlds = []
    for s, (path, cs) in g["paths"].items():
        rows, end = src.witness(path, cs)
        require(end == s, "source witness mismatch")
        worlds.append({"id": ids[s], **state(s), "witness": rows})
    edges = sorted([k, ids[s], list(ev), ids[t]] for k, s, ev, t in g["edges"])
    result = {
        "status": "complete",
        "scope": "Independent source operational graph, active singleton, no bindings; complete feasible positive-delay prefixes, no NTA used. Edges existential at recorded action depth.",
        "source_prefixes": g["prefixes"],
        "guard_checks": g["guard_checks"],
        "infeasible_guards": g["infeasible_guards"],
        "layers": {
            str(k): sorted(ids[s] for s in ss) for k, ss in sorted(g["layers"].items())
        },
        "worlds": worlds,
        "edges": edges,
        "agents": list(src.agents),
        "initial": ids[src.initial],
    }
    a.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
