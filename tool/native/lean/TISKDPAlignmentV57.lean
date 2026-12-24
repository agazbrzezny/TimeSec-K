import Init

/-!
V57 -- inductive abstraction of the recurrence emitted in C++.

This is NOT a proof that the C++ program emits the exact recurrence, nor
that local observations of the source NTA have the intended semantics.
The former is checked independently by tools/audit_v57_dp_emission.py.
Completeness (equal histories => reachable DP state) is still OPEN.
-/
namespace TISK.V57
universe u
variable {α : Type u} [DecidableEq α]

/-- Compressed history of states 0..n, in chronological order. -/
def hist (a : Nat → α) : Nat → List α
  | 0 => [a 0]
  | n + 1 =>
    if a (n + 1) = a n then hist a n
    else hist a n ++ [a (n + 1)]

/-- Logical transitions corresponding to the three C++ DP cases. -/
inductive Align (a b : Nat → α) : Nat → Nat → Prop where
  | start : a 0 = b 0 → Align a b 0 0
  | skipLeft {i j : Nat} : Align a b i j → a (i+1) = a i → Align a b (i+1) j
  | skipRight {i j : Nat} : Align a b i j → b (j+1) = b j → Align a b i (j+1)
  | advance {i j : Nat} : Align a b i j →
      a (i+1) ≠ a i → b (j+1) ≠ b j → a (i+1) = b (j+1) →
      Align a b (i+1) (j+1)

/-- SOUND direction: every DP alignment matches compressed local histories. -/
theorem align_sound (a b : Nat → α) {i j : Nat} (h : Align a b i j) :
    hist a i = hist b j := by
  induction h with
  | start eq0 =>
      simpa [hist] using congrArg (fun x => [x]) eq0
  | skipLeft prev same ih =>
      simpa [hist, same] using ih
  | skipRight prev same ih =>
      simpa [hist, same] using ih
  | advance prev changeL changeR eqnow ih =>
      -- No explicit mention of the outer i/j binders: the branch carries
      -- its own implicit indices. Unfold the two endpoint histories,
      -- eliminate the false tests, and apply the induction hypothesis.
      simp only [hist, if_neg changeL, if_neg changeR]
      rw [ih, eqnow]

#print axioms TISK.V57.align_sound
end TISK.V57
