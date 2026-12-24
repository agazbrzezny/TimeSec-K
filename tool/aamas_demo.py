"""Curated demo fixtures. Import through the public compiler, never serve old verdicts.

Only three fixed fixture identifiers are accepted; no path or raw NTA input.
Re-use a verified local project to avoid exhausting the user-project quota.
Numerical query atoms are pinned to audited model/source/observer digests and
semantic property declarations. Changed fixtures fail closed.
"""

from __future__ import annotations
import hashlib, json, threading
from pathlib import Path
from project_import import import_project, model_dir, ID_RE
from kp_finite_knowledge import verify_compiled

ROOT = Path(__file__).resolve().parents[1] / "examples/aamas_demo"
CASES = ("shape", "nonce", "timing")
LOCK = threading.Lock()


def fixture(key):
    if key not in CASES:
        raise ValueError("Unknown demo case")
    entry = json.loads((ROOT / "fixtures.json").read_text())[key]
    r = json.loads((ROOT / (key + ".json")).read_text())
    return entry, r


def verify_fixture(folder, record, entry, request):
    if record.get("label") != request["name"] or record.get("user_import") is not True:
        raise ValueError("Not the named demo fixture")
    if record.get("source_normalization", {}).get("status") != "validated":
        raise ValueError("Demo requires the source normalization certificate")
    for name, digest in entry["sha256"].items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Demo fixture digest mismatch: " + name)
    if record.get("model_sha256") != entry["sha256"]["model.nta"]:
        raise ValueError("Registered demo model digest mismatch")
    if (folder / "protocol.ab").read_text() != request["ab"] or json.loads(
        (folder / "key_policy.json").read_text()
    ) != request["key_policy"]:
        raise ValueError("Demo fixture source or policy mismatch")
    m = json.loads((folder / "observer_metadata.json").read_text())
    kp = m["kp_knowledge"]
    if (
        kp["properties"] != entry["properties"]
        or m["active_delivery"]["descriptions"] != entry["active_descriptions"]
    ):
        raise ValueError("Demo atom correspondence changed; review the curated queries")
    if (
        record["kp_experiment"]["properties"] != kp["properties"]
        or record["kp_experiment"]["key_policy"] != request["key_policy"]
    ):
        raise ValueError("Demo record differs from the declared model")
    verify_compiled(folder, record)


def prepare(payload, models):
    if (
        not isinstance(payload, dict)
        or set(payload) != {"case"}
        or payload["case"] not in CASES
    ):
        raise ValueError("Choose shape, nonce or timing")
    key = payload["case"]
    entry, r = fixture(key)
    if not LOCK.acquire(blocking=False):
        raise ValueError("Another demo preparation is running; retry")
    try:
        # Only previously imported, fully revalidated fixtures can be reused.
        for ident, rec in list(models.items()):
            if not ID_RE.fullmatch(ident) or rec.get("label") != r["name"]:
                continue
            try:
                verify_fixture(model_dir(ident), rec, entry, r)
            except (OSError, ValueError, TypeError, KeyError):
                continue
            return result(key, ident, rec, entry, r, True)
        q = dict(r)
        q["key_policy"] = json.dumps(r["key_policy"], indent=2)
        imp = import_project(q, models)
        ident, rec = imp["model"], imp["record"]
        verify_fixture(model_dir(ident), rec, entry, r)
        return result(key, ident, rec, entry, r, False)
    finally:
        LOCK.release()


def result(key, ident, rec, entry, r, reused):
    return {
        "status": "validated",
        "case": key,
        "model": ident,
        "scenario": "honest",
        "label": r["name"],
        "reused": reused,
        "sha256": entry["sha256"],
        "source_certificate": rec["source_normalization"],
        "protocol": r["ab"],
        "policy": r["key_policy"],
    }
