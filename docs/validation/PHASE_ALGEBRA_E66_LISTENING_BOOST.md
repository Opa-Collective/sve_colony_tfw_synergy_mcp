# Phase Algebra E66 — listening and boost boundary

Date: 2026-10-13.

Eight exact controls retain the strongest executable parts of Article IV.
Rayleigh response is scale-invariant and has quadratic pitch error near an
eigenray. A true rational `O(1,1)` boost has determinant one, preserves the
mixed metric and reciprocally scales the two null rays.

Two stronger claims fail. Equal Rayleigh response does not imply equal modal
status: a mixed probe and an exact eigenprobe can share a pitch while their
residuals differ. Also the fixed map

```text
(rho_plus,rho_minus) -> (rho_plus+rho_minus,rho_plus-rho_minus)
```

has determinant `-2` and does not preserve the same-coordinate Minkowski
quadratic form. It preserves the determinant identity by converting a
difference of squares to a product. Calling this readout a single native boost
requires an explicit coordinate intertwiner and rotor parameterization.

The Rust candidate now emits a typed listening receipt containing response,
normalized residual, probe scale, carrier checksum, frame digest and operation
counts. It proposes evidence only; E64 outward gap/projector certification
remains mandatory before freeze or beat-2 integration.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E66-listening-resurrection-boost-boundary/verify.py
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --locked --test implicit_dilation
```
