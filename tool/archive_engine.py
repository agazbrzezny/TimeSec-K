"""Bounded epistemic runs on ORIGINAL archived 2019-style TIS/TIIS test .nta files.

The extended binaries are compiled from the user's archive, with the V61 K
encoding and C++ E/D/singleton-C preprocessing explicitly documented.
These four examples are *test automata*, not the missing protocol collection.
"""

from __future__ import annotations
import hashlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from exact_common_finite import exact_check
from native_status import EnginesNotBuilt

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "bmc_archive"
MODELS = {
    "test1": {
        "label": "Archive test1 · two synchronized automata",
        "bound": 2,
        "components": 2,
    },
    "test2": {"label": "Archive test2 · timing fixture", "bound": 2, "components": 2},
    "test_le": {
        "label": "Archive test_le · clock guard fixture",
        "bound": 2,
        "components": 2,
    },
    "test_big": {
        "label": "Archive test_big · three automata",
        "bound": 4,
        "components": 3,
    },
}
ENGINES = {"tis": "smtreach4tis", "tiis": "smtreach4tiis"}
QUERIES = {
    "reach",
    "fail_good",
    "good_fail",
    "know_good",
    "not_know_good",
    "know_b",
    "not_know_b",
    "everyone",
    "not_everyone",
    "distributed",
    "not_distributed",
    "common",
    "not_common",
    "common_depth1",
    "not_common_depth1",
    "common_depth2",
    "not_common_depth2",
}


def compile_archive_query(key: str, group: str) -> str:
    if key not in QUERIES:
        raise ValueError("Unsupported archival formula")
    if group not in ("AB", "A", "B"):
        raise ValueError("Unsupported knowledge group")
    if key == "reach":
        return "EF(p1)"
    if key in {
        "common_depth1",
        "not_common_depth1",
        "common_depth2",
        "not_common_depth2",
    }:
        if group != "AB":
            raise ValueError("C-depth is for A/B only; singleton C is exact K.")
        n = "1" if key.endswith("depth1") else "2"
        return f"EF(p1 & {'~' if key.startswith('not_') else ''}C{n}[A,B](p1))"

    if key == "fail_good":
        return "EF(p1 & Kbar[A](p1))"
    if key == "good_fail":
        return "EF(p1 & Kbar[A](p1))"
    if key in ("know_good", "not_know_good", "know_b", "not_know_b"):
        a = "B" if "know_b" in key else "A"
        return f"EF(p1 & {'~' if key.startswith('not_') else ''}K[{a}](p1))"
    # The *actual C++ archive derivative* preprocesses these operators.
    members = "A,B" if group == "AB" else group
    if key in (
        "everyone",
        "not_everyone",
        "distributed",
        "not_distributed",
        "common",
        "not_common",
        "common_depth1",
        "not_common_depth1",
        "common_depth2",
        "not_common_depth2",
    ):
        op = "E" if "everyone" in key else "D" if "distributed" in key else "C"
        if op == "C" and group == "AB":
            return f"EF(p1 & {'~' if key.startswith('not_') else ''}C[A,B](p1))"
        neg = "~" if key.startswith("not_") else ""
        return f"EF(p1 & {neg}{op}[{members}](p1))"
    raise ValueError("Unsupported archival query")


def validate_archive(payload: dict) -> tuple[str, str, str, str, str]:
    if not isinstance(payload, dict):
        raise ValueError("Request must be JSON object")
    model = payload.get("model", "")
    engine = payload.get("engine", "tis")
    formula = payload.get("formula", "reach")
    group = payload.get("group", "AB")
    quantum = payload.get("quantum", "exact")
    if model not in MODELS:
        raise ValueError("Unknown model; only packaged archive fixtures are allowed")
    if engine not in ENGINES:
        raise ValueError("Unsupported TIS/TIIS engine")
    if quantum != "exact":
        raise ValueError(
            "Archive test fixtures have no declared event-age observation; select exact time"
        )
    compile_archive_query(formula, group)
    return model, engine, formula, group, quantum


def solve_archive(payload: dict, artifact_store: dict, lock) -> dict:
    model, engine, key, group, quantum = validate_archive(payload)
    spec = MODELS[model]
    path = ARCHIVE / "bin" / (ENGINES[engine] + "-K-archive")
    if not path.is_file() or not os.access(path, os.X_OK):
        raise EnginesNotBuilt()
    original = HERE / "archived_models" / ENGINES[engine] / (model + ".nta")
    if not original.is_file():
        raise RuntimeError("Missing archived automata file")
    query = compile_archive_query(key, group)
    bound = spec["bound"]
    started = time.monotonic()
    if key in ("common", "not_common") and group == "AB":
        obs = "A: 0\nB: 1\nG: 0 1\n"
        out = exact_check(
            original, obs, engine, bound, negated=key == "not_common", proposition=1
        )
        smt = out.pop("smt_for_bound")
        solver = json.dumps(
            {
                "worlds": out["worlds"],
                "per_depth": out["per_depth"],
                "smt_hashes": out["smt_hashes"],
                "closure": out["closure"],
                "component_count": out["component_count"],
                "witness_path": out["witness_path"],
                "witness_agent_links": out["witness_agent_links"],
            },
            indent=2,
        )
        token = hashlib.sha256((solver + str(time.time_ns())).encode()).hexdigest()[:16]
        with lock:
            if len(artifact_store) > 20:
                artifact_store.pop(next(iter(artifact_store)))
            artifact_store[token] = {
                "smt": smt,
                "solver": solver,
                "generator": "Exhaustive SMT finite quotient + native C++ C_G closure",
                "observers": obs,
                "formula": query,
            }
        return {
            "status": out["status"],
            "engine": engine.upper(),
            "model": model,
            "model_label": spec["label"],
            "formula": query,
            "query_key": key,
            "group": group,
            "query_scope": out["scope"],
            "profile": "archived_components",
            "profile_label": "Components 0/1 discrete",
            "observer_map": obs,
            "quantum": quantum,
            "bound": bound,
            "elapsed_s": round(time.monotonic() - started, 3),
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "exact_bounded_common": True,
            "finite_world_classes": out["world_count"],
            "finite_components": out["component_count"],
            "artifact": token,
            "interpretation": "Exact on exhaustive finite endpoint-observation quotient at this BMC bound; NOT unbounded dense-time common knowledge.",
            "recorded_expected": None,
        }
    with tempfile.TemporaryDirectory(prefix="timesec-archive-") as td:
        d = Path(td)
        shutil.copyfile(original, d / "model.nta")
        (d / "query.efo").write_text(query + "\nend\n", encoding="utf8")
        # In these small historical examples A and B label automata indices 0/1;
        # this is a declared *test observation*, not a claim about role semantics.
        views = "A: 0\nB: 1\nG: 0 1\n"
        (d / "views.obs").write_text(views, encoding="utf8")
        cmd = [
            str(path),
            "--only-last",
            "--k-agent-map",
            str(d / "views.obs"),
            str(d / "model"),
            str(d / "query"),
            str(bound),
        ]
        gen = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=40)
        if gen.returncode != 0:
            raise RuntimeError(
                "Archived C++ translator error: " + (gen.stderr + gen.stdout)[-1300:]
            )
        smtfile = d / f"model-k{bound}.smt"
        if not smtfile.is_file():
            raise RuntimeError("Archive translator failed to emit SMT-LIB")
        smt = smtfile.read_text("utf8")
        resultfile = d / "solver.txt"
        sol = subprocess.run(
            [
                sys.executable,
                str(HERE / "solver_worker.py"),
                str(smtfile),
                str(resultfile),
            ],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=33,
        )
        if sol.returncode:
            raise RuntimeError(
                "Z3 archive query failed: " + (sol.stderr + sol.stdout)[-1100:]
            )
        status = json.loads(sol.stdout.strip().splitlines()[-1])["status"]
        solver = resultfile.read_text("utf8", errors="replace")
        token = hashlib.sha256((smt + str(time.time_ns())).encode()).hexdigest()[:16]
        with lock:
            if len(artifact_store) > 20:
                artifact_store.pop(next(iter(artifact_store)))
            artifact_store[token] = {
                "smt": smt,
                "solver": solver,
                "generator": gen.stdout + "\n" + gen.stderr,
                "observers": views,
                "formula": query,
            }
        return {
            "status": status,
            "engine": engine.upper(),
            "model": model,
            "model_label": spec["label"],
            "formula": query,
            "query_key": key,
            "group": group,
            "common_depth": (
                1 if key.endswith("depth1") else 2 if key.endswith("depth2") else None
            ),
            "query_scope": "Archived test automata: A=component 0, B=component 1. Endpoint observations; finite bound only. C1/C2 are finite epistemic unfoldings, NOT exact C_G. Not a security-protocol benchmark.",
            "profile": "archived_components",
            "profile_label": "Archive test observers: components 0 and 1",
            "observer_map": views,
            "quantum": quantum,
            "bound": bound,
            "elapsed_s": round(time.monotonic() - started, 3),
            "smt_bytes": len(smt.encode()),
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "artifact": token,
            "interpretation": (
                "A bounded witness exists for the selected archived test automaton."
                if status == "sat"
                else (
                    "No bounded witness found for this archived test automaton."
                    if status == "unsat"
                    else "Solver returned unknown for this archive fixture."
                )
            ),
            "recorded_expected": None,
        }
