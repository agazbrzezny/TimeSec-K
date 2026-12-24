#!/usr/bin/env python3
"""Compile and check three explicit overlapping sessions with two replay origins.

Complete DBM within resource caps. For untimed cases also compare the complete
Horn/NTA discrete graph and the unreduced DBM at every location and action cut.
The optional fresh native check is intentionally separate from DBM results.
"""

from __future__ import annotations
import _paths  # noqa: F401
import argparse, copy, hashlib, json, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from project_import import import_project, model_dir
from kp_clock_zones import Model, Exploration
from kp_zone_antichain import AntichainExploration
from kp_active_oracle import check
from reproduce_kp_zone_antichain import verify_cover
from trace_audit import replay

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tool"
CASES = {
    "binding_shape": (3, False, "ciphertext_shape"),
    "binding_nonce": (3, False, "session_nonce"),
    "timed_shape": (2, True, "ciphertext_shape"),
    "timed_nonce": (2, True, "session_nonce"),
}


def request(steps, timed, rule):
    if steps not in (2, 3, 4) or rule not in ("ciphertext_shape", "session_nonce"):
        raise ValueError("Unsupported experiment configuration")
    r = json.loads(
        (ROOT / "examples/kp_multibinding/timed_shape_request.json").read_text()
    )
    r.update(
        name=f"Three sessions / {steps} messages / {rule} / "
        + ("timed" if timed else "untimed"),
        sessions=3,
        ab="\n".join(r["ab"].splitlines()[:steps]),
    )
    p = r["key_policy"]
    p["extra_generation"]["3:1"] = ["Nonce#3"]
    for f in (
        "delivery_choices",
        "receiver_checks",
        "receiver_deadlines",
        "received_term_max_age",
        "receiver_timing_observations",
        "receiver_bindings",
    ):
        p[f]["3:2"] = p[f].pop("2:2")
    p["delivery_choices"]["3:2"]["inject"] = [
        "<KA,Nonce#1>",
        "<KA,Nonce#2>",
        "<KA,Nonce#3>",
        "A",
    ]
    p["receiver_checks"]["3:2"] = rule
    p["receiver_bindings"]["3:2"] = "Nonce#3"
    p.pop("binding_relays")
    if steps == 2:
        p.pop("receiver_bindings")
    if steps == 4:
        p["binding_relays"] = ["3:3"]
    if not timed:
        for f in (
            "receiver_deadlines",
            "received_term_max_age",
            "receiver_timing_observations",
        ):
            p.pop(f)
    p["description"] = (
        "Three independent interleavable sessions; two other-session response candidates, checked slot 3:2. No chronological order inferred from session indices."
    )
    return r


def payload(r):
    r = copy.deepcopy(r)
    r["key_policy"] = json.dumps(r["key_policy"], indent=2)
    return r


def compile_case(out, r):
    models = {}
    k = import_project(payload(r), models)["model"]
    d = model_dir(k)
    try:
        out.mkdir(parents=True, exist_ok=False)
        for name in (
            "model.nta",
            "source.nta",
            "model.protoc",
            "source.protoc",
            "kp_message.obs",
            "observer_metadata.json",
            "protocol.ab",
            "interpretations.json",
            "key_policy.json",
            "checked_policy.json",
            "local_audit.json",
        ):
            shutil.copyfile(d / name, out / name)
        (out / "request.json").write_text(json.dumps(r, indent=2) + "\n")
        return models[k]["kp_experiment"]["completion_atoms"]
    finally:
        shutil.rmtree(d)


def verify_replay_audit(w, source, branch):
    a = w["audit"]
    assert a["status"] == "validated"
    events = a["events"]
    capture = next(
        x
        for x in events
        if x["session"] == source
        and x["step"] == 2
        and x["phase"] == "send"
        and x["sender"] == "B"
    )
    injection = next(x for x in events if x["label"] == branch["send_label"])
    assert capture["depth"] < injection["depth"]
    assert f"Nonce#{source}" not in a["term_knowledge_audit"]["final_knowledge"]["I"]
    return capture["depth"], injection["depth"]


def native_reach(folder, q):
    binary = HERE / "bmc_archive/bin/smtreach4tiis-K-archive"
    with tempfile.TemporaryDirectory(prefix="kp-three-native-") as td:
        p = Path(td)
        shutil.copyfile(folder / "model.nta", p / "model.nta")
        shutil.copyfile(folder / "kp_message.obs", p / "observers.obs")
        (p / "query.efo").write_text(q["formula"] + "\nend\n")
        subprocess.run(
            [
                str(binary),
                "--only-last",
                "--k-agent-map",
                str(p / "observers.obs"),
                str(p / "model"),
                str(p / "query"),
                str(q["depth"]),
            ],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=35,
            check=True,
        )
        smt = p / f'model-k{q["depth"]}.smt'
        solver = p / "z3-output.txt"
        proc = subprocess.run(
            [
                sys.executable,
                str(HERE / "solver_worker.py"),
                str(smt),
                str(solver),
                "--witness",
            ],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=40,
            check=True,
        )
        v = json.loads(proc.stdout.strip().splitlines()[-1])
        out = {
            "status": v["status"],
            "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "smt_sha256": hashlib.sha256(smt.read_bytes()).hexdigest(),
        }
        if v["status"] == "sat":
            m = Model(folder)
            out["witness_audit"] = replay(
                m.text, v["root_witness"], "sstiis", int(q["formula"][4:-1]), m.meta
            )
            out["witness"] = v["root_witness"]
            assert out["witness_audit"]["status"] == "validated"
        assert v["status"] == q["status"]
        return out


def reproduce(out, native=False, cases=tuple(CASES)):
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "status": "running",
        "scope": "Three finite interleavable sessions, active alternatives only at slot 3:2; no unbounded-session claim. All modal alternatives are reachable locations, hidden clocks.",
        "models": {},
        "queries": [],
        "native_queries": [],
    }

    def save():
        (out / "verified_results.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )

    for case in cases:
        steps, timed, rule = CASES[case]
        r = request(steps, timed, rule)
        folder = out / case
        completion = compile_case(folder, r)
        m = Model(folder)
        t = time.monotonic()
        e = AntichainExploration(m, 20000)
        duration = time.monotonic() - t
        a = m.meta["active_delivery"]
        p = m.meta["kp_knowledge"]["properties"]
        weak = rule == "ciphertext_shape"
        info = {
            "sessions": 3,
            "messages_per_session": steps,
            "receiver_rule": rule,
            "timed": timed,
            "exploration_s": duration,
            "completion_atoms": completion,
            "analysis": e.summary(),
        }
        report["models"][case] = info
        if not timed:
            h = check(m.text, m.meta, include_graph=True)
            assert {tuple(w["locations"]) for w in h["graph"]["worlds"]} == set(
                e.representatives
            )
            info["discrete_oracle"] = {
                "status": h["status"],
                "states": h["states"],
                "edges": h["edges"],
            }
            info["dbm_coverage"] = verify_cover(Exploration(m, 20000), e)
        else:
            for i in range(len(e.nodes)):
                e.point_witness(i)
            info["zone_representative_checks"] = len(e.nodes)
        print(
            case, len(e.nodes), len(e.representatives), f"{duration:.3f}s", flush=True
        )
        save()

        def reach(name, atom, expected, depth=None, src=None, branch=None):
            v = e.reach(int(atom[1:]), depth)
            status = "sat" if v["status"] == "reachable" else "unsat"
            assert status == expected, (case, name, status, expected)
            q = {
                "case": case,
                "test": name,
                "formula": f"EF({atom})",
                "depth": depth,
                "expected": expected,
                "status": status,
                "result": v,
            }
            if status == "sat":
                w = v["witness"]
                assert w["audit"]["status"] == "validated"
                if src is not None:
                    q["capture_and_injection_depths"] = verify_replay_audit(
                        w, src, branch
                    )
            report["queries"].append(q)
            save()
            return q

        def modal(name, root, target, op, members, expected):
            v = e.modal(int(root[1:]), int(target[1:]), op, tuple(members), True)
            status = "sat" if v["status"] == "reachable" else "unsat"
            assert status == expected, (case, name, status, expected)
            for key in ("root_witness", "falsifying_witness"):
                if key in v:
                    assert v[key]["audit"]["status"] == "validated"
            report["queries"].append(
                {
                    "case": case,
                    "test": name,
                    "formula": f'EF({root} & ~{op}[{",".join(members)}]({target}))',
                    "depth": None,
                    "expected": expected,
                    "status": status,
                    "result": v,
                }
            )
            save()

        for sid, atom in completion.items():
            reach(f"normal_completion_{sid}", atom, "sat")
        for sid in (1, 2):
            b = next(
                b for b in a["branches"] if b.get("message") == f"<KA,Nonce#{sid}>"
            )
            d = next(d for d in a["decisions"] if d["message"] == b["message"])
            assert d["match"] is False
            reach(f"origin{sid}_premature_injection", b["transit_atom"], "unsat", 4)
            reach(f"origin{sid}_receipt", d["receipt_atom"], "sat", 16, sid, b)
            q = reach(
                f"origin{sid}_wrong_acceptance",
                d["accepted_atom"],
                "sat" if weak else "unsat",
                18,
                sid,
                b,
            )
            if native and (sid == 1 or (case == "timed_shape" and sid == 2)):
                n = native_reach(folder, q)
                report["native_queries"].append(
                    {
                        "case": case,
                        "test": q["test"],
                        "depth": q["depth"],
                        "formula": q["formula"],
                        "result": n,
                    }
                )
                save()
            if not weak:
                reach(
                    f"origin{sid}_content_reject", d["rejected_atom"], "sat", 18, sid, b
                )
                assert not any(
                    x["bound_value"] == f"Nonce#{sid}"
                    for x in a.get("binding_paths", [])
                )
            elif timed:
                assert d["received_age"]["generation_session"] == sid
                aq = reach(
                    f"origin{sid}_age_reject", d["age_reject_atom"], "sat", 18, sid, b
                )
                event = next(
                    x
                    for x in aq["result"]["witness"]["audit"]["events"]
                    if x.get("age_rejection")
                )
                from fractions import Fraction

                assert (
                    event["generation_session"] == sid
                    and Fraction(event["received_term_age"]) > 5
                )
                modal(
                    f"origin{sid}_receiver_knows_age_failure",
                    d["age_reject_atom"],
                    p["A:timing:3:2:received_age:fail"],
                    "K",
                    "A",
                    "unsat",
                )
                modal(
                    f"origin{sid}_other_agent_may_not_know_age_failure",
                    d["age_reject_atom"],
                    p["A:timing:3:2:received_age:fail"],
                    "K",
                    "B",
                    "sat",
                )
            else:
                path = next(
                    x
                    for x in a["binding_paths"]
                    if x["bound_value"] == f"Nonce#{sid}" and x["next_step"] == steps
                )
                bq = reach(
                    f"origin{sid}_wrong_completion",
                    path["completion_atom"],
                    "sat",
                    22,
                    sid,
                    b,
                )
                mem = bq["result"]["witness"]["audit"]["term_knowledge_audit"][
                    "final_decision_memory"
                ]
                assert mem["A"]["3:2:binding"] == f"Nonce#{sid}"
                target = p[f"A:binding:3:2:Nonce#{sid}"]
                modal(
                    f"origin{sid}_receiver_knows_binding",
                    path["completion_atom"],
                    target,
                    "K",
                    "A",
                    "unsat",
                )
                # Other agents may learn the payload by decrypting the final SEND,
                # but need not know that the checked binding already took place.
                modal(
                    f"origin{sid}_other_may_not_know_binding_at_accept",
                    d["accepted_atom"],
                    target,
                    "K",
                    "B",
                    "sat",
                )
        if case == "timed_shape":
            old = next(x for x in a["decisions"] if x["message"] == "<KA,Nonce#1>")
            for op, expected in [("E", "sat"), ("D", "unsat"), ("C", "sat")]:
                modal(
                    "group_" + op,
                    old["age_reject_atom"],
                    p["A:timing:3:2:received_age:fail"],
                    op,
                    "AB",
                    expected,
                )
        save()
    report["status"] = "validated"
    save()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    args = parser.parse_args()
    r = reproduce(args.output, args.native, args.cases)
    print(
        "Validated",
        len(r["queries"]),
        "DBM queries;",
        len(r["native_queries"]),
        "fresh native checks",
    )
