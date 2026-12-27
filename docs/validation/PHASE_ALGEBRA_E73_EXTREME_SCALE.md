# E73 — extreme-scale representation boundary

E73 proves why extreme range must be represented before dense binary64
materialization. The exact seam stores each nonzero component as signed
normalized mantissa plus an unbounded binary exponent. Ratios and logarithmic
gaps use mantissa ratios and exponent differences, so neither source magnitude
has to exist as `f64`.

The pair `2^2000,2^-2000` has no common power-of-two shift that makes both
values finite and nonzero in binary64. One global scale is therefore
insufficient. Terminal projection is typed as `FINITE`, `OVERFLOW` or
`UNDERFLOW`; it is not allowed inside phase/log decisions.

Two further kill-controls matter:

- exact `1` and `1+2^-54` collide after conversion to `f64`, so no later
  BigFloat conversion can reconstruct which input existed;
- a `2^-60` logarithmic gap remains visible in mantissa/exponent form even
  when both carrier magnitudes overflow binary64.

The rational implementation is an oracle, not a production cost claim. A
bounded carrier still needs outward rounding intervals and cancellation rules.

Reproduce:

```sh
python3 projects/phase_algebra_engine/experiments/E73-extreme-scale-boundary/verify.py
```

Result: 5/5 exact controls pass.
