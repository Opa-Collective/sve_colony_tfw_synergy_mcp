# Phase Algebra E47 — unitization and freeze semantics

Date: 2026-10-12.

## Result

Nine dependency-free exact-rational tests separate reusable mechanisms from
unsupported claims in the supplied proposal.

- Ordinary unitization `K + A` supplies an identity. Its embedded algebra is a
  scalar-zero ideal, so the scalar slot is not a phase-carry register.
- `rho_plus == rho_minus` identifies a zero singular channel, not a repeated
  spectrum. `I_2` and `diag(1,0)` are exact counterexamples to the converse
  interpretations.
- The locally largest pair is a priority hint, not a global mode certificate.
  An exact SPD `3x3` case makes the winning local candidate retain nonzero
  global residual.
- A zeroed pair can be reopened by a later overlapping action. A valid freeze
  therefore binds a cluster projector to either a `FIXED` action policy or an
  authoritative `TRANSPORTED` frame word.

The transported symmetric-projector control closes with zero cross energy;
retaining its stale projector gives `544/625`. This validates frame carry in
the small, but not yet bilateral SVD freeze.

## Next gate

E48 will add a `FrozenSubspaceLedger` to the v0.52 certificate and E43 trace.
Each receipt needs left and right projectors, outward residual bounds for
`A P_R - P_L A`, a positive external gap, frame digest, and fixed or
transported policy. Overlapping trust intervals form one cluster. Repeated and
near-cluster, stale-frame, vector-freeze, permutation, scaling, rank-deficient,
tall and wide controls must pass before timing.

The ledger normalization is also corrected: the antisymmetric lift contains
both matrix halves and starts at `2||A||_F^2`. Hyperbolic actions require their
own indefinite/product invariant rather than a Euclidean-energy claim.

## Reproduce

```sh
cd ~/sve_colony_tfw_synergy_mcp
python3 projects/phase_algebra_engine/experiments/E47-unitization-projector-freeze/verify.py
```
