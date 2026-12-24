"""Local, declarative protocol imports. No archives, executables or raw EFO accepted.
The original source is preserved, and all generated files are produced in a staging
folder. Only an independently validated split-step model is published to the catalog.
A selected non-reference scenario is an experimental model, never an attack verdict.
"""

from __future__ import annotations
import hashlib, json, os, re, tempfile, threading, uuid
from pathlib import Path
from sstis_library.build_catalog import build_model, HERE as LIB
from sstis_library.converters.ab_to_protoc_verified_candidate import (
    AB_STEP_RE,
    ab_msg_to_internal,
)
from sstiis_semantics import verify_split_interleaved
from scenario_tools import select_stale

PROJECTS = LIB / "user_projects"
ID_RE = re.compile(r"sstis_user_[0-9a-f]{24}")
RUN_RE = re.compile(r"[A-Za-z0-9_.-]{1,100}")
TERM_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:#\d+)?")
LOCK = threading.Lock()


def integer(v, lo, hi, name):
    if type(v) is not int or not lo <= v <= hi:
        raise ValueError(f"{name} must be an integer in {lo}..{hi}")
    return v


def validate_ab(text):
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text.encode("utf-8")) > 65536
    ):
        raise ValueError("Alice–Bob source must be 1–64 KiB of UTF-8 text")
    steps = []
    roles = set()
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", "//")):
            continue
        m = AB_STEP_RE.fullmatch(line)
        if not m:
            raise ValueError(
                f"Alice–Bob line {no}: expected N. A -> B : message; no unparsed lines permitted"
            )
        idx, a, b, msg = m.groups()
        if idx is not None and int(idx) != len(steps) + 1:
            raise ValueError(
                f"Alice–Bob line {no}: steps must be sequential starting at 1"
            )
        if not re.fullmatch("[A-Z]", a) or not re.fullmatch("[A-Z]", b) or a == b:
            raise ValueError(
                f"Line {no}: roles must be distinct single uppercase letters (A/B knowledge supported)"
            )
        if len(msg) > 400 or msg.count("{") + msg.count("<") > 10:
            raise ValueError(f"Line {no}: message exceeds complexity limit")
        ab_msg_to_internal(msg)
        roles.update((a, b))
        steps.append((a, b, msg))
    if not 1 <= len(steps) <= 12 or not {"A", "B"} <= roles:
        raise ValueError("Use 1–12 message steps with both roles A and B")
    return steps, roles


def validate_json(raw):
    if raw in (None, ""):
        return {"runs": [{"name": "honest", "overrides": []}]}
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 262144:
        raise ValueError("Interpretations must be at most 256 KiB UTF-8 JSON")
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError("Interpretations JSON: " + str(e)) from e
    if isinstance(obj, dict) and "controlled_experiment" in obj:
        raise ValueError(
            "Controlled replay specifications require their dedicated reproducible builder. Generic import cannot reproduce their provenance gate or response policy."
        )
    if (
        not isinstance(obj, dict)
        or not isinstance(obj.get("runs"), list)
        or not 1 <= len(obj["runs"]) <= 300
    ):
        raise ValueError("JSON requires a runs array with 1–300 entries")
    names = set()
    for r in obj["runs"]:
        if (
            not isinstance(r, dict)
            or not isinstance(r.get("name"), str)
            or not RUN_RE.fullmatch(r["name"])
            or r["name"] in names
        ):
            raise ValueError(
                "Scenario names must be unique safe identifiers (letters, digits, dot, underscore, hyphen)"
            )
        names.add(r["name"])
        if (
            not isinstance(r.get("overrides", []), list)
            or len(r.get("overrides", [])) > 36
        ):
            raise ValueError("Invalid scenario overrides")
        if any(not isinstance(ov, dict) for ov in r.get("overrides", [])):
            raise ValueError("Overrides must be objects")
    return obj


def assignments(v, name, maximum):
    if not isinstance(v, str) or len(v) > 300:
        raise ValueError(f"Invalid {name}")
    found = {}
    for piece in v.strip().split(";") if v.strip() else []:
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*|\d+):([0-9]{1,5})", piece.strip())
        if not m or int(m[2]) > maximum or m[1] in found:
            raise ValueError(
                f"Invalid {name}: use unique name:integer pairs separated by semicolons"
            )
        found[m[1]] = int(m[2])
    return found


def validate_overrides(run, steps, roles, sessions, lifetimes):
    # Start with honest/delay override subset only. The inherited converter's
    # replace/intruder semantics and status monitors require further validation.
    seen = set()
    for ov in run.get("overrides", []):
        if set(ov) - {"sid", "step", "kind", "tc_extra", "comment"}:
            raise ValueError(
                "Selected scenario uses a message/role replacement or raw clock override; not yet supported for safe epistemic compilation"
            )
        sid = integer(ov.get("sid", 1), 1, sessions, "Override session")
        step = integer(ov.get("step", 1), 1, len(steps), "Override step")
        if (sid, step) in seen:
            raise ValueError("Duplicate session/step override")
        seen.add((sid, step))
        if ov.get("kind", "honest") != "honest":
            raise ValueError("Intruder/replacement overrides remain source-only")
        x = ov.get("tc_extra", "")
        if not isinstance(x, str):
            raise ValueError("Invalid timing override")
        if x:
            # stale is a scenario restriction, not a regular success guard.
            # The inherited converter conjoins freshness AND staleness and emits
            # generic FAIL alternatives. This would not faithfully restrict the
            # root to a stale delivery. Do not silently compile such scenarios.
            raise ValueError(
                "stale()/other timing overrides need separate scenario constraints and FAIL semantics; use explicit lifetimes and delays in a reference model to explore rejection"
            )


def load_projects(models):
    if not PROJECTS.exists():
        return
    for folder in sorted(PROJECTS.iterdir()):
        if not folder.is_dir() or not ID_RE.fullmatch(folder.name):
            continue
        try:
            record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
            if record.get("id") != folder.name or record.get("user_import") is not True:
                continue
            for key, filename in (
                ("ab", "protocol.ab"),
                ("interpretations", "interpretations.json"),
            ):
                if record[key] != (folder / filename).relative_to(LIB).as_posix():
                    raise ValueError("Invalid source path")
            if (
                hashlib.sha256((folder / "model.nta").read_bytes()).hexdigest()
                != record["model_sha256"]
            ):
                continue
            if any(
                hashlib.sha256((folder / f).read_bytes()).hexdigest()
                != record["source_sha256"][k]
                for f, k in [("protocol.ab", "ab"), ("interpretations.json", "json")]
            ):
                continue
            if record.get("kp_experiment"):
                from kp_finite_knowledge import verify_compiled

                verify_compiled(folder, record)
            models[folder.name] = record
        except (OSError, ValueError, KeyError, TypeError):
            continue


def model_dir(model):
    return PROJECTS / model if ID_RE.fullmatch(model) else LIB / "models" / model


def import_project(payload, models):
    if not isinstance(payload, dict):
        raise ValueError("Expected JSON object")
    if not LOCK.acquire(blocking=False):
        raise ValueError("Another import is running")
    try:
        name = (
            payload.get("name", "").strip()
            if isinstance(payload.get("name"), str)
            else ""
        )
        if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
            raise ValueError("Enter a project name (1–80 characters)")
        ab = payload.get("ab")
        steps, roles = validate_ab(ab)
        raw = payload.get("interpretations")
        obj = validate_json(raw)
        runname = payload.get("scenario", "honest")
        run = next((x for x in obj["runs"] if x["name"] == runname), None)
        if run is None:
            raise ValueError("Choose an actual scenario from the interpretation file")
        mode = payload.get("knowledge_mode", "legacy")
        if mode not in ("legacy", "singleton", "joint", "active"):
            raise ValueError("Invalid knowledge mode")
        sessions = integer(payload.get("sessions", 1), 1, 3, "Sessions")
        bound = integer(
            payload.get("bound", 2), 1, 12 if mode == "legacy" else 24, "Bound"
        )
        lifetimes = assignments(payload.get("lifetimes", ""), "lifetimes", 10000)
        delays = assignments(payload.get("delays", ""), "delays", 10000)
        if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) for k in lifetimes):
            raise ValueError("Lifetime keys must be symbolic term names")
        if any(not k.isdigit() or not 1 <= int(k) <= len(steps) for k in delays):
            raise ValueError("Delay keys must identify actual message steps")
        session_vars = payload.get("session_vars", "")
        if (
            not isinstance(session_vars, str)
            or len(session_vars) > 200
            or any(
                not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v)
                for v in session_vars.split(";")
                if v
            )
            or session_vars.startswith(";")
            or ";;" in session_vars
        ):
            raise ValueError("Session variables: semicolon-separated identifiers")
        source_terms = set(
            re.findall(r"[A-Za-z_][A-Za-z0-9_]*", " ".join(msg for _, _, msg in steps))
        )
        if set(lifetimes) - source_terms:
            raise ValueError(
                "Lifetime names must occur in the protocol messages: "
                + ", ".join(sorted(set(lifetimes) - source_terms))
            )
        if set(filter(None, session_vars.split(";"))) - source_terms:
            raise ValueError(
                "Session-specific variables must occur in protocol messages"
            )
        enable_outcomes = payload.get("outcome_observers", False)
        compile_stale = payload.get("compile_stale", False)
        if type(enable_outcomes) is not bool or type(compile_stale) is not bool:
            raise ValueError("Outcome options must be boolean")
        if mode != "legacy" and (
            enable_outcomes or compile_stale or run.get("overrides")
        ):
            raise ValueError(
                "Finite policy import supports only an unmodified reference run without separate outcome/stale monitors"
            )
        if mode == "legacy" and payload.get("key_policy"):
            raise ValueError("Select finite knowledge mode to compile a key policy")
        target = None
        if compile_stale:
            target = select_stale(run, sessions, len(steps), lifetimes)
            if target["term"].partition("#")[0] in session_vars.split(";"):
                raise ValueError(
                    "A stale term cannot also be declared as an untimed session variable"
                )
            enable_outcomes = True
        else:
            validate_overrides(run, steps, roles, sessions, lifetimes)
        PROJECTS.mkdir(parents=True, exist_ok=True)
        if len([p for p in PROJECTS.iterdir() if ID_RE.fullmatch(p.name)]) >= 100:
            raise ValueError("Local project limit reached (100)")
        key = "sstis_user_" + uuid.uuid4().hex[:24]
        final = PROJECTS / key
        with tempfile.TemporaryDirectory(prefix=".staging-", dir=PROJECTS) as tmp:
            stage = Path(tmp)
            ap = stage / "protocol.ab"
            jp = stage / "interpretations.json"
            ap.write_text(ab, encoding="utf-8")
            jp.write_text(raw if raw else json.dumps(obj, indent=2), encoding="utf-8")
            if mode != "legacy":
                from kp_project_import import compile_project

                record = compile_project(
                    stage,
                    final,
                    key,
                    name,
                    steps,
                    roles,
                    sessions,
                    bound,
                    runname,
                    len(obj["runs"]),
                    lifetimes,
                    delays,
                    session_vars,
                    mode,
                    payload.get("key_policy"),
                )
            else:
                # Preserve the complete source JSON. Only the chosen supported run is compiled.
                record = build_model(
                    name,
                    ap,
                    jp,
                    runname,
                    sessions,
                    ";".join(f"{k}:{v}" for k, v in lifetimes.items()) or None,
                    key_override=key,
                    output_dir=stage,
                    delays=";".join(f"{k}:{v}" for k, v in delays.items()),
                    session_vars=session_vars,
                    all_sessions=True,
                    outcome_observers=enable_outcomes,
                    stale_target=target,
                )
                if (
                    record["components"] > 180
                    or record["clocks"] > 160
                    or (stage / "model.nta").stat().st_size > 1500000
                ):
                    raise ValueError(
                        "Generated model exceeds the interactive resource limit"
                    )
                audit = verify_split_interleaved(stage / "source.nta")
                if audit["participating_execution_automata"] != sessions or audit[
                    "phase_pairs"
                ] != sessions * len(steps):
                    raise ValueError("Generated model lost a session or message step")
                record.update(
                    id=key,
                    label=name,
                    source_protocol=name,
                    ab=(final / "protocol.ab").relative_to(LIB).as_posix(),
                    interpretations=(final / "interpretations.json")
                    .relative_to(LIB)
                    .as_posix(),
                    user_import=True,
                    bound=bound,
                    steps=len(steps),
                    roles=sorted(roles),
                    sessions=sessions,
                    source_warning="Imported source; A/B endpoint projections only. No independent protocol-security validation.",
                    limitations="User-imported split-step model; location properties and bounded observer-projection queries, not a proof of authentication.",
                    import_settings={
                        "sessions": sessions,
                        "bound": bound,
                        "lifetimes": lifetimes,
                        "delays": delays,
                        "session_vars": session_vars,
                        "scenario": runname,
                        "outcome_observers": enable_outcomes,
                        "compile_stale": compile_stale,
                    },
                    split_step_audit=audit,
                )
                if target:
                    record["source_warning"] = (
                        "Explicit delayed-delivery restriction; a rejected delivery is not an attack success."
                    )
                    record["limitations"] = (
                        "Scenario restricts the selected delivery to the source stale threshold. Other sessions are included; not an active attacker model."
                    )
            (stage / "record.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            # Atomic publication only after successful validation.
            os.rename(stage, final)
        models[key] = record
        return {
            "model": key,
            "record": record,
            "message": (
                "Compiled and independently locally audited. No security verdict has been inferred."
                if mode != "legacy"
                else "Compiled and structurally validated. No security verdict has been inferred."
            ),
        }
    finally:
        LOCK.release()
