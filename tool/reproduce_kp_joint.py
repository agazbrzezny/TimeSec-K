#!/usr/bin/env python3
"""Reproduce joint-action vs singleton controls; preserve native SMT and solver output."""

from pathlib import Path
import argparse, concurrent.futures, hashlib, json, subprocess, sys, tempfile
from sstis_engine import MODELS, model_dir, ENGINES, solve_sstis, map_for_group
from kp_finite_knowledge import verify_compiled
from kp_joint_oracle import audit_compilation
from trace_audit import audit_root
from property_atoms import atoms
from threading import Lock

HERE = Path(__file__).resolve().parent


def cases():
    s = "sstis_kp_two_honest_serial"
    j = "sstis_kp_two_honest_joint"
    r = "sstis_kp_relay_joint"
    c = "sstis_kp_relay_compromised_joint"
    # p1 and p9: both first sends in transit. Both normal final locations: p6 and p14.
    for model, engine, k, query, expect, root in [
        (s, "sstis", 2, "EF(p1 & p9)", "unsat", [1, 9]),
        (s, "sstiis", 2, "EF(p1 & p9)", "unsat", [1, 9]),
        (j, "sstis", 2, "EF(p1 & p9)", "sat", [1, 9]),
        (s, "sstis", 4, "EF(p1 & p9)", "sat", [1, 9]),
        (s, "sstiis", 4, "EF(p1 & p9)", "sat", [1, 9]),
        (j, "sstis", 4, "EF(p2 & p10)", "sat", [2, 10]),
        (r, "sstis", 2, "EF(p1 & p9)", "unsat", [1, 9]),
        (c, "sstis", 2, "EF(p1 & p9)", "unsat", [1, 9]),
        (r, "sstis", 4, "EF(p1 & p9)", "sat", [1, 9]),
        (j, "sstis", 12, "EF(p6 & p14)", "sat", [6, 14]),
        (s, "sstis", 12, "EF(p6 & p14)", "unsat", [6, 14]),
        (s, "sstiis", 12, "EF(p6 & p14)", "unsat", [6, 14]),
        (r, "sstis", 2, "EF(p50)", "unsat", [50]),
        (j, "sstis", 2, "EF(p139)", "sat", [139]),
        (j, "sstis", 2, "EF(p139 & E[A,B,I](p65))", "unsat", [139]),
        (j, "sstis", 2, "EF(p139 & ~E[A,B,I](p65))", "sat", [139]),
    ]:
        yield dict(
            model=model,
            engine=engine,
            bound=k,
            formula=query,
            expected=expect,
            root_atoms=root,
        )


def check(pair):
    i, case, out = pair
    model = case["model"]
    entry = MODELS[model]
    d = model_dir(model)
    folder = out / f"{i:02d}"
    folder.mkdir()
    row = {
        **case,
        "case": i,
        "status": "unknown",
        "model_sha256": entry["model_sha256"],
    }
    verify_compiled(d, entry)
    exe = HERE / "bmc_archive/bin" / (ENGINES[case["engine"]] + "-K-archive")
    try:
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            (wd / "model.nta").write_bytes((d / "model.nta").read_bytes())
            (wd / "query.efo").write_text(case["formula"] + "\nend\n")
            (wd / "obs").write_text(map_for_group(d / "kp_message.obs", "ABI"))
            cmd = [
                str(exe),
                "--only-last",
                "--k-agent-map",
                str(wd / "obs"),
                str(wd / "model"),
                str(wd / "query"),
                str(case["bound"]),
            ]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
            (folder / "generator.txt").write_text(p.stdout + p.stderr)
            p.check_returncode()
            smt = (wd / f'model-k{case["bound"]}.smt').read_bytes()
            f = folder / "query.smt2"
            f.write_bytes(smt)
            row["smt_sha256"] = hashlib.sha256(smt).hexdigest()
            q = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "solver_worker.py"),
                    str(f),
                    str(folder / "solver.txt"),
                    "--timeout-ms",
                    "12000",
                    "--witness",
                ],
                capture_output=True,
                text=True,
                timeout=35,
            )
            q.check_returncode()
            result = json.loads(q.stdout.strip().splitlines()[-1])
            row.update(result)
            root = result.get("root_witness")
            row["witness_audit"] = audit_root(
                d / "model.nta",
                root,
                case["engine"],
                None,
                json.loads((d / "observer_metadata.json").read_text()),
            )
            if root:
                props = atoms(d / "model.nta")
                final = root[-1]["locations"]
                row["all_root_atoms_verified"] = all(
                    any(
                        final[str(loc["component"])] == loc["location"]
                        for loc in props[a]["locations"]
                    )
                    for a in case["root_atoms"]
                )
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        row["error"] = str(e)[:250]
    (folder / "result.json").write_text(json.dumps(row, indent=2) + "\n")
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    audits = {}
    for key, entry in MODELS.items():
        if entry.get("joint_experiment"):
            d = model_dir(key)
            audits[key] = audit_compilation(
                (d / "source.nta").read_text(),
                (d / "model.nta").read_text(),
                (d / "kp_message.obs").read_text(),
                json.loads((d / "observer_metadata.json").read_text()),
                d / "model.protoc",
            )
    (out / "compilation_audits.json").write_text(json.dumps(audits, indent=2) + "\n")
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for row in ex.map(check, [(i, c, out) for i, c in enumerate(cases(), 1)]):
            rows.append(row)
            print(
                row["case"],
                row["engine"],
                row["model"],
                row["bound"],
                row["formula"],
                row["status"],
                (row.get("witness_audit") or {}).get("status"),
                flush=True,
            )
            with (out / "results.jsonl").open("a") as f:
                f.write(json.dumps(row) + "\n")
    (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(
        "Total",
        len(rows),
        "expected",
        sum(r["status"] == r["expected"] for r in rows),
        "validated SAT roots",
        sum(
            (r.get("witness_audit") or {}).get("status") == "validated"
            and r.get("all_root_atoms_verified")
            for r in rows
        ),
        flush=True,
    )
    if any(
        r["status"] != r["expected"]
        or (
            r["status"] == "sat"
            and (
                (r.get("witness_audit") or {}).get("status") != "validated"
                or not r.get("all_root_atoms_verified")
            )
        )
        for r in rows
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
