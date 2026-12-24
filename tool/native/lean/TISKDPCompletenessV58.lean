import TISKDPAlignmentV57

/-!
TIS-K V58: completeness of the abstract, finite stutter-alignment relation.

Scope: arbitrary functions Nat -> alpha, finite indices i,j, decidable equality
of local observations. The result is purely about the inductively defined
Align relation in V57. It is NOT a theorem about the native C++ generator,
SMT-LIB declarations, NTA executions, or unbounded epistemic model checking.

This module is a candidate until the actual Lean 4 kernel reports success
and #print axioms is checked. No proof holes are intentionally used.
-/

namespace TISK.V58

open TISK.V57
universe u
variable {α : Type u} [DecidableEq α]

private theorem hist_ne_nil (a : Nat → α) (n : Nat) :
    hist a n ≠ [] := by
  induction n with
  | zero => simp [hist]
  | succ n ih =>
      simp only [hist]
      split
      · exact ih
      · simp

/-- A nonempty history cannot grow by one element and become a singleton. -/
private theorem appended_not_singleton (xs : List α) (x y : α)
    (hne : xs ≠ []) : xs ++ [x] ≠ [y] := by
  intro h
  cases xs with
  | nil => exact hne rfl
  | cons z zs =>
      have ht : zs ++ [x] = ([] : List α) := by
        have h' := congrArg List.tail h
        simpa using h'
      cases zs with
      | nil => cases ht
      | cons z' zs' => cases ht

/-- Cancelling the final visible event on two nonempty histories. -/
private theorem append_one_inj (xs ys : List α) (x y : α)
    (h : xs ++ [x] = ys ++ [y]) : xs = ys ∧ x = y := by
  have hrev : x :: xs.reverse = y :: ys.reverse := by
    have hr := congrArg List.reverse h
    simpa [List.reverse_append] using hr
  have htail : xs.reverse = ys.reverse := by
    have ht := congrArg List.tail hrev
    simpa using ht
  have hhead : x = y := by
    have hh := congrArg List.head? hrev
    simpa using hh
  constructor
  · have hh := congrArg List.reverse htail
    simpa using hh
  · exact hhead

/-- COMPLETENESS: two equal compressed local histories have a DP alignment.
The proof uses induction on the first prefix length, and then on the second.
If a last step is invisible, skip it; otherwise cancel both last visible
observations and advance together. -/
theorem align_complete (a b : Nat → α) :
    ∀ i j, hist a i = hist b j → Align a b i j := by
  intro i
  induction i with
  | zero =>
      intro j
      induction j with
      | zero =>
          intro h
          apply Align.start
          simpa [hist] using h
      | succ j ihj =>
          intro h
          by_cases sameR : b (j + 1) = b j
          · exact Align.skipRight (ihj (by simpa [hist, sameR] using h)) sameR
          · have hshort : hist b j ++ [b (j + 1)] = [a 0] := by
              simpa [hist, sameR] using h.symm
            exact False.elim ((appended_not_singleton (hist b j) (b (j + 1))
              (a 0) (hist_ne_nil b j)) hshort)
  | succ i ihi =>
      intro j
      induction j with
      | zero =>
          intro h
          by_cases sameL : a (i + 1) = a i
          · exact Align.skipLeft (ihi 0 (by simpa [hist, sameL] using h)) sameL
          · have hshort : hist a i ++ [a (i + 1)] = [b 0] := by
              simpa [hist, sameL] using h
            exact False.elim ((appended_not_singleton (hist a i) (a (i + 1))
              (b 0) (hist_ne_nil a i)) hshort)
      | succ j ihj =>
          intro h
          by_cases sameL : a (i + 1) = a i
          · exact Align.skipLeft (ihi (j + 1)
              (by simpa [hist, sameL] using h)) sameL
          · by_cases sameR : b (j + 1) = b j
            · exact Align.skipRight (ihj
                (by simpa [hist, sameR] using h)) sameR
            · have happ : hist a i ++ [a (i + 1)] =
                  hist b j ++ [b (j + 1)] := by
                simpa [hist, sameL, sameR] using h
              obtain ⟨hprev, hnow⟩ :=
                append_one_inj (hist a i) (hist b j) (a (i + 1)) (b (j + 1)) happ
              exact Align.advance (ihi j hprev) sameL sameR hnow

/-- Full abstract correspondence of DP alignment and compressed histories. -/
theorem align_iff_history_eq (a b : Nat → α) (i j : Nat) :
    Align a b i j ↔ hist a i = hist b j := by
  constructor
  · intro h
    exact align_sound a b h
  · intro h
    exact align_complete a b i j h

#print axioms TISK.V58.align_complete
#print axioms TISK.V58.align_iff_history_eq
end TISK.V58
