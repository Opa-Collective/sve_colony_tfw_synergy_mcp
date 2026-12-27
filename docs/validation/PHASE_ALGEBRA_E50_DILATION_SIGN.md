# Phase Algebra E50 — implicit dilation information boundary

Date: 2026-10-12.

## Result

The useful part of the supplied proposal is now executable. Candidate v0.5.0
stores only a finite real `m x n` matrix and applies

```text
D_A(x,y) = (A y, A^T x),
(D_A - tau 1)z = D_A z - tau z,
J(x,y) = (x,-y).
```

It allocates neither the `(m+n)^2` self-adjoint dilation nor `A^T A`/`A A^T`.
Seven Rust gates cover empty/tall/wide action, exact `+sigma/-sigma` rays, grading
anticommutation, the scalar-unit shift, and a typed left-null witness. The full
locked crate passes 37 executable tests; one optional local-data test is
ignored.

## Exact information boundary

For `A=U_r Sigma V_r^T`, with zero mapped to zero,

```text
S = sign(D_A) = [[0, U_r V_r^T], [V_r U_r^T, 0]].
```

Thus `S` retains the partial polar factor but erases every nonzero singular
value. Distinct diagonal, rotated and rescaled positive-definite `2x2` matrices
have the same block-swap `S`, despite different singular scales or frames. One
zero-threshold sign therefore cannot determine the SVD.

Rectangular and rank-deficient dilations have a kernel. On it,
`(I+S)/2` has eigenvalue `1/2` and is not a projector. The correct support-aware
projectors are

```text
E+ = (S^2 + S)/2,
E- = (S^2 - S)/2,
E0 = I - S^2.
```

The exact Python gate also keeps two semantic boundaries: a null ray needs the
declared mixed metric rather than the Euclidean dilation metric, and private
bridges do not collapse a dense bipartite action into one physical matching.
It passes 5/5 controls.

## Promoted route

E51 uses the implicit dilation as the carrier, the unit only for spectral
shifts, and a certified adaptive family of phase filters to split occupied
bands. E48a stores each resolved bilateral cluster projector. Repeated clusters
remain projectors; only unresolved small compressions may be materialized at
the terminal boundary.

An injective multiscale Cayley phase is retained as a competing implementation:
it preserves spectral magnitude that `sign` destroys, but still pays for phase
resolution and basis extraction. Every filter, orthogonalization and terminal
solve must enter the work receipt. No speed or complete-SVD claim is made yet.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E50-dilation-sign-information/verify.py
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
```
