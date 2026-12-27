# Phase Algebra E87 — full even null-rotation kernel

Date: 2026-10-13.

## Result

The proposed odd `Cl(1,1)` element `1+t(e0+e_inf)` is not a Spin rotor:
reversion fixes the vector, so its rotor norm is `1+2t(e0+e_inf)`, not one.
The same distinction applies to the odd elliptic example. Their products with
the opposite-parameter exponentials are algebraic inverses, not rotor
normalization proofs.

The replacement is the existing E37 construction, now implemented in Rust in
the full 16-coordinate even sector `Cl+(4,1)`:

```text
n_inf = e_plus + e_minus
B(q)  = (q wedge n_inf)/2
R(t)  = 1 + t B(q)
```

The typed constructor requires a nonzero exact null axis, exact orthogonality
`q dot n_inf=0`, a finite parameter, and zero participation by the protected
anchor. It classifies only a nonzero pure bivector after checking its complete
multivector square. Scalar-square cancellation is insufficient. Numerical
elliptic/hyperbolic exponentials also fail fast if binary64 no longer verifies
finite unit rotor norm; the type never silently contains an unnormalized
value.

Exact gates prove `B^2=0`, `reverse(B)=-B`, both rotor normalizations,
grade-one closure under sandwich, preservation of `n_inf`, the protected
anchor and its orthogonal complement, determinant `+1`, and exact
commutation/addition for displacements
sharing `n_inf`. The induced map has nilpotency index three, so it is a null
rotation/parabolic orthogonal transformation, not a linear shear and not a
`det=+1` Householder reflection. The Householder control for `(3,4)` has bridge
`(-2,4)`, squared norm `20`, and determinant `-1`.

The full even sector is required: products of disjoint bivectors create
grade-four terms. A kill-control with zero scalar part but nonzero grade-four
square prevents false parabolic classification.

## Boundary

This is a shadow algebra kernel. It does not prove that a null rotation can
collapse a general column, derive its parameter from listening, bind an
executed generator to `FrameBinding` and bilateral support, or improve SVD.
`active_support` and the production solver are deliberately unchanged. Those
claims require a reachability theorem and an immutable execution receipt.

## Reproduce

```sh
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --locked --test cl11 --test cl41 --test active_support
cargo test --locked
```
