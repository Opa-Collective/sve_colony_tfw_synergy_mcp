# Phase Algebra E57 — spectral gap passport

Date: 2026-10-12.

Seven exact controls retain the useful bounded coordinate

```text
r_ij = (sigma_i-sigma_j)/(sigma_i+sigma_j)
```

while rejecting the stronger TS-v8 interpretation. It is invariant under one
common positive scale but not under PGL(2), and hence is not a cross-ratio.
For positive values its stable log relation is

```text
atanh(r_ij) = (log(sigma_i)-log(sigma_j))/2.
```

Thus `r_ij` is the bounded velocity-like parameter; `atanh(r_ij)` is the
rapidity. Exact equality yields zero, a single structural zero yields `+/-1`,
and `0/0` has no affine coordinate and remains a typed null cluster.

For `n` labelled positive singular values modulo common scale, `n-1`
reference gaps recover the scale class. The proposed `n-3` count would require
quotienting by the full projective group, which is not an invariance of the SVD
spectrum.

The exact collision control also shows that Frobenius energy plus all spectral
gaps cannot certify reversible carry: different frames share both. E38/E47
frame, workspace and parity receipts remain required. An input estimate may
produce an interval passport, but cannot certify exact multiplicity. E58 keeps
the useful route: outward log-gap intervals attached to E51 filtered bands and
E48a bilateral cluster projectors.

A terminating exact BCH control separately rejects "one action iff the
generators commute": noncommuting Heisenberg generators satisfy
`exp(X)exp(Y)=exp(X+Y+[X,Y]/2)`. Commutativity removes correction terms, but is
not itself a computational pass-count theorem.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E57-spectral-gap-passport/verify.py
```
