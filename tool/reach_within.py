"""Bounded prefix-union reachability: disjunction of independently native cuts.
SAT from any cut is decisive; UNSAT only if every cut 0..k is UNSAT.
A timeout or incomplete enumeration never becomes UNSAT.
"""

from pathlib import Path
import hashlib, json, subprocess, sys, tempfile, time
from trace_audit import audit_root

HERE = Path(__file__).parent


def check(
    nta,
    executable,
    query,
    engine,
    limit,
    root_atom,
    metadata,
    witness=True,
    total_seconds=75,
):
    start = time.monotonic()
    reports = []
    pieces = []
    logs = []
    answer = None
    checked = None
    root = None
    audit = None
    note = "No validated root witness."
    with tempfile.TemporaryDirectory(prefix="timesec-prefix-union-") as td:
        wd = Path(td)
        (wd / "model.nta").write_bytes(nta.read_bytes())
        (wd / "query.efo").write_text(query + "\nend\n")
        for depth in range(limit + 1):
            remaining = total_seconds - (time.monotonic() - start)
            if remaining <= 1:
                break
            try:
                p = subprocess.run(
                    [
                        str(executable),
                        "--only-last",
                        str(wd / "model"),
                        str(wd / "query"),
                        str(depth),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=min(12, remaining),
                )
                if p.returncode:
                    raise RuntimeError("Native emitter failed: " + p.stderr[-180:])
                smtf = wd / f"model-k{depth}.smt"
                smt = smtf.read_text()
                rawfile = wd / "solver.txt"
                pieces.append(f"; Independent native cut {depth}\n(reset)\n" + smt)
                digest = hashlib.sha256(smt.encode()).hexdigest()
                remaining = total_seconds - (time.monotonic() - start)
                if remaining <= 0:
                    break
                cmd = [
                    sys.executable,
                    str(HERE / "solver_worker.py"),
                    str(smtf),
                    str(rawfile),
                    "--timeout-ms",
                    str(max(100, min(4000, int(remaining * 1000)))),
                ] + (["--witness"] if witness else [])
                q = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=min(22, remaining)
                )
                if q.returncode:
                    raise RuntimeError("Solver worker failed: " + q.stderr[-180:])
                r = json.loads(q.stdout.strip().splitlines()[-1])
                status = r["status"]
                logs.append(f"cut {depth}: " + rawfile.read_text()[:100])
                reports.append({"depth": depth, "status": status, "smt_sha256": digest})
                if status == "sat":
                    answer = "sat"
                    checked = depth
                    root = r.get("root_witness")
                    audit = audit_root(nta, root, engine, root_atom, metadata)
                    note = r.get("witness_note") or note
                    if audit and audit["status"] != "validated":
                        root = None
                        note = (
                            "Independent replay failed; SAT verdict unchanged: "
                            + audit.get("reason", "")
                        )
                    if audit and audit["status"] == "validated":
                        note = audit["scope"]
                    break
            except (
                subprocess.TimeoutExpired,
                RuntimeError,
                OSError,
                ValueError,
                KeyError,
                IndexError,
            ) as exc:
                reports.append(
                    {"depth": depth, "status": "unknown", "reason": str(exc)[:180]}
                )
        if answer is None:
            answer = (
                "unsat"
                if len(reports) == limit + 1
                and all(r["status"] == "unsat" for r in reports)
                else "unknown"
            )
    return {
        "status": answer,
        "checked_depth": checked,
        "depth_results": reports,
        "root_witness": root,
        "witness_audit": audit,
        "witness_note": note,
        "elapsed_s": round(time.monotonic() - start, 3),
        "smt": "\n".join(pieces),
        "solver": json.dumps(
            {
                "status": answer,
                "requested_max_depth": limit,
                "first_sat_depth": checked,
                "depth_results": reports,
                "solver_excerpt": logs,
            },
            indent=2,
        ),
    }
