#!/usr/bin/env python3
"""Re-run the exact bounded SP2SP modal queries documented in the AAMAS demo.

This is evidence for one model, TIS engine, k=8 and endpoint observation
policy. It is not a proof of unbounded security or of C_AB support.
"""

from __future__ import annotations
import json, hashlib, sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import solve, verify_arguments, SAVE
from protocol_knowledge import compile_formula
from group_knowledge import evaluate

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
EVIDENCE.mkdir(exist_ok=True)
BASE = {"engine": "tis", "profile": "minimal_send_age", "quantum": "exact"}
CASES = [
    ("K_A", "know_good", "AB", "unsat"),
    ("not_K_A", "not_know_good", "AB", "sat"),
    ("E_AB", "everyone", "AB", "unsat"),
    ("not_E_AB", "not_everyone", "AB", "sat"),
    ("D_AB", "distributed", "AB", "unsat"),
    ("not_D_AB", "not_distributed", "AB", "sat"),
    ("C_A", "common", "A", "unsat"),
    ("not_C_A", "not_common", "A", "sat"),
    ("Kbar_A_exact", "fail_good", "AB", "unsat"),
    ("Kbar_A_quantum_1e-6", "fail_good", "AB", "sat"),
]


def main():
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "status": "running",
        "model": "SP2SP LF9 controlled export",
        "bound": 8,
        "backend": "native TIS C++ -> SMT-LIB -> Z3",
        "observer_policy": "minimal_send_age",
        "observations": "declared endpoint monitor and event-age map",
        "records": [],
        "finite_S5_checks": [],
        "limitations": [
            "Results apply to the stated fixed bound/profile and not every SP2SP model.",
            "C_{A,B} and its negation are NOT encoded in native timed-protocol SMT.",
            "Finite S5 examples are not reconstructed SP2SP protocol executions.",
        ],
    }
    passed = True
    for label, key, group, expected in CASES:
        opts = {**BASE, "formula": key, "group": group}
        if label.endswith("quantum_1e-6"):
            opts["quantum"] = "1/1000000"
        result = solve(opts)
        art = SAVE[result["artifact"]]
        row = {
            "name": label,
            "native_formula": result["formula"],
            "status": result["status"],
            "expected_status": expected,
            "matches": result["status"] == expected,
            "group": group,
            "clock_quantum": opts["quantum"],
            "elapsed_s": result["elapsed_s"],
            "smt_sha256": result["smt_sha256"],
            "smt_bytes": result["smt_bytes"],
            "observer_map_sha256": hashlib.sha256(
                art["observers"].encode()
            ).hexdigest(),
            "scope": result["query_scope"],
        }
        report["records"].append(row)
        print(
            label,
            ":",
            result["status"],
            "expected",
            expected,
            "PASS" if row["matches"] else "FAIL",
            flush=True,
        )
        passed = passed and row["matches"]
    for key in ("common", "not_common"):
        try:
            verify_arguments({**BASE, "formula": key, "group": "AB"})
        except ValueError as exc:
            report["records"].append(
                {
                    "name": ("C_AB" if key == "common" else "not_C_AB"),
                    "status": "UNSUPPORTED",
                    "native_formula": None,
                    "reason": str(exc),
                    "matches": True,
                }
            )
        else:
            passed = False
            report["records"].append(
                {"name": key, "status": "UNEXPECTEDLY_SUPPORTED", "matches": False}
            )
    # These are 4-world S5 checks ONLY, not native SMT protocol checks.
    for model, query, expected in [
        ("relay", "E(accepted)", True),
        ("relay", "D(accepted)", True),
        ("relay", "C(accepted)", False),
        ("relay", "!C(accepted)", True),
        ("relay", "!C(accepted) & E(accepted)", True),
        ("pooled", "!K_A(accepted) & !K_B(accepted) & D(accepted)", True),
        ("relay", "C(E(accepted))", False),
    ]:
        data = evaluate(model, "exact", "w0", expression=query, group="AB")
        actual = data["expression_result"]["holds"]
        row = {
            "model": model,
            "world": "w0",
            "expression": query,
            "holds": actual,
            "expected": expected,
            "matches": actual == expected,
        }
        report["finite_S5_checks"].append(row)
        passed = passed and row["matches"]
    report["status"] = "PASS" if passed else "FAIL"
    (EVIDENCE / "PAPER_MODAL_FORMULAS_VERIFIED.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    md = [
        "# Independently rerunnable modal queries for the AAMAS demo",
        "",
        "Source of results: actual `tool/app.py` -> native TIS C++ generator -> SMT-LIB -> Z3.",
        "Protocol: controlled SP2SP LF9 export, bound `k=8`, profile `minimal_send_age`, exact clock age unless the row says otherwise.",
        "",
        "| Query | Generated native formula | Z3 | Expected | SHA-256 (SMT-LIB prefix) |",
        "|---|---|---|---|---|",
    ]
    for r in report["records"]:
        if r["status"] == "UNSUPPORTED":
            md.append(f"| `{r['name']}` | *no native encoding* | n/a | n/a | - |")
        else:
            md.append(
                f"| `{r['name']}` | `{r['native_formula']}` | **{r['status'].upper()}** | {r['expected_status'].upper()} | `{r['smt_sha256'][:18]}` |"
            )
    md += [
        "",
        "## Finite-S5 checks (not SP2SP SMT)",
        "",
        "| Model | Formula at w0 | Holds |",
        "|---|---|---|",
    ]
    for r in report["finite_S5_checks"]:
        md.append(f"| {r['model']} | `{r['expression']}` | {r['holds']} |")
    md += [
        "",
        "## Reproduce",
        "",
        "```bash",
        "cd TIMESEC_K_AAMAS2027_DEMO_PACKAGE",
        "python3 tool/check_paper_formulas.py",
        "python3 -m unittest discover -s tool/tests -v",
        "```",
        "",
        "Important: SAT of `EF(p62 & NOT E_G p61)` is not the negation of the SAT/UNSAT result for `EF(p62 & E_G p61)`.",
        "Positive and negative modalities apply *inside* the existential temporal condition.",
        "",
        "No two-agent native common-knowledge results are claimed. Endpoint observations differ from perfect recall.",
        "Results are bounded, model-specific, observation-specific; no global attack or security theorem follows.",
        "",
    ]
    (EVIDENCE / "PAPER_MODAL_FORMULAS_VERIFIED.md").write_text("\n".join(md))
    print(
        "OVERALL",
        report["status"],
        len(CASES),
        "native and",
        len(report["finite_S5_checks"]),
        "finite-S5 checks",
        flush=True,
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
