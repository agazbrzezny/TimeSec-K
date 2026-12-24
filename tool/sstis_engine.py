"""SSTIS Alice--Bob library adapter: verified conversion, bounded TIS/TIIS queries.

Checks are always over exact packaged models. The source protocol library is
not a validated set of epistemic attack models; the current predicate p1 means
the FIRST SEND in the FIRST RUN, rather than protocol acceptance or security.
Local observations use original term-acquisition automata plus passive role
SEND/DELIVER monitors introduced by the catalog builder. The result is a
limited endpoint-observation epistemic *experiment* (no perfect recall claim).
"""

from __future__ import annotations
import hashlib, json, os, subprocess, sys, tempfile, time, threading
from pathlib import Path
from exact_common_finite import exact_check
from sstiis_semantics import verify_split_interleaved
from project_import import model_dir, load_projects
from property_atoms import atoms
from trace_audit import audit_root

HERE = Path(__file__).resolve().parent
LIB = HERE / "sstis_library"
CATALOG = json.loads((LIB / "catalog.json").read_text(encoding="utf-8"))
MODELS = CATALOG["models"]
_timing = LIB / "timing_catalog.json"
if _timing.exists():
    MODELS.update(json.loads(_timing.read_text(encoding="utf-8"))["models"])
_replay = LIB / "replay_catalog.json"
if _replay.exists():
    MODELS.update(json.loads(_replay.read_text(encoding="utf-8"))["models"])
_mixed = LIB / "mixed_catalog.json"
if _mixed.exists():
    MODELS.update(json.loads(_mixed.read_text(encoding="utf-8"))["models"])
_full = LIB / "full_core_catalog.json"
if _full.exists():
    MODELS.update(json.loads(_full.read_text(encoding="utf-8"))["models"])
_kp = LIB / "kp_catalog.json"
if _kp.exists():
    MODELS.update(json.loads(_kp.read_text(encoding="utf-8"))["models"])
_joint = LIB / "kp_joint_catalog.json"
if _joint.exists():
    MODELS.update(json.loads(_joint.read_text(encoding="utf-8"))["models"])
_policy = LIB / "kp_policy_catalog.json"
if _policy.exists():
    MODELS.update(json.loads(_policy.read_text(encoding="utf-8"))["models"])
load_projects(MODELS)
ENGINES = {
    "tis": "smtreach4tis",
    "tiis": "smtreach4tiis",
    "sstiis": "smtreach4tiis",
    "sstis": "smtreach4tis",
}
PROFILES = {
    "kp_message": "Kurkowski–Penczek architecture: finite local product (term sets and optional own decision memory) for each declared agent A/B/I/S",
    "core_decision": "Own local control and decisions in both sessions",
    "core_decoded": "Own control, decisions and decoded challenge comparisons",
    "mixed_decision": "Local progress + A decision; message identity abstracted",
    "mixed_decoded": "Local progress + A decision + decoded challenge comparison",
    "message": "Term-acquisition monitors only",
    "role_flags": "Local SEND/DELIVER events plus term-acquisition flags",
    "role_ages": "Local event flags, term-acquisition, and timed event ages",
    "role_status": "Local events + term acquisition + local freshness decisions",
}
from itertools import combinations
from native_status import EnginesNotBuilt

GROUPS = {"".join(g): g for n in range(1, 5) for g in combinations("ABIS", n)}
QUANTA = ("exact", "1/1000000", "1/2", "1", "2")
QUERIES = {
    "reach",
    "know_good",
    "not_know_good",
    "know_b",
    "not_know_b",
    "everyone",
    "not_everyone",
    "know_i",
    "not_know_i",
    "know_s",
    "not_know_s",
    "distributed",
    "not_distributed",
    "common",
    "not_common",
    "common_depth1",
    "not_common_depth1",
    "common_depth2",
    "not_common_depth2",
}


def compile_query(key: str, group: str) -> tuple[str, str]:
    if key not in QUERIES:
        raise ValueError(
            "Unsupported query template for this SSTIS-derived model. Use the validated location/outcome predicate editor."
        )
    if group not in GROUPS:
        raise ValueError("Unsupported group")
    if key == "reach":
        return "EF(p1)", "Bounded first-SEND progress, no security verdict."
    if key in {
        "common_depth1",
        "not_common_depth1",
        "common_depth2",
        "not_common_depth2",
    }:
        if group != "AB":
            raise ValueError(
                "Bounded C-depth is for group {A,B}; singleton C is already exact K."
            )
        n = "1" if key.endswith("depth1") else "2"
        neg = "~" if key.startswith("not_") else ""
        return (
            f"EF(p1 & {neg}C{n}[A,B](p1))",
            f"Native finite epistemic unfolding C^({n})_{{A,B}} over bounded timed prefixes; "
            "NOT exact common knowledge. No authentication or attack verdict.",
        )

    if key in {
        "know_good",
        "not_know_good",
        "know_b",
        "not_know_b",
        "know_i",
        "not_know_i",
        "know_s",
        "not_know_s",
    }:
        a = (
            "S"
            if "know_s" in key
            else "I" if "know_i" in key else "B" if "know_b" in key else "A"
        )
        neg = "~" if key.startswith("not_") else ""
        return (
            f"EF(p1 & {neg}K[{a}](p1))",
            f"Agent {a}: endpoint observation-based knowledge of the first SEND progress predicate p1.",
        )
    member = ",".join(GROUPS[group])
    neg = "~" if key.startswith("not_") else ""
    op = (
        "E" if key.endswith("everyone") else "D" if key.endswith("distributed") else "C"
    )
    if op == "C" and len(GROUPS[group]) > 1:
        return (
            f"EF(p1 & {neg}C[{member}](p1))",
            "Exact common knowledge on the COMPLETE finite quotient of declared discrete observations at this fixed BMC bound; NOT unbounded dense-time C.",
        )
    return (
        f"EF(p1 & {neg}{op}[{member}](p1))",
        f"{op}_G for group {member}, bounded endpoint observations, p1 = first SEND; no complete protocol security claim.",
    )


def validate(payload: dict) -> tuple[str, str, str, str, str, str]:
    if not isinstance(payload, dict):
        raise ValueError("Invalid payload")
    model = payload.get("model", "")
    engine = payload.get("engine", "tis")
    formula = payload.get("formula", "reach")
    profile = payload.get("profile", "role_flags")
    quantum = payload.get("quantum", "exact")
    group = payload.get("group", "AB")
    if not all(
        isinstance(value, str) and len(value) <= 100
        for value in (model, engine, formula, profile, quantum, group)
    ):
        raise ValueError("Model, engine and query parameters must be short text values")
    if model not in MODELS:
        raise ValueError("Unknown SSTIS model")
    if engine not in ENGINES:
        raise ValueError("Unknown TIS/TIIS semantics")
    if MODELS[model].get("joint_experiment") and engine not in ("tis", "sstis"):
        raise ValueError(
            "Joint-event model requires TIS/SSTIS; select the separate singleton model for TIIS/SSTIIS."
        )
    if profile not in PROFILES or profile not in MODELS[model]["profile_names"]:
        raise ValueError("Observation profile is not available for this compiled model")
    if quantum not in QUANTA:
        raise ValueError("Invalid observation-time grid")
    if quantum != "exact" and profile != "role_ages":
        raise ValueError("Clock quantisation requires role_ages observation profile")
    if group not in GROUPS:
        raise ValueError("Unsupported group")
    if ("I" in GROUPS[group] or formula in ("know_i", "not_know_i")) and not MODELS[
        model
    ].get("kp_experiment"):
        raise ValueError(
            "Intruder I is available only in the finite term-knowledge experiments."
        )
    available = set(
        MODELS[model].get("kp_experiment", {}).get("component_counts", {})
    ) or {"A", "B"}
    if not set(GROUPS[group]) <= available or (
        "know_s" in formula and "S" not in available
    ):
        raise ValueError("Observer absent from model")
    compile_query(formula, group)
    if (
        formula in {"common", "not_common"}
        and len(GROUPS[group]) > 1
        and profile == "role_ages"
    ):
        raise ValueError(
            "Exact C[A,B] requires finite discrete observers; event ages have an infinite observation domain"
        )
    return model, engine, formula, profile, quantum, group


def map_for_group(obs_file: Path, group: str) -> str:
    lines = obs_file.read_text(encoding="utf-8").splitlines()
    comp = {}
    ages = {}
    for line in lines:
        if line.startswith(("A:", "B:", "I:", "S:")):
            agent, details = line.split(":", 1)
            before, sep, after = details.partition("| ages")
            comp[agent] = {int(x) for x in before.split()}
            ages[agent] = set(after.split()) if sep else set()
    if not {"A", "B"} <= set(comp):
        raise ValueError("Incomplete observer map")
    if any(not comp[a] for a in ("A", "B")):
        raise ValueError("Empty agent observation set")
    members = GROUPS[group]
    if not set(members) <= set(comp):
        raise ValueError("Observer absent from model")
    joint = sorted(set().union(*(comp[a] for a in members)))
    joint_ages = sorted(set().union(*(ages[a] for a in members)))
    # The G line in the prebuilt map is AB; replace it if the user chooses A/B.
    retained = [line for line in lines if not line.startswith("G:")]
    g = "G: " + " ".join(str(x) for x in joint)
    if joint_ages:
        g += " | ages " + " ".join(joint_ages)
    return "\n".join(retained + [g]) + "\n"


def solve_sstis(payload: dict, artifact_store: dict, lock: threading.Lock) -> dict:
    model, engine, key, profile, quantum, group = validate(payload)
    entry = MODELS[model]
    root = model_dir(model)
    nta = root / "model.nta"
    obs = root / (profile + ".obs")
    if not nta.is_file() or not obs.is_file():
        raise RuntimeError(
            "SSTIS derived models missing. Run: python3 tool/sstis_library/build_catalog.py"
        )
    contents = nta.read_bytes()
    digest = hashlib.sha256(contents).hexdigest()
    if digest != entry["model_sha256"]:
        raise RuntimeError("Catalog model has changed; rebuild/verify catalog")
    if entry.get("kp_experiment"):
        from kp_finite_knowledge import verify_compiled

        verify_compiled(root, entry)
    if entry.get("replay_experiment"):
        from replay_audit import verify_compiled

        verify_compiled(root, entry)
        if (
            json.loads((root / "observer_metadata.json").read_text())[
                "replay_experiment"
            ]
            != entry["replay_experiment"]
        ):
            raise ValueError("Replay manifest and witness metadata disagree")
    if entry.get("mixed_experiment"):
        from mixed_replay_audit import verify_compiled

        verify_compiled(root, entry)
    if entry.get("full_core_experiment"):
        from full_core_audit import verify_compiled

        verify_compiled(root, entry)
    executable = HERE / "bmc_archive" / "bin" / (ENGINES[engine] + "-K-archive")
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise EnginesNotBuilt()
    query, scope = compile_query(key, group)
    bound = payload.get("bound", entry["bound"])
    chain = bool(
        entry.get("kp_experiment", {}).get("key_policy", {}).get("binding_relays")
    )
    max_bound = (
        40
        if chain and key == "reach"
        else (
            24
            if entry.get("full_core_experiment") or entry.get("kp_experiment")
            else (
                16
                if entry.get("replay_experiment") or entry.get("mixed_experiment")
                else 12
            )
        )
    )
    if type(bound) is not int or not 1 <= bound <= max_bound:
        raise ValueError(f"Bound k must be an integer from 1 to {max_bound}")
    finite_limit = (
        24
        if entry.get("kp_experiment")
        else (
            20
            if entry.get("full_core_experiment")
            else 16 if entry.get("mixed_experiment") else 12
        )
    )
    method = payload.get("analysis_method", "auto")
    if method not in ("auto", "finite"):
        raise ValueError("Unknown analysis method")
    exact_op = {
        "know_good": "KA",
        "not_know_good": "KA",
        "know_b": "KB",
        "not_know_b": "KB",
        "know_i": "KI",
        "not_know_i": "KI",
        "know_s": "KS",
        "not_know_s": "KS",
        "everyone": "E",
        "not_everyone": "E",
        "distributed": "D",
        "not_distributed": "D",
        "common": "C",
        "not_common": "C",
    }.get(key)
    modal_members = (
        tuple(exact_op[1:]) if exact_op and exact_op.startswith("K") else GROUPS[group]
    )
    if method == "finite" and (not entry.get("kp_experiment") or not exact_op):
        raise ValueError(
            "Selectable exact finite method requires a finite term-knowledge model and K/E/D/C query"
        )
    finite_primary = method == "finite" or (
        key in {"common", "not_common"} and len(GROUPS[group]) > 1
    )
    if finite_primary and bound > finite_limit:
        raise ValueError(
            f"Exact finite enumeration supports k <= {finite_limit} for this audited model class."
        )
    if "auth_property" in payload:
        if not entry.get("full_core_experiment") or key != "reach":
            raise ValueError(
                "Authentication correspondences require an audited core model"
            )
        from authentication import solve_auth, property_info, SCOPE

        name = payload["auth_property"]
        info = property_info(name)
        mode = payload.get("depth_mode", "within")
        if mode not in ("exact", "within"):
            raise ValueError("Unknown depth mode")
        observer = map_for_group(obs, group)
        split = (
            verify_split_interleaved(root / "source.nta")
            if engine in ("sstis", "sstiis")
            else None
        )
        x = solve_auth(
            nta,
            executable,
            engine,
            bound,
            mode,
            entry["full_core_experiment"]["policy"],
            name,
            json.loads((root / "observer_metadata.json").read_text()),
            witness=payload.get("trace") is True,
        )
        smt = x.pop("smt")
        solver = x.pop("solver")
        token = hashlib.sha256((smt + str(time.time_ns())).encode()).hexdigest()[:16]
        with lock:
            if len(artifact_store) > 20:
                artifact_store.pop(next(iter(artifact_store)))
            artifact_store[token] = {
                "smt": smt,
                "solver": solver,
                "generator": "Native EF(true) transition encoding + compiled C++ strict-earlier Running/Commit assertion (no extra automata).",
                "observers": observer,
                "formula": info["formula"],
            }
        verdict = {
            "sat": "A bounded "
            + (
                "completion"
                if info["kind"] == "completion"
                else "authentication violation"
            )
            + " witness exists.",
            "unsat": "No "
            + ("completion" if info["kind"] == "completion" else "violation")
            + " witness at the checked "
            + ("depths 0..k" if mode == "within" else "exact depth")
            + ". Not an unbounded guarantee.",
            "unknown": "Incomplete check; no conclusive verdict.",
            "inconsistent": "Independent witness check disagreed; do not use the result.",
        }[x["status"]]
        return {
            **x,
            "engine": engine.upper(),
            "native_backend": ENGINES[engine],
            "model": model,
            "model_label": entry["label"],
            "protocol": entry["source_protocol"],
            "query_key": "authentication",
            "formula": info["formula"],
            "query_scope": SCOPE,
            "bound": bound,
            "depth_mode": mode,
            "group": group,
            "profile": profile,
            "profile_label": PROFILES[profile],
            "quantum": quantum,
            "observer_map": observer,
            "catalog_sha256": digest,
            "timed_variant": entry["timed_variant"],
            "timed_lifetimes": entry["timed_lifetimes"],
            "sstiis_audit": split,
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "artifact": token,
            "interpretation": verdict,
            "full_core_experiment": entry["full_core_experiment"],
        }
    root_atom = payload.get("root_atom", 1)
    target_atom = payload.get("target_atom", root_atom)
    if type(root_atom) is not int or type(target_atom) is not int:
        raise ValueError("Property identifiers must be integers")
    props = atoms(nta)
    if root_atom not in props or target_atom not in props:
        raise ValueError("Proposition absent from model valuation")
    if (
        key in {"common", "not_common"}
        and len(GROUPS[group]) > 1
        and root_atom != target_atom
        and not entry.get("kp_experiment")
    ):
        raise ValueError(
            "Distinct root and target propositions for exact C are currently enabled on finite term-knowledge models."
        )
    query = query.replace("p1", f"p{root_atom}", 1)
    if key != "reach":
        # Replace only the second proposition, never the digits of the root.
        import re

        query = re.sub(r"p1(?=\)\)$)", f"p{target_atom}", query)
    scope = (
        f'Bounded query over p{root_atom}: {props[root_atom]["description"]}'
        + (
            f'; target p{target_atom}: {props[target_atom]["description"]}'
            if key != "reach"
            else ""
        )
        + ". Location predicates are not authentication or attack verdicts."
    )
    sstiis_audit = None
    if engine in ("sstis", "sstiis"):
        base = root / "source.nta"
        if not base.is_file():
            raise RuntimeError("Split-step source missing")
        sstiis_audit = verify_split_interleaved(base)
        if engine == "sstis":
            sstiis_audit["semantics"] = (
                "SSTIS split-step input / native TIS joint-action profile (structural validation only)"
            )
        if entry.get("joint_experiment"):
            sstiis_audit["semantics"] = (
                "Validated split-step singleton source, deterministic joint-event compilation for TIS only."
            )
    depth_mode = payload.get("depth_mode", "exact")
    if depth_mode not in ("exact", "within"):
        raise ValueError("Unknown depth mode")
    if depth_mode == "within":
        if key != "reach" or not (
            entry.get("full_core_experiment") or entry.get("kp_experiment")
        ):
            raise ValueError(
                "All-depth reachability is available only for EF(p) on audited core or finite term-knowledge models"
            )
        from reach_within import check

        observer = map_for_group(obs, group)
        x = check(
            nta,
            executable,
            query,
            engine,
            bound,
            root_atom,
            json.loads((root / "observer_metadata.json").read_text()),
            witness=payload.get("trace") is True,
        )
        smt = x.pop("smt")
        solver = x.pop("solver")
        token = hashlib.sha256((smt + str(time.time_ns())).encode()).hexdigest()[:16]
        with lock:
            if len(artifact_store) > 20:
                artifact_store.pop(next(iter(artifact_store)))
            artifact_store[token] = {
                "smt": smt,
                "solver": solver,
                "generator": "Independent native EF cuts from 0 to k; complete UNSAT only when all cuts are UNSAT",
                "observers": observer,
                "formula": query,
            }
        verdict = {
            "sat": "At least one native prefix satisfies the location predicate. The checked depth is shown separately.",
            "unsat": "Every native cut from 0 through k is UNSAT for this location predicate; not an unbounded safety proof.",
            "unknown": "At least one cut was unresolved or the sweep did not finish; no conclusive result.",
        }[x["status"]]
        if (
            entry.get("kp_experiment")
            and props[root_atom].get("kind") == "term_knowledge"
        ):
            verdict = {
                "sat": "The declared finite term is derivable at some checked depth. For a secret derived by I this is a disclosure witness under the stated assumptions.",
                "unsat": "No derivability witness at any native depth from 0 to k under this finite schedule and key assumptions; not a general protocol secrecy theorem.",
                "unknown": "Incomplete bounded derivability check; no conclusive verdict.",
            }.get(x["status"], verdict)
        return {
            **x,
            "engine": engine.upper(),
            "native_backend": ENGINES[engine],
            "model": model,
            "model_label": entry["label"],
            "protocol": entry["source_protocol"],
            "query_key": key,
            "formula": query,
            "query_scope": f'All native root depths 0..{bound}, proposition p{root_atom}: {props[root_atom]["description"]}. Declared finite model only.',
            "bound": bound,
            "depth_mode": "within",
            "group": group,
            "profile": profile,
            "profile_label": PROFILES[profile],
            "quantum": quantum,
            "observer_map": observer,
            "catalog_sha256": digest,
            "timed_variant": entry["timed_variant"],
            "timed_lifetimes": entry["timed_lifetimes"],
            "sstiis_audit": sstiis_audit,
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "artifact": token,
            "interpretation": verdict,
            "property": props[root_atom],
            "target_property": props[target_atom],
            "full_core_experiment": entry.get("full_core_experiment"),
            "kp_experiment": entry.get("kp_experiment"),
        }
    if finite_primary:
        if quantum != "exact" or profile == "role_ages":
            raise ValueError(
                "Exact bounded epistemic evaluation requires discrete observations, not event ages"
            )
        started = time.monotonic()
        observer = map_for_group(obs, group)
        try:
            outcome = exact_check(
                nta,
                observer,
                engine,
                bound,
                negated=key.startswith("not_"),
                proposition=target_atom,
                root_proposition=root_atom,
                members=modal_members,
                operator=exact_op,
                allow_bound16=bool(entry.get("mixed_experiment")),
                allow_bound20=bool(entry.get("full_core_experiment")),
                allow_bound24=bool(entry.get("kp_experiment")),
            )
        except (RuntimeError, TimeoutError, subprocess.TimeoutExpired, OSError) as exc:
            return {
                "status": "unknown",
                "engine": engine.upper(),
                "native_backend": ENGINES[engine],
                "model": model,
                "model_label": entry["label"],
                "formula": query,
                "query_key": key,
                "query_scope": "Exact finite quotient did not complete; no modal verdict.",
                "bound": bound,
                "group": group,
                "profile": profile,
                "quantum": quantum,
                "observer_map": observer,
                "catalog_sha256": digest,
                "elapsed_s": round(time.monotonic() - started, 3),
                "exact_bounded_common": False,
                "analysis_method": "finite",
                "interpretation": "Incomplete finite enumeration or closure: "
                + str(exc)[:240],
            }
        smt = outcome.pop("smt_for_bound")
        provenance = {
            "quotient_worlds": outcome["worlds"],
            "reachable_classes_per_depth": outcome["per_depth"],
            "all_smt_sha256": outcome["smt_hashes"],
            "closure_result": outcome["closure"],
            "root_index": outcome["root_index"],
            "falsifying_world_index": outcome["falsifying_world_index"],
            "witness_path": outcome["witness_path"],
            "witness_agent_links": outcome["witness_agent_links"],
            "truth_values": outcome["truth_values"],
            "root_proposition": outcome["root_proposition"],
            "proposition": outcome["proposition"],
            "group": outcome["group"],
            "operator": outcome["operator"],
            "independent_relation_check": outcome["independent_relation_check"],
            "sstiis_check": sstiis_audit,
        }
        solver = json.dumps(provenance, indent=2, ensure_ascii=False)
        token = hashlib.sha256((solver + str(time.time_ns())).encode()).hexdigest()[:16]
        with lock:
            if len(artifact_store) > 20:
                artifact_store.pop(next(iter(artifact_store)))
            artifact_store[token] = {
                "smt": smt,
                "solver": solver,
                "generator": "Native EF(true) SMT enumeration of every cut 0..k + exact C++ modal relation evaluation; downloadable SMT is the last depth transition system, not a quantified modal formula. Independent relation matrix checked.",
                "observers": observer,
                "formula": query,
            }
        return {
            "status": outcome["status"],
            "engine": engine.upper(),
            "native_backend": (
                {"sstis": "TIS", "sstiis": "TIIS"}.get(engine, engine.upper())
            ),
            "model": model,
            "model_label": entry["label"],
            "protocol": entry["source_protocol"],
            "query_key": key,
            "formula": query,
            "query_scope": outcome["scope"],
            "bound": bound,
            "group": group,
            "profile": profile,
            "profile_label": PROFILES[profile],
            "quantum": quantum,
            "observer_map": observer,
            "timed_variant": entry["timed_variant"],
            "catalog_sha256": digest,
            "elapsed_s": round(time.monotonic() - started, 3),
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "artifact": token,
            "analysis_method": "finite",
            "exact_bounded_common": exact_op == "C",
            "exact_finite_modal": True,
            "finite_world_classes": outcome["world_count"],
            "finite_components": outcome["component_count"],
            "per_depth": outcome["per_depth"],
            "finite_relation": provenance,
            "sstiis_audit": sstiis_audit,
            "interpretation": "SAT means an eligible root at depth k satisfies the selected modal condition; UNSAT means no such root at that depth. All alternative observation classes from depths 0..k were enumerated by SMT. Native C++ evaluates the relation; a separate relation-matrix oracle agrees. This is not a timed execution trace or an unbounded verdict.",
            "recorded_expected": None,
            "source_coverage": f'Compiled scenario {entry["run"]}; location predicate, not a security verdict.',
            "property": props[root_atom],
            "target_property": props[target_atom],
            "replay_experiment": entry.get("replay_experiment"),
            "mixed_experiment": entry.get("mixed_experiment"),
            "full_core_experiment": entry.get("full_core_experiment"),
            "scenario_target": entry.get("scenario_target"),
            "kp_experiment": entry.get("kp_experiment"),
        }

    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="timesec-sstis-") as td:
        d = Path(td)
        (d / "model.nta").write_bytes(contents)
        (d / "query.efo").write_text(query + "\nend\n", encoding="utf-8")
        observer = map_for_group(obs, group)
        (d / "observers.obs").write_text(observer, encoding="utf-8")
        cmd = [
            str(executable),
            "--only-last",
            "--k-agent-map",
            str(d / "observers.obs"),
        ]
        if quantum != "exact":
            cmd += ["--k-age-quantum", quantum]
        cmd += [str(d / "model"), str(d / "query"), str(bound)]
        trans = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=40)
        if trans.returncode:
            raise RuntimeError(
                "SSTIS native translator failed: "
                + (trans.stdout + trans.stderr)[-1500:]
            )
        smtfile = d / f"model-k{bound}.smt"
        if not smtfile.is_file():
            raise RuntimeError("SSTIS model did not emit SMT-LIB")
        smt = smtfile.read_text(encoding="utf-8")
        solverfile = d / "z3-output.txt"
        sr = subprocess.run(
            [
                sys.executable,
                str(HERE / "solver_worker.py"),
                str(smtfile),
                str(solverfile),
            ]
            + (["--witness"] if payload.get("trace") is True else []),
            cwd=td,
            capture_output=True,
            text=True,
            timeout=42,
        )
        if sr.returncode:
            raise RuntimeError(
                "Z3 returned an error: " + (sr.stdout + sr.stderr)[-1200:]
            )
        output = json.loads(sr.stdout.strip().splitlines()[-1])
        status = output["status"]
        solver = solverfile.read_text(encoding="utf-8", errors="replace")
        witness_audit = audit_root(
            nta,
            output.get("root_witness"),
            engine,
            root_atom,
            json.loads((root / "observer_metadata.json").read_text(encoding="utf-8")),
        )
        if witness_audit:
            output["witness_note"] = (
                witness_audit["scope"] + " " + witness_audit.get("reason", "")
            ).strip()
            if witness_audit["status"] != "validated":
                output["root_witness"] = None
        token = hashlib.sha256((smt + str(time.time_ns())).encode()).hexdigest()[:16]
        with lock:
            if len(artifact_store) > 20:
                artifact_store.pop(next(iter(artifact_store)))
            artifact_store[token] = {
                "smt": smt,
                "solver": solver,
                "generator": trans.stdout + "\n" + trans.stderr,
                "observers": observer,
                "formula": query,
            }
        crosscheck = None
        # Optional independent exact finite check for the audited reduced
        # models, same-atom modal properties. It does NOT turn native UNKNOWN
        # into SAT/UNSAT under the native encoding.
        if exact_op and (
            entry.get("kp_experiment")
            or (entry.get("mixed_experiment") and root_atom == target_atom)
        ):
            try:
                x = exact_check(
                    nta,
                    observer,
                    engine,
                    bound,
                    negated=key.startswith("not_"),
                    proposition=target_atom,
                    root_proposition=root_atom,
                    members=modal_members,
                    allow_bound16=bool(entry.get("mixed_experiment")),
                    allow_bound24=bool(entry.get("kp_experiment")),
                    operator=exact_op,
                )
                esmt = x.pop("smt_for_bound")
                et = hashlib.sha256((esmt + str(time.time_ns())).encode()).hexdigest()[
                    :16
                ]
                crosscheck = {
                    "status": x["status"],
                    "operator": exact_op,
                    "world_count": x["world_count"],
                    "scope": x["scope"],
                    "agrees": None if status == "unknown" else status == x["status"],
                    "artifact": et,
                    "independent_relation_check": x["independent_relation_check"],
                    "group": x["group"],
                }
                with lock:
                    if len(artifact_store) > 20:
                        artifact_store.pop(next(iter(artifact_store)))
                    artifact_store[et] = {
                        "smt": esmt,
                        "solver": json.dumps(x, indent=2),
                        "generator": "Complete finite SMT quotient and native C++ relation evaluation",
                        "observers": observer,
                        "formula": query,
                    }
            except (
                RuntimeError,
                ValueError,
                OSError,
                TimeoutError,
                subprocess.TimeoutExpired,
            ) as exc:
                crosscheck = {
                    "status": "unavailable",
                    "scope": "Independent finite check did not complete: "
                    + str(exc)[:180],
                }
        discrete = None
        if entry.get("full_core_experiment") and key in ("not_know_good", "not_know_b"):
            from core_discrete_check import check as discrete_check

            discrete = discrete_check(
                nta,
                observer,
                root_atom,
                target_atom,
                "A" if key == "not_know_good" else "B",
            )
            if status == "sat" and discrete["status"] == "no_counterpair":
                status = "inconsistent"
        paired = None
        # A separate, fixed-cut check of a specific alternative pair. This
        # supplements (never replaces) the native quantified modal verdict.
        detail = entry.get("mixed_experiment")
        if entry.get("full_core_experiment", {}).get("policy") == "age":
            detail = {
                "policy": "freshness_only",
                "properties": {
                    "matched_accept_atom": entry["full_core_experiment"]["properties"][
                        "a_matching"
                    ]
                },
            }
        if (
            detail
            and detail["policy"] == "freshness_only"
            and key == "not_know_good"
            and root_atom
            == target_atom
            == int(detail["properties"]["matched_accept_atom"][1:])
            and payload.get("trace") is True
        ):
            try:
                with tempfile.TemporaryDirectory(
                    prefix="timesec-pair-result-"
                ) as pair_dir:
                    run_pair = subprocess.run(
                        [
                            sys.executable,
                            str(HERE / "mixed_pair.py"),
                            str(root),
                            profile,
                            engine,
                            str(bound),
                            pair_dir,
                        ],
                        capture_output=True,
                        text=True,
                        timeout=32,
                    )
                    if run_pair.returncode:
                        raise RuntimeError("Pair solver did not complete")
                    pd = Path(pair_dir)
                    paired = json.loads((pd / "pair.json").read_text())
                    psmt = (pd / "pair.smt2").read_text()
                    praw = (pd / "pair_solver.txt").read_text()
                    pt = hashlib.sha256(
                        (psmt + str(time.time_ns())).encode()
                    ).hexdigest()[:16]
                    with lock:
                        if len(artifact_store) > 20:
                            artifact_store.pop(next(iter(artifact_store)))
                        artifact_store[pt] = {
                            "smt": psmt,
                            "solver": praw,
                            "generator": "Two copies of native EF(true) transition encoding; equality of A endpoint projections; root states match / mismatch.",
                            "observers": observer,
                            "formula": "Fixed-cut honest/replay counterpair",
                        }
                    paired["artifact"] = pt
            except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
                paired = {
                    "status": "unavailable",
                    "scope": "Independent fixed-cut counterpair could not be completed; original modal verdict unchanged.",
                }
        verdict = (
            "A bounded witness satisfies this bounded location-property query. This is NOT a verified attack or protocol authentication."
            if status == "sat"
            else (
                "No satisfying location-property witness found at this bound and observation profile; NOT a proof of protocol security."
                if status == "unsat"
                else "SMT solver could not decide this bounded location-property query."
            )
        )
        if (
            entry.get("kp_experiment")
            and key == "reach"
            and props[root_atom].get("kind") == "term_knowledge"
        ):
            verdict = {
                "sat": "The declared finite term is derivable by the selected agent at a bounded endpoint. For agent I and a secret, this is a disclosure witness under the stated assumptions.",
                "unsat": "No derivability witness at this exact depth; use every depth through k for bounded secrecy. Not a general Dolev–Yao security theorem.",
                "unknown": "No conclusive bounded derivability verdict.",
            }.get(status, verdict)
        if status == "inconsistent":
            verdict = "Native SAT conflicts with complete discrete overapproximation; no reliable verification verdict."
        if crosscheck and crosscheck.get("agrees") is False:
            verdict = "Native modal encoding and exact finite check DISAGREE; no reliable verification verdict. Inspect both artifacts."
            status = "inconsistent"
        return {
            "status": status,
            "engine": engine.upper(),
            "native_backend": (
                {"sstis": "TIS", "sstiis": "TIIS"}.get(engine, engine.upper())
            ),
            "model": model,
            "model_label": entry["label"],
            "protocol": entry["source_protocol"],
            "query_key": key,
            "formula": query,
            "query_scope": scope,
            "bound": bound,
            "group": group,
            "common_depth": (
                1 if key.endswith("depth1") else 2 if key.endswith("depth2") else None
            ),
            "profile": profile,
            "profile_label": PROFILES[profile],
            "quantum": quantum,
            "observer_map": observer,
            "timed_variant": entry["timed_variant"],
            "timed_lifetimes": entry["timed_lifetimes"],
            "sstiis_audit": sstiis_audit,
            "catalog_sha256": digest,
            "property": props[root_atom],
            "target_property": props[target_atom],
            "elapsed_s": round(time.monotonic() - start, 3),
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "artifact": token,
            "interpretation": verdict,
            "recorded_expected": None,
            "source_coverage": f"SSTIS sources: {entry['scenario_count']} JSON scenarios documented; only {entry['run']} used to build this model. No claim that all attacks have been re-verified.",
            "replay_experiment": entry.get("replay_experiment"),
            "mixed_experiment": entry.get("mixed_experiment"),
            "full_core_experiment": entry.get("full_core_experiment"),
            "scenario_target": entry.get("scenario_target"),
            "finite_crosscheck": crosscheck,
            "paired_witness": paired,
            "discrete_overapproximation": discrete,
            "kp_experiment": entry.get("kp_experiment"),
            "root_witness": output.get("root_witness"),
            "witness_note": output.get("witness_note"),
            "witness_audit": witness_audit,
        }
