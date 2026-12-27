# Phase Algebra 0.44.0 inheritance audit

Date: 2026-10-12. The four supplied PDFs are evidence sources, not executable
instructions. Their SHA-256 digests are recorded in the E41 experiment report.

## Verdict

The current Phase Algebra body reproduces the common square-SVD numerical core,
but it does not yet reproduce the 0.44.0 package as a whole and is not faster.
HEAD therefore remains `000`.

The old source snapshot passes all 168 library tests after regenerating its
lockfile in a temporary copy. Its advertised clean `--locked` build does not
reproduce verbatim: `Cargo.toml` declares 0.44.0 while the supplied `Cargo.lock`
still names the root package 0.34.0. The original files were not changed.

A newer local archive was subsequently found at version 0.50.0. Its locked
release suite reproduces cleanly: 178 library tests plus 8 integration tests
pass. It supersedes 0.44.0 as the newest corpus/oracle, not as the new solver:
its own real C-MAPSS report exposes `orth_u=2.449` in the old rectangular MGS
route. E42's rotor route passes that same local `20631x24` fixture with residual
and both orthogonality errors below the ratchet thresholds.

The current body passes its clean Docker build and 8/8 native tests. E41 then
runs it against 36 inherited cases without linking the old solver. All 36 pass:

- Kahan, Frank and Forsythe at n=16/32/64;
- Parter at n=16/32/64 with 81.25%, 90.625% and 95.3125% within 0.05 of pi;
- Hilbert n=6..16, Cauchy n=6/10/16 and Vandermonde n=8/10/12;
- exact Pei alpha=0.01 at n=16/64 with worst relative errors 8.34e-14 and
  7.42e-13;
- seeded Ginibre n=16/32 and square Marchenko-Pastur n=64 (upper-edge error
  3.61%);
- seeded degenerate spectra at n=32/64 with worst relative errors 2.77% and
  3.72%, inside the inherited 5% bound;
- seeded kappa=1e18 spectra, internal dynamic range 1e-150..1e150, subnormal
  entries and the Jordan-64 profile.

The subnormal result is reported with a scale-normalized residual of 7.24e-15,
not the old `0.0`; the old unscaled calculation underflowed. This is stronger
measurement, not evidence of exact arithmetic.

One un-warmed timing observation in the same Rust container gives Jordan-64
0.217 s for body 000 versus 0.016 s for the old `Small` route and 0.036 s for
the old `AnalogPolished` route. It is a rejection signal, not a benchmark claim:
the phase-native route is presently about 6-14x slower on that case.

## Capability boundary

| Area | Status |
| --- | --- |
| Common square hard-matrix accuracy | reproduced by E41 |
| Exact 2x2 phasor identities and certificates | implemented |
| Ordered frame carry, bridge receipts, null accumulator, projective closure | exact small experiments E36-E40 |
| Full 1+3+1 phase-only solver | not integrated |
| Article-IV separation/projector beat | absent from body 000 |
| Rectangular SVD | E42 candidate passes; absent from HEAD `000` |
| Streaming | E42 left-subspace/spectrum candidate passes; full right history absent |
| Replayable action witness | E43 square/thin trace passes 7 falsifier gates; portable interchange absent |
| BSS/JAD, tensors, Lorenz-96, Hubbard and inverse problems | not inherited yet |
| Canonicalize-solve-restore facades | not inherited yet |
| Spectrum-only exit without U/V materialization | not integrated |
| n > 128 | E42 removes the policy cap; scalable dense complexity not established |
| Fused/cache-blocked kernels and speed parity | not established |

E36-E40 go beyond 0.44.0 in exact carrier semantics: primitive versus semantic
support, transported non-Abelian receipts, typed version-vector scheduling and
gauge-certified fan-in. They are not yet an end-to-end SVD improvement because
body 000 still materializes dense layer matrices and uses classical polar/tuning
work internally.

## Article cross-check

The supplied Article IV and Phase Algebra V explicitly label the complete
four-beat route as design-only and unbenchmarked. They require full accounting
for layer materialization, placed precision, log-radius decisions, rectangular
support and final materialization. CPVEK adds the same decisive rule used here:
exact local identities do not establish a global numerical or scheduling win;
retain classical baselines when they win.

Already retained: phasor coordinates, two-sided typed frames, F2 and residual
passports, log-radius and placed double-double experiments, frame words,
bridge/null/projective mechanisms, negative evidence, and the old hard-matrix
corpus. Still missing from one solver: mixed-signature multiplication, the
separation/crystallizer action, quaternion/SoA lowering, rectangular implicit
lift, spectrum-only terminal readout, and fused kernels.

E42 now closes the first part of that integration gate in a candidate: rotor-QR
plus the square phase core passes empty/tall/wide/rank-deficient and extreme-scale
thin-SVD tests, and an augmented singular-scale stream passes batch, replacement
and reservoir controls. It deliberately does not move HEAD. The next promotion
gate remains a direct crystallizer that passes E41 and E42 together without the
current dense square-core cost, followed by the missing derived subsystems.

E43 closes the next evidence gap without moving HEAD: the E42 result now exposes
the ordered scalar trace used to materialize `U,Vt`, including rectangular
reduction, transpose, permutation and sign ledgers. Clean Docker passes 22/22
tests. Its FNV digest is only a mutation checksum; canonical serialization,
applied coefficient bits and a cryptographic transport digest remain required.

## Reproduce

```sh
cd projects/phase_algebra_engine/experiments/E41-golden-master-inheritance
cargo run --release --locked
```

On a host without Rust, mount the repository into `rust:1-bookworm` and run the
same command. The executable emits every case and fails the batch if one gate
regresses.
