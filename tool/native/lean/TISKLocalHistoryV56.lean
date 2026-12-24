import Init

/-!
TIS-K V56: elementary properties of a finite, stutter-reduced
observation sequence. Not a proof of the native SMT dynamic program.
-/
namespace TISK.V56

universe u

/-- Discard observations identical to the last emitted observation. -/
def squashTail {α : Type u} [DecidableEq α] (last : α) : List α → List α
  | [] => []
  | x :: xs => if x = last then squashTail last xs else x :: squashTail x xs

/-- Retain the first observation and remove consecutive duplicates. -/
def compress {α : Type u} [DecidableEq α] : List α → List α
  | [] => []
  | x :: xs => x :: squashTail x xs

def LocalRecallEq {α : Type u} [DecidableEq α] (a b : List α) : Prop :=
  compress a = compress b

theorem recall_refl {α : Type u} [DecidableEq α] (a : List α) :
    LocalRecallEq a a := rfl

theorem recall_symm {α : Type u} [DecidableEq α] {a b : List α}
    (h : LocalRecallEq a b) : LocalRecallEq b a := h.symm

theorem recall_trans {α : Type u} [DecidableEq α] {a b c : List α}
    (hab : LocalRecallEq a b) (hbc : LocalRecallEq b c) :
    LocalRecallEq a c := hab.trans hbc

/-- An extra repeated initial observation cannot change local recall. -/
theorem repeat_head_invisible {α : Type u} [DecidableEq α]
    (x : α) (xs : List α) :
    LocalRecallEq (x :: x :: xs) (x :: xs) := by
  simp [LocalRecallEq, compress, squashTail]

end TISK.V56
