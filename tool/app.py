#!/usr/bin/env python3
"""TimeSec-K: bounded timed protocol verification with explicit epistemic views.

The native curated SP2SP LF9 experiment is unchanged. The separate SSTIS
catalog exposes rigorously parsed honest-run models; those p1 progress queries
are NOT authentication checks or evidence about the full SSTIS attack suite.
"""

from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile, time, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
from formula_input import interpret, examples
from version import VERSION
from model_inspector import inspect as inspect_model
from scenarios import scenarios as list_scenarios, validate_selected
from group_knowledge import (
    evaluate as evaluate_group,
    CASES as GROUP_CASES,
    OPERATORS as GROUP_OPERATORS,
)
from protocol_knowledge import (
    compile_formula,
    make_observer_map,
    ALL_QUERY_KEYS,
    descriptions,
    GROUPS,
)
from archive_engine import (
    solve_archive,
    MODELS as ARCHIVE_MODELS,
    ENGINES as ARCHIVE_ENGINES,
)
from sstis_engine import solve_sstis, MODELS as SSTIS_MODELS, PROFILES as SSTIS_PROFILES
from project_import import import_project, model_dir
from kp_dbm_api import solve_dbm
from kp_variant_comparison import solve_comparison
from kp_parameter_sweep import solve_sweep
from kp_parameter_synthesis import solve_synthesis, strict_json as synthesis_json
from kp_affine_api import solve_affine
from kp_polyhedral_api import solve_polyhedral
from aamas_demo import prepare as prepare_demo
from kp_timed_lab_api import call as timed_lab_call, preset as timed_lab_preset
from native_status import EnginesNotBuilt

HERE = Path(__file__).resolve().parent


def page(name):
    """An interface page with the release version filled in."""
    return (HERE / "web" / name).read_bytes().replace(b"{{version}}", VERSION.encode())


# Interface fonts are served from a fixed list; see web/fonts/README.md.
FONT_FILES = frozenset(
    {
        "LibertinusSerif-Regular.woff2",
        "LibertinusSerif-Italic.woff2",
        "LibertinusSerif-SemiBold.woff2",
        "LibertinusSerif-Bold.woff2",
        "LibertinusSans-Regular.woff2",
        "LibertinusSans-Italic.woff2",
        "LibertinusSans-Bold.woff2",
        "Inconsolata.woff2",
    }
)
NATIVE = HERE / "native"
MODEL = NATIVE / "tests/sp2sp/sp2sp_v48_lf9.nta"
PROFILES = {
    "minimal_flags": ("sp2sp_v48_lf9_minimal_flags.obs", "Local event flags, no ages"),
    "minimal_send_age": (
        "sp2sp_v48_lf9_minimal_send_age.obs",
        "SEND age (one agent-local clock)",
    ),
    "minimal_pair": ("sp2sp_v48_lf9_minimal_pair.obs", "Two local event-age monitors"),
    "role_ages": ("sp2sp_v48_lf9_role_ages.obs", "Role-visible states and event ages"),
    "role_status": ("sp2sp_v48_lf9_role_status.obs", "Role and local outcome status"),
}
FORMULAS = {key: compile_formula(key, "A")[0] for key in ALL_QUERY_KEYS}
ENGINES = {"tis": "smtreach4tis", "tiis": "smtreach4tiis"}
QUANTA = {"exact": None, "1/1000000": "1/1000000", "1/2": "1/2", "1": "1", "2": "2"}
RECORDED = {
    "source": "V51 regression: regression_native_quantization_v51.py (expectations for forward LF9 formula)",
    "scope": "Only selected bound k=8 and declared observer policy; not general security verification",
    "examples": [
        {
            "profile": "minimal_send_age",
            "quantum": "exact",
            "formula": "fail_good",
            "expected": "unsat",
        },
        {
            "profile": "minimal_send_age",
            "quantum": "1/1000000",
            "formula": "fail_good",
            "expected": "sat",
        },
    ],
}
SAVE = {}
LOCK = threading.Lock()
REVIEW_DETAILS = {
    "andrew": "Andrew: NbP is a protocol nonce (future-session handshake), not inherently a timestamp. Source scenario stale(NbP) requires an EXTRA, explicit lifetime assumption. The reference run is available; attack JSON is source-only.",
    "andrew_BAN": "Andrew BAN: the source stale(NbP) checks are meaningful only in an explicitly time-bounded extension, not in the original nonce protocol. Source attack cases are not compiled.",
    "andrew_lowe": "Andrew Lowe: NbP is a nonce; interpreting stale(NbP) as a clock deadline needs a stated experimental lifetime. Original interpretation variants remain source-only.",
}


def llm_explain(parsed: dict) -> str:
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise ValueError(
            "LLM explanation is not configured. Set OPENAI_API_KEY on the local server; the offline English explanation is still available."
        )
    # Explicitly sends only the formula and pre-vetted English semantics, never models or solver traces.
    user_text = (
        "Formula: " + parsed["formula"] + "\nStrict meaning: " + parsed["english"]
    )
    msg = {
        "model": os.environ.get("TIMESEC_LLM_MODEL", "gpt-4.1-mini"),
        "instructions": "Explain the supplied modal/temporal formula in simple English in 2-4 sentences. Preserve the supplied bounded endpoint semantics and quantifier polarity: negated K does not negate EF. Do not equate an in-transit location with a persistent sent flag. Do not claim security or attack discovery. The strict meaning supplied is authoritative. Do not add facts. Output plain English only.",
        "input": user_text,
        "max_output_tokens": 180,
    }
    req = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(msg).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    try:
        with urlopen(req, timeout=18) as response:
            data = json.load(response)
    except Exception as exc:
        raise RuntimeError(
            "The LLM service did not return an explanation. The offline interpretation remains available."
        ) from exc
    chunks = []
    for output in data.get("output", []):
        for item in output.get("content", []):
            if item.get("type") == "output_text" and isinstance(item.get("text"), str):
                chunks.append(item["text"])
    text = " ".join(chunks).strip()
    if not text:
        raise RuntimeError("The LLM returned no explanatory text")
    return text[:2000]


def verify_arguments(payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected JSON object")
    engine = payload.get("engine", "tis")
    profile = payload.get("profile", "minimal_send_age")
    formula = payload.get("formula", "fail_good")
    quantum = payload.get("quantum", "exact")
    group = payload.get("group", "AB")
    if (
        engine not in ENGINES
        or profile not in PROFILES
        or formula not in ALL_QUERY_KEYS
        or quantum not in QUANTA
        or group not in GROUPS
    ):
        raise ValueError("Unsupported demo option (curated enum required)")
    if quantum != "exact" and profile in ("minimal_flags", "role_status"):
        raise ValueError(
            "Clock quantisation requires an observation profile with | ages"
        )
    compile_formula(
        formula, group
    )  # Reject unsupported exact group common knowledge before spawning.
    return engine, profile, formula, quantum, group


def default_profile(model):
    profiles = (
        SSTIS_MODELS.get(model, {}).get("profile_names", [])
        if isinstance(model, str)
        else []
    )
    return profiles[0] if len(profiles) == 1 else "role_flags"


def solve(payload):
    if (
        isinstance(payload, dict)
        and "profile" not in payload
        and isinstance(payload.get("model"), str)
        and payload["model"] in SSTIS_MODELS
    ):
        payload = {**payload, "profile": default_profile(payload["model"])}
    if isinstance(payload, dict) and "auth_property" in payload:
        raise ValueError("Use the validated EF(authentication_property) text syntax.")
    if isinstance(payload, dict) and "formula_text" in payload:
        matched = interpret(
            payload["formula_text"],
            payload.get("model", "sp2sp"),
            payload.get("profile", "role_flags"),
        )
        payload = {
            **payload,
            "formula": matched["formula_key"],
            "group": matched["group"],
            **{
                k: matched[k]
                for k in ("root_atom", "target_atom", "auth_property")
                if k in matched
            },
        }
    if isinstance(payload, dict) and str(payload.get("model", "sp2sp")).startswith(
        "sstis_"
    ):
        validate_selected(payload.get("model", ""), payload.get("scenario"))
        return solve_sstis(payload, SAVE, LOCK)
    if isinstance(payload, dict) and payload.get("model", "sp2sp") != "sp2sp":
        return solve_archive(payload, SAVE, LOCK)
    engine, profile, formula, quantum, group = verify_arguments(payload)
    compiled, scope = compile_formula(formula, group)
    binary = NATIVE / "bin" / (ENGINES[engine] + "-K")
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise EnginesNotBuilt()
    if not MODEL.is_file():
        raise RuntimeError("Missing packaged SP2SP NTA model")
    observation = NATIVE / "tests/sp2sp" / PROFILES[profile][0]
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tisk-demo-") as td:
        cwd = Path(td)
        shutil.copyfile(MODEL, cwd / "model.nta")
        (cwd / "query.efo").write_text(compiled + "\nend\n", encoding="utf-8")
        observer_map = make_observer_map(observation, profile, group)
        map_path = cwd / "observers.obs"
        map_path.write_text(observer_map, encoding="utf-8")
        cmd = [str(binary), "--only-last", "--k-agent-map", str(map_path)]
        if quantum != "exact":
            cmd.extend(["--k-age-quantum", quantum])
        cmd += [str(cwd / "model"), str(cwd / "query"), "8"]
        native = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=85)
        if native.returncode:
            raise RuntimeError(
                "Native translation returned "
                + str(native.returncode)
                + ": "
                + (native.stderr + native.stdout)[-1400:]
            )
        smt_file = cwd / "model-k8.smt"
        if not smt_file.exists():
            raise RuntimeError("Native engine did not generate model-k8.smt")
        smt = smt_file.read_text(encoding="utf-8")
        solver_path = cwd / "solver-output.txt"
        worker = subprocess.run(
            [
                sys.executable,
                str(HERE / "solver_worker.py"),
                str(smt_file),
                str(solver_path),
            ]
            + (["--witness"] if payload.get("trace") is True else []),
            capture_output=True,
            text=True,
            timeout=42,
        )
        if worker.returncode:
            raise RuntimeError(
                "Z3 worker failed: " + (worker.stdout + worker.stderr)[-1000:]
            )
        summary = json.loads(worker.stdout.strip().splitlines()[-1])
        status = summary["status"]
        raw = solver_path.read_text(encoding="utf-8", errors="replace")
        note = (
            "A bounded protocol execution satisfying the selected epistemic query exists. SAT is not by itself a security attack."
            if status == "sat"
            else (
                "No execution satisfying this query was found within the selected bound, model and observation policy. This is not an unbounded security proof."
                if status == "unsat"
                else "The solver did not decide the bounded query within the configured limit."
            )
        )
        artifact_id = hashlib.sha256((smt + str(time.time_ns())).encode()).hexdigest()[
            :16
        ]
        with LOCK:
            if len(SAVE) > 20:
                SAVE.pop(next(iter(SAVE)))
            SAVE[artifact_id] = {
                "smt": smt,
                "solver": raw,
                "generator": native.stdout + "\n" + native.stderr,
                "observers": observer_map,
                "formula": compiled,
            }
        return {
            "status": status,
            "engine": engine.upper(),
            "profile": profile,
            "profile_label": PROFILES[profile][1],
            "formula": compiled,
            "query_key": formula,
            "group": group,
            "query_scope": scope,
            "observer_map": observer_map,
            "quantum": quantum,
            "bound": 8,
            "elapsed_s": round(time.monotonic() - started, 3),
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "artifact": artifact_id,
            "root_witness": summary.get("root_witness"),
            "witness_note": summary.get("witness_note"),
            "interpretation": note,
            "recorded_expected": next(
                (
                    r["expected"]
                    for r in RECORDED["examples"]
                    if r["profile"] == profile
                    and r["quantum"] == quantum
                    and r["formula"] == formula
                ),
                None,
            ),
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "TimeSecKDemo/1.1"

    def log_message(self, fmt, *args):
        print("[server] " + fmt % args)

    # Extra Host names accepted besides loopback and the bound address (set by --allow-host).
    extra_hosts = frozenset()

    def host_allowed(self):
        """Reject requests whose Host header does not name this local service.

        A page on another site can point its own domain at 127.0.0.1 (DNS rebinding);
        the browser then treats the request as same-origin, so the Origin check alone
        does not stop it. Such a request still carries the foreign name in Host.
        """
        value = (self.headers.get("Host") or "").strip().lower()
        name, sep, port = value.rpartition(":")
        if not sep or not port.isdigit() or int(port) != self.server.server_port:
            return False
        bound = str(self.server.server_address[0]).lower()
        allowed = {"127.0.0.1", "localhost", "[::1]"} | set(self.extra_hosts)
        if bound not in ("", "0.0.0.0", "::"):
            allowed.add("[" + bound + "]" if ":" in bound else bound)
        return name in allowed

    def reject_host(self):
        self.send_json(
            {
                "error": "Host header is not an accepted local address. Open the service as http://127.0.0.1:<port>/ or start it with --allow-host NAME."
            },
            403,
        )

    def send_json(self, obj, status=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self.host_allowed():
            return self.reject_host()
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            b = page("index.html")
            ct = "text/html; charset=utf-8"
        elif path == "/demo":
            b = page("demo.html")
            ct = "text/html; charset=utf-8"
        elif path == "/studio":
            b = page("studio.html")
            ct = "text/html; charset=utf-8"
        elif path == "/studio.js":
            b = (HERE / "web/studio.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/studio.css":
            b = (HERE / "web/studio.css").read_bytes()
            ct = "text/css; charset=utf-8"
        elif path == "/timed-lab":
            b = page("timed_lab.html")
            ct = "text/html; charset=utf-8"
        elif path == "/timed_lab.js":
            b = (HERE / "web/timed_lab.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/timed_lab.css":
            b = (HERE / "web/timed_lab.css").read_bytes()
            ct = "text/css; charset=utf-8"
        elif path == "/api/timed-lab/preset":
            params = parse_qs(urlparse(self.path).query)
            try:
                return self.send_json(
                    timed_lab_preset(params.get("name", ["timing"])[0])
                )
            except (ValueError, KeyError) as e:
                return self.send_json({"error": str(e)}, 400)
        elif path == "/favicon.svg":
            b = (HERE / "web/favicon.svg").read_bytes()
            ct = "image/svg+xml"
        elif path.startswith("/fonts/") and path[len("/fonts/") :] in FONT_FILES:
            b = (HERE / "web/fonts" / path[len("/fonts/") :]).read_bytes()
            ct = "font/woff2"
        elif path == "/demo.css":
            b = (HERE / "web/demo.css").read_bytes()
            ct = "text/css; charset=utf-8"
        elif path == "/demo.js":
            b = (HERE / "web/demo.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/style.css":
            b = (HERE / "web/style.css").read_bytes()
            ct = "text/css; charset=utf-8"
        elif path == "/app.js":
            b = (HERE / "web/app.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/automata.js":
            b = (HERE / "web/automata.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/protocol_editor.js":
            b = (HERE / "web/protocol_editor.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/formula_builder.js":
            b = (HERE / "web/formula_builder.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/affine_workbench.js":
            b = (HERE / "web/affine_workbench.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/parameter_sweep.js":
            b = (HERE / "web/parameter_sweep.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/variant_comparison.js":
            b = (HERE / "web/variant_comparison.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/dbm.js":
            b = (HERE / "web/dbm.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/knowledge.js":
            b = (HERE / "web/knowledge.js").read_bytes()
            ct = "text/javascript; charset=utf-8"
        elif path == "/api/group":
            params = parse_qs(urlparse(self.path).query, keep_blank_values=True)
            try:
                if set(params) - {
                    "scenario",
                    "quantum",
                    "world",
                    "proposition",
                    "operator",
                    "polarity",
                    "group",
                    "expression",
                } or any(len(v) != 1 for v in params.values()):
                    raise ValueError("Invalid group-lab query parameters")
                return self.send_json(
                    evaluate_group(**{k: v[0] for k, v in params.items()})
                )
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
        elif path == "/api/model":
            params = parse_qs(urlparse(self.path).query)
            model = params.get("model", ["sp2sp"])
            engine = params.get("engine", ["tis"])
            if len(model) != 1 or len(engine) != 1:
                return self.send_json({"error": "Invalid model query"}, 400)
            try:
                return self.send_json(inspect_model(model[0], engine[0]))
            except (ValueError, FileNotFoundError) as e:
                return self.send_json({"error": str(e)}, 400)
        elif path == "/api/scenarios":
            params = parse_qs(urlparse(self.path).query)
            model = params.get("model", ["sp2sp"])
            if len(model) != 1:
                return self.send_json({"error": "Invalid model"}, 400)
            try:
                return self.send_json(list_scenarios(model[0]))
            except (ValueError, FileNotFoundError) as exc:
                return self.send_json({"error": str(exc)}, 400)
        elif path == "/api/model-files":
            params = parse_qs(urlparse(self.path).query)
            try:
                model = params.get("model", [""])[0]
                engine = params.get("engine", ["tis"])[0]
                if model in SSTIS_MODELS:
                    folder = model_dir(model)
                    files = {
                        n: (folder / n).read_text(encoding="utf-8")
                        for n in (
                            "model.nta",
                            "source.nta",
                            "model.protoc",
                            "source.tis",
                            "record.json",
                            "observer_metadata.json",
                            "message.obs",
                            "role_flags.obs",
                            "role_ages.obs",
                            "role_status.obs",
                            "delivery_outcomes.json",
                            "unrestricted.nta",
                            "converter_reference.json",
                            "reference.protoc",
                            "reference_input.json",
                            "replay_experiment.json",
                            "mixed_experiment.json",
                            "mixed_decision.obs",
                            "mixed_decoded.obs",
                            "core_decision.obs",
                            "core_decoded.obs",
                            "kp_message.obs",
                            "source.protoc",
                            "key_policy.json",
                            "checked_policy.json",
                            "local_audit.json",
                            "joint_audit.json",
                            "source_normalization_audit.json",
                        )
                        if (folder / n).is_file()
                    }
                elif model in ARCHIVE_MODELS and engine in ARCHIVE_ENGINES:
                    files = {
                        "model.nta": (
                            HERE
                            / "archived_models"
                            / ARCHIVE_ENGINES[engine]
                            / (model + ".nta")
                        ).read_text(encoding="utf-8")
                    }
                elif model == "sp2sp" and engine in ENGINES:
                    files = {"model.nta": MODEL.read_text(encoding="utf-8")}
                else:
                    raise ValueError("Unknown model or engine")
                return self.send_json(
                    {
                        "model": model,
                        "model_sha256": hashlib.sha256(
                            files["model.nta"].encode("utf-8")
                        ).hexdigest(),
                        "files": files,
                    }
                )
            except (ValueError, OSError) as exc:
                return self.send_json({"error": str(exc)}, 400)
        elif path == "/api/formula-examples":
            params = parse_qs(urlparse(self.path).query)
            try:
                return self.send_json(
                    {
                        "examples": examples(
                            params.get("model", ["sp2sp"])[0],
                            params.get("group", ["AB"])[0],
                        )
                    }
                )
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
        elif path == "/api/config":
            return self.send_json(
                {
                    "models": {
                        "sp2sp": "SP2SP LF9 (timed security protocol)",
                        **{k: v["label"] for k, v in ARCHIVE_MODELS.items()},
                        **{k: v["label"] for k, v in SSTIS_MODELS.items()},
                    },
                    "sstis_models": {
                        k: {
                            "label": v["label"],
                            "source": v["source_protocol"],
                            "scenarios": v["scenario_count"],
                            "sessions": v["sessions"],
                            "steps": v["steps"],
                            "timed": v["timed_variant"],
                            "source_warning": v["source_warning"],
                            "user_import": bool(v.get("user_import")),
                            "bound": v["bound"],
                            "roles": v.get("roles"),
                            "import_settings": v.get("import_settings"),
                            "source_normalization": v.get("source_normalization"),
                            "profile_names": v.get("profile_names"),
                            "derived_scenario": bool(v.get("derived_scenario")),
                            "replay_experiment": v.get("replay_experiment"),
                            "mixed_experiment": v.get("mixed_experiment"),
                            "full_core_experiment": v.get("full_core_experiment"),
                            "kp_experiment": v.get("kp_experiment"),
                            "joint_experiment": v.get("joint_experiment"),
                            "scenario_target": v.get("scenario_target"),
                            "predicate": v.get("predicate"),
                            "review_detail": REVIEW_DETAILS.get(
                                v["source_protocol"], ""
                            ),
                        }
                        for k, v in SSTIS_MODELS.items()
                    },
                    "sstis_profiles": SSTIS_PROFILES,
                    "llm_available": bool(os.environ.get("OPENAI_API_KEY")),
                    "custom_formula_scope": "Typed formulas use validated model-location atoms and a restricted EF/modal grammar for SSTIS-derived models; arbitrary nested logic is not implemented. Optional LLM explains the formula but never writes an SMT query.",
                    "sstis_scope": "21 SSTIS protocol sources imported with strict parser; source-derived reference NTA models and clearly marked lifetime=9 experimental variants. Queries check declared model-location predicates including first SEND, local freshness and controlled response decisions; endpoint message-acquisition and role event monitors are not a validated full local state or perfect recall. The two pure stale-delivery SP2SP source scenarios have separately compiled outcome models with explicit lifetimes; Selected WMF replay schedules are compiled with explicit key ownership; other unintegrated historical active scenarios remain source-only; separate controlled SP2SP prefix replay experiments are available.",
                    "archive_scope": "Four archived automata fixtures, not the BMC4TimeSec 2026 security protocol library",
                    "group_lab_scenarios": {
                        k: v["label"] for k, v in GROUP_CASES.items()
                    },
                    "group_lab_operators": list(GROUP_OPERATORS),
                    "group_lab_scope": "Optional explanatory four-world S5 structures; separate from native protocol verification",
                    "profiles": {k: v[1] for k, v in PROFILES.items()},
                    "formulas": descriptions(),
                    "groups": {k: list(v) for k, v in GROUPS.items()},
                    "native_group_support": "K/E/D, negations, and C1/C2: native C++/SMT. On finite term-knowledge models, groups may contain I and S where declared; exact K/E/D/C is independently selectable, with separate root and target atoms. Multiagent C uses exhaustive SMT quotient + compiled C++ closure. SSTIIS validates split-step phases, then executes native TIIS global-action semantics.",
                    "engines": list(ENGINES) + ["sstiis"],
                    "sstiis_execution": "validated split-step SEND/transit/DELIVER + native TIIS interleaved action semantics",
                    "exact_common_scope": "exhaustive finite discrete endpoint-observation quotient for all bounded prefixes up to k, closure computed by C++",
                    "quanta": list(QUANTA),
                    "recorded": RECORDED,
                    "binaries": {
                        k: (NATIVE / "bin" / (v + "-K")).is_file()
                        for k, v in ENGINES.items()
                    },
                    "archive_binaries": {
                        k: (HERE / "bmc_archive" / "bin" / (v + "-K-archive")).is_file()
                        for k, v in ARCHIVE_ENGINES.items()
                    },
                    "z3_system_library": str(
                        shutil.which("z3") or "fallback: libz3 via ctypes"
                    ),
                    "limitations": "Exact multiagent C requires a COMPLETE finite quotient of discrete observations at fixed k. Not supported for real-valued/quantized ages or arbitrary dense-time unbounded runs. SSTIIS is a validated split-step execution profile using native TIIS, not an independently proven equivalence. The SSTIS catalog includes separately compiled pure-delay experiments; controlled opaque replay is available on a response prefix; general active attack reproduction and full local-state adequacy remain open.",
                }
            )
        elif path.startswith("/api/artifact/"):
            parts = path.split("/")
            if (
                len(parts) != 5
                or parts[3]
                not in ("smt", "solver", "generator", "observers", "formula")
                or len(parts[4]) != 16
            ):
                return self.send_json({"error": "Invalid artifact URL"}, 404)
            kind = parts[3]
            token = parts[4]
            with LOCK:
                entry = SAVE.get(token)
            if not entry:
                return self.send_json({"error": "Artifact expired; rerun query"}, 404)
            b = entry[kind].encode()
            ct = (
                "text/plain; charset=utf-8"
                if kind != "smt"
                else "application/smtlib; charset=utf-8"
            )
        else:
            return self.send_json({"error": "Not found"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        if not self.host_allowed():
            return self.reject_host()
        action = urlparse(self.path).path
        if action not in (
            "/api/run",
            "/api/interpret",
            "/api/explain",
            "/api/import",
            "/api/dbm",
            "/api/compare",
            "/api/sweep",
            "/api/synthesis",
            "/api/affine",
            "/api/polyhedral",
            "/api/demo-prepare",
            "/api/timed-lab",
        ):
            return self.send_json({"error": "Unsupported action"}, 404)
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Only application/json POST requests are accepted")
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                raise ValueError("Cross-origin POST requests are rejected")
            n = int(self.headers.get("Content-Length", "0"))
            limit = (
                700000
                if action == "/api/import"
                else 65536 if action == "/api/timed-lab" else 8192
            )
            if not 0 < n < limit:
                raise ValueError("Request exceeds size limit")
            raw = self.rfile.read(n)
            body = (
                synthesis_json(raw)
                if action
                in (
                    "/api/synthesis",
                    "/api/affine",
                    "/api/polyhedral",
                    "/api/demo-prepare",
                    "/api/timed-lab",
                )
                else json.loads(raw)
            )
            if not isinstance(body, dict):
                raise ValueError("Expected JSON object")
            if action in ("/api/run", "/api/interpret", "/api/explain"):
                for key in ("model", "profile", "formula_text"):
                    if key in body and not isinstance(body[key], str):
                        raise ValueError(f"Field '{key}' must be a string")
            if action == "/api/timed-lab":
                return self.send_json(timed_lab_call(body))
            if action == "/api/demo-prepare":
                return self.send_json(prepare_demo(body, SSTIS_MODELS))
            if action == "/api/import":
                return self.send_json(import_project(body, SSTIS_MODELS), 201)
            if action == "/api/sweep":
                return self.send_json(
                    solve_sweep(body, SSTIS_MODELS, model_dir, validate_selected)
                )
            if action == "/api/polyhedral":
                return self.send_json(
                    solve_polyhedral(body, SSTIS_MODELS, model_dir, validate_selected)
                )
            if action == "/api/affine":
                return self.send_json(
                    solve_affine(body, SSTIS_MODELS, model_dir, validate_selected)
                )
            if action == "/api/synthesis":
                return self.send_json(
                    solve_synthesis(body, SSTIS_MODELS, model_dir, validate_selected)
                )
            if action == "/api/compare":
                return self.send_json(
                    solve_comparison(body, SSTIS_MODELS, model_dir, validate_selected)
                )
            if action == "/api/dbm":
                return self.send_json(
                    solve_dbm(body, SSTIS_MODELS, model_dir, validate_selected)
                )
            if action in ("/api/interpret", "/api/explain"):
                matched = interpret(
                    body.get("formula_text", ""),
                    body.get("model", "sp2sp"),
                    body.get("profile", default_profile(body.get("model", "sp2sp"))),
                )
                if action == "/api/explain":
                    matched["llm_english"] = llm_explain(matched)
                    matched["llm_used"] = True
                return self.send_json(matched)
            result = solve(body)
            self.send_json(result)
        except (ValueError, json.JSONDecodeError, UnicodeError) as e:
            self.send_json({"error": str(e)}, 400)
        except (subprocess.TimeoutExpired, TimeoutError) as e:
            self.send_json(
                {
                    "error": "Timeout while running native generator or Z3",
                    "detail": str(e),
                },
                504,
            )
        except EnginesNotBuilt as e:
            self.send_json({"error": str(e), "engines_missing": True}, 503)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)


def main():
    p = argparse.ArgumentParser(
        description="Run TimeSec-K AAMAS 2027 protocol verification workbench"
    )
    p.add_argument(
        "--host",
        default="127.0.0.1",
        help="Use 127.0.0.1 for safe, local-only operation",
    )
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="NAME",
        help="Additional Host name or address to accept (repeatable). Loopback names and a specific --host address are always accepted.",
    )
    p.add_argument(
        "--open",
        action="store_true",
        help="Open the guided demonstration in the default browser",
    )
    p.add_argument("--version", action="version", version=f"TimeSec-K {VERSION}")
    a = p.parse_args()
    Handler.extra_hosts = frozenset(
        h.strip().lower() for h in a.allow_host if h.strip()
    )
    try:
        server = ThreadingHTTPServer((a.host, a.port), Handler)
    except OSError as e:
        sys.exit(
            f"Cannot listen on {a.host}:{a.port} ({e.strerror or e}). "
            "Another TimeSec-K server may still be running: stop it, or choose "
            f"another port with --port {a.port + 1} (make demo PORT={a.port + 1})."
        )
    print(f"TimeSec-K Demo at http://{a.host}:{a.port} (Ctrl+C to stop)", flush=True)
    # A terminal-only Linux session has no browser to open; webbrowser would
    # start a text browser inside the server's terminal there.
    if a.open and (
        not sys.platform.startswith("linux")
        or os.environ.get("DISPLAY")
        or os.environ.get("WAYLAND_DISPLAY")
    ):
        import threading, webbrowser

        threading.Timer(
            0.5, webbrowser.open, (f"http://{a.host}:{a.port}/demo",)
        ).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
