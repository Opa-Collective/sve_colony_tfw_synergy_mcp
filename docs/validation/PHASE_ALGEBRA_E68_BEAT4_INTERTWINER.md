# E68 — exact Beat-4 null-chart intertwiner

E68 resolves the ambiguity left by E66 without relabelling a coordinate change
as dynamics. For

```text
J = diag(1,-1),  L = [[0,1],[1,0]],
R = [[1,1],[1,-1]],
```

the Article-IV sum/difference readout satisfies `R^T (L/2) R = J` and
`det(R)=-2`. It is an exact transition from orthogonal Minkowski coordinates
to product/null coordinates. It is not a same-coordinate `SO(1,1)` action.

The exact rational, orientation-preserving chart is

```text
N = [[1,-1],[1/2,1/2]],  det(N)=1,  N^T L N=J.
```

A genuine hyperbolic rotor remains a separate operation. For positive `t`,
`B(t)` preserves `J`, has determinant one, and satisfies
`N B(t)=diag(t^-1,t) N`. The executable `t=2` control verifies this with
rational arithmetic. The readout alone corresponds only to the identity boost;
terminal `abs` still erases orientation.

Candidate v0.9.2 integrates only this proved boundary. Its pair kernels return
a typed signed `Beat4Readout`; an explicit rapidity can drive the real
`HyperbolicRotor::sandwich` and yields separate determinant-one and orientation
receipts. The solver does not yet derive that rapidity, and its terminal `abs`
is unchanged. Three Rust controls cover positive/negative orientation,
`diag(+2,-2)` and a nonidentity `ln(2)` boost without changing numerical SVD
output.

The main SVD path also emits a `Beat4DecisionReceipt` for each selected shift.
It binds the signed null-chart readout, selected branch, pair plane and exact
tuning-layer index into `SquareTrace`. Validation rejects missing, reordered or
plane-mismatched frame references; the trace digest includes every field. This
is frame carry, not a claim that a chart readout is itself a boost.

Reproduce:

```sh
python3 projects/phase_algebra_engine/experiments/E68-beat4-null-chart-intertwiner/verify.py
```

Result: 7/7 exact controls pass.

```sh
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --release --locked --test beat4
cargo test --release --locked --test trace
```

Result: 3/3 Rust shadow-integration controls pass.
