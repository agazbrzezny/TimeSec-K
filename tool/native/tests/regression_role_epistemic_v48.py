#!/usr/bin/env python3
"""v48: native C++ role-observation soundness controls (bounded k=8)."""

from pathlib import Path
import sys, json, subprocess, tempfile, time, hashlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from lift_sstis_role_observations_v48 import augment

sys.path.insert(0, str(ROOT / "tests"))
from regression_native_epistemic_sp2sp_v47 import z3_solve
from regression_sstis_v46 import Product
from fractions import Fraction

OUT = ROOT / "validation/v48_role"
OUT.mkdir(parents=True, exist_ok=True)
MODEL = ROOT / "tests/sp2sp/sp2sp_sstis_v46_lf9.nta"
META = ROOT / "tests/sp2sp/sp2sp_sstis_v46_lf9_branches.json"


def structural():
    src = MODEL.read_text()
    meta = json.loads(META.read_text())
    augmented, info, maps = augment(src, meta)
    assert info["input_components"] == 28 and info["output_components"] == 40
    assert info["original_clocks"] == 6 and info["output_clocks"] == 18
    assert len(info["events"]) == 12
    assert {e["owner"] for e in info["events"]} == {"A", "B"}
    assert [
        len([e for e in info["events"] if e["owner"] == x]) for x in ("A", "B")
    ] == [6, 6]
    for e in info["events"]:
        if e["phase"] == "send":
            assert e["owner"] == e["sender"]
        else:
            assert e["owner"] == e["receiver"]
    # The observation monitor must not inspect the branch type: GOOD/FAIL are
    # two labels for the same local receipt event, with the same monitor target.
    assert next(e for e in info["events"] if e["source_label"] == 2)["labels"] == [
        13,
        14,
    ]
    orig_paths = [
        {
            "name": "fail",
            "events": [7, 1, 8, 14],
            "times": ["1/2", "7/2", "13/2", "23/2"],
        },
        {
            "name": "good",
            "events": [7, 1, 8, 13],
            "times": ["1/2", "7/2", "9/2", "19/2"],
        },
    ]
    inspected = []
    for case in orig_paths:
        old = Product(src)
        new = Product(augmented)
        for l, t in zip(case["events"], case["times"]):
            assert old.step(l, Fraction(t)) and new.step(l, Fraction(t))
        assert old.states == new.states[:28]
        assert old.clocks == new.clocks[:6]
        A = [e for e in info["events"] if e["owner"] == "A"]
        assert new.states[A[0]["monitor_component"]] == 1  # A SEND1
        assert (
            new.states[
                next(e for e in A if e["source_label"] == 2)["monitor_component"]
            ]
            == 1
        )
        inspected.append(
            {
                "name": case["name"],
                "A_flags": {
                    str(e["source_label"]): new.states[e["monitor_component"]]
                    for e in A
                },
                "A_ages": {
                    str(e["source_label"]): str(new.clocks[e["age_clock"]]) for e in A
                },
            }
        )
    assert inspected[0]["A_flags"] == inspected[1]["A_flags"]
    # Difference between time since own SEND1 and receipt time in each trace.
    assert inspected[0]["A_ages"]["7"] != inspected[1]["A_ages"]["7"]
    assert inspected[0]["A_ages"]["2"] == inspected[1]["A_ages"]["2"] == "0"
    (OUT / "independent_replay.json").write_text(json.dumps(inspected, indent=2))
    # Fail-closed on lost critical event annotations and cyclic session automata.
    try:
        augment(src.replace("PHASE=send", "PHASE=unknown", 1), meta)
    except ValueError:
        pass
    else:
        raise AssertionError("The strict metadata reader must reject missing send")
    try:
        augment(src.replace("transition 4 5 9", "transition 4 3 9", 1), meta)
    except ValueError:
        pass
    else:
        raise AssertionError("Cyclic session automaton must be rejected")
    # Preserve original record data and regenerate on every platform.
    prefix = ROOT / "tests/sp2sp/sp2sp_v48_lf9"
    assert augmented == prefix.with_suffix(".nta").read_text()
    for mode, m in maps.items():
        assert (
            m
            == prefix.with_name(prefix.name + "_" + mode)
            .with_suffix(".obs")
            .read_text()
        )
    return info


def query(engine, profile, property_text, timeout=22000):
    model = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
    mapfile = ROOT / "tests/sp2sp" / f"sp2sp_v48_lf9_{profile}.obs"
    with tempfile.TemporaryDirectory(prefix="v48-smtrun-") as tmp:
        t = Path(tmp)
        (t / "net.nta").write_bytes(model.read_bytes())
        (t / "f.efo").write_text(property_text + "\nend\n")
        cmd = [
            str(ROOT / "bin" / (engine + "-K")),
            "--only-last",
            "--k-agent-map",
            str(mapfile),
            str(t / "net"),
            str(t / "f"),
            "8",
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if p.returncode:
            raise RuntimeError(engine + " " + profile + " " + p.stderr[-1000:])
        s = (t / "net-k8.smt").read_text()
        ans, log = z3_solve(s, timeout)
        r = {
            "engine": engine,
            "profile": profile,
            "formula": property_text,
            "answer": ans,
            "smt_hash": hashlib.sha256(s.encode()).hexdigest(),
        }
        return r


def invalid_profile(engine, content):
    model = ROOT / "tests/sp2sp/sp2sp_v48_lf9.nta"
    with tempfile.TemporaryDirectory(prefix="v48-bad-map-") as tmp:
        t = Path(tmp)
        (t / "network.nta").write_bytes(model.read_bytes())
        (t / "query.efo").write_text("EF(p62 & Kbar[A](p61))\nend\n")
        (t / "bad.obs").write_text(content)
        cmd = [
            str(ROOT / "bin" / (engine + "-K")),
            "--only-last",
            "--k-agent-map",
            str(t / "bad.obs"),
            str(t / "network"),
            str(t / "query"),
            "8",
        ]
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=10)
        return p.returncode != 0, (p.stderr + p.stdout)[-300:]


def main():
    info = structural()
    print("PASS structural/trace-projection/replay, 12 one-shot events", flush=True)
    # Positive controls and stronger observational profiles, on both engines.
    checks = [
        ("role_flags", "EF(p62 & Kbar[A](p61))", "sat"),
        ("role_ages", "EF(p62 & Kbar[A](p61))", "unsat"),
        ("role_status", "EF(p62 & Kbar[A](p61))", "unsat"),
        ("role_timed", "EF(p62 & Kbar[A](p61))", "unsat"),
        ("minimal_flags", "EF(p62 & Kbar[A](p61))", "sat"),
        ("minimal_receipt_age", "EF(p62 & Kbar[A](p61))", "sat"),
        ("minimal_send_age", "EF(p62 & Kbar[A](p61))", "unsat"),
        ("minimal_pair", "EF(p62 & Kbar[A](p61))", "unsat"),
        ("role_flags", "EF(p61 & Kbar[A](p62))", "sat"),
        ("role_ages", "EF(p61 & Kbar[A](p62))", "unsat"),
        ("minimal_pair", "EF(p61 & Kbar[A](p62))", "unsat"),
    ]
    results = []
    for engine in ("smtreach4tis", "smtreach4tiis"):
        for profile, formula, expected in checks:
            t0 = time.monotonic()
            r = query(engine, profile, formula)
            r["expected"] = expected
            r["pass"] = r["answer"] == expected
            r["elapsed_s"] = round(time.monotonic() - t0, 3)
            results.append(r)
            print(
                "PASS" if r["pass"] else "FAIL",
                engine,
                profile,
                r["answer"],
                "expected",
                expected,
                r["elapsed_s"],
                flush=True,
            )
            if not r["pass"]:
                raise AssertionError(json.dumps(r))
    # Compiler should reject malformed/suspect age policies at input time.
    invalids = [
        "A: 28 31 | ages 28@999\n",
        "A: 28 31 | ages 28@6 31@6\n",
        "A: 28 31 | ages 100@6\n",
    ]
    for engine in ("smtreach4tis", "smtreach4tiis"):
        for wrong in invalids:
            ok, diagnostic = invalid_profile(engine, wrong)
            record = {
                "engine": engine,
                "profile": "invalid map",
                "invalid_content": wrong.strip(),
                "pass": ok,
                "error_tail": diagnostic,
            }
            results.append(record)
            print(
                "PASS" if ok else "FAIL",
                engine,
                "reject invalid map",
                wrong.strip(),
                flush=True,
            )
            if not ok:
                raise AssertionError("Invalid map unexpectedly accepted: " + wrong)
    report = {
        "passed": sum(r["pass"] for r in results),
        "total": len(results),
        "cases": results,
        "structural_replay": "PASS",
        "model": {"components": 40, "clocks": 18, "events": 12},
        "scope": "Native k=8 only-last, same model; named agent observations are declared, not proved equivalent to original Alice-Bob protocol semantics. Event age equality on one-shot event occurrence.",
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2))
    print("SUMMARY", report["passed"], "/", report["total"], flush=True)


if __name__ == "__main__":
    main()
