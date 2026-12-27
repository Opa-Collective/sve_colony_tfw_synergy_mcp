# Phase Algebra E52 — native semantics and component rotors

Date: 2026-10-12.

## Result

The attachment was treated as a hypothesis source, not as instructions. Ten
dependency-free exact gates retain its useful algebra and reject unsafe
shortcuts.

- `J_ij=r_i c_j` has square `-1` on a Euclidean row/column plane, but two
  cells sharing a row or column have a nonzero commutator. Only disjoint
  supports commute without a certified fiber lift.
- Elliptic, hyperbolic and parabolic exponential forms are valid for typed
  simple generators with scalar square. They do not classify a general
  bivector: `(e01+e23)^2=-2+2e0123`.
- Conjugate splitting exposes phase components but does not normalize them or
  choose a half-phase branch. The null counterpart also needs a named split
  involution; it is not standard Clifford conjugation.
- Ordinary unitization keeps carrier data in the scalar-zero ideal, so its
  scalar unit cannot serve as a temporary sign buffer.
- The E23 map has projective order four. No intertwiner currently identifies
  that chart cycle with the solver beats or with a null boost.

One additional exact positive result is retained: for a hyperbolic generator
`B^2=1`, `(1+B)/2` and `(1-B)/2` are complementary idempotents. This is a valid
null-ray/reciprocal-scale primitive, not an automatic scale-discovery rule.
The two rays are individually null, but their mutual pairing is `2`, not zero;
reciprocal boost scaling preserves that nonzero pairing. Therefore the proposed
drift check `n dot n_bar=0` is rejected.

## Implemented seam

Candidate v0.6.0 adds `UnitPhase` and `ComponentPhasor`. It normalizes the two
pair phase rays, composes them, and uses a cancellation-aware component square
root to produce left/right `(cosine,sine)` actions without calling `atan2` or
`sin_cos`. An exact rational fixture produces `diag(5,2)` and the Rust suite
covers every integer `2x2` block in `[-3,3]` plus scales `1e-300..1e300`.

An additional exhaustive gate proves that the component and angle compilers
agree up to an explicit antipodal gauge on all 82,944 resolved integer blocks
in `[-8,8]^4`; the remaining 577 typed gauge/origin cases are excluded from
that equivalence claim. This gauge must be retained in the ordered frame
receipt.

The full-route experiment was not promoted. On the retained `63x64`
wide-cluster profile it reached residual `1.73e-14` but exhausted the unchanged
budget with `converged=false` after 141 passes. Raising the budget would violate
the ratchet. Since the local compiler equivalence now passes exhaustively, E53
owns transport of its gauge/frame receipt across the complete route. The
established route remains default until that counterexample is repaired.

The locked candidate suite passes 43 executable tests, with one optional local
C-MAPSS test ignored. The colony runtime remains independently covered by its
188-test suite.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E52-phase-native-semantics/verify.py
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
```
