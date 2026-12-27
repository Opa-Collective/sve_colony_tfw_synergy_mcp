# Phase Algebra v0.10.0 — corrected status and v0.44 ratchet

Historical v0.10.0 snapshot. The authoritative v0.11.0 multirun evidence and
current layer counts are in `PHASE_ALGEBRA_V011_VALIDATION.md`; the single-run
timing and earlier layer totals below must not be used as current claims.

## Status correction

The earlier audit mixed removed claims, implemented boundaries and open solver
work. The current code supports the following narrower classification.

| Item | Status | Evidence / remaining boundary |
| --- | --- | --- |
| “sign loss occurs only at zero” | withdrawn | `SignSpectrum` keeps `Pos`, `Neg`, `Kernel`; absolute value is never used as a sign witness |
| “Sigma appears automatically” | withdrawn | magnitude, orientation and cluster/kernel evidence are separate typed receipts |
| `r_ij` is rapidity | corrected terminology | `r_ij` is speed-like; rapidity is `atanh(r_ij)=(log sigma_i-log sigma_j)/2`; no unverified multiplicity rule is promoted |
| S1 sign types | implemented | `SignSpectrum`, `ParityReceipt`, `Cluster`, `Kernel`; seven exact gates |
| carrier `D_A` and grading `J` | implemented | matrix-free rectangular action, shift, anticommutation, null witnesses and listening receipts |
| Beat 1 listening | implemented as observation | Rayleigh response always carries residual, carrier/frame digest and work; it is not a freeze certificate |
| Beat 2 exact count witness | implemented acceptance lane | full independent coverage, dyadic rank/inertia, two-shift intervals and work receipt; partial coverage is `Unresolved` |
| Beat 2 production separation | open | exact lane is quadratic and outside the hot loop; certified adaptive matrix-free filters remain research |
| Beat 4 signed readout/frame carry | implemented | selected branch, plane, tuning layer, terminal correction/order/orientation are digest-authoritative and replayable |
| Beat 4 solver-derived nonidentity boost | open | explicit `Cl(1,1)` boost exists, but the solver still does not derive and bind its rapidity receipt |
| projector freeze ledger | implemented post-solve | fixed/transported bilateral cluster projectors and stale-frame rejection; automatic in-loop freeze remains open |
| global typed `UNRESOLVED` certificate | partial | Beat 2 is typed; one unified end-to-end certificate over every stage remains open |

## What was retained from v0.44

The old adaptive code's strongest reusable idea is diagnose first, then select a
tool. Its old route thresholds are not portable facts. The current diagnosis:

- accepts square, tall, wide and empty matrices;
- normalizes once by the largest entry, avoiding diagnostic overflow and
  underflow on `1e-300..1e300` scale changes;
- reports normalized diagonal/off-diagonal energy, row/column variation and
  entropy, plus square-only symmetry, torsion and directed-flow imbalance;
- classifies `Zero`, `Aligned`, `Directed`, `Symmetric`, `Anisotropic` and
  `General` as evidence attached to every `ThinSvd` result.

It does not automatically route into the old PhaseFlow/CoreFlow/Small families.
The v0.44 source itself documents a chirality trigger that sent one sparse case
through a path about 100x slower without an accuracy gain. Treatment selection
must earn authority profile by profile.

## Implemented bottleneck repair

The square core used to construct a dense matrix for every conflict-free rotor
layer and evaluate dense products inside both iterative stages. v0.10.0 applies
each layer directly to its disjoint row/column supports. Dense matrices are
materialized only after the phase process completes.

At that boundary, one polar frame correction is evaluated. It is accepted only
when an independent reconstruction certificate improves. The accepted left and
right corrections, sorted terminal order and one-sided orientation are stored
in `SquareTrace`; replay remains the authoritative factor path. A wide clustered
test caught an initially missing terminal permutation and now gates it.

## Full differential evidence

Environment: one process, `RAYON_NUM_THREADS=1`, release profile, sequential
single runs. Timing is diagnostic, not a benchmark claim.

| Gate | v0.10.0 | v0.44 adaptive |
| --- | ---: | ---: |
| Common square profiles + supplements | `43/43` | `42/43` |
| Own historical suite | `78 pass, 1 ignored` | `168/168` |
| Aggregate sampled time | `0.790 s` | `0.927 s` |
| Individually faster cases | `10/43` | `33/43` |
| Lower residual | `41/43` | `2/43` |
| Lower `orth_u` | `42/43` | `1/43` |
| Lower `orth_v` | `41/43` | `2/43` |
| External oracle | better `5`, equal `36` | better `2` |

v0.44 fails the common subnormal reconstruction gate (`1.229` residual), while
v0.10.0 gives `7.24e-15`. The two remaining oracle advantages of v0.44 are the
imposed tiny tails of `degenerate-spectrum-{32,64}`: the candidate errors are
about `0.58%` and `0.63%` versus old `0.36%` and `0.38%` (oracle table values are
normalized by the profile's 5% allowance). This remains a real scoped debt.

The dominant performance debt is excessive tuning layers: Pei-64 `1324`,
Parter-64 `2263`, extreme-64 `2534`, and degenerate-64 `3303`. The next valid
route is certified listening/freeze over resolved supports, not another dense
matrix route or unverified snapshot of every overlapping pair.

## Reproduce

```sh
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --offline
cargo clippy --offline --all-targets -- -D warnings
```

For v0.44, extract
`projects/phase_algebra/archive/releases/lie_cliffalg_analog_svd_v0.44.0.zip`
to a temporary directory, update only its stale `num-integer` lock entry to the
available offline version, and run `cargo test --offline`. No audited source is
modified.

No complete package-wide superiority claim is made. BSS/JAD, Lyapunov,
inverse-problem and other derived v0.44 subsystems are still separate work.
