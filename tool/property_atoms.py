"""Read exact valuations and user-facing descriptions from a split-step NTA."""

import re
from pathlib import Path


def atoms(path: Path):
    text = path.read_text(encoding="utf-8")
    out = {}
    heads = {
        int(m[1]): m[2].strip(" -—")
        for m in re.finditer(r"(?m)^# Automaton #(\d+)\s+([^\n]*)", text)
    }
    deliveries = {
        int(l): (sid, step)
        for l, sid, step in re.findall(
            r"(?m)^#\s+(\d+)\s+->\s+r\d+:sid=(\d+),step=(\d+),[^\n]*PHASE=deliver\s*$",
            text,
        )
    }
    i = 0
    inside = False
    maxloc = 0
    for raw in text.splitlines():
        s = raw.split("#", 1)[0].strip()
        if s == "automaton":
            i += 1
            inside = False
            maxloc = 0
        elif s.startswith("location "):
            maxloc = max(maxloc, int(s.split()[1]))
        elif s == "valuation":
            inside = True
        elif s == "end" and inside:
            inside = False
        elif inside and re.fullmatch(r"\d+(?:\s+\d+)+", s):
            loc, *props = map(int, s.split())
            name = heads.get(i, "Component " + str(i))
            if "exclusive honest or replay response" in name:
                desc = "Session 2: " + {
                    0: "initial",
                    1: "challenge in transit",
                    2: "challenge delivered / response choice",
                    3: "honest response in transit",
                    4: "honest response delivered fresh",
                    5: "honest response delivered stale",
                    6: "replay in transit",
                    7: "replay delivered fresh (policy decision separate)",
                    8: "replay delivered stale",
                }.get(loc, f"location {loc}")
                kind = "execution"
            elif "DECODED_CHALLENGE" in name:
                desc = "A compares decrypted challenge with its session-2 nonce: " + {
                    0: "no response yet",
                    1: "equal",
                    2: "different",
                }.get(loc, f"location {loc}")
                kind = "decoded_challenge"
            elif "LOCAL_PROGRESS owner=" in name:
                desc = (
                    name.replace("LOCAL_PROGRESS", "Local progress") + f" - phase {loc}"
                )
                kind = "event"
            elif "wykonaniowy" in name or "execution automaton" in name.lower():
                run = re.search(r"\br\d+\b", name)
                run = run.group() if run else str(i)
                if loc == 0:
                    desc = f"{run}: initial execution location"
                elif loc == maxloc and loc % 2:
                    desc = f"{run}: terminal / reserved FAIL location (inspect incoming guards)"
                elif loc % 2:
                    desc = f"{run}: in transit at step {(loc+1)//2} (after SEND, before DELIVER)"
                else:
                    desc = f"{run}: after DELIVER of step {loc//2}" + (
                        " (last normal location)"
                        if loc == maxloc or loc == maxloc - 1
                        else ""
                    )
                kind = "execution"
            elif "RESPONSE_POLICY session=2 step=2" in name:
                desc = "Session 2 response policy (global ground truth): " + {
                    0: "decision pending",
                    1: "accepted with matching session challenge",
                    2: "accepted despite mismatching session challenge",
                    3: "rejected because challenge age exceeded lifetime",
                    4: "rejected because challenge belongs to a different session",
                }.get(loc, f"location {loc}")
                kind = "response_policy"
            elif "LOCAL_RESPONSE_DECISION owner=A session=2 step=2" in name:
                desc = "Session 2 local decision observed by A: " + {
                    0: "pending",
                    1: "accepted",
                    2: "rejected because stale",
                    3: "rejected by session binding check",
                }.get(loc, f"location {loc}")
                kind = "local_response_decision"
            elif "REPLAY_STORE" in name:
                desc = "Opaque ciphertext store: " + {
                    0: "source response not yet captured",
                    1: "source response captured",
                }.get(loc, f"location {loc}")
                kind = "replay_store"
            elif "SSTIS_RECEIVER_STATUS" in name:
                rec = re.search(r"receiver=([A-Z])", name)
                lab = re.search(r"original_label=(\d+)", name)
                desc = f'Local freshness decision: receiver {rec.group(1) if rec else "?"}, original delivery L{lab.group(1) if lab else "?"} — ' + {
                    0: "pending",
                    1: "freshness check passed",
                    2: "freshness check rejected",
                }.get(
                    loc, f"location {loc}"
                )
                if lab and int(lab.group(1)) in deliveries:
                    sid, step = deliveries[int(lab.group(1))]
                    receiver = rec.group(1) if rec else "?"
                    desc = f"Session {sid}, step {step}, receiver {receiver}: " + {
                        0: "pending",
                        1: "freshness check passed",
                        2: "freshness check rejected",
                    }.get(loc, f"location {loc}")
                kind = "outcome"
            elif "SSTIS_ROLE_OBSERVER" in name:
                desc = name.replace("SSTIS_ROLE_OBSERVER", "Event monitor") + (
                    " — event recorded" if loc == 1 else " — initial flag"
                )
                kind = "event"
            elif "K(" in name:
                desc = (
                    "Term acquisition "
                    + name[name.index("K(") :]
                    + f" · location s{loc}"
                )
                kind = "message"
            else:
                desc = f"Component {i} · location s{loc}"
                kind = "other"
            for p in props:
                row = out.setdefault(
                    p,
                    {
                        "atom": "p" + str(p),
                        "locations": [],
                        "description": desc,
                        "kind": kind,
                    },
                )
                row["locations"].append(
                    {"component": i, "location": loc, "description": desc}
                )
    for row in out.values():
        if len(row["locations"]) > 1:
            row["description"] = (
                "Disjunction of "
                + str(len(row["locations"]))
                + " declared locations; inspect mappings"
            )
    meta = path.parent / "observer_metadata.json"
    if meta.is_file():
        import json

        metadata = json.loads(meta.read_text())
        detail = metadata.get("full_core_experiment")
        kp = metadata.get("kp_knowledge")
        if kp:
            for i, row in out.items():
                name = "p" + str(i)
                desc = kp["descriptions"].get(name)
                if desc:
                    row["description"] = desc
                    row["kind"] = (
                        "local_binding"
                        if any(
                            ":binding:" in key and val == name
                            for key, val in kp["properties"].items()
                        )
                        else (
                            "local_timing_report"
                            if any(
                                ":timing:" in key and val == name
                                for key, val in kp["properties"].items()
                            )
                            else (
                                "local_decision"
                                if any(
                                    ":decision:" in key and val == name
                                    for key, val in kp["properties"].items()
                                )
                                else (
                                    "term_knowledge"
                                    if name in kp["properties"].values()
                                    else "knowledge_state"
                                )
                            )
                        )
                    )
                    for location in row["locations"]:
                        location["description"] = desc
        active = metadata.get("active_delivery")
        if active:
            last = {}
            for e in metadata["events"]:
                if e["phase"] == "deliver" and e["sender"] != "I":
                    last[e["execution_component"] + 1] = max(
                        last.get(e["execution_component"] + 1, 0), 2 * e["step"]
                    )
            for i, row in out.items():
                if row["kind"] == "execution" and len(row["locations"]) == 1:
                    x = row["locations"][0]
                    c = x["component"]
                    l = x["location"]
                    if last.get(c) == l:
                        row["description"] = x["description"] = (
                            f"Session {c}: normal completion (ground reference schedule)"
                        )
                desc = active["descriptions"].get("p" + str(i))
                if desc:
                    row["description"] = desc
                    row["kind"] = "active_delivery"
                    for location in row["locations"]:
                        location["description"] = desc
        if detail:
            for i, row in out.items():
                desc = detail["descriptions"].get("p" + str(i))
                if desc:
                    row["description"] = desc
                    row["locations"][0]["description"] = desc
    return out
