# Experimental second-order native BMC: endpoint knowledge

The code of the archived native translator is preserved; only the copyright and license comment lines at the top of each file differ from the archive. The optional build applies `tool/nested_native/efotran.patch` to a temporary copy of `efotran.cc` and builds a separately named binary. This is a formula-to-SMT extension, not a replacement of BMC, the native transition relation, or Z3. It builds on the previously extended TIIS translator, not a claim that the historical original supported epistemic nesting.

## Bounded interpretation

For an exact root action cut k, the native root has depth 2k (time-first, action-second); the modal universe contains endpoints of initial prefixes at all depths 0..2k. Atoms depend on component locations. Each named agent's observation is the joint tuple of its assigned component locations. Clock values, absolute time, and action/history sequences are not observable in this fragment. Observers do not see unassigned execution components. Reachability constraints remain symbolic in the native translation.

Let P_j(y) be the existing native encoding of an initial prefix of depth j and O_i(x,y) equality of the endpoint observation tuples. For a path slot q and depth j, the new recursive translation of K_i phi is the conjunction over alternative depths l of

    forall y_l . (P_l(y_l) and O_i(x_j,y_l)) implies T(phi,y_l).

Negation uses ordinary Boolean semantics; the existing Kbar syntax is the existential dual. Every recursive level uses a fresh lexical path slot, and sibling quantifiers may reuse the same slot name because their scopes are disjoint. The outer path is existential (SMT constants). Inner alternative worlds are always drawn from the SAME bounded universe, not merely from the prefix length of their parent world. In particular K_A K_B phi is not K_A(phi) and K_B(phi). Boolean conjunction, disjunction and negation are preserved; source `|` is translated to native `+`.

The experimental nested branch enumerates even alternative depths 0,2,...,2k: `NetTimedModel::timeSucc` explicitly preserves all locations. An odd endpoint projects to the same location tuple as its preceding even prefix, which itself is reachable and in the universe. Under location-only atoms and named endpoint observations, equal location tuples have identical atoms and accessible observation classes. Structural induction over Boolean and epistemic expressions therefore makes the deletion of these duplicate projected worlds exact for this fragment. No reachable location tuple is lost. No claim is made for visible clocks, aligned or local recall, component-indexed historical K, or temporal modalities within the epistemic expression. The legacy non-nested branch is unchanged.

E_G expands into a conjunction of K_i; D_G uses the existing checked synthetic G observer (union of component projections), so at most one distinct non-singleton D group per query. Singleton C is equivalent to K on equivalence relations. Exact multi-agent C is intentionally not accepted by either native adapter; the source DBM/finite quotient handles it. Bounded C1/C2 in the archived CLI is not reinterpreted as exact C.

## Guardrails and evidence

The Python adapter requires exact cut 0..6 for the experimental binary, at most two nested modal levels, formula length <=512 characters, generated NTA text <=20,000 characters, declared atoms, and supported named agent/group syntax. Native C++ itself rejects modal depth >2, native bound >12 when nested, and nested timed/history/age observations and nested C-depth. The adapter does not weaken unsupported expressions; reports UNKNOWN / no combined verdict. Legacy native choice remains default. SAT root witnesses are replayed against the exported NTA and source actions and endpoint truth, when recovered; the quantified alternative valuations are not extracted as independent proof certificates. All tests are finite and use shared discrete source semantics; they are not a full proof of correspondence to Kurkowski-Penczek's original formalism.

## Reproduction

Build separately with `bash tool/build_nta_bridge_native.sh` and `bash tool/build_nested_native.sh`. Run `PYTHONPATH=. TIMESEC_NATIVE_TESTS=1 python3 -m unittest discover -s tests -p test_kp_nested_native.py -v` from `tool`. The source model `examples/kp_nested_native/one_message.json` has a single potentially lost communication. At action cut 2, normal completion is reachable and B knows completion while A need not know it. The nested formula `EF(p1 & K[B](~K[A](p1)))` is SAT, while `EF(p1 & K[A](K[B](p1)))` is UNSAT. Both were checked in all three NTA modes using the experimental native binary.
