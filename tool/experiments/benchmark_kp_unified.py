"""Bounded scaling with one actual deadline/age check in the last session."""

import _paths  # noqa: F401
import json, time
from pathlib import Path
from kp_source_interpreter import source_from_request
from kp_source_timed_lazy import explore
from kp_timed_evidence import Analysis


def run(max_worlds=20000):
    base = Path(__file__).resolve().parents[2] / "examples/kp_source_lazy"
    out = []
    for n in (2, 3, 4, 5, 6):
        p = json.loads((base / f"fresh_{n}.json").read_text())
        q = p["key_policy"]
        slot = f"{n}:2"
        q["delivery_choices"] = {slot: {"drop": True, "inject": ["<KA,Nonce#1>"]}}
        q["receiver_checks"] = {slot: "ciphertext_shape"}
        q["receiver_deadlines"] = {slot: 5}
        q["received_term_max_age"] = {slot: 5}
        q["observe_receiver_decisions"] = True
        src = source_from_request(
            p, max_sessions=20, max_session_steps=30, allow_bindings=True
        )
        start = time.monotonic()
        row = {
            "sessions": n,
            "steps_per_session": 2,
            "max_zones": 50000,
            "max_worlds": max_worlds,
        }
        try:
            g = explore(src)
            row.update(
                zone_nodes=g["zone_nodes"],
                worlds=len(g["representatives"]),
                edges=len(g["edges"]),
                tracked_clocks=g["tracked_clocks"],
            )
            a = Analysis(src, g["layers"], max_worlds=max_worlds)
            row.update(
                status="complete",
                queries={
                    f: a.query(f)["status"]
                    for f in ["EF(p1)", "EF(p2)", "EF(p2 & ~K[A](p2))", "EF(p0)"]
                },
            )
        except (ValueError, RuntimeError) as e:
            row.update(status="unknown", error=str(e))
        row["elapsed_s"] = round(time.monotonic() - start, 4)
        out.append(row)
        print(json.dumps(row), flush=True)
    return out


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path)
    ap.add_argument("--max-worlds", type=int, default=20000)
    a = ap.parse_args()
    rows = run(a.max_worlds)
    a.output.write_text(json.dumps(rows, indent=2) + "\n")
