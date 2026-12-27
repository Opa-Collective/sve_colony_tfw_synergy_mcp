# Phase Algebra unsinkable-engine acceptance boundary

This record maps the consolidated implementation brief to executable evidence.
It distinguishes an implemented mechanism from a mathematical claim that the
current evidence rejects. `UNRESOLVED` is a valid result; an invented
certificate is not.

Release status: E42 v0.11.0 passes 88 tests plus one ignored optional fixture;
E80 passes 43/43 common cases versus v0.44 adaptive 42/43. E81–E83 are isolated
shadow/type evidence. E84–E86 reproduce derived fixtures through separate
facades, without granting those APIs production E42 authority.

## Implemented candidate

The ignored E42 candidate is the integration surface. It supports finite real
empty, square, tall, wide, rank-deficient, clustered and extreme-scale inputs,
plus a bounded or full-space stream tracker. The locked release suite is the
regression ratchet; body `000` remains HEAD until the complete ratchet is
Pareto-safe.

| Requirement | Executable evidence | Boundary |
| --- | --- | --- |
| Two mixed-signature Absolutes | typed `Cl(1,1)`, exact `e0^2=+1`, `e_inf^2=-1` | not the scalar unitization universal property |
| Null pair | exact `(e0+e_inf)^2=(e0-e_inf)^2=0` | the mutual pairing is nonzero |
| Clifford action | geometric product, reversion and sandwich | no matrix transpose is relabelled as reversion |
| Scalar-square trichotomy | fail-fast algebraic `B^2=-1,0,+1` exponentials | odd examples are not Spin generators |
| Full even null rotor | 16-coordinate `Cl+(4,1)`, pure-bivector/full-square checks, E37 null-infinity action | shadow-only; no generic collapse or execution receipt |
| Mixed scale generator | normalized even `e0 e_inf` rotor with reciprocal null-ray action | `e_inf` alone is elliptic, not a scale generator |
| Beat-4 integrated boundary | signed pair readout and selected branch bound to its tuning frame; explicit rapidity/orientation/det-one receipt through a real Clifford sandwich | solver rapidity is not yet certified; terminal `abs` remains |
| Sign support | typed `Pos`, `Neg`, `Kernel` projectors | zero-threshold sign is not an SVD |
| Cluster/kernel split | disjoint positive-cluster and structural-kernel types | estimates cannot construct exact multiplicity |
| Rectangular carrier | matrix-free `D_A(x,y)=(Ay,A^T x)` and shifted action | no dense dilation or Gram matrix |
| Listening | response, residual, carrier/frame binding and work receipt | pitch proposes; it never freezes |
| Beat-2 witness | exact full-probe coverage plus E79 shifted-dilation/Schur inertia and rectangular kernel typing | quadratic full-information certification, not the matrix-free proposal algorithm |
| Extreme-scale seam | exact mantissa/exponent ratios, log gaps and typed terminal projection | bounded production error intervals remain open |
| Frame evidence | replayable ordered square/thin traces and mutation-sensitive digest | digest is a checksum, not a proof |
| Bilateral freeze | basis-form left/right projector ledger with atomic renewal | supplied intervals are not outward certificates |
| Streaming | full-space and explicitly bounded modes | right-coordinate history is not retained |
| Hard-matrix ratchet | one shared 36-case E41 corpus plus seven retained candidate probes | external LAPACK/MPFR remain isolated evidence |

## Rejected substitutions

- Grade involution is not an inverse to scalar absolute value. `H` and `-H`
  collide under `(|H|,J)`; orientation must remain in the carrier or in an
  independent parity/frame receipt.
- The D4 chart cannot checksum every continuous rotor. It may tag only an
  independently proved discrete parity or permutation class.
- Equal Rayleigh response does not certify equal modal status; residual and an
  outward spectral witness are mandatory.
- The fixed sum/difference readout has determinant `-2`. Its determinant
  identity changes metric coordinates; it is not by itself the displayed
  determinant-one `O(1,1)` boost.
- `1+t(e0+e_inf)` has an algebraic inverse but fails rotor normalization under
  reversion. A genuine parabolic Spin rotor requires an even null bivector.
- A null rotation is not a `det=+1` Householder reflection and does not by
  itself prove one-shot alignment or collapse.
- A polynomial whose coefficients use the exact unknown spectral nodes is an
  oracle. One probe also cannot exclude an unseen invariant complement.
- The archived antisymmetric carrier counts both matrix triangles. Its stored
  carrier energy is `2 ||A||_F^2`; comparison with ordinary matrix energy must
  carry that convention explicitly.

## Open acceptance gates

Beat 2 now has an exact full-information acceptance lane: the probe bank must
independently span all dilation coordinates before E79 count receipts are
available. A partial matrix-free observer still returns `UNRESOLVED`; exact
dyadic Gram state remains outside its hot loop. Every matvec, dot,
AXPY, reorthogonalization, restart, oracle materialization/factorization and
terminal block solve must be charged in the appropriate receipt.

Beat 4 now binds the solver-selected null-chart readout and branch to the owning
pair plane and tuning-layer index in the authoritative trace. Orientation and
determinant-one boost receipts remain separate; explicit rapidity executes a
real Clifford sandwich. Full phase-only Beat 4 is still open because the solver
does not produce a certified rapidity and terminal `abs` remains.

The per-component mantissa/exponent seam must be threaded through ingestion,
listening, boosts and ledgers before it can replace the current binary64
carrier. E73 proves the information boundary but not this production path.

The sector ledger must be integrated with the authoritative rotor trace using
the archive's two-triangle convention. A skipped action can preserve total
energy, so conservation and the ordered digest are independent gates.

The complete E41 hard corpus is now consumed from one source by baseline and
candidate, including Jordan-64, dynamic-range and subnormal cases; the seven
distinct earlier candidate probes are retained as supplements. Full promotion
still requires every numerical and work ratchet to pass. A single fast or
accurate case cannot move HEAD.

No full-superiority claim over v0.44 is authorized: its hard corpus is an
oracle, while production Beat 2, authoritative Beat 4, heterogeneous JAD and
uniform per-case speed have not closed their ratchets.

## Reproduce the current lower bound

```sh
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --release --locked
cargo clippy --locked --all-targets -- -D warnings
python3 ../E65-grade-resurrection-boundary/verify.py
python3 ../E66-listening-resurrection-boost-boundary/verify.py
```
