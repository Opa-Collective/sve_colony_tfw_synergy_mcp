# Phase Algebra E61 — null, cluster and scale typing

Date: 2026-10-13.

Four exact rational controls correct two boundary errors in the supplied
implementation brief.

For nonnegative singular values,

```text
r = (sigma_1-sigma_2)/(sigma_1+sigma_2)
```

is exactly zero when `sigma_1=sigma_2>0`; only `(0,0)` has a zero denominator.
The first state is a positive cluster, while the second is a typed structural
null with no affine gap coordinate. Equal pair radii mean something different
again: `(rho+ + rho-, |rho+ - rho-|)=(2 rho,0)`, one positive mode plus one
kernel mode.

With `e0^2=+1` and `e_inf^2=-1`, the mixed bivector `B=e0 e_inf` has `B^2=+1`
and generates the hyperbolic scale flow. The vector `e_inf` alone retains
square `-1`. This preserves the Article-IV mixed-signature idea while rejecting
an elliptic/hyperbolic type collapse.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E61-null-cluster-scale-typing/verify.py
```
