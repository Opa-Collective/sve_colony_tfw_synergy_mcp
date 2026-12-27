# Phase Algebra E65 — grade-resurrection boundary

Date: 2026-10-13.

Nine exact controls separate central sign, Clifford grade and spectral
magnitude. Grade involution fixes scalars and bivectors while negating vectors
and trivectors. It exchanges the two representatives of a pure odd sign fiber;
it does not select which representative preceded the quotient.

For an odd self-adjoint carrier, `alpha(X)=JXJ` gives

```text
alpha(H)=-H,  alpha(|H|)=|H|,  alpha(S)=-S,
H=S|H|,       S^2=P_support.
```

This is useful native structure only while oriented `H` or equivalent parity
information remains. `H` and `-H` have the same `(|H|,J)` and opposite signs,
so no function of magnitude and grading alone can reconstruct both. Calling
the receipt native changes its representation, not its information content.

The Rust candidate also implements the minimal `Cl(1,1)` product with typed
`Absolute::E0/EInf`, the exact null pair, grade involution and reversion.
Scalar-square elements are classified into algebraic elliptic, hyperbolic and
parabolic exponentials; this classification does not make an odd element a
Spin generator. Only the even `e0 e_inf` exponential is exposed as a normalized
hyperbolic rotor and reciprocally scales the null rays. E87 supplies the
separate genuine even parabolic rotor in `Cl+(4,1)`. Neither module is yet
algebraic unitization or solver integration.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E65-grade-resurrection-boundary/verify.py
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --locked --test cl11
```
