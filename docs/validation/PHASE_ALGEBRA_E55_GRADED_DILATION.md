# Phase Algebra E55 — graded dilation semantics

Date: 2026-10-12.

Five dependency-free exact controls separate three operators that the reviewed
proposal identified:

```text
J = diag(I_m,-I_n)
S = sign(D_A)
|D_A| = S D_A
```

The useful statement passes: `J D_A=-D_A J`, so `J` maps `(u,v)` at
`+sigma` to `(u,-v)` at `-sigma`. The grading projectors `(I+J)/2` and
`(I-J)/2` recover the left and right parts of a dilation ray.

The stronger automatic-SVD statement fails. `J` exchanges the two spectral
rays; `(S^2+S)/2` selects the positive supported ray. `|D_A|`, not `J`, removes
the eigenvalue sign. Distinct positive inputs retain the same `S` while their
magnitudes differ, exactly matching the E50 information-loss control.

Finally, `S` is not generally one Spin exponential: for scalar positive `A`,
`S=[[0,1],[1,0]]` has determinant `-1`. A Pin/reflection action or another
typed disconnected component is required. The retained E56 route combines
grading projections with E51 adaptive shifted filters and E48a cluster
projectors; it does not claim that a zero-threshold sign exposes a spectral
tail.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E55-graded-dilation/verify.py
```
