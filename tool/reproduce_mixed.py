import sys, json, time, concurrent.futures, traceback, os, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "tool"))
from app import solve, SAVE

p = argparse.ArgumentParser(
    description="Reproduce the mixed SP2SP bounded experiments; requires built engines"
)
p.add_argument("--output", default="evidence/mixed_reproduction")
a = p.parse_args()
out = Path(a.output)
out.mkdir(parents=True, exist_ok=True)
if (out / "results.jsonl").exists():
    raise SystemExit(
        "Choose a new output directory; refusing to append duplicate experiments"
    )
cases = []
for e in ("sstis", "sstiis"):
    for mode in ("age", "binding"):
        for prop, expect in [
            ("p18", "sat"),
            ("p19", "sat" if mode == "age" else "unsat"),
            ("p21", "unsat" if mode == "age" else "sat"),
        ]:
            cases.append((e, mode, "mixed_decision", f"EF({prop})", expect))
    for profile, expect in [("mixed_decision", "sat"), ("mixed_decoded", "unsat")]:
        cases.append((e, "age", profile, "EF(p18 & ~K[A](p18))", expect))
        cases.append(
            (
                e,
                "age",
                profile,
                "EF(p18 & K[A](p18))",
                "unsat" if expect == "sat" else "sat",
            )
        )
    for op, expect in [("E[A,B]", "sat"), ("D[A,B]", "unsat")]:
        cases.append((e, "age", "mixed_decision", f"EF(p18 & ~{op}(p18))", expect))
    for profile in ("mixed_decision", "mixed_decoded"):
        cases.append((e, "age", profile, "EF(p18 & ~C[A,B](p18))", "sat"))
# sequential groups of 2; immediately retain each query's artifacts before store eviction


def go(item):
    i, c = item
    e, m, p, f, w = c
    payload = {
        "model": "sstis_mixed_replay_" + m,
        "engine": e,
        "formula_text": f,
        "profile": p,
        "bound": 16,
        "trace": True,
    }
    try:
        r = solve(payload)
        name = f"{i+1:02d}_{e}_{m}_{p}"
        arts = {}
        for typ, token in [
            ("native", r.get("artifact")),
            (
                "finite",
                (
                    r.get("finite_crosscheck", {}).get("artifact")
                    if r.get("finite_crosscheck")
                    else None
                ),
            ),
            (
                "pair",
                (
                    r.get("paired_witness", {}).get("artifact")
                    if r.get("paired_witness")
                    else None
                ),
            ),
        ]:
            if token and token in SAVE:
                a = SAVE[token]
                folder = out / name
                folder.mkdir(exist_ok=True)
                for key in ("smt", "solver", "formula", "observers"):
                    (
                        folder
                        / (typ + "_" + key + (".smt2" if key == "smt" else ".txt"))
                    ).write_text(a[key])
                    arts[typ] = str(folder.relative_to(out))
        return {"payload": payload, "expected": w, "result": r, "artifacts": arts}
    except Exception as ex:
        return {"payload": payload, "expected": w, "error": str(ex)}


with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    for r in ex.map(go, enumerate(cases)):
        z = r.get("result", {})
        print(
            r["payload"]["engine"],
            r["payload"]["model"],
            r["payload"]["profile"],
            r["payload"]["formula_text"],
            z.get("status"),
            (z.get("finite_crosscheck") or {}).get("status"),
            (z.get("paired_witness") or {}).get("status"),
            r.get("error", ""),
            flush=True,
        )
        with (out / "results.jsonl").open("a") as f:
            f.write(json.dumps(r) + "\n")
rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]
for r in rows:
    z = r.get("result", {})
    finite = z.get("finite_crosscheck") or {}
    expected = r["expected"]
    if (
        not (
            z.get("status") == expected
            or (z.get("status") == "unknown" and finite.get("status") == expected)
        )
        or finite.get("agrees") is False
    ):
        raise SystemExit("Unexpected or incomplete result; inspect saved artifacts")
print(
    "All expected results supported; UNKNOWN preserved when independently resolved in finite quotient"
)
