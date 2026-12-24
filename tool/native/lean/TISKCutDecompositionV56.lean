import Init

/-!
TIS-K V56: an abstract SAT-preservation theorem for finite depth cuts.

These are pure first-order logical facts. They do NOT establish that the
C++ emitter, the V47 text extractor, or Z3 correctly models timed automata.
In particular, this is NOT a correctness theorem for nested knowledge,
negated knowledge, or arbitrary ECTLK.
-/
namespace TISK.V56

universe u v

/-- There may be a different existential witness type at each cut. -/
theorem sat_cut_iff
    {n : Nat} {α : Type u}
    (Main : α → Prop)
    (Alt : Fin n → Type v)
    (Branch : (i : Fin n) → α → Alt i → Prop) :
    (∃ x : α, Main x ∧ ∃ i : Fin n, ∃ y : Alt i, Branch i x y) ↔
    (∃ i : Fin n, ∃ x : α, ∃ y : Alt i, Main x ∧ Branch i x y) :=
  Iff.intro
    (fun ⟨x, hm, i, y, hb⟩ => ⟨i, x, y, hm, hb⟩)
    (fun ⟨i, x, y, hm, hb⟩ => ⟨x, hm, i, y, hb⟩)

/-- UNSAT requires every individual cut to be impossible. -/
theorem unsat_cut_iff
    {n : Nat} {α : Type u}
    (Main : α → Prop)
    (Alt : Fin n → Type v)
    (Branch : (i : Fin n) → α → Alt i → Prop) :
    (¬ ∃ x : α, Main x ∧ ∃ i : Fin n, ∃ y : Alt i, Branch i x y) ↔
    (∀ i : Fin n, ¬ ∃ x : α, ∃ y : Alt i, Main x ∧ Branch i x y) :=
  Iff.intro
    (fun h i ⟨x, y, hm, hb⟩ => h ⟨x, hm, i, y, hb⟩)
    (fun h ⟨x, hm, i, y, hb⟩ => h i ⟨x, y, hm, hb⟩)

end TISK.V56
