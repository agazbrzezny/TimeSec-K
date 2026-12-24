# Epistemic operators and verification modes

## Guided demo and symbolic verification

The guided demo uses the Python DBM verifier on worlds reached in the
compiled model. The same observation semantics is used in the active DBM
workflow. Each world retains discrete state. Two worlds are alternatives for
an agent if that agent has the same declared local observation in both. The
agent observes derivable terms plus the local records selected in the model.
The clocks themselves are hidden.

For a nonempty group G, E uses the union of individual relations, D their
intersection and C the reflexive transitive closure of their union. The DBM
mode supports nested K, E, D and C in the Boolean state formula inside EF.
The guided runs use all reachable worlds as both roots and alternatives. In
exact-cut mode, only roots at cut k qualify, with alternatives at cuts 0 to k.

In the guided shape model the global query
`EF(E[A,B](p76) & ~C[A,B](p76))` returns SAT. The inner formula holds at
162 roots. In the displayed chain, A cannot distinguish world 601 from
307. In 307, B cannot distinguish it from 25, where p76 is false.
These are worlds from real model exploration. The educational atlas below
is a separate feature. See [scope.md](scope.md) for the observation model
and [native-points.md](native-points.md) for the scope of native comparisons.

## Native SMT mode for the SP2SP example

In this example, the native TIS or TIIS bounded translator processes the supplied SP2SP LF9 model at bound k=8 and calls Z3. Individual knowledge uses native `K[A]`/`K[B]` modalities with an explicit observation map. In this configuration the native indistinguishability relation compares the **declared endpoint local observations of bounded prefixes**; it does not automatically compare complete observation histories or implement asynchronous perfect recall.

For group G (A, B, or {A,B}), the implemented fragment is:

- `K_a phi`: native observer a.
- `not K_a phi`: classical negation, `~K[a](phi)` in the translator formula.
- `Kbar_a phi`: the epistemic possibility modality, `not K_a(not phi)`. It is **not the same** as `not K_a phi`.
- `E_G phi`: expand to conjunction of individual `K_a phi` on the **same root protocol execution**; its negation expands to disjunction of `not K_a phi`.
- `D_G phi`: compile to `K[G] phi` using a fresh synthetic observer with the **union of declared local monitoring indices and local age observables** for members of G; observational equivalence then intersects the individual equivalence classes. Its negation is `not K[G] phi`.
- `C_{a} phi`: singleton case equals `K_a phi` when the individual indistinguishability relation is an equivalence; its negation equals `not K_a phi`.

**Unavailable in the main native checker:** `C_{A,B} phi` and `not C_{A,B} phi`. These require reflexive transitive closure of unioned agent-indistinguishability relations. The interface disables them for a two-agent group and the backend refuses the query. Also unavailable: unrestricted nesting of group modalities over the native symbolic protocol. The guided DBM example above uses a different engine.

In this native mode the scope depends on the bound, formula, model, observation profile and any selected time grid. `UNKNOWN` is inconclusive. An existential SAT root execution need not be an attack, absent a verified attack property.

## Separate educational example with four S5 worlds

The collapsed educational atlas uses four illustrative, predefined worlds in a finite S5 model M=(W,{R_a},V). The worlds are **not SMT witnesses** or a space constructed from the SP2SP translator. For world w and group G:

- K_a phi: all v with w R_a v satisfy phi.
- E_G phi: all v in the union of individual successor sets satisfy phi.
- D_G phi: all v in the intersection of those sets satisfy phi.
- C_G phi: all v reachable through zero or more steps in the union of agent relations satisfy phi.
- Negations are classical Boolean negations of the corresponding modal statements.

The finite evaluator supports nested Boolean/modal formula expressions such as `C(E(accepted))` and `!K_A(accepted) & D(accepted)` and can show a BFS counterexample path. **These capabilities belong to the separate educational finite S5 evaluator, not the native timed protocol engine.**

## Evidence and limits

The new Python compiler/observer-map extension is tested against the actual native C++ translator and Z3 for selected timed SP2SP bounded queries. This constitutes regression evidence, not a proof of soundness or completeness for every profile, model, or quantisation. Original V61 Lean/certificate material must not be described as a complete independently replayed proof of C++->SMT correctness.
