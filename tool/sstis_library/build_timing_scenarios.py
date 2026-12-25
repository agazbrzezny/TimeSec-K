#!/usr/bin/env python3
"""Reproducibly build the three explicitly supported SP2SP timed experiments."""

import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sstis_library.build_catalog import build_model
from scenario_tools import select_stale
from sstiis_semantics import verify_split_interleaved


def main():
    src = HERE / "source_benchmarks/sp2sp"
    ab = next(src.glob("*.ab"))
    js = next(src.glob("*.json"))
    original = json.loads(js.read_text(encoding="utf-8"))
    records = {}
    for suffix, name, label in [
        ("control", "honest", "SP2SP · LF9 freshness outcomes (control)"),
        ("stale_a", "stale_rnd_a_delivery", "SP2SP · stale A challenge at step 2"),
        ("stale_b", "stale_rnd_b_delivery", "SP2SP · stale B challenge at step 3"),
    ]:
        key = "sstis_timing_" + suffix
        folder = HERE / "models" / key
        run = next(r for r in original["runs"] if r["name"] == name)
        target = (
            select_stale(run, 2, 3, {"RND_A": 9, "RND_B": 9})
            if suffix != "control"
            else None
        )
        row = build_model(
            "sp2sp",
            ab,
            js,
            name,
            2,
            "RND_A:9;RND_B:9",
            key_override=key,
            all_sessions=True,
            outcome_observers=True,
            stale_target=target,
        )
        k = 12 if suffix == "stale_b" else 8
        row.update(
            id=key,
            label=label,
            bound=k,
            derived_scenario=True,
            source_warning="Experimental lifetime 9 for both nonces. Status denotes the local modeled freshness decision only, not cryptographic authentication.",
            steps=3,
            roles=["A", "B"],
            split_step_audit=verify_split_interleaved(folder / "source.nta"),
            import_settings={
                "sessions": 2,
                "bound": k,
                "lifetimes": {"RND_A": 9, "RND_B": 9},
                "delays": {},
                "session_vars": "",
                "scenario": name,
                "outcome_observers": True,
                "compile_stale": bool(target),
            },
        )
        (folder / "record.json").write_text(
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        records[key] = row
        print(
            key,
            row["scenario_target"]["rejected_atom"] if target else "control",
            flush=True,
        )
    (HERE / "timing_catalog.json").write_text(
        json.dumps({"models": records}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
