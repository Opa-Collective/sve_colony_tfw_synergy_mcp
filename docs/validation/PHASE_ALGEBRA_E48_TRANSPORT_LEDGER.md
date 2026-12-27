# Phase Algebra E48a — bilateral transported-projector ledger

Date: 2026-10-12.

## Result

The E42/E43 candidate is now v0.4.0 and includes a real Rust
`FrozenSubspaceLedger`. It stores left and right cluster bases, not dense
projectors, and evaluates the equivalent split of

```text
||A P_R - P_L A||_F
```

without forming either projector. Touching and overlapping supplied spectral
intervals merge transitively before the external gap is measured.

Each receipt has one of two policies:

- `FIXED`: the left and right action must stabilize the cluster projectors;
- `TRANSPORTED`: both bases move through the same authoritative bilateral
  action and the receipt binds to the new E43 trace digest.

Renewal is atomic. Stale digest, nonorthogonal action, crossing fixed action,
shape change, nonfinite input, invalid interval ordering, or a renewed residual
above the supplied ceiling fails before ledger state is committed.

Eight new gates cover tall independent row/column transport, repeated-cluster
internal gauge, transitive interval merging, trace binding, stale digest,
crossing fixed actions, rollback atomicity, and `1e-300`/`1e300` scale
invariance. Clean Docker and the complete locked crate pass 30 tests with one
optional local data test ignored; clippy passes with warnings denied.

## Boundary

This is E48a, not automatic in-loop freeze. The interval and residual ceilings
are caller-supplied observations, not rigorously outward-rounded enclosures.
The older PhaseFlow MZI stream is not authoritative: it omits applied
backtracking scales, exact surgery, the Micro path and final ordering. E49 must
repair replay and numerical enclosures before the ledger may guard solver
mutations or claim saved work.

## Reproduce

```sh
cd ~/sve_colony_tfw_synergy_mcp/projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
```
