"""Bounded Running/Commit correspondences for the audited SP2SP core.

No new automata or transitions are added. The native C++ emitter supplies
EF(true) over the existing timed model; a second compiled C++ module adds
an assertion over actual action variables. All events must be mapped from
an audited core policy. This is not a general cryptographic attacker model.
"""

from pathlib import Path
import hashlib, json, subprocess, sys, tempfile, time
from trace_audit import audit_root

HERE = Path(__file__).resolve().parent
SCOPE = "Event correspondences for the controlled two-session three-message SP2SP core. Fixed honest A/B roles, distinct symbolic challenges, opaque replay only; no key secrecy or general Dolev-Yao attacker. Strict order means earlier native discrete step."
PROPERTIES = {}
for role in ("A", "B"):
    for key, kind, title in [
        ("complete", "completion", "Completion witness"),
        ("bad_aliveness", "aliveness", "Aliveness violation"),
        ("bad_agreement", "agreement", "Non-injective nonce agreement violation"),
        ("bad_injective", "injective", "Injective nonce agreement violation"),
    ]:
        PROPERTIES[f"{key}_{role}"] = {
            "role": role,
            "kind": kind,
            "data": "local_nonce_pair",
            "title": f"{role}: {title}",
        }
for key, kind, title in [
    (
        "bad_payload_agreement_A",
        "agreement",
        "A: Non-injective received-payload nonce agreement violation",
    ),
    (
        "bad_payload_injective_A",
        "injective",
        "A: Injective received-payload nonce agreement violation",
    ),
]:
    PROPERTIES[key] = {
        "role": "A",
        "kind": kind,
        "data": "received_nonce_pair",
        "title": title,
    }


def property_info(name):
    if not isinstance(name, str) or name not in PROPERTIES:
        raise ValueError("Unknown authentication property")
    p = PROPERTIES[name]
    a = p["role"]
    b = "B" if a == "A" else "A"
    data = (
        "the two nonce identities as decoded from the response (not A's expected local nonce)"
        if p["data"] == "received_nonce_pair"
        else "the local session challenge and the other role's challenge, in the order (RND_A, RND_B)"
    )
    descriptions = {
        "completion": f"Is there a bounded path on which {a} completes its role?",
        "aliveness": f"Is there a bounded path where {a} completes its role without {b} having previously started a role?",
        "agreement": f"Is there a bounded path where {a} completes its role without an earlier matching peer Running event agreeing on {data}?",
        "injective": f"Is there a bounded path where the completed roles of {a} cannot be matched one-to-one to strictly earlier peer Running events agreeing on {data}?",
    }
    return {
        **p,
        "id": name,
        "formula": f"EF({name})",
        "english": descriptions[p["kind"]]
        + (
            " SAT means a completion witness exists."
            if p["kind"] == "completion"
            else " SAT means a violation witness exists."
        )
        + " UNSAT applies only to the checked path length(s). A completion reachability check guards against vacuous authentication. "
        + SCOPE,
    }


def event_map(policy, name):
    if policy not in ("age", "b_binding", "both_binding"):
        raise ValueError("Unknown audited core policy")
    p = property_info(name)
    a = p["role"]
    kind = p["kind"]
    payload = p["data"] == "received_nonce_pair"

    def event(t, comp, label, tuple_id, session):
        return {
            "type": t,
            "component": comp,
            "label": label,
            "tuple": tuple_id,
            "session": session,
        }

    # A completes upon sending final response (L6/L17/L20); B completes on
    # successful delivery of final response (L7/L18/L21). No rejection counts.
    if a == "A":
        runs = [
            event("R", 0, 2 if kind == "aliveness" else 3, "a1_b1", 1),
            event("R", 1, 10 if kind == "aliveness" else 11, "a2_b2", 2),
        ]
        commits = [event("C", 0, 6, "a1_b1", 1), event("C", 1, 17, "a2_b2", 2)]
        if policy != "both_binding":
            commits.append(event("C", 1, 20, "a1_b1" if payload else "a2_b1", 2))
    else:
        runs = [
            event("R", 0, 1 if kind == "aliveness" else 6, "a1_b1", 1),
            event("R", 1, 9 if kind == "aliveness" else 17, "a2_b2", 2),
        ]
        if kind != "aliveness" and policy != "both_binding":
            runs.append(event("R", 1, 20, "a2_b1", 2))
        commits = [event("C", 0, 7, "a1_b1", 1), event("C", 1, 18, "a2_b2", 2)]
        if policy == "age":
            commits.append(event("C", 1, 21, "a2_b2", 2))
    return runs + commits


def history_check(rows, policy, name):
    """Independent event log and exhaustive bipartite matching, no SMT."""
    info = property_info(name)
    mapped = {(x["component"] + 1, x["label"]): x for x in event_map(policy, name)}
    events = []
    for row in rows:
        if row["depth"] == 0:
            continue
        for component, label in row["actions"].items():
            e = mapped.get((int(component), label))
            if e:
                events.append({**e, "depth": row["depth"]})
    runs = [e for e in events if e["type"] == "R"]
    commits = [e for e in events if e["type"] == "C"]
    choices = [
        [
            j
            for j, r in enumerate(runs)
            if r["depth"] < c["depth"]
            and (info["kind"] == "aliveness" or r["tuple"] == c["tuple"])
        ]
        for c in commits
    ]

    def match(i, used):
        if i == len(choices):
            return []
        for j in choices[i]:
            if j not in used:
                tail = match(i + 1, used | {j})
                if tail is not None:
                    return [j] + tail
        return None

    matching = match(0, set())
    if info["kind"] == "completion":
        satisfied = bool(commits)
    elif info["kind"] in ("aliveness", "agreement"):
        satisfied = any(not c for c in choices)
    else:
        satisfied = matching is None
    return {
        "satisfies_query": satisfied,
        "running": runs,
        "commits": commits,
        "eligible_running_indices": choices,
        "injective_matching": matching,
        "scope": "Independent strict-earlier event correspondence check; indexes refer to the displayed Running events.",
    }


def compiled_assertion(executable, depth, policy, name, smt):
    info = property_info(name)
    es = event_map(policy, name)
    for e in es:
        for d in range(1, depth + 1):
            if f'(declare-const a_0_{d}_{e["component"]} Int)' not in smt:
                raise RuntimeError("Unexpected native action variable schema")
    data = "".join(
        f'{e["type"]} {e["component"]} {e["label"]} {e["tuple"]}\n' for e in es
    )
    p = subprocess.run(
        [str(executable), str(depth), info["kind"]],
        input=data,
        text=True,
        capture_output=True,
        timeout=10,
    )
    if p.returncode or not p.stdout.startswith("(assert "):
        raise RuntimeError("C++ correspondence compiler failed: " + p.stderr[-300:])
    if not smt.rstrip().endswith("(check-sat)"):
        raise RuntimeError("Unexpected native SMT ending")
    return (
        smt.rsplit("(check-sat)", 1)[0]
        + "\n; TimeSec-K event correspondence, "
        + name
        + "\n"
        + p.stdout
        + "(check-sat)\n"
    )


def solve_auth(
    nta,
    executable,
    engine,
    bound,
    mode,
    policy,
    name,
    metadata,
    witness=True,
    total_seconds=75,
):
    start = time.monotonic()
    reports = []
    pieces = []
    root = None
    audit = None
    history = None
    checked = None
    answer = None
    note = "No validated witness."
    checker = HERE / "bmc_archive/bin/auth-correspondence"
    if not checker.is_file():
        raise RuntimeError(
            "C++ event correspondence compiler missing; rebuild archive engines."
        )
    with tempfile.TemporaryDirectory(prefix="timesec-auth-") as td:
        wd = Path(td)
        (wd / "model.nta").write_bytes(nta.read_bytes())
        (wd / "query.efo").write_text("EF(true)\nend\n")
        depths = list(range(bound + 1)) if mode == "within" else [bound]
        for index, depth in enumerate(depths):
            remaining = total_seconds - (time.monotonic() - start)
            if remaining <= 1:
                break
            try:
                p = subprocess.run(
                    [
                        str(executable),
                        "--only-last",
                        str(wd / "model"),
                        str(wd / "query"),
                        str(depth),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=min(15, remaining),
                )
                if p.returncode:
                    raise RuntimeError("Native emission failed: " + p.stderr[-250:])
                path = wd / f"model-k{depth}.smt"
                smt = compiled_assertion(checker, depth, policy, name, path.read_text())
                path.write_text(smt)
                pieces.append((depth, smt))
                digest = hashlib.sha256(smt.encode()).hexdigest()
                remaining = total_seconds - (time.monotonic() - start)
                if remaining <= 1:
                    break
                # Share the remaining budget between the depths still to check: at least 5 s each
                # (the former fixed cap), at most the worker's 20 s limit. A single exact-depth
                # query therefore no longer turns UNKNOWN at 5 s while 70 s of budget is unused.
                # The outer timeout keeps the former 17 s allowance for start-up and witness recovery.
                share_ms = int(remaining * 1000 / (len(depths) - index))
                solver_ms = max(
                    100, min(int(remaining * 1000), max(5000, min(20000, share_ms)))
                )
                raw = wd / "solver.txt"
                q = subprocess.run(
                    [
                        sys.executable,
                        str(HERE / "solver_worker.py"),
                        str(path),
                        str(raw),
                        "--timeout-ms",
                        str(solver_ms),
                    ]
                    + (["--witness"] if witness else []),
                    capture_output=True,
                    text=True,
                    timeout=min(solver_ms / 1000 + 17, remaining),
                )
                if q.returncode:
                    raise RuntimeError("Solver worker failed: " + q.stderr[-300:])
                r = json.loads(q.stdout.strip().splitlines()[-1])
                status = r["status"]
                reports.append(
                    {
                        "depth": depth,
                        "status": status,
                        "smt_sha256": digest,
                        "solver_excerpt": raw.read_text()[:200],
                    }
                )
                if status == "sat":
                    answer = "sat"
                    checked = depth
                    root = r.get("root_witness")
                    note = r.get("witness_note") or note
                    audit = audit_root(nta, root, engine, None, metadata)
                    if audit and audit["status"] == "validated":
                        history = history_check(root, policy, name)
                        if not history["satisfies_query"]:
                            audit = {
                                **audit,
                                "status": "not_validated",
                                "reason": "Independent event correspondence disagrees with SAT",
                            }
                            root = None
                            answer = "inconsistent"
                            note = (
                                "Independent checker disagrees; do not use this result."
                            )
                        else:
                            note = "Concrete timed path and independent Running/Commit correspondence validated."
                    elif audit:
                        root = None
                        note = "Root trace not validated; solver status preserved."
                    break
            except (
                subprocess.TimeoutExpired,
                RuntimeError,
                OSError,
                ValueError,
                KeyError,
                IndexError,
            ) as exc:
                reports.append(
                    {"depth": depth, "status": "unknown", "reason": str(exc)[:240]}
                )
        if answer is None:
            answer = (
                "unsat"
                if len(reports) == (bound + 1 if mode == "within" else 1)
                and all(r["status"] == "unsat" for r in reports)
                else "unknown"
            )
    smt = (
        pieces[0][1]
        if mode == "exact" and len(pieces) == 1
        else "\n".join(f"; Independent cut {d}\n(reset)\n" + s for d, s in pieces)
    )
    evidence = {
        "property": property_info(name),
        "event_map": event_map(policy, name),
        "history": history,
        "depth_results": reports,
        "status": answer,
        "checked_depth": checked,
        "depth_mode": mode,
    }
    return {
        "status": answer,
        "checked_depth": checked,
        "depth_results": reports,
        "root_witness": root,
        "witness_audit": audit,
        "witness_note": note,
        "authentication": evidence,
        "elapsed_s": round(time.monotonic() - start, 3),
        "smt": smt,
        "solver": json.dumps(evidence, indent=2),
    }
