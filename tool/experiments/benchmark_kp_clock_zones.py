#!/usr/bin/env python3
"""Reproducible cold-process exact-cut KP DBM vs native SSTIIS benchmark.

Only completed SAT/UNSAT decisions count. No witness reconstruction in either
engine; modal algorithms still construct/check their relation certificates.
The DBM explores the complete finite graph before querying the exact cut.
The native reachability path emits SMT and calls Z3; modal queries enumerate
all bounded endpoint signatures, then evaluate the finite modal operator.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, csv, ctypes, ctypes.util, hashlib, json, os, platform, resource
import shutil, signal, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from collections import defaultdict
from kp_clock_zones import Exploration, Model
from reproduce_kp_clock_zones import ROOT, SUITES, REACH, MODAL

HERE = Path(__file__).resolve().parents[1]
ARCHIVE = HERE / "bmc_archive/bin"
BINARY = ARCHIVE / "smtreach4tiis-K-archive"
CHECKER = ARCHIVE / "common-knowledge-exact"
ENGINES = ("dbm", "native")
# Chosen before measuring: two zero-deadline verdicts, a timely run, two
# replay policies, longer binding, and K/D/C over the same timing policy.
PILOT = (
    (0, "zero", "completion"),
    (0, "single", "completion"),
    (0, "single", "own_rejection_unknown"),
    (1, "shape_both", "old_age_rejection_while_timely"),
    (1, "nonce_both", "wrong_acceptance"),
    (2, "both_reports", "own_age_report_unknown"),
    (2, "both_reports", "distributed_age_report_unknown"),
    (2, "both_reports", "common_age_report_unknown"),
    (3, "timed_shape", "wrong_binding_completion"),
)
FILES = ("model.nta", "model.protoc", "kp_message.obs", "observer_metadata.json")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest(folder):
    return {f: sha(folder / f) for f in FILES}


def query_catalog(profile):
    queries = []
    for i, suite in enumerate(SUITES):
        folder = ROOT / "evidence" / suite
        arch = json.loads((folder / "verified_results.json").read_text())
        if arch["status"] != "validated":
            raise ValueError("Historical report incomplete")
        for q in arch["queries"]:
            if profile == "pilot" and (i, q["case"], q["test"]) not in PILOT:
                continue
            case = folder / q["case"]
            expected = arch["models"][q["case"]]["model_sha256"]
            hashes = manifest(case)
            if hashes["model.nta"] != expected:
                raise ValueError("Archived model hash mismatch")
            if q.get("model_sha256") and q["model_sha256"] != expected:
                raise ValueError("Archived query hash mismatch")
            f = q["formula"]
            match = REACH.fullmatch(f) or MODAL.fullmatch(f)
            if not match:
                raise ValueError("Unsupported formula: " + f)
            queries.append(
                {
                    "id": f'{i}/{q["case"]}/{q["test"]}',
                    "folder": str(case.relative_to(ROOT)),
                    "formula": f,
                    "bound": q["bound"],
                    "expected": q["status"],
                    "kind": "reach" if REACH.fullmatch(f) else "modal",
                    "hashes": hashes,
                }
            )
    if profile == "pilot" and len(queries) != len(PILOT):
        raise ValueError("Pilot catalog incomplete")
    return queries


def max_rss_kib():
    # getrusage: maximum RSS of the largest individual process (self or
    # waited-for child), not the concurrent sum of process-tree memory.
    raw = max(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
    )
    return raw / 1024 if sys.platform == "darwin" else raw


def solve_worker(q, engine):
    start = time.perf_counter()
    folder = ROOT / q["folder"]
    hashes = manifest(folder)
    if hashes != q["hashes"]:
        raise ValueError("Input hash mismatch")
    m = Model(folder)
    validated = time.perf_counter()
    f = q["formula"]
    k = q["bound"]
    if engine == "dbm":
        e = Exploration(m)
        built = time.perf_counter()
        if a := REACH.fullmatch(f):
            r = e.reach(int(a[1]), k, include_witness=False)
        elif a := MODAL.fullmatch(f):
            r = e.modal(
                int(a[1]),
                int(a[5]),
                a[3],
                tuple(a[4].split(",")),
                bool(a[2]),
                k,
                include_witness=False,
            )
        else:
            raise ValueError("Unsupported formula")
        status = {"reachable": "sat", "unreachable": "unsat"}[r["status"]]
        detail = {
            "exploration_s": built - validated,
            "query_s": time.perf_counter() - built,
            "zones": len(e.nodes),
            "locations": len(e.representatives),
            "clock_count": m.clocks,
        }
        if "world_count" in r:
            detail["world_count"] = r["world_count"]
    elif engine == "native":
        if a := REACH.fullmatch(f):
            with tempfile.TemporaryDirectory(prefix="kp-benchmark-") as td:
                p = Path(td)
                (p / "model.nta").write_text(m.text)
                (p / "query.efo").write_text(f + "\nend\n")
                (p / "observers.obs").write_text(
                    (folder / "kp_message.obs").read_text()
                )
                cmd = [
                    str(BINARY),
                    "--only-last",
                    "--k-agent-map",
                    str(p / "observers.obs"),
                    str(p / "model"),
                    str(p / "query"),
                    str(k),
                ]
                subprocess.run(
                    cmd, cwd=td, capture_output=True, text=True, timeout=40, check=True
                )
                smt = p / f"model-k{k}.smt"
                encoded = time.perf_counter()
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(HERE / "solver_worker.py"),
                        str(smt),
                        str(p / "z3-output.txt"),
                    ],
                    cwd=td,
                    capture_output=True,
                    text=True,
                    timeout=42,
                    check=True,
                )
                status = json.loads(proc.stdout.strip().splitlines()[-1])["status"]
                detail = {
                    "encoding_s": encoded - validated,
                    "solver_worker_s": time.perf_counter() - encoded,
                    "smt_bytes": smt.stat().st_size,
                    "smt_sha256": sha(smt),
                    "clock_count": m.clocks,
                }
        elif a := MODAL.fullmatch(f):
            from exact_common_finite import exact_check

            v = exact_check(
                folder / "model.nta",
                (folder / "kp_message.obs").read_text(),
                "sstiis",
                k,
                negated=bool(a[2]),
                proposition=int(a[5]),
                root_depth=k,
                operator=a[3],
                members=tuple(a[4].split(",")),
                root_proposition=int(a[1]),
                allow_bound24=True,
            )
            status = v["status"]
            detail = {
                "quotient_s": v["elapsed_s"],
                "world_count": v["world_count"],
                "clock_count": m.clocks,
                "relation_check": v["independent_relation_check"],
            }
        else:
            raise ValueError("Unsupported formula")
    else:
        raise ValueError("Invalid engine")
    finished = time.perf_counter()
    return {
        "status": status,
        "validation_s": validated - start,
        "core_s": finished - validated,
        "worker_s": finished - start,
        "max_individual_rss_kib": max_rss_kib(),
        "detail": detail,
        "hashes": hashes,
    }


def run_trial(q, engine, repeat, timeout):
    row = {"query_id": q["id"], "engine": engine, "repeat": repeat}
    start = time.perf_counter()
    proc = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--worker",
            engine,
            "--query-json",
            json.dumps(q),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
        return {
            **row,
            "status": "timeout",
            "wall_s": time.perf_counter() - start,
            "limit_s": timeout,
        }
    elapsed = time.perf_counter() - start
    if proc.returncode:
        return {
            **row,
            "status": "error",
            "wall_s": elapsed,
            "error": (err + "\n" + out)[-1200:],
        }
    try:
        r = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {
            **row,
            "status": "error",
            "wall_s": elapsed,
            "error": "Invalid worker output",
        }
    if r["hashes"] != q["hashes"]:
        raise ValueError("Worker model identity mismatch")
    return {
        **row,
        **r,
        "wall_s": elapsed,
        "matches_expected": r["status"] == q["expected"],
    }


def summarize(queries, trials, repeats):
    by = defaultdict(list)
    for t in trials:
        by[t["query_id"], t["engine"]].append(t)
    rows = []
    for q in queries:
        for e in ENGINES:
            records = by[q["id"], e]
            ok = [
                x
                for x in records
                if x["status"] in ("sat", "unsat") and x.get("matches_expected")
            ]
            row = {k: q[k] for k in ("id", "kind", "formula", "bound", "expected")}
            row.update(
                engine=e,
                attempts=len(records),
                completed_correct=len(ok),
                expected_repeats=repeats,
                wrong=sum(
                    t["status"] in ("sat", "unsat") and not t.get("matches_expected")
                    for t in records
                ),
                timeouts=sum(t["status"] == "timeout" for t in records),
                other_failures=sum(
                    t["status"] not in ("sat", "unsat", "timeout") for t in records
                ),
            )
            # Never aggregate a partial set as a complete paired comparison.
            if len(ok) == repeats and len(records) == repeats:
                for key in ("wall_s", "core_s", "max_individual_rss_kib"):
                    vals = [t[key] for t in ok]
                    row[key + "_median"] = statistics.median(vals)
                    row[key + "_min"] = min(vals)
                    row[key + "_max"] = max(vals)
            rows.append(row)
    pairs = []
    for q in queries:
        a, b = [
            next(x for x in rows if x["id"] == q["id"] and x["engine"] == e)
            for e in ENGINES
        ]
        if "wall_s_median" in a and "wall_s_median" in b:
            pairs.append(
                {
                    "id": q["id"],
                    "kind": q["kind"],
                    "formula": q["formula"],
                    "bound": q["bound"],
                    "expected": q["expected"],
                    "dbm_wall_s": a["wall_s_median"],
                    "native_wall_s": b["wall_s_median"],
                    "native_over_dbm_wall": b["wall_s_median"] / a["wall_s_median"],
                    "dbm_rss_kib": a["max_individual_rss_kib_median"],
                    "native_rss_kib": b["max_individual_rss_kib_median"],
                }
            )
    return rows, pairs


def environment():
    lib = ctypes.util.find_library("z3")
    z3 = shutil.which("z3")
    version = None
    if lib:
        try:
            dll = ctypes.CDLL(lib)
            dll.Z3_get_full_version.restype = ctypes.c_char_p
            version = dll.Z3_get_full_version().decode()
        except Exception:
            pass

    def read(p):
        try:
            return Path(p).read_text().strip()
        except OSError:
            return None

    cpuinfo = read("/proc/cpuinfo") or ""
    cpu = next(
        (
            x.split(":", 1)[1].strip()
            for x in cpuinfo.splitlines()
            if x.startswith("model name")
        ),
        platform.processor(),
    )
    return {
        "platform": platform.platform(),
        "python": sys.version,
        "cpu": cpu,
        "logical_cpu_count": os.cpu_count(),
        "affinity_count": (
            len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
        ),
        "cgroup_cpu_max": read("/sys/fs/cgroup/cpu.max"),
        "cgroup_memory_max": read("/sys/fs/cgroup/memory.max"),
        "z3_library": lib,
        "z3_library_version": version,
        "z3_cli": z3,
        "z3_cli_version": (
            subprocess.check_output([z3, "--version"], text=True).strip()
            if z3
            else None
        ),
        "native_binary_sha256": {p.name: sha(p) for p in (BINARY, CHECKER)},
        "benchmark_sha256": sha(__file__),
        "dbm_sha256": sha(HERE / "kp_clock_zones.py"),
    }


def benchmark(out, profile, repeats, timeout):
    queries = query_catalog(profile)
    out.mkdir(parents=True, exist_ok=False)
    data = {
        "status": "running",
        "profile": profile,
        "repeats": repeats,
        "trial_timeout_s": timeout,
        "environment": environment(),
        "protocol": "Sequential fresh workers, exact depth; cold algorithm state, not cold OS caches. Both run Model audit. No concrete witness generation. Native reach = SMT emission + isolated Z3; native modal = bounded endpoint enumeration + native closure and oracle. DBM = complete finite exploration + exact query. Wall includes process startup; RSS is maximum individual process, not total tree. Alternating engine order.",
        "queries": queries,
        "trials": [],
    }

    def save():
        rows, pairs = summarize(queries, data["trials"], repeats)
        data.update(summary=rows, paired=pairs)
        tmp = out / "benchmark.json.tmp"
        tmp.write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
        tmp.replace(out / "benchmark.json")
        for name, records in [("summary.csv", rows), ("paired.csv", pairs)]:
            if records:
                fields = list(dict.fromkeys(k for r in records for k in r))
                with (out / name).open("w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=fields)
                    w.writeheader()
                    w.writerows(records)

    save()
    for i, q in enumerate(queries):
        for r in range(repeats):
            order = ENGINES if (i + r) % 2 == 0 else ENGINES[::-1]
            for e in order:
                t = run_trial(q, e, r + 1, timeout)
                data["trials"].append(t)
                save()
                print(q["id"], r + 1, e, t["status"], f'{t["wall_s"]:.3f}s', flush=True)
    data["status"] = "completed"
    save()
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path)
    p.add_argument("--profile", choices=("pilot", "full"), default="pilot")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--timeout", type=float, default=45)
    p.add_argument("--worker", choices=ENGINES, help=argparse.SUPPRESS)
    p.add_argument("--query-json", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.worker:
        print(
            json.dumps(
                solve_worker(json.loads(a.query_json), a.worker), allow_nan=False
            )
        )
        sys.exit(0)
    if not a.output or not 1 <= a.repeats <= 20 or not 1 <= a.timeout <= 180:
        p.error("Require output, repeats 1..20, timeout 1..180 s")
    r = benchmark(a.output.resolve(), a.profile, a.repeats, a.timeout)
    print("Complete matched pairs:", len(r["paired"]), "/", len(r["queries"]))
