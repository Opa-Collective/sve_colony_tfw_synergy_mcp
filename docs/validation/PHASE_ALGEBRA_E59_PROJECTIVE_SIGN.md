# Phase Algebra E59 — projective cycle and sign boundary

Date: 2026-10-12.

Seven exact controls retain a real structural result from TS-v9. The maps

```text
T[p:q]=[p-q:p+q]
S[p:q]=[-p:q]
```

satisfy `T^4=S^2=1` and `STS=T^-1` projectively. They generate a `D4` action
on the four distinct rays `infinity,+1,0,-1`; the harmonic cross-ratio is `-1`
in the appropriate ordering and is preserved when the same projective map is
applied to all four points.

The controls reject the claimed identifications. One orbit does not make its
points equal. Absolute value forgets the sign of every nonzero input, not only
zero. A repeated positive singular value is not the fixed point of
`lambda -> -lambda`; multiplicity and kernel are different typed states.

For `S=sign(D_A)` with zero support, the correct projectors are

```text
P+ = (S^2+S)/2
P- = (S^2-S)/2
P0 = I-S^2.
```

The naive `(I+/-S)/2` places one half on the kernel. Moreover the three values
of `S` discard all nonzero magnitudes and cannot reconstruct a complete SVD.

E60 tested the proposed continuation and E62 closed its strong form: a
continuous plane-rotor component has no nontrivial composition-preserving map
to finite `D4`. The chart remains an optional tag only for independently proved
discrete parity/permutation classes. No numerical action, ordered trace or
physical ledger is replaced by the chart.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E59-projective-sign-boundary/verify.py
```
