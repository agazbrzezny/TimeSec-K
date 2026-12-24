"""Validated finite KP import for user-supplied Alice--Bob reference schedules.

The caller publishes the staging directory atomically only on success. Never
accept raw NTA, executable inputs, or an active override in this path.
"""

from __future__ import annotations
import hashlib, json, re, subprocess, sys
from pathlib import Path
from kp_finite_knowledge import parse_protoc, policy_parameters
from scenario_tools import parse_nta
from sstiis_semantics import verify_split_interleaved

HERE = Path(__file__).resolve().parent
LIB = HERE / "sstis_library"
ATOM = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:#\d{1,2})?-?")
FIELDS = {
    "agents",
    "public",
    "inverses",
    "initial",
    "extra_generation",
    "timed_generation",
    "target_term",
    "description",
    "delivery_choices",
    "receiver_checks",
    "observe_receiver_decisions",
    "receiver_deadlines",
    "received_term_max_age",
    "receiver_timing_observations",
    "receiver_bindings",
    "binding_relays",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON member: " + key)
        obj[key] = value
    return obj


def term_list(items, field):
    if (
        not isinstance(items, list)
        or len(items) > 80
        or any(
            not isinstance(x, str) or len(x) > 80 or not ATOM.fullmatch(x)
            for x in items
        )
    ):
        raise ValueError(field + ": expected a list of at most 80 atomic term names")
    if len(set(items)) != len(items):
        raise ValueError(field + ": duplicate term")
    return items


def validate_policy(raw, roles, sessions, steps):
    if not isinstance(raw, str) or not 0 < len(raw.encode("utf-8")) <= 65536:
        raise ValueError("Key policy must be 1–64 KiB of JSON text")
    try:
        p = json.loads(raw, object_pairs_hook=unique_object)
    except (json.JSONDecodeError, RecursionError) as e:
        raise ValueError("Invalid key policy JSON") from e
    if isinstance(p, dict) and "binding_ends" in p:
        raise ValueError(
            "Explicit binding segments require Timed Epistemic Lab; legacy NTA translation is not implemented"
        )
    if (
        not isinstance(p, dict)
        or set(p) - FIELDS
        or not FIELDS
        - {
            "description",
            "delivery_choices",
            "receiver_checks",
            "observe_receiver_decisions",
            "receiver_deadlines",
            "received_term_max_age",
            "receiver_timing_observations",
            "receiver_bindings",
            "binding_relays",
        }
        <= set(p)
    ):
        raise ValueError(
            "Policy requires agents, public, inverses, initial, extra_generation, timed_generation, target_term; optional description, delivery_choices, receiver_checks, observe_receiver_decisions, receiver_deadlines, received_term_max_age, receiver_timing_observations receiver_bindings and binding_relays"
        )
    agents = ["A", "B", "I", "S"] if "S" in roles else ["A", "B", "I"]
    if not roles <= {"A", "B", "S"} or p["agents"] != agents:
        raise ValueError(
            "Reference schedule supports A/B and optional S; agents must be A,B,I or A,B,I,S in that order"
        )
    term_list(p["public"], "public")
    inv = p["inverses"]
    if not isinstance(inv, dict):
        raise ValueError("inverses must be an object")
    term_list(list(inv), "inverse keys")
    if any(
        not isinstance(v, str) or not ATOM.fullmatch(v) or len(v) > 80
        for v in inv.values()
    ):
        raise ValueError("Invalid inverse key value")
    initial = p["initial"]
    if not isinstance(initial, dict) or set(initial) != set(agents):
        raise ValueError("Declare an initial inventory for every agent")
    for a, x in initial.items():
        term_list(x, "initial." + a)
    for f in ("timed_generation", "extra_generation"):
        gen = p[f]
        if not isinstance(gen, dict) or len(gen) > sessions * steps:
            raise ValueError(f + " must map session:step to terms")
        for k, items in gen.items():
            if not re.fullmatch(r"[1-9]\d?:[1-9]\d?", k):
                raise ValueError(f + ": invalid session:step " + k)
            sid, step = map(int, k.split(":"))
            if sid > sessions or step > steps:
                raise ValueError(f + ": event outside selected schedule")
            term_list(items, f + "." + k)
    target = p["target_term"]
    if not isinstance(target, str) or not ATOM.fullmatch(target) or len(target) > 80:
        raise ValueError(
            "target_term must be an atomic term name, with #session where applicable"
        )
    desc = p.get(
        "description", "User-declared initial key ownership and term generation."
    )
    if not isinstance(desc, str) or len(desc) > 500 or any(ord(c) < 32 for c in desc):
        raise ValueError("Invalid policy description")
    p["description"] = desc
    if "delivery_choices" in p:
        from kp_active_delivery import validate_choices

        validate_choices(p["delivery_choices"], sessions, steps)
    if "receiver_checks" in p:
        checks = p["receiver_checks"]
        if (
            not isinstance(checks, dict)
            or not checks
            or not set(checks) <= set(p.get("delivery_choices", {}))
            or any(
                not isinstance(v, str) or v not in ("ciphertext_shape", "session_nonce")
                for v in checks.values()
            )
        ):
            raise ValueError(
                "receiver_checks requires declared active delivery slots and valid rules"
            )
    if "observe_receiver_decisions" in p:
        if type(p["observe_receiver_decisions"]) is not bool or not p.get(
            "receiver_checks"
        ):
            raise ValueError(
                "observe_receiver_decisions must be boolean and requires receiver_checks"
            )
    from kp_receiver_deadlines import validate_policy as validate_deadlines

    validate_deadlines(p)
    from kp_received_age import validate_policy as validate_age

    validate_age(p)
    from kp_timing_observations import validate_policy as validate_timing_observations

    validate_timing_observations(p)
    from kp_receiver_binding import validate_policy as validate_bindings

    validate_bindings(p)
    policy_parameters(p)  # checks key involution, explicit owners and public identities
    return p


def run_checked(cmd, timeout):
    x = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=HERE)
    if x.returncode:
        last = (x.stderr.strip() or x.stdout.strip()).splitlines()
        raise ValueError(
            "Finite model compilation failed: "
            + (last[-1][:600] if last else "compiler returned a nonzero exit status")
        )


def compile_project(
    stage,
    final,
    key,
    name,
    steps,
    roles,
    sessions,
    bound,
    run,
    scenario_count,
    lifetimes,
    delays,
    session_vars,
    mode,
    raw_policy,
):
    if mode not in ("singleton", "joint", "active"):
        raise ValueError("Unknown finite compilation mode")
    if len(steps) * sessions > 12 or (
        mode == "joint" and (sessions > 2 or len(steps) > 6)
    ):
        raise ValueError(
            "Interactive finite import: at most 12 session-steps; joint mode at most 2 sessions and 6 steps per session"
        )
    p = validate_policy(raw_policy, roles, sessions, len(steps))
    if ("delivery_choices" in p) != (mode == "active"):
        raise ValueError(
            "Active mode requires delivery_choices; other modes must omit them"
        )
    if mode == "active" and (
        sessions > 3 or len(steps) > 6 or lifetimes or delays or p["timed_generation"]
    ):
        raise ValueError(
            "Active mode supports 1–3 sessions, up to 6 steps each and 12 session-steps total; use receiver_deadlines or received_term_max_age instead of generic lifetimes or delays"
        )
    from kp_source_normalization import reference, audit as audit_source

    settings = {
        "sessions": sessions,
        "scenario": run,
        "lifetimes": lifetimes,
        "delays": delays,
        "session_vars": session_vars,
    }
    # Fail before invoking the inherited converter on ambiguous declarations.
    reference(
        (stage / "protocol.ab").read_text(),
        (stage / "interpretations.json").read_text(),
        settings,
        p,
    )
    (stage / "key_policy.json").write_text(raw_policy, encoding="utf-8")
    src = stage / "source.protoc"
    life = ";".join(f"{k}:{v}" for k, v in lifetimes.items())
    delay = ";".join(f"{k}:{v}" for k, v in delays.items())
    run_checked(
        [
            sys.executable,
            str(LIB / "converters" / "ab_to_protoc_verified_candidate.py"),
            str(stage / "protocol.ab"),
            "--interpretations",
            str(stage / "interpretations.json"),
            "--k",
            str(sessions),
            "--only-runs",
            run,
            "--ticket-lifetimes",
            life,
            "--delays",
            delay,
            "--session-vars",
            session_vars,
            "--all-sessions",
            "--no-inferred-aliases",
            "--output",
            str(src),
        ],
        20,
    )
    source_certificate = audit_source(stage, settings, p)
    cert = stage / "source_normalization_audit.json"
    cert.write_text(json.dumps(source_certificate, indent=2, sort_keys=True) + "\n")
    runs = parse_protoc(str(src))
    if len(runs) != sessions or any(len(r.steps) != len(steps) for r in runs):
        raise ValueError("Converted schedule has unexpected session/step count")
    timed = {f"{s.sid}:{s.step}": sorted(s.G) for r in runs for s in r.steps if s.G}
    expected = {k: sorted(v) for k, v in p["timed_generation"].items() if v}
    if timed != expected:
        raise ValueError(
            "Explicit timed_generation disagrees with converter output. Expected by converter: "
            + json.dumps(timed, sort_keys=True)
        )
    # The validated/canonical policy is passed separately from the preserved input.
    checked = stage / "checked_policy.json"
    checked.write_text(json.dumps(p, indent=2) + "\n")
    out = stage / "compiled"
    run_checked(
        [
            sys.executable,
            str(HERE / "compile_kp_policy.py"),
            "--protoc",
            str(src),
            "--policy",
            str(checked),
            "--mode",
            mode,
            "--output",
            str(out),
        ],
        45,
    )
    for f in (
        "model.nta",
        "source.nta",
        "model.protoc",
        "kp_message.obs",
        "observer_metadata.json",
        "local_audit.json",
    ):
        if (out / f).stat().st_size > 1500000:
            raise ValueError("Compiled artifact exceeds 1.5 MB interactive limit: " + f)
        (out / f).replace(stage / f)
    import shutil

    shutil.rmtree(out)
    meta = json.loads((stage / "observer_metadata.json").read_text())
    kp = meta["kp_knowledge"]
    props = kp["properties"]
    target = props.get("I:" + p["target_term"])
    if not target:
        raise ValueError(
            "target_term is not an exposed symbolic term proposition in this schedule; use a session-indexed atom"
        )
    audit = json.loads((stage / "local_audit.json").read_text())
    if audit.get("status") != "validated":
        raise ValueError(
            "Independent local transition audit did not validate the compilation"
        )
    serial = (stage / "source.nta").read_text()
    model = (stage / "model.nta").read_text()
    split = verify_split_interleaved(serial)
    if split["participating_execution_automata"] != sessions or split[
        "phase_pairs"
    ] != sessions * len(steps):
        raise ValueError("Split-step validation lost a session or message step")
    from property_atoms import atoms

    completion = {}
    for number, prop in atoms(stage / "model.nta").items():
        for loc in prop["locations"]:
            if (
                prop["kind"] == "execution"
                and 1 <= loc["component"] <= sessions
                and loc["location"] == 2 * len(steps)
            ):
                completion[str(loc["component"])] = "p" + str(number)
    if len(completion) != sessions:
        raise ValueError("Missing normal completion proposition")
    warning = "User-declared finite key policy; reference schedule only. Check normal completion before interpreting UNSAT as confidentiality; a blocked execution can make the query vacuous. No arbitrary attacker, authentication or unbounded security verdict."
    if mode == "active":
        warning = "Explicit finite delivery alternatives; a matching ground term resumes the reference schedule. Suppression and unmatched raw receipt are not authentication violations. Check normal completion and the derivability gate. No unbounded security verdict."
    if p.get("receiver_checks"):
        warning = "Explicit receiver decision after raw receipt. Wrong-term acceptance is terminal; no subsequent substitution or full authentication verdict. Compare replay receipt, rejection, wrong acceptance and reference completion."
    if p.get("receiver_deadlines"):
        warning += " Deadline measured from own challenge SEND to decision; not the age of a replayed ciphertext. No urgency or automatic timeout without receipt."
    if p.get("received_term_max_age"):
        warning += " Idealised check of actual payload age from its original generation; no implemented remote timestamp validation."
    if p.get("observe_receiver_decisions"):
        warning += " Agents additionally observe their own recorded slot verdicts, not global correctness."
    if p.get("receiver_timing_observations"):
        warning += " Own configured timing check reports are recorded at decision; age reports assume a trusted idealised sensor. No exact ages or global clocks are observed."
    if p.get("receiver_bindings"):
        warning = (
            "Finite single binding at the checked penultimate receipt; actual accepted payload substitutes the placeholder in the final SEND. Separate normal and wrong-binding endpoints. No further receiver check or general authentication verdict."
            + (
                " Configured time checks remain active at the binding decision."
                if p.get("receiver_deadlines") or p.get("received_term_max_age")
                else ""
            )
        )
    if p.get("binding_relays"):
        warning = "Finite explicit atomic relay chain; intermediate receivers bind decryptable actual payloads at delivery, and outgoing messages require their private binding. No new attacker alternatives or checks on relay slots."
    record = {
        "id": key,
        "label": name,
        "source_protocol": name,
        "ab": (final / "protocol.ab").relative_to(LIB).as_posix(),
        "interpretations": (final / "interpretations.json").relative_to(LIB).as_posix(),
        "source_sha256": {
            "ab": digest(stage / "protocol.ab"),
            "json": digest(stage / "interpretations.json"),
        },
        "model_sha256": digest(stage / "model.nta"),
        "sessions": sessions,
        "steps": len(steps),
        "roles": p["agents"],
        "run": run,
        "scenario_count": scenario_count,
        "timed_lifetimes": life,
        "timed_variant": bool(
            life
            or delay
            or p.get("receiver_deadlines")
            or p.get("received_term_max_age")
        ),
        "components": len(parse_nta(model)[1]),
        "clocks": int(re.search(r"(?m)^clocks (\d+)", model)[1]),
        "profile_names": ["kp_message"],
        "bound": bound,
        "predicate": target,
        "predicate_meaning": "Intruder can derive "
        + p["target_term"]
        + " in this finite schedule.",
        "source_warning": warning,
        "limitations": kp["scope"],
        "user_import": True,
        "derived_scenario": True,
        "import_settings": {
            "sessions": sessions,
            "bound": bound,
            "lifetimes": lifetimes,
            "delays": delays,
            "session_vars": session_vars,
            "scenario": run,
            "knowledge_mode": mode,
            "key_policy": p,
        },
        "kp_experiment": {
            "mode": mode,
            "properties": props,
            "scope": kp["scope"],
            "source_correction": warning,
            "compromised_KA_private": False,
            "key_policy": p,
            "initial": kp["initial"],
            "component_counts": {
                a: len(x["states"]) for a, x in kp["components"].items()
            },
            "secret": p["target_term"],
            "constructor_send_atom": None,
            "completion_atoms": completion,
            "source_protoc_sha256": digest(src),
            "model_protoc_sha256": digest(stage / "model.protoc"),
            "metadata_sha256": digest(stage / "observer_metadata.json"),
            "obs_sha256": digest(stage / "kp_message.obs"),
        },
        "observation_audit": meta["observation_audit"],
        "split_step_audit": split,
        "policy_artifact_sha256": {
            "key_policy.json": digest(stage / "key_policy.json"),
            "checked_policy.json": digest(checked),
            "local_audit.json": digest(stage / "local_audit.json"),
        },
    }
    if (stage / "model.protoc").read_bytes() != src.read_bytes():
        raise ValueError("Source normalization: compiled input changed")
    record["policy_artifact_sha256"][cert.name] = digest(cert)
    record["source_normalization"] = {
        "status": "validated",
        "version": source_certificate["version"],
        "ground_steps": source_certificate["ground_steps"],
        "sha256": digest(cert),
    }
    if mode == "active":
        record["kp_experiment"]["active_delivery"] = meta["active_delivery"]
    if mode == "joint":
        record["joint_experiment"] = {
            **meta["joint_steps"],
            "source_nta_sha256": digest(stage / "source.nta"),
            "allowed_engines": ["tis", "sstis"],
        }
    return record
