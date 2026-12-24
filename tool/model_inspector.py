"""Read-only parser for packaged NTA automata, not a simulator or solver witness."""

from __future__ import annotations
from pathlib import Path
import re
from archive_engine import MODELS as ARCHIVE_MODELS, ENGINES as ARCHIVE_ENGINES
from sstis_engine import MODELS as SSTIS_MODELS, LIB
from app_paths import NATIVE_MODEL
from project_import import model_dir
from property_atoms import atoms
from protocol_knowledge import make_observer_map

AUT_RE = re.compile(r"(?m)^automaton(?:\s+#(\d+))?\s*$")
LOC_RE = re.compile(r"(?m)^location\s+(\d+)\s*$")
TR_RE = re.compile(r"(?m)^transition\s+(\d+)\s+(\d+)\s+(\d+)\s*$")


def inspect(model: str, engine: str = "tis") -> dict:
    if model in SSTIS_MODELS:
        path = model_dir(model) / "model.nta"
        proto = model_dir(model) / "model.protoc"
        label = SSTIS_MODELS[model]["label"]
        source = (
            "Finite symbolic term-knowledge product; explicit keys and prescribed message schedule"
            if SSTIS_MODELS[model].get("kp_experiment")
            else (
                "Controlled three-message SP2SP core; explicit role ownership"
                if SSTIS_MODELS[model].get("full_core_experiment")
                else (
                    "Mixed honest/replay response-prefix (reduced local observations)"
                    if SSTIS_MODELS[model].get("mixed_experiment")
                    else (
                        "Controlled SP2SP response-prefix replay experiment"
                        if SSTIS_MODELS[model].get("replay_experiment")
                        else (
                            "User-imported split-step model"
                            if SSTIS_MODELS[model].get("user_import")
                            else (
                                "SSTIS timed outcome experiment"
                                if SSTIS_MODELS[model].get("derived_scenario")
                                else "SSTIS reference execution; source-only attack cases available for inspection"
                            )
                        )
                    )
                )
            )
        )
    elif model in ARCHIVE_MODELS:
        engine = engine if engine in ARCHIVE_ENGINES else "tis"
        path = (
            Path(__file__).parent
            / "archived_models"
            / ARCHIVE_ENGINES[engine]
            / (model + ".nta")
        )
        proto = None
        label = ARCHIVE_MODELS[model]["label"]
        source = "Archived automata fixture"
    elif model == "sp2sp":
        path = NATIVE_MODEL
        proto = None
        label = "SP2SP LF9"
        source = "Curated timed protocol model"
    else:
        raise ValueError("Unknown model")
    content = path.read_text(encoding="utf-8", errors="replace")
    info = {}
    for m in re.finditer(r"(?m)^# Automaton #(\d+)\s+([^\n]*)", content):
        info[int(m[1])] = m[2].strip(" -—")[:140]
    blocks = list(AUT_RE.finditer(content))
    automata = []
    for i, m in enumerate(blocks):
        num = int(m[1]) if m[1] is not None else i + 1
        part = (
            content[m.end() : blocks[i + 1].start()]
            if i + 1 < len(blocks)
            else content[m.end() :]
        )
        # A given .nta automaton closes at 'end #automaton N'.
        close = re.search(r"(?m)^end\s+#automaton\b.*$", part)
        if close:
            part = part[: close.start()]
        locs = [int(v) for v in LOC_RE.findall(part)]
        matches = list(TR_RE.finditer(part))
        transitions = []
        for j, t in enumerate(matches):
            segment = (
                part[t.end() : matches[j + 1].start()]
                if j + 1 < len(matches)
                else part[t.end() :]
            )
            details = segment.split("\nend", 1)[0].strip().splitlines()[:5]
            transitions.append(
                {
                    "from": int(t[1]),
                    "to": int(t[2]),
                    "label": int(t[3]),
                    "details": " · ".join(v.strip() for v in details if v.strip())[
                        :210
                    ],
                }
            )
        name = info.get(
            num,
            ("Execution automaton" if i < 2 else "State / term monitor")
            + " "
            + str(num),
        )
        name = re.sub(
            r"automat wykonaniowy dla", "Execution automaton for", name, flags=re.I
        )
        name = re.sub(
            r"automat wiedzowy", "Message-acquisition monitor", name, flags=re.I
        )
        name = re.sub(r"\bautomat\b", "automaton", name, flags=re.I)
        name = name[:1].upper() + name[1:]
        kind = (
            "execution"
            if (
                "execution automaton" in name.lower()
                or ("wykonaniowy" in info.get(num, "").lower())
                or (i < 2 and not info)
            )
            else "monitor"
        )
        visited = {locs[0]} if locs else set()
        changed = True
        while changed:
            earlier = len(visited)
            visited.update(t["to"] for t in transitions if t["from"] in visited)
            changed = len(visited) != earlier
        unused = [s for s in locs if s not in visited]
        # Older generated NTA models reserved a FAIL location even when no
        # violating transition was emitted. Never draw an invented edge to it.
        reserved = []
        if (
            kind == "execution"
            and locs
            and locs[-1] % 2 == 1
            and locs[-1] in unused
            and not any(t["to"] == locs[-1] for t in transitions)
        ):
            reserved = [locs[-1]]
        automata.append(
            {
                "id": num,
                "name": name,
                "locations": locs,
                "transitions": transitions,
                "total_transitions": len(matches),
                "type": kind,
                "unreachable_locations": unused,
                "reserved_fail_locations": reserved,
            }
        )
    messages = []
    if proto and proto.exists():
        for line in proto.read_text(encoding="utf-8").splitlines():
            if ";L:" in line and "->" in line and line.strip().startswith("sid="):
                match = re.match(
                    r"sid=(\d+);step=(\d+);([^;]+);([^;]*);[^\n]*?L:(.*);$",
                    line.strip(),
                )
                if match:
                    messages.append(
                        {
                            "session": int(match[1]),
                            "step": int(match[2]),
                            "edge": match[3],
                            "delay": match[4],
                            "message": match[5][:150],
                        }
                    )
    observer_maps = {}
    if model in SSTIS_MODELS:
        observer_maps = {
            profile: (model_dir(model) / (profile + ".obs")).read_text(encoding="utf-8")
            for profile in SSTIS_MODELS[model]["profile_names"]
        }
    elif model == "sp2sp":
        for profile in (
            "minimal_flags",
            "minimal_send_age",
            "minimal_pair",
            "role_ages",
            "role_status",
        ):
            p = path.parent / ("sp2sp_v48_lf9_" + profile + ".obs")
            if p.is_file():
                observer_maps[profile] = make_observer_map(p, profile, "AB")
    else:
        observer_maps = {"archived_components": "A: 0\nB: 1\nG: 0 1\n"}
    entry = SSTIS_MODELS.get(model, {})
    if entry.get("kp_experiment", {}).get("active_delivery"):
        source = (
            "Finite active delivery with explicit receiver decisions on selected slots"
            if entry["kp_experiment"]["active_delivery"].get("decisions")
            else "Finite explicit active delivery alternatives; ground matching only; no receiver decision inference"
        )
        if entry["kp_experiment"]["active_delivery"].get("receiver_deadlines"):
            source = "Finite active delivery with receiver response deadlines and discrete local verdicts"
        if entry["kp_experiment"]["active_delivery"].get("received_term_timers"):
            source = "Finite active delivery with idealised actual-payload age and optional response deadlines"
        for b in entry["kp_experiment"]["active_delivery"]["branches"]:
            messages.append(
                {
                    "session": b["session"],
                    "step": b["step"],
                    "edge": (
                        "I -> " + b["receiver"] + " (injection)"
                        if b["kind"] == "inject"
                        else "I (suppression)"
                    ),
                    "delay": "D=0",
                    "message": b.get("message", "No receipt"),
                }
            )
    if entry.get("mixed_experiment") or entry.get("full_core_experiment"):
        meta = __import__("json").loads(
            (model_dir(model) / "observer_metadata.json").read_text()
        )
        messages = [
            {
                "session": e["sid"],
                "step": e["step"],
                "edge": e["sender"] + "->" + e["receiver"] + " (" + e["variant"] + ")",
                "delay": "D=0",
                "message": e["message"],
            }
            for e in meta["events"]
            if e["phase"] == "send"
        ]
    props = list(atoms(path).values()) if model in SSTIS_MODELS else []
    by_atom = {x["atom"]: x for x in props}
    for o in entry.get("outcomes", []):
        for field, meaning in [
            ("pending_atom", "pending"),
            ("accepted_atom", "freshness check passed"),
            ("rejected_atom", "freshness check rejected"),
        ]:
            if o[field] in by_atom:
                by_atom[o[field]][
                    "description"
                ] = f"Session {o['session']}, step {o['step']}, receiver {o['receiver']}: {meaning}"
    from authentication import PROPERTIES as AUTH_PROPERTIES, property_info

    auth = (
        [property_info(k) for k in AUTH_PROPERTIES]
        if entry.get("full_core_experiment")
        else []
    )
    return {
        "authentication_properties": auth,
        "model": model,
        "label": label,
        "source": source,
        "joint_experiment": entry.get("joint_experiment"),
        "source_normalization": entry.get("source_normalization"),
        "automata": automata,
        "total_automata": len(automata),
        "messages": messages,
        "properties": props,
        "kp_experiment": entry.get("kp_experiment"),
        "kp_knowledge": (
            __import__("json")
            .loads((model_dir(model) / "observer_metadata.json").read_text())
            .get("kp_knowledge")
            if entry.get("kp_experiment")
            else None
        ),
        "replay_experiment": entry.get("replay_experiment"),
        "mixed_experiment": entry.get("mixed_experiment"),
        "full_core_experiment": entry.get("full_core_experiment"),
        "outcomes": entry.get("outcomes", []),
        "scenario_target": entry.get("scenario_target"),
        "observation_audit": entry.get("observation_audit"),
        "observers": observer_maps,
        "source_files": (
            {
                "ab": (LIB / SSTIS_MODELS[model]["ab"]).read_text(encoding="utf-8"),
                "interpretations": (
                    LIB / SSTIS_MODELS[model]["interpretations"]
                ).read_text(encoding="utf-8"),
                **(
                    {
                        "key_policy": (model_dir(model) / "key_policy.json").read_text(
                            encoding="utf-8"
                        )
                    }
                    if (model_dir(model) / "key_policy.json").is_file()
                    else {}
                ),
            }
            if model in SSTIS_MODELS
            else {}
        ),
        "model_sha256": __import__("hashlib").sha256(path.read_bytes()).hexdigest(),
        "scope": "Static source automata and declared message steps; NOT a solver-generated execution trace.",
    }
