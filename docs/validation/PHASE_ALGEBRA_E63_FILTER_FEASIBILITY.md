# Phase Algebra E63 — shifted-filter feasibility boundary

Date: 2026-10-13.

Seven exact controls establish that a polynomial of `D_A-tau I` can be applied
using only `Ay`, `A^T x`, scaling and addition. The receipt counts every
dilation application and both rectangular matvecs. Grading mirrors the
negative filter, and repeated modes remain one projector-valued block.

This is not yet certified separation. The demonstrated polynomial uses exact
spectral nodes and fails on an unseen spectrum. One Krylov probe can also miss
an invariant complement on which another operator has different singular
values. A Ritz residual encloses an observed eigenvalue but does not prove that
a proposed gap is empty. Finally, one apparent global filter call can contain
nine dilation applications, so its cost is not comparable to one Jacobi sweep
or one disjoint rotor layer.

E64 retains the honest route: block observation with reorthogonalization,
independent outward exclusion or eigenvalue-count evidence, grade-projected
bilateral bases, typed structural-null witnesses, and normalized work receipts.
Beat 2 remains deliberately skipped until that shadow route passes the full
hard corpus; inserting oracle intervals into a public certificate would be a
false proof.

That corpus is not currently shared code: E41 keeps several matrix builders
private in a separate binary crate, and E42 exposes only a smaller profile
suite. E64 must first extract common fixtures or bind deliberate duplicates by
source hashes; E42 cannot claim E41 inheritance merely by naming it.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E63-shifted-filter-feasibility/verify.py
```
