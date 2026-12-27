# Phase Algebra 0.52.0 — E44a pair repair

Date: 2026-10-12.

## Result

The `2x2` phase microkernel no longer treats overflowed raw-square energy as
convergence. It now uses scale-safe norms, relative small-scale stopping,
`hypot` pair activity, half-scaled phase channels, and a row-normalized
determinant/product complement for the small singular value. The complement is
materialized only after the large phase rotation has fixed the frame.

The exact family

```text
A(e) = [[2^e, 2^e], [2^-e, -2^-e]]
sigma = [sqrt(2) 2^e, sqrt(2) 2^-e]
```

passes for `e = 0, 250, 500, 511, 512, 600, 900, 996`. Each singular value is
checked independently within `64 eps`; reconstruction is checked per row
within `256 eps`, so the large row cannot hide loss of the small row. A second
test establishes scale equivariance below one; a `1e-320` pair proves that no
absolute tolerance freezes deep-subnormal phase work. The locked suite passes
189 library and 8 integration tests; clippy passes with warnings denied.

The global 0.51 certificate resolves the leading value but deliberately leaves
the `1e-300` tail unresolved: a normwise residual at `1e300` cannot certify
that tail. The analytic invariant and componentwise gates establish the E44a
result; a general componentwise interval certificate remains separate work.

## Article-IV audit

The supplied summary is not accepted as an executable specification:

- the PDF labels the full pipeline design-only;
- polar iteration, projector recursion, tuning layers, bridge lift/fan-in and
  materialization work must be counted separately;
- one disjoint layer cannot cover every overlapping support at general `n`;
- the PDF's phase-index statement conflicts with its own definitions after a
  symmetric polar factor;
- `rho_minus` is invariant under the local two-sided action and therefore is
  not by itself a tuning-progress gate.

Consequently 0.52.0 claims only the measured pair repair. General Article-IV
tuning remains a certified multi-layer fast-path hypothesis with fresh-read
fences and zero-leakage bridge receipts, not a universal two-pass theorem.

## Reproduce

```sh
cd ~/phase_algebra/archive
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
```

