import Init

/-!
TIS-K V61: a small intrinsically typed language for the observation/DP fragment.
This module defines a mathematical interpreter and proves elementary facts
about binding and guarded event ages.  It does NOT verify Python's parser,
C++ emission, or SMT-LIB's complete interpretation of arithmetic.  The
`floorOf` operation is intentionally a parameter: compatibility with SMT-LIB
`to_int` is a separate refinement obligation.
-/

namespace TISK.V61

inductive Sort where
  | bool
  | integer
  | real
  deriving DecidableEq, Repr

def Denote : Sort → Type
  | .bool => Bool
  | .integer => Int
  | .real => Rat

inductive Var : List Sort → Sort → Type where
  | here : Var (s :: Γ) s
  | there : Var Γ s → Var (t :: Γ) s

inductive Env : List Sort → Type where
  | nil : Env []
  | cons : Denote s → Env Γ → Env (s :: Γ)

def lookup : Env Γ → Var Γ s → Denote s
  | .cons v _, .here => v
  | .cons _ tail, .there idx => lookup tail idx

/-- A term has a sort by construction; a `let` binding has lexical scope. -/
inductive Term (Γ : List Sort) : Sort → Type where
  | bconst : Bool → Term Γ .bool
  | iconst : Int → Term Γ .integer
  | rconst : Rat → Term Γ .real
  | variable : Var Γ s → Term Γ s
  | bnot : Term Γ .bool → Term Γ .bool
  | band : Term Γ .bool → Term Γ .bool → Term Γ .bool
  | bor : Term Γ .bool → Term Γ .bool → Term Γ .bool
  | bimp : Term Γ .bool → Term Γ .bool → Term Γ .bool
  | beq : Term Γ .bool → Term Γ .bool → Term Γ .bool
  | ieq : Term Γ .integer → Term Γ .integer → Term Γ .bool
  | req : Term Γ .real → Term Γ .real → Term Γ .bool
  | intToReal : Term Γ .integer → Term Γ .real
  | rdiv : Term Γ .real → Term Γ .real → Term Γ .real
  | toInt : Term Γ .real → Term Γ .integer
  | letBool : Term Γ .bool → Term (.bool :: Γ) .bool → Term Γ .bool

/-- Exact rational arithmetic; the meaning of `toInt` is supplied externally. -/
def eval (floorOf : Rat → Int) {Γ : List Sort} {s : Sort}
    (term : Term Γ s) (ρ : Env Γ) : Denote s :=
  match term with
  | .bconst v => v
  | .iconst v => v
  | .rconst v => v
  | .variable idx => lookup ρ idx
  | .bnot x => !(eval floorOf x ρ)
  | .band x y => (eval floorOf x ρ) && (eval floorOf y ρ)
  | .bor x y => (eval floorOf x ρ) || (eval floorOf y ρ)
  | .bimp x y => (!(eval floorOf x ρ)) || (eval floorOf y ρ)
  | .beq x y => decide (eval floorOf x ρ = eval floorOf y ρ)
  | .ieq x y => decide (eval floorOf x ρ = eval floorOf y ρ)
  | .req x y => decide (eval floorOf x ρ = eval floorOf y ρ)
  | .intToReal x => (eval floorOf x ρ : Rat)
  | .rdiv x y => (eval floorOf x ρ) / (eval floorOf y ρ)
  | .toInt x => floorOf (eval floorOf x ρ)
  | .letBool x body => eval floorOf body (.cons (eval floorOf x ρ) ρ)

/-- A scoped Boolean `let` evaluates its initializer before its body. -/
theorem eval_letBool (floorOf : Rat → Int) (ρ : Env Γ)
    (rhs : Term Γ .bool) (body : Term (.bool :: Γ) .bool) :
    eval floorOf (.letBool rhs body) ρ =
      eval floorOf body (.cons (eval floorOf rhs ρ) ρ) := by
  rfl

/-- Evaluation of the most recently bound variable is its bound value. -/
theorem eval_bound_here (floorOf : Rat → Int) (ρ : Env Γ) (v : Bool) :
    eval floorOf (Term.variable (Var.here : Var (.bool :: Γ) .bool))
      (.cons v ρ) = v := by
  rfl

/-- Conditional visibility of an event's age: an absent event hides the clock. -/
def guardedAgeEq (leftFlag rightFlag : Term Γ .integer)
    (leftAge rightAge : Term Γ .real) : Term Γ .bool :=
  .bimp
    (.band (.ieq leftFlag (.iconst 1)) (.ieq rightFlag (.iconst 1)))
    (.req leftAge rightAge)

/-- The age is compared only when both event flags equal one. -/
theorem eval_guardedAgeEq (floorOf : Rat → Int) (ρ : Env Γ)
    (fl fr : Term Γ .integer) (al ar : Term Γ .real) :
    eval floorOf (guardedAgeEq fl fr al ar) ρ =
      (!(decide (eval floorOf fl ρ = (1 : Int)) &&
          decide (eval floorOf fr ρ = (1 : Int)))) ||
        decide (eval floorOf al ρ = eval floorOf ar ρ) := by
  rfl

#print axioms TISK.V61.eval_letBool
#print axioms TISK.V61.eval_bound_here
#print axioms TISK.V61.eval_guardedAgeEq
end TISK.V61
