import Std
set_option autoImplicit false
namespace Research

def presence (n : Nat) : Int := if n = 0 then 0 else 1

theorem presence_delta_cases (oldCount newCount : Nat) :
    presence newCount - presence oldCount =
      (if oldCount = 0 ∧ newCount ≠ 0 then 1
       else if oldCount ≠ 0 ∧ newCount = 0 then -1 else 0) := by
  by_cases ho : oldCount = 0 <;> by_cases hn : newCount = 0 <;>
    simp [presence, ho, hn]

theorem same_local_delta_different_df :
    (Int.ofNat 1 - Int.ofNat 2 = Int.ofNat 0 - Int.ofNat 1) ∧
    (presence 1 - presence 2 ≠ presence 0 - presence 1) := by
  decide

#print axioms presence_delta_cases
#print axioms same_local_delta_different_df
end Research
