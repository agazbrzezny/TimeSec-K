#!/usr/bin/env python3
"""Reproduce the explicit key ownership, four-agent and WMF replay controls.
SMT results are independent of expected statuses; retain UNKNOWN and incomplete
witness recovery. Native exact group evaluation is checked against a complete
SMT quotient and a separate relation matrix, not a second solver verdict.
"""

import _paths  # noqa: F401
from pathlib import Path
import argparse, concurrent.futures, hashlib, json, subprocess, sys, tempfile
from sstis_engine import MODELS, model_dir, ENGINES, map_for_group
from kp_finite_knowledge import verify_compiled
from trace_audit import audit_root
from property_atoms import atoms
from exact_common_finite import enumerated_quotient, evaluate_worlds

HERE = Path(__file__).resolve().parents[1]


def prop(m, agent, term=None):
    r = MODELS[m]["kp_experiment"]
    return r["properties"][agent + ":" + (term or r["secret"])]


def location_atom(m, component, location):
    for x, r in atoms(model_dir(m) / "model.nta").items():
        if (
            len(r["locations"]) == 1
            and r["locations"][0]["component"] == component
            and r["locations"][0]["location"] == location
        ):
            return "p" + str(x)
    raise ValueError("Missing source location proposition")


def cases():
    for family, send_cut in [
        ("nspkt_lowe", 6),
        ("sp2sp", 6),
        ("wmf", 2),
        ("yahalom", 10),
    ]:
        s = f"sstis_kpp_{family}_two_serial"
        j = f"sstis_kpp_{family}_two_joint"
        d = f"sstis_kpp_{family}_disclosed"
        for m, e, expected in [
            (j, "sstis", "sat"),
            (s, "sstis", "unsat"),
            (s, "sstiis", "unsat"),
        ]:
            p, q = [location_atom(m, c, 1) for c in (1, 2)]
            yield dict(
                model=m,
                engine=e,
                bound=2,
                formula=f"EF({p} & {q})",
                expected=expected,
                root_atoms=[int(p[1:]), int(q[1:])],
                case_type="concurrent first SENDs",
            )
        for e in ("sstis", "sstiis"):
            for m, expected in [(s, "unsat"), (d, "sat")]:
                p = prop(m, "I")
                yield dict(
                    model=m,
                    engine=e,
                    bound=send_cut,
                    formula=f"EF({p})",
                    expected=expected,
                    root_atoms=[int(p[1:])],
                    case_type="secret derivation with explicit initial keys",
                )
        p, q = [location_atom(j, c, MODELS[j]["steps"] * 2) for c in (1, 2)]
        yield dict(
            model=j,
            engine="sstis",
            bound=4 * MODELS[j]["steps"],
            formula=f"EF({p} & {q})",
            expected="sat",
            root_atoms=[int(p[1:]), int(q[1:])],
            case_type="joint normal completion",
        )
    for m, e, k in [
        ("sstis_kpp_wmf_replay_joint", "sstis", 10),
        ("sstis_kpp_wmf_replay_serial", "sstis", 16),
        ("sstis_kpp_wmf_replay_serial", "sstiis", 16),
    ]:
        end = location_atom(m, 2, 4)
        for agent, term, expect in [
            ("B", "KAB#1", "sat"),
            ("B", "KAB#2", "unsat"),
            ("I", "KAB#1", "unsat"),
        ]:
            p = prop(m, agent, term)
            yield dict(
                model=m,
                engine=e,
                bound=k,
                formula=f"EF({end} & {p})",
                expected=expect,
                root_atoms=[int(end[1:]), int(p[1:])],
                case_type="WMF replay source schedule, normal end of session 2",
            )
    for e in ("sstis", "sstiis"):
        m = "sstis_kpp_wmf_two_serial"
        p = prop(m, "S")
        for op, group, neg, expect in [
            ("K", "S", False, "sat"),
            ("K", "S", True, "unsat"),
            ("E", "ABIS", False, "unsat"),
            ("D", "ABIS", False, "sat"),
        ]:
            yield dict(
                model=m,
                engine=e,
                bound=4,
                formula=f"EF({p} & "
                + ("~" if neg else "")
                + f'{op}[{",".join(group)}]({p}))',
                expected=expect,
                root_atoms=[int(p[1:])],
                case_type="server/four-agent native modal query",
                group=group,
            )

    for family, k in [("nspkt_lowe", 6), ("sp2sp", 6), ("wmf", 2), ("yahalom", 10)]:
        m = f"sstis_kpp_{family}_one_protected"
        p = prop(m, "I")
        for e in ("sstis", "sstiis"):
            yield dict(
                model=m,
                engine=e,
                bound=k,
                formula=f"EF({p})",
                expected="unsat",
                root_atoms=[int(p[1:])],
                case_type="matched one-session protected-key control",
            )


def check(pair):
    i, case, out = pair
    model = case["model"]
    entry = MODELS[model]
    d = model_dir(model)
    folder = out / f"{i:02d}"
    folder.mkdir(exist_ok=True)
    row = {
        **case,
        "case": i,
        "status": "unknown",
        "model_sha256": entry["model_sha256"],
    }
    try:
        verify_compiled(d, entry)
        exe = HERE / "bmc_archive/bin" / (ENGINES[case["engine"]] + "-K-archive")
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            (wd / "model.nta").write_bytes((d / "model.nta").read_bytes())
            (wd / "query.efo").write_text(case["formula"] + "\nend\n")
            (wd / "obs").write_text(
                map_for_group(
                    d / "kp_message.obs",
                    case.get("group", "ABIS" if "S" in entry["roles"] else "ABI"),
                )
            )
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
                    "10000",
                    "--witness",
                ],
                capture_output=True,
                text=True,
                timeout=28,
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


def finite_checks(out):
    rows = []
    m = "sstis_kpp_wmf_two_serial"
    d = model_dir(m)
    p = int(prop(m, "S")[1:])
    group = tuple("ABIS")
    for e in ("sstis", "sstiis"):
        try:
            x = enumerated_quotient(
                d / "model.nta",
                map_for_group(d / "kp_message.obs", "ABIS"),
                e,
                4,
                p,
                members=group,
                root_proposition=p,
            )
            smt = x.pop("smt_for_bound")
            (out / f"finite_{e}.smt2").write_text(smt)
            (out / f"finite_{e}_quotient.json").write_text(
                json.dumps(x, indent=2) + "\n"
            )
            for op, members in [
                ("KS", group),
                ("E", group),
                ("D", group),
                ("C", group),
            ]:
                for neg in (False, True):
                    y = evaluate_worlds(x["worlds"], members, op, neg)
                    expected = (
                        ("sat" if op in ("KS", "D") else "unsat")
                        if not neg
                        else ("unsat" if op in ("KS", "D") else "sat")
                    )
                    row = dict(
                        engine=e,
                        op=op,
                        negated=neg,
                        group=members,
                        root_atom=p,
                        target_atom=p,
                        expected=expected,
                        status="sat" if y["exists_root"] else "unsat",
                        result=y,
                        world_count=len(x["worlds"]),
                    )
                    rows.append(row)
                    print(
                        "finite",
                        e,
                        op,
                        neg,
                        row["status"],
                        row["world_count"],
                        flush=True,
                    )
        except (
            RuntimeError,
            ValueError,
            OSError,
            TimeoutError,
            subprocess.TimeoutExpired,
        ) as exc:
            rows.append(dict(engine=e, status="unknown", error=str(exc)))
    (out / "finite_results.json").write_text(json.dumps(rows, indent=2) + "\n")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
        for r in ex.map(check, [(i, c, out) for i, c in enumerate(cases(), 1)]):
            rows.append(r)
            print(
                r["case"],
                r["engine"],
                r["model"],
                r["bound"],
                r["formula"],
                r["status"],
                (r.get("witness_audit") or {}).get("status"),
                flush=True,
            )
            (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    finite = finite_checks(out)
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
    if (
        any(
            r["status"] != r["expected"]
            or (
                r["status"] == "sat"
                and (
                    (r.get("witness_audit") or {}).get("status") != "validated"
                    or not r.get("all_root_atoms_verified")
                )
            )
            for r in rows
        )
        or len(finite) != 16
        or any(r.get("status") != r.get("expected") for r in finite)
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
