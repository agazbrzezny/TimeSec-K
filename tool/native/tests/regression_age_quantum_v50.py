#!/usr/bin/env python3
"""V50 native translator smoke checks; NOT SAT/UNSAT checks without Z3."""

import subprocess, tempfile, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
OBS = ROOT / "tests/sp2sp/sp2sp_v48_lf9_minimal_pair.obs"
report = []
for engine in ("smtreach4tis", "smtreach4tiis"):
    for quantum in ("exact", "1", "1/2", "2"):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "net.nta").write_bytes(MODEL.read_bytes())
            (d / "query.efo").write_text("EF(p62 & Kbar[A](p61))\nend\n")
            cmd = [
                str(ROOT / "bin" / (engine + "-K")),
                "--only-last",
                "--k-agent-map",
                str(OBS),
            ]
            if quantum != "exact":
                cmd += ["--k-age-quantum", quantum]
            cmd += [str(d / "net"), str(d / "query"), "8"]
            p = subprocess.run(cmd, text=True, capture_output=True, timeout=60)
            assert p.returncode == 0, (engine, quantum, p.stderr[-1200:])
            smt = (d / "net-k8.smt").read_text()
            assert (
                "(to_int (/ " in smt if quantum != "exact" else "(to_int (/ " not in smt
            )
            assert smt.count("(to_int (/ ") >= 2 if quantum != "exact" else True
            report.append(
                {
                    "engine": engine,
                    "quantum": quantum,
                    "translator": "PASS",
                    "quantized_smt": quantum != "exact",
                    "smt_bytes": len(smt),
                }
            )
    for invalid in ("0", "-1", "1/0", "1/2/3", "abc"):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "net.nta").write_bytes(MODEL.read_bytes())
            (d / "query.efo").write_text("EF(p62 & Kbar[A](p61))\nend\n")
            cmd = [
                str(ROOT / "bin" / (engine + "-K")),
                "--only-last",
                "--k-agent-map",
                str(OBS),
                "--k-age-quantum",
                invalid,
                str(d / "net"),
                str(d / "query"),
                "8",
            ]
            p = subprocess.run(cmd, text=True, capture_output=True, timeout=60)
            assert p.returncode != 0, (engine, invalid, "bad quantum was accepted")
            report.append(
                {"engine": engine, "quantum": invalid, "invalid_rejected": "PASS"}
            )
path = ROOT / "validation/v50_quantum"
path.mkdir(parents=True, exist_ok=True)
(path / "smoke.json").write_text(
    json.dumps(
        {
            "scope": "native SMT translation and invalid option checks, no Z3 result",
            "cases": report,
        },
        indent=2,
    )
)
print(
    "PASS V50 native translator checks:",
    len(report),
    "(both C++ engines; not solver SAT/UNSAT)",
)
