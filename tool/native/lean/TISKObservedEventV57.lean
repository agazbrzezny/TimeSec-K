import Init

/-!
A single one-shot local event's observation; Nat ages are already
normalized age-bin indices. This lemma is conditional on the event monitor
being included in the observed local-state projection.
-/
namespace TISK.V57
structure OneShotSnapshot where
  localState : Nat
  seen : Bool
  ageBin : Nat
  deriving DecidableEq

def visible (s : OneShotSnapshot) : Nat × Option Nat :=
  (s.localState, if s.seen then some s.ageBin else none)

def guardedEq (s t : OneShotSnapshot) : Prop :=
  s.localState = t.localState ∧ s.seen = t.seen ∧
  (s.seen = true ∧ t.seen = true → s.ageBin = t.ageBin)

/-- Native one-shot guard is ordinary equality of a projected observation. -/
theorem guarded_eq_iff_visible (s t : OneShotSnapshot) :
    guardedEq s t ↔ visible s = visible t := by
  cases s with
  | mk sc ss sa =>
    cases t with
    | mk tc ts ta =>
      cases ss <;> cases ts <;> simp [guardedEq, visible]

#print axioms TISK.V57.guarded_eq_iff_visible
end TISK.V57
