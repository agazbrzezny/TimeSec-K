#!/usr/bin/env python3
"""Reproduce the six source-preserving finite term-knowledge experiments.

Each SMT file is freshly emitted by the native C++ engine. Every cut in a
within query is checked independently; incomplete sweeps never mean UNSAT.
SAT witness recovery is optional and cannot change the original verdict.
"""

import _paths  # noqa: F401
import argparse, concurrent.futures, hashlib, json, subprocess, sys, tempfile
from pathlib import Path
from sstis_engine import MODELS, model_dir, ENGINES, map_for_group
from kp_finite_knowledge import verify_compiled
from solver_worker import z3_solve
from trace_audit import audit_root

HERE = Path(__file__).resolve().parents[1]


def cases():
    for engine in ("sstis", "sstiis"):
        for mode, term, bound, within, expected, modal in [
            ("protected", "I:Ta#1", 12, True, "unsat", None),
            ("compromised", "I:Ta#1", 12, False, "sat", None),
            ("relay", "I:Ta#1", 24, False, "unsat", None),
            ("relay", "I:<KA,Ta#1|Tb#1>", 24, False, "sat", None),
            ("relay_compromised", "I:Ta#1", 24, False, "sat", None),
            ("construction", None, 16, True, "unsat", None),
            ("construction_compromised", None, 8, False, "sat", None),
            ("compromised", "I:Ta#1", 8, False, "sat", "positive"),
            ("compromised", "I:Ta#1", 8, False, "unsat", "negative"),
        ]:
            yield dict(
                engine=engine,
                mode=mode,
                term=term,
                bound=bound,
                within=within,
                expected=expected,
                modal=modal,
            )


def check(case, out):
    engine = case["engine"]
    mode = case["mode"]
    key = "sstis_kp_" + mode
    entry = MODELS[key]
    directory = model_dir(key)
    verify_compiled(directory, entry)
    kp = entry["kp_experiment"]
    atom = (
        kp["properties"][case["term"]] if case["term"] else kp["constructor_send_atom"]
    )
    modal = case["modal"]
    query = (
        f'EF({atom} & {"~" if modal=="negative" else ""}K[I]({atom}))'
        if modal
        else f"EF({atom})"
    )
    executable = HERE / "bmc_archive" / "bin" / (ENGINES[engine] + "-K-archive")
    folder = out / (
        engine
        + "_"
        + mode
        + "_"
        + (modal or ("ciphertext" if case["term"] and "<" in case["term"] else "reach"))
    )
    folder.mkdir(parents=True, exist_ok=False)
    row = dict(
        case,
        model=key,
        formula=query,
        model_sha256=entry["model_sha256"],
        cuts=[],
        status="unknown",
    )
    try:
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            (wd / "model.nta").write_bytes((directory / "model.nta").read_bytes())
            (wd / "query.efo").write_text(query + "\nend\n")
            (wd / "observers.obs").write_text(
                map_for_group(directory / "kp_message.obs", "I" if modal else "AB")
            )
            for k in range(case["bound"] + 1) if case["within"] else [case["bound"]]:
                cmd = [
                    str(executable),
                    "--only-last",
                    "--k-agent-map",
                    str(wd / "observers.obs"),
                    str(wd / "model"),
                    str(wd / "query"),
                    str(k),
                ]
                try:
                    p = subprocess.run(
                        cmd, cwd=td, capture_output=True, text=True, timeout=20
                    )
                    p.check_returncode()
                    s = (wd / f"model-k{k}.smt").read_text()
                    f = folder / f"k{k}.smt2"
                    f.write_text(s)
                    status, raw = z3_solve(s, timeout=12000)
                    (folder / f"k{k}.txt").write_text(raw)
                    row["cuts"].append(
                        dict(
                            depth=k,
                            status=status,
                            smt_sha256=hashlib.sha256(s.encode()).hexdigest(),
                        )
                    )
                    if status == "sat":
                        row["status"] = "sat"
                        row["checked_depth"] = k
                        q = subprocess.run(
                            [
                                sys.executable,
                                str(HERE / "solver_worker.py"),
                                str(f),
                                str(folder / "witness.txt"),
                                "--witness-only",
                            ],
                            capture_output=True,
                            text=True,
                            timeout=15,
                        )
                        if q.returncode == 0:
                            r = json.loads(q.stdout.strip().splitlines()[-1])
                            rows = r.get("root_witness")
                            row["witness_note"] = r.get("witness_note")
                            row["witness_audit"] = audit_root(
                                directory / "model.nta",
                                rows,
                                engine,
                                int(atom[1:]),
                                json.loads(
                                    (directory / "observer_metadata.json").read_text()
                                ),
                            )
                            row["root_witness"] = rows
                        else:
                            row["witness_note"] = (
                                "Witness subprocess failed; SAT unchanged."
                            )
                        break
                except (
                    subprocess.SubprocessError,
                    OSError,
                    ValueError,
                    RuntimeError,
                ) as e:
                    row["cuts"].append(
                        dict(depth=k, status="unknown", reason=str(e)[:300])
                    )
            if (
                row["status"] != "sat"
                and len(row["cuts"]) == (case["bound"] + 1 if case["within"] else 1)
                and all(c["status"] == "unsat" for c in row["cuts"])
            ):
                row["status"] = "unsat"
    except Exception as e:
        row["error"] = str(e)
    (folder / "result.json").write_text(json.dumps(row, indent=2) + "\n")
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if (out / "results.jsonl").exists():
        raise SystemExit("Choose a new output directory")
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for r in ex.map(lambda c: check(c, out), cases()):
            print(
                r["engine"],
                r["mode"],
                r["formula"],
                r["status"],
                len(r["cuts"]),
                r.get("checked_depth"),
                (r.get("witness_audit") or {}).get("status"),
                flush=True,
            )
            with (out / "results.jsonl").open("a") as f:
                f.write(json.dumps(r) + "\n")
    rows = [
        json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()
    ]
    (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(
        "Total",
        len(rows),
        "expected",
        sum(r["status"] == r["expected"] for r in rows),
        "validated SAT roots",
        sum((r.get("witness_audit") or {}).get("status") == "validated" for r in rows),
        flush=True,
    )
    if not all(r["status"] == r["expected"] for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
