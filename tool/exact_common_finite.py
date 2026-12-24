#!/usr/bin/env python3
"""Exhaustive finite endpoint-observation quotient of bounded TIS/TIIS paths.

This is exact common knowledge on the quotient of ALL reachable prefixes of
length <= k with finite, discrete A/B/I/S observations and two location propositions.
It is NOT exact common knowledge on unbounded dense-time runs, and deliberately
rejects real-valued age/clock observations or arbitrary epistemic formulas.
The closure itself is computed by a separate compiled C++ executable.
"""

from __future__ import annotations
import ctypes, ctypes.util, hashlib, json, re, subprocess, tempfile, time
from pathlib import Path
from native_status import EnginesNotBuilt

TOOL = Path(__file__).resolve().parent
ARCHIVE = TOOL / "bmc_archive/bin"
CHECKER = TOOL / "bmc_archive/bin/common-knowledge-exact"
ENGINES = {
    "tis": "smtreach4tis-K-archive",
    "tiis": "smtreach4tiis-K-archive",
    "sstiis": "smtreach4tiis-K-archive",
    "sstis": "smtreach4tis-K-archive",
}
MAX_WORLD_CLASSES = 300
MAX_TOTAL_SECONDS = 100


def valuations(text: str, proposition: int) -> list[tuple[int, int]]:
    """Return (0-based automaton, local location) carrying the proposition."""
    found = []
    automaton = -1
    in_valuation = False
    for raw in text.splitlines():
        s = raw.split("#", 1)[0].strip()
        if s == "automaton":
            automaton += 1
            in_valuation = False
        elif s == "valuation":
            in_valuation = True
        elif s == "end" and in_valuation:
            in_valuation = False
        elif in_valuation and re.fullmatch(r"\d+(?:\s+\d+)+", s):
            v = [int(x) for x in s.split()]
            if proposition in v[1:]:
                found.append((automaton, v[0]))
    if not found:
        raise ValueError(
            f"Proposition p{proposition} is absent from the model valuation"
        )
    return found


def read_observers(obs: str, members=("A", "B")):
    agents = {}
    for raw in obs.splitlines():
        s = raw.split("#", 1)[0].strip()
        if not s:
            continue
        agent, sep, desc = s.partition(":")
        if sep and agent.strip() in members:
            if "| ages" in desc:
                raise ValueError(
                    "Exact C is unavailable for continuous or quantized age observations; select message or role_flags"
                )
            nums = tuple(sorted(set(map(int, desc.split()))))
            if not nums:
                raise ValueError("Empty observer projection")
            if agent.strip() in agents:
                raise ValueError("Repeated observer declaration")
            agents[agent.strip()] = nums
    if set(agents) != set(members):
        raise ValueError("Missing requested observation map")
    return agents


class PersistentZ3:
    def __init__(self):
        name = ctypes.util.find_library("z3")
        if not name:
            raise RuntimeError("libz3 is unavailable")
        z = ctypes.CDLL(name)
        z.Z3_mk_config.restype = ctypes.c_void_p
        z.Z3_mk_context.argtypes = [ctypes.c_void_p]
        z.Z3_mk_context.restype = ctypes.c_void_p
        z.Z3_eval_smtlib2_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        z.Z3_eval_smtlib2_string.restype = ctypes.c_char_p
        z.Z3_del_context.argtypes = [ctypes.c_void_p]
        z.Z3_del_config.argtypes = [ctypes.c_void_p]
        self.z = z
        self.cfg = z.Z3_mk_config()
        self.ctx = z.Z3_mk_context(self.cfg)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.z.Z3_del_context(self.ctx)
        self.z.Z3_del_config(self.cfg)

    def query(self, s):
        data = self.z.Z3_eval_smtlib2_string(self.ctx, s.encode("utf-8"))
        return data.decode("utf-8", errors="replace") if data else ""


def enumerated_quotient(
    nta: Path,
    obs: str,
    engine: str,
    bound: int,
    proposition: int = 1,
    timeout_s: int = MAX_TOTAL_SECONDS,
    root_depth: int | None = None,
    allow_bound16: bool = False,
    allow_bound20: bool = False,
    *,
    members=("A", "B"),
    root_proposition: int | None = None,
    allow_bound24: bool = False,
):
    if (
        not members
        or len(set(members)) != len(members)
        or not set(members) <= set("ABIS")
    ):
        raise ValueError("Invalid observer group")
    if root_proposition is None:
        root_proposition = proposition
    if engine not in ENGINES:
        raise ValueError("Unknown engine")
    if not isinstance(bound, int) or not 0 <= bound <= (
        24 if allow_bound24 else 20 if allow_bound20 else 16 if allow_bound16 else 12
    ):
        raise ValueError("Unsafe or unsupported BMC bound")
    if root_depth is None:
        root_depth = bound
    if not 0 <= root_depth <= bound:
        raise ValueError("Root depth must be within the BMC bound")
    start = time.monotonic()
    model = nta.read_text(encoding="utf-8")
    if "# TIMESEC_K_JOINT_ACTIONS_TIS_ONLY" in model and engine not in ("tis", "sstis"):
        raise ValueError("Joint-event model requires TIS/SSTIS, not TIIS/SSTIIS")
    observers = read_observers(obs, members)
    p_locations = valuations(model, proposition)
    q_locations = valuations(model, root_proposition)
    union = sorted(set().union(*(observers[a] for a in members)))
    if min(union) < 0:
        raise ValueError("Invalid observer component")
    total_components = sum(
        1 for line in model.splitlines() if line.split("#", 1)[0].strip() == "automaton"
    )
    if max(union) >= total_components:
        raise ValueError("Observer component outside the model")
    merged = {}
    per_depth = {}
    smt_hashes = {}
    last_smt = ""
    with tempfile.TemporaryDirectory(prefix="timesec-exact-") as td:
        wd = Path(td)
        (wd / "model.nta").write_text(model, encoding="utf-8")
        (wd / "query.efo").write_text("EF(true)\nend\n", encoding="utf-8")
        for depth in range(bound + 1):
            if time.monotonic() - start > timeout_s:
                raise TimeoutError(
                    "Exact finite quotient enumeration time limit reached; no verdict"
                )
            cmd = [
                str(ARCHIVE / ENGINES[engine]),
                "--only-last",
                str(wd / "model"),
                str(wd / "query"),
                str(depth),
            ]
            p = subprocess.run(
                cmd, cwd=td, encoding="utf-8", capture_output=True, timeout=18
            )
            if p.returncode:
                raise RuntimeError(
                    "Native BMC SMT emission failed: " + (p.stderr + p.stdout)[-900:]
                )
            smt = (wd / f"model-k{depth}.smt").read_text(encoding="utf-8")
            smt_hashes[str(depth)] = hashlib.sha256(smt.encode()).hexdigest()
            if depth == bound:
                last_smt = smt
            if not smt.rstrip().endswith("(check-sat)"):
                raise RuntimeError("Unexpected native SMT file ending")
            smt = smt.rsplit("(check-sat)", 1)[0]
            p_expr = (
                "(or "
                + " ".join(f"(= w_0_{depth}_{i} {loc})" for i, loc in p_locations)
                + ")"
            )
            q_expr = (
                "(or "
                + " ".join(f"(= w_0_{depth}_{i} {loc})" for i, loc in q_locations)
                + ")"
            )
            names = [f"w_0_{depth}_{i}" for i in union] + ["epistemic_p", "epistemic_q"]
            clauses = f"(declare-const epistemic_p Bool)\n(assert (= epistemic_p {p_expr}))\n(declare-const epistemic_q Bool)\n(assert (= epistemic_q {q_expr}))\n"
            reached = 0
            with PersistentZ3() as z:
                res = z.query(smt + "\n" + clauses + "\n(set-option :timeout 7000)\n")
                if "error" in res.lower():
                    raise RuntimeError(
                        "Z3 could not parse the generated native SMT: " + res[-600:]
                    )
                while True:
                    if time.monotonic() - start > timeout_s:
                        raise TimeoutError(
                            "Exact finite quotient enumeration time limit reached; no verdict"
                        )
                    out = z.query("(check-sat)\n")
                    status = out.strip().splitlines()[0] if out.strip() else ""
                    if status == "unsat":
                        break
                    if status != "sat":
                        raise RuntimeError(
                            "Exact quotient is incomplete (Z3 "
                            + status
                            + "): "
                            + out[-400:]
                        )
                    out = z.query("(get-value (" + " ".join(names) + "))\n")
                    pairs = re.findall(
                        r"\((w_0_\d+_\d+|epistemic_p|epistemic_q)\s+(true|false|-?\d+)\)",
                        out,
                    )
                    values = {name: val for name, val in pairs}
                    if set(values) != set(names):
                        raise RuntimeError(
                            "Cannot extract all discrete location valuations: "
                            + out[-650:]
                        )
                    locs = {i: int(values[f"w_0_{depth}_{i}"]) for i in union}
                    p_true = values["epistemic_p"] == "true"
                    q_true = values["epistemic_q"] == "true"
                    sig = (tuple(locs[i] for i in union), p_true, q_true)
                    rec = merged.setdefault(
                        sig,
                        {
                            **{
                                a: tuple(locs[i] for i in observers[a]) for a in members
                            },
                            "p": p_true,
                            "q": q_true,
                            "depths": set(),
                        },
                    )
                    rec["depths"].add(depth)
                    reached += 1
                    if len(merged) > MAX_WORLD_CLASSES:
                        raise RuntimeError(
                            "Finite quotient exceeds cap; no exact C verdict"
                        )
                    block = [f"(= w_0_{depth}_{i} {locs[i]})" for i in union]
                    block.append(
                        "(= epistemic_p " + ("true" if p_true else "false") + ")"
                    )
                    block.append(
                        "(= epistemic_q " + ("true" if q_true else "false") + ")"
                    )
                    z.query("(assert (not (and " + " ".join(block) + ")))\n")
            per_depth[str(depth)] = reached
    worlds = [
        {
            "id": i,
            **{a: ",".join(map(str, rec[a])) for a in members},
            "p": rec["p"],
            "q": rec["q"],
            "root": root_depth in rec["depths"],
            "depths": sorted(rec["depths"]),
        }
        for i, rec in enumerate(merged.values())
    ]
    if not worlds:
        raise RuntimeError("Empty bounded reachability universe")
    return {
        "worlds": worlds,
        "per_depth": per_depth,
        "model_sha256": hashlib.sha256(model.encode()).hexdigest(),
        "elapsed_s": time.monotonic() - start,
        "smt_hashes": smt_hashes,
        "smt_for_bound": last_smt,
        "bound": bound,
        "root_depth": root_depth,
        "group": list(members),
        "proposition": "p" + str(proposition),
        "root_proposition": "p" + str(root_proposition),
    }


def evaluate_worlds(worlds, members, operator="C", negated=False):
    """Native C++ evaluation. Root eligibility uses q, not target truth p.

    This is exact only when worlds is a complete quotient; callers must
    establish that independently (enumerated_quotient checks every cut).
    """
    if not CHECKER.is_file():
        raise EnginesNotBuilt()
    inp = (
        "\n".join(
            "\t".join(
                [
                    str(int(w["p"])),
                    str(int(w["root"] and w.get("q", w["p"]))),
                    *[w[a] for a in members],
                ]
            )
            for w in worlds
        )
        + "\n"
    )
    p = subprocess.run(
        [
            str(CHECKER),
            "--negated" if negated else "--positive",
            "--operator",
            operator,
            "--agents",
            ",".join(members),
            "--eligible-root",
        ],
        input=inp,
        text=True,
        capture_output=True,
        timeout=12,
    )
    if p.returncode:
        raise RuntimeError("Native finite modal evaluation failed: " + p.stderr[-900:])
    result = json.loads(p.stdout)
    # Verify the graph witness and verdict against a separate relation-matrix
    # oracle, not the C++ traversal. This also checks false roots q & not p.
    from finite_relation_oracle import evaluate

    check = evaluate(worlds, members, operator, negated)
    if (
        result["truth_values"] != check["truth_values"]
        or result["exists_root"] != check["exists_root"]
    ):
        raise RuntimeError(
            "Independent finite relation matrix disagrees with native evaluator"
        )
    if result["exists_root"] and result["root_index"] not in check["eligible_roots"]:
        raise RuntimeError("Native finite evaluator returned an ineligible root")
    path = result["witness_path"]
    links = result["witness_agent_links"]
    if negated and result["exists_root"]:
        if (
            not path
            or path[0] != result["root_index"]
            or path[-1] != result["falsifying_world_index"]
            or worlds[path[-1]]["p"]
            or len(links) != len(path) - 1
        ):
            raise RuntimeError("Malformed epistemic witness path")
        for i, j, link in zip(path, path[1:], links):
            if not set(link.split("&")) <= set(members) or not all(
                worlds[i][a] == worlds[j][a] for a in link.split("&")
            ):
                raise RuntimeError("Invalid indistinguishability witness edge")
        if operator == "D" and (
            len(links) != 1 or set(links[0].split("&")) != set(members)
        ):
            raise RuntimeError("Distributed-knowledge witness must match every member")
        if operator != "C" and len(links) != 1:
            raise RuntimeError("Non-closure witness is not a direct relation edge")
        if operator.startswith("K") and links != [
            operator[1:] if len(operator) > 1 else members[0]
        ]:
            raise RuntimeError("Individual-knowledge witness uses wrong observer")
    result["independent_relation_check"] = "validated"
    return result


def exact_check(
    nta: Path,
    obs: str,
    engine: str,
    bound: int,
    negated: bool = False,
    proposition: int = 1,
    root_depth: int | None = None,
    allow_bound16: bool = False,
    operator: str = "C",
    allow_bound20: bool = False,
    *,
    members=("A", "B"),
    root_proposition: int | None = None,
    allow_bound24: bool = False,
):
    data = enumerated_quotient(
        nta,
        obs,
        engine,
        bound,
        proposition,
        root_depth=root_depth,
        allow_bound16=allow_bound16,
        allow_bound20=allow_bound20,
        members=members,
        root_proposition=root_proposition,
        allow_bound24=allow_bound24,
    )
    outcome = evaluate_worlds(data["worlds"], members, operator, negated)
    data.update(outcome)
    op_text = (
        ("K[" + operator[1:] + "]")
        if operator.startswith("K") and len(operator) > 1
        else operator + "[" + ",".join(members) + "]"
    )
    root = data["root_proposition"]
    data["formula"] = (
        f"EF({root} & " + ("~" if negated else "") + f"{op_text}(p{proposition}))"
    )
    data["engine"] = engine.upper()
    data["status"] = "sat" if outcome["exists_root"] else "unsat"
    data["scope"] = (
        f"EXACT {op_text} on exhaustive finite quotient of endpoint DISCRETE observations and both proposition truth values, for ALL native bounded prefixes <=k; roots at selected depth. Independently checked relation matrix. NOT exact for dense real-valued age observations nor unbounded protocol executions."
    )
    return data
