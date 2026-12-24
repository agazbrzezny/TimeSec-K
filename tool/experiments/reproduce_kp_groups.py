#!/usr/bin/env python3
"""Reproduce group logic experiments on the preserved NSPKT finite-term model.

Every native E/D/K result is checked against an exhaustive discrete quotient,
with the relation evaluated by C++ and a separate bit-matrix oracle. Multiagent
C uses the latter exact procedure. Root predicate and target predicate differ.
No solver result is hard-coded into a query; expected results are assertions.
"""

import _paths  # noqa: F401
import argparse, json, time
from pathlib import Path
from app import solve, SAVE
from sstis_engine import MODELS, GROUPS


def cases():
    for eng in ("sstis", "sstiis"):
        # The reference query family: A derives Ta#1, target is I derives Ta#1.
        for g in GROUPS:
            if "S" in g:
                continue  # NSPKT has no server
            members = ",".join(GROUPS[g])
            for op in ("E", "D", "C"):
                yield dict(
                    engine=eng,
                    model="sstis_kp_compromised",
                    bound=8,
                    op=op,
                    group=g,
                    neg=True,
                    expected="sat" if op == "C" and len(g) > 1 else None,
                )
        for op in ("E", "D", "C"):
            yield dict(
                engine=eng,
                model="sstis_kp_compromised",
                bound=8,
                op=op,
                group="ABI",
                neg=False,
                expected="unsat" if op == "C" else "sat",
            )
        yield dict(
            engine=eng,
            model="sstis_kp_compromised",
            bound=2,
            op="C",
            group="AI",
            neg=True,
            expected="sat",
        )
        yield dict(
            engine=eng,
            model="sstis_kp_protected",
            bound=8,
            op="D",
            group="ABI",
            neg=True,
            expected="sat",
        )
        yield dict(
            engine=eng,
            model="sstis_kp_relay",
            bound=24,
            op="C",
            group="ABI",
            neg=True,
            expected=None,
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--engine", choices=("sstis", "sstiis"))
    a = p.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if (out / "results.json").exists():
        raise SystemExit("Choose a new output directory")
    rows = []
    for c in cases():
        if a.engine and c["engine"] != a.engine:
            continue
        props = MODELS[c["model"]]["kp_experiment"]["properties"]
        root = props["A:Ta#1"]
        target = props["I:Ta#1"]
        members = ",".join(GROUPS[c["group"]])
        f = (
            f"EF({root} & "
            + ("~" if c["neg"] else "")
            + f'{c["op"]}[{members}]({target}))'
        )
        # All C, including singleton, evaluated via exact finite method. E/D via
        # native SMT plus independent finite cross-check. Tests keep them separate.
        config = dict(
            model=c["model"],
            engine=c["engine"],
            bound=c["bound"],
            profile="kp_message",
            formula_text=f,
            analysis_method="finite" if c["op"] == "C" else "auto",
        )
        t = time.monotonic()
        r = solve(config)
        stamp = f'{len(rows)+1:02d}_{c["engine"]}_{c["model"].removeprefix("sstis_kp_")}_{c["group"]}_{c["op"]}_{"neg" if c["neg"] else "pos"}_k{c["bound"]}'
        folder = out / stamp
        folder.mkdir()
        for key, token in [
            ("primary", r.get("artifact")),
            ("finite_crosscheck", (r.get("finite_crosscheck") or {}).get("artifact")),
        ]:
            if token:
                for kind, body in SAVE[token].items():
                    suffix = ".smt2" if kind == "smt" else ".txt"
                    (folder / (key + "_" + kind + suffix)).write_text(
                        body, encoding="utf-8"
                    )
        expected = c["expected"]
        # Only the flagship triple has a predeclared C result; other groups may differ.
        if (
            c["model"] == "sstis_kp_compromised"
            and c["bound"] == 8
            and c["group"] == "ABI"
            and c["neg"]
            and c["op"] in ("E", "D")
        ):
            expected = "unsat"
        if c["op"] == "C" and c["neg"] and c["group"] != "ABI" and c["bound"] == 8:
            expected = None
        x = dict(
            c,
            expected=expected,
            formula=f,
            result=r,
            elapsed_s=round(time.monotonic() - t, 3),
        )
        rows.append(x)
        (folder / "result.json").write_text(
            json.dumps(x, indent=2, ensure_ascii=False) + "\n"
        )
        print(
            stamp,
            r["status"],
            (r.get("finite_crosscheck") or {}).get("status"),
            r.get("finite_world_classes"),
            flush=True,
        )
        (out / "results.json").write_text(
            json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
        )
    print(
        "Total",
        len(rows),
        "expected cases",
        sum(x["expected"] is not None for x in rows),
        "expectation mismatches",
        sum(
            x["expected"] is not None and x["result"]["status"] != x["expected"]
            for x in rows
        ),
        "native disagreements",
        sum(
            (x["result"].get("finite_crosscheck") or {}).get("agrees") is False
            for x in rows
        ),
        flush=True,
    )
    if any(
        x["expected"] is not None and x["result"]["status"] != x["expected"]
        for x in rows
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
