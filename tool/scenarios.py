"""Expose the original SSTIS interpretation scenarios without silently running honest paths.

Only the packaged reference run is executable. Non-reference scenarios are
visible for inspection and *explicitly rejected* by /api/run until compiled
and independently checked. This prevents false attack-verification claims.
"""

from __future__ import annotations
import json
from sstis_engine import MODELS, LIB
from scenario_tools import classify


def scenarios(model: str) -> dict:
    if model not in MODELS:
        return {
            "model": model,
            "selected": "reference",
            "scenarios": [
                {
                    "name": "reference",
                    "label": "Current packaged model",
                    "runnable": True,
                    "override_count": 0,
                    "notes": "Native TIS/TIIS model.",
                }
            ],
        }
    entry = MODELS[model]
    path = (LIB / entry["interpretations"]).resolve()
    if LIB.resolve() not in path.parents:
        raise ValueError("Scenario path outside catalog")
    obj = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for r in obj.get("runs", []):
        name = r.get("name", "")
        if not isinstance(name, str) or not name or len(name) > 150:
            continue
        overrides = r.get("overrides", [])
        if not isinstance(overrides, list):
            overrides = []
        runnable = name == entry["run"]
        category, reason = classify(r)
        compiled = (
            next(
                (
                    k
                    for k, v in MODELS.items()
                    if v.get("derived_scenario")
                    and v["source_sha256"] == entry["source_sha256"]
                    and v["run"] == name
                ),
                None,
            )
            if not runnable
            else None
        )
        steps = []
        for item in overrides[:25]:
            if isinstance(item, dict):
                steps.append(
                    {
                        k: str(item[k])[:180]
                        for k in ("sid", "step", "kind", "edge", "L", "tc_extra")
                        if k in item
                    }
                )
        rows.append(
            {
                "name": name,
                "label": (
                    name.replace("_", " ")
                    + " · controlled "
                    + entry["kp_experiment"]["mode"].replace("_", " ")
                    if runnable and entry.get("kp_experiment")
                    else name.replace("_", " ")
                ),
                "runnable": runnable,
                "override_count": len(overrides),
                "overrides": steps,
                "category": category,
                "compiled_model": compiled,
                "notes": (
                    "Finite term-knowledge experiment with explicit key ownership and a documented generation repair where applicable; not unchanged historical reproduction."
                    if runnable and entry.get("kp_experiment")
                    else (
                        "Controlled three-message SP2SP core; not a historical SSTIS scenario."
                        if runnable and entry.get("full_core_experiment")
                        else (
                            "Controlled response-prefix experiment: full opaque-message identity and an explicit response policy; not the historical SSTIS override."
                            if runnable
                            and (
                                entry.get("replay_experiment")
                                or entry.get("mixed_experiment")
                            )
                            else (
                                "Compiled selected delivery restriction; local freshness outcome only."
                                if runnable and entry.get("scenario_target")
                                else (
                                    "Compiled reference execution. A bounded location/knowledge query can run."
                                    if runnable
                                    else (
                                        "Open the separately compiled scenario model. The source selection never substitutes a reference model."
                                        if compiled
                                        else "SOURCE ONLY: "
                                        + reason
                                        + " Selecting it must not run the reference model."
                                    )
                                )
                            )
                        )
                    )
                ),
            }
        )
    return {
        "model": model,
        "selected": entry["run"],
        "scenarios": rows,
        "scope": "Only the selected compiled run may be verified. Other entries are source descriptions or links to separately compiled scenario models.",
    }


def validate_selected(model: str, selection: object) -> None:
    if model not in MODELS:
        return
    reference = MODELS[model]["run"]
    if selection is None:
        return  # backwards compatibility: reference is default
    if not isinstance(selection, str) or selection != reference:
        raise ValueError(
            "Selected SSTIS attack scenario is source-only, not compiled. The application will not silently verify the reference run instead."
        )
