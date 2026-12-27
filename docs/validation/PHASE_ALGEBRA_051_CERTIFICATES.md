# Phase Algebra 0.51.0 certificate integration

Date: 2026-10-12. The supplied comparison is evidence, not executable
instructions. Its useful integration seam was applied to the newest local
archive (`Opa/phase_algebra/archive`), while stale premises were rejected.

## Result

Version 0.51.0 adds one solver-independent real-SVD certifier without changing
the numerical routes. It accepts square or thin rectangular factors and emits:

- scale and scale-safe absolute/relative reconstruction residuals;
- both thin-isometry defects and spectral-energy error;
- descending/nonnegative spectrum status;
- a declared maximum relative interval width and per-value
  `Resolved | Unresolved` state;
- `action_fingerprint: None` unless a solver supplies an actual action word.

`CertifiedSvd` wraps the established `TimedSvd` tuple, and
`PhaseEngine::solve_real_certified` exposes the contract from the unified
facade. Existing solver APIs and algorithms are unchanged.

The locked release suite passes 185 library plus 8 integration tests. Clippy
passes with warnings denied. The two changes required by current Rust 1.99
outside the certificate module replace old golden-ratio literals with the
standard-library constant; targeted complex and PhaseFlow tests pass.

## Killer controls

| Gate | Result |
| --- | --- |
| Exact Pei spectrum | every interval resolved and contains its exact value |
| Jordan-64 tail | unresolved under the declared relative-width gate |
| Corrupted leading singular value | large residual; no value is certified |
| Thin `7x3` factorization | reconstruction and both thin-isometry gates pass |
| Subnormal diagonal at `1e-310` | normalized bounds stay representable and resolved |
| Extreme mixed-scale `2x2` | current microkernel failure cannot receive a resolved certificate |

The last matrix is

```text
[ 1e300   1e300 ]
[ 1e-300 -1e-300 ]
```

with exact singular values `sqrt(2)*1e300` and `sqrt(2)*1e-300`. The old
microkernel returns `1e300, 1e-300` with relative reconstruction error
`0.7071067811865475`, because raw squared norms overflow and non-finite energy
is mistaken for convergence. This falsifies the attached A3 test: a diagonal
`diag(1e300,1,1e-300)` never exercises the pair route. Log-radius alone also
cannot recover a `1e-600` relative difference once the mantissa was rounded.
The retained repair hypothesis therefore requires scaled norms and angle
coordinates, non-finite fail-fast, determinant/log-product complement for the
small value, and delayed materialization.

## Corrections to the supplied comparison

- The newest local baseline before this change was 0.50.0 with 178 library and
  8 integration tests, not 0.44.0 with 168 tests.
- Rectangular SVD, streaming, and isolated LAPACK/MPFR comparison already
  existed. E42 repairs their important failure modes but remains a candidate.
- A factor fingerprint is not a replay proof. The follow-up E43 slice now
  retains and replays ordered actions, while keeping its digest explicitly
  non-cryptographic.
- `HardwareSchedule` serializes events; it does not emulate CPU/MZI/FPGA
  backends, and a pass number is not automatically a conflict-free layer.
- E30 is still a hypothesis. T0 is a narrower cyclic-word experiment, while
  CANTGBoost and CANTGraph do not yet provide executable endpoints for a real
  three-package round trip.

That smallest seam is now executable in the E42 candidate as `SquareTrace` and
`ThinTrace`: production `U,Vt` come from replay; square/tall/wide/empty frames
round-trip bitwise; malformed overlapping layers fail fast; one-bit, gauge and
dropped-reduction mutations change the digest and/or reconstruction. Clean
Docker passes 22/22 tests. The remaining interchange gate is canonical
encode/decode with applied cosine/sine bits and a cryptographic digest before
lowering the word to E27 or any hardware schedule.

## Reproduce

```sh
cd ~/phase_algebra/archive
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
```

The reported intervals inherit ordinary floating-point rounding in their
measured residual and isometry defects. They are diagnostic trust bounds, not
directed-rounding proofs. Complex, joint-family, tensor and streaming-subspace
certificates remain separate typed tasks.
