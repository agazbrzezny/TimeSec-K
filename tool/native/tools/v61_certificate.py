#!/usr/bin/env python3
"""V61 reproducible native DP *test* certificates (NOT formal SMT proofs).

Generation: hash each native C++-emitted SMT term and store exact-rational
challenge valuations with independently checked history/cell outcomes.
Replay: re-emit from the current native binary, verify all hashes, re-parse and
re-type each term, evaluate EVERY DP cell, and compare with history semantics.
No network, pickle, eval(), float or trust in the JSON output as a proof.
"""

from __future__ import annotations
import argparse, hashlib, json, random, sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from audit_v59_smt_semantics import (
    native_dp_tree,
    make_frames,
    observation,
    native_environment,
    history_prefixes,
)
from v60_typed_ir import lower, evaluate, count_ops
from audit_v56_smt_structure import inspect_smt
from audit_v57_dp_emission import audit_branch
from regression_local_recall_v54 import generate, obs_profile
from regression_native_quantization_v51 import ENGINES, FORMULAS
from audit_v60_typed_ir import PROFILES, fingerprint

PROTOCOL = "TISK-V61-CERT-V1"
MODES = ("constant", "stutter", "independent")


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(obj):
    v = obj if isinstance(obj, bytes) else dump(obj).encode("utf-8")
    return hashlib.sha256(v).hexdigest()


def pack_frame(s):
    return {
        "w": {str(k): int(v) for k, v in sorted(s["w"].items())},
        "x": {str(k): str(Fraction(v)) for k, v in sorted(s["x"].items())},
    }


def pack_frames(frames):
    return [pack_frame(s) for s in frames]


def unpack_frames(frames):
    if not isinstance(frames, list) or not frames:
        raise ValueError("missing frames")
    ans = []
    for f in frames:
        if set(f) != {"w", "x"}:
            raise ValueError("frame schema")
        if not isinstance(f["w"], dict) or not isinstance(f["x"], dict):
            raise ValueError("frame maps")
        w = {int(k): v for k, v in f["w"].items()}
        if any(type(v) is not int for v in w.values()):
            raise ValueError("flags must be integers")
        x = {int(k): Fraction(v) for k, v in f["x"].items()}
        ans.append({"w": w, "x": x})
    return ans


def trace_sha(trace):
    if any(type(v) is not bool for v in trace.values()):
        raise ValueError("nonboolean DP binding")
    return sha({k: trace[k] for k in sorted(trace)})


def test_challenge(tree, typed, comps, ages, quantum, k, depth, challenge):
    if set(challenge) != {"mode", "a", "b", "result", "trace_sha256"}:
        raise ValueError("challenge schema changed")
    a = unpack_frames(challenge["a"])
    b = unpack_frames(challenge["b"])
    if len(a) != k + 1 or len(b) != depth + 1:
        raise ValueError("incorrect lengths")
    for frame in a + b:
        if not set(comps).issubset(frame["w"]):
            raise ValueError("unbound visible flags")
        if not all(mon in frame["w"] and clk in frame["x"] for mon, clk in ages):
            raise ValueError("missing monitor/clock pair")
    env = native_environment(a, b)
    trace = {}
    result = evaluate(typed, env, trace)
    ha = history_prefixes(a, comps, ages, quantum)
    hb = history_prefixes(b, comps, ages, quantum)
    if result != (ha[-1] == hb[-1]):
        raise AssertionError("terminal SMT/IR differs from histories")
    if result != challenge["result"] or type(challenge["result"]) is not bool:
        raise AssertionError("stored answer differs")
    if trace_sha(trace) != challenge["trace_sha256"]:
        raise AssertionError("stored intermediate DP trace differs")
    required = {f"__v54_ch0_{i}" for i in range(1, k + 1)}
    required |= {f"__v54_ch1_{j}" for j in range(1, depth + 1)}
    required |= {f"__v54_eq_{i}_{j}" for i in range(k + 1) for j in range(depth + 1)}
    if set(trace) != required:
        raise AssertionError("wrong intermediate DP binding set")
    for i in range(1, k + 1):
        if trace[f"__v54_ch0_{i}"] is not (
            observation(a[i], comps, ages, quantum)
            != observation(a[i - 1], comps, ages, quantum)
        ):
            raise AssertionError("main change mismatch")
    for j in range(1, depth + 1):
        if trace[f"__v54_ch1_{j}"] is not (
            observation(b[j], comps, ages, quantum)
            != observation(b[j - 1], comps, ages, quantum)
        ):
            raise AssertionError("alt change mismatch")
    for i in range(k + 1):
        for j in range(depth + 1):
            if trace[f"__v54_eq_{i}_{j}"] is not (ha[i] == hb[j]):
                raise AssertionError(f"DP_{i}_{j} disagrees with histories")
    return len(trace)


def deterministic_frames(engine, formula, profile, quantum, depth, mode, comps, ages):
    seed = int(sha([engine, formula, profile, quantum, depth, mode])[:16], 16)
    return make_frames(random.Random(seed), comps, ages, 8, depth, mode)


def all_native():
    for engine in ENGINES:
        for formula in FORMULAS:
            for profile, quantum in PROFILES:
                smt = generate(engine, formula, profile, quantum)
                branches = inspect_smt(smt)["branches"]
                if len(branches) != 9:
                    raise AssertionError("expected all 9 cuts")
                yield engine, formula, profile, quantum, smt, branches


def generate_certificate():
    cpp = sorted(
        p
        for p in (ROOT / "src").rglob("*")
        if p.suffix in (".cc", ".h", ".hh", ".hpp", ".cpp")
    )
    cert = {
        "protocol": PROTOCOL,
        "scope": "LF9,k=8,local-recall, native selected DP let subterms",
        "cpp_source_fingerprint_sha256": fingerprint(cpp),
        "binary_sha256": {},
        "cases": [],
        "limitations": [
            "replayable finite test certificate; no universal C++/SMT proof",
            "synthetic rational valuations; no NTA transition constraints",
            "depends on Python extraction/type checker; not checked by Lean kernel",
        ],
    }
    for engine in ENGINES:
        p = ROOT / "bin" / (engine + "-K")
        if not p.is_file():
            raise FileNotFoundError("Missing native executable " + str(p))
        cert["binary_sha256"][engine] = hashlib.sha256(p.read_bytes()).hexdigest()
    for eng, form, profile, quantum, smt, branches in all_native():
        comps, ages = obs_profile(profile)
        row = {
            "engine": eng,
            "formula": form,
            "profile": profile,
            "quantum": quantum,
            "smt_sha256": hashlib.sha256(smt.encode()).hexdigest(),
            "cuts": [],
        }
        for depth, branch in enumerate(branches):
            body = branch["body"]
            structural = audit_branch(body, profile, quantum, 8, depth)
            tree, term_hash = native_dp_tree(body)
            typed = lower(tree)
            if typed.sort != "Bool":
                raise AssertionError("wrong native result sort")
            ops = count_ops(typed)
            if ops.get("let", 0) != structural["bindings"]:
                raise AssertionError("native binding count")
            cut = {
                "depth": depth,
                "term_sha256": term_hash,
                "binding_count": structural["bindings"],
                "challenges": [],
            }
            for mode in MODES:
                a, b = deterministic_frames(
                    eng, form, profile, quantum, depth, mode, comps, ages
                )
                ha = history_prefixes(a, comps, ages, quantum)
                hb = history_prefixes(b, comps, ages, quantum)
                trace = {}
                result = evaluate(typed, native_environment(a, b), trace)
                challenge = {
                    "mode": mode,
                    "a": pack_frames(a),
                    "b": pack_frames(b),
                    "result": result,
                    "trace_sha256": trace_sha(trace),
                }
                test_challenge(tree, typed, comps, ages, quantum, 8, depth, challenge)
                cut["challenges"].append(challenge)
            row["cuts"].append(cut)
        cert["cases"].append(row)
        print(
            f"CERT V61 {eng} {profile} {quantum}: 9 cuts x {len(MODES)} exact inputs",
            flush=True,
        )
    return cert


def verify_certificate(cert):
    if not isinstance(cert, dict) or cert.get("protocol") != PROTOCOL:
        raise ValueError("wrong certificate format")
    cpp = sorted(
        p
        for p in (ROOT / "src").rglob("*")
        if p.suffix in (".cc", ".h", ".hh", ".hpp", ".cpp")
    )
    if cert.get("cpp_source_fingerprint_sha256") != fingerprint(cpp):
        raise AssertionError("C++ source fingerprint mismatch")
    for engine in ENGINES:
        p = ROOT / "bin" / (engine + "-K")
        if (
            not p.is_file()
            or cert.get("binary_sha256", {}).get(engine)
            != hashlib.sha256(p.read_bytes()).hexdigest()
        ):
            raise AssertionError("binary hash mismatch " + engine)
    rows = cert.get("cases")
    if not isinstance(rows, list) or len(rows) != len(ENGINES) * len(FORMULAS) * len(
        PROFILES
    ):
        raise ValueError("missing or extra native cases")
    checks = 0
    cells = 0
    for saved, (eng, form, profile, quantum, smt, branches) in zip(rows, all_native()):
        for name, want in [
            ("engine", eng),
            ("formula", form),
            ("profile", profile),
            ("quantum", quantum),
        ]:
            if saved.get(name) != want:
                raise AssertionError("native case order/identity mismatch: " + name)
        if saved.get("smt_sha256") != hashlib.sha256(smt.encode()).hexdigest():
            raise AssertionError("full SMT formula changed")
        cuts = saved.get("cuts")
        if not isinstance(cuts, list) or len(cuts) != 9:
            raise ValueError("wrong cut count")
        comps, ages = obs_profile(profile)
        for depth, (cut, branch) in enumerate(zip(cuts, branches)):
            structural = audit_branch(branch["body"], profile, quantum, 8, depth)
            tree, h = native_dp_tree(branch["body"])
            typed = lower(tree)
            if (
                typed.sort != "Bool"
                or cut.get("depth") != depth
                or cut.get("term_sha256") != h
            ):
                raise AssertionError("native typed term mismatch")
            if cut.get("binding_count") != structural["bindings"]:
                raise AssertionError("binding count changed")
            inputs = cut.get("challenges")
            if not isinstance(inputs, list) or len(inputs) != len(MODES):
                raise ValueError("wrong challenge count")
            for mode, challenge in zip(MODES, inputs):
                if challenge.get("mode") != mode:
                    raise AssertionError("mode changed")
                # Bound stored inputs to deterministic, independently recomputable stimuli.
                a, b = deterministic_frames(
                    eng, form, profile, quantum, depth, mode, comps, ages
                )
                if challenge.get("a") != pack_frames(a) or challenge.get(
                    "b"
                ) != pack_frames(b):
                    raise AssertionError("challenge input modified")
                cells += test_challenge(
                    tree, typed, comps, ages, quantum, 8, depth, challenge
                )
                checks += 1
    return {
        "native_cases": len(rows),
        "cuts": len(rows) * 9,
        "challenges": checks,
        "binding_checks": cells,
        "protocol": PROTOCOL,
    }


def main():
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate", action="store_true")
    group.add_argument("--verify", action="store_true")
    p.add_argument("--certificate", required=True)
    p.add_argument("--summary")
    args = p.parse_args()
    path = Path(args.certificate)
    if args.generate:
        # Generation already checks every intermediate value independently;
        # full replay against freshly emitted native SMT occurs in --verify.
        cert = generate_certificate()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(cert, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        )
        summary = {
            "protocol": PROTOCOL,
            "status": "GENERATED, AWAITING SEPARATE REPLAY",
            "native_cases": len(cert["cases"]),
            "cuts": sum(len(x["cuts"]) for x in cert["cases"]),
            "challenges": sum(
                len(y["challenges"]) for x in cert["cases"] for y in x["cuts"]
            ),
        }
    else:
        cert = json.loads(path.read_text())
        summary = verify_certificate(cert)
    summary["certificate_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if args.summary:
        out = Path(args.summary)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print("PASS V61:", summary, flush=True)


if __name__ == "__main__":
    main()
