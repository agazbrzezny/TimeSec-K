"""Cross-language grammar tests: structured client trees against actual DBM parser."""

import json, random, subprocess, unittest
from pathlib import Path
from kp_epistemic_partitions import parse

ROOT = Path(__file__).resolve().parents[1]


def expected(n):
    k = n["kind"]
    if k == "atom":
        return ("atom", int(n["value"][1:]))
    if k == "not":
        return ("not", expected(n["child"]))
    if k in ("and", "or"):
        return (k, expected(n["left"]), expected(n["right"]))
    if k == "modal":
        return (
            "modal",
            n["op"],
            tuple(a for a in ("A", "B", "I") if a in n["group"]),
            expected(n["child"]),
        )
    raise AssertionError(k)


class CrossParser(unittest.TestCase):
    def test_seeded_structural_roundtrips(self):
        r = random.Random(20261206)

        def tree(d):
            k = r.choice(["atom", "not", "and", "or", "modal"]) if d else "atom"
            if k == "atom":
                return {"kind": k, "value": r.choice(["p54", "p76", "p146"])}
            if k == "not":
                return {"kind": k, "child": tree(d - 1)}
            if k in ("and", "or"):
                return {"kind": k, "left": tree(d - 1), "right": tree(d - 1)}
            op = r.choice("KEDC")
            return {
                "kind": k,
                "op": op,
                "group": r.sample(["A", "B", "I"], 1 if op == "K" else r.randint(1, 3)),
                "child": tree(d - 1),
            }

        trees = [tree(5) for _ in range(500)]
        code = "const b=require('./web/formula_builder.js');const c=b.catalog(['p54','p76','p146'].map(atom=>({atom,description:atom})),['A','B','I']);const t=JSON.parse(require('fs').readFileSync(0,'utf8'));console.log(JSON.stringify(t.map(n=>b.compile(n,c))));"
        raw = subprocess.check_output(
            ["node", "-e", code], input=json.dumps(trees), text=True, cwd=ROOT
        )
        fs = json.loads(raw)
        self.assertEqual(len(fs), 500)
        for n, f in zip(trees, fs):
            self.assertEqual(parse(f), expected(n), f)

    def test_patterns_actual_parser(self):
        code = "const b=require('./web/formula_builder.js');const c=b.catalog(['p54','p76'].map(atom=>({atom,description:atom})),['A','B','I']);console.log(JSON.stringify(['reach','ignorance','everyone','distributed','nested','nested_ignorance','factivity'].map(id=>{const t=b.pattern(id,{property:'p76',condition:'p54',group:['B','A'],observer:['A'],other:['B']});return [t,b.compile(t,c)]})));"
        pairs = json.loads(
            subprocess.check_output(["node", "-e", code], text=True, cwd=ROOT)
        )
        self.assertEqual(len(pairs), 7)
        for n, f in pairs:
            self.assertEqual(parse(f), expected(n))


if __name__ == "__main__":
    unittest.main()
