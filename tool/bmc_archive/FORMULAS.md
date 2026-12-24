# Archive enhanced C++ formula examples

Model: `test1.nta`, bound k=2, with explicit `A: 0`, `B: 1`, `G: 0 1` mapping (`views.obs`):

```
EF(p1)                        # original legacy reachability
EF(p1 & K[A](p1))             # A knows p1
EF(p1 & ~K[A](p1))            # A does not know p1
EF(p1 & Kbar[A](p1))          # epistemic possibility
EF(p1 & E[A,B](p1))           # everybody knows
EF(p1 & ~E[A,B](p1))          # not everybody knows
EF(p1 & D[A,B](p1))           # pooled observations
EF(p1 & ~D[A,B](p1))          # no distributed knowledge
EF(p1 & C[A](p1))             # common knowledge of a singleton
EF(p1 & ~C[A](p1))            # its classical negation
```

`EF(p1 & C[A,B](p1))` intentionally fails: multi-agent C requires closure of epistemic accessibility, not a shallow substitution. The results are **bounded** and relative to these specified observer sets. These are automata fixtures, not archived security-protocol benchmarks.

Manual native use (after building):

```
mkdir /tmp/timesec-archive-demo
cp tool/archived_models/smtreach4tis/test1.nta /tmp/timesec-archive-demo/model.nta
printf 'EF(p1 & E[A,B](p1))\nend\n' > /tmp/timesec-archive-demo/query.efo
printf 'A: 0\nB: 1\nG: 0 1\n' > /tmp/timesec-archive-demo/views.obs
cd /tmp/timesec-archive-demo
/path/to/tool/bmc_archive/bin/smtreach4tis-K-archive --only-last --k-agent-map views.obs model query 2
```

## KP finite-term models (current release)

Native extended TIS/TIIS accepts E and D for all nonempty subsets of A,B,I when the declared maps and model support those agents, e.g. `EF(p11 & ~D[A,B,I](p30))`. D requires G to equal the union of the member maps. Multi-agent C uses the separate native C++ finite-relation module via the workbench, not the direct quantified SMT parser. See docs/KP_GROUPS_SEMANTICS_EN.md.
